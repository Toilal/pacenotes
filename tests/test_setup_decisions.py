from __future__ import annotations

from pathlib import Path

import pytest

from pacenotes import git
from pacenotes.cli import main
from pacenotes.templates import locale
from tests.conftest import FakeGit, gitignore_as_committed

from .conftest import FakeGh

MARKER = "<!-- pacenotes:decisions -->"


@pytest.fixture
def labelled(tmp_path: Path, fake_gh: FakeGh, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / ".git").mkdir()
    gitignore_as_committed(monkeypatch)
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
    labelled: Path, capsys: pytest.CaptureFixture[str], fake_git: FakeGit
) -> None:
    fake_git.on("status")
    (labelled / "CLAUDE.md").write_text("# Rules\n\nKeep it short.\n\n")

    assert main(["setup", "--apply"]) == 0
    assert main(["setup", "--apply"]) == 0

    text = (labelled / "CLAUDE.md").read_text()
    assert text == f"# Rules\n\nKeep it short.\n\n{_line()}\n"
    assert "= CLAUDE.md (where the decisions are)\n" in capsys.readouterr().out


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


@pytest.mark.parametrize("name", ["AGENTS.md", ".claude/AGENTS.md"])
def test_the_line_goes_to_agents_md_and_no_claude_md_is_made(
    labelled: Path, capsys: pytest.CaptureFixture[str], fake_git: FakeGit, name: str
) -> None:
    fake_git.on("status")
    agents = labelled / name
    agents.parent.mkdir(exist_ok=True)
    agents.write_text("# Agents\n")

    assert main(["setup"]) == 0
    assert f"+ {name} (where the decisions are)\n" in capsys.readouterr().out
    assert agents.read_text() == "# Agents\n"

    assert main(["setup", "--apply"]) == 0
    assert f"decisions are in {name}, not committed." in capsys.readouterr().out
    assert main(["setup", "--apply"]) == 0

    assert f"= {name} (where the decisions are)\n" in capsys.readouterr().out
    assert agents.read_text() == f"# Agents\n\n{_line()}\n"
    assert not (labelled / "CLAUDE.md").exists()
    assert not (labelled / ".claude" / "CLAUDE.md").exists()


@pytest.mark.parametrize(
    ("claude", "text", "agents"),
    [
        ("CLAUDE.md", "@AGENTS.md\n", "AGENTS.md"),
        ("CLAUDE.md", "\n<!-- shared\nby all -->\n@./AGENTS.md", "AGENTS.md"),
        ("CLAUDE.md", "@.claude/AGENTS.md\n", ".claude/AGENTS.md"),
        ("CLAUDE.md", "\ufeff@AGENTS.md\n", "AGENTS.md"),
        (".claude/CLAUDE.md", "@../AGENTS.md\n", "AGENTS.md"),
    ],
)
def test_a_claude_md_that_only_imports_agents_md_is_passed_over(
    labelled: Path, claude: str, text: str, agents: str
) -> None:
    (labelled / ".claude").mkdir()
    (labelled / claude).write_text(text)
    (labelled / agents).write_text("# Agents\n")

    assert main(["setup", "--apply"]) == 0

    assert (labelled / claude).read_text() == text
    assert (labelled / agents).read_text() == f"# Agents\n\n{_line()}\n"


@pytest.mark.parametrize(
    "text",
    [
        "# Rules\n",
        "@AGENTS.md\n\n# Rules\n",
        "@docs/rules.md\n",
        "See AGENTS.md\n",
    ],
)
def test_a_claude_md_with_content_of_its_own_comes_before_agents_md(
    labelled: Path, text: str
) -> None:
    (labelled / "CLAUDE.md").write_text(text)
    (labelled / "AGENTS.md").write_text(f"# Agents\n\n{_line()}\n")

    assert main(["setup", "--apply"]) == 0

    assert (labelled / "CLAUDE.md").read_text() == f"{text}\n{_line()}\n"
    assert (labelled / "AGENTS.md").read_text() == f"# Agents\n\n{_line()}\n"


def test_a_claude_md_that_has_the_line_besides_the_import_is_left(
    labelled: Path,
) -> None:
    text = f"@AGENTS.md\n\n{MARKER}\n"
    (labelled / "CLAUDE.md").write_text(text)
    (labelled / "AGENTS.md").write_text("# Agents\n")

    assert main(["setup", "--apply"]) == 0

    assert (labelled / "CLAUDE.md").read_text() == text
    assert (labelled / "AGENTS.md").read_text() == "# Agents\n"


def test_a_claude_md_in_utf_16_does_not_stop_setup(labelled: Path) -> None:
    text = "@AGENTS.md\n".encode("utf-16-le")
    (labelled / "CLAUDE.md").write_bytes(text)
    (labelled / "AGENTS.md").write_text("# Agents\n")

    assert main(["setup"]) == 0

    assert (labelled / "CLAUDE.md").read_bytes() == text


def test_a_claude_md_that_imports_another_claude_md_is_not_passed_over(
    labelled: Path,
) -> None:
    (labelled / ".claude").mkdir()
    (labelled / "CLAUDE.md").write_text("@.claude/CLAUDE.md\n")
    (labelled / ".claude" / "CLAUDE.md").write_text("# Rules\n")

    assert main(["setup", "--apply"]) == 0

    written = (labelled / "CLAUDE.md").read_text()
    assert written == f"@.claude/CLAUDE.md\n\n{_line()}\n"
    assert (labelled / ".claude" / "CLAUDE.md").read_text() == "# Rules\n"


