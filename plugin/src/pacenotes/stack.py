"""The base branches of a fork, `stack/12-13`: upstream's default branch and one merge
commit for each change request a change needs, built as the integration branch is
(`integration`), but only here."""

from __future__ import annotations

import re
import shlex
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, replace
from itertools import chain
from pathlib import Path

from pacenotes import git, integration, numbers
from pacenotes.contribution import ORIGIN, STACK, UPSTREAM
from pacenotes.integration import Build, Entry, Item, Known, Merge, State

PREFIX = "stack/"
FOLDER = Path(".pacenotes") / "stack"
COMMAND = "pacenotes stack"
CONFLICT = re.compile(
    rb"^(<{7,} [^\n]*\n)(.*?)(^\|{7,} [^\n]*\n.*?)?(^={7,}\r?\n)(.*?)(?=^>{7,} )",
    re.M | re.S,
)
SIDES = {"2": "3", "3": "2"}
INTO = re.compile(rf"Merge .+ into ({STACK.pattern})")


def named(given: Collection[int]) -> str:
    """The base branch of those change requests: upstream's first, lowest first."""
    return PREFIX + "-".join(
        numbers.written(n) for n in sorted(given, key=numbers.place)
    )


def gathered(name: str) -> set[int]:
    """The change requests a base branch is named by."""
    found = re.findall(rf"({numbers.LOCAL})?(\d+)", name.removeprefix(PREFIX))
    return {numbers.of(local, number) for local, number in found}


def heads(cwd: Path) -> dict[str, str]:
    """The branches here and the commit each is at."""
    listed = git.run(
        ["for-each-ref", "--format=%(objectname) %(refname)", "refs/heads"], cwd
    )
    told = (line.split(" ", 1) for line in listed.splitlines())
    return {ref.removeprefix("refs/heads/"): sha for sha, ref in told}


@dataclass(frozen=True)
class Asked:
    """The change requests a change needs, `given`, those of them still `opened`, and
    what tells the number any of them has `now`: another once proposed upstream or taken
    back to the fork, None once it is merged or closed."""

    given: frozenset[int]
    opened: frozenset[int]
    now: Callable[[int], int | None]

    @property
    def base(self) -> str:
        """The base branch, '' when upstream has the code of them all."""
        return named(self.opened) if self.opened else ""

    def was(self, name: str) -> bool:
        """Whether that base branch is the one of this change, as it was named before
        some of its change requests were merged, closed or numbered again: those of it
        still open are the same."""
        if name == self.base or not STACK.fullmatch(name):
            return False
        named_by = gathered(name)
        left = {n if n in self.opened else self.now(n) for n in named_by} - {None}
        return left == self.opened and bool((named_by | left) & self.given)

    def former(self, cwd: Path) -> list[str]:
        """The base branches here that this one replaces."""
        return [name for name in heads(cwd) if self.was(name)]


class BaseBuild(Build):
    """The build of a base branch, in the main checkout's `.pacenotes/stack/`, which
    knows what was settled in those it replaces too."""

    place = FOLDER
    command = COMMAND
    refs = "refs/pacenotes/stack"

    def __init__(
        self, main: Path, sign: str, base: str = "", former: Sequence[str] = ()
    ) -> None:
        super().__init__(main, base, "a branch of their own", sign)
        self.former = former
        if self.state:
            self.into = named({item.number for item in self.state.items})

    def survey(self, state: State, known: Known) -> tuple[list[Merge], list[list[str]]]:
        """The merges of the base branches replaced, then of this one, and the commits
        of this one, which alone is overwritten, that are not `known`."""
        here = heads(self.main)
        names = [*self.former, *([self.into] * bool(state.here))]
        merges = [
            merge
            for name in names
            for merge in integration.merges_of(here[name], state.base, name, self.main)
        ]
        tips = [state.here] * bool(state.here)
        return merges, integration.unfound(tips, known, merges, self.main)

    def _learn(
        self, merges: Sequence[Merge], state: State, *, last: bool = False
    ) -> None:
        """A change request upstream merged is then on the first side of a conflict,
        wherever it was before: each one settled is known from both sides."""
        super()._learn(merges, state, last=last)
        turned = [
            replace(
                fix,
                number=None,
                was=_turned(fix.was),
                text=self._blob(_swapped(git.blob(fix.text, self.tree)))
                if fix.text
                else "",
            )
            for fix in state.fixes
            if fix.conflicted
        ]
        state.fixes = [*turned, *state.fixes]

    def _lost(self, commits: Sequence[str]) -> git.GitError:
        told = "\n".join(f"  {line}" for line in listed(commits, self.main))
        return git.GitError(
            f"{self.into} holds commits found nowhere else, which a rebuild would "
            f"lose:\n{told}\nNothing was changed: take each (`git cherry-pick`) to the "
            f"pull request or the change it belongs to, or, when none is of use, "
            f"`git branch -D` what holds them"
        )

    def put(self) -> str:
        """Puts what was built in the branch's place, here alone; why it was not, ''
        when it was."""
        state = self.under_way()
        self.untouched()
        here = git.tip(f"refs/heads/{self.into}", self.main)
        if here not in (state.here, state.at):
            raise git.GitError(
                f"{self.into} moved since the build started: `{COMMAND} --abort`, then "
                f"build it again"
            )
        why = integration.move(self.into, state.at, self.main, tracked=False)
        if not why:
            self.drop()
        return why


