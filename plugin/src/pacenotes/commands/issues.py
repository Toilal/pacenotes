"""Every issue of the repository, the open ones then the closed ones, each with where it
stands and its "In short" text: what the ideas start from."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from pacenotes import gh
from pacenotes.issues import Issue
from pacenotes.links import unlinked
from pacenotes.sections import parse, without_hints

CLOSED_AS = {"NOT_PLANNED": "turned down", "DUPLICATE": "duplicate"}


def _brief(body: str, repo_url: str) -> str:
    _, sections = parse(body.replace("\r\n", "\n"))
    brief = next((s.content for s in sections if s.id == "brief"), "")
    return " ".join(without_hints(unlinked(brief, repo_url)).split())


def _row(item: dict[str, Any]) -> dict[str, Any]:
    issue = Issue.from_gh(item)
    if str(item.get("state")).upper() == "OPEN":
        state = issue.status or "open"
    else:
        state = CLOSED_AS.get(str(item.get("stateReason") or "").upper(), "done")
    return {
        "number": issue.number,
        "title": issue.title,
        "state": state,
        "kind": issue.kind,
        "priority": issue.priority,
        "size": issue.size,
        "brief": _brief(
            str(item.get("body") or ""), issue.url.rsplit("/issues/", 1)[0]
        ),
        "url": issue.url,
    }


def _text(row: dict[str, Any]) -> str:
    facts = [
        f"#{row['number']} {row['state']}",
        row["kind"],
        row["priority"] and f"priority:{row['priority']}",
        row["size"] and f"size:{row['size']}",
        row["title"],
    ]
    line = " · ".join(fact for fact in facts if fact)
    return f"{line}\n  {row['brief']}" if row["brief"] else line


def run(args: argparse.Namespace) -> int:
    fields = "number,title,state,stateReason,labels,body,closedAt,url"
    items = gh.run_json(
        [
            "issue",
            "list",
            "--state",
            "all",
            "--limit",
            str(args.limit),
            "--json",
            fields,
        ],
        args.repo,
    )
    opened = [i for i in items if str(i.get("state")).upper() == "OPEN"]
    closed = [i for i in items if str(i.get("state")).upper() != "OPEN"]
    opened.sort(key=lambda i: int(i["number"]), reverse=True)
    closed.sort(key=lambda i: str(i.get("closedAt") or ""), reverse=True)
    rows = [_row(item) for item in [*opened, *closed]]
    if len(items) >= args.limit:
        sys.stderr.write(
            f"pacenotes: {len(items)} issues read, there may be more: "
            f"--limit {args.limit * 2}\n"
        )
    if args.json:
        print(json.dumps(rows, ensure_ascii=False))
    else:
        print("\n".join(_text(row) for row in rows))
    return 0
