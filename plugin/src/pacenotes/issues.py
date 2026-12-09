"""Open issues read through their labels, and the order to take them in."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from pacenotes.schema import (
    KIND_LABELS,
    PRIORITIES,
    SIZE_PREFIX,
    SIZES,
    STATUS_PREFIX,
)

FIELDS = "number,title,labels,createdAt,url"
TO_TAKE = (None, "refine", "ready")


@dataclass(frozen=True)
class Issue:
    number: int
    title: str
    labels: tuple[str, ...]
    created_at: str
    url: str

    @classmethod
    def from_gh(cls, item: Mapping[str, Any]) -> Issue:
        return cls(
            number=int(item["number"]),
            title=str(item["title"]),
            labels=tuple(str(label["name"]) for label in item.get("labels", [])),
            created_at=str(item.get("createdAt", "")),
            url=str(item.get("url", "")),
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
        return self._first("", PRIORITIES)

    @property
    def size(self) -> str | None:
        return self._first(SIZE_PREFIX, SIZES)

    @property
    def kind(self) -> str | None:
        return next(
            (kind for kind, label in KIND_LABELS.items() if label in self.labels), None
        )

    def as_json(self) -> dict[str, Any]:
        return {
            "number": self.number,
            "title": self.title,
            "status": self.status,
            "priority": self.priority,
            "kind": self.kind,
            "size": self.size,
            "url": self.url,
        }


def _rank_of(value: str | None, order: tuple[str, ...]) -> int:
    return order.index(value) if value in order else len(order)


def ranked(issues: Iterable[Issue]) -> list[Issue]:
    """The issues to take next, best first: refined ones before those still to refine,
    then by priority, bugs first, the smaller first, the oldest first. Those being
    built or blocked are left out."""
    return sorted(
        (issue for issue in issues if issue.status in TO_TAKE),
        key=lambda issue: (
            issue.status != "ready",
            _rank_of(issue.priority, PRIORITIES),
            issue.kind != "bug",
            _rank_of(issue.size, SIZES),
            issue.created_at,
            issue.number,
        ),
    )


def with_status(issues: Iterable[Issue], status: str) -> list[Issue]:
    return sorted(
        (issue for issue in issues if issue.status == status),
        key=lambda issue: issue.number,
    )
