from __future__ import annotations

import argparse

from pacenotes import gh
from pacenotes.acceptance import prepared
from pacenotes.sections import SectionError, fill, find, parse, read_fills


def _state(section_empty: bool, checked: tuple[int, int]) -> str:
    done, boxes = checked
    if boxes:
        return f"{done}/{boxes} checked"
    return "empty" if section_empty else "filled"


def run(args: argparse.Namespace) -> int:
    body = str(
        gh.run_json(["issue", "view", str(args.number), "--json", "body"], args.repo)[
            "body"
        ]
    ).replace("\r\n", "\n")
    _, sections = parse(body)
    if not sections:
        raise SectionError(
            f"#{args.number} has no pacenotes section anchors: "
            f"`pacenotes adopt {args.number} --lang LANG --apply` puts it on a template"
        )
    if args.fill:
        contents = prepared(body, read_fills(args.fill))
        gh.edit_body(args.number, fill(body, contents), args.repo)
        names = ", ".join(pair.partition("=")[0] for pair in args.fill)
        print(f"#{args.number}: {names} updated")
        return 0
    if args.id is None:
        width = max(len(section.id) for section in sections)
        for section in sections:
            print(
                f"{section.id.ljust(width)}  {_state(section.empty, section.checked)}"
            )
        return 0
    print(find(sections, args.id).content)
    return 0
