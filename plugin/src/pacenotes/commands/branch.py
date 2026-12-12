"""The name of an issue's branch and worktree: the branch its work already goes on, else
`<kind>-<number>-<description>`."""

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


def _started(prefix: str, number: int, done: set[str]) -> list[str]:
    """The branches, here or on origin, named for the issue by pacenotes, but those of
    its pull requests merged or closed: a worktree's, which Claude Code names with
    `worktree-` before, counts when its branch has no other name."""
    try:
        listed = git.run(
            [
                "for-each-ref",
                "--format=%(refname:short)",
                "refs/heads",
                "refs/remotes/origin",
            ],
            Path.cwd(),
        )
    except git.GitError:
        return []
    own = re.compile(rf"(worktree-)?{prefix}-{number}(-.*)?")
    names = {line.removeprefix("origin/") for line in listed.splitlines()}
    found = {n for n in names if own.fullmatch(n) and n not in done}
    return sorted(
        n
        for n in found
        if not (n.startswith("worktree-") and n.removeprefix("worktree-") in found)
    )


def run(args: argparse.Namespace) -> int:
    first = args.numbers[0]
    fields = f"number,title,labels,url,{review_place.CLOSED_BY}"
    item = gh.run_json(["issue", "view", str(first), "--json", fields], args.repo)
    pulls = _linked(item, args.repo)
    opened = [p for p in pulls if p["state"] == "OPEN"]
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
    done = {str(p.get("headRefName")) for p in pulls if p["state"] != "OPEN"}
    started = _started(PREFIXES[issue.kind], first, done)
    if len(started) > 1:
        sys.stderr.write(
            f"pacenotes: #{first} has several branches already: {', '.join(started)}\n"
        )
        return 1
    if started:
        print(started[0])
        sys.stderr.write(f"#{first}'s branch already: its work goes on there\n")
        return 0
    text = issue.title if args.desc is None else args.desc
    print(name(PREFIXES[issue.kind], first, len(args.numbers) > 1, words(text)))
    return 0
