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
    kept: list[Label]
    others: list[Label]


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
            kept.append(label)
    others = [
        Label(
            str(label["name"]),
            str(label.get("color") or ""),
            str(label.get("description") or ""),
        )
        for name, label in sorted(by_name.items())
        if name not in ours
    ]
    return Plan(create, update, kept, others)


def step(repo: str | None, apply: bool) -> int:
    """Shows every label and what it means and, with `apply`, creates or updates those
    that need it. Returns how many changes there are."""
    existing = gh.run_json(
        ["label", "list", "--limit", "500", "--json", "name,color,description"], repo
    )
    found = plan(existing)
    for label in found.create:
        print(f"+ {label.name}: {label.description}")
    for label in found.update:
        print(f"~ {label.name}: {label.description} (#{label.color})")
    for label in found.kept:
        print(f"= {label.name}: {label.description}")
    if found.others:
        print("The repository's own, kept:")
        for label in found.others:
            print(
                f"  {label.name}{f': {label.description}' if label.description else ''}"
            )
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
    if step(args.repo, apply=False):
        repo = f" --repo {args.repo}" if args.repo else ""
        print(
            f"`pacenotes setup --apply{repo}` creates (+) and updates (~) these "
            f"labels, and writes the issue templates."
        )
    return 0
