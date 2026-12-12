from __future__ import annotations

from pathlib import Path

import pytest

from pacenotes import git
from pacenotes.cli import main
from pacenotes.templates import locale

from .conftest import FakeGh, FakeGit

MARKER = "<!-- pacenotes:decisions -->"


@pytest.fixture
def labelled(
    tmp_path: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    monkeypatch: pytest.MonkeyPatch,
) -> Path:
    (tmp_path / ".git").mkdir()
    fake_git.on("status", "--porcelain", "--ignored", returns="")
    fake_gh.on("label", "list", returns=[])
    fake_gh.on("label", "create")
    fake_gh.on("issue", "list", returns=[])
    monkeypatch.setattr(git, "commit", lambda root, paths, message: True)
    return tmp_path


def _line(lang: str = "en") -> str:
    return f"{locale(lang)['decisions']['claude_md']} {MARKER}"


def test_setup_shows_the_line_and_changes_nothing(
    labelled: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (labelled / "CLAUDE.md").write_text("# Rules\n")

    assert main(["setup"]) == 0

    assert "+ CLAUDE.md (where the decisions are)\n" in capsys.readouterr().out
    assert (labelled / "CLAUDE.md").read_text() == "# Rules\n"


def test_setup_apply_adds_the_line_once_and_keeps_the_rest(
    labelled: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (labelled / "CLAUDE.md").write_text("# Rules\n\nKeep it short.\n\n")

    assert main(["setup", "--apply"]) == 0
    assert main(["setup", "--apply"]) == 0

    text = (labelled / "CLAUDE.md").read_text()
    assert text == f"# Rules\n\nKeep it short.\n\n{_line()}\n"
    assert "= CLAUDE.md (where the decisions are)\n" in capsys.readouterr().out


def test_the_line_is_committed_with_the_templates(
    labelled: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    committed: list[tuple[list[str], str]] = []
    monkeypatch.setattr(
        git,
        "commit",
        lambda root, paths, message: (
            committed.append(([Path(p).name for p in paths], message)) or True
        ),
    )

    assert main(["setup", "--apply"]) == 0
    assert main(["setup", "--apply"]) == 0
    (labelled / "CLAUDE.md").unlink()
    assert main(["setup", "--apply"]) == 0

    assert committed[0][0][-1] == "CLAUDE.md"
    assert committed[0][1] == "chore: add pacenotes' templates"
    assert committed[1:] == [
        (["CLAUDE.md"], "docs: say where pacenotes' decisions are")
    ]


def test_the_line_goes_to_claude_s_folder_when_the_root_has_none(
    labelled: Path,
) -> None:
    (labelled / ".claude").mkdir()
    (labelled / ".claude" / "CLAUDE.md").write_text("# Rules\n")

    assert main(["setup", "--apply"]) == 0

    assert not (labelled / "CLAUDE.md").exists()
    assert (labelled / ".claude" / "CLAUDE.md").read_text().endswith(f"{_line()}\n")


def test_the_root_s_comes_first_and_none_makes_one(labelled: Path) -> None:
    (labelled / ".claude").mkdir()
    (labelled / ".claude" / "CLAUDE.md").write_text("# Folder\n")
    (labelled / "CLAUDE.md").write_text("# Root\n")

    assert main(["setup", "--apply"]) == 0

    assert (labelled / ".claude" / "CLAUDE.md").read_text() == "# Folder\n"
    assert (labelled / "CLAUDE.md").read_text() == f"# Root\n\n{_line()}\n"


def test_a_repository_without_one_gets_a_new_one(labelled: Path) -> None:
    assert main(["setup", "--apply", "--lang", "fr"]) == 0

    assert (labelled / "CLAUDE.md").read_text() == f"{_line('fr')}\n"


def test_a_line_reworded_is_found_by_its_marker(labelled: Path) -> None:
    text = f"# Rules\n\nOur own words on decisions. {MARKER}\n"
    (labelled / "CLAUDE.md").write_text(text)

    assert main(["setup", "--apply"]) == 0

    assert (labelled / "CLAUDE.md").read_text() == text


def test_a_file_with_windows_line_ends_keeps_them(labelled: Path) -> None:
    (labelled / "CLAUDE.md").write_bytes(b"# Rules\r\nKeep it.\r\n")

    assert main(["setup", "--apply"]) == 0

    assert (labelled / "CLAUDE.md").read_bytes() == (
        b"# Rules\r\nKeep it.\r\n\r\n" + _line().encode() + b"\r\n"
    )


def test_the_marker_named_in_a_sentence_is_no_line(labelled: Path) -> None:
    text = f"# Rules\n\nThe anchor `{MARKER}` is a contract.\n"
    (labelled / "CLAUDE.md").write_text(text)

    assert main(["setup", "--apply"]) == 0

    assert (labelled / "CLAUDE.md").read_text() == f"{text}\n{_line()}\n"


def test_a_language_with_no_locale_gets_the_line_in_english(
    labelled: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = labelled / ".github" / "ISSUE_TEMPLATE"
    folder.mkdir(parents=True)
    (folder / "feature.md").write_text(
        "<!-- pacenotes:template feature -->\n<!-- pacenotes:lang eo -->\n"
    )

    assert main(["setup", "--apply"]) == 0

    assert (labelled / "CLAUDE.md").read_text() == f"{_line()}\n"


@pytest.fixture
def checkout(tmp_path: Path, fake_gh: FakeGh) -> Path:
    fake_gh.on("label", "list", returns=[])
    fake_gh.on("label", "create")
    fake_gh.on("issue", "list", returns=[])
    git.run(["init", "--quiet"], tmp_path)
    git.run(["config", "user.name", "t"], tmp_path)
    git.run(["config", "user.email", "t@example.org"], tmp_path)
    return tmp_path


def _commit_all(root: Path) -> None:
    git.run(["add", "-A"], root)
    git.run(["commit", "--quiet", "--no-verify", "-m", "base"], root)


def _last_commit(root: Path) -> str:
    return git.run(["show", "--format=", "--name-only", "HEAD"], root)


@pytest.mark.spawns
@pytest.mark.parametrize(
    ("case", "committed", "left"),
    [
        ("clean", "CLAUDE.md", ""),
        ("none", "CLAUDE.md", ""),
        ("edited", "", " M CLAUDE.md"),
        ("untracked", "", "?? CLAUDE.md"),
        ("ignored", "", ""),
        ("linked", "AGENTS.md", ""),
        ("linked outside", "", ""),
    ],
)
def test_claude_md_is_committed_only_when_the_commit_holds_the_line_alone(
    checkout: Path,
    tmp_path_factory: pytest.TempPathFactory,
    capsys: pytest.CaptureFixture[str],
    case: str,
    committed: str,
    left: str,
) -> None:
    root = checkout
    (root / "README.md").write_text("r\n")
    claude = root / "CLAUDE.md"
    if case in ("clean", "edited"):
        claude.write_text("# Rules\n")
    if case == "ignored":
        (root / ".gitignore").write_text(".claude/\n")
    if case == "linked":
        (root / "AGENTS.md").write_text("# Agents\n")
        claude.symlink_to("AGENTS.md")
    outside = tmp_path_factory.mktemp("outside") / "CLAUDE.md"
    if case == "linked outside":
        outside.write_text("# Mine\n")
        claude.symlink_to(outside)
    _commit_all(root)
    if case == "edited":
        claude.write_text("# Rules\n\nhalf-written rule\n")
    if case == "untracked":
        claude.write_text("# Mine\n")
    if case == "ignored":
        (root / ".claude").mkdir()
        (root / ".claude" / "CLAUDE.md").write_text("# Mine\n")

    assert main(["setup", "--apply"]) == 0

    out = capsys.readouterr().out
    files = _last_commit(root).split()
    assert [f for f in files if not f.startswith(".github/")] == (
        [committed] if committed else []
    )
    assert len([f for f in files if f.startswith(".github/")]) == 4
    status = git.run(["status", "--porcelain"], root).rstrip("\n")
    assert status == left
    if committed:
        shown = git.run(["show", f"HEAD:{committed}"], root)
        assert shown.rstrip("\n").endswith(MARKER)
        assert "half-written" not in shown
    else:
        assert "left for you to commit" in out
    written = outside if case == "linked outside" else claude
    if case == "ignored":
        written = root / ".claude" / "CLAUDE.md"
    assert written.read_text().rstrip("\n").endswith(MARKER)


def test_a_claude_md_not_in_utf_8_is_left_and_setup_goes_on(
    labelled: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    (labelled / "CLAUDE.md").write_bytes("# Règles\n".encode("latin-1"))

    assert main(["setup", "--apply"]) == 0

    out = capsys.readouterr().out
    assert "CLAUDE.md is not UTF-8: convert it first, left as it is" in out
    assert (labelled / "CLAUDE.md").read_bytes() == "# Règles\n".encode("latin-1")
    assert any(c[:2] == ["label", "create"] for c in fake_gh.calls)
