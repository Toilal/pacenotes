"""The integration branch of a fork: upstream's default branch, one merge commit for
each open change request, then the fork's own branch. It is built apart, in a worktree
under `.pacenotes/`, and replaces the branch only once `replace` is asked."""

from __future__ import annotations

import contextlib
import json
import re
import shlex
import shutil
import tempfile
from collections.abc import Collection, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from pacenotes import git, numbers
from pacenotes.contribution import ORIGIN, UPSTREAM
from pacenotes.host import ChangeRequest

FOLDER = Path(".pacenotes") / "integrate"
PULLS = "refs/pacenotes/integrate"
BUILDING, STOPPED, BUILT = "building", "stopped", "built"
TREES = ("tree", "tree-2")
READS = 3
GITLINK = "160000"
LEFT_OUT = re.compile(rf"^Left-out: {numbers.TITLED} ([0-9a-f]+)$", re.M)
MARKERS = re.compile(rb"^(?:<{7,}|>{7,}) ", re.M)
LABELS = re.compile(
    rb"^(<{7,}|>{7,}|\|{7,}) (?:HEAD|[0-9a-f]{7,64})(?::[^\r\n]*)?(?=\r?$)", re.M
)

Entry = tuple[str, str, str]
"""A path in git's index: its mode, its blob and its stage, 0 when merged."""


@dataclass(frozen=True)
class Item:
    """What one merge commit brings in: a change request at a commit, or the fork's own
    branch, whose number is 0. A local one's is negative (`numbers`)."""

    name: str
    number: int
    commit: str

    def title(self, sign: str, into: str) -> str:
        told = f" ({numbers.written(self.number, sign)})" if self.number else ""
        return f"Merge {self.name}{told} into {into}"


@dataclass(frozen=True)
class Merge:
    """A merge of an earlier build, or one made by hand, which brings in no `item`."""

    sha: str
    first: str
    second: str
    item: Item | None = None


@dataclass(frozen=True)
class Fix:
    """What an earlier merge settled for a path: the file as git had merged it alone,
    and the merge whose version of it was kept, which has none for `kept` None. `text`,
    the blob of the file with its conflicts marked, when git marked them."""

    path: str
    number: int | None
    was: tuple[Entry, ...]
    kept: tuple[str, str] | None
    merge: str
    text: str = ""

    @property
    def conflicted(self) -> bool:
        return any(stage != "0" for _, _, stage in self.was)


@dataclass
class State:
    """A build under way, kept beside its worktree: `lease` and `here`, the branch as
    origin and this clone had it when it started, '' for none; `at`, the commit the
    next merge is made on; `under`, what each change request is stacked on;
    `shares`, those that have commits taken as its own; `moved`, the number one merged
    before has now, when it is another; `tree`, the folder of its
    worktree; `settled`, the files resolved by hand in it. Of the merge it is stopped
    at: `files`, those to resolve; `earlier`, what an earlier merge had done to one git
    merges alone; `left`, the tree of the worktree as it was left to resolve;
    `reason`, why git refused to merge. `given`, the numbers asked, for a base branch
    (`stack`)."""

    base: str
    lease: str
    here: str
    items: list[Item]
    under: dict[int, list[int]] = field(default_factory=dict)
    shares: dict[int, list[int]] = field(default_factory=dict)
    moved: dict[int, int] = field(default_factory=dict)
    done: int = 0
    skipped: dict[int, str] = field(default_factory=dict)
    fixes: list[Fix] = field(default_factory=list)
    status: str = BUILDING
    at: str = ""
    tree: str = TREES[0]
    settled: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    earlier: dict[str, str] = field(default_factory=dict)
    left: str = ""
    reason: str = ""
    given: list[int] = field(default_factory=list)

    @property
    def current(self) -> Item:
        return self.items[self.done]

    @property
    def merged(self) -> list[Item]:
        return self.items[: self.done]


def _state(text: str) -> State:
    data = json.loads(text)
    data["items"] = [Item(**item) for item in data["items"]]
    data["skipped"] = {int(number): sha for number, sha in data["skipped"].items()}
    for key in ("under", "shares", "moved"):
        kept = data.get(key, {})
        data[key] = {int(number): others for number, others in kept.items()}
    data["fixes"] = [
        Fix(
            **{
                **fix,
                "was": tuple((mode, blob, stage) for mode, blob, stage in fix["was"]),
                "kept": tuple(fix["kept"]) if fix["kept"] else None,
            }
        )
        for fix in data["fixes"]
    ]
    return State(**data)


# The branch as it was built


@dataclass(frozen=True)
class Chain:
    """The first-parent history of a build down to upstream: its `base`, what it
    merged, in order, what it left out, and whether nothing else is in it."""

    base: str
    items: list[Item]
    left_out: dict[int, str]
    whole: bool


def merges_of(tip: str, start: str, into: str, cwd: Path) -> list[Merge]:
    """Every commit of the first-parent history, the oldest first, one that is no merge
    of two parents with '' as its second."""
    title = re.compile(rf"Merge (\S+)(?: \({numbers.TITLED}\))? into {re.escape(into)}")
    log = ["log", "-z", "--no-show-signature", "--first-parent", "--reverse"]
    listed = git.run([*log, "--format=%H%x09%P%x09%s", tip, "--not", start], cwd)
    found = []
    for line in listed.split("\0")[:-1]:
        sha, parents, subject = line.split("\t", 2)
        first, *others = parents.split() or [""]
        second = others[0] if len(others) == 1 else ""
        told = title.fullmatch(subject) if second else None
        number = numbers.of(told[2], told[3] or "0") if told else 0
        item = Item(told[1], number, second) if told else None
        found.append(Merge(sha, first, second, item))
    return found


def own_side(tip: str, into: str, cwd: Path) -> list[str]:
    """What is the fork's own in the branch at `tip`: its own branch as a build merged
    it, none when the build had none, the whole when no build made it."""
    merges = merges_of(tip, f"--remotes={UPSTREAM}", into, cwd)
    items = [merge.item for merge in merges if merge.item]
    return [item.commit for item in items if not item.number] if items else [tip]


