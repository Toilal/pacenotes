"""Every issue of the repository, the open ones then the closed ones, each with where it
stands and its "In short" text: what the ideas start from."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from pacenotes.host import Host
from pacenotes.issues import Issue
from pacenotes.links import unlinked
from pacenotes.numbers import named_issue
from pacenotes.sections import parse, without_hints


def _brief(body: str, repo_url: str) -> str:
    _, sections = parse(body.replace("\r\n", "\n"))
    brief = next((s.content for s in sections if s.id == "brief"), "")
    return " ".join(without_hints(unlinked(brief, repo_url)).split())


def _row(issue: Issue, home: str) -> dict[str, Any]:
    state = (issue.status or "open") if issue.state == "open" else issue.closed_as
    return {
        "number": issue.number,
        **({"name": named_issue(issue.number)} if issue.number < 0 else {}),
        "title": issue.title,
        "state": state,
        "kind": issue.kind,
        "priority": issue.priority,
        "size": issue.size,
        "brief": _brief(issue.body, home),
        "url": issue.url,
    }


def _text(row: dict[str, Any]) -> str:
    facts = [
        f"{named_issue(row['number'])} {row['state']}",
        row["kind"],
        row["priority"] and f"priority:{row['priority']}",
        row["size"] and f"size:{row['size']}",
        row["title"],
    ]
    line = " · ".join(fact for fact in facts if fact)
    return f"{line}\n  {row['brief']}" if row["brief"] else line


def run(args: argparse.Namespace, host: Host) -> int:
    items = host.issues(closed=True, limit=args.limit)
    opened = [i for i in items if i.state == "open"]
    closed = [i for i in items if i.state != "open"]
    opened.sort(key=lambda i: i.number, reverse=True)
    closed.sort(key=lambda i: (i.number > 0, i.closed_at), reverse=True)
    rows = [_row(item, host.links(item.url).home) for item in [*opened, *closed]]
    read = sum(item.number > 0 for item in items)
    if read >= args.limit:
        sys.stderr.write(
            f"pacenotes: {read} issues read, there may be more: "
            f"--limit {args.limit * 2}\n"
        )
    if args.json:
        print(json.dumps(rows, ensure_ascii=False))
    else:
        print("\n".join(_text(row) for row in rows))
    return 0
