"""Open issues read through their labels, and the order to take them in."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from pacenotes.schema import (
    PRIORITIES,
    PRIORITY_PREFIX,
    SIZE_PREFIX,
    SIZES,
    STATUS_PREFIX,
    current_names,
    kind_of,
)

FIELDS = "number,title,labels,createdAt,url,blockedBy"
TO_TAKE = (None, "refine", "ready")


@dataclass(frozen=True)
class Issue:
    number: int
    title: str
    labels: tuple[str, ...]
    created_at: str
    url: str
    waits_on: tuple[str, ...] = ()

    @classmethod
    def from_gh(cls, item: Mapping[str, Any]) -> Issue:
        return cls(
            number=int(item["number"]),
            title=str(item["title"]),
            labels=tuple(current_names(item.get("labels", []))),
            created_at=str(item.get("createdAt", "")),
            url=str(item.get("url", "")),
            waits_on=waits_on(item),
        )

    def _first(self, prefix: str, among: Iterable[str]) -> str | None:
        wanted = {f"{prefix}{value}": value for value in among}
        return next((wanted[label] for label in self.labels if label in wanted), None)

    @property
    def status(self) -> str | None:
        prefixed = [label for label in self.labels if label.startswith(STATUS_PREFIX)]
        return prefixed[0][len(STATUS_PREFIX) :] if prefixed else None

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
            "title": self.title,
            "status": self.status,
            "priority": self.priority,
            "kind": self.kind,
            "size": self.size,
            "url": self.url,
            "waits_on": list(self.waits_on),
        }


def _repository(url: str) -> str:
    parts = url.split("/")
    return "/".join(parts[3:5]) if len(parts) > 4 else ""


def waits_on(item: Mapping[str, Any]) -> tuple[str, ...]:
    """The issue's open blockers, `#N` in its repository and `owner/repo#N` in
    another; a closed blocker no longer holds it."""
    own = _repository(str(item.get("url", "")))
    names = []
    for blocker in (item.get("blockedBy") or {}).get("nodes") or []:
        if str(blocker.get("state", "")).upper() != "OPEN":
            continue
        where = _repository(str(blocker.get("url", "")))
        prefix = "" if not where or where == own else where
        names.append(f"{prefix}#{blocker['number']}")
    return tuple(names)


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
            issue.number,
        ),
    )


def held(issues: Iterable[Issue]) -> list[Issue]:
    """The issues that cannot be taken: blocked, or waiting on another issue."""
    return sorted(
        (
            issue
            for issue in issues
            if issue.status == "blocked" or (issue.waits_on and issue.status in TO_TAKE)
        ),
        key=lambda issue: issue.number,
    )


def with_status(issues: Iterable[Issue], status: str) -> list[Issue]:
    return sorted(
        (issue for issue in issues if issue.status == status),
        key=lambda issue: issue.number,
    )
