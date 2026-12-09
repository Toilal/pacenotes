from __future__ import annotations

import argparse
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from pacenotes import gh
from pacenotes.schema import LABELS, Label


@dataclass(frozen=True)
class Plan:
    create: list[Label]
    update: list[Label]
    kept: list[str]
    others: list[str]


def plan(existing: Iterable[Mapping[str, Any]]) -> Plan:
    by_name = {str(label["name"]).lower(): label for label in existing}
    ours = {label.name.lower() for label in LABELS}
    create, update, kept = [], [], []
    for label in LABELS:
        found = by_name.get(label.name.lower())
        if found is None:
            create.append(label)
        elif (
            str(found.get("color", "")).lower() != label.color
            or found.get("description", "") != label.description
        ):
            update.append(label)
        else:
            kept.append(label.name)
    others = sorted(
        str(label["name"]) for name, label in by_name.items() if name not in ours
    )
    return Plan(create, update, kept, others)


def step(repo: str | None, apply: bool) -> int:
    """Shows the labels to create or update and, with `apply`, does it. Returns how
    many changes there are."""
    existing = gh.run_json(
        ["label", "list", "--limit", "500", "--json", "name,color,description"], repo
    )
    found = plan(existing)
    for label in found.create:
        print(f"+ {label.name}: {label.description}")
    for label in found.update:
        print(f"~ {label.name}: {label.description} (#{label.color})")
    print(f"{len(found.kept)} up to date", end="")
    print(f", {len(found.others)} of the repository's own kept" if found.others else "")
    if found.others:
        print("  " + ", ".join(found.others))
    changes = found.create + found.update
    if apply:
        for label in changes:
            gh.run(
                [
                    "label",
                    "create",
                    label.name,
                    "--color",
                    label.color,
                    "--description",
                    label.description,
                    "--force",
                ],
                repo,
            )
        if changes:
            print(f"Applied {len(changes)} label(s).")
    return len(changes)


def run(args: argparse.Namespace) -> int:
    if step(args.repo, args.apply) and not args.apply:
        print("Run again with --apply to create (+) and update (~) these labels.")
    return 0
