"""The git host as pacenotes needs it, in its own words: the port an adapter answers.
A command is given one, and never asks which host it is."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from pacenotes import numbers
from pacenotes.issues import Comment, Issue
from pacenotes.schema import Label

if TYPE_CHECKING:
    from pacenotes.templates import Layout

WAITS_ON = "issues waiting on others"
CHANGE_REQUESTS = "change requests"
MERGE_METHOD_OVERRIDE = "per-request merge strategy override"
DISCUSSIONS = "comments on issues"
TOPICS = "Discussions"
"""GitHub's Discussions, called topics here: a `Discussion` is what was said on an
issue, a change request or a topic."""
ORGANIZATIONS = "organizations"
CHECKS = "checks"
OPEN, CLOSED, MERGED = "open", "closed", "merged"
PASSED, FAILED, PENDING, SKIPPED = "passed", "failed", "pending", "skipped"
BLOCKED = "blocked"
COMMENT, REVIEW, THREAD = "comment", "review", "thread"


class HostError(Exception):
    pass


class OutdatedBranch(HostError):
    """The merge was refused for what bringing the branch up to date settles: it
    conflicts with its base, or the host requires the commits it lacks."""


class IncompleteRead(HostError):
    """Reading the issues stopped at a page that could not be read: `issues` are
    those read before it."""

    def __init__(self, message: str, issues: Sequence[Issue]) -> None:
        super().__init__(message)
        self.issues = tuple(issues)


@dataclass(frozen=True)
class ChangeRequest:
    """A change request, a pull request on GitHub, as pacenotes reads it: its state
    one of OPEN, CLOSED and MERGED, `closes` the issues of the repository it closes,
    `from_fork` whether its branch is of another repository than the one the user's
    branches are pushed to."""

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
    merge_commit: str = ""
    head_commit: str | None = None  # None for local Git, empty if the host omitted it.
    title: str = ""


@dataclass(frozen=True)
class Settings:
    """The repository's settings pacenotes follows: the merge methods it allows
    (`squash`, `rebase`, `merge`), those for which it writes the description in the
    merge commit, whether that description keeps its lines closing issues, whether it
    deletes a branch once merged, the method it offers first ('' when it says none).
    The closing lines are left out where the host's numbers are not those the remote's
    host would read in a commit. The default branch is `guessed` when nothing tells it
    but the branch the main checkout is on."""

    default_branch: str
    methods: frozenset[str] = frozenset()
    describing: frozenset[str] = frozenset()
    deletes_merged: bool = False
    preferred: str = ""
    closing_in_commit: bool = True
    guessed: bool = False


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
class Repository:
    """A repository of an organization, OWNER/NAME: whether it is archived, a fork,
    whether the user can push to it, and the page of its labels."""

    name: str
    archived: bool = False
    fork: bool = False
    can_push: bool = False
    labels_page: str = ""


@dataclass(frozen=True)
class Shared:
    """The repository an organization shares its templates from, OWNER/NAME: whether
    it exists, is private, whether the user can push to it, the templates in it, and,
    when it seems missing, whether it may be a private one out of the user's reach,
    whether it is made then, else the templates go to each repository, and whether the
    user can read it."""

    name: str
    exists: bool = False
    private: bool = False
    can_push: bool = False
    templates: tuple[InheritedTemplate, ...] = ()
    maybe_hidden: bool = False
    made_when_missing: bool = True
    readable: bool = True


@dataclass(frozen=True)
class Organization:
    """The organization that owns the repository: its name, its repositories, the
    repository it shares templates from, whether the user can create a public
    repository in it, the page to enter its default labels on ('' when its labels
    reach the repositories to come), the adapter of the labels it gives its
    repositories (None when each has its own), whether the user can change them, and
    what the host calls it."""

    name: str
    repositories: tuple[Repository, ...]
    shared: Shared
    can_create: bool = False
    defaults: str = ""
    labels: Host | None = None
    can_label: bool = True
    kind: str = "organization"


@dataclass(frozen=True)
class Words:
    """How the host names a change request: `PR #12`, a pull request."""

    change_request: str
    short: str
    sign: str

    def of(self, number: int) -> str:
        return f"{self.short} {numbers.written(number, self.sign)}"

    def named(self, number: int) -> str:
        return f"{self.change_request} {numbers.written(number, self.sign)}"


@dataclass(frozen=True)
class Check:
    """A check of a change request: its state one of PASSED, FAILED, PENDING, SKIPPED
    and BLOCKED, one that waits on someone to start it, and when it ended."""

    name: str
    state: str
    url: str = ""
    at: str = ""


@dataclass(frozen=True)
class Remark:
    """What someone said in a discussion, a COMMENT, a REVIEW with its `verdict`, or a
    message of a THREAD: whether it is the user's, a bot's, of someone who maintains the
    repository, None when the host does not let that be read."""

    kind: str
    author: str
    at: str
    body: str
    url: str
    own: bool = False
    bot: bool = False
    maintainer: bool | None = False
    verdict: str = ""
    reacted: bool = False


@dataclass(frozen=True)
class Thread:
    """A review thread, or a comment of a topic, a COMMENT, with its replies, each a
    THREAD: the id a reply to it names, its remarks in order."""

    id: str
    resolved: bool
    remarks: tuple[Remark, ...]


@dataclass(frozen=True)
class Discussion:
    """An issue, a change request or a `topic` with what was said there: its `remarks`,
    those of its threads aside, where a topic has them all. `own` whether the user
    opened it, `ended` when it was closed or merged, `pushed` the user's last push to
    it, '' for none known, `conflicts` whether an open one of the user's conflicts with
    its base, None when the host does not say."""

    number: int
    change_request: bool
    title: str
    url: str
    own: bool = False
    state: str = OPEN
    ended: str = ""
    remarks: tuple[Remark, ...] = ()
    threads: tuple[Thread, ...] = ()
    pushed: str = ""
    conflicts: bool | None = False
    topic: bool = False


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
    fork: str
    """The repository the branches are pushed to when it is not this one, by its path:
    contribution mode. '' otherwise."""

    def may_label(self) -> bool:
        """Whether the user may label the issues; asked in contribution mode only."""
        ...

    def may_push(self) -> bool:
        """Whether the user may push to the repository; asked in contribution mode
        only."""
        ...

    def uses_pacenotes(self) -> bool:
        """Whether pacenotes may write there what is its own: its labels, anchors,
        sections and reviews. Always, but for an upstream that does not use it."""
        ...

    def may_merge(self, number: int) -> bool:
        """Whether the user may merge the change request; asked in contribution mode
        only."""
        ...

    def issue(self, number: int, *, comments: bool = False) -> Issue: ...

    def issues(
        self, *, closed: bool = False, words: str = "", limit: int | None = 500
    ) -> list[Issue]:
        """The open issues, with `closed` the closed ones too, those matching `words`
        when given; `limit` caps how many are read, None every page of them, raising
        IncompleteRead with those read when a later page cannot be read."""
        ...

    def open_issue(self, title: str, body: str, labels: Sequence[str]) -> Issue:
        """The issue opened: its number and its address."""
        ...

    def edit_body(self, number: int, body: str) -> None: ...

    def editable_body(self, number: int) -> tuple[str, bool]:
        """The issue's text as the host has it now, its line ends included, and whether
        the user may edit it, as the host says."""
        ...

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

    def own_labels(self) -> list[Label]:
        """The labels the repository holds itself, none it has from its owner."""
        ...

    def inherited(self) -> Inheritance:
        """The templates the repository inherits, read from the host without cloning
        anything, its own left out; HostError when they cannot be read."""
        ...

    def organization(self) -> Organization | None:
        """The organization that owns the repository, None when a person does."""
        ...

    def sibling(self, repository: str) -> Host:
        """The adapter of another repository of the same host, OWNER/NAME."""
        ...

    def own_templates(self) -> tuple[bool, bool]:
        """Whether the repository has issue templates of its own, and a change request
        template, each hiding those of that family it would inherit."""
        ...

    def share_templates(
        self, files: Mapping[str, str], message: str, title: str, body: str
    ) -> str:
        """Proposes these files, by their path, in the repository the organization
        shares templates from, created public when it is missing, as
        `propose_templates` does. Returns the change request's address."""
        ...

    def templates(self) -> tuple[InheritedTemplate, ...]:
        """The repository's own templates, on its default branch."""
        ...

    def propose_templates(
        self, files: Mapping[str, str], message: str, title: str, body: str
    ) -> str:
        """Proposes these files, by their path, in the repository: on one branch of
        pacenotes', committed with that message when they change it, by a change
        request of that title and body, the one still open on it if there is one.
        Returns its address."""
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

    def file(self, path: str, branch: str) -> str | None:
        """A file of the repository as that branch or commit of it has it, None
        when it has none there; HostError when it cannot be read."""
        ...

    def settings(self) -> Settings: ...

    def change_requests(
        self, branch: str, *, closed: bool = False
    ) -> list[ChangeRequest]:
        """The change requests from the branch, the open ones, with `closed` the
        others too; one of that name of another repository than the branches are
        pushed to included, told apart by `from_fork`."""
        ...

    def my_change_requests(self) -> list[ChangeRequest]:
        """The user's own open change requests, drafts included."""
        ...

    def own_fork(self) -> Host | None:
        """The repository the branches are pushed to, as a host of its own, None out of
        contribution mode or when it takes no change request."""
        ...

    def head_ref(self, number: int) -> str:
        """The ref the repository keeps the change request's last commit under,
        whatever repository its branch is in."""
        ...

    def source_url(self, request: ChangeRequest, *, ssh: bool = False) -> str:
        """The repository of the source branch, empty when unknown."""
        ...

    def change_request(self, number: int) -> ChangeRequest: ...

    def merged_into(
        self, base: str, since: str, *, split: str | None = None
    ) -> list[ChangeRequest]:
        """The change requests merged into `base` on that day (`YYYY-MM-DD`) or
        after, each with the issues it closes and `merge_commit`, the commit the host
        gives of its merge: a merge commit, a squash or the last of a rebase, "" when it
        gives none. A host with capped searches can split the range at `split`."""
        ...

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

    def close_change_request(self, number: int) -> None:
        """Closes it without merging it, its branch left."""
        ...

    def mentioned(self, text: str) -> list[str]:
        """What a text written in another repository names of this one's issues and
        change requests, by its present name or the one it was given by: the host would
        show each of them there."""
        ...

    def behind(self, number: int) -> int:
        """How many commits of its base the change request's branch lacks, as the host
        sees what it would merge."""
        ...

    def merge_message(self, number: int, method: str) -> str:
        """The message the host would write in the commit of that merge."""
        ...

    def merged_to(self, request: ChangeRequest, address: str) -> bool:
        """Whether the push address identifies the repository that got the merge."""
        ...

    def merge(
        self,
        number: int,
        method: str,
        message: str | None = None,
        *,
        from_description: bool = False,
        expected_closes: tuple[int, ...] | None = None,
        expected_head: str = "",
    ) -> tuple[str, str] | None:
        """Merges it with the method; the message given is the body of its commit,
        under the subject the host writes, else the host's whole. With
        from_description, supply that body to each generated commit whose
        template copies the description instead. Hosts recording
        closure themselves must check expected_closes before merging and
        before recording. Remote hosts require expected_head and condition
        the merge on that commit. Local Git returns the source branch and
        commit it actually merged, or None when resuming an existing merge.
        Raises OutdatedBranch when refused for a branch to bring up to date."""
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

    def followed(self, since: str = "") -> list[tuple[int, bool]]:
        """The open issues and change requests the user opened or wrote on, with
        `since`, a time in UTC, those closed or merged from then on too: each number
        with whether it is a change request. HostError when they cannot all be read."""
        ...

    def discussion(self, number: int, change_request: bool) -> Discussion:
        """All that was said there; HostError when some of it cannot be read."""
        ...

    def has_reacted(self, remark: Remark) -> bool:
        """Whether the user put a reaction on it."""
        ...

    def reply(
        self,
        number: int,
        body: str,
        *,
        change_request: bool | None = None,
        thread: str = "",
    ) -> str:
        """Posts the text on the issue or the change request, in the review thread of
        that id when given: its address. None when the user did not say which, refused
        where the number is that of both."""
        ...

    def topics(self, since: str = "") -> list[int]:
        """The topics the user opened or wrote in, as `followed` gives the issues."""
        ...

    def topic(self, number: int) -> Discussion:
        """All that was said there; HostError when some of it cannot be read."""
        ...

    def reply_in_topic(self, number: int, body: str, *, thread: str = "") -> str:
        """Posts the text on the topic, under the comment of that id, or the one that
        reply is under, when given: its address."""
        ...

    def links(self, issue_url: str | None = None) -> Addresses:
        """The links into the repository of the issue at that address, without one
        into the repository the host finds from here."""
        ...


def need(host: Host, capability: str, why: str) -> None:
    """Refuses, before anything changes, what the host does not have."""
    if capability in host.lacks:
        raise HostError(f"{host.name} has no {capability}, which {why} needs")
