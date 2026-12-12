from __future__ import annotations

import argparse
import json

from pacenotes import gh
from pacenotes.issues import Issue


def run(args: argparse.Namespace) -> int:
    found = gh.run_json(
        [
            "issue",
            "list",
            "--state",
            "all",
            "--search",
            " ".join(args.words),
            "--limit",
            str(args.limit),
            "--json",
            "number,title,state,labels,url,blockedBy",
        ],
        args.repo,
    )
    rows = []
    for item in found:
        issue = Issue.from_gh(item)
        rows.append(
            {
                **issue.as_json(),
                "state": str(item.get("state", "")).lower(),
            }
        )
    if args.json:
        print(json.dumps(rows, ensure_ascii=False))
        return 0
    if not rows:
        print("no issue found")
    for row in rows:
        status = row["status"] or "-"
        print(f"#{row['number']} {row['state']} {status} {row['title']}")
    return 0
