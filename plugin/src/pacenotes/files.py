"""Issues as Markdown files, with no issue tracker: the third adapter of the port.

The issues live on a branch of their own, `pacenotes-issues`, with no history in common
with the code, checked out as a worktree at `.pacenotes/issues/` of the main checkout:
every worktree of the repository reads and writes that one copy, and each change is
one commit there. An issue is one file, `<number>-<words>.md`: a YAML front matter,
then its body, as on any host; `labels.yaml` beside them holds the labels.

A branch's change request is a folder of `changes/`, named by its number from the
issues' sequence: `change.md`, its front matter then its description, and each comment
kept on it, `1.md`, `2.md`… It is merged by git, with the code's hooks, in the
checkout that has its base checked out."""

from __future__ import annotations

import contextlib
import errno
import os
import re
import shlex
import shutil
import sys
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from io import StringIO
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

from pacenotes import config, git
from pacenotes.description import closes, closing_numbers
from pacenotes.host import (
    CHECKS,
    CLOSED,
    DISCUSSIONS,
    MERGED,
    OPEN,
    ORGANIZATIONS,
    ChangeRequest,
    Check,
    HostError,
    Inheritance,
    InheritedTemplate,
    Organization,
    OutdatedBranch,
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
MERGE_LOCK = "pacenotes-merge.lock"
CHANGES = "changes"
CHANGE = "change.md"
CHANGE_STATES = (OPEN, CLOSED, MERGED)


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


@dataclass
class _Change:
    """A change request as its file holds it."""

    path: Path
    number: int
    title: str
    branch: str
    base: str
    state: str
    draft: bool
    closes: list[int]
    created: str
    updated: str
    merged_at: str = ""
    body: str = ""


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
    """Where the issues are, from any worktree of the repository. Refuses while they
    are in its git folder, kept elsewhere, where nobody looks."""
    folder = git.main_checkout(cwd) / FOLDER
    misplaced = git.misplaced(FOLDER, cwd)
    if misplaced and not folder.exists():
        steps = [["git", "worktree", "move", str(misplaced), str(folder)]]
        if not folder.parent.is_dir():
            steps.insert(0, ["mkdir", str(folder.parent)])
        raise HostError(
            f"the issues are in {misplaced}, in the git folder, not in {folder}: "
            f"bring them back with `{' && '.join(map(shlex.join, steps))}`"
        )
    return folder


class Files:
    """The issues in the files of `folder`, `.pacenotes/issues/` of the main
    checkout, for the command run in `checkout`, a worktree of it (by default, the
    main checkout)."""

    name = "Files"
    comment_limit = 1 << 30
    lacks = frozenset({DISCUSSIONS, CHECKS, ORGANIZATIONS})
    words = Words("change request", "change request", "#")
    layout = FILES_LAYOUT
    fork = ""

    def may_label(self) -> bool:
        return True

    def may_merge(self, number: int) -> bool:
        return True

    def __init__(self, folder: Path, checkout: Path | None = None) -> None:
        self.folder = folder
        self._published_to: str | tuple[int, int] = ""
        self._checked_tips: dict[int, tuple[str, str]] = {}
        self.checkout = checkout or folder.parent.parent

    @classmethod
    def at(cls, cwd: Path) -> Files:
        try:
            return cls(folder_of(cwd), cwd)
        except git.GitError as error:
            raise HostError(
                f"the issues in files need the main checkout: {error}"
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
                    f"{found[number]} and {path} are both #{number}: "
                    f"renumber one of them"
                )
            found[number] = path
        return found

    def _front(self, path: Path) -> tuple[dict[str, Any], str]:
        """A file's front matter, a mapping, and the text after it."""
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
        return data, front[2]

    def _read(self, path: Path) -> _Stored:
        data, body = self._front(path)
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
            body,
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

    def _issue(
        self,
        stored: _Stored,
        others: dict[int, str],
        changes: dict[int, _Change] | None = None,
    ) -> Issue:
        known = self._definitions()
        changes = self._changes() if changes is None else changes
        closing = tuple(c.number for c in changes.values() if stored.number in c.closes)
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
            closed_by=closing,
            blockers=tuple(stored.waits_on),
        )

    def _states(self, numbers: Sequence[int]) -> dict[int, str]:
        paths = self._paths()
        return {n: self._read(paths[n]).state for n in numbers if n in paths}

    def issue(self, number: int, *, comments: bool = False) -> Issue:
        stored = self._one(number)
        return self._issue(stored, self._states(stored.waits_on))

    def issues(
        self, *, closed: bool = False, words: str = "", limit: int | None = 500
    ) -> list[Issue]:
        stored = self._all()
        states = {n: s.state for n, s in stored.items()}
        changes = self._changes()
        wanted = words.lower().split()
        found = [
            self._issue(s, states, changes)
            for n, s in sorted(stored.items(), reverse=True)
            if (closed or s.state == OPEN)
            and all(w in f"{s.title}\n{s.body}".lower() for w in wanted)
        ]
        return found if limit is None else found[:limit]

    # writing

    @contextlib.contextmanager
    def _locked(self, name: str = LOCK) -> Iterator[None]:
        """Locks in the Git directory shared by all worktrees."""
        try:
            common = git.run(
                ["rev-parse", "--path-format=absolute", "--git-common-dir"],
                self.checkout,
            ).strip()
        except git.GitError as error:
            raise HostError(f"the issues cannot be locked: {error}") from None
        with open(Path(common) / name, "a+b") as handle:
            if sys.platform == "win32":
                import msvcrt

                handle.seek(0)
                # LK_LOCK waits for only ten seconds. A push can take longer.
                while True:
                    try:
                        msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
                        break
                    except OSError as error:
                        if error.errno not in (errno.EACCES, errno.EDEADLK):
                            raise HostError(
                                f"{name} cannot be locked: {error}"
                            ) from None
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            self._check_worktree(Path(common))
            yield

    def _check_worktree(self, common: Path) -> None:
        try:
            expected = git.main_checkout(self.checkout).resolve() / FOLDER
            folder = self.folder
            top = git.run(["rev-parse", "--show-toplevel"], folder).strip()
            shared = git.run(
                ["rev-parse", "--path-format=absolute", "--git-common-dir"], folder
            ).strip()
            # A copy still points to the original worktree's index. Git stores
            # the reverse link relative to the admin directory or as an absolute path.
            admin = Path(git.run(["rev-parse", "--absolute-git-dir"], folder).strip())
            registered = (admin / "gitdir").read_text(encoding="utf-8").rstrip("\n")
            if (
                (admin / registered).resolve() == expected / ".git"
                and folder.resolve() == expected
                and Path(top).resolve() == folder.resolve()
                and Path(shared).resolve() == common.resolve()
                and git.run(["symbolic-ref", "-q", "HEAD"], folder).strip()
                == f"refs/heads/{BRANCH}"
            ):
                return
        except (git.GitError, OSError, RuntimeError):
            pass
        raise HostError(
            f"{self.folder} is not the worktree of {BRANCH} in this repository. "
            "Preserve any changes, restore the expected worktree or move the "
            "conflicting folder aside and run `pacenotes setup --files --apply`"
        )

    def _write(self, path: Path, data: bytes) -> None:
        handle, aside = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
        try:
            with os.fdopen(handle, "wb") as out:
                out.write(data)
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

    def _commit(self, texts: Mapping[Path, str | None], message: str) -> None:
        """Writes each path's text, deleting the paths given None, and commits them
        as one change: when the writing or the commit fails, each path gets back what
        it held, and what was staged of them is unstaged."""
        try:
            held = {path: _held(path) for path in texts}
            head = git.head(self.folder)
        except (OSError, git.GitError) as error:
            raise HostError(f"the issues cannot be read: {error}") from None
        try:
            for path, text in texts.items():
                if text is None:
                    path.unlink(missing_ok=True)
                else:
                    self._write(path, text.encode("utf-8"))
            git.commit(self.folder, list(texts), message, hooks=False)
        except BaseException as error:
            if _moved(self.folder, head):
                raise
            left = self._put_back(held)
            if not isinstance(error, (git.GitError, OSError)):
                raise
            if left:
                named = ", ".join(p.relative_to(self.folder).as_posix() for p in left)
                raise HostError(
                    f"the change is written but not committed in {self.folder}, and "
                    f"{named} cannot be put back as they were: {error}"
                ) from None
            raise HostError(
                f"the change cannot be committed in {self.folder}, so nothing is "
                f"changed; run the command again once git can commit there: {error}"
            ) from None

    def _put_back(self, held: Mapping[Path, bytes | None]) -> list[Path]:
        """Gives each path what it held, then unstages them when git can: the paths
        that could not be put back."""
        left = []
        for path, data in held.items():
            try:
                if data is None:
                    path.unlink(missing_ok=True)
                else:
                    self._write(path, data)
            except OSError:
                left.append(path)
        with contextlib.suppress(git.GitError):
            names = [path.relative_to(self.folder).as_posix() for path in held]
            git.run(["reset", "--quiet", "--", *names], self.folder, hooks=False)
        return left

    def _save(self, changed: Sequence[_Stored], message: str) -> None:
        for stored in changed:
            stored.updated = _now()
        self._commit({s.path: self._text(s) for s in changed}, message)

    def _change(self, number: int, message: str, change: Any) -> None:
        with self._locked():
            stored = self._one(number)
            change(stored)
            self._save([stored], _issue_subject(number, message))

    def _highest(self) -> int:
        """The highest number given, a deleted issue's included: in the folder, or in
        any commit of the issues' branch."""
        try:
            named = git.run(
                [
                    "log",
                    "--no-show-signature",
                    "--format=",
                    "--name-only",
                    "-z",
                    f"refs/heads/{BRANCH}",
                    "--",
                ],
                self.folder,
            )
        except git.GitError as error:
            raise HostError(f"cannot read the history of {BRANCH}: {error}") from None
        given = [n for name in named.split("\0") if (n := _given(name))]
        numbers = [*self._paths(), *self._change_paths(), *given]
        return max(numbers, default=0)

    def open_issue(self, title: str, body: str, labels: Sequence[str]) -> Issue:
        with self._locked():
            number = self._highest() + 1
            words = _words(title)
            path = self.folder / (f"{number}-{words}.md" if words else f"{number}.md")
            now = _now()
            stored = _Stored(path, number, title, OPEN, list(labels), [], now, now)
            stored.body = body
            self._commit(
                {path: self._text(stored)}, _issue_subject(number, f"opened, {title}")
            )
        return self._issue(stored, {}, {})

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

    def templates(self) -> tuple[InheritedTemplate, ...]:
        raise HostError(f"{self.name} has no {ORGANIZATIONS}")

    def propose_templates(
        self, files: Mapping[str, str], message: str, title: str, body: str
    ) -> str:
        raise HostError(f"{self.name} has no {ORGANIZATIONS}")

    def labels(self) -> list[Label]:
        return list(self._definitions().values())

    def own_labels(self) -> list[Label]:
        return self.labels()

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
        self._commit(texts, message)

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

    def file(self, path: str, branch: str) -> str | None:
        """Read on the local branch, which the merge fast-forwards."""
        root = self._root()
        try:
            commit = git.resolve(f"refs/heads/{branch}", root)
            if not git.run(["ls-tree", commit, "--", path], root).strip():
                return None
            return git.run(["show", f"{commit}:{path}"], root)
        except git.GitError as error:
            raise HostError(str(error)) from None

    def settings(self) -> Settings:
        root = self._root()
        try:
            remote = git.run(
                ["symbolic-ref", "--short", "refs/remotes/origin/HEAD"], root
            )
            default = remote.strip().removeprefix("origin/")
        except git.GitError:
            default = config.of_repository(self.checkout).get("base_branch")
        guessed = not default
        if guessed:
            try:
                default = git.default_branch(root)
            except git.GitError as error:
                raise HostError(f"the default branch cannot be told: {error}") from None
        return Settings(
            default,
            METHODS,
            frozenset({"squash", "merge"}),
            closing_in_commit=False,
            guessed=guessed,
        )

    def links(self, issue_url: str | None = None) -> FilesAddresses:
        return FilesAddresses()

    # change requests

    def _change_paths(self) -> dict[int, Path]:
        folder = self.folder / CHANGES
        if not folder.is_dir():
            return {}
        found = {}
        for each in sorted(folder.iterdir()):
            if not each.name.isdigit() or not (each / CHANGE).is_file():
                raise HostError(f"{each} is not a folder `<number>/` with its {CHANGE}")
            found[int(each.name)] = each / CHANGE
        return found

    def _changes(self) -> dict[int, _Change]:
        return {n: self._read_change(path) for n, path in self._change_paths().items()}

    def _read_change(self, path: Path) -> _Change:
        data, body = self._front(path)
        number = data.get("number")
        if number != int(path.parent.name):
            raise HostError(f"{path}: its front matter says number {number!r}")
        found = data.get("closes") or []
        if (
            not isinstance(data.get("branch"), str)
            or not isinstance(data.get("base"), str)
            or data.get("state", OPEN) not in CHANGE_STATES
            or not isinstance(found, list)
            or not all(type(n) is int for n in found)
        ):
            raise HostError(
                f"{path}: its front matter needs a `branch`, a `base`, a `state` open, "
                f"closed or merged, and `closes` issue numbers"
            )
        return _Change(
            path,
            number,
            str(data.get("title") or ""),
            data["branch"],
            data["base"],
            data.get("state", OPEN),
            bool(data.get("draft")),
            self._closing(body) if data.get("state", OPEN) == OPEN else list(found),
            str(data.get("created") or ""),
            str(data.get("updated") or ""),
            str(data.get("merged_at") or ""),
            body,
        )

    def _change_text(self, change: _Change) -> str:
        data: dict[str, Any] = {
            "number": change.number,
            "title": change.title,
            "branch": change.branch,
            "base": change.base,
            "state": change.state,
            "draft": change.draft,
            "closes": change.closes,
            "created": change.created,
            "updated": change.updated,
        }
        if change.state == MERGED:
            data["merged_at"] = change.merged_at
        out = StringIO()
        _ordered().dump(data, out)
        return f"---\n{out.getvalue()}---\n{change.body}"

    def _one_change(self, number: int) -> _Change:
        path = self._change_paths().get(number)
        if path is None:
            raise HostError(f"no {self.words.of(number)} in {self.folder / CHANGES}")
        return self._read_change(path)

    def _user(self) -> str:
        """Who writes, as git names the author of a commit."""
        try:
            ident = git.run(["var", "GIT_AUTHOR_IDENT"], self._root())
        except git.GitError:
            return "pacenotes"
        return ident.split(" <", 1)[0].strip() or "pacenotes"

    def _comments(self, number: int) -> tuple[Comment, ...]:
        folder = self.folder / CHANGES / str(number)
        if not folder.is_dir():
            return ()
        user, found = self._user(), []
        kept = (p for p in folder.glob("*.md") if p.stem.isdigit())
        for path in sorted(kept, key=lambda p: int(p.stem)):
            data, body = self._front(path)
            author = str(data.get("author") or "")
            found.append(
                Comment(
                    author,
                    str(data.get("created") or ""),
                    body,
                    self._address(path),
                    author == user,
                )
            )
        return tuple(found)

    def _address(self, path: Path) -> str:
        return path.relative_to(self._root()).as_posix()

    def _request(self, change: _Change) -> ChangeRequest:
        return ChangeRequest(
            number=change.number,
            url=self._address(change.path.parent),
            state=change.state,
            draft=change.draft,
            merged_at=change.merged_at,
            base=change.base,
            head=change.branch,
            body=change.body,
            closes=tuple(change.closes),
            comments=self._comments(change.number),
        )

    def _closing(self, body: str) -> list[int]:
        issues = self._paths()
        return [n for n in closing_numbers(body) if n in issues and closes(body, n)]

    def _save_change(
        self, change: _Change, message: str, others: Sequence[_Stored] = ()
    ) -> None:
        """Writes the change request and the issues given, then commits them."""
        now = _now()
        change.updated = now
        texts = {change.path: self._change_text(change)}
        for stored in others:
            stored.updated = now
            texts[stored.path] = self._text(stored)
        self._commit(texts, _change_subject(change.number, message))

    def change_requests(
        self, branch: str, *, closed: bool = False
    ) -> list[ChangeRequest]:
        return [
            self._request(c)
            for c in self._changes().values()
            if c.branch == branch and (closed or c.state == OPEN)
        ]

    def source_url(self, request: ChangeRequest, *, ssh: bool = False) -> str:
        return ""

    def change_request(self, number: int) -> ChangeRequest:
        return self._request(self._one_change(number))

    def merged_into(
        self, base: str, since: str, *, split: str | None = None
    ) -> list[ChangeRequest]:
        return [
            self._request(c)
            for c in self._changes().values()
            if c.base == base and c.state == MERGED and c.merged_at[:10] >= since
        ]

    def state(self, number: int) -> str:
        return self._one_change(number).state

    def open_change_request(
        self, base: str, head: str, title: str, body: str
    ) -> ChangeRequest:
        with self._locked():
            number = self._highest() + 1
            ends = self._closing(body)
            folder = self.folder / CHANGES / str(number)
            path = folder / CHANGE
            now = _now()
            change = _Change(
                path,
                number,
                title,
                head,
                base,
                OPEN,
                True,
                ends,
                now,
                now,
                body=body,
            )
            folder.mkdir(parents=True)
            try:
                self._save_change(change, f"opened, {head}")
            except BaseException:
                if not path.exists():
                    shutil.rmtree(folder, ignore_errors=True)
                raise
        return self._request(change)

    def edit_change_request(
        self, number: int, *, title: str | None = None, body: str | None = None
    ) -> None:
        if title is None and body is None:
            return
        with self._locked():
            change = self._one_change(number)
            if title is not None:
                change.title = title
            if body is not None:
                change.body = body
                change.closes = self._closing(body)
            told = " and ".join(
                ["title"] * (title is not None) + ["body"] * (body is not None)
            )
            self._save_change(change, told)

    def mark_ready(self, number: int) -> None:
        with self._locked():
            change = self._one_change(number)
            if change.draft:
                change.draft = False
                self._save_change(change, "ready")

    def _head(self, change: _Change) -> str:
        root = self._root()
        local = f"refs/heads/{change.branch}"
        lookup = ["show-ref", "--verify", "--hash"]
        with contextlib.suppress(git.GitError):
            return git.run([*lookup, local], root).strip()
        if not git.has_remote(root):
            raise HostError(f"no branch {change.branch} here nor on origin")
        remote = f"refs/remotes/origin/{change.branch}"
        try:
            git.fetch(f"+{local}:{remote}", root)
            return git.run([*lookup, remote], root).strip()
        except git.GitError as error:
            raise HostError(
                f"cannot fetch source branch {change.branch}: {error}"
            ) from None

    def _checked_head(self, change: _Change) -> str:
        head = self._head(change)
        checked = self._checked_tips.get(change.number)
        if checked and checked[1] != head:
            raise HostError(
                "source branch changed since the behind check, run merge again"
            )
        return head

    def behind(self, number: int) -> int:
        self._checked_tips.pop(number, None)
        change = self._one_change(number)
        root = self._root()
        try:
            base = (
                git.upstream(change.base, root)
                if git.has_remote(root)
                else git.resolve(f"refs/heads/{change.base}", root)
            )
            head = self._head(change)
            self._checked_tips[number] = base, head
            if _holds(root, base, head, number):
                return 0
            counted = git.run(["rev-list", "--count", f"{head}..{base}"], root)
        except git.GitError as error:
            raise HostError(f"how far behind cannot be told: {error}") from None
        return int(counted.strip())

    def _subjects(self, change: _Change, head: str) -> list[str]:
        """The subjects of the branch's own commits, the oldest first."""
        root = self._root()
        try:
            base = git.upstream(change.base, root)
            listed = git.run(
                [
                    "log",
                    "--no-show-signature",
                    "--reverse",
                    "--format=%s",
                    f"{base}..{head}",
                ],
                root,
            )
        except git.GitError as error:
            raise HostError(f"the commits of {change.branch}: {error}") from None
        return listed.splitlines()

    def _subject(self, change: _Change, method: str, head: str) -> str:
        """The merge's subject. A squash takes the one the branch's first commit was
        written with, which the repository's commit hooks already passed. Neither says
        `#N`: the remote's host would read it as one of its own."""
        if method == "squash":
            first = next(
                iter(self._subjects(change, head)), change.title or change.branch
            )
            return f"{first} {_squashed(change.number)}"
        return f"Merge branch '{change.branch}'"

    def merge_message(self, number: int, method: str) -> str:
        change = self._one_change(number)
        if method == "rebase":
            return ""
        head = self._checked_head(change)
        if method == "merge":
            return f"{self._subject(change, method, head)}\n\n{change.title}\n"
        listed = "".join(f"* {subject}\n" for subject in self._subjects(change, head))
        return f"{self._subject(change, method, head)}\n\n{listed}"

    def _open_change(self, number: int) -> _Change:
        change = self._one_change(number)
        if change.state != OPEN:
            raise HostError(f"{self.words.of(number)} is {change.state}")
        return change

    def _ending(
        self, change: _Change, expected_closes: tuple[int, ...] | None
    ) -> list[_Stored]:
        """The open issues the change request's merge closes, its `closes` set from its
        description. Every issue is read: one that cannot be read refuses the merge."""
        issues = self._all()
        if any(n not in issues for n in change.closes) or (
            expected_closes is not None and tuple(change.closes) != expected_closes
        ):
            raise HostError("closing issues changed, run merge again to check them")
        if change.base != self.settings().default_branch:
            return []
        return [issues[n] for n in change.closes if issues[n].state == OPEN]

    def merged_to(self, request: ChangeRequest, address: str) -> bool:
        return bool(self._published_to) and self._published_to == _destination(
            address, self.checkout
        )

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
        """Reads all the record needs, has git merge, then the base pushed, and only
        then records the merge: a merge stopped half way is finished by running it
        again, as the base holding the merge already is told by `_holds`."""
        if "GIT_INDEX_FILE" in os.environ:
            raise HostError("unset GIT_INDEX_FILE before merging across worktrees")
        # Keep issue writes available during Git operations, including hooks.
        with self._locked(MERGE_LOCK):
            if method not in METHODS:
                raise HostError(f"no merge method {method!r}")
            with self._locked():
                change = self._open_change(number)
                self._ending(change, expected_closes)
                expected_closes = tuple(change.closes)
            head = self._checked_head(change)
            subject = self._subject(change, method, head)
            branch = change.branch
            checked = self._checked_tips.get(number)
            pushed, merged, self._published_to = _merged_by_git(
                self._root(),
                change.base,
                head,
                method,
                subject,
                message or "",
                number,
                checked[0] if checked else None,
            )
            if pushed:
                raise HostError(
                    f"origin refused the push of {change.base} ({pushed}): "
                    f"{change.base} is left as it was and nothing is recorded; "
                    "the same `merge` run again once origin accepts it merges, "
                    "pushes, then records it"
                )
            try:
                with self._locked():
                    change = self._open_change(number)
                    closed = self._ending(change, expected_closes)
                    change.state, change.merged_at = MERGED, _now()
                    for stored in closed:
                        stored.state, stored.closed = CLOSED, change.merged_at
                    self._save_change(change, f"merged ({method})", closed)
            except HostError as error:
                raise HostError(
                    f"{change.base} holds the merge, pushed when there is an origin, "
                    f"but {self.words.of(number)} is not recorded merged: {error}. "
                    "The same `merge` run again records it, without merging again"
                ) from None
            return (branch, head) if merged else None

    def comment(self, number: int, body: str) -> str:
        if number not in self._change_paths():
            raise HostError(f"{self.name} has no {DISCUSSIONS}")
        with self._locked():
            folder = self.folder / CHANGES / str(number)
            folder.mkdir(exist_ok=True)
            taken = [int(p.stem) for p in folder.glob("*.md") if p.stem.isdigit()]
            path = folder / f"{max(taken, default=0) + 1}.md"
            text = self._comment_text(self._user(), _now(), body)
            self._commit({path: text}, _change_subject(number, "comment"))
        return self._address(path)

    def _comment_text(self, author: str, created: str, body: str) -> str:
        out = StringIO()
        _ordered().dump({"author": author, "created": created}, out)
        return f"---\n{out.getvalue()}---\n{body}"

    def _commented(self, comment: Comment) -> tuple[Path, int]:
        path = self._root() / comment.url
        number = path.parent.name
        named = path.stem.isdigit() and path.suffix == ".md"
        if path.parent.parent != self.folder / CHANGES or not (
            number.isdigit() and named
        ):
            raise HostError(f"no comment at {comment.url}")
        return path, int(number)

    def edit_comment(self, comment: Comment, body: str) -> None:
        path, number = self._commented(comment)
        with self._locked():
            data, _ = self._front(path)
            author = str(data.get("author") or "")
            text = self._comment_text(author, str(data.get("created") or ""), body)
            self._commit({path: text}, _change_subject(number, "comment edited"))

    def delete_comment(self, comment: Comment) -> None:
        path, number = self._commented(comment)
        with self._locked():
            self._commit({path: None}, _change_subject(number, "comment deleted"))

    def checks(self, number: int) -> list[Check] | None:
        return []


