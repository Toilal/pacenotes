from __future__ import annotations

import argparse
from pathlib import Path

from pacenotes import local
from pacenotes.acceptance import (
    ACCEPTANCE,
    adding_it,
    changed,
    of_issue,
    seal_of,
    sealing,
    with_seal,
)
from pacenotes.config import ACCEPTANCE as GATE
from pacenotes.config import for_checkout
from pacenotes.host import WAITS_ON, Host, HostError, need
from pacenotes.numbers import named_issue, typed
from pacenotes.schema import (
    KIND_LABELS,
    PRIORITY_PREFIX,
    SIZE_PREFIX,
    STATUS_PREFIX,
    current_name,
    group_of,
    status_spelling,
)
from pacenotes.sections import checks, find, parse, replace

GROUPS = ("kind", "priority", "size", "status")


def relabel(
    host: Host,
    number: int,
    *,
    kind: str | None = None,
    priority: str | None = None,
    size: str | None = None,
    status: str | None = None,
    force: bool = False,
) -> list[str]:
    """Sets one label per group given, replacing the issue's other label of that
    group; `status="none"` removes the status. Returns the changes, `+x` and `-y`."""
    options = {"kind": kind, "priority": priority, "size": size, "status": status}
    given = [group for group in GROUPS if options[group]]
    if not given:
        raise HostError(
            "nothing to set: give --kind, --priority, --size, --status, --blocked-by "
            "or --local, and for an issue of the fork alone --title, --close or "
            "--reopen"
        )
    wanted = {
        "kind": KIND_LABELS[kind] if kind else None,
        "priority": f"{PRIORITY_PREFIX}{priority}" if priority else None,
        "size": f"{SIZE_PREFIX}{size}" if size else None,
        "status": None if status in (None, "none") else f"{STATUS_PREFIX}{status}",
    }
    issue = host.issue(number)
    groups = {label.name: group_of(current_name(label)) for label in issue.host_labels}
    accepting = status == "ready" and bool(for_checkout().get(GATE))
    if status == "ready" and not force:
        body = issue.body
        unticked = [box for box, ticked in checks(body) if not ticked]
        if unticked:
            raise HostError(
                f"{named_issue(number)} is not ready: unticked {', '.join(unticked)} "
                f"(pacenotes check {typed(number)} …, or --force)"
            )
        present, criteria, malformed = of_issue(body)
        if accepting and not present:
            raise HostError(
                f"{named_issue(number)} is not ready: no acceptance section "
                f"({adding_it(number, body, issue.labels)}, or --force)"
            )
        if accepting and (malformed or not criteria):
            why = (
                f"{len(malformed)} acceptance line(s) out of format"
                if malformed
                else "no acceptance criteria"
            )
            raise HostError(
                f"{named_issue(number)} is not ready: {why} (pacenotes ac "
                f"{typed(number)}, or --force)"
            )
    existing = {status_spelling(name) for name in groups}
    add = [str(wanted[g]) for g in given if wanted[g] and wanted[g] not in existing]
    remove = [
        x
        for x, g in groups.items()
        if g in given and status_spelling(x) != wanted[g or ""]
    ]
    if add or remove:
        host.label(number, add=add, remove=remove)
    sealed = _seal(host, number, issue.body) if accepting else []
    return [f"+{x}" for x in add] + [f"-{x}" for x in remove] + sealed


def _seal(host: Host, number: int, body: str) -> list[str]:
    """Seals the criteria of an issue made ready that has no seal yet; one already
    sealed keeps it: making it ready again approves nothing it changed."""
    present, criteria, malformed = of_issue(body)
    if not present or malformed or not criteria:
        why = (
            "no acceptance section"
            if not present
            else f"{len(malformed)} acceptance line(s) out of format"
            if malformed
            else "no acceptance criteria"
        )
        print(
            f"{named_issue(number)}: not sealed, {why}: `pacenotes seal "
            f"{typed(number)}` once fixed"
        )
        return []
    seal = seal_of(body)
    if seal is not None:
        since = changed(seal, criteria)
        if not since:
            return []
        print(
            f"{named_issue(number)}: seal kept, changed since: {since} (`pacenotes "
            f"seal {typed(number)}`)"
        )
        return []
    _, sections = parse(body)
    content = with_seal(find(sections, ACCEPTANCE).content, sealing(criteria))
    host.edit_body(number, replace(body, ACCEPTANCE, content))
    return [f"+ac-sealed:{','.join(c.id for c in criteria)}"]


def describe(number: int, changes: list[str]) -> str:
    return (
        f"{named_issue(number)}: "
        f"{' '.join(changes) if changes else 'nothing to change'}"
    )


def relink(
    host: Host,
    number: int,
    add: list[int],
    remove: list[int],
    changes: list[str],
) -> None:
    """Adds the issues of the repository it waits on that it lacks and removes those it
    has, each change appended to `changes` once the host has it."""
    linked = set(host.issue(number).blockers)
    added = [n for n in dict.fromkeys(add) if n not in linked]
    if added:
        host.wait_on(number, add=added)
        changes += [f"+blocked-by:{named_issue(n)}" for n in added]
    removed = [n for n in dict.fromkeys(remove) if n in linked]
    if removed:
        host.wait_on(number, remove=removed)
        changes += [f"-blocked-by:{named_issue(n)}" for n in removed]


def run(args: argparse.Namespace, host: Host) -> int:
    labelled = (args.kind, args.priority, args.size, args.status)
    linked = bool(args.blocked_by or args.not_blocked_by)
    if linked:
        need(host, WAITS_ON, "--blocked-by")
    changes: list[str] = []
    try:
        if args.title is not None or args.close or args.reopen:
            local.change_own(
                host,
                args.number,
                changes,
                title=args.title,
                closed_as=(args.close or "").replace("-", " ") or None,
                reopen=args.reopen,
            )
        if args.local:
            local.keep(host, args.number, Path.cwd())
            changes.append("kept on the fork")
        elif args.local is False:
            local.show_again(host, args.number, Path.cwd())
            changes.append("no longer kept on the fork")
        if any(labelled) or not (linked or changes):
            changes += relabel(
                host,
                args.number,
                kind=args.kind,
                priority=args.priority,
                size=args.size,
                status=args.status,
                force=args.force,
            )
        if linked:
            add, remove = args.blocked_by or [], args.not_blocked_by or []
            relink(host, args.number, add, remove, changes)
    except HostError as error:
        if changes:
            done = " ".join(changes)
            raise HostError(
                f"{error} (done on {named_issue(args.number)}: {done})"
            ) from None
        raise
    print(describe(args.number, changes))
    return 0
