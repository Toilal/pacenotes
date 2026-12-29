"""A repository whose git folder is kept elsewhere: made with `--separate-git-dir`, or
a submodule. Git lists that folder in place of its main checkout."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
from pathlib import Path

import pytest

from pacenotes import config, files, git, sessions, store
from pacenotes.cli import main
from pacenotes.files import Files

from . import files_repo
from .test_files import _built, _reviewed_and_accepted
from .test_git import git_before_2_31  # noqa: F401

pytestmark = [pytest.mark.spawns, pytest.mark.real_host]

FILES = ["setup", "--files", "--apply"]


@pytest.fixture(params=["repo.git", "store/.git"])
def git_folder(request: pytest.FixtureRequest, tmp_path: Path) -> Path:
    folder = tmp_path / str(request.param)
    folder.parent.mkdir(exist_ok=True)
    return folder


def _track(root: Path, *names: str) -> None:
    for name in names:
        (root / name).write_text("x\n", encoding="utf-8")
    git.run(["add", "--", *names], root)
    git.run(["commit", "--quiet", "-m", "init"], root)


def _apart(tmp_path: Path, folder: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    files_repo.identity(monkeypatch)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "no-global-config"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    root = tmp_path / "re po"
    root.mkdir()
    git.run(["init", "--quiet", "-b", "main", f"--separate-git-dir={folder}"], root)
    _track(root, "code.txt", "more.txt")
    monkeypatch.chdir(root)
    return root


@pytest.fixture
def apart(tmp_path: Path, git_folder: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The main checkout, its git folder in either place git lists differently."""
    return _apart(tmp_path, git_folder, monkeypatch)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    return _apart(tmp_path, tmp_path / "repo.git", monkeypatch)


def _linked(root: Path) -> Path:
    found = root.with_name("tree")
    git.run(["worktree", "add", "--quiet", "-b", "side", str(found)], root)
    return found


@pytest.fixture
def tree(repo: Path) -> Path:
    return _linked(repo)


def _held(folder: Path) -> list[Path]:
    return sorted(folder.rglob("*"))


def test_setup_files_puts_the_issues_in_the_checkout(
    apart: Path, git_folder: Path
) -> None:
    assert main(FILES) == 0

    assert (apart / files.FOLDER).is_dir()
    assert not (git_folder / ".pacenotes").exists()
    assert not (git_folder.parent / ".pacenotes").exists()
    assert main(["new", "bug", "--title", "Lost"]) == 0
    assert Files.at(apart).issue(1).title == "Lost"


def test_an_issue_in_files_is_merged_into_the_checkout(
    apart: Path,
    git_folder: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(FILES) == 0
    git.run(["config", "core.worktree", str(apart)], apart)
    git.run(["add", "--all"], apart)
    git.run(["commit", "--quiet", "-m", "chore: set up"], apart)
    built = _built(apart, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(built, tmp_path, capsys)
    git.run(["config", "--unset", "core.worktree"], apart)
    monkeypatch.chdir(apart)

    assert main(["merge", "1", "--pr", "2", "--method", "squash"]) == 0

    assert (apart / "trips.txt").read_text(encoding="utf-8") == "trips\n"
    assert git.run(["status", "--porcelain"], apart) == ""
    assert not (git_folder / "trips.txt").exists()
    assert not (git_folder.parent / "trips.txt").exists()


def test_a_prototype_is_made_in_the_checkout(apart: Path, git_folder: Path) -> None:
    assert main(["prototype", "12"]) == 0

    assert (apart / ".pacenotes" / "prototype" / "12").is_dir()
    assert not (git_folder / ".pacenotes").exists()
    assert not (git_folder.parent / ".pacenotes").exists()


def test_the_main_checkout_is_listed_by_its_own_path(apart: Path) -> None:
    assert [each.folder for each in sessions.worktrees(apart)] == [apart]
    assert git.main_checkout(apart) == apart


def _hold(at: Path, branch: str) -> sessions.Hold:
    return sessions.Holders(at).of(lambda name: name == branch, list)


def test_who_holds_the_main_checkout_s_issue_is_not_told_where_git_does_not_know_it(
    repo: Path, tree: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude))
    running = {"pid": os.getpid(), "sessionId": "id", "cwd": str(repo), "name": "me"}
    (claude / "sessions" / "me.json").write_text(json.dumps(running), encoding="utf-8")

    unknown = _hold(tree, "main")
    assert unknown.answer == sessions.CANNOT_TELL
    assert "main checkout, whose folder git does not know" in unknown.said()
    assert _hold(tree, "side").folders == (tree,)
    assert _hold(repo, "main").answer == sessions.HELD
    git.run(["config", "core.worktree", str(repo)], repo)
    assert _hold(tree, "main").answer == sessions.HELD


@pytest.mark.parametrize("command", [FILES, ["prototype", "12"]])
def test_a_worktree_that_cannot_tell_the_main_checkout_is_refused(
    apart: Path,
    git_folder: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    command: list[str],
) -> None:
    folder, tree = git_folder, _linked(apart)
    before = _held(folder.parent)
    monkeypatch.chdir(tree)

    assert main(command) == 1

    err = capsys.readouterr().err
    assert f"kept elsewhere, in {folder}" in err
    assert "run this from the main checkout" in err
    assert f"git --git-dir={folder} config core.worktree MAIN_CHECKOUT" in err
    assert _held(folder.parent) == before
    assert not (tree / ".pacenotes").exists()


@pytest.mark.parametrize("extension", [False, True])
def test_the_command_a_refusal_names_lets_the_worktree_through(
    repo: Path,
    tree: Path,
    monkeypatch: pytest.MonkeyPatch,
    extension: bool,
) -> None:
    if extension:
        git.run(["config", "extensions.worktreeConfig", "true"], repo)
    monkeypatch.chdir(tree)
    with pytest.raises(git.GitError) as refused:
        git.main_checkout(tree)

    named = str(refused.value).split("`")[-2]
    command = shlex.split(named.replace("MAIN_CHECKOUT", shlex.quote(str(repo))))
    subprocess.run(command, check=True)

    assert git.main_checkout(tree) == repo
    assert git.top(tree) == tree
    assert main(["prototype", "12"]) == 0
    assert (repo / ".pacenotes" / "prototype" / "12").is_dir()


@pytest.mark.parametrize("named", ["gone", "elsewhere", "tree"])
def test_a_core_worktree_that_is_no_main_checkout_of_the_repository_is_refused(
    repo: Path, tree: Path, tmp_path: Path, named: str
) -> None:
    (tmp_path / "elsewhere").mkdir()
    git.run(["config", "core.worktree", str(tmp_path / named)], repo)

    with pytest.raises(git.GitError, match="kept elsewhere"):
        git.main_checkout(tree)


@pytest.mark.parametrize(
    ("tracked", "gone"),
    [((), ()), (("code.txt", "more.txt"), ("code.txt",)), (("code.txt",), ())],
    ids=["no file tracked", "a file deleted", "every file there"],
)
def test_a_git_folder_in_its_checkout_has_that_one_for_main_checkout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    tracked: tuple[str, ...],
    gone: tuple[str, ...],
) -> None:
    files_repo.identity(monkeypatch)
    root = tmp_path / "inside"
    root.mkdir()
    git.run(["init", "--quiet", "-b", "main"], root)
    git.run(["commit", "--quiet", "--allow-empty", "-m", "init"], root)
    if tracked:
        _track(root, *tracked)
    for name in gone:
        (root / name).unlink()

    assert git.main_checkout(_linked(root)) == root


