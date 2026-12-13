"""A real git repository whose issues are in files, for the tests that spawn git."""

from __future__ import annotations

from pathlib import Path

import pytest

from pacenotes import files, git


def identity(monkeypatch: pytest.MonkeyPatch) -> None:
    """Who git commits as, whatever the machine's configuration."""
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "t")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "t@example.org")


def made(root: Path, monkeypatch: pytest.MonkeyPatch) -> files.Files:
    """A repository at `root`, one commit on `main`, its issues' worktree made."""
    identity(monkeypatch)
    root.mkdir(parents=True, exist_ok=True)
    git.run(["init", "--quiet", "-b", "main"], root)
    git.run(["commit", "--quiet", "--allow-empty", "-m", "init"], root)
    files.create(root)
    return files.Files(root / files.FOLDER)


def write(
    folder: Path,
    number: int,
    *,
    title: str = "",
    labels: list[str] | None = None,
    body: str = "",
    state: str = "open",
    waits_on: list[int] | None = None,
) -> Path:
    """An issue's file, written as a person would."""
    path = folder / f"{number}-issue.md"
    names = "".join(f"\n  - {name}" for name in labels or []) or " []"
    path.write_text(
        f"---\nnumber: {number}\ntitle: '{title}'\nstate: {state}\nlabels:{names}\n"
        f"waits_on: {waits_on or []}\ncreated: '2026-01-01T00:00:00Z'\n"
        f"updated: '2026-01-01T00:00:00Z'\n---\n{body}",
        encoding="utf-8",
    )
    return path