def test_an_import_of_an_agents_md_that_is_not_there_is_kept(labelled: Path) -> None:
    (labelled / "CLAUDE.md").write_text("@AGENTS.md\n")

    assert main(["setup", "--apply"]) == 0

    assert (labelled / "CLAUDE.md").read_text() == f"@AGENTS.md\n\n{_line()}\n"
    assert not (labelled / "AGENTS.md").exists()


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


CASES = [
    "clean",
    "none",
    "edited",
    "untracked",
    "untracked hidden",
    "ignored",
    "ignored, none yet",
    "assume-unchanged",
    "skip-worktree",
    "linked",
    "linked outside",
]


@pytest.mark.spawns
@pytest.mark.parametrize("case", CASES)
def test_the_line_is_written_and_never_committed(
    checkout: Path,
    tmp_path_factory: pytest.TempPathFactory,
    capsys: pytest.CaptureFixture[str],
    case: str,
) -> None:
    root = checkout
    (root / "README.md").write_text("r\n")
    claude = root / "CLAUDE.md"
    written = claude
    if case in ("clean", "edited", "assume-unchanged", "skip-worktree"):
        claude.write_text("# Rules\n")
    if case == "ignored":
        (root / ".gitignore").write_text(".claude/\n")
        written = root / ".claude" / "CLAUDE.md"
    if case == "ignored, none yet":
        (root / ".gitignore").write_text("CLAUDE.md\n")
    if case == "linked":
        (root / "AGENTS.md").write_text("# Agents\n")
        claude.symlink_to("AGENTS.md")
        written = root / "AGENTS.md"
    if case == "linked outside":
        written = tmp_path_factory.mktemp("outside") / "CLAUDE.md"
        written.write_text("# Mine\n")
        claude.symlink_to(written)
    _commit_all(root)
    if case in ("assume-unchanged", "skip-worktree"):
        git.run(["update-index", f"--{case}", "CLAUDE.md"], root)
    if case in ("edited", "assume-unchanged", "skip-worktree"):
        claude.write_text("# Rules\n\nhalf-written rule\n")
    if case in ("untracked", "untracked hidden"):
        claude.write_text("# Mine\n")
    if case == "untracked hidden":
        git.run(["config", "status.showUntrackedFiles", "no"], root)
    if case == "ignored":
        written.parent.mkdir()
        written.write_text("# Mine\n")
    before = git.head(root)
    shown = ".claude/CLAUDE.md" if case == "ignored" else "CLAUDE.md"

    assert main(["setup", "--apply"]) == 0

    out = capsys.readouterr().out
    files = git.run(["diff", "--name-only", before, "HEAD"], root).split()
    assert sorted(files) == sorted(
        [f".github/ISSUE_TEMPLATE/{k}.md" for k in ("bug", "feature", "tech")]
        + [".github/pull_request_template.md", ".gitignore"]
    )
    assert written.read_text().rstrip("\n").endswith(MARKER)
    assert f"decisions are in {shown}, not committed." in out
    assert git.run(["diff", "--cached", "--name-only"], root) == ""


def test_a_claude_md_not_in_utf_8_is_left_and_setup_goes_on(
    labelled: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    (labelled / "CLAUDE.md").write_bytes("# Règles\n".encode("latin-1"))

    assert main(["setup", "--apply"]) == 0

    out = capsys.readouterr().out
    assert "CLAUDE.md is not UTF-8: convert it first, left as it is" in out
    assert (labelled / "CLAUDE.md").read_bytes() == "# Règles\n".encode("latin-1")
    assert any(c[:2] == ["label", "create"] for c in fake_gh.calls)


def _turned_off(root: Path) -> None:
    (root / ".pacenotes").mkdir()
    (root / ".pacenotes" / "config.yaml").write_text("decisions: false\n")


@pytest.mark.parametrize("text", [None, "# Rules\n"])
def test_turned_off_no_line_is_added(
    labelled: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    _turned_off(labelled)
    claude = labelled / "CLAUDE.md"
    if text is not None:
        claude.write_text(text)

    assert main(["setup", "--apply"]) == 0

    assert (claude.read_text() if claude.exists() else None) == text
    assert "where the decisions are" not in capsys.readouterr().out


@pytest.mark.parametrize("name", ["CLAUDE.md", "AGENTS.md"])
def test_turned_off_a_line_there_is_left_and_said_of_no_use(
    labelled: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    _turned_off(labelled)
    text = f"# Rules\n\n{_line()}\n"
    (labelled / name).write_text(text)

    assert main(["setup", "--apply"]) == 0

    assert (labelled / name).read_text() == text
    assert (
        f"= {name} (where the decisions are: of no use any more, they are turned "
        "off by the configuration; left as it is, yours to delete: an assistant still "
        "reads it)\n"
    ) in capsys.readouterr().out


def test_turned_off_each_file_that_has_the_line_is_named(
    labelled: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _turned_off(labelled)
    (labelled / ".claude").mkdir()
    for name in ("CLAUDE.md", "AGENTS.md"):
        (labelled / name).write_text(f"# Rules\n\n{_line()}\n")
    (labelled / ".claude" / "CLAUDE.md").symlink_to("../AGENTS.md")

    assert main(["setup"]) == 0

    told = [
        line.split(" (")[0]
        for line in capsys.readouterr().out.splitlines()
        if "of no use any more" in line
    ]
    assert told == ["= CLAUDE.md", "= .claude/CLAUDE.md"]
