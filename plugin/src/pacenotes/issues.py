"""Open issues read through their labels, and the order to take them in."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from pacenotes.numbers import named_issue, place
from pacenotes.schema import (
    PRIORITIES,
    PRIORITY_PREFIX,
    SIZE_PREFIX,
    SIZES,
    STATUS_LABELS,
    STATUS_PREFIX,
    Label,
    current_names,
    kind_of,
)

TO_TAKE = (None, "refine", "ready")


@dataclass(frozen=True)
class Comment:
    author: str
    created_at: str
    body: str
    url: str
    own: bool


@dataclass(frozen=True)
class Noted:
    """The fork's note of an upstream issue: where it is, when it was taken, whether
    upstream's text changed since, and where the acceptance criteria are: `note`,
    `upstream`, or `removed` from upstream's issue, where they were; `local`, whether
    the issue is kept on the fork, and `request` the number of its local change request
    there, 0 for none yet."""

    address: str
    taken: str = ""
    outdated: bool = False
    criteria: str = ""
    local: bool = False
    request: int = 0


@dataclass(frozen=True)
class Issue:
    """An issue as pacenotes reads it from its host. `waits_on`: its open blockers,
    `#N` in its repository and `owner/repo#N` in another; `blockers`: those of its
    repository, open or closed; `closed_by`: the change requests of its repository
    that close it; `other_url`: its other address, on a host that gives an issue two;
    `closed_as`: `done`, `turned down` or `duplicate` once closed;
    `note`: the fork's, in contribution mode. One that only the fork has is numbered
    below zero, `local#3` being -3, as the change requests of the fork's own repository
    are in `closed_by`."""

    number: int
    title: str
    host_labels: tuple[Label, ...]
    created_at: str
    url: str
    other_url: str = ""
    waits_on: tuple[str, ...] = ()
    body: str = ""
    state: str = "open"
    closed_as: str = ""
    closed_at: str = ""
    blockers: tuple[int, ...] = ()
    closed_by: tuple[int, ...] = ()
    comments: tuple[Comment, ...] = ()
    note: Noted | None = None

    @property
    def local(self) -> bool:
        """Whether nothing of its work is to be shown upstream."""
        return self.note is not None and self.note.local

    @property
    def addresses(self) -> tuple[str, ...]:
        return tuple(filter(None, (self.url, self.other_url)))

    @property
    def labels(self) -> tuple[str, ...]:
        """Its labels by their current names."""
        return tuple(current_names(self.host_labels))

    def _first(self, prefix: str, among: Iterable[str]) -> str | None:
        wanted = {f"{prefix}{value}": value for value in among}
        return next((wanted[label] for label in self.labels if label in wanted), None)

    @property
    def status(self) -> str | None:
        for label in self.labels:
            if label.lower() in STATUS_LABELS:
                return label.lower()[len(STATUS_PREFIX) :]
        return None

    @property
    def priority(self) -> str | None:
        return self._first(PRIORITY_PREFIX, PRIORITIES)

    @property
    def size(self) -> str | None:
        return self._first(SIZE_PREFIX, SIZES)

    @property
    def kind(self) -> str | None:
        return kind_of(list(self.labels))

    def as_json(self) -> dict[str, Any]:
        return {
            "number": self.number,
            **({"name": named_issue(self.number)} if self.number < 0 else {}),
            "title": self.title,
            "status": self.status,
            "priority": self.priority,
            "kind": self.kind,
            "size": self.size,
            "url": self.url,
            "waits_on": list(self.waits_on),
        }


def _rank_of(value: str | None, order: tuple[str, ...]) -> int:
    return order.index(value) if value in order else len(order)


def ranked(issues: Iterable[Issue]) -> list[Issue]:
    """The issues to take next, best first: refined ones before those still to refine,
    then by priority, bugs first, the smaller first, the oldest first. Those being
    built, blocked or waiting on another issue are left out."""
    return sorted(
        (issue for issue in issues if issue.status in TO_TAKE and not issue.waits_on),
        key=lambda issue: (
            issue.status != "ready",
            _rank_of(issue.priority, PRIORITIES),
            issue.kind != "bug",
            _rank_of(issue.size, SIZES),
            issue.created_at,
            place(issue.number),
        ),
    )


def held(issues: Iterable[Issue]) -> list[Issue]:
    """The issues that cannot be taken: blocked, or waiting on another issue."""
    return sorted(
        (issue for issue in issues if issue.status == "blocked" or issue.waits_on),
        key=lambda issue: place(issue.number),
    )


def with_status(issues: Iterable[Issue], status: str) -> list[Issue]:
    return sorted(
        (issue for issue in issues if issue.status == status),
        key=lambda issue: place(issue.number),
    )