def chain(tip: str, start: str, into: str, cwd: Path) -> Chain:
    merges = merges_of(tip, start, into, cwd)
    message = git.run(["log", "-1", "--no-show-signature", "--format=%B", tip], cwd)
    out = {numbers.of(kept, n): sha for kept, n, sha in LEFT_OUT.findall(message)}
    return Chain(
        base=merges[0].first if merges else tip,
        items=[merge.item for merge in merges if merge.item],
        left_out=out if merges else {},
        whole=all(merge.item for merge in merges),
    )


Origin = tuple[str, str]
"""When a commit was written and by whom, as `git.written` tells."""


@dataclass(frozen=True)
class Branch:
    """A change request as it may be merged: the branch it targets, '' for upstream's
    default one; the commits it `brings`, which that default one lacks, and those it
    `has` of its own, which the branch it targets lacks too, not accepted yet included;
    each by its origin, so that one rebased or amended is known; `yours`, whether it is
    the user's."""

    item: Item
    target: str
    brings: frozenset[Origin]
    has: frozenset[Origin]
    yours: bool


def lacking(commit: str, starts: Sequence[str], cwd: Path) -> frozenset[str]:
    """The commits it holds that none of `starts` does."""
    return frozenset(git.run(["rev-list", commit, "--not", *starts], cwd).split())


def branches(
    pulls: Mapping[int, ChangeRequest],
    mine: Collection[int],
    taken: Mapping[int, str],
    heads: Mapping[int, str],
    up: str,
    targets: Mapping[str, str],
    cwd: Path,
) -> list[Branch]:
    """The change requests as they may be merged, each at the commit `taken` of it, else
    at its head, its base '' for upstream's default branch, which is at `up`; `targets`
    are the others they are to be merged into."""
    brings, has = {}, {}
    for n, pull in pulls.items():
        commit = taken.get(n, heads[n])
        apart = [up, *([targets[pull.base]] if pull.base in targets else [])]
        brings[n] = lacking(commit, [up], cwd)
        has[n] = lacking(commit, apart, cwd) | lacking(heads[n], apart, cwd)
    every = frozenset().union(*brings.values(), *has.values())
    origin = {sha: told[:2] for sha, told in git.written(every, cwd).items()}
    return [
        Branch(
            Item(pull.head, n, taken.get(n, heads[n])),
            pull.base if targets.get(pull.base) in {None, *heads.values()} else "",
            frozenset(origin[sha] for sha in brings[n]),
            frozenset(origin[sha] for sha in has[n]),
            n in mine,
        )
        for n, pull in pulls.items()
    ]


def owners(branches: Sequence[Branch], own: Collection[str]) -> dict[Origin, int]:
    """The change request each commit belongs to, of those that have it: one that is
    whole in the others. Else the base moved since: one of the user's for a commit by
    one of `own`, the user's addresses, one of someone else's for any other, the first
    opened of these."""
    found: dict[Origin, int] = {}
    for origin in frozenset().union(*(branch.has for branch in branches)):
        having = [branch for branch in branches if origin in branch.has]
        whole = [
            branch
            for branch in having
            if not any(other.has < branch.has for other in having)
        ]
        yours = origin[1] in own
        found[origin] = min(
            whole,
            key=lambda branch: (
                branch.yours != yours,
                numbers.place(branch.item.number),
            ),
        ).item.number
    return found


def bases(branches: Sequence[Branch], owner: dict[Origin, int]) -> dict[int, list[int]]:
    """The change requests each one is stacked on, by its number: those whose commits it
    brings, or whose branch it targets."""
    under = {}
    for one in branches:
        on = {owner[origin] for origin in one.brings if origin in owner}
        on |= {
            b.item.number for b in branches if one.target and b.item.name == one.target
        }
        under[one.item.number] = sorted(on - {one.item.number})
    return under


def sharing(
    branches: Sequence[Branch], owner: dict[Origin, int]
) -> dict[int, list[int]]:
    """The other change requests that have commits taken as those of each one, by its
    number, though it is not plain that they are stacked on it."""
    return {
        one.item.number: [
            other.item.number
            for other in branches
            if other is not one
            and not one.has < other.has
            and any(owner[c] == one.item.number for c in one.has & other.has)
        ]
        for one in branches
    }


def tied(one: Branch, other: Branch) -> bool:
    """Whether a commit that either of them has of its own is in the other too."""
    return bool(one.has & other.brings or other.has & one.brings)


def with_stacked(out: Collection[int], under: dict[int, list[int]]) -> set[int]:
    """Those numbers and all that is stacked on them, which would bring them in."""
    found = set(out)
    while more := {n for n, on in under.items() if n not in found and found & {*on}}:
        found |= more
    return found


def ordered(items: Sequence[Item], under: dict[int, list[int]]) -> list[Item]:
    """The change requests, upstream's then the local ones, lowest number first, one
    stacked on another after it."""
    kept = sorted(items, key=lambda item: numbers.place(item.number))
    placed: list[Item] = []
    while kept:
        waiting = {item.number for item in kept}
        free = [item for item in kept if not waiting & {*under[item.number]}]
        placed.append((free or kept)[0])
        kept.remove(placed[-1])
    return placed


def renumbered(
    merged: Collection[Item], now: Collection[int], mine: Mapping[int, ChangeRequest]
) -> dict[int, int]:
    """The number each of those merged has now, for one that has another: the branch of
    a local one, proposed upstream since, or the other way round. Only the user's are
    the same under two numbers: someone else's may have a branch of the same name."""
    return {
        item.number: number
        for item in merged
        for number, pull in mine.items()
        if item.number not in now
        and number * item.number < 0
        and pull.head == item.name
    }


def was_at(ref: str, cwd: Path) -> list[str]:
    """The commits the ref was at, as this clone remembers them, none when git keeps no
    reflog of it. What it was at before the oldest entry, others expired or none written
    by a clone, is told by that entry."""
    if not git.known(ref, cwd):
        return []
    log = ["log", "-g", "--no-show-signature", "--format=%H", ref]
    try:
        states = git.run(log, cwd).split()
    except git.GitError:
        return []
    if states:
        with contextlib.suppress(git.GitError):
            states.append(git.resolve(f"{ref}@{{{len(states)}}}", cwd))
    return [sha for sha in states if git.known(sha, cwd)]


