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


def test_without_the_line_in_gitignore_it_goes_once_to_info_exclude(
    checkout: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (checkout / ".gitignore").write_text("__pycache__/\n")
    _git(checkout, "commit", "-q", "-am", "no line")
    other = tmp_path / "other"
    _git(checkout, "worktree", "add", "-q", "-b", "feat", str(other))

    assert main(["prototype", "12"]) == 0
    monkeypatch.chdir(other)
    assert main(["prototype", "12"]) == 0

    exclude = checkout / ".git" / "info" / "exclude"
    assert exclude.read_text().splitlines().count(IGNORED) == 1
    assert (checkout / ".gitignore").read_text() == "__pycache__/\n"
    (checkout / ".pacenotes" / "prototype" / "12" / "try.py").write_text("x\n")
    assert _git(checkout, "status", "--porcelain") == ""
    assert capsys.readouterr().err.count(f"{exclude}: {IGNORED} added") == 1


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


@pytest.mark.parametrize(
    "before",
    [b"a/\r\nb/\r\n", b"/donn\xe9es/\n", b"a/\r\nb/"],
    ids=["crlf", "latin-1", "crlf without a last newline"],
)
def test_setup_adds_the_line_keeping_every_byte_of_the_gitignore(
    checkout: Path, monkeypatch: pytest.MonkeyPatch, before: bytes
) -> None:
    from tests.conftest import FakeGh

    ignore = checkout / ".gitignore"
    ignore.write_bytes(before)
    _git(checkout, "commit", "-q", "-am", "ignore")
    fake = FakeGh()
    fake.on("label", "list", returns=[])
    fake.on("label", "create")
    fake.on("api", returns={})
    fake.on("repo", "view", returns={"nameWithOwner": "o/r", "url": "u"})
    monkeypatch.setattr("pacenotes.gh.run", fake.run)

    assert main(["prototype", "12"]) == 0
    assert main(["setup", "--apply"]) == 0

    newline = b"\r\n" if b"\r\n" in before else b"\n"
    ended = before if before.endswith(b"\n") else before + newline
    assert ignore.read_bytes() == ended + IGNORED.encode() + newline
    assert _git(checkout, "status", "--porcelain", "--", ".gitignore") == ""


def test_what_is_not_a_folder_at_the_prototypes_place_is_said_or_removed(
    checkout: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    prototypes = checkout / ".pacenotes" / "prototype"
    prototypes.mkdir(parents=True)
    (prototypes / "12").write_text("a file\n")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "kept.py").write_text("x\n")
    (prototypes / "13").symlink_to(elsewhere)

    assert main(["prototype", "12"]) == 1
    assert "pacenotes: " in capsys.readouterr().err
    assert main(["prototype", "12", "--remove"]) == 0
    assert main(["prototype", "13", "--remove"]) == 0

    assert not (prototypes / "12").exists()
    assert not (prototypes / "13").is_symlink()
    assert (elsewhere / "kept.py").exists()


def test_in_a_worktree_of_a_bare_clone_the_folder_is_made_in_a_working_tree(
    checkout: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bare = tmp_path / "repo.git"
    _git(tmp_path, "clone", "-q", "--bare", str(checkout), str(bare))
    develop = tmp_path / "develop"
    _git(bare, "worktree", "add", "-q", str(develop), "develop")
    monkeypatch.chdir(develop)

    assert main(["prototype", "3"]) == 0

    assert (develop / ".pacenotes" / "prototype" / "3").is_dir()
    assert not (bare / ".pacenotes").exists()


@pytest.mark.parametrize("linked", [".pacenotes", ".pacenotes/prototype"])
def test_prototype_refuses_linked_parents(
    checkout: Path, tmp_path: Path, linked: str
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    link = checkout / linked
    link.parent.mkdir(exist_ok=True)
    link.symlink_to(outside, target_is_directory=True)
    prototypes = checkout / ".pacenotes" / "prototype"
    saved = prototypes / "12" / "saved"
    saved.parent.mkdir(parents=True)
    saved.write_text("keep")
    assert main(["prototype", "13"]) == 1
    assert not (prototypes / "13").exists()
    assert main(["prototype", "12", "--remove"]) == 1
    assert saved.read_text() == "keep"


def test_prototype_refuses_a_link_on_creation(checkout: Path, tmp_path: Path) -> None:
    link = checkout / ".pacenotes" / "prototype" / "12"
    link.parent.mkdir(parents=True)
    link.symlink_to(tmp_path, target_is_directory=True)
    assert main(["prototype", "12"]) == 1
    assert link.is_symlink()
