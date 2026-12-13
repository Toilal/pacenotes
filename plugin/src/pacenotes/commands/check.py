from __future__ import annotations

import argparse
from pathlib import Path

from pacenotes import hosts
from pacenotes.commands.set import describe, relabel
from pacenotes.host import Host
from pacenotes.sections import SectionError, checks, tick


def run(args: argparse.Namespace, host: Host) -> int:
    hosts.refuse_other(args.repo, Path.cwd())
    if not args.items and not args.all:
        raise SectionError("name the boxes to tick, or --all")
    body = host.issue(args.number).body
    updated = tick(body, None if args.all else args.items, not args.uncheck)
    if updated != body:
        host.edit_body(args.number, updated)
    boxes = checks(updated)
    unticked = [box for box, ticked in boxes if not ticked]
    done = len(boxes) - len(unticked)
    left = f", unticked: {', '.join(unticked)}" if unticked else ", all ticked"
    if boxes:
        print(f"#{args.number}: readiness {done}/{len(boxes)}{left}")
    else:
        print(f"#{args.number}: no readiness box in its template")
    if args.ready:
        print(describe(args.number, relabel(host, args.number, status="ready")))
    return 0
