from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

from pacenotes import git

RACES = [
    "error: cannot lock ref 'refs/remotes/origin/develop': is at 1a2b",
    "fatal: update_ref failed: incorrect old value provided",
    "fatal: Unable to create '/repo/.git/packed-refs.lock': File exists.",
]


def _fetching(
    monkeypatch: pytest.MonkeyPatch, failures: list[str]
) -> tuple[list[Sequence[str]], list[float]]:
    calls: list[Sequence[str]] = []
    waited: list[float] = []

    def run(args: Sequence[str], cwd: Path) -> str:
        calls.append(args)
        if failures:
            raise git.GitError(failures.pop(0))
        return ""

    monkeypatch.setattr(git, "run", run)
    monkeypatch.setattr(git.time, "sleep", waited.append)
    return calls, waited


@pytest.mark.parametrize("race", RACES)
def test_a_fetch_another_worktree_raced_is_run_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, race: str
) -> None:
    calls, waited = _fetching(monkeypatch, [race])

    git.fetch("develop", tmp_path)

    assert calls == [["fetch", "--quiet", "origin", "develop"]] * 2
    assert waited == [git.FETCH_WAIT[0]]


def test_a_fetch_that_fails_otherwise_is_not_run_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls, waited = _fetching(
        monkeypatch, ["fatal: Could not read from remote repository."]
    )

    with pytest.raises(git.GitError, match="Could not read from remote"):
        git.fetch("develop", tmp_path)

    assert len(calls) == 1
    assert waited == []


def test_a_fetch_still_raced_after_its_last_wait_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls, waited = _fetching(monkeypatch, [RACES[1]] * (len(git.FETCH_WAIT) + 1))

    with pytest.raises(git.GitError, match="incorrect old value"):
        git.fetch("develop", tmp_path)

    assert len(calls) == len(git.FETCH_WAIT) + 1
    assert waited == list(git.FETCH_WAIT)
