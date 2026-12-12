from __future__ import annotations

import argparse
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pacenotes import gh
from pacenotes.commands.labels import of_template
from pacenotes.schema import (
    KIND_LABELS,
    PRIORITY_LABELS,
    STATUS_PREFIX,
    current_name,
    kind_of,
)
from pacenotes.sections import fill, parse
from pacenotes.templates import body_for, marked, said

FIELDS = "number,title,labels,body"


def quoted(text: str) -> str:
    return "\n".join(f"> {line}" if line else ">" for line in text.splitlines())


def _issues(repo: str | None, numbers: list[int]) -> list[Mapping[str, Any]]:
    if numbers:
        return [
            gh.run_json(["issue", "view", str(n), "--json", FIELDS], repo)
            for n in numbers
        ]
    found: list[Mapping[str, Any]] = gh.run_json(
        ["issue", "list", "--state", "open", "--limit", "500", "--json", FIELDS], repo
    )
    return found


def step(
    repo: str | None,
    lang: str | None,
    kind: str | None,
    numbers: list[int],
    apply: bool,
    given: Mapping[int, list[str]] | None = None,
) -> int:
    """Shows the issues to rewrite on a template and, with `apply`, rewrites them: the
    template of their kind, their text kept, quoted, in its context. `given`: the
    labels a mapping gives each issue, in a plan that has not given them yet. Returns
    how many are to rewrite."""
    todo = 0
    for item in _issues(repo, numbers):
        number, title = int(item["number"]), str(item["title"])
        body = str(item.get("body") or "").replace("\r\n", "\n")
        labels = [str(label["name"]) for label in item.get("labels", [])]
        labels += [x for x in (given or {}).get(number, []) if x not in labels]
        if marked(body) or parse(body)[1]:
            print(f"= #{number} already on a template: {title}")
            continue
        chosen = kind or kind_of(labels)
        if chosen is None:
            print(
                f"? #{number} has no kind label, skipped "
                f"(pacenotes set {number} --kind …): {title}"
            )
            continue
        todo += 1
        template, template_labels, _ = body_for(chosen, lang, Path.cwd(), repo)
        language = said(template, "a language it does not say")
        print(f"+ #{number} on the {chosen} template, in {language}: {title}")
        if not apply:
            continue
        new_body = (
            fill(template, {"context": quoted(body)}) if body.strip() else template
        )
        has_status = any(label.startswith(STATUS_PREFIX) for label in labels)
        has_kind = any(label in KIND_LABELS.values() for label in labels)
        has_priority = any(
            current_name(label) in PRIORITY_LABELS for label in item.get("labels", [])
        )
        add = [
            label
            for label in of_template(template_labels, repo, prioritized=has_priority)
            if label not in labels
            and not (label.startswith(STATUS_PREFIX) and has_status)
            and not (label in KIND_LABELS.values() and has_kind)
        ]
        # Labels first: an issue on a template is never adopted again.
        if add:
            try:
                gh.run(
                    ["issue", "edit", str(number), "--add-label", ",".join(add)], repo
                )
            except gh.GhError as error:
                raise gh.missing_label_hint(error) from None
        gh.edit_body(number, new_body, repo)
    return todo


def run(args: argparse.Namespace) -> int:
    if not args.numbers and not args.all:
        raise gh.GhError("name the issues to adopt, or --all for every open one")
    if (
        step(args.repo, args.lang, args.kind, args.numbers, args.apply)
        and not args.apply
    ):
        print("Run again with --apply to rewrite these issues (+).")
    return 0