def create(root: Path) -> list[str]:
    """Makes the issues' worktree of the repository whose checkout is `root` and keeps
    it out of git: what was done, nothing when it was there."""
    return make(root) + keep_out(root)


def make(root: Path) -> list[str]:
    """Makes the issues' worktree of the repository whose checkout is `root`: what was
    done, nothing when it was there."""
    folder = folder_of(root)
    main = folder.parent.parent
    try:
        git.check_local_folder(main, folder.parent)
    except OSError as error:
        raise HostError(f"{folder} cannot be made: {error}") from None
    if folder.exists() or folder.is_symlink():
        with Files(folder, root)._locked():
            return []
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
    return [f"{FOLDER.as_posix()}/: a worktree of {BRANCH}"]


def keep_out(root: Path) -> list[str]:
    """Leaves the issues' worktree out of git by the main checkout's `.gitignore`, else
    by the repository's `info/exclude`, never a tracked file: what was done."""
    main = folder_of(root).parent.parent
    if git.ignores(main / ".gitignore", IGNORED):
        return []
    exclude = git.exclude_file(main)
    if git.ignore(exclude, IGNORED):
        return [f"{exclude}: {IGNORED}, for the main checkout"]
    return []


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


def _given(name: str) -> int:
    """The number a file of the issues' branch was given: an issue's, a change
    request's; 0 for any other file."""
    parts = Path(name).parts
    if len(parts) == 1 and (found := NAMED.fullmatch(parts[0])):
        return int(found[1])
    if len(parts) == 3 and (parts[0], parts[2]) == (CHANGES, CHANGE):
        return int(parts[1]) if parts[1].isdigit() else 0
    return 0


