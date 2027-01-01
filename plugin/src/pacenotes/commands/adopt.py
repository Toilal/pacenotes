from __future__ import annotations

import argparse
from collections.abc import Mapping
from pathlib import Path

from pacenotes import criteria_there
from pacenotes.commands.labels import of_template
from pacenotes.host import Host, HostError
from pacenotes.issues import Issue
from pacenotes.numbers import named_issue, typed
from pacenotes.schema import (
    KIND_LABELS,
    PRIORITY_LABELS,
    STATUS_LABELS,
    current_name,
    kind_of,
)
from pacenotes.sections import fill, parse
from pacenotes.templates import Inherits, body_for, marked, said


def quoted(text: str) -> str:
    return "\n".join(f"> {line}" if line else ">" for line in text.splitlines())


def _issues(host: Host, numbers: list[int]) -> list[Issue]:
    if numbers:
        return [host.issue(n) for n in numbers]
    return host.issues()


def step(
    host: Host,
    repo: str | None,
    lang: str | None,
    kind: str | None,
    numbers: list[int],
    apply: bool,
    given: Mapping[int, list[str]] | None = None,
    inherits: Inherits | None = None,
) -> int:
    """Shows the issues to rewrite on a template and, with `apply`, rewrites them: the
    template of their kind, their text kept, quoted, in its context. `given`: the
    labels a mapping gives each issue, in a plan that has not given them yet. Returns
    how many are to rewrite."""
    inherits = inherits or Inherits(host.inherited)
    todo = 0
    for item in _issues(host, numbers):
        number, title, body = item.number, item.title, item.body
        labels = [label.name for label in item.host_labels]
        labels += [x for x in (given or {}).get(number, []) if x not in labels]
        own, held = criteria_there.split(body) if host.fork else (body, None)
        if marked(body) or parse(own)[1]:
            print(f"= {named_issue(number)} already on a template: {title}")
            continue
        chosen = kind or kind_of(labels)
        if chosen is None:
            print(
                f"? {named_issue(number)} has no kind label, skipped "
                f"(pacenotes set {typed(number)} --kind …): {title}"
            )
            continue
        todo += 1
        template, template_labels, _ = body_for(
            chosen, lang, Path.cwd(), repo, host.layout, inherits
        )
        language = said(template, "a language it does not say")
        print(
            f"+ {named_issue(number)} on the {chosen} template, in {language}: {title}"
        )
        if not apply:
            continue
        new_body = fill(template, {"context": quoted(own)}) if own.strip() else template
        if held:
            new_body = criteria_there.filled(new_body, held.content)
        has_status = any(label.lower() in STATUS_LABELS for label in labels)
        has_kind = any(label in KIND_LABELS.values() for label in labels)
        has_priority = any(
            current_name(label) in PRIORITY_LABELS for label in item.host_labels
        )
        add = [
            label
            for label in of_template(template_labels, host, prioritized=has_priority)
            if label not in labels
            and not (label.lower() in STATUS_LABELS and has_status)
            and not (label in KIND_LABELS.values() and has_kind)
        ]
        # Labels first: an issue on a template is never adopted again.
        host.label(number, add=add)
        host.edit_body(number, new_body)
    return todo


def run(args: argparse.Namespace, host: Host) -> int:
    if not args.numbers and not args.all:
        raise HostError("name the issues to adopt, or --all for every open one")
    if (
        step(host, args.repo, args.lang, args.kind, args.numbers, args.apply)
        and not args.apply
    ):
        print("Run again with --apply to rewrite these issues (+).")
    return 0
