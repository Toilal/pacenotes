"""The comments pacenotes keeps on an issue: one of each kind per author, found by
its anchor and updated in place."""

from __future__ import annotations

from typing import Any

from pacenotes import gh


def own(item: dict[str, Any], anchor: str) -> dict[str, Any] | None:
    """The last comment carrying `anchor` that the user wrote."""
    found = [
        comment
        for comment in item.get("comments", [])
        if comment.get("viewerDidAuthor") and anchor in str(comment.get("body"))
    ]
    return found[-1] if found else None


def upsert(
    number: int, repo: str | None, anchor: str, body: str, item: dict[str, Any]
) -> tuple[str, bool]:
    """Writes `body` into the user's comment carrying `anchor`, or posts it: its url,
    and whether it was updated."""
    existing = own(item, anchor)
    with gh.body_file(body.rstrip("\n") + "\n") as path:
        if existing:
            url = str(existing["url"])
            comment_id = url.rsplit("issuecomment-", 1)[-1]
            gh.api(
                f"issues/comments/{comment_id}",
                repo,
                "-X",
                "PATCH",
                "-F",
                f"body=@{path}",
                "--silent",
            )
            return url, True
        out = gh.run(["issue", "comment", str(number), "--body-file", path], repo)
        return out.strip(), False
