"""The labels that make a repository's issues a database: what kind of work an issue
is, how urgent and how big, and where it stands."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Label:
    name: str
    color: str
    description: str


STATUS_PREFIX = "status:"
SIZE_PREFIX = "size:"

KINDS = ("bug", "enhancement", "robustness", "tooling", "documentation")
PRIORITIES = ("P1", "P2", "P3")
SIZES = ("S", "M", "L")
STATUSES = ("refine", "ready", "doing", "blocked")

LABELS = (
    Label("bug", "d73a4a", "Something does not work as it should"),
    Label("enhancement", "a2eeef", "A new behaviour or an improvement"),
    Label("robustness", "fbca04", "Holds up better under failure, load or bad input"),
    Label("tooling", "c5def5", "Build, CI, tests or developer tools"),
    Label("documentation", "0075ca", "Documentation only"),
    Label("P1", "b60205", "Priority: now"),
    Label("P2", "d93f0b", "Priority: next"),
    Label("P3", "fef2c0", "Priority: later"),
    Label("size:S", "c2e0c6", "A few hours at most"),
    Label("size:M", "7fd18b", "About a day"),
    Label("size:L", "2c974b", "Several days: consider splitting it"),
    Label("status:refine", "ededed", "Open questions left: refine before building"),
    Label("status:ready", "0e8a16", "Refined and validated: ready to build"),
    Label("status:doing", "1d76db", "Being built"),
    Label("status:blocked", "000000", "Waiting on something outside the issue"),
)


def status_label(status: str) -> str:
    return f"{STATUS_PREFIX}{status}"