def _checkout_of(root: Path, branch: str) -> Path | None:
    """The worktree that has the branch checked out, if one has."""
    for entry in git.worktrees(root):
        if f"branch refs/heads/{branch}" in entry:
            return Path(entry[0].removeprefix("worktree "))
    return None


def _issue_subject(number: int, told: str) -> str:
    """The subject of an issue's commit on the issues' branch. It never says `#N`, as
    printed: once that branch is pushed, the remote's host would read it as one of its
    own."""
    return f"issue {number}: {told}"


def _change_subject(number: int, told: str) -> str:
    """The subject of a change request's commit on the issues' branch, without `#N`
    for the same reason."""
    return f"change request {number}: {told}"


def _held(path: Path) -> bytes | None:
    """What the file at `path` holds, None when there is none."""
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _moved(folder: Path, head: str) -> bool:
    """Whether the issues' branch is no longer at `head`: a commit landed."""
    try:
        return git.head(folder) != head
    except git.GitError:
        return False


def _squashed(number: int) -> str:
    """The end of the subject a squash of the change request is committed with."""
    return f"(change request {number})"


def _holds(root: Path, base: str, head: str, number: int) -> bool:
    """Whether `base` holds change request `number`'s merge already, whatever the
    method: `head` is one of its commits, or a squash of it is, by its subject, and
    `head` has the files of that squash, or of the base it was brought up to date
    with since, or gives them once merged into the commit the squash was made on.
    Whatever the base changed after it does not count."""
    if _contains(root, base, head):
        return True
    squash = _squash(root, base, number)
    if squash is None:
        return False
    try:
        taken = git.run(["merge-base", base, head], root).strip()
        files = {_tree(root, squash)}
        if _contains(root, taken, squash):
            files.add(_tree(root, taken))
        if _tree(root, head) in files:
            return True
        made = git.run(["merge-tree", "--write-tree", f"{squash}^", head], root)
        return made.strip() == _tree(root, squash)
    except git.GitError:
        return False


