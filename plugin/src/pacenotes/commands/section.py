from __future__ import annotations

import argparse
from pathlib import Path

from pacenotes.acceptance import prepared
from pacenotes.host import Host
from pacenotes.links import UNLINKED_SECTIONS, link_sections, unlinked
from pacenotes.sections import SectionError, fill, find, parse, read_fills
from pacenotes.templates import Inherits, sections_of


def _state(section_empty: bool, checked: tuple[int, int]) -> str:
    done, boxes = checked
    if boxes:
        return f"{done}/{boxes} checked"
    return "empty" if section_empty else "filled"


def run(args: argparse.Namespace, host: Host) -> int:
    issue = host.issue(args.number)
    body = issue.body
    addresses = host.links(issue.url)
    _, sections = parse(body)
    if not sections:
        raise SectionError(
            f"#{args.number} has no pacenotes section anchors: "
            f"`pacenotes adopt {args.number} --lang LANG --apply` puts it on a template"
        )
    if args.fill:
        contents = link_sections(
            prepared(body, read_fills(args.fill)),
            lambda: addresses,
            host,
            args.repo,
            Path.cwd(),
        )
        template = sections_of(
            body,
            issue.labels,
            Path.cwd(),
            args.repo,
            host.layout,
            Inherits(host.inherited),
        )
        host.edit_body(args.number, fill(body, contents, template))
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
    print(
        content if args.id in UNLINKED_SECTIONS else unlinked(content, addresses.home)
    )
    return 0
