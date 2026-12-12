"""Where a review is kept: one comment of the pull request of its branch. One
still on the issue is read there, and taken off it once the pull request has it."""

from __future__ import annotations

from typing import Any

from pacenotes import comments, git
from pacenotes.commands import pr
from pacenotes.config import for_checkout
from pacenotes.description import closes
from pacenotes.review import Review, ReviewError
from pacenotes.review_comment import MARKER, of_comment

CLOSED_BY = "closedByPullRequestsReferences"


def pull_request(
    number: int, item: dict[str, Any], repo: str | None
) -> dict[str, Any] | None:
    """The pull request that keeps the review of issue `number`: the one of the branch
    checked out here when it closes the issue, else the one GitHub links to the issue,
    the newest open one or the last merged one."""
    home = str(item.get("url")).rsplit("/issues/", 1)[0] + "/pull/"
    linked = {
        int(reference["number"])
        for reference in item.get(CLOSED_BY) or []
        if str(reference["url"]).startswith(home)
    }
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


def kept_in(place: dict[str, Any] | None) -> Review | None:
    """The review in the comments of an issue or a pull request."""
    found = comments.own(place or {}, MARKER)
    return of_comment(str(found["body"])) if found else None


def load(item: dict[str, Any], pull: dict[str, Any] | None, repo: str | None) -> Review:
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


def differ(item: dict[str, Any], pull: dict[str, Any]) -> bool:
    """Whether the pull request has another review than the one still on the issue."""
    left, there = kept_in(item), kept_in(pull)
    return bool(left and there and left.to_json() != there.to_json())


def move(
    item: dict[str, Any], pull: dict[str, Any], repo: str | None
) -> dict[str, Any]:
    """The pull request with the issue's review taken to it as it is. The issue's
    comment goes only once the pull request shows the same."""
    old = comments.own(item, MARKER)
    if old is None:
        return pull
    if kept_in(pull) is None:
        comments.upsert(pull, MARKER, str(old["body"]), repo)
        pull = pr.pull_request(int(pull["number"]), repo)
    if kept_in(pull) is None or differ(item, pull):
        raise ReviewError(
            f"the review is left on the issue: {pull['url']} does not show the same one"
        )
    comments.delete(old, repo)
    return pull
