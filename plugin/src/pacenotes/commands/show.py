from __future__ import annotations

import argparse
import json
from typing import Any

from pacenotes import acceptance, comments, numbers, review_place, store, templates
from pacenotes.commands.next import Holding
from pacenotes.config import NONE, REVIEW_MODE, TURNED_OFF, for_checkout
from pacenotes.host import CHANGE_REQUESTS, ChangeRequest, Host, HostError
from pacenotes.issues import Issue, Noted
from pacenotes.links import unlinked
from pacenotes.numbers import named_issue, typed
from pacenotes.review import CLEAN, OFF, Review, ReviewError, verdict
from pacenotes.review_comment import MARKER, STATE
from pacenotes.schema import group_of
from pacenotes.sections import (
    READINESS,
    Section,
    checks,
    parse,
    without_hints,
)


def _state(section: Section) -> str:
    done, boxes = section.checked
    if boxes:
        return f"{done}/{boxes} checked"
    return "empty" if section.empty else "filled"


def _content(section: Section, repo_url: str) -> str:
    if section.id != acceptance.ACCEPTANCE:
        return without_hints(unlinked(section.content, repo_url))
    criteria, malformed = acceptance.read(section.content)
    lines = []
    for c in criteria:
        lines.append(f"{c.id} [{c.status}] {c.text}")
        if c.note:
            lines.append(f"  {acceptance.NOTES[c.status]}: {c.note}")
    return "\n".join([*lines, *(f"out of format: {line}" for line in malformed)])


def _lf(text: object) -> str:
    return str(text or "").replace("\r\n", "\n")


def _comments(item: Issue) -> list[dict[str, Any]]:
    review = comments.own(item.comments, MARKER)
    return [
        {
            "author": comment.author,
            "created_at": comment.created_at[:10],
            "body": without_hints(STATE.sub("", _lf(comment.body))),
            "url": comment.url,
        }
        for comment in item.comments
        if comment is not review
    ]


def _reviewed(
    item: Issue, host: Host, repo: str | None
) -> tuple[ChangeRequest | None, str, Review | None]:
    """The issue's pull request, where its review stands and the review, or why it
    cannot be read and no review: the issue is shown all the same."""
    pr = None
    if CHANGE_REQUESTS in host.lacks:
        return None, "", Review()
    try:
        pr = review_place.pull_request(item.number, item, host)
        review = review_place.load(item, pr, repo)
    except (HostError, ReviewError) as error:
        off = Review(mode=str(for_checkout(repo).get(REVIEW_MODE)))
        if isinstance(error, ReviewError) and off.mode == NONE:
            return pr, verdict(off).replace("**", ""), off
        return pr, f"cannot be read, {error}", None
    if not (pr or review.passes or review.opened or review.mode == NONE):
        return None, "", review
    return pr, verdict(review).replace("**", ""), review


CRITERIA_IN = {
    "upstream": "in upstream's issue, where its maintainers read them",
    "note": "in the fork's note",
}


def _kept_as(note: Noted) -> str:
    return numbers.written(-note.request) if note.request else "not opened yet"


def _noted(issue: Issue) -> dict[str, Any]:
    """Where the fork keeps what upstream does not of the issue, in contribution mode,
    and since when upstream's text is no longer the one it is about."""
    if issue.note is None:
        return {}
    changed = issue.note.taken if issue.note.outdated else ""
    return {
        "note": issue.note.address,
        "upstream_changed_since": changed,
        "criteria_in": issue.note.criteria,
        **({"local": _kept_as(issue.note)} if issue.note.local else {}),
    }


def _next(
    state: str,
    status: str | None,
    review: Review | None,
    held: str,
    waits: tuple[str, ...] = (),
    accepting: bool = True,
    *,
    accepted: str = "accepted",
    built: bool = False,
) -> dict[str, str | None]:
    """The skill to run now, from the first case that holds, and why. `accepted`: what
    the merge says of the criteria once they hold nothing. `built`: whether the issue
    has its change request, the user's own in contribution mode, all that tells of its
    work with the review turned off."""
    if state == "closed":
        return {"skill": None, "why": "nothing, the issue is closed"}
    if waits:
        verb = "is" if len(waits) == 1 else "are"
        return {
            "skill": None,
            "why": f"nothing until {' and '.join(waits)} {verb} closed",
        }
    if status == "blocked":
        return {"skill": None, "why": "nothing until it is unblocked"}
    if status not in ("ready", "doing"):
        return {"skill": "refine", "why": "not specified yet"}
    if not accepting:
        return {"skill": "refine", "why": "no acceptance section"}
    if status == "ready":
        return {"skill": "implement", "why": "ready to build"}
    if review is None:
        return {"skill": None, "why": "cannot tell, the review cannot be read"}
    off = review.next_step() == OFF
    if off and not built:
        return {"skill": "implement", "why": "not built yet"}
    if not (off or review.passes or review.opened):
        return {"skill": "implement", "why": "not reviewed yet"}
    if not off and review.next_step() != CLEAN:
        left = review.open()
        if left and not any(f.blocks for f in left):
            why = f"{', '.join(f.id for f in left)} to settle"
        else:
            why = review.blocking()
        return {"skill": "review", "why": why}
    if held:
        return {"skill": "verify", "why": held}
    reviewed = f"review {TURNED_OFF}" if off else "reviewed clean"
    return {"skill": "merge", "why": f"{reviewed} and {accepted}"}


