from __future__ import annotations

import argparse
import json

from pacenotes import gh
from pacenotes.acceptance import (
    ACCEPTANCE,
    DEFERRED,
    PENDING,
    VERIFIED,
    AcceptanceError,
    blocking,
    mark,
    normalize,
    of_issue,
    read,
    render,
    summary,
)
from pacenotes.sections import find, parse, replace, without_hints
from pacenotes.templates import language_name, language_of


def run(args: argparse.Namespace) -> int:
    marks = {
        VERIFIED: args.proof,
        DEFERRED: args.defer,
        PENDING: "" if args.reset else None,
    }
    given = {status: note for status, note in marks.items() if note is not None}
    if args.ids and len(given) != 1:
        raise AcceptanceError(
            "say how the criteria stand: --proof TEXT, --defer HOW or --reset"
        )
    if given and not args.ids:
        raise AcceptanceError("name the criteria: AC-1 AC-2…")
    if args.format and given:
        raise AcceptanceError(
            "--format rewrites the section alone: mark criteria after"
        )
    body = str(
        gh.run_json(["issue", "view", str(args.number), "--json", "body"], args.repo)[
            "body"
        ]
        or ""
    ).replace("\r\n", "\n")
    present, criteria, malformed = of_issue(body)
    if not present:
        raise AcceptanceError(
            f"#{args.number} has no acceptance section: "
            f"`pacenotes adopt {args.number} --apply` puts it on a template"
        )
    if args.format and malformed:
        _, sections = parse(body)
        content = without_hints(find(sections, ACCEPTANCE).content)
        formatted = normalize(content, criteria)
        gh.edit_body(args.number, replace(body, ACCEPTANCE, formatted), args.repo)
        criteria, malformed = read(formatted)
    if args.ids:
        [(status, note)] = given.items()
        criteria = mark(criteria, args.ids, status, note)
        gh.edit_body(
            args.number, replace(body, ACCEPTANCE, render(criteria)), args.repo
        )
    if args.json:
        print(
            json.dumps(
                {
                    "criteria": [c.as_json() for c in criteria],
                    "malformed": malformed,
                    "blocking": blocking(present, criteria, malformed),
                },
                ensure_ascii=False,
            )
        )
        return 0
    print(f"#{args.number} {summary(criteria)}")
    print(f"language: {language_name(language_of(body))}")
    width = max((len(c.id) for c in criteria), default=0)
    for c in criteria:
        note = f"\n    {c.note}" if c.note else ""
        print(f"{c.id.ljust(width)}  {c.status:<8}  {c.text}{note}")
    for line in malformed:
        print(f"out of format: {line}")
    if malformed:
        print(
            f"pacenotes ac {args.number} --format puts each line in format, "
            "one criterion a line"
        )
    return 0
