"""A fork's notes, in contribution mode: what pacenotes keeps of upstream's issues and
change requests wherever upstream does not take it.

They live on the fork's branch `pacenotes` (`store.py`): `issues/<number>.md` and
`pulls/<number>.md`, each a YAML front matter then its text, and `issues/local-3.md` for
`local#3`, an issue that only the fork has; `config.yaml` is the fork's
configuration. Each change is one commit, pushed to `origin`: a push that fails is said,
and the next one takes the commit along."""

from __future__ import annotations

import contextlib
import re
import shlex
import sys
from collections.abc import Callable, Iterator, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from io import StringIO
from pathlib import Path
from typing import Any

from pacenotes import git, store
from pacenotes.host import CLOSED, OPEN, HostError
from pacenotes.numbers import LOCAL, named_issue, slug
from pacenotes.store import BRANCH, HERE, ISSUES, OF_NOTES, PLACE, TRACKED

PULLS = "pulls"
CONFIG = "config.yaml"
PUSHES = 3
KEPT, SHOWN = "kept", "shown"
"""What `local` says of an issue: kept on the fork, or shown upstream after all, its
text still in the note."""


@dataclass
class IssueNote:
    """What the fork says of an issue: `labels` and `waits_on` beside upstream's,
    `not_labels` and `not_waits_on` those of upstream's it does not count, `body` its
    text once it has one of its own; `upstream`, the digest of upstream's text when it
    was taken; `criteria`, `upstream` when the issue holds its criteria itself, else the
    digest of those it held when the note was given its own; `local`, `KEPT` or `SHOWN`,
    and `request` the number of its change request in the fork's own repository."""

    number: int
    labels: list[str] = field(default_factory=list)
    not_labels: list[str] = field(default_factory=list)
    waits_on: list[int] = field(default_factory=list)
    not_waits_on: list[int] = field(default_factory=list)
    upstream: str = ""
    taken: str = ""
    criteria: str = ""
    body: str = ""
    local: str = ""
    request: int = 0


@dataclass
class OwnIssue:
    """An issue that only the fork has, its number negative here: what its host would
    hold of another, `closed_as` being `done`, `turned down` or `duplicate`; `request`,
    the number of its change request in the fork's own repository, and `published` that
    of upstream's once its change is proposed there, 0 for none; `replaced`, the issue
    of upstream its change was proposed for instead, 0 for none."""

    number: int
    title: str
    state: str = OPEN
    created: str = ""
    closed: str = ""
    closed_as: str = ""
    labels: list[str] = field(default_factory=list)
    waits_on: list[int] = field(default_factory=list)
    request: int = 0
    published: int = 0
    replaced: int = 0
    body: str = ""


@dataclass
class PullNote:
    """What the fork says of a change request: the commit its description was written
    at, and its review, by whom and since when."""

    number: int
    written: str = ""
    author: str = ""
    created: str = ""
    review: str = ""


@dataclass
class ConfigFile:
    """The text of the fork's configuration, None when the notes have none; `gone` when
    origin has no notes any more: nothing written then comes from their last fetch."""

    text: str | None = None
    gone: bool = False