def read(host: Host, number: int, repo: str | None) -> dict[str, Any]:
    """The issue as pacenotes reads it: its labels decoded, its sections without
    their hints, its readiness, its pull request and where its review stands, its
    comments."""
    issue = host.issue(number, comments=True)
    body = issue.body
    prefix, sections = parse(body)
    boxes = checks(body)
    present, criteria, malformed = acceptance.of_issue(body)
    seal = acceptance.seal_of(body)
    accepting = bool(for_checkout(repo).get(acceptance.ACCEPTANCE))
    stand = acceptance.summary(criteria) if criteria else ""
    if not accepting:
        stand = f"acceptance {TURNED_OFF}{f' ({stand})' if stand else ''}"
    pr, reviewed, review = _reviewed(issue, host, repo)
    state = issue.state
    doing = state != "closed" and issue.status == "doing"
    hold = Holding(repo, host).of(issue) if doing else None
    return {
        "number": issue.number,
        **({"name": named_issue(issue.number)} if issue.number < 0 else {}),
        "title": issue.title,
        "state": state,
        "url": issue.url,
        **({"fork": host.fork} if host.fork else {}),
        **_noted(issue),
        "kind": issue.kind,
        "priority": issue.priority,
        "size": issue.size,
        "status": issue.status,
        "waits_on": list(issue.waits_on),
        "labels": [label for label in issue.labels if group_of(label) is None],
        "template": bool(sections),
        "language": templates.said(body) if sections else "",
        "acceptance": stand,
        "seal": (
            acceptance.sealed_state(issue.number, seal, criteria)
            if seal is not None and accepting
            else ""
        ),
        "pull_request": pr.url if pr else "",
        "review": reviewed,
        "held_by": hold.as_json() if hold else None,
        "readiness": {
            "ticked": [box for box, ticked in boxes if ticked],
            "unticked": [box for box, ticked in boxes if not ticked],
        },
        "sections": [
            {
                "id": section.id,
                "heading": section.heading,
                "state": _state(section),
                "content": _content(section, host.links(issue.url).home),
            }
            for section in sections
        ],
        "body": "" if sections else without_hints(prefix),
        "comments": _comments(issue),
        "change_request": host.words.change_request,
        "next": _next(
            state,
            issue.status,
            review,
            acceptance.blocking(present, criteria, malformed, seal)
            if accepting
            else "",
            issue.waits_on,
            present or not accepting,
            accepted="accepted" if accepting else f"acceptance {TURNED_OFF}",
            built=pr is not None and not (host.fork and pr.from_fork),
        ),
    }


def _text(found: dict[str, Any]) -> str:
    facts = [
        found["kind"],
        found["priority"] and f"priority:{found['priority']}",
        found["size"] and f"size:{found['size']}",
        found["status"] or "no status",
        *found["labels"],
    ]
    lines = [
        f"{named_issue(found['number'])} {found['title']} ({found['state']})",
        found["url"],
        " · ".join(fact for fact in facts if fact),
    ]
    if found.get("fork"):
        whose = (
            "upstream's issue" if found["number"] > 0 else "an issue of the fork alone"
        )
        lines.append(f"contribution mode: {whose}, the fork is {found['fork']}")
    if found.get("note") and found["number"] > 0:
        lines.append(f"note: {found['note']}, on the fork's {store.BRANCH} branch")
    if found.get("local"):
        lines.append(f"kept on the fork: {found['local']}, nothing is shown upstream")
    if found.get("criteria_in") in CRITERIA_IN:
        lines.append(f"criteria: {CRITERIA_IN[found['criteria_in']]}")
    if found.get("upstream_changed_since"):
        lines.append(
            f"upstream's text changed since the note was taken, "
            f"{found['upstream_changed_since']}: read it at {found['url']}"
        )
    if found["waits_on"]:
        lines.append(f"waits on {', '.join(found['waits_on'])}")
    if found["language"]:
        lines.append(f"language: {found['language']}")
    readiness = found["readiness"]
    total = len(readiness["ticked"]) + len(readiness["unticked"])
    if total:
        left = readiness["unticked"]
        tail = f", unticked: {', '.join(left)}" if left else ", all ticked"
        lines.append(f"readiness {len(readiness['ticked'])}/{total}{tail}")
    if found["acceptance"]:
        lines.append(found["acceptance"])
    if found["seal"]:
        lines.append(f"seal: {found['seal']}")
    if found["pull_request"]:
        lines.append(f"{found['change_request']}: {found['pull_request']}")
    if found["review"]:
        lines.append(f"review: {found['review']}")
    if found["held_by"]:
        lines.append(f"held by: {found['held_by']['said']}")
    sections = found["sections"]
    if not found["template"]:
        lines.append(
            f"on no template: pacenotes adopt {typed(found['number'])} --lang LANG "
            "--apply"
        )
        lines += ["", found["body"]] if found["body"] else []
    empty = [s["id"] for s in sections if s["state"] == "empty"]
    if empty:
        lines.append(f"empty: {', '.join(empty)}")
    for section in sections:
        if section["state"] == "empty" or section["id"] == READINESS:
            continue
        lines += ["", f"{section['heading']} [{section['id']}]", section["content"]]
    said = found["comments"]
    if said:
        lines += ["", f"Comments: {len(said)}"]
    for comment in said:
        lines += ["", f"@{comment['author']} {comment['created_at']}"]
        lines.append(comment["body"])
    step = found["next"]
    said_next = f"{step['skill']}, {step['why']}" if step["skill"] else step["why"]
    lines += ["", f"next: {said_next}"]
    return "\n".join(lines)


def run(args: argparse.Namespace, host: Host) -> int:
    found = read(host, args.number, args.repo)
    if args.comments == "none":
        found["comments"] = []
    print(json.dumps(found, ensure_ascii=False) if args.json else _text(found))
    return 0
