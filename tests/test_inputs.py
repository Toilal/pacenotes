from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from pacenotes import inputs
from pacenotes.cli import main
from pacenotes.inputs import InputError
from tests.conftest import FakeGh, FakeGit


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_git: FakeGit) -> Path:
    """A checkout at `repo/`, the temporary folders at `tmp/`, and a secret at
    `home/` outside them all; the commands run in the checkout."""
    for name in ("repo", "tmp", "home"):
        (tmp_path / name).mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "tmp"))
    monkeypatch.setattr(inputs, "SCRATCH", tmp_path / "tmp")
    fake_git.on("rev-parse", "--show-toplevel", returns=f"{tmp_path / 'repo'}\n")
    (tmp_path / "home" / "credentials").write_text("secret", encoding="utf-8")
    monkeypatch.chdir(tmp_path / "repo")
    return tmp_path


def test_a_file_of_the_checkout_or_of_the_temporary_folder_is_read(
    world: Path,
) -> None:
    (world / "repo" / "a.md").write_text("in the checkout", encoding="utf-8")
    (world / "tmp" / "b.md").write_text("in the temporary folder", encoding="utf-8")

    assert inputs.read("a.md", "--fill") == "in the checkout"
    assert inputs.read(str(world / "repo" / "a.md"), "--fill") == "in the checkout"
    assert inputs.read(str(world / "tmp" / "b.md"), "--body") == (
        "in the temporary folder"
    )


@pytest.mark.parametrize(
    "given",
    ["home/credentials", "tmp/link", "repo/link", "repo/../home/credentials"],
)
def test_a_file_outside_them_is_refused_a_symlink_to_one_included(
    world: Path, given: str
) -> None:
    secret = world / "home" / "credentials"
    (world / "tmp" / "link").symlink_to(secret)
    (world / "repo" / "link").symlink_to(secret)
    path = str(world / given)

    with pytest.raises(InputError) as refused:
        inputs.read(path, "--fill")

    assert str(refused.value) == (
        f"--fill {path}: pacenotes reads only a file of the checkout or of the "
        f"temporary folder"
    )


def test_outside_a_checkout_only_the_temporary_folder_is_read(
    world: Path, fake_git: FakeGit
) -> None:
    fake_git.on("rev-parse", "--show-toplevel", fails="not a git repository")
    (world / "repo" / "a.md").write_text("x", encoding="utf-8")
    (world / "tmp" / "b.md").write_text("y", encoding="utf-8")

    with pytest.raises(InputError, match="reads only a file of the checkout"):
        inputs.read("a.md", "--why")
    assert inputs.read(str(world / "tmp" / "b.md"), "--why") == "y"


@pytest.mark.parametrize(
    ("content", "said"),
    [(None, "no such file"), ("é".encode("latin-1"), "not UTF-8"), (b"", "")],
)
def test_a_file_missing_or_not_utf8_is_refused_in_one_line(
    world: Path, content: bytes | None, said: str
) -> None:
    path = world / "tmp" / "a.md"
    if content is not None:
        path.write_bytes(content)

    if not said:
        assert inputs.read(str(path), "--rule") == ""
        return
    with pytest.raises(InputError) as refused:
        inputs.read(str(path), "--rule")
    assert str(refused.value) == f"--rule {path}: {said}"


def test_a_folder_is_refused_in_one_line(world: Path) -> None:
    with pytest.raises(InputError) as refused:
        inputs.read(str(world / "tmp"), "--body")

    assert str(refused.value).startswith(f"--body {world / 'tmp'}: ")
    assert "\n" not in str(refused.value)


SECRET = "../home/credentials"
REFUSING = {
    "section": (["section", "7", "--fill", f"context={SECRET}"], "--fill"),
    "new": (["new", "bug", "--title", "T", "--fill", f"context={SECRET}"], "--fill"),
    "pr --fill": (["pr", "7", "--fill", f"summary={SECRET}"], "--fill"),
    "pr --body": (["pr", "7", "--body", SECRET], "--body"),
    "decisions --why": (
        ["decisions", "add", "--issue", "7", "--title", "T", "--why", SECRET],
        "--why",
    ),
    "decisions --ruled-out": (
        [
            *("decisions", "add", "--issue", "7", "--title", "T", "--why", "w.md"),
            *("--ruled-out", SECRET),
        ],
        "--ruled-out",
    ),
    "review check": (["review", "7", "check", "F1", "--rule", SECRET], "--rule"),
    "review pass": (["review", "7", "pass", SECRET], "pass FILE"),
    "review brief": (
        ["review", "7", "brief", SECRET, "--commit", "a" * 40],
        "brief FILE",
    ),
}


@pytest.mark.parametrize("command", list(REFUSING))
def test_a_command_given_a_file_outside_sends_and_writes_nothing(
    world: Path,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    command: str,
) -> None:
    (world / "repo" / "w.md").write_text("why", encoding="utf-8")
    argv, option = REFUSING[command]

    assert main(argv) == 1

    assert capsys.readouterr().err == (
        f"pacenotes: {option} {SECRET}: pacenotes reads only a file of the checkout "
        f"or of the temporary folder\n"
    )
    assert fake_gh.calls == []
    written = [p for p in (world / "repo").rglob("*") if p.is_file()]
    assert written == [world / "repo" / "w.md"]


def test_a_command_given_a_missing_file_says_so_without_a_traceback(
    world: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    (world / "tmp" / "latin.md").write_bytes("é".encode("latin-1"))

    assert main(["section", "7", "--fill", "context=missing.md"]) == 1
    assert main(["pr", "7", "--body", str(world / "tmp" / "latin.md")]) == 1

    assert capsys.readouterr().err == (
        "pacenotes: --fill missing.md: no such file\n"
        f"pacenotes: --body {world / 'tmp' / 'latin.md'}: not UTF-8\n"
    )
    assert fake_gh.calls == []
