"""Where a review is kept: one comment of the pull request that closes its issue. One
still on the issue is read there, and taken off it once the pull request has it."""

from __future__ import annotations

from typing import Any

from pacenotes import comments, gh
from pacenotes.review import Review, ReviewError
from pacenotes.review_comment import MARKER, of_comment

CLOSED_BY = "closedByPullRequestsReferences"
PR_FIELDS = "number,url,state,mergedAt,comments,closingIssuesReferences"


def pull_request(item: dict[str, Any], repo: str | None) -> dict[str, Any] | None:
    """The pull request GitHub says closes the issue: the newest open one, else the
    last merged one."""
    references = item.get(CLOSED_BY) or []
    pulls = str(item.get("url")).rsplit("/issues/", 1)[0] + "/pull/"
    found = [
        dict(gh.run_json(["pr", "view", str(r["number"]), "--json", PR_FIELDS], repo))
        for r in references
        if str(r["url"]).startswith(pulls)
    ]
    opened = [pr for pr in found if pr["state"] == "OPEN"]
    merged = [pr for pr in found if pr["state"] == "MERGED"]
    if opened:
        return max(opened, key=lambda pr: int(pr["number"]))
    return max(merged, key=lambda pr: str(pr["mergedAt"]), default=None)


def issues(number: int, pr: dict[str, Any] | None) -> list[int]:
    """The issues that share the review: the one given first, then the others its pull
    request closes."""
    pulls = str((pr or {}).get("url")).rsplit("/pull/", 1)[0] + "/issues/"
    closed = [
        int(reference["number"])
        for reference in (pr or {}).get("closingIssuesReferences") or []
        if str(reference["url"]).startswith(pulls)
    ]
    return [number, *sorted(set(closed) - {number})]


def kept_in(place: dict[str, Any] | None) -> Review | None:
    """The review in the comments of an issue or a pull request."""
    found = comments.own(place or {}, MARKER)
    return of_comment(str(found["body"])) if found else None


def load(item: dict[str, Any], pr: dict[str, Any] | None) -> Review:
    return kept_in(pr) or kept_in(item) or Review()


def needed(number: int, pr: dict[str, Any] | None) -> dict[str, Any]:
    if pr is None:
        raise ReviewError(
            f"#{number} has no pull request to keep its review on: "
            f"`pacenotes pr {number}` opens it, or has the branch's own close the issue"
        )
    return pr


def differ(item: dict[str, Any], pr: dict[str, Any]) -> bool:
    """Whether the pull request has another review than the one still on the issue."""
    left, there = kept_in(item), kept_in(pr)
    return bool(left and there and left.to_json() != there.to_json())


def move(item: dict[str, Any], pr: dict[str, Any], repo: str | None) -> dict[str, Any]:
    """The pull request with the issue's review taken to it as it is. The issue's
    comment goes only once the pull request shows the same."""
    old = comments.own(item, MARKER)
    if old is None:
        return pr
    if kept_in(pr) is None:
        comments.upsert(pr, MARKER, str(old["body"]), repo)
        view = ["pr", "view", str(pr["number"]), "--json", PR_FIELDS]
        pr = gh.run_json(view, repo)
    if kept_in(pr) is None or differ(item, pr):
        raise ReviewError(
            f"the review is left on the issue: {pr['url']} does not show the same one"
        )
    comments.delete(old, repo)
    return pr
