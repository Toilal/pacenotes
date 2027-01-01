from __future__ import annotations

import argparse

from pacenotes.acceptance import (
    ACCEPTANCE,
    AcceptanceError,
    adding_it,
    changed,
    of_issue,
    seal_of,
    sealing,
    with_seal,
)
from pacenotes.host import Host
from pacenotes.numbers import named_issue, typed
from pacenotes.sections import find, parse, replace


def run(args: argparse.Namespace, host: Host) -> int:
    issue = host.issue(args.number)
    body = issue.body
    present, criteria, malformed = of_issue(body)
    if not present:
        way = adding_it(args.number, body, issue.labels)
        raise AcceptanceError(
            f"{named_issue(args.number)} has no acceptance section: {way}"
        )
    if malformed:
        raise AcceptanceError(
            f"{named_issue(args.number)}: {len(malformed)} acceptance line(s) out "
            "of format: "
            f"`pacenotes ac {typed(args.number)} --format` first"
        )
    if not criteria:
        raise AcceptanceError(
            f"{named_issue(args.number)} has no acceptance criteria to seal"
        )
    before = seal_of(body)
    since = changed(before, criteria)
    if before is not None and not since:
        print(f"{named_issue(args.number)}: the criteria match their seal already")
        return 0
    _, sections = parse(body)
    content = with_seal(find(sections, ACCEPTANCE).content, sealing(criteria))
    host.edit_body(args.number, replace(body, ACCEPTANCE, content))
    ids = ", ".join(c.id for c in criteria)
    taken = f", taking in {since}" if since else ""
    print(f"{named_issue(args.number)}: criteria sealed, {ids}{taken}")
    return 0
