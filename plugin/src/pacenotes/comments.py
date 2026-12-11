"""The comments pacenotes keeps on a pull request: one of each kind per author, found
by its anchor and updated in place."""

from __future__ import annotations

from typing import Any

from pacenotes import gh


def own(item: dict[str, Any], anchor: str) -> dict[str, Any] | None:
    """The last comment of the user that starts with `anchor`."""
    found = [
        comment
        for comment in item.get("comments", [])
        if comment.get("viewerDidAuthor")
        and str(comment.get("body")).startswith(anchor)
    ]
    return found[-1] if found else None


def _path(comment: dict[str, Any]) -> str:
    return f"issues/comments/{str(comment['url']).rsplit('issuecomment-', 1)[-1]}"


def upsert(pr: dict[str, Any], anchor: str, body: str, repo: str | None) -> str:
    """Writes `body` into the user's comment carrying `anchor`, or posts it: its url."""
    existing = own(pr, anchor)
    with gh.body_file(body.rstrip("\n") + "\n") as path:
        if existing:
            patch = ["-X", "PATCH", "-F", f"body=@{path}", "--silent"]
            gh.api(_path(existing), repo, *patch)
            return str(existing["url"])
        post = ["pr", "comment", str(pr["number"]), "--body-file", path]
        return gh.run(post, repo).strip()


def delete(comment: dict[str, Any], repo: str | None) -> None:
    gh.api(_path(comment), repo, "-X", "DELETE", "--silent")