def _contains(root: Path, base: str, head: str) -> bool:
    try:
        git.run(["merge-base", "--is-ancestor", head, base], root)
    except git.GitError:
        return False
    return True


def _squash(root: Path, base: str, number: int) -> str | None:
    """The latest first-parent commit of `base` with the subject of a squash of
    change request `number`, looked for in the whole history, as the base merged into
    the branch since moves where the two parted past it."""
    try:
        found = git.run(
            [
                "log",
                "--no-show-signature",
                "--first-parent",
                "--fixed-strings",
                f"--grep={_squashed(number)}",
                "--format=%H %s",
                base,
            ],
            root,
        )
    except git.GitError:
        return None
    for line in found.splitlines():
        sha, _, subject = line.partition(" ")
        if subject.endswith(_squashed(number)):
            return sha
    return None


def _tree(root: Path, commit: str) -> str:
    return git.run(["rev-parse", f"{commit}^{{tree}}"], root).strip()


def _check_offline_merge(
    there: Path, base: str, before: str, head: str, method: str
) -> None:
    """Check incoming paths without touching the user's index or merge state.
    Only the real merge runs hooks, in the checkout that owns the base."""
    for marker in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD"):
        path = git.run(["rev-parse", "--git-path", marker], there).removesuffix("\n")
        if (there / path).exists():
            raise HostError(f"{marker} exists in {there}, finish that operation first")

    # GIT_CONFIG redirects only git config. Read the settings that git merge
    # sees and let Git normalize boolean values, including an explicit empty.
    env = os.environ.copy()
    env.pop("GIT_CONFIG", None)

    def setting(key: str, *, boolean: bool = False) -> str:
        flags = ["--type=bool", "--default", "false"] if boolean else ["--default", ""]
        return git.run(["config", *flags, "--get", key], there, env=env).removesuffix(
            "\n"
        )

    options = setting(f"branch.{base}.mergeOptions")
    strategy = setting("pull.twohead")
    result = head
    if options or strategy or not git.holds(head, before, there):
        # A detached worktree does not read includeIf.onbranch for the
        # base. Keep its path-selection settings and identity: even with
        # --no-commit Git may require a configured committer.
        policy = setting("user.useConfigOnly", boolean=True)
        settings = ["-c", f"user.useConfigOnly={policy}"]
        for key in (
            "pull.twohead",
            "merge.directoryRenames",
            "merge.renames",
            "merge.renameLimit",
            "diff.renames",
            "diff.renameLimit",
            "user.name",
            "user.email",
            "committer.name",
            "committer.email",
        ):
            if value := setting(key):
                settings.extend(["-c", f"{key}={value}"])
        # A strategy such as ours or a directory rename can change the
        # resulting paths. Let Git parse its own merge options via an alias.
        merge = (
            ["-c", f"alias.pacenotes-preview=merge {options}", "pacenotes-preview"]
            if options
            else ["merge"]
        )
        flag = {"merge": "--no-ff", "squash": "--squash", "rebase": "--ff-only"}[method]
        with tempfile.TemporaryDirectory(prefix="pacenotes-preview-") as directory:
            preview = Path(directory)
            try:
                git.run(
                    ["worktree", "add", "--quiet", "--detach", directory, before],
                    there,
                    hooks=False,
                )
                git.run(
                    [*settings, *merge, flag, "--quiet", "--no-commit", head],
                    preview,
                    hooks=False,
                )
                result = git.run(["write-tree"], preview, hooks=False).strip()
            except git.GitError as error:
                if _outdated(preview, before, head, method):
                    raise OutdatedBranch(
                        f"{head} cannot be merged into {base}: {error}"
                    ) from None
                raise
            finally:
                with contextlib.suppress(git.GitError):
                    git.run(
                        ["worktree", "remove", "--force", directory], there, hooks=False
                    )
    git.check_publication(there, base, before, result)


