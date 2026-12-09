from __future__ import annotations

import argparse
import os
import tempfile
from pathlib import Path

from pacenotes import gh
from pacenotes.sections import SectionError, find, parse, replace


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
            f"#{args.number} has no pacenotes section anchors: edit its body whole"
        )
    if args.id is None:
        width = max(len(section.id) for section in sections)
        for section in sections:
            state = _state(section.empty, section.checked)
            print(f"{section.id.ljust(width)}  {state}")
        return 0
    if args.set is None:
        print(find(sections, args.id).content)
        return 0
    content = Path(args.set).read_text(encoding="utf-8")
    updated = replace(body, args.id, content)
    handle, path = tempfile.mkstemp(prefix="pacenotes-", suffix=".md")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(updated)
        gh.run(["issue", "edit", str(args.number), "--body-file", path], args.repo)
    finally:
        os.unlink(path)
    print(f"#{args.number}: {args.id} updated")
    return 0
