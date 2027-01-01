"""The name of an issue's branch and worktree: the branch of its open pull request,
where its work goes on, else `<kind>-<number>-<description>`. In contribution mode, only
the user's own pull request counts: those of others are said. Given a pull request, its
branch and what it takes to work on it."""

from __future__ import annotations

import argparse
import re
import shlex
import sys
import unicodedata
from collections.abc import Collection
from pathlib import Path

from pacenotes import contribution, git, integration, local, numbers, sessions
from pacenotes.commands import pr
from pacenotes.config import NONE, REVIEW_MODE, TURNED_OFF, for_checkout
from pacenotes.host import OPEN, ChangeRequest, Host, HostError
from pacenotes.issues import Issue
from pacenotes.models import native_review
from pacenotes.numbers import named_issue, slug, typed

PREFIXES = {"feature": "feat", "bug": "bug", "tech": "tech"}
# What Claude Code takes for the name of a worktree.
LONGEST = 64


# Letters with no accent to drop that are spelled in ASCII all the same.
SPELLED = str.maketrans(
    {"œ": "oe", "æ": "ae", "ß": "ss", "ø": "o", "ł": "l", "đ": "d", "ð": "d", "þ": "th"}
)


def words(text: str) -> list[str]:
    """The words of a text, lowercase and without accents; any other character that
    is not an ASCII letter or digit separates two."""
    split = unicodedata.normalize("NFKD", text.lower().translate(SPELLED))
    bare = "".join(c for c in split if not unicodedata.combining(c))
    return re.findall(r"[a-z0-9]+", bare)


def name(prefix: str, number: int, batch: bool, description: list[str]) -> str:
    """The name, its description cut between two words to fit."""
    found = f"{prefix}-{slug(number)}" + ("-batch" if batch else "")
    for word in description:
        if len(found) + 1 + len(word) > LONGEST:
            break
        found += f"-{word}"
    return found


def _linked(item: Issue, host: Host) -> list[ChangeRequest]:
    """The change requests of this repository that close the issue."""
    return [host.change_request(number) for number in item.closed_by]


def _going_on(opened: list[ChangeRequest]) -> ChangeRequest | None:
    """The one of an issue's open change requests its work goes on with."""
    return max(opened, key=lambda p: (not p.from_fork, p.number), default=None)


def named_for(number: int) -> re.Pattern[str]:
    """A branch named for the issue in any kind, with or without the `worktree-`
    Claude Code puts before a worktree's."""
    kinds = "|".join(PREFIXES.values())
    return re.compile(rf"(worktree-)?({kinds})-{slug(number)}(-.*)?")


def _unsettled(number: int) -> list[str]:
    """The branches, here or on origin as last fetched, named for the issue in any kind,
    with or without the `worktree-` Claude Code puts before a worktree's."""
    try:
        listed = git.run(
            [
                "for-each-ref",
                "--format=%(refname)",
                "refs/heads",
                "refs/remotes/origin",
            ],
            Path.cwd(),
        )
    except git.GitError:
        return []
    own = named_for(number)
    names = {re.sub(r"^refs/(heads|remotes/origin)/", "", n) for n in listed.split()}
    return sorted(n for n in names if own.fullmatch(n))


def _closed(pull: ChangeRequest, host: Host) -> int | None:
    """The first open issue whose work goes on with the change request, None when it
    closes none. One of the fork alone is closed once its change request is ready,
    which is then still worked on."""
    for number in pull.closes:
        issue = host.issue(number)
        if issue.state != OPEN and number > 0:
            continue
        found = _going_on([p for p in _linked(issue, host) if p.state == OPEN])
        if found and found.number == pull.number:
            return number
    return None


def _against(head: str, base: str, root: Path) -> list[str]:
    """What is said of the branch on origin: the commit it is at, then the commits
    removed there since this clone last read it and how to go on without them; with
    none, what `_lacked` says."""
    origin, removed = integration.on_origin(head, root)
    if not origin and git.pushes_elsewhere(root):
        way = git.reading(head, root)
        return [f"origin/{head}: not known here where a push goes, {way} reads it"]
    at = f"origin/{head}: " + (f"at {origin}" if origin else "no such branch there")
    if not removed:
        return [at, *_lacked(head, origin, base, root)]
    told = (
        f"origin/{head}: {len(removed)} commit(s) it had when last read here and no "
        f"longer has, removed there, not to be put back:"
    )
    way = (
        f"once {head} here holds none of them, nor any copy, "
        f"{integration.known_at(head, origin, root)} lets an update go on"
    )
    return [at, told, *(f"  {line}" for line in removed), way]


