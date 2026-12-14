from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from pacenotes.cli import main
from pacenotes.commands.prototype import IGNORED

pytestmark = pytest.mark.spawns


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "no-global-config"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "develop")
    _git(root, "config", "user.name", "T")
    _git(root, "config", "user.email", "t@example.com")
    (root / ".gitignore").write_text(f"__pycache__/\n{IGNORED}\n")
    _git(root, "add", ".gitignore")
    _git(root, "commit", "-q", "-m", "first")
    monkeypatch.chdir(root)
    return root


def test_the_folder_is_made_in_the_main_checkout_and_git_sees_nothing(
    checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["prototype", "12"]) == 0

    folder = checkout / ".pacenotes" / "prototype" / "12"
    (folder / "try.py").write_text("print(1)\n")
    captured = capsys.readouterr()
    assert captured.out == f"{folder}\n"
    assert captured.err == ""
    assert _git(checkout, "status", "--porcelain") == ""


def test_a_gitignore_without_the_line_gets_it_once_uncommitted(
    checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (checkout / ".gitignore").write_text("__pycache__/")
    _git(checkout, "commit", "-q", "-am", "no line")

    assert main(["prototype", "12"]) == 0
    assert main(["prototype", "12"]) == 0

    lines = (checkout / ".gitignore").read_text().splitlines()
    assert lines == ["__pycache__/", IGNORED]
    assert _git(checkout, "status", "--porcelain") == " M .gitignore\n"
    err = capsys.readouterr().err
    assert err.count(f".gitignore: {IGNORED} added, not committed") == 1


def test_from_a_worktree_the_folder_is_made_in_the_main_checkout(
    checkout: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = tmp_path / "other"
    _git(checkout, "worktree", "add", "-q", "-b", "feat", str(other))
    monkeypatch.chdir(other)

    assert main(["prototype", "12"]) == 0

    assert (checkout / ".pacenotes" / "prototype" / "12").is_dir()
    assert not (other / ".pacenotes").exists()


def test_remove_deletes_that_folder_alone_and_again_is_no_error(
    checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["prototype", "12"]) == 0
    assert main(["prototype", "13"]) == 0
    (checkout / ".pacenotes" / "prototype" / "12" / "try.py").write_text("x\n")

    assert main(["prototype", "12", "--remove"]) == 0
    assert main(["prototype", "12", "--remove"]) == 0

    prototypes = checkout / ".pacenotes" / "prototype"
    assert not (prototypes / "12").exists()
    assert (prototypes / "13").is_dir()
    out = capsys.readouterr().out
    assert f"{prototypes / '12'}: removed\n" in out
    assert f"{prototypes / '12'}: already gone\n" in out
