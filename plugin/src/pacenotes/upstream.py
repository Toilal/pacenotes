"""Upstream as a fork's checkout works on it, in contribution mode: its host's adapter,
with the fork's notes laid over what it reads, and written in place of what upstream
does not take."""

from __future__ import annotations

import hashlib
import sys
from collections.abc import Callable, Sequence
from dataclasses import replace
from functools import cached_property
from pathlib import Path
from typing import Any

from pacenotes import config
from pacenotes.description import signed, without_anchors, written_at
from pacenotes.host import (
    OPEN,
    WAITS_ON,
    ChangeRequest,
    Host,
    HostError,
    IncompleteRead,
)
from pacenotes.issues import Comment, Issue, Noted
from pacenotes.notes import ISSUES, PLACE, PULLS, IssueNote, Notes, PullNote
from pacenotes.schema import LABELS, Label, current_name, group_of
from pacenotes.store import now
from pacenotes.templates import marked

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
    """The digest of a text, the blanks a host may trim aside."""
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").strip().split("\n")]
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


class Upstream:
    """Upstream's host `_there`, for the fork's checkout at `root`. What is not
    defined here is upstream's as it is."""

    def __init__(self, there: Host, root: Path) -> None:
        self._there = there
        self._root = root
        self._read: dict[int, Issue] = {}
        self._unread: set[int] = set()

    def __getattr__(self, name: str) -> Any:
        if name in OF_ITS_OWNER:
            raise HostError("setting upstream up is its owner's to do, not a fork's")
        return getattr(self._there, name)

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

    # issues

    def issue(self, number: int, *, comments: bool = False) -> Issue:
        found = self._there.issue(number, comments=comments)
        self._read[number] = found
        return self._laid(found, self._notes.issue(number))

    def issues(
        self, *, closed: bool = False, words: str = "", limit: int | None = 500
    ) -> list[Issue]:
        try:
            found = self._there.issues(closed=closed, words=words, limit=limit)
        except IncompleteRead as error:
            raise IncompleteRead(str(error), self._all_laid(error.issues)) from None
        return self._all_laid(found)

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
            return self._raw(number).state == OPEN
        except HostError as error:
            self._unread.add(number)
            _say(f"#{number}, waited on, is counted open, it cannot be read: {error}")
            return True

    def _laid(self, found: Issue, note: IssueNote | None) -> Issue:
        if note is None:
            return found
        groups = {group_of(name) for name in note.labels} - {None}
        theirs = [
            label
            for label in found.host_labels
            if label.name not in (*note.not_labels, *note.labels)
            and group_of(current_name(label)) not in groups
        ]
        ours = {label.name: label for label in LABELS}
        own = [ours.get(name, Label(name, "", "")) for name in note.labels]
        dropped = {f"#{n}" for n in note.not_waits_on}
        waits = [waited for waited in found.waits_on if waited not in dropped]
        waits += [f"#{n}" for n in note.waits_on if self._holds(n)]
        blockers = [n for n in found.blockers if n not in note.not_waits_on]
        return replace(
            found,
            host_labels=(*own, *theirs),
            waits_on=tuple(dict.fromkeys(waits)),
            blockers=tuple(dict.fromkeys([*blockers, *note.waits_on])),
            body=note.body or found.body,
            note=Noted(
                self._notes.address(ISSUES, note.number),
                note.taken,
                note.upstream != digest(found.body),
            ),
        )

    def _take(self, note: IssueNote) -> None:
        """Marks the note as taken from upstream's text of now, unless it already has
        a text of its own, which is about the one it was written from."""
        if not note.body:
            text = digest(self._raw(note.number).body)
            if text != note.upstream:
                note.upstream, note.taken = text, now()[:10]

    def open_issue(self, title: str, body: str, labels: Sequence[str]) -> Issue:
        if not self.uses_pacenotes():
            body = without_anchors(body.replace("\r\n", "\n"))
        given = [name for name in labels if self._takes(name)]
        kept = [name for name in labels if name not in given]
        opened = self._there.open_issue(title, body, given)
        self._read[opened.number] = replace(opened, body=body)
        if kept:
            try:
                self._note_labels(opened.number, kept, [], [])
            except HostError as error:
                raise HostError(
                    f"#{opened.number} is opened, {opened.url}, but its labels "
                    f"{', '.join(kept)} are not in the notes: {error}"
                ) from None
        return opened

    def edit_body(self, number: int, body: str) -> None:
        note = self._notes.issue(number)
        own = note is not None and bool(note.body)
        if not own and self.uses_pacenotes() and self._there.may_push():
            read = self._raw(number)

            def renew(note: IssueNote) -> None:
                note.upstream, note.taken = digest(body), now()[:10]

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

    def label(
        self, number: int, *, add: Sequence[str] = (), remove: Sequence[str] = ()
    ) -> None:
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
        given = [name for name in add if name not in there and self._takes(name)]
        taken = [name for name in remove if name in there and self._takes(name)]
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
        if off:
            _say(
                f"#{number}: kept in the fork's notes, not upstream, which lacks them "
                f"or does not let you label: {', '.join(off)}"
            )

    def wait_on(
        self, number: int, *, add: Sequence[int] = (), remove: Sequence[int] = ()
    ) -> None:
        for other in add:
            if other == number:
                raise HostError(f"#{number} cannot wait on itself")
            self._raw(other)
        there = self._raw(number).blockers
        given = [n for n in add if n not in there]
        taken = [n for n in remove if n in there]
        writes = (
            WAITS_ON not in self._there.lacks
            and self.uses_pacenotes()
            and self._there.may_label()
        )
        upstream = None
        if writes and (given or taken):
            sent: dict[str, Sequence[int]] = {"add": given, "remove": taken}

            def write() -> None:
                self._there.wait_on(number, **sent)
                self._read.pop(number)

            upstream, given, taken = write, [], []
        changed = {*add, *remove}

        def change(note: IssueNote) -> None:
            waits = [n for n in note.waits_on if n not in changed]
            dropped = [n for n in note.not_waits_on if n not in changed]
            note.waits_on, note.not_waits_on = [*waits, *given], [*dropped, *taken]
            if note.waits_on or note.not_waits_on:
                self._take(note)

        told = " ".join([*(f"+{n}" for n in add), *(f"-{n}" for n in remove)])
        self._notes.change_issue(number, f"waits on {told}", change, upstream)

    # change requests

    def change_request(self, number: int) -> ChangeRequest:
        found = self._there.change_request(number)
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

    def comment(self, number: int, body: str) -> str:
        if self.uses_pacenotes():
            return self._there.comment(number, body)
        return self._review(number, body)

    def _review(self, number: int, body: str) -> str:
        def change(note: PullNote) -> None:
            note.review = body

        self._notes.change_pull(number, "review", change)
        return self._notes.address(PULLS, number)

    def edit_comment(self, comment: Comment, body: str) -> None:
        number = _noted(comment)
        if number is None:
            self._there.edit_comment(comment, body)
        else:
            self._review(number, body)

    def delete_comment(self, comment: Comment) -> None:
        number = _noted(comment)
        if number is None:
            self._there.delete_comment(comment)
        else:
            self._review(number, "")


def _noted(comment: Comment) -> int | None:
    """The change request whose note keeps this comment, None for one of upstream's."""
    path = Path(comment.url)
    return int(path.stem) if path.parent == PLACE / PULLS else None


def _say(told: str) -> None:
    sys.stderr.write(f"pacenotes: {told}\n")


def _shown(body: str) -> str:
    return without_anchors(body.replace("\r\n", "\n")).strip("\n") + "\n"
