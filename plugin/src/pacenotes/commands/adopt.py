from __future__ import annotations

import argparse
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pacenotes import gh
from pacenotes.schema import KINDS as KIND_LABELS
from pacenotes.schema import STATUS_PREFIX
from pacenotes.sections import fill, parse
from pacenotes.templates import MARKER, TEMPLATE_FOR_KIND_LABEL, body_for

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
    repo: str | None, lang: str, kind: str | None, numbers: list[int], apply: bool
) -> int:
    """Shows the issues to rewrite on a template and, with `apply`, rewrites them: the
    template of their kind, their text kept, quoted, in its context. Returns how many
    are to rewrite."""
    todo = 0
    for item in _issues(repo, numbers):
        number, title = int(item["number"]), str(item["title"])
        body = str(item.get("body") or "").replace("\r\n", "\n")
        labels = [str(label["name"]) for label in item.get("labels", [])]
        if MARKER.search(body) or parse(body)[1]:
            print(f"= #{number} already on a template: {title}")
            continue
        chosen = kind or next(
            (
                TEMPLATE_FOR_KIND_LABEL[x]
                for x in labels
                if x in TEMPLATE_FOR_KIND_LABEL
            ),
            None,
        )
        if chosen is None:
            print(
                f"? #{number} has no kind label, skipped "
                f"(pacenotes set {number} --kind …): {title}"
            )
            continue
        todo += 1
        print(f"+ #{number} on the {chosen} template: {title}")
        if not apply:
            continue
        template, template_labels, _ = body_for(chosen, lang, Path.cwd())
        new_body = (
            fill(template, {"context": quoted(body)}) if body.strip() else template
        )
        has_status = any(label.startswith(STATUS_PREFIX) for label in labels)
        has_kind = any(label in KIND_LABELS for label in labels)
        add = [
            label
            for label in template_labels
            if label not in labels
            and not (label.startswith(STATUS_PREFIX) and has_status)
            and not (label in KIND_LABELS and has_kind)
        ]
        extra = ["--add-label", ",".join(add)] if add else []
        try:
            gh.edit_body(number, new_body, repo, *extra)
        except gh.GhError as error:
            raise gh.missing_label_hint(error) from None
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
