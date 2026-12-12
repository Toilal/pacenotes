"""Where a review is kept: one comment of the pull request of its branch. One
still on the issue is read there, and taken off it once the pull request has it."""

from __future__ import annotations

from typing import Any

from pacenotes import comments, git
from pacenotes.commands import pr
from pacenotes.config import for_checkout
from pacenotes.description import closes
from pacenotes.github import comment_of
from pacenotes.issues import Comment, Issue
from pacenotes.review import Review, ReviewError
from pacenotes.review_comment import MARKER, of_comment

Place = Issue | dict[str, Any]


def pull_request(number: int, item: Issue, repo: str | None) -> dict[str, Any] | None:
    """The pull request that keeps the review of issue `number`: the one of the branch
    checked out here when it closes the issue, else the one the host links to the
    issue, the newest open one or the last merged one."""
    linked = set(item.closed_by)
    own = _of_branch(repo)
    if own and own["state"] != "CLOSED":
        if own["number"] in linked or closes(str(own.get("body") or ""), number):
            return own
    found = [pr.pull_request(n, repo) for n in linked]
    opened = [p for p in found if p["state"] == "OPEN"]
    merged = [p for p in found if p["state"] == "MERGED"]
    if opened:
        return max(opened, key=lambda p: int(p["number"]))
    return max(merged, key=lambda p: str(p["mergedAt"]), default=None)


def _of_branch(repo: str | None) -> dict[str, Any] | None:
    try:
        return pr.of_branch(repo)
    except git.GitError:
        return None


def issues(number: int, pull: dict[str, Any] | None) -> list[int]:
    """The issues that share the review: the one given first, then the others its pull
    request closes."""
    pulls = str((pull or {}).get("url")).rsplit("/pull/", 1)[0] + "/issues/"
    closed = [
        int(reference["number"])
        for reference in (pull or {}).get("closingIssuesReferences") or []
        if str(reference["url"]).startswith(pulls)
    ]
    return [number, *sorted(set(closed) - {number})]


def comments_of(place: Place | None) -> list[Comment]:
    if isinstance(place, Issue):
        return list(place.comments)
    return [comment_of(comment) for comment in (place or {}).get("comments") or []]


def kept_in(place: Place | None) -> Review | None:
    """The review in the comments of an issue or a pull request."""
    found = comments.own(comments_of(place), MARKER)
    return of_comment(found.body) if found else None


def write(place: Place, anchor: str, body: str, repo: str | None) -> str:
    """Writes `body` into the user's comment of the place carrying `anchor`, or posts
    it: its url."""
    number = place.number if isinstance(place, Issue) else int(place["number"])
    return comments.upsert(number, comments_of(place), anchor, body, repo)


def load(item: Issue, pull: dict[str, Any] | None, repo: str | None) -> Review:
    """The review, with as many passes as the configuration allows."""
    review = kept_in(pull) or kept_in(item) or Review()
    review.max_passes = int(for_checkout(repo).get("review.passes"))
    return review


def needed(number: int, pull: dict[str, Any] | None) -> dict[str, Any]:
    if pull is None:
        raise ReviewError(
            f"#{number} has no pull request to keep its review on: "
            f"`pacenotes pr {number}` opens it, or has the branch's own close the issue"
        )
    return pull


def differ(item: Issue, pull: dict[str, Any]) -> bool:
    """Whether the pull request has another review than the one still on the issue."""
    left, there = kept_in(item), kept_in(pull)
    return bool(left and there and left.to_json() != there.to_json())


def move(item: Issue, pull: dict[str, Any], repo: str | None) -> dict[str, Any]:
    """The pull request with the issue's review taken to it as it is. The issue's
    comment goes only once the pull request shows the same."""
    old = comments.own(item.comments, MARKER)
    if old is None:
        return pull
    if kept_in(pull) is None:
        write(pull, MARKER, old.body, repo)
        pull = pr.pull_request(int(pull["number"]), repo)
    if kept_in(pull) is None or differ(item, pull):
        raise ReviewError(
            f"the review is left on the issue: {pull['url']} does not show the same one"
        )
    comments.delete(old, repo)
    return pull