def _turned(entries: tuple[Entry, ...]) -> tuple[Entry, ...]:
    """A path in conflict, as git's index has it with its two sides the other way."""
    sides = [(mode, blob, SIDES.get(stage, stage)) for mode, blob, stage in entries]
    return tuple(sorted(sides, key=lambda entry: entry[2]))


def _swapped(marked: bytes) -> bytes:
    """A file with its conflicts marked, their two sides the other way."""
    return CONFLICT.sub(rb"\1\5\3\4\2", marked)


def listed(commits: Sequence[str], cwd: Path) -> list[str]:
    return [f"{sha[:12]} {git.subject(sha, cwd)}" for sha in commits]


def alone(name: str, found: Known, up: str, cwd: Path) -> list[str]:
    """The commits that only this base branch has."""
    tip = git.tip(f"refs/heads/{name}", cwd)
    merges = integration.merges_of(tip, up, name, cwd)
    left = integration.unfound([tip], found, merges, cwd)
    return [line[0] for line in left if len(line) != 3]


def up_to_date(here: str, name: str, state: State, cwd: Path) -> bool:
    """Whether the base branch, at `here`, is what that build would make."""
    if not here:
        return False
    built = integration.chain(here, state.base, name, cwd)
    return built.whole and (built.base, built.items) == (state.base, state.items)


def known(items: Sequence[Item], up: str, default: str, cwd: Path) -> Known:
    """Where the commits of a base branch may be found: upstream, the change requests,
    what their branches were at, and any other branch, here or on origin."""
    before = [
        sha
        for ref in (
            f"refs/remotes/{UPSTREAM}/{default}",
            *(f"refs/remotes/{ORIGIN}/{item.name}" for item in items),
        )
        for sha in integration.was_at(ref, cwd)
    ]
    others = [sha for name, sha in heads(cwd).items() if not STACK.fullmatch(name)]
    asked = ["for-each-ref", "--format=%(objectname)", f"refs/remotes/{ORIGIN}"]
    others += git.run(asked, cwd).split()
    return Known([up, *(item.commit for item in items)], [*before, *others])


@dataclass(frozen=True)
class Change:
    """A branch made from a base branch that was replaced: `old`, its last merge into
    that one, after which the commits are its own."""

    name: str
    old: str


def made_from(
    asked: Asked, commit: str, apart: Collection[str], up: str, cwd: Path
) -> list[Change]:
    """The branches here made from an earlier build of the base, now at `commit`."""
    log = ["log", "--no-show-signature", "--first-parent", "--merges"]
    found = []
    for name, tip in heads(cwd).items():
        if name in apart or STACK.fullmatch(name) or git.holds(tip, commit, cwd):
            continue
        for line in git.run([*log, "--format=%H %s", tip, f"^{up}"], cwd).splitlines():
            sha, subject = line.split(" ", 1)
            into = INTO.fullmatch(subject)
            if into is None:
                continue
            if into[1] == asked.base or asked.was(into[1]):
                found.append(Change(name, sha))
            break
    return found


def to_move(
    changes: Sequence[Change], onto: str, apart: Collection[str], up: str, cwd: Path
) -> tuple[list[str], list[str]]:
    """The commands that take each change onto the base with its own commits alone, one
    built on another onto that one, to run in that order; and what is said of those
    left to the user: a merge made since brought in others' commits, which a rebase
    would make again, as it would those shared with a branch nothing tells the place
    of."""
    here = {
        name: sha
        for name, sha in heads(cwd).items()
        if name not in apart and not STACK.fullmatch(name)
    }
    folders = {
        entry[2].removeprefix("branch refs/heads/"): entry[0].removeprefix("worktree ")
        for entry in git.worktrees(cwd)
        if len(entry) > 2 and entry[2].startswith("branch ")
    }
    own = {c.name: _commits(here[c.name], c.old, cwd) for c in changes}
    every = {name: _commits(tip, up, cwd) for name, tip in here.items()}
    written = git.written({*chain(*own.values(), *every.values())}, cwd)
    origins = {
        name: {written[sha][:2] for sha in commits} for name, commits in every.items()
    }
    commands: list[str] = []
    by_hand: dict[str, str] = {}
    placed: list[str] = []
    for change in sorted(changes, key=lambda c: (len(own[c.name]), c.name)):
        name, old = change.name, change.old
        tip = here[name]
        below = [n for n in placed if here[n] in own[name] or here[n] == tip]
        on = below[-1] if below else ""
        placed.append(name)
        mine = {written[sha][:2] for sha in own[name]}
        sharing = [
            other
            for other in here
            if mine & origins[other]
            and tip not in every[other]
            and here[other] not in own[name]
        ]
        if git.run(["rev-list", "--merges", tip, f"^{old}"], cwd):
            by_hand[name] = (
                f"merges made since its base, {old[:12]}, brought in commits that are "
                f"not its own"
            )
        elif sharing:
            by_hand[name] = (
                f"it shares commits with {', '.join(sharing)}, and nothing sure tells "
                f"which is built on the other"
            )
        elif on in by_hand:
            by_hand[name] = f"it is built on {on}, to move first"
        else:
            there = folders.get(name)
            at = ["-C", there] if there and Path(there) != git.top(cwd) else []
            to, start = (on, here[on]) if on else (onto, old)
            commands.append(
                shlex.join(["git", *at, "rebase", "--onto", to, start, name])
            )
    return commands, [f"{name}: {why}" for name, why in by_hand.items()]


def _commits(tip: str, start: str, cwd: Path) -> set[str]:
    """Merges aside."""
    return {*git.run(["rev-list", "--no-merges", tip, f"^{start}"], cwd).split()}