def _there(head: str, how: str, commits: list[str]) -> list[str]:
    """What is said of commits that origin's branch has and the one here lacks."""
    told = f"origin/{head}: {len(commits)} commit(s) there that {head} {how}:"
    return [told, *(f"  {line}" for line in commits)] if commits else []


def _lacked(head: str, origin: str, base: str, root: Path) -> list[str]:
    """What is said of the commits the branch has here, which neither origin's, at
    `origin`, '' when it has none, nor its base does; with none, of those that origin's
    has: the ones it never held, then the ones dropped here, which its base lacks."""
    here = git.tip(f"refs/heads/{head}", root)
    if not here:
        return []
    found = integration.beyond(here, [*filter(None, [origin]), base], root, merges=True)
    if not found:
        held = [here, *integration.was_at(f"refs/heads/{head}", root)]
        theirs = integration.beyond(origin, held, root, merges=True) if origin else []
        kept = [here, base]
        lacked = integration.beyond(origin, kept, root, merges=True) if origin else []
        dropped = [line for line in lacked if line not in theirs]
        never = "never held here, to take in before anything else"
        once = "held and dropped here, which a push would take off"
        return _there(head, never, theirs) + _there(head, once, dropped)
    told = f"{head}: {len(found)} commit(s) here that origin/{head} lacks"
    if not origin or git.holds(here, origin, root):
        told += ", which a push would publish:"
    else:
        told += f", and origin/{head} has some this one lacks, the two have diverged:"
    return [told, *(f"  {line}" for line in found)]


def _targets(one: ChangeRequest, other: ChangeRequest, default: str) -> bool:
    """Whether one targets the branch of the other. The default branch of another
    repository often has the name of this one's, and is another."""
    return one.base == other.head and not (other.from_fork and other.head == default)


def _heads(
    mine: Collection[ChangeRequest], host: Host, remote: str, root: Path
) -> dict[int, str]:
    """The last commit of each of the user's change requests, of those that have one."""
    source = {p.number: f"refs/heads/{p.head}" for p in mine if not p.from_fork}
    other = {p.number: host.head_ref(p.number) for p in mine if p.from_fork}
    ours = integration.read({*source.values()}, remote and contribution.ORIGIN, root)
    theirs = integration.read({*other.values()}, remote, root)
    heads = {n: ours[ref] for n, ref in source.items() if ref in ours}
    return heads | {n: theirs[ref] for n, ref in other.items() if ref in theirs}


def _refuse_tied(pull: ChangeRequest, host: Host, root: Path) -> None:
    """Refuses a change request tied to another open one of the user's: updated alone,
    it could lose commits or keep old copies of them, and nothing sure tells which of
    the two is built on the other. One from a default branch ties none: no update
    rewrites that branch."""
    default = host.settings().default_branch
    kept = {default, pr.fork_default(host)}
    mine = {
        p.number: p
        for p in host.my_change_requests()
        if p.from_fork or p.head not in kept
    }
    if mode := contribution.at(root) if host.fork else None:
        mine |= local.of_fork(host, mode, root)
    if not mine.keys() - {pull.number}:
        return
    up = git.upstream(default, root)
    remote = contribution.base_remote(root) if git.has_remote(root) else ""
    heads = _heads(mine.values(), host, remote, root)
    bases = {p.base for p in mine.values()} - {default, ""}
    refs = {base: f"refs/heads/{base}" for base in bases}
    read = integration.read({*refs.values()}, remote, root)
    targets = {base: read[ref] for base, ref in refs.items() if ref in read}
    pulls = {n: mine[n] for n in heads}
    every = integration.branches(pulls, mine, {}, heads, up, targets, root)
    found = {branch.item.number: branch for branch in every}
    ties = []
    for n, other in sorted(mine.items()):
        if n == pull.number:
            continue
        named = numbers.written(n) if n < 0 else host.words.of(n)
        if _targets(pull, other, default):
            ties.append(f"it targets the branch of {named}")
        elif _targets(other, pull, default):
            ties.append(f"{named} targets its branch")
        elif not {n, pull.number} <= found.keys():
            ties.append(f"nothing tells if it shares commits with {named}")
        elif integration.tied(found[pull.number], found[n]):
            ties.append(f"it shares commits with {named}")
    if ties:
        raise HostError(
            f"{host.words.of(pull.number)} is left as it is, yours to update: "
            f"{', '.join(ties)}"
        )


