"""What pacenotes keeps in git for a project, the issues in files or a fork's notes, on
one branch, `pacenotes`, with no history in common with the code, checked out as a
worktree at `.pacenotes/store/` of the main checkout: every worktree of the repository
reads and writes that one copy, and each change is one commit there, made under a lock.

`store.yaml`, written with the first commit, says which of the two the branch holds: one
that holds the other, or that lacks it, is refused and left as it is."""

from __future__ import annotations

import contextlib
import errno
import os
import re
import shlex
import sys
import tempfile
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

from pacenotes import git
from pacenotes.host import HostError

BRANCH = "pacenotes"
HERE = f"refs/heads/{BRANCH}"
TRACKED = f"refs/remotes/origin/{BRANCH}"
DROPPED = "refs/pacenotes/dropped"
"""Where the last fetch of a branch that origin has no more is set aside, each named by
its short commit: nothing reads, fetches nor pushes them."""
PLACE = Path(".pacenotes") / "store"
IGNORED = f"/{PLACE.as_posix()}/"
LOCK = f"{BRANCH}.lock"
MARK = "store.yaml"
MARKED = re.compile(r"^holds: *(\w+)\s*$", re.M)
OF_ISSUES, OF_NOTES = "issues", "notes"
HELD = {
    OF_ISSUES: "the issues in files",
    OF_NOTES: "a fork's notes and configuration",
}
ISSUES = "issues"
"""The folder of the issues' files, whichever the branch holds."""
SAME_START = {
    f"GIT_{who}_{what}": value
    for who in ("AUTHOR", "COMMITTER")
    for what, value in (
        ("NAME", "pacenotes"),
        ("EMAIL", "pacenotes@localhost"),
        ("DATE", "1700000000 +0000"),
    )
}
"""Who the first commit is by, and when: the same on every clone, so that two started
apart have a history in common to be merged by."""
FRONT = re.compile(r"\A---\n(.*?)\n---\n?(.*)\Z", re.S)


def reader() -> YAML:
    yaml = YAML(typ="safe", pure=True)
    yaml.default_flow_style = False
    yaml.allow_unicode = True
    yaml.width = 4096
    return yaml


def writer() -> YAML:
    """A writer that keeps the keys in the order given: the number and the title
    first, for whoever reads the file."""
    yaml = YAML()
    yaml.default_flow_style = False
    yaml.allow_unicode = True
    yaml.width = 4096
    return yaml


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def folder_of(cwd: Path, what: str) -> Path:
    """Where `what` is kept, from any worktree of the repository. Refuses while it is
    in its git folder, kept elsewhere, where nobody looks."""
    folder = git.main_checkout(cwd) / PLACE
    misplaced = git.misplaced(PLACE, cwd)
    if misplaced and not folder.exists():
        steps = [["git", "worktree", "move", str(misplaced), str(folder)]]
        if not folder.parent.is_dir():
            steps.insert(0, ["mkdir", str(folder.parent)])
        raise HostError(
            f"{what} are in {misplaced}, in the git folder, not in {folder}: "
            f"bring them back with `{' && '.join(map(shlex.join, steps))}`"
        )
    return folder


class Unlockable(HostError):
    """The lock cannot be opened, as in a Git directory that cannot be written."""


