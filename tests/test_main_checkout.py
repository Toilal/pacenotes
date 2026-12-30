"""`pacenotes main-checkout`, for the skills to know the main checkout's folder."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from pacenotes import git
from pacenotes.cli import main

from .test_git_folder_elsewhere import (
    _held,
    _linked,
    apart,  # noqa: F401
    git_folder,  # noqa: F401
    repo,  # noqa: F401
)

pytestmark = [pytest.mark.spawns, pytest.mark.real_host]


def _prints(
    from_: Path,
    main_checkout: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(from_)
    assert main(["main-checkout"]) == 0
    assert capsys.readouterr() == (f"{main_checkout}\n", "")


def test_it_is_printed_alone_from_the_main_checkout_and_a_worktree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "in side"
    (root / "src").mkdir(parents=True)
    git.run(["init", "--quiet", "-b", "main"], root)
    who = ["-c", "user.name=T", "-c", "user.email=t@example.com"]
    git.run([*who, "commit", "--quiet", "--allow-empty", "-m", "init"], root)
    tree = _linked(root)

    for folder in (root, root / "src", tree):
        _prints(folder, root, monkeypatch, capsys)


def test_it_is_printed_with_the_git_folder_elsewhere(
    apart: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _prints(apart, apart, monkeypatch, capsys)

    git.run(["config", "core.worktree", str(apart)], apart)
    _prints(_linked(apart), apart, monkeypatch, capsys)


def test_it_is_refused_where_git_cannot_tell_it(
    apart: Path,  # noqa: F811
    git_folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    tree = _linked(apart)
    monkeypatch.chdir(tree)
    before = _held(git_folder), _held(tree)

    assert main(["main-checkout"]) == 1

    out, err = capsys.readouterr()
    assert out == ""
    assert f"kept elsewhere, in {git_folder}" in err
    assert f"git --git-dir={git_folder} config core.worktree MAIN_CHECKOUT" in err
    assert (_held(git_folder), _held(tree)) == before


def test_it_is_refused_outside_a_repository(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LC_ALL", "C")

    assert main(["main-checkout"]) == 1

    out, err = capsys.readouterr()
    assert out == ""
    assert err.startswith("pacenotes: ")
    assert "not a git repository" in err


@pytest.mark.parametrize("told", [True, False])
def test_it_asks_git_alone_with_a_remote_on_a_host(
    repo: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    told: bool,
) -> None:
    git.run(["remote", "add", "origin", "https://github.com/o/r.git"], repo)
    monkeypatch.chdir(repo if told else _linked(repo))
    ran, real = [], subprocess.run

    def recorded(command: list[str], **kwargs: Any) -> Any:
        ran.append((command[0], command[1]))
        return real(command, **kwargs)

    monkeypatch.setattr(subprocess, "run", recorded)

    assert main(["main-checkout"]) == (0 if told else 1)

    assert ran
    assert {program for program, _ in ran} == {"git"}
    assert not {verb for _, verb in ran} & {"fetch", "ls-remote", "push"}
