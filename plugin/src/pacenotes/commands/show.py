from __future__ import annotations

import argparse
import json
from typing import Any

from pacenotes import acceptance, comments, review_place, templates
from pacenotes.commands.next import Holding
from pacenotes.commands.set import _group
from pacenotes.host import CHANGE_REQUESTS, Host, HostError
from pacenotes.issues import Issue
from pacenotes.links import unlinked
from pacenotes.review import CLEAN, Review, ReviewError, verdict
from pacenotes.review_comment import MARKER, STATE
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
) -> tuple[str, str, Review | None]:
    """The link of the issue's pull request, where its review stands and the review,
    or why it cannot be read and no review: the issue is shown all the same."""
    url = ""
    if CHANGE_REQUESTS in host.lacks:
        return "", "", Review()
    try:
        pr = review_place.pull_request(item.number, item, host)
        url = pr.url if pr else ""
        review = review_place.load(item, pr, repo)
    except (HostError, ReviewError) as error:
        return url, f"cannot be read, {error}", None
    if not (pr or review.passes or review.opened):
        return "", "", review
    return url, verdict(review).replace("**", ""), review


def _next(
    state: str,
    status: str | None,
    review: Review | None,
    held: str,
    waits: tuple[str, ...] = (),
    accepting: bool = True,
) -> dict[str, str | None]:
    """The skill to run now, from the first case that holds, and why."""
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
    if not (review.passes or review.opened):
        return {"skill": "implement", "why": "not reviewed yet"}
    if review.next_step() != CLEAN:
        left = review.open()
        if left and not any(f.blocks for f in left):
            why = f"{', '.join(f.id for f in left)} to settle"
        else:
            why = review.blocking()
        return {"skill": "review", "why": why}
    if held:
        return {"skill": "verify", "why": held}
    return {"skill": "merge", "why": "reviewed clean and accepted"}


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
    pr, reviewed, review = _reviewed(issue, host, repo)
    state = issue.state
    doing = state != "closed" and issue.status == "doing"
    hold = Holding(repo, host).of(issue) if doing else None
    return {
        "number": issue.number,
        "title": issue.title,
        "state": state,
        "url": issue.url,
        "kind": issue.kind,
        "priority": issue.priority,
        "size": issue.size,
        "status": issue.status,
        "waits_on": list(issue.waits_on),
        "labels": [label for label in issue.labels if _group(label) is None],
        "template": bool(sections),
        "language": templates.said(body) if sections else "",
        "acceptance": acceptance.summary(criteria) if criteria else "",
        "seal": (
            acceptance.sealed_state(issue.number, seal, criteria)
            if seal is not None
            else ""
        ),
        "pull_request": pr,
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
            acceptance.blocking(present, criteria, malformed, seal),
            issue.waits_on,
            present,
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
        f"#{found['number']} {found['title']} ({found['state']})",
        found["url"],
        " · ".join(fact for fact in facts if fact),
    ]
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
            f"on no template: pacenotes adopt {found['number']} --lang LANG --apply"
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
