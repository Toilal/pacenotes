from __future__ import annotations

import argparse

from pacenotes import gh
from pacenotes.acceptance import of_issue
from pacenotes.issues import repository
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
    number: int,
    repo: str | None,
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
        raise gh.GhError(
            "nothing to set: give --kind, --priority, --size, --status or --blocked-by"
        )
    wanted = {
        "kind": KIND_LABELS[kind] if kind else None,
        "priority": f"{PRIORITY_PREFIX}{priority}" if priority else None,
        "size": f"{SIZE_PREFIX}{size}" if size else None,
        "status": None if status in (None, "none") else f"{STATUS_PREFIX}{status}",
    }
    item = gh.run_json(
        ["issue", "view", str(number), "--json", "number,labels,body"], repo
    )
    groups = {
        str(label["name"]): _group(current_name(label))
        for label in item.get("labels", [])
    }
    if status == "ready" and not force:
        body = str(item.get("body") or "")
        unticked = [box for box, ticked in checks(body) if not ticked]
        if unticked:
            raise gh.GhError(
                f"#{number} is not ready: unticked {', '.join(unticked)} "
                f"(pacenotes check {number} …, or --force)"
            )
        present, criteria, malformed = of_issue(body)
        if present and (malformed or not criteria):
            why = (
                f"{len(malformed)} acceptance line(s) out of format"
                if malformed
                else "no acceptance criteria"
            )
            raise gh.GhError(
                f"#{number} is not ready: {why} (pacenotes ac {number}, or --force)"
            )
    add = [str(wanted[g]) for g in given if wanted[g] and wanted[g] not in groups]
    remove = [x for x, g in groups.items() if g in given and x != wanted[g or ""]]
    if not add and not remove:
        return []
    # One edit would remove even when it fails to add.
    for option, names in (("--add-label", add), ("--remove-label", remove)):
        if names:
            try:
                gh.run(["issue", "edit", str(number), option, ",".join(names)], repo)
            except gh.GhError as error:
                raise gh.missing_label_hint(error) from None
    return [f"+{x}" for x in add] + [f"-{x}" for x in remove]


def describe(number: int, changes: list[str]) -> str:
    return f"#{number}: {' '.join(changes) if changes else 'nothing to change'}"


def relink(
    number: int,
    repo: str | None,
    add: list[int],
    remove: list[int],
    changes: list[str],
) -> None:
    """Adds the *blocked by* links the issue lacks and removes those it has, GitHub's
    own, each change appended to `changes` once GitHub has it."""
    item = gh.run_json(["issue", "view", str(number), "--json", "url,blockedBy"], repo)
    own = repository(str(item.get("url", "")))
    linked = {
        int(blocker["number"])
        for blocker in (item.get("blockedBy") or {}).get("nodes") or []
        if repository(str(blocker.get("url", ""))) == own
    }
    for option, sign, numbers in (
        ("--add-blocked-by", "+", [n for n in dict.fromkeys(add) if n not in linked]),
        ("--remove-blocked-by", "-", [n for n in dict.fromkeys(remove) if n in linked]),
    ):
        if numbers:
            joined = ",".join(map(str, numbers))
            gh.run(["issue", "edit", str(number), option, joined], repo)
            changes += [f"{sign}blocked-by:#{n}" for n in numbers]


def run(args: argparse.Namespace) -> int:
    labelled = (args.kind, args.priority, args.size, args.status)
    linked = bool(args.blocked_by or args.not_blocked_by)
    changes = []
    if any(labelled) or not linked:
        changes = relabel(
            args.number,
            args.repo,
            kind=args.kind,
            priority=args.priority,
            size=args.size,
            status=args.status,
            force=args.force,
        )
    if linked:
        add, remove = args.blocked_by or [], args.not_blocked_by or []
        try:
            relink(args.number, args.repo, add, remove, changes)
        except gh.GhError as error:
            if changes:
                done = " ".join(changes)
                raise gh.GhError(f"{error} (done on #{args.number}: {done})") from None
            raise
    print(describe(args.number, changes))
    return 0
