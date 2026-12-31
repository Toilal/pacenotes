"""What waits on the user in the discussions they follow, worked out from what the host
holds now."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from pacenotes.host import (
    COMMENT,
    FAILED,
    REVIEW,
    Check,
    Discussion,
    Remark,
)
from pacenotes.review_comment import MARKER

CHECKS, CONFLICT = "checks", "conflict"
NEVER = datetime.min.replace(tzinfo=UTC)
MACHINE = re.compile(r"(?:^|[-_])(?:ro)?bot$|\[bot\]$", re.I)
"""The name of an account a program uses, which its host takes for a person's."""
REORDERING = re.compile("[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]")
"""What changes the order a text is shown in."""


@dataclass(frozen=True)
class Request:
    """What waits on the user, a COMMENT, a REVIEW, a THREAD, failing CHECKS or a
    CONFLICT, in the discussion of that number: its author and its date, '' for none
    known, its text, and the review thread, or the comment of a topic, to answer in:
    `discussion` tells a topic's."""

    kind: str
    number: int
    change_request: bool
    title: str
    url: str
    author: str = ""
    maintainer: bool = False
    at: str = ""
    detail: str = ""
    text: str = ""
    thread: str = ""
    discussion: bool = False


def moment(at: str) -> datetime:
    """A date, in UTC when it does not say."""
    found = datetime.fromisoformat(at)
    return found if found.tzinfo else found.replace(tzinfo=UTC)


def plain(text: str) -> str:
    """A text someone else wrote, without what a terminal would obey."""
    kept = REORDERING.sub("", text)
    return "".join(c for c in kept if c in "\n\t" or unicodedata.category(c) != "Cc")


def _counts(remark: Remark) -> bool:
    """Whether it is someone's word: a program's is not, nor the review pacenotes keeps
    in the user's name."""
    if remark.own:
        return not remark.body.startswith(MARKER)
    return not (remark.bot or MACHINE.search(remark.author))


def _unanswered(
    remarks: Iterable[Remark], reacted: Callable[[Remark], bool]
) -> list[Remark]:
    """What others said after the user's last word, a reaction on a remark being one."""
    said = sorted(filter(_counts, remarks), key=lambda r: (moment(r.at), not r.own))
    found: list[Remark] = []
    for remark in reversed(said):
        if remark.own or reacted(remark):
            break
        found.insert(0, remark)
    return found


def maintainers(discussions: Iterable[Discussion]) -> set[str]:
    """Who maintains the repository: the host may tell it on some of their remarks
    only."""
    return {
        remark.author
        for d in discussions
        for remarks in (d.remarks, *(thread.remarks for thread in d.threads))
        for remark in remarks
        if remark.maintainer
    }


def _commented(topic: Discussion) -> datetime:
    """When the user last commented on a topic itself: like a comment on an issue, it
    answers what was said there before, whichever comment that was under."""
    said = (remark for thread in topic.threads for remark in thread.remarks)
    own = (r for r in said if r.own and r.kind == COMMENT and _counts(r))
    return max((moment(r.at) for r in own), default=NEVER)


def waiting(
    discussion: Discussion,
    reacted: Callable[[Remark], bool],
    maintain: Collection[str],
) -> list[Request]:
    """The remarks and the threads that wait on the user there, `maintain` the
    logins of who maintains the repository."""
    d = discussion

    def request(remark: Remark, text: str, maintainer: bool, thread: str) -> Request:
        return Request(
            remark.kind,
            d.number,
            d.change_request,
            d.title,
            remark.url,
            remark.author,
            maintainer,
            remark.at,
            remark.verdict,
            text,
            thread,
            d.topic,
        )

    def pushed_since(remark: Remark) -> bool:
        return bool(d.own and d.pushed) and moment(d.pushed) > moment(remark.at)

    found = [
        request(remark, remark.body, remark.author in maintain, "")
        for remark in _unanswered(d.remarks, reacted)
        if not (remark.kind == REVIEW and pushed_since(remark))
    ]
    answered = _commented(d) if d.topic else NEVER
    others_topic = d.topic and not d.own and answered == NEVER
    for thread in d.threads:
        if others_topic and not any(r.own for r in thread.remarks):
            continue
        left = [r for r in thread.remarks if moment(r.at) >= answered]
        said = [] if thread.resolved else _unanswered(left, reacted)
        if said:
            text = "\n\n".join(f"@{r.author}: {r.body}" for r in said)
            by_maintainer = any(r.author in maintain for r in said)
            found.append(request(said[-1], text, by_maintainer, thread.id))
    return found


def conflicting(discussion: Discussion) -> list[Request]:
    if not discussion.conflicts:
        return []
    d = discussion
    return [Request(CONFLICT, d.number, d.change_request, d.title, d.url)]


def failing(discussion: Discussion, checks: Sequence[Check]) -> list[Request]:
    """One request for the checks that failed, dated by the last of them to end."""
    failed = [check for check in checks if check.state == FAILED]
    if not failed:
        return []
    d = discussion
    dated = [check.at for check in failed]
    return [
        Request(
            CHECKS,
            d.number,
            d.change_request,
            d.title,
            failed[0].url or d.url,
            at=max(dated, key=moment) if all(dated) else "",
            detail=", ".join(check.name for check in failed),
        )
    ]


def is_newer(at: str, since: str) -> bool:
    """Whether that is from `since` on; what has no date always is."""
    return not (at and since) or moment(at) >= moment(since)


def ordered(requests: Iterable[Request]) -> list[Request]:
    """Those of the maintainers first, then the oldest, those without a date last."""
    end = datetime.max.replace(tzinfo=UTC)
    return sorted(
        requests, key=lambda r: (not r.maintainer, moment(r.at) if r.at else end)
    )
