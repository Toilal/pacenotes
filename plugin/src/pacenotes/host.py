"""The git host as pacenotes needs it, in its own words: the port an adapter answers.
A command is given one, and never asks which host it is."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from pacenotes.issues import Issue
from pacenotes.schema import Label

WAITS_ON = "issues waiting on others"


class HostError(Exception):
    pass


class Addresses(Protocol):
    """The host's links into one repository."""

    home: str

    def file(self, commit: str, path: str, line: int = 0, last: int = 0) -> str:
        """The link to a file at a commit, at these lines."""
        ...

    def commit(self, sha: str) -> str: ...

    def compare(self, start: str, end: str) -> str: ...

    def is_run(self, text: str) -> bool:
        """Whether the text names a check run of the host."""
        ...


class Host(Protocol):
    name: str
    lacks: frozenset[str]

    def issue(self, number: int, *, comments: bool = False) -> Issue: ...

    def issues(
        self, *, closed: bool = False, words: str = "", limit: int = 500
    ) -> list[Issue]:
        """The open issues, with `closed` the closed ones too, those matching `words`
        when given."""
        ...

    def open_issue(self, title: str, body: str, labels: Sequence[str]) -> Issue:
        """The issue opened: its number and its address."""
        ...

    def edit_body(self, number: int, body: str) -> None: ...

    def label(
        self, number: int, *, add: Sequence[str] = (), remove: Sequence[str] = ()
    ) -> None: ...

    def wait_on(
        self, number: int, *, add: Sequence[int] = (), remove: Sequence[int] = ()
    ) -> None:
        """Adds and removes issues of the repository the issue waits on."""
        ...

    def labels(self) -> list[Label]:
        """The repository's labels, all of them."""
        ...

    def put_label(self, label: Label) -> None:
        """Creates the label, or updates the one of that name."""
        ...

    def rename_label(self, old: str, label: Label) -> None: ...

    def delete_label(self, name: str) -> None: ...

    def carrying(
        self, name: str, *, closed: bool, change_requests: bool
    ) -> list[tuple[int, list[str]]]:
        """The open issues carrying the label, with `closed` the closed ones too, with
        `change_requests` those too: each number with its labels."""
        ...

    def give_label(self, number: int, name: str) -> None:
        """Adds the label to an issue or a change request."""
        ...

    def has_commit(self, sha: str) -> bool: ...

    def links(self, issue_url: str | None = None) -> Addresses:
        """The links into the repository of the issue at that address, without one
        into the repository the host finds from here."""
        ...


def need(host: Host, capability: str, why: str) -> None:
    """Refuses, before anything changes, what the host does not have."""
    if capability in host.lacks:
        raise HostError(f"{host.name} has no {capability}, which {why} needs")
