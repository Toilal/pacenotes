from __future__ import annotations

import argparse

from pacenotes import gh
from pacenotes.commands.set import describe, relabel
from pacenotes.sections import SectionError, checks, tick


def run(args: argparse.Namespace) -> int:
    if not args.items and not args.all:
        raise SectionError("name the boxes to tick, or --all")
    body = str(
        gh.run_json(["issue", "view", str(args.number), "--json", "body"], args.repo)[
            "body"
        ]
    ).replace("\r\n", "\n")
    updated = tick(body, None if args.all else args.items, not args.uncheck)
    if updated != body:
        gh.edit_body(args.number, updated, args.repo)
    boxes = checks(updated)
    unticked = [box for box, ticked in boxes if not ticked]
    done = len(boxes) - len(unticked)
    left = f", unticked: {', '.join(unticked)}" if unticked else ", all ticked"
    if boxes:
        print(f"#{args.number}: readiness {done}/{len(boxes)}{left}")
    else:
        print(f"#{args.number}: no readiness box in its template")
    if args.ready:
        print(describe(args.number, relabel(args.number, args.repo, status="ready")))
    return 0
