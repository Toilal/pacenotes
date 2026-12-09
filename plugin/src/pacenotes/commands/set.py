from __future__ import annotations

import argparse

from pacenotes import gh
from pacenotes.schema import (
    KIND_LABELS,
    PRIORITIES,
    SIZE_PREFIX,
    SIZES,
    STATUS_PREFIX,
)
from pacenotes.sections import checks


def _group(label: str) -> str | None:
    if label in KIND_LABELS.values():
        return "kind"
    if label in PRIORITIES:
        return "priority"
    if label.startswith(SIZE_PREFIX) and label[len(SIZE_PREFIX) :] in SIZES:
        return "size"
    if label.startswith(STATUS_PREFIX):
        return "status"
    return None


def run(args: argparse.Namespace) -> int:
    wanted = {
        "kind": KIND_LABELS[args.kind] if args.kind else None,
        "priority": args.priority,
        "size": f"{SIZE_PREFIX}{args.size}" if args.size else None,
        "status": (
            None if args.status in (None, "none") else f"{STATUS_PREFIX}{args.status}"
        ),
    }
    given = [
        group
        for group, option in (
            ("kind", args.kind),
            ("priority", args.priority),
            ("size", args.size),
            ("status", args.status),
        )
        if option
    ]
    if not given:
        raise gh.GhError("nothing to set: give --kind, --priority, --size or --status")
    item = gh.run_json(
        ["issue", "view", str(args.number), "--json", "number,labels,body"], args.repo
    )
    labels = [str(label["name"]) for label in item.get("labels", [])]
    if args.status == "ready" and not args.force:
        unticked = [
            box for box, ticked in checks(str(item.get("body") or "")) if not ticked
        ]
        if unticked:
            raise gh.GhError(
                f"#{args.number} is not ready: unticked {', '.join(unticked)} "
                f"(pacenotes check {args.number} …, or --force)"
            )
    add = [wanted[g] for g in given if wanted[g] and wanted[g] not in labels]
    remove = [x for x in labels if _group(x) in given and x != wanted[_group(x) or ""]]
    if not add and not remove:
        print(f"#{args.number}: nothing to change")
        return 0
    edit = ["issue", "edit", str(args.number)]
    if add:
        edit += ["--add-label", ",".join(str(x) for x in add)]
    if remove:
        edit += ["--remove-label", ",".join(remove)]
    try:
        gh.run(edit, args.repo)
    except gh.GhError as error:
        raise gh.missing_label_hint(error) from None
    changes = [f"+{x}" for x in add] + [f"-{x}" for x in remove]
    print(f"#{args.number}: {' '.join(str(x) for x in changes)}")
    return 0
