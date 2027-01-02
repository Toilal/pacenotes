"""Upstream as a fork's checkout works on it, in contribution mode: its host's adapter,
with the fork's notes laid over what it reads, and written in place of what upstream
does not take."""

from __future__ import annotations

import contextlib
import hashlib
import sys
from collections.abc import Callable, Sequence
from dataclasses import replace
from functools import cached_property
from pathlib import Path
from typing import Any

from pacenotes import config, criteria_there, markdown
from pacenotes.acceptance import ACCEPTANCE
from pacenotes.description import signed, without_anchors, written_at
from pacenotes.host import (
    CLOSED,
    OPEN,
    WAITS_ON,
    Addresses,
    ChangeRequest,
    Check,
    Host,
    HostError,
    IncompleteRead,
)
from pacenotes.issues import Comment, Issue, Noted
from pacenotes.notes import KEPT, PULLS, SHOWN, IssueNote, Notes, OwnIssue, PullNote
from pacenotes.numbers import named_issue, slug, typed
from pacenotes.schema import LABELS, Label, current_name, group_of
from pacenotes.sections import parse
from pacenotes.store import ISSUES, PLACE, now
from pacenotes.templates import marked

UPSTREAM, NOTE, REMOVED = "upstream", "note", "removed"
"""Where the acceptance criteria of an issue are: in upstream's issue, in the fork's
note, or no longer in upstream's issue, where they were."""
OF_ITS_OWNER = frozenset(
    {
        "carrying",
        "delete_label",
        "give_label",
        "propose_templates",
        "put_label",
        "rename_label",
        "share_templates",
    }
)
"""What sets a repository up, which is never a contributor's to do."""


def digest(text: str) -> str:
    """The digest of an issue's text, the criteria pacenotes keeps in it aside, and its
    blank lines, which a host trims and those criteria bring."""
    with contextlib.suppress(criteria_there.TornError):
        text = criteria_there.without(text)
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").split("\n")]
    return hashlib.sha256("\n".join(filter(None, lines)).encode()).hexdigest()


def digest_of(block: criteria_there.Block | None) -> str:
    """The digest of the criteria an issue holds, '' for none."""
    if block is None:
        return ""
    return hashlib.sha256(block.content.encode()).hexdigest()