@dataclass(frozen=True)
class Known:
    """Where a commit of the branch may be found: the present `heads` of upstream, of
    the change requests and of the fork's own branch, and what they were at `before`."""

    heads: list[str]
    before: list[str]


def unfound(
    tips: Collection[str], known: Known, merges: Sequence[Merge], cwd: Path
) -> list[list[str]]:
    """The commits of the tips that are neither in those known, by themselves or by the
    same change, nor merges a build made, nor merged by it from a change request: each
    sha with its parents."""
    if not tips:
        return []
    built = {merge.sha for merge in merges if merge.item}
    pulled = [m.second for m in merges if m.item and m.item.number]
    found = [*known.heads, *known.before, *pulled]
    asked = ["rev-list", "--parents", *tips, "--not", f"--remotes={UPSTREAM}", *found]
    lines = [line.split() for line in git.run(asked, cwd).splitlines()]
    left = [line for line in lines if line[0] not in built]
    if any(len(line) <= 2 for line in left):
        same = {
            line[2:]
            for sha in known.heads
            for tip in tips
            for line in git.run(["cherry", sha, tip], cwd).splitlines()
            if line.startswith("- ")
        }
        left = [line for line in left if line[0] not in same]
    return left


def _named(commits: Sequence[str], into: str, own: str, cwd: Path) -> git.GitError:
    told = "\n".join(f"  {sha[:12]} {git.subject(sha, cwd)}" for sha in commits)
    return git.GitError(
        f"{into} holds commits found neither upstream, nor in a pull request, nor on "
        f"{own}, which a rebuild would lose:\n{told}\n{into} is as it was: take each "
        f"(`git cherry-pick`) to the pull request it belongs to, or to a local one, "
        f"`pacenotes pr --local`, when it is not to be proposed, or, when none is of "
        f"use, delete {into}, here and on {ORIGIN}: the next build starts it again"
    )


def _refused(item: Item, sign: str, why: str) -> git.GitError:
    out = "leave it out with `pacenotes integrate --skip "
    out += f"{numbers.written(item.number)}`, "
    return git.GitError(
        f"the merge of {item.title(sign, 'the build')[6:]} was made by hand, and git "
        f"refuses to make it again: {why}\nThe build is as it was: "
        f"{out if item.number else ''}put it in place with `--push`, or drop it with "
        f"`--abort`"
    )


# The build