class Notes(store.Store):
    what = "the notes"
    remade = "run the command again"

    def __init__(self, folder: Path, checkout: Path) -> None:
        super().__init__(folder, checkout)
        self._asked = False
        self._refused: dict[str, str] = {}
        """Why each file changed both here and on origin is not written."""
        self._merging = False
        """Whether the user is merging in the folder, which is then read as last
        committed and left alone."""
        self._lockable = True
        self._out_of_reach = False
        """Whether origin, last asked for its notes, did not answer."""
        self._gone = False
        """Whether origin, at its last answer, had none."""

    @classmethod
    def at(cls, cwd: Path) -> Notes:
        try:
            return cls(store.folder_of(cwd, cls.what), cwd)
        except git.GitError as error:
            raise HostError(f"the notes need the main checkout: {error}") from None

    # reading

    def issue(self, number: int) -> IssueNote | None:
        return self._read(ISSUES, number, self._issue)

    def issues(self) -> dict[int, IssueNote]:
        if not self._open():
            return {}
        with self._reading():
            paths = self._files(ISSUES)
            found = [self._issue(p, int(p.stem)) for p in paths if p.stem.isdigit()]
        return {note.number: note for note in found}

    def own(self, number: int) -> OwnIssue:
        found = self._read(ISSUES, number, self._own)
        if found is None:
            raise HostError(f"the fork has no issue {named_issue(number)}")
        return found

    def owns(self) -> list[OwnIssue]:
        """The issues that only the fork has, the last opened first."""
        if not self._open():
            return []
        with self._reading():
            numbers = [_own_number(path.name) for path in self._files(ISSUES)]
            opened = sorted(n for n in numbers if n)
            return [self._own(self._path(ISSUES, n), n) for n in opened]

    def pull(self, number: int) -> PullNote | None:
        return self._read(PULLS, number, self._pull)

    def address(self, folder: str, number: int) -> str:
        return (PLACE / folder / f"{slug(number)}.md").as_posix()

    def _path(self, folder: str, number: int) -> Path:
        return self.folder / folder / f"{slug(number)}.md"

    def _read[T](
        self, folder: str, number: int, read: Callable[[Path, int], T]
    ) -> T | None:
        if not self._open():
            return None
        with self._reading():
            path = self._path(folder, number)
            return read(path, number) if self._has(path) else None

    @contextlib.contextmanager
    def _reading(self) -> Iterator[None]:
        """The lock, or none where it cannot be taken: a note is replaced whole, never
        half written."""
        if self._lockable:
            with self._locked():
                yield
        else:
            self._check_worktree(self._common())
            yield

    def _name(self, path: Path) -> str:
        return path.relative_to(self.folder).as_posix()

    def _content(self, path: Path) -> str:
        if self._merging:
            return git.file_at("HEAD", self._name(path), self.folder) or ""
        return super()._content(path)

    def _has(self, path: Path) -> bool:
        if self._merging:
            return git.file_at("HEAD", self._name(path), self.folder) is not None
        return path.is_file()

    def _files(self, folder: str) -> list[Path]:
        if not self._merging:
            return sorted((self.folder / folder).glob("*.md"))
        listed = ["ls-tree", "-r", "-z", "--name-only", "HEAD", f"{folder}/"]
        names = git.run(listed, self.folder).split("\0")
        return [self.folder / name for name in sorted(names) if name.endswith(".md")]

    def _issue(self, path: Path, number: int) -> IssueNote:
        data, body = self._front(path)
        return IssueNote(
            _number(data, number, path),
            _listed(data, "labels", str, path),
            _listed(data, "not_labels", str, path),
            _listed(data, "waits_on", int, path),
            _listed(data, "not_waits_on", int, path),
            str(data.get("upstream") or ""),
            str(data.get("taken") or ""),
            str(data.get("criteria") or ""),
            body,
            str(data.get("local") or ""),
            _request(data, "request", path),
        )

    def _own(self, path: Path, number: int) -> OwnIssue:
        data, body = self._front(path)
        _number(data, -number, path)
        return OwnIssue(
            number,
            str(data.get("title") or ""),
            CLOSED if data.get("state") == CLOSED else OPEN,
            str(data.get("created") or ""),
            str(data.get("closed") or ""),
            str(data.get("closed_as") or ""),
            _listed(data, "labels", str, path),
            _listed(data, "waits_on", int, path),
            _request(data, "request", path),
            _request(data, "published", path),
            _request(data, "replaced", path),
            body,
        )

    def _pull(self, path: Path, number: int) -> PullNote:
        data, review = self._front(path)
        return PullNote(
            _number(data, number, path),
            str(data.get("written") or ""),
            str(data.get("author") or ""),
            str(data.get("created") or ""),
            review,
        )

    # writing

    def change_issue(
        self,
        number: int,
        told: str,
        change: Callable[[IssueNote], None],
        upstream: Callable[[], None] | None = None,
    ) -> None:
        """Changes the issue's note, made when it has none and there is something to
        keep. `upstream` is the part of the change written there, once the note is
        known to take its own."""

        def text(note: IssueNote) -> str:
            data: dict[str, Any] = {
                "number": note.number,
                "labels": note.labels,
                "not_labels": note.not_labels,
                "waits_on": note.waits_on,
                "not_waits_on": note.not_waits_on,
                "upstream": note.upstream,
                "taken": note.taken,
                "criteria": note.criteria,
            }
            if note.local:
                data["local"] = note.local
            if note.request:
                data["request"] = note.request
            return _text(data, note.body)

        self._change(
            self._path(ISSUES, number),
            f"issue {number}: {told}",
            lambda path: self._issue(path, number),
            lambda: IssueNote(number),
            change,
            text,
            upstream,
        )

    def change_own(
        self, number: int, told: str, change: Callable[[OwnIssue], None]
    ) -> None:
        self.own(number)
        self._change(
            self._path(ISSUES, number),
            f"issue {slug(number)}: {told}",
            lambda path: self._own(path, number),
            lambda: OwnIssue(number, ""),
            change,
            _own_text,
            None,
        )

    def open_own(self, title: str, body: str, labels: Sequence[str]) -> OwnIssue:
        """Opens an issue that only the fork has, under the number after the highest
        ever given. One that another machine pushed first keeps its number: this one
        takes the next."""
        self._open(making=True)
        with self._locked():
            if self._under_way():
                raise HostError(self._waiting())
            before = git.head(self.folder)
            opened = self._write_own(title, body, labels)
            for _ in range(PUSHES):
                if not self._sent():
                    return opened
                try:
                    tip = self._on_origin()
                    if not tip or git.holds(git.head(self.folder), tip, self.folder):
                        break
                    tip = self._fetched(tip)
                    name = self._name(self._path(ISSUES, opened.number))
                    if git.file_at(tip, name, self.folder) is None:
                        if self._take(tip)[0]:
                            break
                        continue
                    back = ["reset", "--quiet", "--keep", before]
                    git.run(back, self.folder, hooks=False)
                except (git.GitError, HostError):
                    break
                # The issue is in the notes no more: what fails here is the command's.
                self._take(tip)
                opened = self._write_own(title, body, labels)
            self._push()
        return opened

    def _write_own(self, title: str, body: str, labels: Sequence[str]) -> OwnIssue:
        number = -self._highest_own() - 1
        opened = OwnIssue(
            number, title, created=store.now(), labels=[*labels], body=body
        )
        path = self._path(ISSUES, number)
        self._commit({path: _own_text(opened)}, f"issue {slug(number)}: opened")
        return opened

    def _highest_own(self) -> int:
        """The highest number given to an issue of the fork alone, a deleted one's
        included, here or on origin as last fetched."""
        refs = [HERE, *([TRACKED] if store.has(self._main(), TRACKED) else [])]
        shown = ["log", "--no-show-signature", "--format=", "--name-only", "-z"]
        try:
            named = git.run([*shown, *refs, "--", f"{ISSUES}/"], self.folder)
        except git.GitError as error:
            raise HostError(f"the notes' history cannot be read: {error}") from None
        given = (_own_number(Path(name.strip()).name) for name in named.split("\0"))
        return max((-number for number in given), default=0)

    def change_pull(
        self,
        number: int,
        told: str,
        change: Callable[[PullNote], None],
        upstream: Callable[[], None] | None = None,
    ) -> None:
        def text(note: PullNote) -> str:
            if note.review and not note.created:
                note.author, note.created = self._user(), store.now()
            data = {
                "number": note.number,
                "written": note.written,
                "author": note.author,
                "created": note.created,
            }
            return _text(data, note.review)

        self._change(
            self._path(PULLS, number),
            f"change request {number}: {told}",
            lambda path: self._pull(path, number),
            lambda: PullNote(number),
            change,
            text,
            upstream,
        )

    def change_config(self, told: str, change: Callable[[ConfigFile], None]) -> None:
        """Changes the fork's configuration, made when there is something to keep."""

        def read(path: Path) -> ConfigFile:
            try:
                return ConfigFile(self._content(path), self._gone)
            except (OSError, UnicodeDecodeError) as error:
                raise HostError(f"{path} cannot be read: {error}") from None

        self._change(
            self.folder / CONFIG,
            f"configuration: {told}",
            read,
            lambda: ConfigFile(gone=self._gone),
            change,
            lambda config: config.text or "",
            None,
        )

    def _change[T](
        self,
        path: Path,
        subject: str,
        read: Callable[[Path], T],
        new: Callable[[], T],
        change: Callable[[T], None],
        text: Callable[[T], str],
        upstream: Callable[[], None] | None,
    ) -> None:
        """Changes a note and commits it, when the change makes one. The subject never
        says `#N`: the fork's host would read it as one of its own."""

        def changed() -> T | None:
            note = read(path) if self._has(path) else new()
            before = deepcopy(note)
            change(note)
            return None if note == before else note

        there = self._open()
        with self._reading() if there else contextlib.nullcontext():
            same = changed() is None
        if same:
            if upstream:
                upstream()
            return
        self._open(making=True)
        with self._locked():
            note = changed()
            if note is not None:
                self._refuse(path)
            if upstream:
                upstream()
            if note is None:
                return
            try:
                self._save(path, text(note), subject)
            except HostError as error:
                if not upstream:
                    raise
                told = f"upstream has the change, the notes have not theirs: {error}"
                raise HostError(told) from None

    def _refuse(self, path: Path) -> None:
        """Refuses a note that cannot be written."""
        if self._under_way():
            raise HostError(self._waiting())
        refused = self._refused.get(self._name(path))
        if refused:
            raise HostError(refused)

    def _under_way(self) -> bool:
        return store.marked(self.folder, "MERGE_HEAD")

    def _waiting(self) -> str:
        abort = shlex.join(["git", "-C", str(self.folder), "merge", "--abort"])
        return (
            f"a merge is under way in {self.folder}: the notes are read as last "
            f"committed, and none is written until it is committed, or given up with "
            f"`{abort}`"
        )

    def _save(self, path: Path, text: str, told: str) -> None:
        self._commit({path: text}, told)
        self._push()

    # the branch, here and on origin

    def _open(self, *, making: bool = False) -> bool:
        """Whether the notes are here, once what origin has more is taken: asked once,
        for the whole command. A clone that has none takes origin's; `making`, it
        starts some when origin has none either."""
        if not self._asked:
            self._asked = True
            store.check_here(self._main(), OF_NOTES)
            try:
                self._bring()
            except store.Unlockable as error:
                self._lockable = False
                _say(f"the fork's notes are not brought up to date: {_line(error)}")
            if self.folder.exists():
                self._merging = self._under_way()
        if not self.folder.exists() and making:
            with self._lock():
                if not self.folder.exists():
                    self._make("")
        return self.folder.exists()

    def _bring(self) -> None:
        with self._lock() as common:
            tip = self._on_origin()
            if self.folder.exists():
                self._check_worktree(common)
                self._catch_up(tip)
            elif tip or self._has_branch():
                self._make(tip)
            elif self._out_of_reach:
                store.check_fetched(self._main(), OF_NOTES)

    def _main(self) -> Path:
        return self.folder.parents[len(PLACE.parts) - 1]

    def _has_branch(self) -> bool:
        return store.has(self._main(), HERE)

    def _on_origin(self) -> str:
        """The commit origin's notes are at, '' when it has none or cannot be asked,
        which is said."""
        names = [HERE, f"{HERE}/*"]
        try:
            listed = git.run(["ls-remote", "--refs", "origin", *names], self._main())
        except git.GitError as error:
            self._out_of_reach = True
            _say(f"the fork's notes cannot be read from origin: {_line(error)}")
            return ""
        tip = store.tip(listed, OF_NOTES, "on origin")
        self._out_of_reach, self._gone = False, not tip
        return tip

    def _set_aside(self) -> None:
        """Moves the last fetch of notes that origin has no more to a ref that nothing
        reads, unless origin has some again. Asked under the lock of the change just
        committed, and once the commit to move is known: a ref that has moved since is
        refused by git."""
        main = self._main()
        last = git.tip(TRACKED, main)
        if not last or self._on_origin():
            return
        if self._out_of_reach:
            raise git.GitError("their last fetch is not set aside")
        ref = store.dropped(last, main)
        git.run(["update-ref", ref, last], main, hooks=False)
        try:
            git.run(["update-ref", "-d", TRACKED, last], main, hooks=False)
        except git.GitError:
            if store.has(main, TRACKED):
                raise
        told = (
            f"origin has no branch {BRANCH} any more: its last fetch is set aside at "
            f"{ref}"
        )
        if store.holds(last, main) == OF_NOTES:
            merge = shlex.join(["git", "-C", str(self.folder), "merge", ref])
            told += f", bring its notes back with `{merge}`"
        _say(told)

    def _make(self, tip: str) -> None:
        """Checks the branch out, from the one here, else from origin's at `tip`, else
        new, and keeps its folder out of git without changing a tracked file."""
        main = self._main()
        store.check_place(main, self.folder)
        try:
            had = self._has_branch()
            if not had:
                start = self._start(tip)
                made = ["branch", "--no-track", BRANCH, start]
                git.run(made, main, hooks=False)
            store.add(main, self.folder)
            git.ignore(git.exclude_file(main), store.IGNORED)
        except (git.GitError, OSError) as error:
            raise HostError(f"{self.folder} cannot be made: {error}") from None
        if had:
            self._catch_up(tip)

    def _start(self, tip: str) -> str:
        """Where the branch starts: origin's, as last fetched when it cannot be asked,
        else a first commit."""
        main = self._main()
        if tip:
            return self._fetched(tip)
        if not self._gone and store.holds(TRACKED, main) == OF_NOTES:
            return TRACKED
        return store.first_commit(main, OF_NOTES)

    def _fetched(self, tip: str) -> str:
        """The commit origin's notes are at once fetched: `tip`, or a later one."""
        main = self._main()
        if not git.known(tip, main):
            git.fetch(f"+{HERE}:{TRACKED}", main)
            tip = git.resolve(TRACKED, main)
        store.check(tip, OF_NOTES, "on origin", main)
        return tip

    def _catch_up(self, tip: str) -> None:
        """Takes what origin's notes have more. A file changed on both sides stays as
        it is here, and is written no more until the two are brought together."""
        if self._under_way():
            _say(self._waiting())
            return
        why, both = self._take(tip)
        self._refused = dict.fromkeys(both, why)
        if why:
            _say(f"the notes here are used as they are, {why}")

    def _take(self, tip: str) -> tuple[str, list[str]]:
        """Merges origin's notes: why not, '' once done, and the files changed on both
        sides."""
        begun = False
        try:
            if not tip or git.holds(git.head(self.folder), tip, self.folder):
                return "", []
            tip = self._fetched(tip)
            both = self._changed_on_both(tip)
            if both:
                merge = ["git", "-C", str(self.folder), "merge", tip]
                why = (
                    f"{', '.join(both)} of the notes changed on another machine too, "
                    f"neither is overwritten: bring them together with "
                    f"`{shlex.join(merge)}`, then run the command again"
                )
                return why, both
            if self._under_way():
                return self._waiting(), []
            begun = True
            merge = ["-c", "merge.renames=false", "merge", "--quiet", "--ff"]
            git.run([*merge, "-m", "notes merged", tip], self.folder, hooks=False)
        except git.GitError as error:
            if begun:
                with contextlib.suppress(git.GitError):
                    git.run(["merge", "--abort"], self.folder, hooks=False)
            return f"origin's cannot be taken: {_line(error)}", []
        return "", []

    def _changed_on_both(self, tip: str) -> list[str]:
        head = git.head(self.folder)
        base = git.run(["merge-base", head, tip], self.folder).strip()

        def changed(end: str) -> set[str]:
            diff = ["diff", "--name-only", "--no-renames", "-z", base, end]
            return {name for name in git.run(diff, self.folder).split("\0") if name}

        return sorted(
            name
            for name in changed(head) & changed(tip)
            if git.file_at(head, name, self.folder)
            != git.file_at(tip, name, self.folder)
        )

    def _sent(self) -> str:
        """Pushes the branch once: why it is not, '' once done."""
        try:
            if self._gone:
                self._set_aside()
            push = ["push", "--quiet", "origin", f"{HERE}:{HERE}"]
            git.run(push, self.folder, hooks=False)
        except (git.GitError, HostError) as error:
            return _line(error)
        return ""

    def _push(self) -> None:
        """Pushes the branch, once what another machine pushed meanwhile is taken. A
        push that fails is only said: the notes are here. It moves the last fetch,
        which is first set aside when origin has no notes any more."""
        why = ""
        for _ in range(PUSHES):
            why = self._sent()
            if not why:
                return
            try:
                tip = self._on_origin()
                if not tip or git.holds(git.head(self.folder), tip, self.folder):
                    break
                refused, _ = self._take(tip)
            except HostError as error:
                refused = _line(error)
            if refused:
                why = refused
                break
        _say(
            f"the notes are kept in {self.folder}, not pushed to origin, which the "
            f"next change to one tries again: {why}"
        )


