from __future__ import annotations

import argparse
import json
from pathlib import Path

from pacenotes import inputs, local
from pacenotes.acceptance import ACCEPTANCE, prepared
from pacenotes.commands.labels import of_template
from pacenotes.description import whole, without_anchors
from pacenotes.host import WAITS_ON, Host, HostError, need
from pacenotes.links import link_sections
from pacenotes.numbers import named_issue, typed
from pacenotes.schema import (
    PRIORITY_PREFIX,
    SIZE_PREFIX,
)
from pacenotes.sections import Section, SectionError, fill, read_fills, render
from pacenotes.templates import (
    DEFAULT_LANG,
    KINDS,
    Inherits,
    asked,
    body_for,
    locale,
    locale_for,
)


def _on_template(
    args: argparse.Namespace, host: Host, fills: dict[str, str], code: Host
) -> tuple[str, list[str]]:
    """The text of the issue, its sections filled on the template of its kind, linked
    to what `code` holds, and the labels that one sets."""
    inherits = Inherits(host.inherited)
    body, labels, _ = body_for(
        args.kind, args.lang, Path.cwd(), args.repo, host.layout, inherits
    )
    contents = link_sections(
        prepared(body, fills),
        code.links,
        code,
        args.repo,
        Path.cwd(),
    )
    return fill(body, contents), labels


def _with_criteria(
    args: argparse.Namespace, host: Host, body: str, fills: dict[str, str]
) -> str:
    """The text followed by its acceptance section, which the host puts where that text
    has its own place for it."""
    title = locale(locale_for(asked(args.lang) or DEFAULT_LANG))
    words = title["sections"][ACCEPTANCE]["title"]
    criteria = prepared("", fills)
    written = link_sections(criteria, host.links, host, args.repo, Path.cwd())
    section = Section(ACCEPTANCE, f"## {words}", written[ACCEPTANCE])
    return render(body.rstrip() + "\n\n", [section])


def run(args: argparse.Namespace, host: Host) -> int:
    fills = read_fills(args.fill or [])
    if args.blocked_by:
        need(host, WAITS_ON, "--blocked-by")
    fork = local.own_fork(host, Path.cwd()) if args.local else None
    title = local.one_line(args.title) if fork else args.title
    if fork or host.uses_pacenotes():
        if args.body:
            raise SectionError(
                "--body gives the whole text of an issue only on an upstream that does "
                "not use pacenotes: here, --fill gives its sections"
            )
        body, labels = _on_template(args, host, fills, fork or host)
    else:
        if set(fills) - {ACCEPTANCE} or not args.body:
            raise SectionError(
                "upstream does not use pacenotes: `--body FILE` gives the whole text "
                "of the issue, on upstream's own template when it has one, and --fill "
                f"only its criteria, `{ACCEPTANCE}`"
            )
        body = without_anchors(whole(inputs.read(args.body, "--body"), "--body"))
        if fills:
            body = _with_criteria(args, host, body, fills)
        labels = list(KINDS[args.kind].labels)
    wanted = [
        *of_template(labels, host, prioritized=bool(args.priority)),
        *([f"{PRIORITY_PREFIX}{args.priority}"] if args.priority else []),
        *([f"{SIZE_PREFIX}{args.size}"] if args.size else []),
        *(args.label or []),
    ]
    unique = list(dict.fromkeys(wanted))
    if fork:
        opened = local.noted(host).open_own(title, body, unique)
    else:
        opened = host.open_issue(title, body, unique)
    number, url = opened.number, opened.url
    if args.json:
        name = {"name": named_issue(number)} if number < 0 else {}
        print(json.dumps({"number": number, **name, "url": url, "labels": unique}))
    else:
        print(f"{named_issue(number)} {url}")
    if args.blocked_by:
        try:
            host.wait_on(number, add=args.blocked_by)
        except HostError as error:
            raise HostError(
                f"{named_issue(number)} is opened, not its links: {error} "
                f"(pacenotes set {typed(number)} --blocked-by …)"
            ) from None
    return 0
