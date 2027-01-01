from __future__ import annotations

import argparse
import json

from pacenotes.host import Host
from pacenotes.numbers import named_issue


def run(args: argparse.Namespace, host: Host) -> int:
    found = host.issues(closed=True, words=" ".join(args.words), limit=args.limit)
    rows = [{**issue.as_json(), "state": issue.state} for issue in found]
    if args.json:
        print(json.dumps(rows, ensure_ascii=False))
        return 0
    if not rows:
        print("no issue found")
    for row in rows:
        status = row["status"] or "-"
        print(f"{named_issue(row['number'])} {row['state']} {status} {row['title']}")
    return 0
