"""The one branch that holds the issues in files or a fork's notes, on real git
repositories: which of the two it holds, and what is refused."""

from __future__ import annotations

from pathlib import Path

import pytest

from pacenotes import config, files, git, notes, store
from pacenotes.cli import main

from . import files_repo
from . import test_contribution as contributing
from . import test_notes as noting

pytestmark = [pytest.mark.spawns, pytest.mark.real_host]

fork = contributing.fork
up = noting.up

NOTES = "holds a fork's notes and configuration, not the issues in files"
ISSUES = "holds the issues in files, not a fork's notes and configuration"
FOREIGN = "is not one pacenotes made"


def _refs(root: Path) -> str:
    return git.run(["for-each-ref"], root)


def _state(root: Path) -> tuple[str, list[str], str]:
    """The refs, the files outside git's folder, and the tracked ones changed."""
    listed = (p.relative_to(root) for p in root.rglob("*"))
    held = sorted(p.as_posix() for p in listed if p.parts[0] != ".git")
    return _refs(root), held, git.run(["status", "--porcelain"], root)


def _start(root: Path, holding: str) -> str:
    """The first commit of a branch holding that, or of one of the user's own."""
    if holding:
        return store.first_commit(root, holding)
    tree = git.run(["rev-parse", "HEAD^{tree}"], root).strip()
    return git.run(["commit-tree", tree, "-m", "mine"], root).strip()


def _branch(root: Path, holding: str, where: str) -> None:
    start = _start(root, holding)
    if where.startswith("on origin"):
        git.run(["push", "--quiet", "origin", f"{start}:{store.HERE}"], root)
        git.run(["update-ref", "-d", store.TRACKED], root)
        if "fetched" in where:
            git.run(["fetch", "--quiet", "origin"], root)
        return
    git.run(["branch", store.BRANCH, start], root)
    if where == "checked out":
        store.add(root, root / store.PLACE)


