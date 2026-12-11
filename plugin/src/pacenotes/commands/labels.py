from __future__ import annotations

import argparse
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from pacenotes import gh
from pacenotes.schema import LABELS, OLD_NAMES, PRIORITY_LABELS, Label, current_name


@dataclass(frozen=True)
class Plan:
    create: list[Label]
    update: list[Label]
    kept: list[Label]
    others: list[Label]
    rename: list[tuple[str, Label]]
    merge: list[tuple[str, Label]]


def plan(existing: Iterable[Mapping[str, Any]]) -> Plan:
    """What to do for each label. One under an old name, or in another case, is renamed;
    an old one is merged into the label that has its current name already."""
    by_name = {str(label["name"]).lower(): label for label in existing}
    old = {
        current_name(label): str(label["name"])
        for label in by_name.values()
        if current_name(label) != label["name"]
    }
    ours = {label.name.lower() for label in LABELS}
    create, update, kept = [], [], []
    rename: list[tuple[str, Label]] = []
    merge: list[tuple[str, Label]] = []
    for label in LABELS:
        found = by_name.get(label.name.lower())
        if found and label.name in old:
            merge.append((old[label.name], label))
        if found and found["name"] != label.name:
            rename.append((str(found["name"]), label))
        elif not found and label.name in old:
            rename.append((old[label.name], label))
        elif not found:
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
        if name not in ours and label["name"] not in old.values()
    ]
    return Plan(create, update, kept, others, rename, merge)


def _merge(old: str, label: Label, repo: str | None) -> None:
    """Gives the label to the issues and pull requests that have the old one and no
    priority, then deletes the old one."""
    # `gh issue list --label` is a search, which stops at 1000 results.
    every = gh.api(
        f"issues?labels={quote(old)}&state=all&per_page=100",
        repo,
        "--paginate",
        "--jq",
        ".[] | {number, labels: [.labels[].name]}",
    )
    for issue in map(json.loads, every.splitlines()):
        if not any(name in PRIORITY_LABELS for name in issue["labels"]):
            added = ["-f", f"labels[]={label.name}", "--silent"]
            gh.api(f"issues/{issue['number']}/labels", repo, *added)
    gh.run(["label", "delete", old, "--yes"], repo)


def of_template(labels: list[str], repo: str | None, prioritized: bool) -> list[str]:
    """A template's labels by the names the repository has for them, without its
    priority for an issue that has another."""
    there = {}
    if any(name in OLD_NAMES for name in labels):
        found = gh.run_json(
            ["label", "list", "--limit", "500", "--json", "name,description"], repo
        )
        there = {str(label["name"]): current_name(label) for label in found}
    kept = [name if name in there else OLD_NAMES.get(name, name) for name in labels]
    if prioritized:
        return [x for x in kept if there.get(x, x) not in PRIORITY_LABELS]
    return kept


def step(repo: str | None, apply: bool) -> int:
    """Shows every label and what it means and, with `apply`, creates or updates those
    that need it. Returns how many changes there are."""
    existing = gh.run_json(
        ["label", "list", "--limit", "500", "--json", "name,color,description"], repo
    )
    found = plan(existing)
    for old, label in found.rename:
        print(f"+ {label.name}, renamed from {old}: {label.description}")
    for old, label in found.merge:
        print(f"~ {old} → {label.name}, which its issues get before {old} is deleted")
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
    count = len(changes) + len(found.rename) + len(found.merge)
    if apply:
        for old, label in found.rename:
            look = ["--color", label.color, "--description", label.description]
            gh.run(["label", "edit", old, "--name", label.name, *look], repo)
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
        for old, label in found.merge:
            _merge(old, label, repo)
        if count:
            print(f"Applied {count} label(s).")
    return count


def run(args: argparse.Namespace) -> int:
    if step(args.repo, apply=False):
        repo = f" --repo {args.repo}" if args.repo else ""
        print(
            f"`pacenotes setup --apply{repo}` creates or renames (+) and updates (~) "
            f"these labels, and writes the templates of the issues and of the "
            f"pull requests."
        )
    return 0