def _outdated(there: Path, start: str, head: str, method: str) -> bool:
    """Whether git could not merge `head` onto `start` in `there` because `head` has to
    be brought up to date with it."""
    asked = (
        ["rev-list", "--max-count=1", f"{head}..{start}"]
        if method == "rebase"
        else ["ls-files", "--unmerged"]
    )
    try:
        return bool(git.run(asked, there).strip())
    except git.GitError:
        return False


def _merge_by(
    method: str,
    head: str,
    message: Sequence[str],
    there: Path,
    start: str,
    local_base: str | None,
) -> None:
    """Merges `head` into the base checked out at `there`; a squash that stages
    nothing, the base holding all the branch brings, commits nothing."""
    # A checkout hook can generate ignored files in the temporary candidate.
    # Only the actual checkout needs protection from overwrites.
    merge = ["merge"] if local_base is None else ["merge", "--no-overwrite-ignore"]
    # A failed check must never trigger reset --merge in another writer's checkout.
    try:
        if (local_base and git.branch(there) != local_base) or git.head(there) != start:
            raise HostError("checkout changed before the merge, run merge again")
    except git.GitError as error:
        raise HostError(f"cannot confirm the merge checkout: {error}") from None
    if method == "rebase":
        git.run([*merge, "--ff-only", "--quiet", head], there)
    elif method == "squash":
        git.run([*merge, "--squash", "--quiet", head], there)
        try:
            git.run(["diff", "--cached", "--quiet"], there)
        except git.GitError:
            git.run(["commit", "--quiet", *message], there)
    else:
        git.run([*merge, "--no-ff", "--commit", "--quiet", *message, head], there)
    if method != "squash" and not git.holds(git.head(there), head, there):
        raise git.GitError(f"the resulting commit does not contain {head}")


