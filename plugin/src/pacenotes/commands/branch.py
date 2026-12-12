"""The name of an issue's branch and worktree: `<kind>-<number>-<description>`."""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata

from pacenotes import gh
from pacenotes.issues import Issue

PREFIXES = {"feature": "feat", "bug": "bug", "tech": "tech"}
# What Claude Code takes for the name of a worktree.
LONGEST = 64


def words(text: str) -> list[str]:
    """The words of a text, lowercase and without accents; any character that is not
    a letter or a digit separates two."""
    bare = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.findall(r"[a-z0-9]+", bare.lower())


def name(prefix: str, number: int, batch: bool, description: list[str]) -> str:
    """The name, its description cut between two words to fit."""
    found = f"{prefix}-{number}" + ("-batch" if batch else "")
    for word in description:
        if len(found) + 1 + len(word) > LONGEST:
            break
        found += f"-{word}"
    return found


def run(args: argparse.Namespace) -> int:
    first = args.numbers[0]
    item = gh.run_json(
        ["issue", "view", str(first), "--json", "number,title,labels,url"], args.repo
    )
    issue = Issue.from_gh(item)
    if issue.kind not in PREFIXES:
        sys.stderr.write(
            f"pacenotes: #{first} has no kind label: "
            f"pacenotes set {first} --kind feature|bug|tech\n"
        )
        return 1
    text = issue.title if args.desc is None else args.desc
    print(name(PREFIXES[issue.kind], first, len(args.numbers) > 1, words(text)))
    return 0
