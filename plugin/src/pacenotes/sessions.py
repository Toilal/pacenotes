"""The assistant's sessions running on this machine, and who holds an issue being built.

Claude Code keeps one file a running session, `sessions/<pid>.json` in its
configuration folder, with the folder the session works in. Its format is no public
interface: anything in it this module cannot read means the sessions cannot be listed,
never an error.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pacenotes import git

HELD = "held"
LEFT = "left"
NOT_HERE = "not here"
CANNOT_TELL = "cannot tell"


class Unlisted(Exception):
    """Why the sessions cannot be listed."""


@dataclass(frozen=True)
class Session:
    name: str
    pid: int
    cwd: Path

    def as_json(self) -> dict[str, Any]:
        return {"name": self.name, "pid": self.pid, "cwd": str(self.cwd)}


def folder() -> Path:
    configured = os.environ.get("CLAUDE_CONFIG_DIR")
    base = Path(configured) if configured else Path.home() / ".claude"
    return base / "sessions"


def _started(pid: int) -> str | None:
    """When the process started, as Linux counts it and Claude Code writes it in
    `procStart`; None where it cannot be read."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    except OSError:
        return None
    fields = stat[stat.rfind(")") + 2 :].split()
    return fields[19] if len(fields) > 19 else None


def _running(pid: int, started: object) -> bool:
    """Whether the session's process runs, and not another that took its pid."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    now = _started(pid)
    return not (isinstance(started, str) and now is not None and now != started)


def _read(path: Path) -> dict[str, Any] | None:
    """A session's file, None once its session has ended and taken it away."""
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        raise Unlisted(f"{path} cannot be read: {error}") from None
    if not (
        isinstance(found, dict)
        and type(found.get("pid")) is int
        and found["pid"] > 0
        and isinstance(found.get("cwd"), str)
    ):
        raise Unlisted(f"{path} is not a Claude Code session as pacenotes reads one")
    return found


def live() -> list[Session]:
    """The other Claude Code sessions running on this machine, under the current
    configuration folder."""
    if sys.platform == "win32":
        raise Unlisted("on Windows, a process cannot be tested without ending it")
    where = folder()
    if not where.is_dir():
        raise Unlisted(f"no Claude Code session folder at {where}")
    current = os.environ.get("CLAUDE_CODE_SESSION_ID")
    found = []
    for path in sorted(where.glob("*.json")):
        session = _read(path)
        if session is None or not _running(session["pid"], session.get("procStart")):
            continue
        if current and session.get("sessionId") == current:
            continue
        name = session.get("name")
        found.append(
            Session(
                name if isinstance(name, str) else "",
                session["pid"],
                Path(session["cwd"]),
            )
        )
    return found


def _rebasing(folder: Path) -> str:
    """The branch a rebase in that folder is rebasing, '' for none: git lists the
    folder as detached meanwhile."""
    try:
        gitdir = Path(git.run(["rev-parse", "--absolute-git-dir"], folder).strip())
    except git.GitError:
        return ""
    for state in ("rebase-merge", "rebase-apply"):
        try:
            named = (gitdir / state / "head-name").read_text(encoding="utf-8").strip()
        except OSError:
            continue
        return named.removeprefix("refs/heads/")
    return ""


@dataclass(frozen=True)
class Worktree:
    """A folder git lists for the checkout, with the branch checked out or being
    rebased there, '' for none. `present`: its folder is there and is still a
    worktree; git goes on listing one whose folder is gone, prunable or locked.
    `locked`: git keeps it listed until it is unlocked.
    `known`: git tells which folder it is, not only its git folder kept elsewhere."""

    folder: Path
    branch: str
    present: bool
    known: bool = True
    locked: bool = False


def worktrees(cwd: Path) -> list[Worktree]:
    found: list[Worktree] = []
    for lines in git.worktrees(cwd):
        if not lines or not lines[0].startswith("worktree "):
            continue
        folder = Path(lines[0].removeprefix("worktree "))
        present = folder.is_dir() and not any(
            line.startswith("prunable") for line in lines
        )
        branch = next(
            (
                line.removeprefix("branch refs/heads/")
                for line in lines
                if line.startswith("branch refs/heads/")
            ),
            "",
        )
        if present and not branch and "detached" in lines:
            branch = _rebasing(folder)
        locked = any(line.split(" ")[0] == "locked" for line in lines)
        known = git.UNKNOWN not in lines
        found.append(Worktree(folder, branch, present, known, locked))
    return found


def _within(path: Path, folder: Path) -> bool:
    return path == folder or folder in path.parents


def _deepest(path: Path, folders: Iterable[Path]) -> Path | None:
    """The folder that holds `path` most closely: a worktree under
    `.claude/worktrees/` lies inside the main checkout."""
    holding = [f for f in folders if _within(path, f)]
    return max(holding, key=lambda f: len(f.parts), default=None)


@dataclass(frozen=True)
class Hold:
    """Who holds an issue being built, as this machine can tell."""

    answer: str
    sessions: tuple[Session, ...] = ()
    folders: tuple[Path, ...] = ()
    why: str = ""

    def said(self) -> str:
        if self.answer == HELD:
            return ", ".join(
                f"session {s.name} (pid {s.pid}) in {s.cwd}"
                if s.name
                else f"session of pid {s.pid} in {s.cwd}"
                for s in self.sessions
            )
        if self.answer == LEFT:
            return f"no session, left in {', '.join(map(str, self.folders))}"
        if self.answer == NOT_HERE:
            return (
                "no session here, its branch is checked out in no folder of this "
                "machine"
            )
        return f"cannot tell, {self.why}"

    def as_json(self) -> dict[str, Any]:
        return {
            "answer": self.answer,
            "said": self.said(),
            "sessions": [s.as_json() for s in self.sessions],
            "folders": [str(f) for f in self.folders],
            "why": self.why,
        }


class Holders:
    """Who holds each issue being built: the sessions and the checkout's folders read
    once, the issues' branches given one by one."""

    def __init__(self, cwd: Path) -> None:
        self.why = ""
        self.sessions: list[Session] = []
        self.folders: list[Worktree] = []
        try:
            self.sessions = live()
            self.folders = worktrees(cwd)
        except Unlisted as error:
            self.why = str(error)
        except git.GitError as error:
            self.why = f"the checkout's folders cannot be read: {error}"

    def of(
        self, owns: Callable[[str], bool], heads: Callable[[], Sequence[str]]
    ) -> Hold:
        """`owns` tells a branch named for the issue; `heads`, asked only when none
        is checked out here, gives the branches of its open pull requests."""
        if self.why:
            return Hold(CANNOT_TELL, why=self.why)
        present = [w for w in self.folders if w.present and w.branch]
        mine = [w.folder for w in present if owns(w.branch)]
        if not mine:
            others = set(heads())
            mine = [w.folder for w in present if w.branch in others]
        if not mine:
            return Hold(NOT_HERE)
        everywhere = [w.folder for w in self.folders]
        holding = tuple(s for s in self.sessions if _deepest(s.cwd, everywhere) in mine)
        if holding:
            return Hold(HELD, sessions=holding, folders=tuple(mine))
        if any(w.folder in mine for w in self.folders if not w.known):
            why = "its branch is in the main checkout, whose folder git does not know"
            return Hold(CANNOT_TELL, why=why)
        return Hold(LEFT, folders=tuple(mine))
