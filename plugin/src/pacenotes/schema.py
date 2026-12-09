"""The labels that make a repository's issues a database: what kind of work an issue
is (one per issue template), how urgent and how big, and where it stands."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Label:
    name: str
    color: str
    description: str


STATUS_PREFIX = "status:"
SIZE_PREFIX = "size:"
KIND_PREFIX = "type:"

KIND_LABELS = {kind: f"{KIND_PREFIX}{kind}" for kind in ("feature", "bug", "tech")}
# GitHub's default labels an issue may carry instead, read to pick its template.
KIND_ALIASES = {"bug": "bug", "enhancement": "feature", "documentation": "tech"}
PRIORITIES = ("P1", "P2", "P3")
SIZES = ("XS", "S", "M", "L", "XL")
STATUSES = ("refine", "ready", "doing", "blocked")

LABELS = (
    Label("type:feature", "a2eeef", "A new behaviour, specified for development"),
    Label("type:bug", "d73a4a", "Something does not work as it should"),
    Label(
        "type:tech", "c5def5", "Migration, dependencies, infrastructure, refactoring"
    ),
    Label("P1", "b60205", "Priority: now"),
    Label("P2", "d93f0b", "Priority: next"),
    Label("P3", "fef2c0", "Priority: later"),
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


def kind_of(labels: list[str]) -> str | None:
    """The template kind an issue's labels name, its own kind label first."""
    for label in labels:
        for kind, kind_label in KIND_LABELS.items():
            if label == kind_label:
                return kind
    return next((KIND_ALIASES[x] for x in labels if x in KIND_ALIASES), None)


def status_label(status: str) -> str:
    return f"{STATUS_PREFIX}{status}"