def _say(told: str) -> None:
    sys.stderr.write(f"pacenotes: {told}\n")


def _line(error: Exception) -> str:
    return " ".join(str(error).split())


def _text(data: dict[str, Any], body: str) -> str:
    out = StringIO()
    store.writer().dump(data, out)
    return f"---\n{out.getvalue()}---\n{body}"


def _number(data: dict[str, Any], number: int, path: Path) -> int:
    if data.get("number") != number:
        raise HostError(f"{path}: its front matter says number {data.get('number')!r}")
    return number


def _request(data: dict[str, Any], key: str, path: Path) -> int:
    found = data.get(key) or 0
    if type(found) is not int or found < 0:
        raise HostError(f"{path}: its front matter needs a number as `{key}`")
    return found


def _own_number(name: str) -> int:
    """The number of the issue of the fork alone in the file of that name, 0 for no
    such file."""
    told = re.fullmatch(rf"{LOCAL}([1-9]\d*)\.md", name)
    return -int(told[1]) if told else 0


def _own_text(issue: OwnIssue) -> str:
    data: dict[str, Any] = {
        "number": -issue.number,
        "title": issue.title,
        "state": issue.state,
        "created": issue.created,
    }
    if issue.state == CLOSED:
        data |= {"closed": issue.closed, "closed_as": issue.closed_as}
    data |= {"labels": issue.labels, "waits_on": issue.waits_on}
    if issue.request:
        data["request"] = issue.request
    if issue.published:
        data["published"] = issue.published
    if issue.replaced:
        data["replaced"] = issue.replaced
    return _text(data, issue.body)


def _listed[T](data: dict[str, Any], key: str, kind: type[T], path: Path) -> list[T]:
    found = data.get(key) or []
    if not isinstance(found, list) or not all(type(x) is kind for x in found):
        raise HostError(f"{path}: its front matter needs a list as `{key}`")
    return list(found)
