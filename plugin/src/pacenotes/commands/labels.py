from __future__ import annotations

import argparse
from collections.abc import Iterable
from dataclasses import dataclass, field

from pacenotes.host import Host
from pacenotes.schema import LABELS, OLD_NAMES, PRIORITY_LABELS, Label, current_name


@dataclass(frozen=True)
class Plan:
    create: list[Label]
    update: list[Label]
    kept: list[Label]
    others: list[Label]
    rename: list[tuple[str, Label]]
    merge: list[tuple[str, Label]]
    inherited: list[Label] = field(default_factory=list)


def plan(existing: Iterable[Label], inherited: Iterable[Label] = ()) -> Plan:
    """What to do for each label the repository holds itself, `existing`. One under an
    old name, or in another case, is renamed; an old one is merged into the label that
    has its current name already. One the repository inherits counts as its own, left as
    it is: it can only be changed where it is held, and its name taken by none of the
    repository's, which are merged into it."""
    by_name = {label.name.lower(): label for label in existing}
    from_owner = {label.name.lower() for label in inherited}
    old = {
        current_name(label): label.name
        for label in by_name.values()
        if current_name(label) != label.name
    }
    ours = {label.name.lower() for label in LABELS}
    create, update, kept, inheriting = [], [], [], []
    rename: list[tuple[str, Label]] = []
    merge: list[tuple[str, Label]] = []
    for label in LABELS:
        found = by_name.get(label.name.lower())
        if label.name.lower() in from_owner and (not found or found.name != label.name):
            if found:
                merge.append((found.name, label))
            if label.name in old:
                merge.append((old[label.name], label))
            inheriting.append(label)
            continue
        if found and label.name in old:
            merge.append((old[label.name], label))
        if found and found.name != label.name:
            rename.append((found.name, label))
        elif not found and label.name in old:
            rename.append((old[label.name], label))
        elif not found:
            create.append(label)
        elif (
            found.color.lower() != label.color or found.description != label.description
        ):
            update.append(label)
        else:
            kept.append(label)
    others = [
        label
        for name, label in sorted(by_name.items())
        if name not in ours and label.name not in old.values()
    ]
    return Plan(create, update, kept, others, rename, merge, inheriting)


def _merge(old: str, label: Label, host: Host) -> None:
    """Gives the label to the issues and pull requests that have the old one and none
    of pacenotes' labels of its group, then deletes the old one."""
    group = label.name.split(":", 1)[0]
    of_its_group = {x.name for x in LABELS if x.name.split(":", 1)[0] == group}
    carrying = host.carrying(old, closed=True, change_requests=True)
    for number, names, change_request in carrying:
        if not of_its_group & set(names):
            host.give_label(number, label.name, change_request=change_request)
    host.delete_label(old)


def of_template(labels: list[str], host: Host, prioritized: bool) -> list[str]:
    """A template's labels by the names the repository has for them, without its
    priority for an issue that has another."""
    there = {}
    if any(name in OLD_NAMES for name in labels):
        there = {label.name: current_name(label) for label in host.labels()}
    kept = [name if name in there else OLD_NAMES.get(name, name) for name in labels]
    if prioritized:
        return [x for x in kept if there.get(x, x) not in PRIORITY_LABELS]
    return kept


def writable(host: Host, wanted: list[str]) -> tuple[list[str], str]:
    """Those of these labels that can be given to an issue, and why the others cannot:
    in contribution mode, who labels and with what is upstream's to choose."""
    if not host.fork:
        return wanted, ""
    if not host.may_label():
        return [], "no label written, you may not label upstream's issues"
    there = {label.name.lower() for label in host.labels()}
    missing = [name for name in wanted if name.lower() not in there]
    if not missing:
        return wanted, ""
    kept = [name for name in wanted if name not in missing]
    return kept, f"labels not written, upstream has none of {', '.join(missing)}"


def step(host: Host, apply: bool, brief: bool = False) -> int:
    """Shows every label and what it means, or with `brief` only those to change, and,
    with `apply`, creates or updates those that need it. Returns how many changes there
    are."""
    found = plan(host.own_labels(), host.inherited_labels())
    for old, label in found.rename:
        print(f"+ {label.name}, renamed from {old}: {label.description}")
    for old, label in found.merge:
        print(f"~ {old} → {label.name}, which its issues get before {old} is deleted")
    for label in found.create:
        print(f"+ {label.name}: {label.description}")
    for label in found.update:
        print(f"~ {label.name}: {label.description} (#{label.color})")
    if brief:
        settled = len(found.kept) + len(found.inherited)
        if settled:
            print(f"= {settled} of pacenotes' {len(LABELS)} labels already there")
    for label in [] if brief else found.kept:
        print(f"= {label.name}: {label.description}")
    for label in [] if brief else found.inherited:
        print(f"= {label.name}: {label.description} (inherited)")
    if found.others and not brief:
        print("The repository's own, kept:")
        for label in found.others:
            print(
                f"  {label.name}{f': {label.description}' if label.description else ''}"
            )
    changes = found.create + found.update
    count = len(changes) + len(found.rename) + len(found.merge)
    if apply:
        for old, label in found.rename:
            host.rename_label(old, label)
        for label in changes:
            host.put_label(label)
        for old, label in found.merge:
            _merge(old, label, host)
        if count:
            print(f"Applied {count} label(s).")
    return count


def run(args: argparse.Namespace, host: Host) -> int:
    if step(host, apply=False):
        repo = f" --repo {args.repo}" if args.repo else ""
        print(
            f"`pacenotes setup --apply{repo}` creates or renames (+) and updates (~) "
            f"these labels, and writes the templates of the issues and of the "
            f"pull requests."
        )
    return 0