class Build:
    """The build of the integration branch `into`, in the main checkout's
    `.pacenotes/integrate/`; `own`, where the commits made on it go, the fork's own
    branch. Another branch of merges is built the same way, with a folder, a command
    and refs of its own.

    The build is the one `state.json` tells, saved only once it is stopped or finished:
    one that replaces it is made in the other of `TREES`, and takes its place when
    saved. Until then, whatever fails leaves the first as it was."""

    place = FOLDER
    command = "pacenotes integrate"
    refs = PULLS

    def __init__(self, main: Path, into: str, own: str, sign: str) -> None:
        self.main, self.into, self.own, self.sign = main, into, own, sign
        self.folder = main / self.place
        self.file = self.folder / "state.json"
        try:
            for name in TREES:
                git.check_local_folder(main, self.folder / name)
        except OSError as error:
            raise git.GitError(str(error)) from None
        self.state = self._saved()

    def _saved(self) -> State | None:
        told = self.file.read_text("utf-8") if self.file.is_file() else ""
        return _state(told) if told else None

    @property
    def tree(self) -> Path:
        return self.folder / (self.state.tree if self.state else TREES[0])

    @property
    def started(self) -> bool:
        """Whether a build is there, one cut short before it said anything included."""
        return self.folder.exists()

    def under_way(self) -> State:
        if self.state is None:
            raise git.GitError(f"no build is under way: run `{self.command}`")
        return self.state

    def _save(self) -> None:
        text = json.dumps(asdict(self.under_way()), indent=1)
        written = self.file.with_suffix(".new")
        written.write_text(text, encoding="utf-8")
        written.replace(self.file)

    def _git(self, *args: str, index: Path | None = None, given: str = "") -> str:
        """Git in the build's worktree, without the repository's hooks, which are the
        code of what is merged, nor the resolutions the user's own merges recorded."""
        alone = ("-c", "rerere.enabled=false")
        return git.run(
            [*alone, *args], self.tree, hooks=False, index=index, given=given
        )

    def survey(self, state: State, known: Known) -> tuple[list[Merge], list[list[str]]]:
        """The merges of the branch as it is, origin's last, and its commits that are
        not `known`."""
        tips = [tip for tip in dict.fromkeys((state.here, state.lease)) if tip]
        merges = [
            merge
            for tip in tips
            for merge in merges_of(tip, state.base, self.into, self.main)
        ]
        return merges, unfound(tips, known, merges, self.main)

    def _lost(self, commits: Sequence[str]) -> git.GitError:
        """What refuses a rebuild that would lose those commits."""
        return _named(commits, self.into, self.own, self.main)

    def start(self, state: State, known: Known) -> None:
        """Builds the branch, once sure that all the current one holds is `known`."""
        merges, left = self.survey(state, known)
        lost = [line[0] for line in left if len(line) != 3]
        if lost:
            raise self._lost(lost)
        self._replace(state, merges, left)

    def _replace(
        self, state: State, merges: Sequence[Merge], left: Sequence[list[str]]
    ) -> None:
        """Makes that build in a worktree of its own, knowing what was settled in the
        one it replaces and in the `merges` of the branch, whose commits found nowhere
        else are `left`."""
        before = self.state
        if before:
            self.untouched()
            state.tree = next(name for name in TREES if name != before.tree)
        else:
            self._claim(self.folder, f"`{self.command} --abort` drops it")
        tree = self.folder / state.tree
        self._claim(tree, "delete that folder")
        try:
            git.ignore(git.exclude_file(self.main), f"/{self.place.as_posix()}/")
            add = ["worktree", "add", "--quiet", "--force", "--detach"]
            git.run([*add, str(tree), state.base], self.main, hooks=False)
            self.state = state
            named = {merge.sha for merge in merges}
            others = [Merge(sha, a, b) for sha, a, b in left if sha not in named]
            self._learn([*others, *merges], state)
            if before:
                built = merges_of(before.at, before.base, self.into, self.main)
                state.fixes += before.fixes
                state.settled = [*before.settled]
                self._learn(built, state, last=True)
            lost = [
                fix.merge
                for fix in state.fixes
                if fix.merge in {line[0] for line in left} and not fix.conflicted
            ]
            if lost:
                raise self._lost([*dict.fromkeys(lost)])
            self._go_on()
            self.state = before
            self.untouched()
            self.state = state
            self._save()
        finally:
            self.state = self._saved()
            self._sweep()

    def _claim(self, folder: Path, drop: str) -> None:
        """Makes the folder of a build, which no other one has then."""
        folder.parent.mkdir(exist_ok=True)
        try:
            folder.mkdir()
        except FileExistsError:
            raise git.GitError(
                f"another build is under way in {folder}: wait for it, or, once sure "
                f"that it was cut short, {drop}"
            ) from None

    def _sweep(self) -> None:
        """Removes every worktree but that of the build there is."""
        if self.state is None:
            self.drop()
            return
        for name in TREES:
            if name != self.state.tree:
                self._remove(self.folder / name)
        git.run(["worktree", "prune"], self.main)

    def _learn(
        self, merges: Sequence[Merge], state: State, *, last: bool = False
    ) -> None:
        """Does each merge again to know what was settled in it by hand; in the `last`
        ones, a file left as git merges it was settled so when an earlier merge had
        done something else to it."""
        for merge in merges:
            if not merge.second:
                continue
            self._git("reset", "--quiet", "--hard", merge.first)
            if why := self._merge(merge.second):
                if merge.item is None:
                    raise self._lost([merge.sha])
                still = state.moved.get(merge.item.number, merge.item.number)
                if last and still in {i.number for i in state.items}:
                    raise _refused(merge.item, self.sign, why)
                continue
            auto = self._index()
            kept = self._tree_of(merge.sha)
            was_number = merge.item.number if merge.item else None
            number = (
                state.moved.get(was_number, was_number) if was_number else was_number
            )
            asked = {fix.path for fix in state.fixes if last and fix.number == number}
            for path in sorted({*auto, *kept, *asked}):
                was, now = auto.get(path, ()), kept.get(path)
                if was == _merged(now) and path not in asked:
                    continue
                marked = self._conflict(path, was)
                text = self._blob(marked) if marked else ""
                state.fixes.append(Fix(path, number, was, now, merge.sha, text))
        self._git("reset", "--quiet", "--hard", state.base)
        state.at = state.base

    def _merge(self, commit: str) -> str:
        """Merges without committing, conflicts left in the index; why git refused to,
        '' when it did not."""
        try:
            self._git("merge", "--quiet", "--no-ff", "--no-commit", commit)
        except git.GitError as error:
            if not _unmerged(self._index()):
                return str(error)
        return ""

    def _index(self) -> dict[str, tuple[Entry, ...]]:
        found: dict[str, tuple[Entry, ...]] = {}
        for line in self._git("ls-files", "--stage", "-z").split("\0")[:-1]:
            told, _, path = line.partition("\t")
            mode, blob, stage = told.split()
            found[path] = (*found.get(path, ()), (mode, blob, stage))
        return found

    def _tree_of(self, commit: str) -> dict[str, tuple[str, str]]:
        found = {}
        for line in self._git("ls-tree", "-r", "-z", commit).split("\0")[:-1]:
            told, _, path = line.partition("\t")
            mode, _, blob = told.split()
            found[path] = (mode, blob)
        return found

    def _go_on(self) -> None:
        """Merges what is left, up to the end or to a conflict nothing settles."""
        state = self.under_way()
        while state.done < len(state.items):
            item = state.current
            state.status, state.files, state.earlier = BUILDING, [], {}
            state.reason = self._merge(item.commit)
            if not state.reason:
                state.files = self._settle(item.number)
            if state.reason or state.files:
                self._stop(item.commit)
                return
            self._commit(item.title(self.sign, self.into), item.commit)
            state.done += 1
        if state.skipped and state.merged:
            self._say_left_out(state)
        state.status = BUILT

    def _stop(self, commit: str) -> None:
        """Leaves the merge under way to be resolved, or nothing of it when git refused
        it."""
        state = self.under_way()
        state.status = STOPPED
        if state.reason:
            self._git("reset", "--quiet", "--hard", state.at)
        elif git.tip("MERGE_HEAD", self.tree) != commit:
            # Git leaves none when the commit is in the build already.
            for name, text in (("MERGE_HEAD", f"{commit}\n"), ("MERGE_MODE", "no-ff")):
                told = self._git("rev-parse", "--git-path", name).removesuffix("\n")
                (self.tree / told).write_text(text, encoding="utf-8")
        state.left = self._picture()

    def _picture(self) -> str:
        """The tree of the worktree as it is, conflicts and new files included."""
        told = self._git("rev-parse", "--git-path", "index").removesuffix("\n")
        with tempfile.TemporaryDirectory(dir=self.folder) as folder:
            index = Path(folder, "index")
            shutil.copyfile(self.tree / told, index)
            for path, entries in self._index().items():
                # Git refuses to add a submodule in conflict that is not checked out.
                if any(mode == GITLINK and stage != "0" for mode, _, stage in entries):
                    self._git("update-index", "--force-remove", "--", path, index=index)
            self._git("-c", "core.safecrlf=false", "add", "--all", index=index)
            return self._git("write-tree", index=index).strip()

    def _commit(self, message: str, *merged: str) -> None:
        state = self.under_way()
        tree = self._git("write-tree").strip()
        parents = [part for sha in (state.at, *merged) for part in ("-p", sha)]
        made = self._git("commit-tree", tree, *parents, "-m", message).strip()
        self._git("reset", "--quiet", "--hard", made)
        state.at = made

    def _say_left_out(self, state: State) -> None:
        """Writes in the last merge what was left out by hand, for the next build to
        know that it is no change."""
        last = state.merged[-1]
        told = "\n".join(
            f"Left-out: {numbers.written(number, self.sign)} {sha}"
            for number, sha in sorted(state.skipped.items())
        )
        state.at = git.resolve(f"{state.at}^1", self.main)
        message = f"{last.title(self.sign, self.into)}\n\n{told}"
        self._git("reset", "--quiet", "--soft", state.at)
        self._commit(message, last.commit)

    def _settle(self, number: int) -> list[str]:
        """Settles what earlier builds settled in the merge under way: the paths left
        to resolve."""
        state = self.under_way()
        index = self._index()
        latest = {fix.path: fix for fix in state.fixes if fix.number == number}
        same = {(fix.path, fix.was): fix for fix in state.fixes}
        left = []
        for path in _unmerged(index):
            if fix := same.get((path, index[path])):
                self._put(fix)
            elif not self._replayed(path, index[path]):
                left.append(path)
        for path, fix in latest.items():
            now = index.get(path, ())
            if fix.conflicted or _merged(fix.kept) in (now, fix.was):
                continue
            if any(stage != "0" for _, _, stage in now):
                continue
            if now == fix.was:
                self._put(fix)
            elif not self._combined(fix, now):
                self._ask(fix, now)
                left.append(path)
        return left

    def _ask(self, fix: Fix, now: tuple[Entry, ...]) -> None:
        """Puts in conflict a file git merged alone: `git add` or `git rm` settles it,
        as any other. Its sides are the file merged then, now, and as kept then."""
        kept, path = _merged(fix.kept), fix.path
        sides = zip((fix.was, now, kept), "123", strict=True)
        zero = "0" * len(fix.merge)
        lines = [f"0 {zero}\t{path}"]
        lines += [f"{e[0][0]} {e[0][1]} {stage}\t{path}" for e, stage in sides if e]
        self._git("update-index", "-z", "--index-info", given="\0".join([*lines, ""]))
        by = f"the earlier merge {fix.merge[:12]}"
        if GITLINK in {entry[0] for entry in (*now, *kept)}:
            told = f"{by} had " + _taking(kept, path, "deleted it")
            told += "; git merges it alone now, " + _taking(now, path, "as deleted")
        elif not kept:
            told = f"{by} had deleted it: `git rm` it again, or `git add` it to keep it"
        elif self._marked(path):
            told = (
                f"{by} had changed it by hand, which conflicts with what it is now, as "
                f"marked in the file: resolve it, or take one version whole, `git "
                f"checkout --ours` the one of now, `git checkout --theirs` the one of "
                f"then, and `git add` it"
            )
        else:
            now_as = "`git add` it as git merges it now" if now else "`git rm` it"
            if not now and (self.tree / path).is_dir():
                now_as = (
                    f"`git update-index --force-remove {shlex.quote(path)}` for the "
                    f"folder it is now"
                )
            told = (
                f"{by} had changed it by hand, `git checkout --theirs` takes that "
                f"version back: `git add` what is to keep, or {now_as}"
            )
        self.under_way().earlier[path] = told

    def _put(self, fix: Fix) -> None:
        act = ["rm", "--quiet", "--force", "--ignore-unmatch"]
        if fix.kept:
            act = ["checkout", "--quiet", fix.merge]
        self._git("--literal-pathspecs", *act, "--", fix.path)

    def _combined(self, fix: Fix, now: tuple[Entry, ...]) -> bool:
        """Carries what an earlier merge changed in a file git merges alone over to the
        file as it is merged now; False when the two conflict, left in the worktree."""
        if not (now and fix.was and fix.kept):
            return False
        modes = was, _, _ = fix.was[0][0], now[0][0], fix.kept[0]
        if GITLINK in modes or len({mode[:3] for mode in modes}) > 1:
            return False
        three = (now[0][1], fix.was[0][1], fix.kept[1])
        made, clean = self._carried(*(git.blob(blob, self.tree) for blob in three))
        if clean:
            mode = now[0][0] if fix.kept[0] == was else fix.kept[0]
            self._stage(fix.path, mode, made)
        elif MARKERS.search(made):
            (self.tree / fix.path).write_bytes(made)
        return clean

    def _replayed(self, path: str, now: tuple[Entry, ...]) -> bool:
        """Resolves a conflict as an earlier merge did, in a file whose other lines
        changed since; False when none settles the whole of it."""
        marked = self._conflict(path, now)
        fixes = [fix for fix in self.under_way().fixes if fix.path == path and fix.text]
        for fix in reversed(fixes if marked else []):
            if fix.kept is None:
                continue
            kept = git.blob(fix.kept[1], self.tree)
            was = git.blob(fix.text, self.tree)
            made, clean = self._carried(marked, was, kept)
            if clean and len(MARKERS.findall(made)) <= len(MARKERS.findall(kept)):
                self._stage(path, fix.kept[0], made)
                return True
        return False

    def _conflict(self, path: str, entries: tuple[Entry, ...]) -> bytes:
        """The file as git left it with its conflicts marked, whatever they are named
        after; b'' for a conflict git marks nowhere, such as a binary file's, whose
        version of the first side is left."""
        file = self.tree / path
        sides = {stage: blob for _, blob, stage in entries}
        if not {"2", "3"} <= set(sides) or file.is_symlink() or not file.is_file():
            return b""
        text = file.read_bytes()
        ours = len(MARKERS.findall(git.blob(sides["2"], self.tree)))
        if len(MARKERS.findall(text)) <= ours:
            return b""
        return LABELS.sub(rb"\1 ", text)

    def _carried(self, now: bytes, was: bytes, kept: bytes) -> tuple[bytes, bool]:
        """What `kept` changed in `was`, made in `now`, and whether nothing in it
        conflicts."""
        with tempfile.TemporaryDirectory(dir=self.folder) as folder:
            names = []
            for name, text in (("now", now), ("was", was), ("kept", kept)):
                names.append(str(Path(folder, name)))
                Path(names[-1]).write_bytes(text)
            try:
                labels = ("-L", "merged now", "-L", "merged then", "-L", "kept then")
                self._git("merge-file", "--quiet", *labels, *names)
            except git.GitError:
                return Path(names[0]).read_bytes(), False
            return Path(names[0]).read_bytes(), True

    def _blob(self, text: bytes) -> str:
        with tempfile.TemporaryDirectory(dir=self.folder) as folder:
            file = Path(folder, "text")
            file.write_bytes(text)
            asked = ("hash-object", "-w", "--no-filters", "--", str(file))
            return self._git(*asked).strip()

    def _stage(self, path: str, mode: str, text: bytes) -> None:
        info = f"{mode},{self._blob(text)},{path}"
        self._git("update-index", "--add", "--cacheinfo", info)
        self._git("--literal-pathspecs", "checkout-index", "-f", "--", path)

    def resume(self) -> None:
        """Commits the merge the build stopped at, resolved and staged, and goes on; or
        goes on from the last one resolved when it was cut short."""
        state = self.under_way()
        if state.status == BUILT:
            raise git.GitError("no merge waits to be resolved")
        if state.status == STOPPED and self._merging(state.current.commit):
            item = state.current
            self._resolved(state)
            self._commit(item.title(self.sign, self.into), item.commit)
            state.done += 1
            state.settled += state.files or [item.name]
        else:
            self.untouched()
        self._continue()

    def _continue(self) -> None:
        """Merges what is left after the commit the build is at, saved first: cut short,
        it goes on from there."""
        state = self.under_way()
        state.status = BUILDING
        self._save()
        self._git("reset", "--quiet", "--hard", state.at)
        self._go_on()
        self._save()

    def _merging(self, commit: str) -> bool:
        """Whether the merge the build stopped at is still there to be committed, or was
        by hand; False when it was undone."""
        head, *parents = self._git("rev-list", "--parents", "-n1", "HEAD").split()
        at = self.under_way().at
        if head == at:
            return git.tip("MERGE_HEAD", self.tree) == commit
        if parents == [at, commit]:
            return True
        raise git.GitError(
            f"{self.tree} holds commits of its own: take them to {self.own}, then "
            f"`git reset --hard {at}` there"
        )

    def _resolved(self, state: State) -> None:
        unmerged = _unmerged(self._index())
        if unmerged:
            raise git.GitError(
                f"still to resolve in {self.tree}, then `git add` or `git rm`: "
                f"{', '.join(unmerged)}"
            )
        apart = self._apart()
        if apart:
            raise git.GitError(
                f"changed in {self.tree} and not staged, `git add` them or put them "
                f"back: {', '.join(apart)}"
            )
        marked = [path for path in state.files if self._marked(path)]
        if marked:
            raise git.GitError(f"conflict markers are left in {', '.join(marked)}")

    def _marked(self, path: str) -> bool:
        file = self.tree / path
        if file.is_symlink() or not file.is_file():
            return False
        found = len(MARKERS.findall(file.read_bytes()))
        before = git.file_at(self.under_way().at, path, self.tree) or ""
        return found > len(MARKERS.findall(before.encode()))

    def skip(self, number: int) -> None:
        """Leaves that change request out, with those stacked on it: the build goes on
        without them, from the start when one was merged already."""
        state = self.under_way()
        found = next((i for i in state.items if i.number == number), None)
        if not number or found is None:
            named = numbers.written(number, self.sign)
            raise git.GitError(f"{named} is not in the build under way")
        out = with_stacked({number}, state.under)
        gone = [item for item in state.items if item.number in out]
        place = min(map(state.items.index, gone))
        without = replace(
            state,
            items=[item for item in state.items if item not in gone],
            skipped=state.skipped | {item.number: item.commit for item in gone},
        )
        if place > state.done:
            self.state = without
            self._save()
        elif place == state.done:
            self.untouched()
            self.state = without
            self._continue()
        else:
            self._replace(replace(without, done=0, fixes=[]), [], [])

    def untouched(self) -> None:
        """Refuses to leave a worktree that holds what the build does not, resolved in
        the merge it is stopped at or done since: it would be lost with it."""
        state = self.state
        if state is None or state.status == BUILDING or not self.tree.is_dir():
            return
        back = f"`git reset --hard {state.at}` there"
        if state.status == STOPPED and self._merging(state.current.commit):
            held = self._held(state)
            if held:
                raise git.GitError(
                    f"{self.tree} holds what was resolved in the merge of "
                    f"{state.current.name}, which would be lost: {', '.join(held)}. "
                    f"Resolve the rest and `{self.command} --continue` to keep "
                    f"it, or drop it with {back}, new files deleted"
                )
            return
        if git.head(self.tree) != state.at:
            raise git.GitError(
                f"{self.tree} holds commits made after the build: take them to "
                f"{self.own}, then {back}"
            )
        apart = self._apart("HEAD")
        if apart:
            raise git.GitError(
                f"{self.tree} holds changes the build does not, which would be lost: "
                f"{', '.join(apart)}. Take those to keep to {self.own}, then `git "
                f"restore` or delete them there"
            )

    def _held(self, state: State) -> list[str]:
        """The files resolved, or changed in any way, since the build stopped."""
        unmerged = {*_unmerged(self._index())}
        since = ("diff", "--name-only", "--no-renames", "-z", state.left)
        changed = self._git(*since, self._picture()).split("\0")[:-1]
        apart = [path for path in self._apart() if path not in unmerged]
        resolved = [path for path in state.files if path not in unmerged]
        return sorted({*changed, *apart, *resolved})

    def _apart(self, *since: str) -> list[str]:
        """The files of the worktree changed since that commit, else not staged, or
        new."""
        others = ("ls-files", "-z", "--others", "--exclude-standard")
        listed = self._git("diff", "--name-only", "-z", *since) + self._git(*others)
        return listed.split("\0")[:-1]

    def drop(self) -> None:
        """Removes the build, its worktree and the refs it was fetched under."""
        for name in TREES:
            self._remove(self.folder / name)
        if self.folder.exists():
            shutil.rmtree(self.folder)
        git.run(["worktree", "prune"], self.main)
        listed = git.run(["for-each-ref", "--format=%(refname)", self.refs], self.main)
        for ref in listed.split():
            git.run(["update-ref", "-d", ref], self.main)
        self.state = None

    def _remove(self, tree: Path) -> None:
        if tree.exists():
            remove = ["worktree", "remove", "--force", "--force", str(tree)]
            try:
                git.run(remove, self.main)
            except git.GitError:
                shutil.rmtree(tree, ignore_errors=True)

    def push(self) -> str:
        """Puts what was built in the branch's place, on origin first, then here: why
        the one here was not moved, '' when it was."""
        state = self.under_way()
        if state.status != BUILT:
            raise git.GitError("the build is not finished: nothing to push yet")
        self.untouched()
        if git.tip(f"refs/heads/{self.into}", self.main) != state.here:
            raise git.GitError(
                f"{self.into} moved here since the build started: build again"
            )
        push_over(self.into, state.at, state.lease, self.main)
        kept = move(self.into, state.at, self.main)
        self.drop()
        return kept


