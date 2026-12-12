from __future__ import annotations

import argparse
import json

from pacenotes import gh
from pacenotes.config import for_checkout
from pacenotes.issues import FIELDS, Issue, held, ranked, with_status


def _line(issue: Issue) -> str:
    columns = (
        f"#{issue.number}",
        issue.status or "-",
        f"priority:{issue.priority}" if issue.priority else "-",
        issue.kind or "-",
        f"size:{issue.size}" if issue.size else "-",
    )
    widths = (6, 8, 15, 14, 7)
    cells = "  ".join(
        cell.ljust(width) for cell, width in zip(columns, widths, strict=True)
    )
    waits = f" (waits on {', '.join(issue.waits_on)})" if issue.waits_on else ""
    return f"  {cells}  {issue.title}{waits}"


def run(args: argparse.Namespace) -> int:
    items = gh.run_json(
        ["issue", "list", "--state", "open", "--limit", "500", "--json", FIELDS],
        args.repo,
    )
    issues = [Issue.from_gh(item) for item in items]
    limit = (
        args.limit
        if args.limit is not None
        else for_checkout(args.repo).get("next.limit")
    )
    best = ranked(issues)[: max(limit, 0)]
    doing = with_status(issues, "doing")
    blocked = held(issues)
    if args.json:
        print(
            json.dumps(
                {
                    "next": [issue.as_json() for issue in best],
                    "doing": [issue.as_json() for issue in doing],
                    "blocked": [issue.as_json() for issue in blocked],
                },
                indent=2,
            )
        )
        return 0
    if best:
        print("Next (ready first, then by priority, bugs first, smaller, older):")
        for issue in best:
            print(_line(issue))
    else:
        print("No open issue to take.")
    for title, group in (("Being built:", doing), ("Blocked:", blocked)):
        if group:
            print(title)
            for issue in group:
                print(_line(issue))
    return 0
