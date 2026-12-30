"""The name of an issue's branch and worktree: the branch of its open pull request,
where its work goes on, else `<kind>-<number>-<description>`. In contribution mode, only
the user's own pull request counts: those of others are said. Given a pull request, its
branch and what it takes to work on it."""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from collections.abc import Collection, Sequence
from dataclasses import replace
from pathlib import Path

from pacenotes import contribution, git, integration, sessions
from pacenotes.commands import pr
from pacenotes.config import NONE, REVIEW_MODE, TURNED_OFF, for_checkout
from pacenotes.host import OPEN, ChangeRequest, Host, HostError
from pacenotes.integration import Branch
from pacenotes.issues import Issue
from pacenotes.models import native_review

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
    found = f"{prefix}-{number}" + ("-batch" if batch else "")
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
    return re.compile(rf"(worktree-)?({kinds})-{number}(-.*)?")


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
    closes none."""
    for number in pull.closes:
        issue = host.issue(number)
        if issue.state != OPEN:
            continue
        found = _going_on([p for p in _linked(issue, host) if p.state == OPEN])
        if found and found.number == pull.number:
            return number
    return None


def _lacked(head: str, origin: str, base: str, root: Path) -> list[str]:
    """What is said of the commits the branch has here, which neither origin's, at
    `origin`, '' when it has none, nor its base does."""
    here = git.tip(f"refs/heads/{head}", root)
    if not here:
        return []
    found = integration.beyond(here, [*filter(None, [origin]), base], root, merges=True)
    if not found:
        return []
    told = f"{head}: {len(found)} commit(s) here that origin/{head} lacks"
    if not origin or git.holds(here, origin, root):
        told += ", which a push would publish:"
    else:
        told += f", and origin/{head} has some this one lacks, the two have diverged:"
    return [told, *(f"  {line}" for line in found)]


def _following(
    one: Branch,
    on: Collection[int],
    every: Sequence[Branch],
    under: dict[int, list[int]],
    away: Collection[int],
    up: str,
    host: Host,
    root: Path,
) -> tuple[str, str]:
    """How a change request built on those follows them once they are updated: what is
    said of it, and the ref to move it onto, '' when it cannot; `away`, those whose
    branch is in another repository."""
    found = {branch.item.number: branch for branch in every}
    first = [i.number for i in integration.ordered([found[n].item for n in on], under)]
    top = found[first[-1]].item
    named = ", ".join(map(host.words.of, first))
    if {*first} & {*away}:
        return f"{named}, not all of this repository: it cannot follow them", ""
    if {*first} - {top.number, *under[top.number]}:
        return f"{named}, not built on one another: it cannot follow them", ""
    start = integration.own_start(one, [found[n] for n in on], up, root)
    if not start:
        return f"{named}, its own commits mixed with theirs: it cannot follow them", ""
    onto = f"origin/{top.name}" if git.has_remote(root) else top.name
    told = f"{named}, to update first: its own commits are those after {start}"
    return f"{told}, to move onto {onto}", onto


def _under(pull: ChangeRequest, host: Host, root: Path) -> tuple[list[str], str]:
    """What is said of the user's other open change requests whose commits this one
    holds, those to update before it, and the ref to move it onto, '' for none."""
    mine = {p.number: p for p in host.my_change_requests()}
    if len(mine) < 2:
        return [], ""
    default = host.settings().default_branch
    up, remote = git.upstream(default, root), ""
    source = {n: f"refs/heads/{p.head}" for n, p in mine.items() if not p.from_fork}
    other = {n: host.head_ref(n) for n, p in mine.items() if p.from_fork}
    bases = {p.base: f"refs/heads/{p.base}" for p in mine.values() if p.base != default}
    if git.has_remote(root):
        remote = contribution.base_remote(root)
    ours = integration.read({*source.values()}, remote and contribution.ORIGIN, root)
    theirs = integration.read({*other.values(), *bases.values()}, remote, root)
    heads = {n: ours[ref] for n, ref in source.items() if ref in ours}
    heads |= {n: theirs[ref] for n, ref in other.items() if ref in theirs}
    heads = {n: sha for n, sha in heads.items() if not git.holds(up, sha, root)}
    if pull.number not in heads:
        return [], ""
    pulls = {
        n: replace(mine[n], base="" if mine[n].base == default else mine[n].base)
        for n in heads
    }
    targets = {base: theirs[ref] for base, ref in bases.items() if ref in theirs}
    every = integration.branches(pulls, mine, {}, heads, up, targets, root)
    under = integration.below(every)
    one = next(b for b in every if b.item.number == pull.number)
    named, on = host.words.of(pull.number), under[pull.number]
    said, onto = [], ""

    if on:
        told, onto = _following(one, on, every, under, other, up, host, root)
        said.append(f"{named} is built on {told}")
    for n in integration.unsure(one, every, under):
        both = {*on, n, *under[n]} - {pull.number}
        told, _ = _following(one, both, every, under, other, up, host, root)
        said.append(
            f"{named} shares commits with {host.words.of(n)}, and nothing tells which "
            f"is built on the other, if any is; were it this one, it is on {told}"
        )
    return said, onto


def _of_request(args: argparse.Namespace, host: Host) -> int:
    """The branch of the user's change request, where it is checked out, what it has
    here that origin lacks, the others it is built on, and what its work goes by. No ref
    of a branch an issue may be pushed from is fetched: that push goes over whatever was
    fetched last."""
    if len(args.numbers) > 1 or args.desc is not None or args.kind or args.new:
        raise HostError("--pr takes one number and no other option")
    pull = pr.own_request(args.numbers[0], host)
    root, head, base = Path.cwd(), pull.head, pull.base
    here = git.known(f"refs/heads/{head}", root)
    said = [f"{head}: {'here' if here else 'not here yet'}, checked out nowhere"]
    trees = sessions.worktrees(root)
    folders = [w.folder for w in trees if w.present and w.branch == head]
    if folders:
        said = [f"{head}: checked out in {', '.join(map(str, folders))}"]
    named = host.words.of(pull.number)
    issue = _closed(pull, host)
    if git.has_remote(root):
        if issue is None:
            ref = f"refs/remotes/origin/{head}"
            git.fetch(f"+refs/heads/{head}:{ref}", root)
            origin = git.resolve(ref, root)
            said.append(f"origin/{head}: at {origin}")
        else:
            ref = f"refs/heads/{head}"
            origin = integration.read([ref], contribution.ORIGIN, root).get(ref, "")
        if base == host.settings().default_branch:
            base = git.fetched_base(base, root)
        else:
            base = git.fetched_commit(base, root)
        said += _lacked(head, origin, base, root)
    under, onto = _under(pull, host, root)
    said += under
    if issue is not None:
        said.append(f"{named} closes #{issue}: its work goes on by that issue")
        return _told(head, said)
    said.append(f"its base: {pull.base}, {base}")
    said.append(f"{named} closes no open issue of its own: its work goes on by --pr")
    config = for_checkout(None)
    native = TURNED_OFF
    if config.get(REVIEW_MODE) != NONE:
        level = str(config.get("review.native.next.M"))
        native = native_review(config, args.assistant, level, f"{onto or base}...HEAD")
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
                f"pacenotes: #{first}'s {host.words.named(pull.number)} is on a fork's "
                "branch, not one of this repository\n"
            )
            return 1
        print(pull.head)
        sys.stderr.write(
            f"the branch of #{first}'s open {host.words.named(pull.number)}: "
            "its work goes on there\n"
        )
        return 0
    for other in sorted(others, key=lambda p: p.number):
        sys.stderr.write(
            f"#{first} has an open {host.words.change_request} that is not yours: "
            f"{host.words.sign}{other.number}, {other.url}\n"
        )
    kind = args.kind or issue.kind
    if kind not in PREFIXES:
        sys.stderr.write(
            f"pacenotes: #{first} has no kind label: "
            f"pacenotes set {first} --kind feature|bug|tech, or --kind here\n"
        )
        return 1
    unsettled = _unsettled(first)
    if unsettled and not args.new:
        request = host.words.change_request
        none = (
            f"you have no open {request} for #{first}"
            if others
            else f"#{first} has no open {request}"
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
