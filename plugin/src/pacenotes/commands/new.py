from __future__ import annotations

import argparse
import json
from pathlib import Path

from pacenotes import gh
from pacenotes.acceptance import prepared
from pacenotes.schema import (
    OLD_NAMES,
    PRIORITY_LABELS,
    PRIORITY_PREFIX,
    SIZE_PREFIX,
    current_name,
)
from pacenotes.sections import fill, read_fills
from pacenotes.templates import body_for


def _of_template(
    labels: list[str], priority: str | None, repo: str | None
) -> list[str]:
    """A template's labels, by the names the repository has for them, without its
    priority when another is given."""
    if any(name in OLD_NAMES for name in labels):
        found = gh.run_json(
            ["label", "list", "--limit", "500", "--json", "name,description"], repo
        )
        there = {str(label["name"]): current_name(label) for label in found}
    else:
        there = {}
    kept = [name if name in there else OLD_NAMES.get(name, name) for name in labels]
    if priority:
        return [x for x in kept if there.get(x, x) not in PRIORITY_LABELS]
    return kept


def run(args: argparse.Namespace) -> int:
    body, labels, _ = body_for(args.kind, args.lang, Path.cwd(), args.repo)
    body = fill(body, prepared(body, read_fills(args.fill or [])))
    wanted = [
        *_of_template(labels, args.priority, args.repo),
        *([f"{PRIORITY_PREFIX}{args.priority}"] if args.priority else []),
        *([f"{SIZE_PREFIX}{args.size}"] if args.size else []),
        *(args.label or []),
    ]
    unique = list(dict.fromkeys(wanted))
    with gh.body_file(body) as path:
        create = ["issue", "create", "--title", args.title, "--body-file", path]
        if unique:
            create += ["--label", ",".join(unique)]
        try:
            url = gh.run(create, args.repo).strip().splitlines()[-1]
        except gh.GhError as error:
            raise gh.missing_label_hint(error) from None
    number = int(url.rstrip("/").rsplit("/", 1)[-1])
    if args.json:
        print(json.dumps({"number": number, "url": url, "labels": unique}))
    else:
        print(f"#{number} {url}")
    return 0
