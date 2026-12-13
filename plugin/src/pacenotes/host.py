"""The git host as pacenotes needs it, in its own words: the port an adapter answers.
A command is given one, and never asks which host it is."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from pacenotes.issues import Comment, Issue
from pacenotes.schema import Label

if TYPE_CHECKING:
    from pacenotes.templates import Layout

WAITS_ON = "issues waiting on others"
CHANGE_REQUESTS = "change requests"
DISCUSSIONS = "comments on issues"
OPEN, CLOSED, MERGED = "open", "closed", "merged"
PASSED, FAILED, PENDING, SKIPPED = "passed", "failed", "pending", "skipped"
BLOCKED = "blocked"


class HostError(Exception):
    pass


@dataclass(frozen=True)
class ChangeRequest:
    """A change request, a pull request on GitHub, as pacenotes reads it: its state
    one of OPEN, CLOSED and MERGED, `closes` the issues of the repository it closes."""

    number: int
    url: str
    state: str = OPEN
    draft: bool = False
    merged_at: str = ""
    base: str = ""
    head: str = ""
    from_fork: bool = False
    body: str = ""
    closes: tuple[int, ...] = ()
    comments: tuple[Comment, ...] = ()


@dataclass(frozen=True)
class Settings:
    """The repository's settings pacenotes follows: the merge methods it allows
    (`squash`, `rebase`, `merge`), those for which it writes the description in the
    merge commit, whether it deletes a branch once merged, the method it offers first
    ('' when it says none)."""

    default_branch: str
    methods: frozenset[str] = frozenset()
    describing: frozenset[str] = frozenset()
    deletes_merged: bool = False
    preferred: str = ""


@dataclass(frozen=True)
class InheritedTemplate:
    """A template the repository inherits: its file's name, its text, and whether it
    is a change request's rather than an issue's."""

    name: str
    text: str
    change_request: bool = False


@dataclass(frozen=True)
class Inheritance:
    """What the repository inherits of its owner, an organization, a person or a
    group: where from, as the host names it, and the templates."""

    where: str = ""
    templates: tuple[InheritedTemplate, ...] = ()


@dataclass(frozen=True)
class Words:
    """How the host names a change request: `PR #12`, a pull request."""

    change_request: str
    short: str
    sign: str

    def of(self, number: int) -> str:
        return f"{self.short} {self.sign}{number}"

    def named(self, number: int) -> str:
        return f"{self.change_request} {self.sign}{number}"


@dataclass(frozen=True)
class Check:
    """A check of a change request: its state one of PASSED, FAILED, PENDING, SKIPPED
    and BLOCKED, one that waits on someone to start it."""

    name: str
    state: str
    url: str = ""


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
    comment_limit: int
    """The most a comment's body may hold, in UTF-8 bytes."""
    lacks: frozenset[str]
    words: Words
    layout: Layout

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

    def inherited_labels(self) -> list[Label]:
        """The labels the repository has from its owner, beside its own: none on a
        host where labels are not inherited."""
        ...

    def inherited(self) -> Inheritance:
        """The templates the repository inherits, read from the host without cloning
        anything, its own left out; HostError when they cannot be read."""
        ...

    def put_label(self, label: Label) -> None:
        """Creates the label, or updates the one of that name."""
        ...

    def rename_label(self, old: str, label: Label) -> None: ...

    def delete_label(self, name: str) -> None: ...

    def carrying(
        self, name: str, *, closed: bool, change_requests: bool
    ) -> list[tuple[int, list[str], bool]]:
        """The open issues carrying the label, with `closed` the closed ones too, with
        `change_requests` those too: each number with its labels and whether it is a
        change request."""
        ...

    def give_label(self, number: int, name: str, *, change_request: bool) -> None:
        """Adds the label to an issue, or to a change request."""
        ...

    def has_commit(self, sha: str) -> bool: ...

    def settings(self) -> Settings: ...

    def change_requests(
        self, branch: str, *, closed: bool = False
    ) -> list[ChangeRequest]:
        """The change requests from the branch, the open ones, with `closed` the
        others too; a fork's branch of that name included, told apart."""
        ...

    def change_request(self, number: int) -> ChangeRequest: ...

    def state(self, number: int) -> str:
        """Where the change request stands: OPEN, CLOSED or MERGED."""
        ...

    def open_change_request(
        self, base: str, head: str, title: str, body: str
    ) -> ChangeRequest:
        """The change request opened as a draft: its number and its address."""
        ...

    def edit_change_request(
        self, number: int, *, title: str | None = None, body: str | None = None
    ) -> None: ...

    def mark_ready(self, number: int) -> None: ...

    def behind(self, number: int) -> int:
        """How many commits of its base the change request's branch lacks, as the host
        sees what it would merge."""
        ...

    def merge_message(self, number: int, method: str) -> str:
        """The message the host would write in the commit of that merge."""
        ...

    def merge(self, number: int, method: str, message: str | None = None) -> None:
        """Merges it with the method; the message given is the body of its commit,
        under the subject the host writes, else the host's whole."""
        ...

    def comment(self, number: int, body: str) -> str:
        """Posts the comment on the change request: its address."""
        ...

    def edit_comment(self, comment: Comment, body: str) -> None: ...

    def delete_comment(self, comment: Comment) -> None: ...

    def checks(self, number: int) -> list[Check] | None:
        """The checks of the change request's last commit: none when nothing shows a
        CI, None when one ran on the change request but not yet on that commit."""
        ...

    def links(self, issue_url: str | None = None) -> Addresses:
        """The links into the repository of the issue at that address, without one
        into the repository the host finds from here."""
        ...


def need(host: Host, capability: str, why: str) -> None:
    """Refuses, before anything changes, what the host does not have."""
    if capability in host.lacks:
        raise HostError(f"{host.name} has no {capability}, which {why} needs")
