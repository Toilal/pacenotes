from __future__ import annotations

import argparse
import json
from pathlib import Path

from pacenotes import gh
from pacenotes.acceptance import prepared
from pacenotes.commands.labels import of_template
from pacenotes.schema import (
    PRIORITY_PREFIX,
    SIZE_PREFIX,
)
from pacenotes.sections import fill, read_fills
from pacenotes.templates import body_for


def run(args: argparse.Namespace) -> int:
    body, labels, _ = body_for(args.kind, args.lang, Path.cwd(), args.repo)
    body = fill(body, prepared(body, read_fills(args.fill or [])))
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
        if args.blocked_by:
            create += ["--blocked-by", ",".join(map(str, args.blocked_by))]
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