def _merged(kept: tuple[str, str] | None) -> tuple[Entry, ...]:
    return ((*kept, "0"),) if kept else ()


def _taking(side: tuple[Entry, ...], path: str, gone: str) -> str:
    """A submodule's side of a conflict, and the command that settles for it."""
    if not side:
        return f"{gone}: `git update-index --force-remove {shlex.quote(path)}`"
    mode, blob, _ = side[0]
    told = shlex.quote(f"{mode},{blob},{path}")
    return f"at {blob[:12]}: `git update-index --cacheinfo {told}`"


def _unmerged(index: dict[str, tuple[Entry, ...]]) -> list[str]:
    return [p for p, found in index.items() if any(e[2] != "0" for e in found)]


# The branches, here and on origin


def on_origin(name: str, cwd: Path) -> tuple[str, list[str]]:
    """The commit that branch of origin is at, '' for no such branch, read with no ref
    moved, and the commits it had when this clone last read it and no longer has. Where
    a push goes to another address, it is the commit this clone last knew there."""
    ref, known = f"refs/heads/{name}", git.tip(git.tracking(name, cwd), cwd)
    if git.pushes_elsewhere(cwd):
        return known, []
    at = read([ref], ORIGIN, cwd).get(ref, "")
    return at, beyond(known, [at], cwd, merges=True) if known and at else []


