from __future__ import annotations

import argparse
import functools
import json
from pathlib import Path

from pacenotes import git, local, proof
from pacenotes.acceptance import (
    ACCEPTANCE,
    DEFERRED,
    PENDING,
    VERIFIED,
    AcceptanceError,
    adding_it,
    blocking,
    changed,
    mark,
    normalize,
    of_issue,
    read,
    render,
    seal_of,
    sealed_state,
    shown,
    summary,
    with_seal,
)
from pacenotes.config import ACCEPTANCE as GATE
from pacenotes.config import TURNED_OFF, for_checkout
from pacenotes.host import Addresses, Host
from pacenotes.issues import Issue
from pacenotes.numbers import named_issue, typed
from pacenotes.sections import find, parse, replace, without_hints
from pacenotes.templates import Inherits, repo_root, said, sections_of


class NotPushedError(AcceptanceError):
    pass


def _locate(host: Host, issue: Issue, addresses: Addresses) -> proof.Locate:
    """Links to the tests of this checkout's commit, which must be on the host."""
    root = repo_root(Path.cwd())
    if root is None:
        return proof.nowhere
    commit = git.head(root)
    at = proof.at_commit(addresses, commit, root)

    @functools.cache
    def pushed() -> bool:
        return local.code_host(host, issue).has_commit(commit)

    def locate(path: str, name: str) -> str:
        url = at(path, name)
        if url and not pushed():
            raise NotPushedError(
                f"{commit[:7]} is not on {host.name} yet, the link to {name} would be "
                f"dead: `pacenotes pr {typed(issue.number)}` pushes it"
            )
        return url

    return locate


def run(args: argparse.Namespace, host: Host) -> int:
    marks = {
        VERIFIED: args.proof,
        DEFERRED: args.defer,
        PENDING: "" if args.reset else None,
    }
    given = {status: note for status, note in marks.items() if note is not None}
    if args.ids and len(given) != 1:
        raise AcceptanceError(
            "say how the criteria stand: --proof TEXT, --defer HOW or --reset"
        )
    if given and not args.ids:
        raise AcceptanceError("name the criteria: AC-1 AC-2…")
    if args.format and given:
        raise AcceptanceError(
            "--format rewrites the section alone: mark criteria after"
        )
    issue = host.issue(args.number)
    addresses = local.addresses(host, issue)
    body = issue.body
    template = sections_of(
        body,
        issue.labels,
        Path.cwd(),
        args.repo,
        host.layout,
        Inherits(host.inherited),
    )
    present, criteria, malformed = of_issue(body)
    seal = seal_of(body)
    needed = bool(for_checkout(args.repo).get(GATE))
    without = not (present or needed or given or args.format)
    if without and not args.json:
        print(f"{named_issue(args.number)}: no criteria, acceptance is {TURNED_OFF}")
        return 0
    if not (present or without):
        way = adding_it(args.number, body, issue.labels)
        raise AcceptanceError(
            f"{named_issue(args.number)} has no acceptance section: {way}"
        )
    if args.format and (malformed or any(c.note and not c.shown for c in criteria)):
        _, sections = parse(body)
        content = without_hints(find(sections, ACCEPTANCE).content)
        by_hand = malformed
        criteria, malformed = read(normalize(content, criteria))
        try:
            locate = _locate(host, issue, addresses)
            criteria = shown(criteria, locate, addresses.is_run)
        except NotPushedError:
            if not by_hand:
                raise
        host.edit_body(
            args.number,
            replace(body, ACCEPTANCE, with_seal(render(criteria), seal), template),
        )
    if args.ids and malformed:
        raise AcceptanceError(
            f"{len(malformed)} line(s) out of format would be lost: "
            f"`pacenotes ac {typed(args.number)} --format` first"
        )
    if args.ids:
        [(status, note)] = given.items()
        found: proof.Locate = proof.nowhere
        if status == VERIFIED:
            found = _locate(host, issue, addresses)
        criteria = mark(criteria, args.ids, status, note, found, addresses.is_run)
        host.edit_body(
            args.number,
            replace(body, ACCEPTANCE, with_seal(render(criteria), seal), template),
        )
    if args.json:
        print(
            json.dumps(
                {
                    "criteria": [c.as_json() for c in criteria],
                    "malformed": malformed,
                    "blocking": (
                        blocking(present, criteria, malformed, seal) if needed else ""
                    ),
                    "sealed": seal is not None,
                    "changed_since_seal": changed(seal, criteria),
                },
                ensure_ascii=False,
            )
        )
        return 0
    print(f"{named_issue(args.number)} {summary(criteria)}")
    print(f"language: {said(body)}")
    if not needed:
        print(f"acceptance is {TURNED_OFF}: they hold nothing")
    if seal is not None:
        print(f"seal: {sealed_state(args.number, seal, criteria)}")
    width = max((len(c.id) for c in criteria), default=0)
    for c in criteria:
        note = f"\n    {c.note}" if c.note else ""
        print(f"{c.id.ljust(width)}  {c.status:<8}  {c.text}{note}")
    for line in malformed:
        print(f"out of format: {line}")
    if malformed:
        print(
            f"pacenotes ac {typed(args.number)} --format puts each line in format, "
            "one criterion a line"
        )
    return 0