def _tells_a_submodule_s_main_checkout(repo: Path, tmp_path: Path) -> None:
    parent = tmp_path / "parent"
    git.run(["init", "--quiet", str(parent)], tmp_path)
    allowed = ["-c", "protocol.file.allow=always"]
    git.run([*allowed, "submodule", "--quiet", "add", str(repo), "sub"], parent)
    sub, tree = parent / "sub", tmp_path / "sub-tree"
    git.run(["worktree", "add", "--quiet", "-b", "side", str(tree)], sub)
    shared = parent / ".git" / "modules" / "sub"
    assert not Path(git.run(["config", "core.worktree"], sub).strip()).is_absolute()

    assert git.common(tree) == shared
    assert git.main_checkout(tree) == sub
    assert git.main_checkout(sub) == sub


def test_a_worktree_of_a_submodule_uses_the_checkout_it_names(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _tells_a_submodule_s_main_checkout(repo, tmp_path)
    monkeypatch.chdir(tmp_path / "sub-tree")

    assert main(FILES) == 0

    sub = tmp_path / "parent" / "sub"
    assert (sub / files.FOLDER).is_dir()
    assert not (tmp_path / "parent/.git/modules/sub/.pacenotes").exists()


@pytest.mark.skipif(os.name == "nt", reason="the older git is a shell script")
@pytest.mark.usefixtures("git_before_2_31")
def test_a_worktree_of_a_submodule_uses_the_checkout_it_names_with_an_older_git(
    repo: Path, tmp_path: Path
) -> None:
    _tells_a_submodule_s_main_checkout(repo, tmp_path)


def test_a_worktree_that_cannot_tell_the_main_checkout_reads_its_own_configuration(
    tree: Path,
) -> None:
    file = tree / config.REPO_FILE
    file.parent.mkdir()
    file.write_text("host: files\n", encoding="utf-8")

    assert config.of_repository(tree).get("host") == "files"


@pytest.mark.parametrize("parent_there", [False, True])
def test_issues_in_the_git_folder_are_brought_back_by_the_command_given(
    repo: Path, capsys: pytest.CaptureFixture[str], parent_there: bool
) -> None:
    lost = repo.with_name("repo.git") / files.FOLDER
    git.run(["branch", files.BRANCH, store.first_commit(repo, "start")], repo)
    git.run(["worktree", "add", "--quiet", str(lost), files.BRANCH], repo)
    (lost / "kept.txt").write_text("not committed\n", encoding="utf-8")
    if parent_there:
        (repo / ".pacenotes").mkdir()

    assert main(FILES) == 1

    err = capsys.readouterr().err
    assert f"the issues are in {lost}, in the git folder" in err
    assert not (repo / files.FOLDER).exists()

    subprocess.run(err.split("`")[1], shell=True, check=True, cwd=repo)

    assert not lost.exists()
    assert (repo / files.FOLDER / "kept.txt").is_file()
    (repo / files.FOLDER / "kept.txt").unlink()
    assert main(FILES) == 0
    assert main(["new", "bug", "--title", "Found"]) == 0