class Store:
    """The files of `folder`, for the command run in `checkout`, a worktree of the
    repository."""

    what: str
    """What the files hold, as a message names it."""
    remade: str
    """How the worktree is made again, as a message says it."""

    def __init__(self, folder: Path, checkout: Path) -> None:
        self.folder = folder
        self.checkout = checkout

    def _front(self, path: Path) -> tuple[dict[str, Any], str]:
        """A file's front matter, a mapping, and the text after it."""
        try:
            text = self._content(path).replace("\r\n", "\n")
            front = FRONT.match(text)
            if not front:
                raise HostError(f"{path} has no front matter between `---` lines")
            data = reader().load(front[1]) or {}
        except HostError:
            raise
        except Exception as error:
            # ruamel raises ValueError, KeyError or RecursionError too, on some text.
            raise HostError(f"{path} cannot be read: {error}") from None
        if not isinstance(data, dict):
            raise HostError(f"{path}: its front matter is not a mapping")
        return data, front[2]

    def _content(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def _common(self) -> Path:
        """The Git directory all worktrees share."""
        asked = ["rev-parse", "--path-format=absolute", "--git-common-dir"]
        try:
            return Path(git.run(asked, self.checkout).strip())
        except git.GitError as error:
            raise HostError(f"{self.what} cannot be locked: {error}") from None

    @contextlib.contextmanager
    def _lock(self, name: str = LOCK) -> Iterator[Path]:
        """Locks in the Git directory shared by all worktrees, which it gives."""
        common = self._common()
        with contextlib.ExitStack() as held:
            try:
                handle = held.enter_context(open(common / name, "a+b"))
            except OSError as error:
                raise Unlockable(f"{self.what} cannot be locked: {error}") from None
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
            yield common

    @contextlib.contextmanager
    def _locked(self, name: str = LOCK) -> Iterator[None]:
        """The lock, held on the worktree the branch is to be in."""
        with self._lock(name) as common:
            self._check_worktree(common)
            yield

    def _check_worktree(self, common: Path) -> None:
        try:
            expected = git.main_checkout(self.checkout).resolve() / PLACE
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
                and git.run(["symbolic-ref", "-q", "HEAD"], folder).strip() == HERE
            ):
                return
        except (git.GitError, OSError, RuntimeError):
            pass
        raise HostError(
            f"{self.folder} is not the worktree of {BRANCH} in this repository. "
            "Preserve any changes, restore the expected worktree or move the "
            f"conflicting folder aside and {self.remade}"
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

    def _commit(self, texts: Mapping[Path, str | None], message: str) -> None:
        """Writes each path's text, deleting the paths given None, and commits them
        as one change, whatever the ignore rules say: when the writing or the commit
        fails, each path gets back what it held, and what was staged of them is
        unstaged."""
        try:
            held = {path: _held(path) for path in texts}
            head = git.head(self.folder)
        except (OSError, git.GitError) as error:
            raise HostError(f"{self.what} cannot be read: {error}") from None
        try:
            for path, text in texts.items():
                if text is None:
                    path.unlink(missing_ok=True)
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    self._write(path, text.encode("utf-8"))
            paths = list(texts)
            git.commit(self.folder, paths, message, hooks=False, ignored=True)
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

    def _user(self) -> str:
        """Who writes, as git names the author of a commit."""
        try:
            ident = git.run(["var", "GIT_AUTHOR_IDENT"], self.folder.parent.parent)
        except git.GitError:
            return "pacenotes"
        return ident.split(" <", 1)[0].strip() or "pacenotes"


def add(main: Path, folder: Path) -> None:
    """Checks the branch out at `folder`."""
    git.run(["worktree", "prune"], main)
    git.run(["worktree", "add", str(folder), BRANCH], main, hooks=False)


def holds(commit: str, root: Path) -> str:
    """What the branch holds at that commit, by its `store.yaml`: '' when it is not one
    pacenotes made."""
    return _holding(git.file_at(commit, MARK, root) or "")


def _holding(text: str) -> str:
    found = MARKED.search(text)
    return found[1] if found and found[1] in HELD else ""


def check(commit: str, wanted: str, where: str, root: Path) -> None:
    """Refuses the branch at that commit when it does not hold what is wanted."""
    found = holds(commit, root)
    if found == wanted:
        return
    said = (
        f"holds {HELD[found]}, not {HELD[wanted]}"
        if found
        else f"is not one pacenotes made, with a {MARK} that says what it holds"
    )
    raise HostError(
        f"the branch {BRANCH} {where} {said}: it is left as it is, rename it"
    )


def tip(listed: str, wanted: str, where: str) -> str:
    """The commit of the branch among those listed, each a commit and a ref, '' when it
    is not there. Refuses one whose name leaves no room for it."""
    found = ""
    for line in listed.splitlines():
        commit, ref = line.split(maxsplit=1)
        name = ref.removeprefix("refs/heads/")
        if name == BRANCH:
            found = commit
        elif name.startswith(f"{BRANCH}/"):
            raise HostError(
                f"the branch {name} {where} leaves no room for {BRANCH}, which keeps "
                f"{HELD[wanted]}: rename it"
            )
    return found


def check_here(main: Path, wanted: str) -> bool:
    """Whether the branch is here, refused when it does not hold what is wanted or when
    another one has its name."""
    listed = ["for-each-ref", "--format=%(objectname) %(refname)", HERE]
    found = tip(git.run(listed, main), wanted, "here")
    if found:
        check(found, wanted, "here", main)
    return bool(found)


def check_fetched(main: Path, wanted: str) -> bool:
    """The same for origin's, as last fetched."""
    if not has(main, TRACKED):
        return False
    check(TRACKED, wanted, "on origin, as last fetched by `git fetch --prune`,", main)
    return True


def dropped(commit: str, root: Path) -> str:
    """The ref that commit is set aside at."""
    return f"{DROPPED}/{git.run(['rev-parse', '--short=7', commit], root).strip()}"


def settled(folder: Path, wanted: str) -> bool:
    """Whether the files of the branch's checkout are what is wanted: it is on that
    branch, with no merge under way. Told by files alone, with no program started."""
    try:
        link = (folder / ".git").read_text(encoding="utf-8").strip()
        admin = folder / link.removeprefix("gitdir: ")
        head = (admin / "HEAD").read_text(encoding="utf-8").strip()
        held = _holding((folder / MARK).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return False
    on = head == f"ref: {HERE}" and held == wanted
    return on and not (admin / "MERGE_HEAD").exists()


def check_place(main: Path, folder: Path) -> None:
    """Refuses a folder that a link would take elsewhere."""
    try:
        git.check_local_folder(main, folder.parent)
    except OSError as error:
        raise HostError(f"{folder} cannot be made: {error}") from None


def first_commit(root: Path, holding: str) -> str:
    """The start of the branch, a commit with no parent that has `store.yaml` alone,
    made by what every git has, where `worktree add --orphan` needs git 2.42."""
    with tempfile.TemporaryDirectory() as aside:
        mark, index = Path(aside) / MARK, Path(aside) / "index"
        mark.write_bytes(f"holds: {holding}\n".encode())
        written = ["hash-object", "-w", "--no-filters", str(mark)]
        entry = f"100644,{git.run(written, root).strip()},{MARK}"
        listed = ["update-index", "--add", "--cacheinfo", entry]
        git.run(listed, root, index=index, hooks=False)
        tree = git.run(["write-tree"], root, index=index, hooks=False).strip()
    made = ["commit-tree", tree, "-m", f"pacenotes: the {holding}"]
    return git.run(made, root, env={**os.environ, **SAME_START}).strip()


def _held(path: Path) -> bytes | None:
    """What the file at `path` holds, None when there is none."""
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _moved(folder: Path, head: str) -> bool:
    """Whether the branch is no longer at `head`: a commit landed."""
    try:
        return git.head(folder) != head
    except git.GitError:
        return False


def marked(checkout: Path, marker: str) -> bool:
    """Whether git left that marker of an operation under way there, `MERGE_HEAD` for
    a merge. It is a file, read as one: git before 2.44 verifies only a ref under
    `refs/`."""
    path = git.run(["rev-parse", "--git-path", marker], checkout).removesuffix("\n")
    return (checkout / path).exists()


def has(root: Path, ref: str) -> bool:
    """Whether that ref, named whole from `refs/`, is there."""
    try:
        git.run(["show-ref", "--verify", "--quiet", ref], root)
    except git.GitError:
        return False
    return True
