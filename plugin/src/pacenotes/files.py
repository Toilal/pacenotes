"""Issues as Markdown files, with no issue tracker: the third adapter of the port.

The issues live on a branch of their own, `pacenotes-issues`, with no history in common
with the code, checked out as a worktree at `.pacenotes/issues/` of the main checkout:
every worktree of the repository reads and writes that one copy, and each change is
one commit there. An issue is one file, `<number>-<words>.md`: a YAML front matter,
then its body, as on any host; `labels.yaml` beside them holds the labels."""

from __future__ import annotations

import contextlib
import os
import re
import sys
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from io import StringIO
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

from pacenotes import git
from pacenotes.host import (
    CHANGE_REQUESTS,
    CLOSED,
    DISCUSSIONS,
    OPEN,
    ORGANIZATIONS,
    ChangeRequest,
    Check,
    HostError,
    Inheritance,
    Organization,
    Settings,
    Words,
)
from pacenotes.issues import Comment, Issue
from pacenotes.schema import Label
from pacenotes.templates import FILES_LAYOUT

BRANCH = "pacenotes-issues"
FOLDER = Path(".pacenotes") / "issues"
LABELS = "labels.yaml"
IGNORED = f"/{FOLDER.as_posix()}/"
NAMED = re.compile(r"(\d+)(?:-[^/\\]*)?\.md")
FRONT = re.compile(r"\A---\n(.*?)\n---\n?(.*)\Z", re.S)
METHODS = frozenset({"squash", "rebase", "merge"})
FIELDS = ("number", "title", "state", "labels", "waits_on", "created", "updated")
LOCK = "pacenotes-issues.lock"


@dataclass
class _Stored:
    """An issue as its file holds it."""

    path: Path
    number: int
    title: str
    state: str
    labels: list[str]
    waits_on: list[int]
    created: str
    updated: str
    closed: str = ""
    closed_as: str = ""
    body: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


class FilesAddresses:
    """No links: a reference to the code, a test or a commit stays as it was written,
    a path or a sha that an editor opens."""

    home = ""

    def file(self, commit: str, path: str, line: int = 0, last: int = 0) -> str:
        return ""

    def commit(self, sha: str) -> str:
        return ""

    def compare(self, start: str, end: str) -> str:
        return ""

    def is_run(self, text: str) -> bool:
        return False


def _yaml() -> YAML:
    yaml = YAML(typ="safe", pure=True)
    yaml.default_flow_style = False
    yaml.allow_unicode = True
    yaml.width = 4096
    return yaml


def _ordered() -> YAML:
    """A writer that keeps the keys in the order given: the number and the title
    first, for whoever reads the file."""
    yaml = YAML()
    yaml.default_flow_style = False
    yaml.allow_unicode = True
    yaml.width = 4096
    return yaml


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _words(title: str) -> str:
    return "-".join(re.findall(r"[a-z0-9]+", title.lower()))[:60].rstrip("-")


def folder_of(cwd: Path) -> Path:
    """Where the issues are, from any worktree of the repository."""
    return git.main_checkout(cwd) / FOLDER


