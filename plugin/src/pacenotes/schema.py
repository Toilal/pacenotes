"""The labels that make a repository's issues a database: what kind of work an issue
is (one per issue template), how urgent and how big, and where it stands."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Label:
    name: str
    color: str
    description: str


STATUS_PREFIX = "status:"
PRIORITY_PREFIX = "priority:"
SIZE_PREFIX = "size:"
KIND_PREFIX = "type:"

KIND_LABELS = {kind: f"{KIND_PREFIX}{kind}" for kind in ("feature", "bug", "tech")}
# GitHub's default labels an issue may carry instead, read to pick its template.
KIND_ALIASES = {"bug": "bug", "enhancement": "feature", "documentation": "tech"}
PRIORITIES = ("high", "medium", "low")
PRIORITY_LABELS = tuple(f"{PRIORITY_PREFIX}{priority}" for priority in PRIORITIES)
SIZES = ("XS", "S", "M", "L", "XL")
STATUSES = ("refine", "ready", "doing", "blocked")
STATUS_LABELS = frozenset(f"{STATUS_PREFIX}{status}" for status in STATUSES)

LABELS = (
    Label("type:feature", "a2eeef", "A new behaviour, specified for development"),
    Label("type:bug", "d73a4a", "Something does not work as it should"),
    Label(
        "type:tech", "c5def5", "Migration, dependencies, infrastructure, refactoring"
    ),
    Label("priority:high", "b60205", "Priority: now"),
    Label("priority:medium", "d93f0b", "Priority: next"),
    Label("priority:low", "fef2c0", "Priority: later"),
    Label("size:XS", "e6f4ea", "One spot, nothing to decide, no risk"),
    Label("size:S", "c2e0c6", "One module, a clear behaviour, a local risk"),
    Label("size:M", "7fd18b", "Several modules or two layers, a few points settled"),
    Label("size:L", "2c974b", "Several layers or a public interface, a migration"),
    Label("size:XL", "1a5c2e", "Too big for one PR, or too unknown: split it"),
    Label("status:refine", "ededed", "Open questions left: refine before building"),
    Label("status:ready", "0e8a16", "Refined and validated: ready to build"),
    Label("status:doing", "1d76db", "Being built"),
    Label("status:blocked", "000000", "Waiting on something outside the issue"),
)

# Other names these labels may have until `setup` renames them.
OLD_NAMES = {"P1": "priority:high", "P2": "priority:medium", "P3": "priority:low"}


def group_of(name: str) -> str | None:
    """What a label of pacenotes says of an issue, which has one of each at most: None
    for one of the repository's own."""
    if name in KIND_LABELS.values():
        return "kind"
    if name in PRIORITY_LABELS:
        return "priority"
    if name.startswith(SIZE_PREFIX) and name[len(SIZE_PREFIX) :] in SIZES:
        return "size"
    if name.lower() in STATUS_LABELS:
        return "status"
    return None


def current_name(label: Label) -> str:
    """The name of a label as its host gives it, or the one that replaces it. Only its
    description tells pacenotes' `P1` from one of the repository's own."""
    described = {ours.name: ours.description for ours in LABELS}
    new = OLD_NAMES.get(label.name, label.name)
    return new if label.description == described.get(new) else label.name


def current_names(labels: Iterable[Label]) -> list[str]:
    """The labels of an issue by their current names, an old one left out when the
    issue has a priority under its current name."""
    found = [(label.name, current_name(label)) for label in labels]
    prioritized = any(name in PRIORITY_LABELS for name, _ in found)
    return [new for name, new in found if name == new or not prioritized]


def kind_of(labels: list[str]) -> str | None:
    """The template kind an issue's labels name, its own kind label first."""
    for label in labels:
        for kind, kind_label in KIND_LABELS.items():
            if label == kind_label:
                return kind
    return next((KIND_ALIASES[x] for x in labels if x in KIND_ALIASES), None)


def status_label(status: str) -> str:
    return f"{STATUS_PREFIX}{status}"


def status_spelling(name: str) -> str:
    """Match declared statuses as setup matches inherited labels."""
    return name.lower() if name.lower() in STATUS_LABELS else name