def _freed(gone: sessions.Worktree) -> str:
    """What has git let go of the branch of a worktree whose folder is gone."""
    unlock = f"`git worktree unlock {shlex.quote(str(gone.folder))}`, then "
    return f"{unlock if gone.locked else ''}`git worktree prune`"


def _of_request(args: argparse.Namespace, host: Host) -> int:
    """The branch of the user's change request, where it is checked out, how it stands
    against origin's, its base and what its work goes by. The ref this clone keeps of it
    is left as it was: it tells the push which commits were removed from origin."""
    if len(args.numbers) > 1 or args.desc is not None or args.kind or args.new:
        raise HostError("--pr takes one number and no other option")
    pull = pr.own_request(args.numbers[0], host)
    root, head, base = Path.cwd(), pull.head, pull.base
    _refuse_tied(pull, host, root)
    here = git.known(f"refs/heads/{head}", root)
    said = [f"{head}: {'here' if here else 'not here yet'}, checked out nowhere"]
    trees = sessions.worktrees(root)
    folders = [w.folder for w in trees if w.present and w.branch == head]
    gone = [w for w in trees if not w.present and w.branch == head]
    if folders:
        said = [f"{head}: checked out in {', '.join(map(str, folders))}"]
    elif gone:
        said = [
            f"{head}: held by the worktree {w.folder}, which is gone: {_freed(w)} "
            f"frees it"
            for w in gone
        ]
    named = host.words.of(pull.number)
    issue = _closed(pull, host)
    if git.has_remote(root):
        if base == host.settings().default_branch:
            base = git.fetched_base(base, root)
        else:
            base = git.fetched_commit(base, root)
        said += _against(head, base, root)
    said.append(f"its base: {pull.base}, {base}")
    if issue is not None:
        said.append(
            f"{named} closes {named_issue(issue)}: its work goes on by that issue"
        )
        return _told(head, said)
    said.append(f"{named} closes no open issue of its own: its work goes on by --pr")
    config = for_checkout(None)
    native = TURNED_OFF
    if config.get(REVIEW_MODE) != NONE:
        level = str(config.get("review.native.next.M"))
        native = native_review(config, args.assistant, level, f"{base}...HEAD")
    said.append(f"native review: {native}")
    return _told(head, said)


def _told(head: str, said: list[str]) -> int:
    print(head)
    sys.stderr.write("".join(f"{line}\n" for line in said))
    return 0


def run(args: argparse.Namespace, host: Host) -> int:
    if args.change_request:
        return _of_request(args, host)
    first = args.numbers[0]
    issue = host.issue(first)
    opened = [p for p in _linked(issue, host) if p.state == OPEN]
    pull = _going_on(opened)
    others = opened if host.fork and pull and pull.from_fork else []
    if pull and not others:
        if pull.from_fork:
            sys.stderr.write(
                f"pacenotes: {named_issue(first)}'s "
                f"{host.words.named(pull.number)} is on a fork's "
                "branch, not one of this repository\n"
            )
            return 1
        print(pull.head)
        sys.stderr.write(
            f"the branch of {named_issue(first)}'s open "
            f"{host.words.named(pull.number)}: "
            "its work goes on there\n"
        )
        return 0
    for other in sorted(others, key=lambda p: p.number):
        sys.stderr.write(
            f"{named_issue(first)} has an open {host.words.change_request} that is "
            "not yours: "
            f"{host.words.sign}{other.number}, {other.url}\n"
        )
    kind = args.kind or issue.kind
    if kind not in PREFIXES:
        sys.stderr.write(
            f"pacenotes: {named_issue(first)} has no kind label: "
            f"pacenotes set {typed(first)} --kind feature|bug|tech, or --kind here\n"
        )
        return 1
    unsettled = _unsettled(first)
    if unsettled and not args.new:
        request = host.words.change_request
        none = (
            f"you have no open {request} for {named_issue(first)}"
            if others
            else f"{named_issue(first)} has no open {request}"
        )
        sys.stderr.write(
            f"pacenotes: {none}, but branches named for it: "
            f"{', '.join(unsettled)}; whether their work goes on is yours to tell "
            "(over: --new)\n"
        )
        return 1
    text = issue.title if args.desc is None else args.desc
    found = name(PREFIXES[kind], first, len(args.numbers) > 1, words(text))
    if found in unsettled or f"worktree-{found}" in unsettled:
        sys.stderr.write(f"pacenotes: a branch is named {found} already: other words\n")
        return 1
    print(found)
    return 0
