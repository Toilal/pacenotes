"""Where a review is kept: one comment of the change request of its branch. One
still on the issue is read there, and taken off it once the change request has it."""

from __future__ import annotations

import re

from pacenotes import comments, git
from pacenotes.commands import pr
from pacenotes.config import REVIEW_MODE, for_checkout
from pacenotes.description import closes
from pacenotes.host import CHANGE_REQUESTS, CLOSED, MERGED, OPEN, ChangeRequest, Host
from pacenotes.issues import Comment, Issue
from pacenotes.numbers import OWN_ISSUE, named_issue, typed
from pacenotes.review import Review, ReviewError
from pacenotes.review_comment import MARKER, of_comment

Place = Issue | ChangeRequest


def pull_request(number: int, item: Issue, host: Host) -> ChangeRequest | None:
    """The change request that keeps the review of issue `number`: the one of the
    branch checked out here when it closes the issue, else the one the host links to
    the issue, the newest open one or the last merged one, the user's own before those
    of other repositories; none on a host without. For one kept on the fork, its local
    change request alone."""
    if CHANGE_REQUESTS in host.lacks:
        return None
    if item.note and item.local:
        kept = host.change_request(-item.note.request) if item.note.request else None
        return kept if kept and kept.state != CLOSED else None
    linked = set(item.closed_by)
    own = _of_branch(host)
    if own and own.state != CLOSED:
        if own.number in linked or closes(own.body, number, *item.addresses):
            return own
    found = [host.change_request(n) for n in linked]
    opened = [p for p in found if p.state == OPEN]
    merged = [p for p in found if p.state == MERGED]
    if opened:
        return max(opened, key=lambda p: (not p.from_fork, p.number))
    return max(merged, key=lambda p: (not p.from_fork, p.merged_at), default=None)


def _of_branch(host: Host) -> ChangeRequest | None:
    try:
        return pr.of_branch(host)
    except git.GitError:
        return None


def issues(number: int, pull: ChangeRequest | None) -> list[int]:
    """The issues that share the review: the one given first, then the others its
    change request closes."""
    closed = pull.closes if pull else ()
    return [number, *sorted(set(closed) - {number})]


def comments_of(place: Place | None) -> list[Comment]:
    return list(place.comments) if place else []


def kept_in(place: Place | None) -> Review | None:
    """The review in the comments of an issue or a change request."""
    found = comments.own(comments_of(place), MARKER)
    return of_comment(found.body) if found else None


def write(place: Place, anchor: str, body: str, host: Host) -> str:
    """Writes `body` into the user's comment of the place carrying `anchor`, or posts
    it: its address."""
    shown = _shown(body, place.number, host)
    return comments.upsert(host, place.number, place.comments, anchor, shown)


def _shown(body: str, number: int, host: Host) -> str:
    """The review as change request `number` shows it: on upstream's, an issue that only
    the fork has is not named."""
    if not host.fork or number < 0:
        return body
    return re.sub(rf"(`?)\b{OWN_ISSUE.pattern}\b\1", "`fork`", body)


def carry(kept: ChangeRequest, pull: ChangeRequest, host: Host) -> bool:
    """Takes the review of a local change request to upstream's, unless that one has
    its own: whether it did."""
    old = comments.own(kept.comments, MARKER)
    if old is None or kept_in(host.change_request(pull.number)) is not None:
        return False
    host.comment(pull.number, _shown(old.body, pull.number, host))
    return True


def load(item: Issue, pull: ChangeRequest | None, repo: str | None) -> Review:
    """The review, with as many passes as the configuration allows, in its mode."""
    review = kept_in(pull) or kept_in(item) or Review()
    config = for_checkout(repo)
    review.max_passes = int(config.get("review.passes"))
    review.mode = str(config.get(REVIEW_MODE))
    return review


def needed(number: int, pull: ChangeRequest | None, host: Host) -> ChangeRequest:
    if pull is None:
        raise ReviewError(
            f"{named_issue(number)} has no {host.words.change_request} to keep its "
            "review on: "
            f"`pacenotes pr {typed(number)}` opens it, or has the branch's own "
            "close the issue"
        )
    return pull


def differ(item: Issue, pull: ChangeRequest) -> bool:
    """Whether the change request has another review than the one still on the
    issue."""
    left, there = kept_in(item), kept_in(pull)
    return bool(left and there and left.to_json() != there.to_json())


def move(item: Issue, pull: ChangeRequest, host: Host) -> ChangeRequest:
    """The change request with the issue's review taken to it as it is. The issue's
    comment goes only once the change request shows the same."""
    old = comments.own(item.comments, MARKER)
    if old is None:
        return pull
    if kept_in(pull) is None:
        write(pull, MARKER, old.body, host)
        pull = host.change_request(pull.number)
    if kept_in(pull) is None or differ(item, pull):
        raise ReviewError(
            f"the review is left on the issue: {pull.url} does not show the same one"
        )
    host.delete_comment(old)
    return pull
