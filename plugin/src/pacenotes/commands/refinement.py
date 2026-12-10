from __future__ import annotations

import argparse
from pathlib import Path

from pacenotes import comments, gh
from pacenotes.sections import REFINEMENT


def run(args: argparse.Namespace) -> int:
    text = Path(args.file).read_text(encoding="utf-8").strip("\n")
    body = text if REFINEMENT in text else f"{REFINEMENT}\n{text}"
    item = gh.run_json(
        ["issue", "view", str(args.number), "--json", "comments"], args.repo
    )
    url, updated = comments.upsert(args.number, args.repo, REFINEMENT, body, item)
    print(f"#{args.number}: refinement {'updated' if updated else 'posted'} {url}")
    return 0