def known_at(name: str, at: str, cwd: Path) -> str:
    """The command that has this clone know origin's branch to be at the commit."""
    return f"`git update-ref {shlex.quote(git.tracking(name, cwd))} {at}`"


def may_go_over(name: str, cwd: Path) -> str:
    """The commit that branch of origin is at, '' for no such branch: the one a push of
    the branch here is leased to. Refused when the push would drop commits the branch
    here never held, by its reflog, or could put back some that were removed there."""
    ref, kept = f"refs/heads/{name}", git.tracking(name, cwd)
    at, removed = on_origin(name, cwd)
    if not at and not git.known(kept, cwd):
        return ""
    if not at:
        raise git.GitError(
            f"{name} is gone from {ORIGIN}: `git update-ref -d {shlex.quote(kept)}` "
            f"lets a push make it again"
        )
    here, held = git.tip(ref, cwd), was_at(ref, cwd)
    dropped = beyond(at, [here, *held], cwd, merges=True)
    if not dropped and not removed:
        return at
    read_there = known_at(name, at, cwd)
    said = []
    if dropped and held:
        said.append(f"{name} has commits on {ORIGIN} that this one never held:")
    elif dropped:
        said.append(
            f"git keeps no reflog of {name}, which would tell whether it held these "
            f"commits of {ORIGIN}:"
        )
    said += [f"  {line}" for line in dropped]
    if removed:
        said.append(
            f"{name} no longer has on {ORIGIN} commits it had when last read here, not "
            f"to be put back, nor any copy of them rebased or amended here:"
        )
    said += [f"  {line}" for line in removed]
    said.append(f"{ORIGIN} is left as it is.")
    if dropped:
        said.append(
            f"{read_there}, then `git -c core.logAllRefUpdates=true reset --keep "
            f"{shlex.quote(kept)}`, takes in what it has. This one was at {here}: only "
            f"its commits never pushed are then to be put back on top."
        )
    else:
        said.append(
            f"Once this one holds none of them, {read_there} lets the push through."
        )
    raise git.GitError("\n".join(said))


