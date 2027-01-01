from __future__ import annotations

import argparse
from pathlib import Path

from pacenotes import criteria_there, local
from pacenotes.acceptance import ACCEPTANCE, prepared
from pacenotes.host import Host
from pacenotes.links import UNLINKED_SECTIONS, link_sections, unlinked
from pacenotes.numbers import named_issue, typed
from pacenotes.sections import SectionError, fill, find, parse, read_fills
from pacenotes.templates import Inherits, sections_of, with_section


def _state(section_empty: bool, checked: tuple[int, int]) -> str:
    done, boxes = checked
    if boxes:
        return f"{done}/{boxes} checked"
    return "empty" if section_empty else "filled"


def run(args: argparse.Namespace, host: Host) -> int:
    fills = read_fills(args.fill) if args.fill else {}
    issue = host.issue(args.number)
    body = issue.body
    addresses = host.links(issue.url)
    _, sections = parse(body)
    alone = host.fork and criteria_there.split(body)[1] is not None
    if not sections or (alone and set(fills) - {ACCEPTANCE}):
        raise SectionError(
            f"{named_issue(args.number)} has no pacenotes section anchors: "
            f"`pacenotes adopt {typed(args.number)} --lang LANG --apply` puts it "
            "on a template"
        )
    if args.fill:
        had = {section.id for section in sections}
        added = []
        for wanted in [wanted for wanted in fills if wanted not in had]:
            widened = with_section(body, issue.labels, wanted)
            if widened is not None:
                body = widened
                added.append(wanted)
        contents = link_sections(
            prepared(body, fills),
            lambda: addresses,
            local.text_host(host, issue),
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
        updated = [wanted for wanted in fills if wanted not in added]
        said = [
            f"{', '.join(ids)} {verb}"
            for ids, verb in ((added, "added"), (updated, "updated"))
            if ids
        ]
        print(f"{named_issue(args.number)}: {', '.join(said)}")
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
