"""A real git repository whose issues are in files, for the tests that spawn git."""

from __future__ import annotations

from pathlib import Path

import pytest

from pacenotes import files, git, store


def identity(monkeypatch: pytest.MonkeyPatch) -> None:
    """Who git commits as, whatever the machine's configuration."""
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "t")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "t@example.org")


def ignoring(
    root: Path, rule: str, where: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """That ignore rule in the repository's `info/exclude`, or in a global ignore file
    set for the test alone."""
    if where == "exclude":
        with git.exclude_file(root).open("a", encoding="utf-8") as exclude:
            exclude.write(f"{rule}\n")
        return
    rules, settings = root.parent / "ignored", root.parent / "gitconfig"
    rules.write_text(f"{rule}\n", encoding="utf-8")
    git.run(["config", "--file", str(settings), "core.excludesFile", str(rules)], root)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(settings))


def made(root: Path, monkeypatch: pytest.MonkeyPatch) -> files.Files:
    """A repository at `root`, one commit on `main`, its issues' worktree made."""
    identity(monkeypatch)
    root.mkdir(parents=True, exist_ok=True)
    git.run(["init", "--quiet", "-b", "main"], root)
    git.run(["commit", "--quiet", "--allow-empty", "-m", "init"], root)
    files.create(root)
    return files.Files(root / store.PLACE)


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
    path = folder / store.ISSUES / f"{number}-issue.md"
    path.parent.mkdir(exist_ok=True)
    names = "".join(f"\n  - {name}" for name in labels or []) or " []"
    path.write_text(
        f"---\nnumber: {number}\ntitle: '{title}'\nstate: {state}\nlabels:{names}\n"
        f"waits_on: {waits_on or []}\ncreated: '2026-01-01T00:00:00Z'\n"
        f"updated: '2026-01-01T00:00:00Z'\n---\n{body}",
        encoding="utf-8",
    )
    return path


def change(
    folder: Path,
    number: int,
    *,
    head: str,
    base: str = "develop",
    state: str = "open",
    draft: bool = False,
    merged_at: str = "",
    body: str = "",
    closes: list[int] | None = None,
    comments: list[tuple[str, str]] = (),  # type: ignore[assignment]
) -> Path:
    """A change request's folder, written as a person would: its file, then each
    comment, by its author."""
    there = folder / files.CHANGES / str(number)
    there.mkdir(parents=True, exist_ok=True)
    merged = f"merged_at: '{merged_at}'\n" if merged_at else ""
    path = there / files.CHANGE
    path.write_text(
        f"---\nnumber: {number}\ntitle: T\nbranch: {head}\nbase: {base}\n"
        f"state: {state}\ndraft: {str(draft).lower()}\ncloses: {closes or []}\n"
        f"created: '2026-01-01T00:00:00Z'\nupdated: '2026-01-01T00:00:00Z'\n"
        f"{merged}---\n{body}",
        encoding="utf-8",
        newline="",
    )
    for index, (author, text) in enumerate(comments, 1):
        (there / f"{index}.md").write_text(
            f"---\nauthor: {author}\ncreated: '2026-01-02T00:00:00Z'\n---\n{text}",
            encoding="utf-8",
        )
    return path


def has(root: Path, branch: str) -> bool:
    try:
        git.run(["show-ref", "--verify", "--quiet", f"refs/heads/{branch}"], root)
    except git.GitError:
        return False
    return True
