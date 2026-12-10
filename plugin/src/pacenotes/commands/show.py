from __future__ import annotations

import argparse
import json
from typing import Any

from pacenotes import acceptance, gh
from pacenotes.commands.set import _group
from pacenotes.issues import Issue
from pacenotes.review import MARKER, STATE
from pacenotes.sections import (
    READINESS,
    REFINEMENT,
    Section,
    checks,
    parse,
    without_hints,
)

FIELDS = "number,title,state,url,labels,body,comments"


def _state(section: Section) -> str:
    done, boxes = section.checked
    if boxes:
        return f"{done}/{boxes} checked"
    return "empty" if section.empty else "filled"


def _content(section: Section) -> str:
    if section.id != acceptance.ACCEPTANCE:
        return without_hints(section.content)
    criteria, malformed = acceptance.read(section.content)
    lines = []
    for c in criteria:
        lines.append(f"{c.id} [{c.status}] {c.text}")
        if c.note:
            lines.append(f"  {acceptance.NOTES[c.status]}: {c.note}")
    return "\n".join([*lines, *(f"out of format: {line}" for line in malformed)])


def _comments(item: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "author": str((comment.get("author") or {}).get("login", "")),
            "created_at": str(comment.get("createdAt", ""))[:10],
            "refinement": REFINEMENT in str(comment.get("body", "")),
            "body": without_hints(
                STATE.sub(
                    "",
                    str(comment.get("body", ""))
                    .replace("\r\n", "\n")
                    .replace(REFINEMENT, "")
                    .replace(MARKER, ""),
                )
            ),
            "url": str(comment.get("url", "")),
        }
        for comment in item.get("comments", [])
    ]


def read(number: int, repo: str | None) -> dict[str, Any]:
    """The issue as pacenotes reads it: its labels decoded, its sections without
    their hints, its readiness, its comments."""
    item = gh.run_json(["issue", "view", str(number), "--json", FIELDS], repo)
    issue = Issue.from_gh(item)
    body = str(item.get("body") or "").replace("\r\n", "\n")
    prefix, sections = parse(body)
    boxes = checks(body)
    _, criteria, _ = acceptance.of_issue(body)
    return {
        "number": issue.number,
        "title": issue.title,
        "state": str(item.get("state", "")).lower(),
        "url": issue.url,
        "kind": issue.kind,
        "priority": issue.priority,
        "size": issue.size,
        "status": issue.status,
        "labels": [label for label in issue.labels if _group(label) is None],
        "template": bool(sections),
        "acceptance": acceptance.summary(criteria) if criteria else "",
        "readiness": {
            "ticked": [box for box, ticked in boxes if ticked],
            "unticked": [box for box, ticked in boxes if not ticked],
        },
        "sections": [
            {
                "id": section.id,
                "heading": section.heading,
                "state": _state(section),
                "content": _content(section),
            }
            for section in sections
        ],
        "body": "" if sections else without_hints(prefix),
        "comments": _comments(item),
    }


def _text(found: dict[str, Any]) -> str:
    facts = [
        found["kind"],
        found["priority"],
        found["size"] and f"size:{found['size']}",
        found["status"] or "no status",
        *found["labels"],
    ]
    lines = [
        f"#{found['number']} {found['title']} ({found['state']})",
        found["url"],
        " · ".join(fact for fact in facts if fact),
    ]
    readiness = found["readiness"]
    total = len(readiness["ticked"]) + len(readiness["unticked"])
    if total:
        left = readiness["unticked"]
        tail = f", unticked: {', '.join(left)}" if left else ", all ticked"
        lines.append(f"readiness {len(readiness['ticked'])}/{total}{tail}")
    if found["acceptance"]:
        lines.append(found["acceptance"])
    sections = found["sections"]
    if not found["template"]:
        lines.append(f"on no template: pacenotes adopt {found['number']} --apply")
        lines += ["", found["body"]] if found["body"] else []
    empty = [s["id"] for s in sections if s["state"] == "empty"]
    if empty:
        lines.append(f"empty: {', '.join(empty)}")
    for section in sections:
        if section["state"] == "empty" or section["id"] == READINESS:
            continue
        lines += ["", f"{section['heading']} [{section['id']}]", section["content"]]
    comments = found["comments"]
    if comments:
        lines += ["", f"Comments: {len(comments)}"]
    for comment in comments:
        mark = " · refinement" if comment["refinement"] else ""
        lines += ["", f"@{comment['author']} {comment['created_at']}{mark}"]
        lines.append(comment["body"])
    return "\n".join(lines)


def run(args: argparse.Namespace) -> int:
    found = read(args.number, args.repo)
    if args.comments != "all":
        found["comments"] = [
            c for c in found["comments"] if c["refinement"] and args.comments != "none"
        ]
    print(json.dumps(found, ensure_ascii=False) if args.json else _text(found))
    return 0