@pytest.fixture
def code(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A repository with an origin, its configuration keeping the issues in files, not
    set up yet."""
    files_repo.identity(monkeypatch)
    root, origin = tmp_path / "repo", tmp_path / "origin.git"
    git.run(["init", "--quiet", "--bare", str(origin)], tmp_path)
    git.run(["init", "--quiet", "-b", "main", str(root)], tmp_path)
    (root / config.REPO_FILE).parent.mkdir()
    (root / config.REPO_FILE).write_text(
        "host: files\nbase_branch: main\n", encoding="utf-8"
    )
    git.run(["add", "."], root)
    git.run(["commit", "--quiet", "-m", "init"], root)
    git.run(["remote", "add", "origin", str(origin)], root)
    git.run(["push", "--quiet", "origin", "main"], root)
    monkeypatch.chdir(root)
    return root


@pytest.mark.parametrize(
    "command",
    [
        ["next"],
        ["new", "bug", "--title", "Trips"],
        ["setup", "--files"],
        ["setup", "--files", "--apply"],
    ],
)
@pytest.mark.parametrize("where", ["here", "checked out", "on origin, fetched"])
@pytest.mark.parametrize(
    ("holding", "said"), [(store.OF_NOTES, NOTES), ("", FOREIGN)], ids=["notes", "own"]
)
def test_issues_in_files_refuse_a_branch_that_holds_something_else(
    code: Path,
    capsys: pytest.CaptureFixture[str],
    command: list[str],
    where: str,
    holding: str,
    said: str,
) -> None:
    _branch(code, holding, where)
    before = _state(code)

    assert main(command) == 1

    err = capsys.readouterr().err
    place = "on origin" if "origin" in where else "here"
    assert f"the branch pacenotes {place}" in err
    assert said in err
    assert "it is left as it is, rename it" in err
    assert _state(code) == before


@pytest.mark.parametrize("holding", [store.OF_NOTES, ""], ids=["notes", "own"])
def test_a_branch_renamed_in_its_checkout_is_not_read_as_the_issues(
    code: Path, capsys: pytest.CaptureFixture[str], holding: str
) -> None:
    _branch(code, holding, "checked out")
    git.run(["branch", "-m", store.BRANCH, "mine"], code)
    before = _state(code)

    assert main(["next"]) == 1

    err = capsys.readouterr().err
    assert f"{code / store.PLACE} is not the worktree of pacenotes" in err
    assert "move the conflicting folder aside and run `pacenotes setup --files" in err
    assert _state(code) == before


def test_issues_in_files_refuse_a_branch_that_leaves_no_room(
    code: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    git.run(["branch", "pacenotes/mine"], code)
    before = _state(code)

    assert main(["setup", "--files", "--apply"]) == 1

    assert "leaves no room for pacenotes" in capsys.readouterr().err
    assert _state(code) == before


@pytest.mark.parametrize(
    "command",
    [
        ["show", "7"],
        ["set", "7", "--size", "S"],
        ["fork", "set", "next.limit", "9"],
    ],
)
@pytest.mark.parametrize(
    "where", ["here", "checked out", "on origin", "on origin, fetched, out of reach"]
)
@pytest.mark.parametrize(
    ("holding", "said"),
    [(store.OF_ISSUES, ISSUES), ("", FOREIGN)],
    ids=["issues", "own"],
)
def test_a_fork_s_notes_refuse_a_branch_that_holds_something_else(
    fork: Path,
    up: noting.World,
    capsys: pytest.CaptureFixture[str],
    command: list[str],
    where: str,
    holding: str,
    said: str,
) -> None:
    up.labels(may=False)
    origin = fork.parent / "me/r"
    _branch(fork, holding, where)
    if "out of reach" in where:
        git.run(["remote", "set-url", "origin", str(fork / "gone")], fork)
    (_, *before), here, there = _state(fork), _heads(fork), _refs(origin)

    assert main(command) == 1

    err = capsys.readouterr().err
    place = "on origin" if "origin" in where else "here"
    assert f"the branch pacenotes {place}" in err
    assert said in err
    assert "it is left as it is, rename it" in err
    assert ([*_state(fork)[1:]], _heads(fork), _refs(origin)) == (before, here, there)


def _heads(root: Path) -> str:
    return git.run(["for-each-ref", "refs/heads"], root)


def test_a_branch_renamed_on_origin_is_no_longer_in_the_way(
    fork: Path, up: noting.World
) -> None:
    """Its last fetch is still here."""
    up.labels(may=False)
    _branch(fork, "", "on origin, fetched")
    origin = fork.parent / "me/r"
    git.run(["branch", "-m", store.BRANCH, "mine"], origin)

    assert main(["set", "7", "--size", "S"]) == 0

    assert store.holds(store.HERE, origin) == store.OF_NOTES


@pytest.mark.parametrize("where", ["here", "checked out", "on origin, fetched"])
def test_a_configuration_beside_issues_is_not_the_fork_s(
    fork: Path, where: str
) -> None:
    start = store.first_commit(fork, store.OF_ISSUES)
    git.run(["switch", "--quiet", "--detach", start], fork)
    (fork / notes.CONFIG).write_text("next: {limit: 9}\n", encoding="utf-8")
    git.run(["add", notes.CONFIG], fork)
    git.run(["commit", "--quiet", "-m", "copied"], fork)
    made = git.head(fork)
    git.run(["switch", "--quiet", "main"], fork)
    if where.startswith("on origin"):
        git.run(["update-ref", store.TRACKED, made], fork)
    else:
        git.run(["branch", store.BRANCH, made], fork)
    if where == "checked out":
        store.add(fork, fork / store.PLACE)

    assert config.noted_file(fork) is None


def test_the_issues_in_files_are_never_pushed(code: Path) -> None:
    origin = code.parent / "origin.git"
    assert main(["setup", "--files", "--apply"]) == 0
    assert main(["new", "bug", "--title", "Trips"]) == 0
    assert main(["set", "1", "--size", "S"]) == 0

    assert (code / store.PLACE / "issues/1-trips.md").is_file()
    assert _refs(origin).split()[1:] == ["commit", "refs/heads/main"]


@pytest.mark.parametrize("where", ["exclude", "global"])
@pytest.mark.parametrize("rule", ["issues/", "changes/", files.LABELS])
def test_issues_in_files_are_kept_whatever_git_ignores(
    code: Path, monkeypatch: pytest.MonkeyPatch, rule: str, where: str
) -> None:
    files_repo.ignoring(code, rule, where, monkeypatch)
    assert main(["setup", "--files", "--apply"]) == 0
    assert main(["new", "bug", "--title", "Trips"]) == 0
    git.run(["switch", "--quiet", "-c", "bug-1-trips"], code)
    contributing._commit(code, "trips.txt")
    assert main(["pr", "1"]) == 0

    listed = git.run(["ls-tree", "-r", "--name-only", store.BRANCH], code).split()

    kept = ["changes/2/change.md", "issues/1-trips.md", files.LABELS, store.MARK]
    assert listed == kept


@pytest.mark.parametrize("where", ["exclude", "global"])
def test_the_code_s_checkout_obeys_what_git_ignores(
    code: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    where: str,
) -> None:
    files_repo.ignoring(code, "bug.md", where, monkeypatch)

    assert main(["setup", "--files", "--apply"]) == 1

    assert ".pacenotes/templates/bug.md" in capsys.readouterr().err
    committed = ["ls-tree", "-r", "--name-only", "HEAD", ".pacenotes/templates/"]
    assert git.run(committed, code) == ""


def test_issues_pushed_by_hand_are_taken_by_another_clone(
    code: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert main(["setup", "--files", "--apply"]) == 0
    assert main(["new", "bug", "--title", "Trips"]) == 0
    git.run(["push", "--quiet", "origin", "main", store.BRANCH], code)
    other = code.parent / "other"
    git.run(["clone", "--quiet", str(code.parent / "origin.git"), str(other)], code)
    git.run(["switch", "--quiet", "main"], other)
    monkeypatch.chdir(other)

    files.create(other)

    assert files.Files.at(other).issue(1).title == "Trips"


@pytest.mark.parametrize("holding", sorted(store.HELD))
@pytest.mark.parametrize("setting", ["core.autocrlf", "commit.gpgsign"])
def test_the_first_commit_is_the_same_on_every_clone(
    tmp_path: Path,
    holding: str,
    setting: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    made = []
    for name in ("one", "two"):
        root = tmp_path / name
        git.run(["init", "--quiet", str(root)], tmp_path)
        monkeypatch.setenv("GIT_AUTHOR_NAME", name)
        if name == "two":
            git.run(["config", setting, "true"], root)
        made.append(store.first_commit(root, holding))

    assert made[0] == made[1]
    assert store.holds(made[0], root) == holding


@pytest.mark.parametrize(
    ("text", "held"),
    [
        ("holds: notes\n", "notes"),
        ("# kept by pacenotes\r\nholds:  issues\r\n", "issues"),
        ("holds: other\n", ""),
        ("", ""),
    ],
)
def test_what_a_branch_holds_is_read_from_its_file(text: str, held: str) -> None:
    assert store._holding(text) == held
