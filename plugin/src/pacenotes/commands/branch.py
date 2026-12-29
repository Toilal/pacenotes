"""The name of an issue's branch and worktree: the branch of its open pull request,
where its work goes on, else `<kind>-<number>-<description>`. In contribution mode, only
the user's own pull request counts: those of others are said."""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from pathlib import Path

from pacenotes import git
from pacenotes.host import OPEN, ChangeRequest, Host
from pacenotes.issues import Issue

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


def run(args: argparse.Namespace, host: Host) -> int:
    first = args.numbers[0]
    issue = host.issue(first)
    opened = [p for p in _linked(issue, host) if p.state == OPEN]
    pull = max(opened, key=lambda p: (not p.from_fork, p.number), default=None)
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
