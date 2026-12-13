from __future__ import annotations

import argparse
import json
from pathlib import Path

from pacenotes import git
from pacenotes.commands.branch import named_for
from pacenotes.config import for_checkout
from pacenotes.host import OPEN, Host, HostError
from pacenotes.issues import Issue, held, ranked, with_status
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


def _line(issue: Issue) -> str:
    columns = (
        f"#{issue.number}",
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


def run(args: argparse.Namespace, host: Host) -> int:
    issues = host.issues()
    limit = (
        args.limit
        if args.limit is not None
        else for_checkout(args.repo).get("next.limit")
    )
    best = ranked(issues)[: max(limit, 0)]
    doing = with_status(issues, "doing")
    blocked = held(issues)
    holding = Holding(args.repo, host) if doing else None
    holds = {issue.number: holding.of(issue) for issue in doing} if holding else {}
    if args.json:
        print(
            json.dumps(
                {
                    "next": [issue.as_json() for issue in best],
                    "doing": [
                        {**issue.as_json(), "held_by": holds[issue.number].as_json()}
                        for issue in doing
                    ],
                    "blocked": [issue.as_json() for issue in blocked],
                },
                indent=2,
            )
        )
        return 0
    if best:
        print("Next (ready first, then by priority, bugs first, smaller, older):")
        for issue in best:
            print(_line(issue))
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
