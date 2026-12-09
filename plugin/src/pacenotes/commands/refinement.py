from __future__ import annotations

import argparse
from pathlib import Path

from pacenotes import gh
from pacenotes.sections import REFINEMENT


def run(args: argparse.Namespace) -> int:
    text = Path(args.file).read_text(encoding="utf-8").strip("\n")
    body = text if REFINEMENT in text else f"{REFINEMENT}\n{text}"
    item = gh.run_json(
        ["issue", "view", str(args.number), "--json", "comments"], args.repo
    )
    own = [
        comment
        for comment in item.get("comments", [])
        if comment.get("viewerDidAuthor") and REFINEMENT in str(comment.get("body"))
    ]
    with gh.body_file(body + "\n") as path:
        if own:
            url = str(own[-1]["url"])
            comment_id = url.rsplit("issuecomment-", 1)[-1]
            gh.api(
                f"issues/comments/{comment_id}",
                args.repo,
                "-X",
                "PATCH",
                "-F",
                f"body=@{path}",
                "--silent",
            )
            print(f"#{args.number}: refinement updated {url}")
        else:
            out = gh.run(
                ["issue", "comment", str(args.number), "--body-file", path], args.repo
            )
            print(f"#{args.number}: refinement posted {out.strip()}")
    return 0
