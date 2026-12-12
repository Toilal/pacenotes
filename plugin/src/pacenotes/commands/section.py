from __future__ import annotations

import argparse
from pathlib import Path

from pacenotes import gh
from pacenotes.acceptance import prepared
from pacenotes.links import UNLINKED_SECTIONS, link_sections, unlinked
from pacenotes.schema import current_names
from pacenotes.sections import SectionError, fill, find, parse, read_fills
from pacenotes.templates import sections_of


def _state(section_empty: bool, checked: tuple[int, int]) -> str:
    done, boxes = checked
    if boxes:
        return f"{done}/{boxes} checked"
    return "empty" if section_empty else "filled"


def run(args: argparse.Namespace) -> int:
    item = gh.run_json(
        ["issue", "view", str(args.number), "--json", "body,labels,url"], args.repo
    )
    body = str(item["body"] or "").replace("\r\n", "\n")
    repo_url = str(item.get("url", "")).rsplit("/issues/", 1)[0]
    _, sections = parse(body)
    if not sections:
        raise SectionError(
            f"#{args.number} has no pacenotes section anchors: "
            f"`pacenotes adopt {args.number} --lang LANG --apply` puts it on a template"
        )
    if args.fill:
        contents = link_sections(
            prepared(body, read_fills(args.fill)),
            lambda: repo_url,
            args.repo,
            Path.cwd(),
        )
        labels = current_names(item.get("labels") or [])
        template = sections_of(body, labels, Path.cwd(), args.repo)
        gh.edit_body(args.number, fill(body, contents, template), args.repo)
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
    content = find(sections, args.id).content
    print(content if args.id in UNLINKED_SECTIONS else unlinked(content, repo_url))
    return 0