def push_over(name: str, commit: str, lease: str, cwd: Path) -> None:
    """Pushes the commit as that branch of origin, only while origin still has it at
    `lease`, '' for no such branch."""
    ref = f"refs/heads/{name}"
    leased = f"--force-with-lease={ref}:{lease}"
    try:
        git.run(["push", "--quiet", leased, ORIGIN, f"{commit}:{ref}"], cwd)
    except git.GitError as error:
        if "stale info" not in str(error):
            raise
        raise git.GitError(
            f"{name} moved on {ORIGIN} meanwhile: left as it is, start again from what "
            f"it holds now"
        ) from None
    git.run(["update-ref", f"refs/remotes/{ORIGIN}/{name}", commit], cwd)


def move(name: str, commit: str, cwd: Path, *, tracked: bool = True) -> str:
    """Moves the branch of this clone to the commit, made when there is none, to follow
    origin's when `tracked`; why it was left where it is, '' when it was not."""
    ref = f"refs/heads/{name}"
    here = git.tip(ref, cwd)
    if here == commit:
        return ""
    places = [
        Path(entry[0].removeprefix("worktree "))
        for entry in git.worktrees(cwd)
        if f"branch {ref}" in entry
    ]
    try:
        if not places:
            git.run(["branch", "--quiet", "--no-track", "--force", name, commit], cwd)
            if tracked and not here:
                git.run(["config", f"branch.{name}.remote", ORIGIN], cwd)
                git.run(["config", f"branch.{name}.merge", ref], cwd)
            return ""
        tree = places[0]
        if not tree.is_dir():
            return f"its worktree {tree} is missing"
        if git.holds_changes(tree):
            return f"{tree} has changes pending"
        switch = ["switch", "--quiet", "--no-overwrite-ignore", "--no-track"]
        git.run([*switch, "-C", name, commit], tree)
    except git.GitError as error:
        # A post-checkout hook that fails does so once the branch is moved.
        return "" if git.tip(ref, cwd) == commit else str(error)
    return ""


