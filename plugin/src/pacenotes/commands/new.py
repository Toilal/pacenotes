from __future__ import annotations

import argparse
import json
from pathlib import Path

from pacenotes import gh
from pacenotes.acceptance import prepared
from pacenotes.commands.labels import of_template
from pacenotes.links import link_sections
from pacenotes.schema import (
    PRIORITY_PREFIX,
    SIZE_PREFIX,
)
from pacenotes.sections import fill, read_fills
from pacenotes.templates import body_for


def run(args: argparse.Namespace) -> int:
    body, labels, _ = body_for(args.kind, args.lang, Path.cwd(), args.repo)
    contents = link_sections(
        prepared(body, read_fills(args.fill or [])),
        lambda: gh.repo_url(args.repo),
        args.repo,
        Path.cwd(),
    )
    body = fill(body, contents)
    wanted = [
        *of_template(labels, args.repo, prioritized=bool(args.priority)),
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
    if args.blocked_by:
        blockers = ",".join(map(str, args.blocked_by))
        add = ["issue", "edit", str(number), "--add-blocked-by", blockers]
        try:
            gh.run(add, args.repo)
        except gh.GhError as error:
            raise gh.GhError(
                f"#{number} is opened, not its links: {error} "
                f"(pacenotes set {number} --blocked-by …)"
            ) from None
    return 0
