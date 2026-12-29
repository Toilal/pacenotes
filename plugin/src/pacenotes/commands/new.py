from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pacenotes.acceptance import prepared
from pacenotes.commands.labels import of_template, writable
from pacenotes.host import WAITS_ON, Host, HostError, need
from pacenotes.links import link_sections
from pacenotes.schema import (
    PRIORITY_PREFIX,
    SIZE_PREFIX,
)
from pacenotes.sections import fill, read_fills
from pacenotes.templates import Inherits, body_for


def run(args: argparse.Namespace, host: Host) -> int:
    fills = read_fills(args.fill or [])
    if args.blocked_by:
        need(host, WAITS_ON, "--blocked-by")
    inherits = Inherits(host.inherited)
    body, labels, _ = body_for(
        args.kind, args.lang, Path.cwd(), args.repo, host.layout, inherits
    )
    contents = link_sections(
        prepared(body, fills),
        host.links,
        host,
        args.repo,
        Path.cwd(),
    )
    body = fill(body, contents)
    wanted = [
        *of_template(labels, host, prioritized=bool(args.priority)),
        *([f"{PRIORITY_PREFIX}{args.priority}"] if args.priority else []),
        *([f"{SIZE_PREFIX}{args.size}"] if args.size else []),
        *(args.label or []),
    ]
    unique, why = writable(host, list(dict.fromkeys(wanted)))
    if why:
        sys.stderr.write(f"pacenotes: {why}\n")
    opened = host.open_issue(args.title, body, unique)
    number, url = opened.number, opened.url
    if args.json:
        print(json.dumps({"number": number, "url": url, "labels": unique}))
    else:
        print(f"#{number} {url}")
    if args.blocked_by:
        try:
            host.wait_on(number, add=args.blocked_by)
        except HostError as error:
            raise HostError(
                f"#{number} is opened, not its links: {error} "
                f"(pacenotes set {number} --blocked-by …)"
            ) from None
    return 0