def _destination(address: str, root: Path) -> str | tuple[int, int]:
    if not git.local_address(address):
        return address if re.match(r"^[^/]+:", address) else ""
    directory = git.local_repository(address, root)
    if directory is not None:
        try:
            info = directory.stat()
            return info.st_dev, info.st_ino
        except OSError:
            pass
    return ""


def _merged_by_git(
    root: Path,
    base: str,
    head: str,
    method: str,
    subject: str,
    body: str,
    number: int,
    checked_base: str | None = None,
) -> tuple[str, bool, str | tuple[int, int]]:
    """With a remote, merge in isolation so a failed push needs no rollback.
    Publish first, then fast-forward the user's checkout to the exact commit.
    Return a push refusal if any and whether this call merged the head,
    and the push destination seen by the worktree that published it."""
    there = _checkout_of(root, base)
    made = None
    candidate = None
    target = None
    try:
        if git.has_remote(root):
            # An implicit fetch may leave the tracking ref stale in a
            # single-branch clone. Pin the exact tip used for both operations.
            remote = f"refs/remotes/origin/{base}"
            git.fetch(f"+refs/heads/{base}:{remote}", root)
            target = git.resolve(remote, root)
        if there is None:
            made = Path(tempfile.mkdtemp(prefix="pacenotes-merge-"))
            git.run(["worktree", "add", "--quiet", str(made), base], root)
            there = made
        if git.dirty(there):
            raise HostError(
                f"{there}, where {base} is checked out, has changes not committed"
            )
        message = ["-m", subject, *(["-m", body] if body.strip() else [])]
        before = git.resolve(f"refs/heads/{base}", there)
        if git.branch(there) != base:
            raise HostError(f"{base} is no longer checked out at {there}")
        start = target or before
        if checked_base is not None and start != checked_base:
            raise HostError(
                "base branch changed since the behind check, run merge again"
            )
        if target is not None:
            if not git.holds(target, before, root):
                raise HostError(
                    f"cannot confirm that origin/{base} contains the local base. "
                    f"Save any unpublished commits and reconcile {base} with "
                    f"origin/{base} before retrying"
                )
            candidate = Path(tempfile.mkdtemp(prefix="pacenotes-candidate-"))
            git.run(
                ["worktree", "add", "--quiet", "--detach", str(candidate), target], root
            )
        elif _holds(there, before, head, number):
            return "", False, ""
        else:
            try:
                _check_offline_merge(there, base, before, head, method)
            except git.GitError as error:
                raise HostError(
                    f"{head} cannot be merged into {base}: {error}"
                ) from None
        working = candidate or there
        try:
            # A squash can succeed without creating a commit. Neither that
            # nor catching up with origin authorizes deleting a source branch.
            if candidate and _holds(working, start, head, number):
                # A checkout hook may have moved HEAD. A retry can only
                # publish the fetched commit and never owns source cleanup.
                if git.head(candidate) != start:
                    raise HostError(
                        "checkout changed before the merge, run merge again"
                    )
                attempted = start
            else:
                _merge_by(
                    method, head, message, working, start, None if candidate else base
                )
                attempted = git.head(working)
            merged = attempted != start
        except git.GitError as error:
            outdated = _outdated(working, start, head, method)
            if not candidate:
                with contextlib.suppress(git.GitError):
                    git.run(["reset", "--merge"], there)
            refused_as = OutdatedBranch if outdated else HostError
            raise refused_as(f"{head} cannot be merged into {base}: {error}") from None
        if not candidate:
            return "", merged, ""
        git.check_publication(there, base, before, attempted)
        address = git.origin_destination(candidate)
        destination = _destination(address, candidate)
        refused = ""
        try:
            git.run(
                ["push", "--quiet", "origin", f"{attempted}:refs/heads/{base}"],
                candidate,
            )
        except git.GitError as error:
            refused = str(error)
        try:
            if git.branch(there) != base or git.head(there) != before:
                raise git.GitError("branch or commit changed")
            if refused:
                return refused, False, ""
            # Git resolves the remote when pushing. A replacement during
            # publication makes the earlier identity unsafe for cleanup.
            if destination and destination != _destination(
                git.origin_destination(candidate), candidate
            ):
                destination = ""
            if destination:
                # If a replacement was present only during the push, the
                # original destination may still have the same identity.
                try:
                    ref = f"refs/heads/{base}"
                    if (
                        git.run(
                            ["ls-remote", "--refs", "origin", ref], candidate
                        ).strip()
                        != f"{attempted}\t{ref}"
                    ):
                        destination = ""
                except git.GitError:
                    destination = ""
            git.publish(there, base, before, attempted, candidate)
        except git.GitError as error:
            outcome = (
                f"origin refused the push of {base} ({refused})"
                if refused
                else f"{base} was pushed"
            )
            raise HostError(
                f"{outcome}, but the checkout changed during the push or cannot "
                f"be updated: {error}. Inspect it before retrying. Nothing was recorded"
            ) from None
        return "", merged, destination
    except git.GitError as error:
        raise HostError(f"{base} cannot be checked out to merge: {error}") from None
    finally:
        for temporary in (candidate, made):
            if temporary is not None:
                with contextlib.suppress(git.GitError):
                    git.run(["worktree", "remove", "--force", str(temporary)], root)
                with contextlib.suppress(OSError):
                    temporary.rmdir()


def _has(root: Path, ref: str) -> bool:
    try:
        git.run(["show-ref", "--verify", "--quiet", ref], root)
    except git.GitError:
        return False
    return True
