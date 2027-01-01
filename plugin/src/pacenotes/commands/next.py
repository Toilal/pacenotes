from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from pacenotes import git
from pacenotes.commands.branch import named_for
from pacenotes.config import for_checkout
from pacenotes.host import OPEN, Host, HostError, IncompleteRead
from pacenotes.issues import Issue, held, ranked, with_status
from pacenotes.numbers import issue_given, named_issue
from pacenotes.sessions import CANNOT_TELL, Hold, Holders


class Holding:
    """Who holds the issues being built of a repository, from this folder."""

    def __init__(self, repo: str | None, host: Host) -> None:
        self.host = host
        self.why = ""
        here = Path.cwd()
        try:
            if repo and not git.is_checkout_of(repo, here):
                self.why = f"this folder is no checkout of {repo}"
        except git.GitError as error:
            self.why = f"this folder is no checkout: {error}"
        self.holders = None if self.why else Holders(here)

    def of(self, issue: Issue) -> Hold:
        if self.holders is None:
            return Hold(CANNOT_TELL, why=self.why)
        own = named_for(issue.number)

        def heads() -> list[str]:
            closing = issue.closed_by or self.host.issue(issue.number).closed_by
            pulls = [self.host.change_request(n) for n in closing]
            return [p.head for p in pulls if p.state == OPEN and not p.from_fork]

        try:
            return self.holders.of(lambda branch: bool(own.fullmatch(branch)), heads)
        except HostError as error:
            words = self.host.words.change_request
            return Hold(CANNOT_TELL, why=f"its {words}s cannot be read: {error}")


NOW, AFTER, LEFT = "now", "after", "left"


def _line(issue: Issue) -> str:
    columns = (
        named_issue(issue.number),
        issue.status or "-",
        f"priority:{issue.priority}" if issue.priority else "-",
        issue.kind or "-",
        f"size:{issue.size}" if issue.size else "-",
    )
    widths = (6, 8, 15, 14, 7)
    cells = "  ".join(
        cell.ljust(width) for cell, width in zip(columns, widths, strict=True)
    )
    waits = f" (waits on {', '.join(issue.waits_on)})" if issue.waits_on else ""
    return f"  {cells}  {issue.title}{waits}"


def _starts(series: list[Issue]) -> list[tuple[str, list[int], str]]:
    """When each issue of the series starts: `now`, `after` the issues of the series
    it waits on, or `left`, with why."""
    numbers = {issue.number for issue in series}
    starts: dict[int, tuple[str, list[int], str]] = {}
    waiting: dict[int, list[int]] = {}
    for issue in series:
        inside = [n for w in issue.waits_on if (n := issue_given(w)) in numbers and n]
        outside = [w for w in issue.waits_on if issue_given(w) not in numbers]
        if issue.state == "closed":
            starts[issue.number] = (LEFT, [], "closed")
        elif issue.status == "blocked":
            starts[issue.number] = (LEFT, [], "blocked")
        elif outside:
            starts[issue.number] = (LEFT, [], f"waits on {', '.join(outside)}")
        elif not inside:
            starts[issue.number] = (NOW, [], "")
        else:
            waiting[issue.number] = inside
    _settle(starts, waiting)
    for number in list(waiting):
        cycle = _cycle(number, waiting)
        if cycle:
            shown = ", ".join(named_issue(n) for n in sorted(cycle))
            starts[number] = (LEFT, [], f"waits on each other: {shown}")
    waiting = {n: inside for n, inside in waiting.items() if n not in starts}
    _settle(starts, waiting)
    return [starts[issue.number] for issue in series]


def _settle(
    starts: dict[int, tuple[str, list[int], str]], waiting: dict[int, list[int]]
) -> None:
    """Moves to `starts` each waiting issue whose issues of the series all have their
    start: `after` them, or `left` after one left."""
    changed = True
    while changed:
        changed = False
        for number, inside in list(waiting.items()):
            left = [n for n in inside if starts.get(n, ("",))[0] == LEFT]
            if left:
                shown = ", ".join(named_issue(n) for n in left)
                starts[number] = (LEFT, [], f"after {shown}, left")
            elif all(n in starts for n in inside):
                starts[number] = (AFTER, inside, "")
            else:
                continue
            del waiting[number]
            changed = True


def _reach(number: int, waiting: dict[int, list[int]]) -> set[int]:
    seen: set[int] = set()
    todo = list(waiting.get(number, []))
    while todo:
        n = todo.pop()
        if n not in seen:
            seen.add(n)
            todo += waiting.get(n, [])
    return seen


def _cycle(number: int, waiting: dict[int, list[int]]) -> set[int]:
    """The issues waiting on each other with this one, none when it is on no cycle."""
    reached = _reach(number, waiting)
    if number not in reached:
        return set()
    return {n for n in reached if number in _reach(n, waiting)}


def _series(args: argparse.Namespace, host: Host) -> int:
    numbers = list(dict.fromkeys(args.numbers))
    series = [host.issue(number) for number in numbers]
    parallel = for_checkout(args.repo).get("autopilot.parallel")
    starts = _starts(series)
    if args.json:
        found = [
            {
                **issue.as_json(),
                "state": issue.state,
                "start": start,
                "after": after,
                "why": why,
            }
            for issue, (start, after, why) in zip(series, starts, strict=True)
        ]
        print(json.dumps({"parallel": parallel, "series": found}, indent=2))
        return 0
    print(f"Series of {len(series)}, up to {parallel} at once (autopilot.parallel):")
    for issue, (start, after, why) in zip(series, starts, strict=True):
        if start == AFTER:
            when = f"after {', '.join(named_issue(n) for n in after)}"
        else:
            when = f"{start}, {why}" if why else start
        print(f"{_line(issue)} → {when}")
    return 0


def run(args: argparse.Namespace, host: Host) -> int:
    if args.numbers:
        if args.limit is not None:
            print("pacenotes: give issue numbers or --limit, not both", file=sys.stderr)
            return 2
        return _series(args, host)
    incomplete = ""
    try:
        issues = host.issues(limit=None)
    except IncompleteRead as error:
        issues = list(error.issues)
        incomplete = str(error)
    limit = (
        args.limit
        if args.limit is not None
        else for_checkout(args.repo).get("next.limit")
    )
    best = ranked(issues)[: max(limit, 0)]
    doing = [i for i in with_status(issues, "doing") if not i.waits_on]
    blocked = held(issues)
    holding = Holding(args.repo, host) if doing else None
    holds = {issue.number: holding.of(issue) for issue in doing} if holding else {}
    if incomplete:
        print(f"pacenotes: the issue list is incomplete: {incomplete}", file=sys.stderr)
    if args.json:
        found: dict[str, Any] = {
            "next": [issue.as_json() for issue in best],
            "doing": [
                {**issue.as_json(), "held_by": holds[issue.number].as_json()}
                for issue in doing
            ],
            "blocked": [issue.as_json() for issue in blocked],
        }
        if incomplete:
            found["incomplete"] = incomplete
        print(json.dumps(found, indent=2))
        return 0
    if best:
        print("Next (ready first, then by priority, bugs first, smaller, older):")
        for issue in best:
            print(_line(issue))
    elif incomplete:
        print(
            f"No open issue to take among the {len(issues)} issues read; "
            "the issue list is incomplete."
        )
    else:
        print("No open issue to take.")
    if doing:
        print("Being built, and who holds each among Claude Code's sessions here:")
        for issue in doing:
            print(_line(issue))
            print(f"          held by: {holds[issue.number].said()}")
    if blocked:
        print("Blocked:")
        for issue in blocked:
            print(_line(issue))
    return 0