class Files:
    """The issues in the files of `folder`, `.pacenotes/issues/` of the main
    checkout."""

    name = "Files"
    comment_limit = 1 << 30
    lacks = frozenset({CHANGE_REQUESTS, DISCUSSIONS, ORGANIZATIONS})
    words = Words("change request", "change request", "#")
    layout = FILES_LAYOUT

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    @classmethod
    def at(cls, cwd: Path) -> Files:
        try:
            return cls(folder_of(cwd))
        except git.GitError as error:
            raise HostError(
                f"the issues in files need a git checkout: {error}"
            ) from None

    # reading

    def _paths(self) -> dict[int, Path]:
        if not self.folder.is_dir():
            raise HostError(
                f"{self.folder} does not exist: `pacenotes setup --files --apply` "
                f"creates it"
            )
        found: dict[int, Path] = {}
        for path in sorted(self.folder.glob("*.md")):
            named = NAMED.fullmatch(path.name)
            if not named:
                raise HostError(f"{path} is not named `<number>-<words>.md`")
            number = int(named[1])
            if number in found:
                raise HostError(
                    f"{found[number]} and {path} are both issue #{number}: "
                    f"renumber one of them"
                )
            found[number] = path
        return found

    def _read(self, path: Path) -> _Stored:
        try:
            text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
            front = FRONT.match(text)
            if not front:
                raise HostError(f"{path} has no front matter between `---` lines")
            data = _yaml().load(front[1]) or {}
        except HostError:
            raise
        except Exception as error:
            # ruamel raises ValueError, KeyError or RecursionError too, on some text.
            raise HostError(f"{path} cannot be read: {error}") from None
        if not isinstance(data, dict):
            raise HostError(f"{path}: its front matter is not a mapping")
        named = NAMED.fullmatch(path.name)
        number = data.get("number")
        if not named or number != int(named[1]):
            raise HostError(f"{path}: its front matter says number {number!r}")
        state = data.get("state", OPEN)
        labels, waits = data.get("labels") or [], data.get("waits_on") or []
        if (
            not isinstance(data.get("title"), str)
            or state not in (OPEN, CLOSED)
            or not isinstance(labels, list)
            or not all(isinstance(label, str) for label in labels)
            or not isinstance(waits, list)
            or not all(type(other) is int for other in waits)
        ):
            raise HostError(
                f"{path}: its front matter needs a `title`, a `state` open or closed, "
                f"`labels` names and `waits_on` issue numbers"
            )
        extra = {
            key: value
            for key, value in data.items()
            if key not in (*FIELDS, "closed", "closed_as")
        }
        return _Stored(
            path,
            number,
            data["title"],
            state,
            list(labels),
            list(waits),
            str(data.get("created") or ""),
            str(data.get("updated") or ""),
            str(data.get("closed") or ""),
            str(data.get("closed_as") or ""),
            front[2],
            extra,
        )

    def _all(self) -> dict[int, _Stored]:
        return {n: self._read(path) for n, path in self._paths().items()}

    def _one(self, number: int) -> _Stored:
        path = self._paths().get(number)
        if path is None:
            raise HostError(f"no issue #{number} in {self.folder}")
        return self._read(path)

    def _definitions(self) -> dict[str, Label]:
        path = self.folder / LABELS
        if not path.exists():
            return {}
        try:
            data = _yaml().load(path.read_text(encoding="utf-8")) or []
        except Exception as error:
            raise HostError(f"{path} cannot be read: {error}") from None
        if not isinstance(data, list) or not all(
            isinstance(item, dict) and isinstance(item.get("name"), str)
            for item in data
        ):
            raise HostError(f"{path} is not a list of labels, each with a `name`")
        return {
            item["name"]: Label(
                item["name"],
                str(item.get("color") or ""),
                str(item.get("description") or ""),
            )
            for item in data
        }

    def _issue(self, stored: _Stored, others: dict[int, str]) -> Issue:
        known = self._definitions()
        return Issue(
            number=stored.number,
            title=stored.title,
            host_labels=tuple(
                known.get(name, Label(name, "", "")) for name in stored.labels
            ),
            created_at=stored.created,
            url=stored.path.relative_to(self.folder.parent.parent).as_posix(),
            waits_on=tuple(
                f"#{other}" for other in stored.waits_on if others.get(other) != CLOSED
            ),
            body=stored.body,
            state=stored.state,
            closed_as=(stored.closed_as or "done") if stored.state == CLOSED else "",
            closed_at=stored.closed,
            blockers=tuple(stored.waits_on),
        )

    def _states(self, numbers: Sequence[int]) -> dict[int, str]:
        paths = self._paths()
        return {n: self._read(paths[n]).state for n in numbers if n in paths}

    def issue(self, number: int, *, comments: bool = False) -> Issue:
        stored = self._one(number)
        return self._issue(stored, self._states(stored.waits_on))

    def issues(
        self, *, closed: bool = False, words: str = "", limit: int = 500
    ) -> list[Issue]:
        stored = self._all()
        states = {n: s.state for n, s in stored.items()}
        wanted = words.lower().split()
        found = [
            self._issue(s, states)
            for n, s in sorted(stored.items(), reverse=True)
            if (closed or s.state == OPEN)
            and all(w in f"{s.title}\n{s.body}".lower() for w in wanted)
        ]
        return found[:limit]

    # writing

    @contextlib.contextmanager
    def _locked(self) -> Iterator[None]:
        """Holds the lock every writer of these issues takes, in git's common folder."""
        try:
            common = git.run(
                ["rev-parse", "--path-format=absolute", "--git-common-dir"],
                self.folder.parent.parent,
            ).strip()
        except git.GitError as error:
            raise HostError(f"the issues cannot be locked: {error}") from None
        with open(Path(common) / LOCK, "a+b") as handle:
            if sys.platform == "win32":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            yield

    def _write(self, path: Path, text: str) -> None:
        handle, aside = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
        try:
            with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as out:
                out.write(text)
            os.replace(aside, path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(aside)
            raise

    def _text(self, stored: _Stored) -> str:
        data: dict[str, Any] = {
            "number": stored.number,
            "title": stored.title,
            "state": stored.state,
            "labels": stored.labels,
            "waits_on": stored.waits_on,
            "created": stored.created,
            "updated": stored.updated,
        }
        if stored.state == CLOSED:
            data["closed"] = stored.closed
            if stored.closed_as:
                data["closed_as"] = stored.closed_as
        data.update(stored.extra)
        out = StringIO()
        _ordered().dump(data, out)
        return f"---\n{out.getvalue()}---\n{stored.body}"

    def _commit(self, paths: Sequence[Path], message: str) -> None:
        try:
            git.commit(self.folder, list(paths), message, hooks=False)
        except git.GitError as error:
            raise HostError(
                f"the change is written but not committed in {self.folder}: {error}"
            ) from None

    def _save(self, changed: Sequence[_Stored], message: str) -> None:
        for stored in changed:
            stored.updated = _now()
            self._write(stored.path, self._text(stored))
        self._commit([s.path for s in changed], message)

    def _change(self, number: int, message: str, change: Any) -> None:
        with self._locked():
            stored = self._one(number)
            change(stored)
            self._save([stored], f"#{number}: {message}")

    def _highest(self) -> int:
        """The highest number given, a deleted issue's included: in the folder, or in
        any commit of the issues' branch."""
        try:
            named = git.run(
                ["log", "--format=", "--name-only", BRANCH, "--"], self.folder
            )
        except git.GitError:
            named = ""
        found = (NAMED.fullmatch(Path(name).name) for name in named.split())
        given = [int(n[1]) for n in found if n]
        return max([*self._paths(), *given], default=0)

    def open_issue(self, title: str, body: str, labels: Sequence[str]) -> Issue:
        with self._locked():
            number = self._highest() + 1
            words = _words(title)
            path = self.folder / (f"{number}-{words}.md" if words else f"{number}.md")
            now = _now()
            stored = _Stored(path, number, title, OPEN, list(labels), [], now, now)
            stored.body = body
            self._write(path, self._text(stored))
            self._commit([path], f"#{number}: opened, {title}")
        return self._issue(stored, {})

    def edit_body(self, number: int, body: str) -> None:
        self._change(number, "body", lambda s: setattr(s, "body", body))

    def label(
        self, number: int, *, add: Sequence[str] = (), remove: Sequence[str] = ()
    ) -> None:
        if not (add or remove):
            return
        told = " ".join([*(f"+{n}" for n in add), *(f"-{n}" for n in remove)])

        def change(stored: _Stored) -> None:
            kept = [n for n in stored.labels if n not in remove]
            stored.labels = kept + [n for n in add if n not in kept]

        self._change(number, f"labels {told}", change)

    def wait_on(
        self, number: int, *, add: Sequence[int] = (), remove: Sequence[int] = ()
    ) -> None:
        if not (add or remove):
            return
        told = " ".join([*(f"+{n}" for n in add), *(f"-{n}" for n in remove)])

        def change(stored: _Stored) -> None:
            unknown = [n for n in add if n == number or n not in self._paths()]
            if unknown:
                named = ", ".join(f"#{n}" for n in unknown)
                raise HostError(
                    f"#{number} cannot wait on {named}: no such other issue"
                )
            kept = [n for n in stored.waits_on if n not in remove]
            stored.waits_on = kept + [n for n in add if n not in kept]

        self._change(number, f"waits on {told}", change)

    # labels

    def organization(self) -> Organization | None:
        raise HostError(f"{self.name} has no {ORGANIZATIONS}")

    def sibling(self, repository: str) -> Files:
        raise HostError(f"{self.name} has no {ORGANIZATIONS}")

    def own_templates(self) -> tuple[bool, bool]:
        raise HostError(f"{self.name} has no {ORGANIZATIONS}")

    def share_templates(
        self, files: Mapping[str, str], message: str, title: str, body: str
    ) -> str:
        raise HostError(f"{self.name} has no {ORGANIZATIONS}")

    def labels(self) -> list[Label]:
        return list(self._definitions().values())

    def inherited_labels(self) -> list[Label]:
        return []

    def inherited(self) -> Inheritance:
        return Inheritance()

    def _put_labels(
        self, labels: Sequence[Label], message: str, issues: Sequence[_Stored] = ()
    ) -> None:
        """Writes the labels and the issues given, then commits them together."""
        out = StringIO()
        _yaml().dump([vars(label) for label in labels], out)
        texts = {self.folder / LABELS: out.getvalue()}
        for stored in issues:
            stored.updated = _now()
            texts[stored.path] = self._text(stored)
        for path, text in texts.items():
            self._write(path, text)
        self._commit(list(texts), message)

    def put_label(self, label: Label) -> None:
        with self._locked():
            known = self._definitions()
            known[label.name] = label
            self._put_labels(list(known.values()), f"labels: {label.name}")

    def _relabeled(self, old: str, new: str | None) -> list[_Stored]:
        """The issues carrying `old`, given `new` in its place: every issue is read
        first, so that one that cannot be read changes nothing."""
        changed = []
        for stored in self._all().values():
            if old in stored.labels:
                kept = [n for n in stored.labels if n != old]
                if new is not None and new not in kept:
                    kept.append(new)
                stored.labels = kept
                changed.append(stored)
        return changed

    def rename_label(self, old: str, label: Label) -> None:
        with self._locked():
            issues = self._relabeled(old, label.name)
            known = {n: x for n, x in self._definitions().items() if n != old}
            known[label.name] = label
            told = f"labels: {old} to {label.name}"
            self._put_labels(list(known.values()), told, issues)

    def delete_label(self, name: str) -> None:
        with self._locked():
            issues = self._relabeled(name, None)
            known = self._definitions()
            known.pop(name, None)
            self._put_labels(list(known.values()), f"labels: -{name}", issues)

    def carrying(
        self, name: str, *, closed: bool, change_requests: bool
    ) -> list[tuple[int, list[str], bool]]:
        return [
            (n, list(s.labels), False)
            for n, s in sorted(self._all().items())
            if name in s.labels and (closed or s.state == OPEN)
        ]

    def give_label(self, number: int, name: str, *, change_request: bool) -> None:
        self.label(number, add=[name])

    # the repository

    def _root(self) -> Path:
        return self.folder.parent.parent

    def has_commit(self, sha: str) -> bool:
        try:
            git.run(["cat-file", "-e", f"{sha}^{{commit}}"], self._root())
        except git.GitError:
            return False
        return True

    def settings(self) -> Settings:
        root = self._root()
        try:
            remote = git.run(
                ["symbolic-ref", "--short", "refs/remotes/origin/HEAD"], root
            )
            default = remote.strip().removeprefix("origin/")
        except git.GitError:
            try:
                default = git.branch(root)
            except git.GitError as error:
                raise HostError(f"the default branch cannot be told: {error}") from None
        return Settings(default, METHODS)

    def links(self, issue_url: str | None = None) -> FilesAddresses:
        return FilesAddresses()

    # what the files lack

    def _lacking(self) -> HostError:
        return HostError(f"{self.name} has no {CHANGE_REQUESTS}")

    def change_requests(
        self, branch: str, *, closed: bool = False
    ) -> list[ChangeRequest]:
        raise self._lacking()

    def change_request(self, number: int) -> ChangeRequest:
        raise self._lacking()

    def state(self, number: int) -> str:
        raise self._lacking()

    def open_change_request(
        self, base: str, head: str, title: str, body: str
    ) -> ChangeRequest:
        raise self._lacking()

    def edit_change_request(
        self, number: int, *, title: str | None = None, body: str | None = None
    ) -> None:
        raise self._lacking()

    def mark_ready(self, number: int) -> None:
        raise self._lacking()

    def behind(self, number: int) -> int:
        raise self._lacking()

    def merge_message(self, number: int, method: str) -> str:
        raise self._lacking()

    def merge(self, number: int, method: str, message: str | None = None) -> None:
        raise self._lacking()

    def comment(self, number: int, body: str) -> str:
        raise self._lacking()

    def edit_comment(self, comment: Comment, body: str) -> None:
        raise self._lacking()

    def delete_comment(self, comment: Comment) -> None:
        raise self._lacking()

    def checks(self, number: int) -> list[Check] | None:
        raise self._lacking()


def create(root: Path) -> list[str]:
    """Makes the issues' worktree of the repository whose checkout is `root`, and
    leaves it out of the code's branches: what was done, nothing when it was there."""
    folder = folder_of(root)
    main = folder.parent.parent
    done = []
    if folder.exists():
        try:
            top = Path(git.run(["rev-parse", "--show-toplevel"], folder).strip())
            on = git.run(["branch", "--show-current"], folder).strip()
        except git.GitError:
            top, on = Path(), ""
        if top.resolve() != folder.resolve() or on != BRANCH:
            raise HostError(f"{folder} exists and is not the worktree of {BRANCH}")
    else:
        try:
            if not (
                _has(main, f"refs/heads/{BRANCH}")
                or _has(main, f"refs/remotes/origin/{BRANCH}")
            ):
                git.run(["branch", BRANCH, _first_commit(main)], main, hooks=False)
            git.run(["worktree", "prune"], main)
            git.run(["worktree", "add", str(folder), BRANCH], main, hooks=False)
        except git.GitError as error:
            raise HostError(f"{folder} cannot be made: {error}") from None
        done.append(f"{FOLDER.as_posix()}/: a worktree of {BRANCH}")
    if _left_out(root / ".gitignore"):
        done.append(f".gitignore: {IGNORED}")
    if root.resolve() != main.resolve():
        common = Path(git.run(["rev-parse", "--git-common-dir"], main).strip())
        exclude = (common if common.is_absolute() else main / common) / "info/exclude"
        if _left_out(exclude):
            done.append(f"{exclude}: {IGNORED}, for the main checkout")
    return done


def _left_out(ignore: Path) -> bool:
    """Adds the issues' folder to this ignore file; False when it was there."""
    text = ignore.read_text(encoding="utf-8") if ignore.exists() else ""
    if IGNORED in text.splitlines():
        return False
    before = text if not text or text.endswith("\n") else text + "\n"
    ignore.parent.mkdir(parents=True, exist_ok=True)
    ignore.write_text(f"{before}{IGNORED}\n", encoding="utf-8")
    return True


def _first_commit(root: Path) -> str:
    """A commit of an empty tree, with no parent: the start of the issues' branch,
    made by what every git has, where `worktree add --orphan` needs git 2.42."""
    handle, empty = tempfile.mkstemp()
    os.close(handle)
    try:
        tree = git.run(["hash-object", "-t", "tree", "-w", empty], root).strip()
    finally:
        os.unlink(empty)
    return git.run(["commit-tree", tree, "-m", "pacenotes: the issues"], root).strip()


def _has(root: Path, ref: str) -> bool:
    try:
        git.run(["show-ref", "--verify", "--quiet", ref], root)
    except git.GitError:
        return False
    return True