class Upstream:
    """Upstream's host `_there`, for the fork's checkout at `root`. What is not
    defined here is upstream's as it is."""

    def __init__(self, there: Host, root: Path) -> None:
        self._there = there
        self._root = root
        self._read: dict[int, Issue] = {}
        self._unread: set[int] = set()
        self._said: set[str] = set()
        self._on_fork: set[str] = set()
        """The addresses of the comments read in the fork's own repository."""

    def __getattr__(self, name: str) -> Any:
        if name in OF_ITS_OWNER:
            raise HostError("setting upstream up is its owner's to do, not a fork's")
        return getattr(self._there, name)

    def _say_once(self, told: str) -> None:
        if told not in self._said:
            self._said.add(told)
            _say(told)

    @cached_property
    def _notes(self) -> Notes:
        return Notes.at(self._root)

    @property
    def lacks(self) -> frozenset[str]:
        return self._there.lacks - {WAITS_ON}

    @cached_property
    def _uses_pacenotes(self) -> bool:
        path = config.REPO_FILE.as_posix()
        default = self._there.settings().default_branch
        return self._there.file(path, default) is not None or any(
            marked(template.text) for template in self._there.templates()
        )

    def uses_pacenotes(self) -> bool:
        """Whether its default branch has pacenotes' configuration, or a template with
        its marker."""
        return self._uses_pacenotes

    @cached_property
    def _label_names(self) -> frozenset[str]:
        if not self._there.may_label():
            return frozenset()
        found = [*self._there.labels(), *self._there.inherited_labels()]
        return frozenset(label.name.lower() for label in found)

    def _takes(self, name: str) -> bool:
        """Whether upstream is given the label: one it has, which the user may give,
        and, pacenotes' own, only where it uses pacenotes."""
        ours = group_of(name) is not None
        return (not ours or self.uses_pacenotes()) and name.lower() in self._label_names

    # what is kept on the fork

    def is_kept(self, number: int) -> bool:
        """Whether nothing of the issue's work is to be shown upstream."""
        if number < 0:
            own = self._notes.own(number)
            return not (own.published or own.replaced)
        note = self._notes.issue(number)
        return note is not None and note.local == KEPT

    def keep(self, number: int, request: int = 0) -> None:
        """Marks the issue as kept on the fork, its local change request given once it
        has one."""
        if number < 0:

            def told(issue: OwnIssue) -> None:
                issue.request = request or issue.request
                issue.published = issue.replaced = 0

            self._notes.change_own(number, "its change request", told)
            return

        def change(note: IssueNote) -> None:
            self._take(note)
            note.local, note.request = KEPT, request or note.request

        self._notes.change_issue(number, "kept on the fork", change)

    def show_again(self, number: int) -> None:
        """Takes that mark off."""

        def change(note: IssueNote) -> None:
            if note.local == KEPT:
                note.local, note.request = SHOWN, 0

        self._notes.change_issue(number, "no longer kept on the fork", change)

    def published_as(self, number: int, request: int) -> None:
        """Ties an issue of the fork alone to upstream's change request, in place of its
        local one."""

        def change(issue: OwnIssue) -> None:
            issue.request, issue.published = 0, request

        self._notes.change_own(number, "published", change)

    def open_own(self, title: str, body: str, labels: Sequence[str]) -> Issue:
        """Opens an issue that only the fork has: nothing of it is written upstream."""
        return self._of_fork(self._notes.open_own(title, body, labels))

    def retitle(self, number: int, title: str) -> None:
        def change(issue: OwnIssue) -> None:
            issue.title = title

        self._notes.change_own(number, "title", change)

    def close_own(self, number: int, closed_as: str, *, replaced: int = 0) -> None:
        """Closes an issue that only the fork has, its status taken off, and no longer
        kept there when one of upstream took its place, `replaced`."""

        def change(issue: OwnIssue) -> None:
            if issue.state == OPEN:
                issue.closed = now()
            issue.state, issue.closed_as = CLOSED, closed_as
            issue.labels = [x for x in issue.labels if group_of(x) != "status"]
            if replaced:
                issue.request, issue.replaced = 0, replaced

        self._notes.change_own(number, f"closed, {closed_as}", change)

    def reopen(self, number: int) -> None:
        def change(issue: OwnIssue) -> None:
            issue.state, issue.closed, issue.closed_as = OPEN, "", ""
            issue.replaced = 0

        self._notes.change_own(number, "opened again", change)

    def _of_fork(self, own: OwnIssue) -> Issue:
        address = self._notes.address(ISSUES, own.number)
        waits = [named_issue(n) for n in own.waits_on if self._holds(n)]
        requests = (own.published, -own.request)
        return Issue(
            own.number,
            own.title,
            _labels(own.labels),
            own.created,
            address,
            waits_on=tuple(waits),
            body=own.body,
            state=own.state,
            closed_as=own.closed_as,
            closed_at=own.closed,
            blockers=tuple(own.waits_on),
            closed_by=tuple(n for n in requests if n),
            note=Noted(
                address,
                local=not (own.published or own.replaced),
                request=own.request,
                criteria=NOTE,
            ),
        )

    def local_requests(self) -> tuple[int, ...]:
        """The numbers in the fork of the change requests its kept issues have."""
        kept = {n.request for n in self._notes.issues().values() if n.local == KEPT}
        return tuple(sorted((kept | {own.request for own in self._notes.owns()}) - {0}))

    def kept_with(self, request: int) -> tuple[int, ...]:
        """The issues whose work that local change request holds, by its number in the
        fork."""
        found = self._notes.issues().values()
        kept = [n.number for n in found if n.local == KEPT and n.request == request]
        own = [n.number for n in self._notes.owns() if n.request == request]
        return (*sorted(kept), *own)

    @cached_property
    def _fork_host(self) -> Host:
        fork = self._there.own_fork()
        if fork is None:
            raise HostError(
                f"the fork takes no {self._there.words.change_request} of its own"
            )
        return fork

    def _at(self, number: int) -> tuple[Host, int]:
        """The host that has the change request, and its number there."""
        return (self._there, number) if number > 0 else (self._fork_host, -number)

    def _local_request(self, number: int) -> ChangeRequest:
        """One of the fork's own repository as the commands read upstream's: based on
        upstream's default branch when it is on the fork's, and closing the issues
        whose notes name it, those of its host being the fork's."""
        # integration imports the port's adapters.
        from pacenotes import integration

        found = self._fork_host.change_request(-number)
        self._on_fork |= {comment.url for comment in found.comments}
        base = found.base
        if base == integration.default_and_held([], self._root)[0]:
            base = self._there.settings().default_branch
        return replace(found, number=number, base=base, closes=self.kept_with(-number))

    def _refuse_named(self, text: str) -> None:
        """Refuses a text for the fork's repository that upstream would show."""
        if named := self._there.mentioned(text):
            raise HostError(
                f"the text names {', '.join(dict.fromkeys(named))}, where upstream "
                f"would show it: say it without, nothing is written"
            )

    @cached_property
    def _links_of_fork(self) -> Addresses:
        return (self._there.own_fork() or self._there).links(None)

    def links(self, url: str | None = None) -> Addresses:
        """Those into the fork for what only its notes have."""
        if url and Path(url).is_relative_to(PLACE):
            return self._links_of_fork
        return self._there.links(url)

    # issues

    def issue(self, number: int, *, comments: bool = False) -> Issue:
        if number < 0:
            return self._of_fork(self._notes.own(number))
        found = self._there.issue(number, comments=comments)
        self._read[number] = found
        laid = self._laid(found, self._notes.issue(number))
        if laid.note and laid.note.criteria == REMOVED:
            self._say_once(
                f"{named_issue(number)}: its acceptance criteria are no longer in "
                "upstream's "
                f"issue, where they were: `pacenotes section {typed(number)} --fill "
                f"acceptance=FILE` writes some again"
            )
        return laid

    def issues(
        self, *, closed: bool = False, words: str = "", limit: int | None = 500
    ) -> list[Issue]:
        try:
            found = self._there.issues(closed=closed, words=words, limit=limit)
        except IncompleteRead as error:
            read = [*self._all_laid(error.issues), *self._owns(closed, words)]
            raise IncompleteRead(str(error), read) from None
        return [*self._all_laid(found), *self._owns(closed, words)]

    def _owns(self, closed: bool, words: str) -> list[Issue]:
        """The issues that only the fork has, those matching each of `words`."""
        wanted = words.lower().split()
        return [
            self._of_fork(own)
            for own in self._notes.owns()
            if (closed or own.state == OPEN)
            and all(word in f"{own.title}\n{own.body}".lower() for word in wanted)
        ]

    def _all_laid(self, found: Sequence[Issue]) -> list[Issue]:
        self._read |= {issue.number: issue for issue in found}
        noted = self._notes.issues()
        return [self._laid(issue, noted.get(issue.number)) for issue in found]

    def _raw(self, number: int) -> Issue:
        """The issue as upstream has it, read once."""
        if number not in self._read:
            self._read[number] = self._there.issue(number)
        return self._read[number]

    def _holds(self, number: int) -> bool:
        """Whether an issue waited on is open, one that cannot be read counted so."""
        if number in self._unread:
            return True
        try:
            if number < 0:
                return self._notes.own(number).state == OPEN
            return self._raw(number).state == OPEN
        except HostError as error:
            self._unread.add(number)
            _say(
                f"{named_issue(number)}, waited on, is counted open, it cannot be "
                f"read: {error}"
            )
            return True

    def _laid(self, found: Issue, note: IssueNote | None) -> Issue:
        body, criteria = self._body(found, note)
        if note is None:
            return replace(found, body=body)
        groups = {group_of(name) for name in note.labels} - {None}
        theirs = [
            label
            for label in found.host_labels
            if label.name not in (*note.not_labels, *note.labels)
            and group_of(current_name(label)) not in groups
        ]
        dropped = {named_issue(n) for n in note.not_waits_on}
        waits = [waited for waited in found.waits_on if waited not in dropped]
        waits += [named_issue(n) for n in note.waits_on if self._holds(n)]
        blockers = [n for n in found.blockers if n not in note.not_waits_on]
        local = note.local == KEPT
        request = note.request if local else 0
        closed_by = found.closed_by
        if request:
            closed_by = (*closed_by, -request)
        return replace(
            found,
            host_labels=(*_labels(note.labels), *theirs),
            waits_on=tuple(dict.fromkeys(waits)),
            blockers=tuple(dict.fromkeys([*blockers, *note.waits_on])),
            closed_by=closed_by,
            body=body,
            note=Noted(
                self._notes.address(ISSUES, note.number),
                note.taken,
                note.upstream != digest(found.body),
                criteria,
                local,
                request,
            ),
        )

    def _block(self, found: Issue) -> criteria_there.Block | None:
        """The criteria upstream's issue holds itself."""
        try:
            return criteria_there.find(found.body)
        except criteria_there.TornError as error:
            self._say_once(f"{named_issue(found.number)}: {error}")
            return None

    def _body(self, found: Issue, note: IssueNote | None) -> tuple[str, str]:
        """The text the commands read, and where its criteria are: the note's when it
        has some, else those upstream's issue holds."""
        block = self._block(found)
        body = note.body if note else ""
        if not body:
            if block is None:
                return found.body, ""
            return criteria_there.laid(found.body, block), UPSTREAM
        if criteria_there.content_of(body):
            return body, NOTE
        if block:
            return criteria_there.filled(body, block.content), UPSTREAM
        return body, REMOVED if note and note.criteria == UPSTREAM else ""

    def _take(self, note: IssueNote) -> None:
        """Marks the note as taken from upstream's text of now, unless it already has
        a text of its own, which is about the one it was written from."""
        if not note.body:
            text = digest(self._raw(note.number).body)
            if text != note.upstream:
                note.upstream, note.taken = text, now()[:10]

    def open_issue(self, title: str, body: str, labels: Sequence[str]) -> Issue:
        if not self.uses_pacenotes():
            body, criteria = criteria_there.split(body.replace("\r\n", "\n"))
            body = without_anchors(body)
            if criteria and criteria_there.bare(criteria.content):
                named = criteria_there.title_of(criteria)
                body = criteria_there.put(body, criteria.content, named)
        given = [name for name in labels if self._takes(name)]
        kept = [name for name in labels if name not in given]
        opened = self._there.open_issue(title, body, given)
        self._read[opened.number] = replace(opened, body=body)
        if kept:
            try:
                self._note_labels(opened.number, kept, [], [])
            except HostError as error:
                raise HostError(
                    f"{named_issue(opened.number)} is opened, {opened.url}, but "
                    "its labels "
                    f"{', '.join(kept)} are not in the notes: {error}"
                ) from None
        return opened

    def edit_body(self, number: int, body: str) -> None:
        if number < 0:

            def written(issue: OwnIssue) -> None:
                issue.body = body

            self._notes.change_own(number, "body", written)
            return
        note = self._notes.issue(number)
        if note and note.local == KEPT:
            self._edit_kept(number, body)
            return
        if not self.uses_pacenotes():
            self._edit_plain(number, note, body)
            return
        own = note is not None and bool(note.body)
        if note and own and note.local == SHOWN:
            own = digest(self._raw(number).body) != note.upstream
        if not own and self._there.may_push():
            read = self._raw(number)

            def renew(note: IssueNote) -> None:
                note.upstream, note.taken = digest(body), now()[:10]
                note.body = note.criteria = note.local = ""

            def write() -> None:
                self._there.edit_body(number, body)
                self._read[number] = replace(read, body=body)

            if note is None:
                write()
            else:
                self._notes.change_issue(number, "upstream's text", renew, write)
            return

        def change(note: IssueNote) -> None:
            self._take(note)
            note.body = body

        self._notes.change_issue(number, "body", change)

    def _edit_kept(self, number: int, body: str) -> None:
        """Keeps the whole text in the note, its criteria too."""
        there = digest_of(self._block(self._raw(number)))

        def change(note: IssueNote) -> None:
            self._take(note)
            if criteria_there.content_of(body) and (
                note.criteria == UPSTREAM or not criteria_there.content_of(note.body)
            ):
                note.criteria = there
            note.body = body

        self._notes.change_issue(number, "body", change)

    def _edit_plain(self, number: int, note: IssueNote | None, body: str) -> None:
        """Keeps in the note the text of an issue whose upstream does not use
        pacenotes, but its criteria, which go in upstream's issue where the user may
        edit it."""
        read = self._raw(number)
        was = criteria_there.content_of(self._body(read, note)[0])
        criteria = criteria_there.content_of(body)
        in_note = note is not None and bool(criteria_there.content_of(note.body))
        there, known = self._block(read), ""
        write = None
        if criteria != was:
            text, may = self._there.editable_body(number)
            there = _found(number, text)
            known = note.criteria if note and in_note else digest_of(self._block(read))
            if may and digest_of(there) == known:
                write = self._criteria_written(read, text, body)
            elif may and in_note:
                _say(
                    f"{named_issue(number)}: its criteria are kept in the fork's "
                    "notes, upstream's "
                    f"issue has others, changed since these were written: {read.url}"
                )
            elif may:
                raise HostError(
                    f"the criteria of {named_issue(number)} changed in upstream's "
                    "issue meanwhile, "
                    f"nothing is written: run the command again"
                )
        shared = bool(write) or (criteria == was and not in_note)
        alone = criteria_there.split(body)[1] is not None
        if shared and alone and not (note and note.body):
            if write:
                write()
            return

        def change(note: IssueNote) -> None:
            self._take(note)
            note.body = body
            if shared and criteria:
                note.body = criteria_there.filled(body, "")
                note.criteria = UPSTREAM
            elif criteria and not in_note:
                note.criteria = digest_of(there)

        self._notes.change_issue(number, "body", change, write)

    def _criteria_written(
        self, read: Issue, text: str, body: str
    ) -> Callable[[], None]:
        """What writes the criteria of `body` in upstream's issue, now at `text`."""
        _, sections = parse(body)
        section = next(s for s in sections if s.id == ACCEPTANCE)
        content = criteria_there.bare(section.content)
        new = criteria_there.put(text, content, criteria_there.title_of(section))
        block = _found(read.number, new)
        before = new[: block.start] if block else new
        if not block or block.content != content or markdown.left_open(before):
            raise HostError(
                f"{named_issue(read.number)}: upstream's text never closes a code "
                "block or a "
                f"comment, which would hide the criteria written after it: {read.url}"
            )

        def write() -> None:
            self._there.edit_body(read.number, new)
            shown = new.replace("\r\n", "\n")
            self._read[read.number] = replace(read, body=shown)

        return write

    def label(
        self, number: int, *, add: Sequence[str] = (), remove: Sequence[str] = ()
    ) -> None:
        if number < 0:

            def relabelled(issue: OwnIssue) -> None:
                kept = [name for name in issue.labels if name not in remove]
                issue.labels = [*kept, *(name for name in add if name not in kept)]

            told = [*(f"+{name}" for name in add), *(f"-{name}" for name in remove)]
            self._notes.change_own(number, f"labels {' '.join(told)}", relabelled)
            return
        read = self._raw(number)
        there = {x.name: group_of(current_name(x)) for x in read.host_labels}
        laid = self._laid(read, self._notes.issue(number))
        shown = {label.name for label in laid.host_labels}
        groups = {there.get(name, group_of(name)) for name in (*add, *remove)} - {None}
        # One the note took the place of would be back, or stay beside the new one.
        replaced = [
            name
            for name, group in there.items()
            if group in groups and name not in (*shown, *add, *remove)
        ]
        remove = [*remove, *replaced]
        local = laid.local
        takes = [n for n in (*add, *remove) if not local and self._takes(n)]
        given = [name for name in add if name not in there and name in takes]
        taken = [name for name in remove if name in there and name in takes]
        kept = [name for name in add if name not in there and name not in given]
        hidden = [name for name in remove if name in there and name not in taken]

        def write() -> None:
            self._there.label(number, add=given, remove=taken)
            left = [label for label in read.host_labels if label.name not in taken]
            labels = (*left, *(Label(name, "", "") for name in given))
            self._read[number] = replace(read, host_labels=labels)

        told = [*(f"+{name}" for name in add), *(f"-{name}" for name in remove)]
        upstream = write if given or taken else None
        self._note_labels(number, kept, hidden, told, upstream)

    def _note_labels(
        self,
        number: int,
        add: Sequence[str],
        hide: Sequence[str],
        told: Sequence[str],
        upstream: Callable[[], None] | None = None,
    ) -> None:
        """Keeps in the issue's note the labels to `add` to upstream's and those of its
        own to `hide`, `told` being the whole change asked: a label of it that upstream
        took is no longer the note's to say."""
        changed = {name[1:] for name in told}

        def change(note: IssueNote) -> None:
            labels = [name for name in note.labels if name not in changed]
            hidden = [name for name in note.not_labels if name not in changed]
            note.labels = [*labels, *(name for name in add if name not in labels)]
            note.not_labels = [*hidden, *hide]
            if note.labels or note.not_labels:
                self._take(note)

        subject = " ".join(told or [f"+{name}" for name in add])
        self._notes.change_issue(number, f"labels {subject}", change, upstream)
        off = [name for name in add if group_of(name) is None or self.uses_pacenotes()]
        if off and not self.is_kept(number):
            _say(
                f"{named_issue(number)}: kept in the fork's notes, not upstream, "
                "which lacks them "
                f"or does not let you label: {', '.join(off)}"
            )

    def wait_on(
        self, number: int, *, add: Sequence[int] = (), remove: Sequence[int] = ()
    ) -> None:
        for other in add:
            if other == number:
                raise HostError(f"{named_issue(number)} cannot wait on itself")
            if other < 0:
                self._notes.own(other)
            else:
                self._raw(other)
        told = " ".join(
            [*(f"+{slug(n)}" for n in add), *(f"-{slug(n)}" for n in remove)]
        )
        if number < 0:

            def waiting(issue: OwnIssue) -> None:
                kept = [n for n in issue.waits_on if n not in remove]
                issue.waits_on = [*kept, *(n for n in add if n not in kept)]

            self._notes.change_own(number, f"waits on {told}", waiting)
            return
        there = self._raw(number).blockers
        own = [n for n in add if n < 0]
        given = [n for n in add if n > 0 and n not in there]
        taken = [n for n in remove if n in there]
        writes = (
            WAITS_ON not in self._there.lacks
            and self.uses_pacenotes()
            and self._there.may_label()
            and not self.is_kept(number)
        )
        upstream = None
        if writes and (given or taken):
            sent: dict[str, Sequence[int]] = {"add": given, "remove": taken}

            def write() -> None:
                self._there.wait_on(number, **sent)
                self._read.pop(number)

            upstream, given, taken = write, [], []
        given += own
        changed = {*add, *remove}

        def change(note: IssueNote) -> None:
            waits = [n for n in note.waits_on if n not in changed]
            dropped = [n for n in note.not_waits_on if n not in changed]
            note.waits_on, note.not_waits_on = [*waits, *given], [*dropped, *taken]
            if note.waits_on or note.not_waits_on:
                self._take(note)

        self._notes.change_issue(number, f"waits on {told}", change, upstream)

    # change requests

    def change_request(self, number: int) -> ChangeRequest:
        if number < 0:
            return self._local_request(number)
        found = self._there.change_request(number)
        about = [n.number for n in self._notes.owns() if n.published == number]
        found = replace(found, closes=(*found.closes, *about))
        note = self._notes.pull(number)
        if note is None:
            return found
        if note.review:
            address = self._notes.address(PULLS, number)
            own = Comment(note.author, note.created, note.review, address, own=True)
            found = replace(found, comments=(*found.comments, own))
        if note.written and not written_at(found.body):
            found = replace(found, body=signed(found.body, note.written))
        return found

    def open_change_request(
        self, base: str, head: str, title: str, body: str
    ) -> ChangeRequest:
        if self.uses_pacenotes():
            return self._there.open_change_request(base, head, title, body)
        shown = _shown(body)
        made = self._there.open_change_request(base, head, title, shown)
        try:
            self._note_written(made.number, body)
        except HostError as error:
            raise HostError(
                f"{self._there.words.of(made.number)} is opened, {made.url}, but the "
                f"commit it was written at is not in the notes: {error}"
            ) from None
        return made

    def edit_change_request(
        self, number: int, *, title: str | None = None, body: str | None = None
    ) -> None:
        if number < 0:
            self._refuse_named(f"{title or ''}\n{body or ''}")
            self._fork_host.edit_change_request(-number, title=title, body=body)
            return
        if body is None or self.uses_pacenotes():
            self._there.edit_change_request(number, title=title, body=body)
            return
        shown: str | None = _shown(body)
        if _shown(body).strip() == self._there.change_request(number).body.strip():
            shown = None

        def write() -> None:
            if title is not None or shown is not None:
                self._there.edit_change_request(number, title=title, body=shown)

        self._note_written(number, body, write)

    def _note_written(
        self, number: int, body: str, upstream: Callable[[], None] | None = None
    ) -> None:
        def change(note: PullNote) -> None:
            note.written = written_at(body) or note.written

        self._notes.change_pull(number, "description", change, upstream)

    def mark_ready(self, number: int) -> None:
        host, there = self._at(number)
        host.mark_ready(there)

    def close_change_request(self, number: int) -> None:
        host, there = self._at(number)
        host.close_change_request(there)

    def checks(self, number: int) -> list[Check] | None:
        host, there = self._at(number)
        return host.checks(there)

    def behind(self, number: int) -> int:
        host, there = self._at(number)
        return host.behind(there)

    def state(self, number: int) -> str:
        host, there = self._at(number)
        return host.state(there)

    def source_url(self, request: ChangeRequest, *, ssh: bool = False) -> str:
        host, there = self._at(request.number)
        return host.source_url(replace(request, number=there), ssh=ssh)

    def comment(self, number: int, body: str) -> str:
        if number < 0:
            self._refuse_named(body)
            return self._fork_host.comment(-number, body)
        if self.uses_pacenotes():
            return self._there.comment(number, body)
        return self._review(number, body)

    def _review(self, number: int, body: str) -> str:
        def change(note: PullNote) -> None:
            note.review = body

        self._notes.change_pull(number, "review", change)
        return self._notes.address(PULLS, number)

    def edit_comment(self, comment: Comment, body: str) -> None:
        if comment.url in self._on_fork:
            self._refuse_named(body)
            self._fork_host.edit_comment(comment, body)
            return
        number = _noted(comment)
        if number is None:
            self._there.edit_comment(comment, body)
        else:
            self._review(number, body)

    def delete_comment(self, comment: Comment) -> None:
        if comment.url in self._on_fork:
            self._fork_host.delete_comment(comment)
            return
        number = _noted(comment)
        if number is None:
            self._there.delete_comment(comment)
        else:
            self._review(number, "")


def _noted(comment: Comment) -> int | None:
    """The change request whose note keeps this comment, None for one of upstream's."""
    path = Path(comment.url)
    return int(path.stem) if path.parent == PLACE / PULLS else None


def _found(number: int, text: str) -> criteria_there.Block | None:
    try:
        return criteria_there.find(text)
    except criteria_there.TornError as error:
        raise HostError(f"{named_issue(number)}: {error}") from None


def _labels(names: Sequence[str]) -> tuple[Label, ...]:
    """Labels of the notes, pacenotes' own with what they mean."""
    ours = {label.name: label for label in LABELS}
    return tuple(ours.get(name, Label(name, "", "")) for name in names)


def _say(told: str) -> None:
    sys.stderr.write(f"pacenotes: {told}\n")


def _shown(body: str) -> str:
    return without_anchors(body.replace("\r\n", "\n")).strip("\n") + "\n"
