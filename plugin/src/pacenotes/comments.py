"""The comments pacenotes keeps on a pull request: one of each kind per author, found
by its anchor and updated in place."""

from __future__ import annotations

from collections.abc import Iterable

from pacenotes import gh
from pacenotes.issues import Comment


def own(comments: Iterable[Comment], anchor: str) -> Comment | None:
    """The last comment of the user that starts with `anchor`."""
    found = [c for c in comments if c.own and c.body.startswith(anchor)]
    return found[-1] if found else None


def _path(comment: Comment) -> str:
    return f"issues/comments/{comment.url.rsplit('issuecomment-', 1)[-1]}"


def upsert(
    number: int, comments: Iterable[Comment], anchor: str, body: str, repo: str | None
) -> str:
    """Writes `body` into the user's comment carrying `anchor`, or posts it on pull
    request `number`: its url."""
    existing = own(comments, anchor)
    with gh.body_file(body.rstrip("\n") + "\n") as path:
        if existing:
            patch = ["-X", "PATCH", "-F", f"body=@{path}", "--silent"]
            gh.api(_path(existing), repo, *patch)
            return existing.url
        post = ["pr", "comment", str(number), "--body-file", path]
        return gh.run(post, repo).strip()


def delete(comment: Comment, repo: str | None) -> None:
    gh.api(_path(comment), repo, "-X", "DELETE", "--silent")
