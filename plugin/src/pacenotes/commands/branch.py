"""The name of an issue's branch and worktree: the branch of its open pull request,
where its work goes on, else `<kind>-<number>-<description>`."""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

from pacenotes import gh, git, review_place
from pacenotes.commands import pr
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


def _linked(item: dict[str, Any], repo: str | None) -> list[dict[str, Any]]:
    """The pull requests of this repository that close the issue."""
    home = str(item["url"]).rsplit("/issues/", 1)[0] + "/pull/"
    return [
        pr.pull_request(int(reference["number"]), repo)
        for reference in item.get(review_place.CLOSED_BY) or []
        if str(reference["url"]).startswith(home)
    ]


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
    kinds = "|".join(PREFIXES.values())
    own = re.compile(rf"(worktree-)?({kinds})-{number}(-.*)?")
    names = {re.sub(r"^refs/(heads|remotes/origin)/", "", n) for n in listed.split()}
    return sorted(n for n in names if own.fullmatch(n))


def run(args: argparse.Namespace) -> int:
    first = args.numbers[0]
    fields = f"number,title,labels,url,{review_place.CLOSED_BY}"
    item = gh.run_json(["issue", "view", str(first), "--json", fields], args.repo)
    opened = [p for p in _linked(item, args.repo) if p["state"] == "OPEN"]
    pull = max(opened, key=lambda p: int(p["number"]), default=None)
    if pull:
        if pull.get("isCrossRepository"):
            sys.stderr.write(
                f"pacenotes: #{first}'s pull request #{pull['number']} is on a fork's "
                "branch, not one of this repository\n"
            )
            return 1
        print(pull["headRefName"])
        sys.stderr.write(
            f"the branch of #{first}'s open pull request #{pull['number']}: "
            "its work goes on there\n"
        )
        return 0
    issue = Issue.from_gh(item)
    if issue.kind not in PREFIXES:
        sys.stderr.write(
            f"pacenotes: #{first} has no kind label: "
            f"pacenotes set {first} --kind feature|bug|tech\n"
        )
        return 1
    unsettled = _unsettled(first)
    if unsettled and not args.new:
        sys.stderr.write(
            f"pacenotes: #{first} has no open pull request, but branches named for it: "
            f"{', '.join(unsettled)}; whether their work goes on is yours to tell "
            "(over: --new)\n"
        )
        return 1
    text = issue.title if args.desc is None else args.desc
    found = name(PREFIXES[issue.kind], first, len(args.numbers) > 1, words(text))
    if found in unsettled or f"worktree-{found}" in unsettled:
        sys.stderr.write(f"pacenotes: a branch is named {found} already: other words\n")
        return 1
    print(found)
    return 0
