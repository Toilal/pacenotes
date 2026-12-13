from __future__ import annotations

import argparse
from pathlib import Path

from pacenotes import hosts
from pacenotes.acceptance import adding_it, of_issue
from pacenotes.host import WAITS_ON, Host, HostError, need
from pacenotes.schema import (
    KIND_LABELS,
    PRIORITY_LABELS,
    PRIORITY_PREFIX,
    SIZE_PREFIX,
    SIZES,
    STATUS_PREFIX,
    current_name,
)
from pacenotes.sections import checks

GROUPS = ("kind", "priority", "size", "status")


def _group(label: str) -> str | None:
    if label in KIND_LABELS.values():
        return "kind"
    if label in PRIORITY_LABELS:
        return "priority"
    if label.startswith(SIZE_PREFIX) and label[len(SIZE_PREFIX) :] in SIZES:
        return "size"
    if label.startswith(STATUS_PREFIX):
        return "status"
    return None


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
            "nothing to set: give --kind, --priority, --size, --status or --blocked-by"
        )
    wanted = {
        "kind": KIND_LABELS[kind] if kind else None,
        "priority": f"{PRIORITY_PREFIX}{priority}" if priority else None,
        "size": f"{SIZE_PREFIX}{size}" if size else None,
        "status": None if status in (None, "none") else f"{STATUS_PREFIX}{status}",
    }
    issue = host.issue(number)
    groups = {label.name: _group(current_name(label)) for label in issue.host_labels}
    if status == "ready" and not force:
        body = issue.body
        unticked = [box for box, ticked in checks(body) if not ticked]
        if unticked:
            raise HostError(
                f"#{number} is not ready: unticked {', '.join(unticked)} "
                f"(pacenotes check {number} …, or --force)"
            )
        present, criteria, malformed = of_issue(body)
        if not present:
            raise HostError(
                f"#{number} is not ready: no acceptance section "
                f"({adding_it(number, body, issue.labels)}, or --force)"
            )
        if malformed or not criteria:
            why = (
                f"{len(malformed)} acceptance line(s) out of format"
                if malformed
                else "no acceptance criteria"
            )
            raise HostError(
                f"#{number} is not ready: {why} (pacenotes ac {number}, or --force)"
            )
    add = [str(wanted[g]) for g in given if wanted[g] and wanted[g] not in groups]
    remove = [x for x, g in groups.items() if g in given and x != wanted[g or ""]]
    if not add and not remove:
        return []
    host.label(number, add=add, remove=remove)
    return [f"+{x}" for x in add] + [f"-{x}" for x in remove]


def describe(number: int, changes: list[str]) -> str:
    return f"#{number}: {' '.join(changes) if changes else 'nothing to change'}"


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
        changes += [f"+blocked-by:#{n}" for n in added]
    removed = [n for n in dict.fromkeys(remove) if n in linked]
    if removed:
        host.wait_on(number, remove=removed)
        changes += [f"-blocked-by:#{n}" for n in removed]


def run(args: argparse.Namespace, host: Host) -> int:
    hosts.refuse_other(args.repo, Path.cwd())
    labelled = (args.kind, args.priority, args.size, args.status)
    linked = bool(args.blocked_by or args.not_blocked_by)
    if linked:
        need(host, WAITS_ON, "--blocked-by")
    changes = []
    if any(labelled) or not linked:
        changes = relabel(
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
        try:
            relink(host, args.number, add, remove, changes)
        except HostError as error:
            if changes:
                done = " ".join(changes)
                raise HostError(f"{error} (done on #{args.number}: {done})") from None
            raise
    print(describe(args.number, changes))
    return 0
