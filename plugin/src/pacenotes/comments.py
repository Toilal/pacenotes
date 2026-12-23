"""The comments pacenotes keeps on a change request: one of each kind per author, found
by its anchor and updated in place."""

from __future__ import annotations

from collections.abc import Iterable

from pacenotes.host import Host
from pacenotes.issues import Comment


def own(comments: Iterable[Comment], anchor: str) -> Comment | None:
    """The last comment of the user that starts with `anchor`."""
    found = [c for c in comments if c.own and c.body.startswith(anchor)]
    return found[-1] if found else None


def by_another(comments: Iterable[Comment], anchor: str) -> bool:
    """Whether someone other than the user has a comment that starts with `anchor`."""
    return any(not c.own and c.body.startswith(anchor) for c in comments)


def upsert(
    host: Host, number: int, comments: Iterable[Comment], anchor: str, body: str
) -> str:
    """Writes `body` into the user's comment carrying `anchor`, or posts it on change
    request `number`: its address."""
    existing = own(comments, anchor)
    text = body.rstrip("\n") + "\n"
    if existing:
        host.edit_comment(existing, text)
        return existing.url
    return host.comment(number, text)
