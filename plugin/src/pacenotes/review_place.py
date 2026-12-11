"""Where a review is kept: one comment of the pull request that closes its issue. One
still on the issue is read there, and taken off it once the pull request has it."""

from __future__ import annotations

from typing import Any

from pacenotes import comments, gh
from pacenotes.review import Review, ReviewError
from pacenotes.review_comment import MARKER, of_comment

CLOSED_BY = "closedByPullRequestsReferences"
PR_FIELDS = "number,url,state,mergedAt,comments"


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
            f"`pacenotes pr {number}` opens it"
        )
    return pr


def leave_issue(
    item: dict[str, Any], pr: dict[str, Any], review: Review, repo: str | None
) -> str:
    """Deletes the issue's comment once the pull request, given as it was before, shows
    `review`: why it is kept, else ''."""
    old, left = comments.own(item, MARKER), kept_in(item)
    if old is None or left is None:
        return ""
    if kept_in(pr) and not review.follows(left):
        return f"the one on {pr['url']} is another review"
    now = gh.run_json(["pr", "view", str(pr["number"]), "--json", "comments"], repo)
    copy = kept_in(now)
    if copy is None or copy.to_json() != review.to_json():
        return f"{pr['url']} does not show the same review yet"
    comments.delete(old, repo)
    return ""