@dataclass(frozen=True)
class Fork:
    """The fork's branches on origin: its default one, and the commit of each asked."""

    default: str
    tips: dict[str, str]


def default_and_held(names: Sequence[str], cwd: Path) -> tuple[str, set[str]]:
    """The default branch of origin, '' when it names none, and which of those branches
    it has."""
    asked = ["ls-remote", "--symref", ORIGIN, "HEAD"]
    listed = git.run([*asked, *(f"refs/heads/{name}" for name in names)], cwd)
    default, held = "", set()
    for line in listed.splitlines():
        told, _, ref = line.partition("\t")
        if told.startswith("ref: refs/heads/") and ref == "HEAD":
            default = told.removeprefix("ref: refs/heads/")
        held.add(ref.removeprefix("refs/heads/"))
    return default, held


def read_fork(names: Sequence[str], cwd: Path) -> Fork:
    """Fetches those branches of origin and its default one, those it has."""
    default, held = default_and_held(names, cwd)
    wanted = [name for name in names if name in held]
    if default and default not in wanted:
        wanted.append(default)
    kept = f"refs/remotes/{ORIGIN}/"
    if wanted:
        refs = [f"+refs/heads/{name}:{kept}{name}" for name in wanted]
        git.fetch(refs[0], cwd, ORIGIN, *refs[1:])
    return Fork(default, {name: git.resolve(f"{kept}{name}", cwd) for name in wanted})


def own_tip(name: str, on_origin: str, cwd: Path) -> str:
    """The commit of the fork's own branch, '' for none: the one, here or on origin,
    that has the other."""
    here = git.tip(f"refs/heads/{name}", cwd)
    if not here or not on_origin or git.holds(on_origin, here, cwd):
        return on_origin or here
    if git.holds(here, on_origin, cwd):
        return here
    raise git.GitError(f"{name} and {ORIGIN}'s have diverged: settle them first")


def fetch_heads(refs: dict[int, str], cwd: Path) -> dict[int, str]:
    """The last commit of each change request of upstream, by its number, fetched by
    the ref upstream keeps it under."""
    if not refs:
        return {}
    asked = [f"+{ref}:{PULLS}/{number}" for number, ref in refs.items()]
    git.fetch(asked[0], cwd, UPSTREAM, *asked[1:])
    return {number: git.resolve(f"{PULLS}/{number}", cwd) for number in refs}


def fetch_local(names: dict[int, str], cwd: Path) -> dict[int, str]:
    """The last commit of each local change request, by its number, fetched by its
    branch on origin."""
    if not names:
        return {}
    kept = {n: f"{PULLS}/{numbers.written(n)}" for n in names}
    asked = [f"+refs/heads/{name}:{kept[n]}" for n, name in names.items()]
    git.fetch(asked[0], cwd, ORIGIN, *asked[1:])
    return {n: git.resolve(ref, cwd) for n, ref in kept.items()}


def read(refs: Collection[str], remote: str, cwd: Path) -> dict[str, str]:
    """The commit of each of those refs of the remote, or here for '', those it has,
    fetched with no ref moved; again when one was rewritten meanwhile."""
    if not remote:
        return {ref: git.resolve(ref, cwd) for ref in refs if git.known(ref, cwd)}
    if not refs:
        return {}
    held: dict[str, str] = {}
    for _ in range(READS):
        listed = git.run(["ls-remote", remote, *refs], cwd).splitlines()
        told = {ref: sha for sha, _, ref in (line.partition("\t") for line in listed)}
        held = {ref: told[ref] for ref in refs if ref in told}
        if held:
            first, *more = held
            git.fetch(first, cwd, remote, "--refmap=", *more)
        if all(git.known(sha, cwd) for sha in held.values()):
            break
    return {ref: git.resolve(sha, cwd) for ref, sha in held.items()}


def fetch_targets(names: Collection[str], cwd: Path) -> dict[str, str]:
    """The last commit of those branches of upstream, those it has, fetched."""
    if not names:
        return {}
    refs = {f"refs/heads/{name}": name for name in sorted(names)}
    listed = git.run(["ls-remote", UPSTREAM, *refs], cwd).split()
    kept = {
        name: f"refs/remotes/{UPSTREAM}/{name}"
        for ref, name in refs.items()
        if ref in listed
    }
    if kept:
        asked = [f"+refs/heads/{name}:{to}" for name, to in kept.items()]
        git.fetch(asked[0], cwd, UPSTREAM, *asked[1:])
    return {name: git.resolve(to, cwd) for name, to in kept.items()}


def were_at(own: str, base: str, cwd: Path) -> list[str]:
    """What upstream's default branch and the fork's own one were at, here."""
    refs = [f"refs/remotes/{UPSTREAM}/{base}"]
    refs += [f"refs/heads/{own}", f"refs/remotes/{ORIGIN}/{own}"]
    return [*dict.fromkeys(sha for ref in refs for sha in was_at(ref, cwd))]


def beyond(
    commit: str, others: Sequence[str], cwd: Path, *, merges: bool = False
) -> list[str]:
    """The commits it holds and none of the others does, merges aside unless asked, the
    newest first, one line each."""
    log = ["log", "-z", "--no-show-signature", "--format=%h %s"]
    log += [] if merges else ["--no-merges"]
    return git.run([*log, commit, "--not", *others], cwd).split("\0")[:-1]
