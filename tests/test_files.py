"""The issues as Markdown files, with no issue tracker: setting them up, where they
are from any worktree, what a file edited by hand or broken does, and how each change
is committed."""

from __future__ import annotations

import errno
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from pacenotes import config, files, git, hosts, store, templates
from pacenotes.acceptance import seal_of
from pacenotes.cli import main
from pacenotes.files import Files
from pacenotes.github import GitHub
from pacenotes.host import HostError
from pacenotes.schema import Label

from . import files_repo

pytestmark = [pytest.mark.spawns, pytest.mark.real_host]

FD_FOLDER = Path(f"/proc/{os.getpid()}/fd")
HAS_HANDLES = FD_FOLDER.is_dir()
needs_handles = pytest.mark.skipif(not HAS_HANDLES, reason="no stable directory handle")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "repo"
    files_repo.made(root, monkeypatch)
    git.run(["remote", "add", "origin", "git@github.com:o/r.git"], root)
    (root / config.REPO_FILE).parent.mkdir(exist_ok=True)
    (root / config.REPO_FILE).write_text("host: files\n", encoding="utf-8")
    monkeypatch.chdir(root)
    return root


def _log(folder: Path) -> list[str]:
    try:
        return git.run(["log", "--format=%s"], folder).splitlines()
    except git.GitError:
        return []


def test_setup_keeps_the_issues_in_files_whatever_the_remote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "repo"
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "t")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "t@example.org")
    root.mkdir()
    git.run(["init", "--quiet", "-b", "main"], root)
    git.run(["commit", "--quiet", "--allow-empty", "-m", "init"], root)
    git.run(["remote", "add", "origin", "git@github.com:o/r.git"], root)
    monkeypatch.chdir(root)

    assert main(["setup", "--files", "--apply"]) == 0

    folder = root / store.PLACE
    assert git.run(["branch", "--show-current"], folder).strip() == store.BRANCH
    assert "host: files" in (root / config.REPO_FILE).read_text(encoding="utf-8")
    assert store.IGNORED in (root / ".gitignore").read_text(encoding="utf-8")
    assert sorted(p.name for p in (root / ".pacenotes/templates").iterdir()) == [
        "bug.md",
        "change_request.md",
        "feature.md",
        "tech.md",
    ]
    assert not (root / ".github").exists()
    assert (
        git.run(["status", "--porcelain", "--", ".gitignore", ".pacenotes"], root) == ""
    )
    assert "status:ready" in (folder / files.LABELS).read_text(encoding="utf-8")
    capsys.readouterr()

    assert main(["new", "bug", "--title", "Trips on the map"]) == 0
    assert "#1 .pacenotes/store/issues/1-trips-on-the-map.md" in capsys.readouterr().out
    assert main(["setup", "--files", "--apply"]) == 0


OWN_LINES = [store.IGNORED, "/.pacenotes/prototype/"]


def _ignoring_build(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A repository whose committed `.gitignore` holds `build/`, not set up yet."""
    root = tmp_path / "repo"
    files_repo.identity(monkeypatch)
    root.mkdir()
    git.run(["init", "--quiet", "-b", "main"], root)
    (root / ".gitignore").write_text("build/\n", encoding="utf-8")
    git.run(["add", ".gitignore"], root)
    git.run(["commit", "--quiet", "-m", "init"], root)
    monkeypatch.chdir(root)
    return root


def _gitignore_history(root: Path) -> str:
    return git.run(["log", "-p", "--format=%s", "--", ".gitignore"], root)


def test_setup_files_leaves_a_gitignore_the_user_is_changing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _ignoring_build(tmp_path, monkeypatch)
    (root / ".gitignore").write_text("build/\nnode_modules/\n", encoding="utf-8")

    assert main(["setup", "--files", "--apply"]) == 0

    out = capsys.readouterr().out
    assert (root / ".gitignore").read_text(
        encoding="utf-8"
    ) == "build/\nnode_modules/\n"
    assert "node_modules" not in _gitignore_history(root)
    assert (
        f"~ .gitignore ({' '.join(OWN_LINES)}) (left as it is: .gitignore has other "
        f"changes, yours to commit; {' '.join(OWN_LINES)} yours to add)"
    ) in out
    status = git.run(["status", "--porcelain", "--untracked-files=all"], root)
    assert ".pacenotes/store" not in status
    assert git.run(["status", "--porcelain", "--", ".gitignore"], root) == (
        " M .gitignore\n"
    )


def test_setup_files_plans_the_gitignore_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _ignoring_build(tmp_path, monkeypatch)

    assert main(["setup", "--files"]) == 0

    planned = [
        line for line in capsys.readouterr().out.splitlines() if ".gitignore (" in line
    ]
    assert planned == [f"+ .gitignore ({' '.join(OWN_LINES)})"]


def test_a_failed_setup_files_leaves_the_gitignore_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _ignoring_build(tmp_path, monkeypatch)
    (root / store.PLACE).mkdir(parents=True)

    assert main(["setup", "--files", "--apply"]) != 0

    assert (root / ".gitignore").read_text(encoding="utf-8") == "build/\n"


def test_setup_files_leaves_what_the_user_staged_of_the_gitignore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _ignoring_build(tmp_path, monkeypatch)
    (root / ".gitignore").write_text("build/\nstaged/\n", encoding="utf-8")
    git.run(["add", ".gitignore"], root)

    assert main(["setup", "--files", "--apply"]) == 0

    staged = git.run(["diff", "--cached", "--no-color", "--", ".gitignore"], root)
    assert "+staged/" in staged
    assert store.IGNORED not in staged
    assert "staged/" not in _gitignore_history(root)


def test_setup_files_writes_both_lines_with_no_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _ignoring_build(tmp_path, monkeypatch)

    assert main(["setup", "--files", "--apply", "--no-commit"]) == 0

    assert (root / ".gitignore").read_text(encoding="utf-8").splitlines() == [
        "build/",
        *OWN_LINES,
    ]


def test_setup_files_commits_both_lines_together(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _ignoring_build(tmp_path, monkeypatch)

    assert main(["setup", "--files", "--apply"]) == 0

    commits = git.run(["log", "--format=%H", "--", ".gitignore"], root).split()
    assert len(commits) == 2
    diff = git.run(
        ["show", "--no-color", "-U0", "--format=", commits[0], "--", ".gitignore"],
        root,
    )
    changed = [
        line
        for line in diff.splitlines()
        if line[:1] in "+-" and not line.startswith(("+++", "---"))
    ]
    assert changed == [f"+{line}" for line in OWN_LINES]
    assert git.run(["status", "--porcelain", "--", ".gitignore"], root) == ""


def test_without_host_files_the_host_is_chosen_as_before(repo: Path) -> None:
    (repo / config.REPO_FILE).write_text("next: {limit: 3}\n", encoding="utf-8")
    config._loaded.clear()

    assert isinstance(hosts.find(None), GitHub)


def test_host_files_is_the_repositorys_to_choose(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    personal = Path.home() / ".pacenotes" / "config.yaml"
    personal.parent.mkdir(parents=True)
    personal.write_text("host: files\n", encoding="utf-8")
    config._loaded.clear()

    with pytest.raises(config.ConfigError, match="the repository's to choose"):
        config.for_checkout()


def _sign_commits(root: Path, tmp_path: Path) -> None:
    key = tmp_path / "key"
    subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True
    )
    signers = tmp_path / "signers"
    public = key.with_suffix(".pub").read_text(encoding="utf-8")
    signers.write_text(f"a@b.c {public}", encoding="utf-8")
    for name, value in {
        "gpg.format": "ssh",
        "user.signingkey": str(key),
        "commit.gpgsign": "true",
        "log.showSignature": "true",
        "gpg.ssh.allowedSignersFile": str(signers),
    }.items():
        git.run(["config", name, value], root)


@pytest.fixture(params=["unsigned", "signed", "shown"])
def history(repo: Path, tmp_path: Path, request: pytest.FixtureRequest) -> Path:
    if request.param != "unsigned":
        _sign_commits(repo, tmp_path)
        if request.param == "signed":
            git.run(["config", "log.showSignature", "false"], repo)
    return repo


def test_a_new_issue_is_one_more_file_numbered_after_the_highest(
    history: Path,
) -> None:
    folder = history / store.PLACE
    files_repo.write(folder, 7, title="Old").rename(folder / "issues/7-old issue.md")
    git.commit(folder, [folder / "issues/7-old issue.md"], "seven")
    (folder / "issues/7-old issue.md").unlink()
    git.commit(folder, [folder / "issues/7-old issue.md"], "seven deleted")

    assert main(["new", "bug", "--title", "Trips", "--priority", "high"]) == 0

    stored = Files(folder)._read(folder / "issues/8-trips.md")
    assert (stored.number, stored.title, stored.state) == (8, "Trips", "open")
    assert {"priority:high", "type:bug"} <= set(stored.labels)
    assert "<!-- pacenotes:template bug -->" in stored.body


@pytest.mark.parametrize("change", [False, True])
def test_allocation_stops_on_history_error(
    repo: Path, monkeypatch: pytest.MonkeyPatch, change: bool
) -> None:
    host = Files.at(repo)
    before = _held(host.folder)
    head = git.head(host.folder)
    run = git.run

    def refused(args: list[str], cwd: Path, **kwargs: bool) -> str:
        if args[0] == "log":
            raise git.GitError("unreadable history")
        return run(args, cwd, **kwargs)

    monkeypatch.setattr(git, "run", refused)
    with pytest.raises(HostError, match="unreadable history"):
        _open_number(host, change)
    assert _held(host.folder) == before
    assert git.head(host.folder) == head


@pytest.mark.parametrize("change", [False, True])
def test_deleted_change_number_stays_reserved(history: Path, change: bool) -> None:
    host = Files.at(history)
    old = host.open_change_request("main", "feat", "Old", "")
    path = host.folder / files.CHANGES / str(old.number) / files.CHANGE
    path.unlink()
    path.parent.rmdir()
    git.commit(host.folder, [path], "delete change")

    assert _open_number(host, change) == old.number + 1


def _open_number(host: Files, change: bool) -> int:
    if change:
        return host.open_change_request("main", "feat", "New", "").number
    return host.open_issue("New", "", []).number


def test_a_file_edited_by_hand_is_read_as_it_is_now(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = repo / store.PLACE
    path = files_repo.write(
        folder,
        3,
        title="Before",
        labels=["status:refine"],
        body=(
            "<!-- pacenotes:section readiness -->\n## Readiness\n\n"
            "- [ ] <!-- pacenotes:check context --> Context\n"
        ),
    )
    assert main(["new", "bug", "--title", "Other"]) == 0
    path.write_text(
        path.read_text(encoding="utf-8")
        .replace("Before", "After")
        .replace("status:refine", "status:ready"),
        encoding="utf-8",
    )
    capsys.readouterr()

    assert main(["show", "3", "--comments", "none"]) == 0
    shown = capsys.readouterr().out
    assert "#3 After (open)" in shown
    assert "next: refine, no acceptance section" in shown
    assert main(["next"]) == 0
    assert "After" in capsys.readouterr().out
    assert main(["check", "3", "context"]) == 0
    text = path.read_text(encoding="utf-8")
    assert "title: After" in text
    assert "- [x] <!-- pacenotes:check context --> Context" in text


@pytest.mark.parametrize(
    ("name", "text", "said"),
    [
        (
            "2-bad.md",
            "---\nnumber: 2\ntitle: [broken\n---\n",
            "2-bad.md cannot be read",
        ),
        ("2-bad.md", "no front matter\n", "2-bad.md has no front matter"),
        ("1-copy.md", None, "are both #1"),
        ("notes.md", "", "notes.md is not named"),
    ],
)
def test_a_file_that_cannot_be_read_is_named_and_nothing_changes(
    repo: Path,
    capsys: pytest.CaptureFixture[str],
    name: str,
    text: str | None,
    said: str,
) -> None:
    folder = repo / store.PLACE
    first = files_repo.write(folder, 1, title="One")
    git.commit(folder, [first], "one")
    (folder / "issues" / name).write_text(
        text if text is not None else first.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    before = _log(folder)
    capsys.readouterr()

    assert main(["next"]) == 1
    assert main(["new", "bug", "--title", "T"]) in (0, 1)

    assert said in capsys.readouterr().err
    if name.endswith("bad.md"):
        assert _log(folder)[1:] == before
    else:
        assert _log(folder) == before


def test_setup_refuses_a_redirected_parent_before_creation(repo: Path) -> None:
    folder = repo / store.PLACE
    git.run(["worktree", "remove", str(folder)], repo)
    elsewhere = repo.parent / "elsewhere"
    folder.parent.rename(elsewhere)
    folder.parent.symlink_to(elsewhere, target_is_directory=True)
    with pytest.raises(HostError, match="link"):
        files.make(repo)
    assert not folder.exists()


def test_a_copy_cannot_use_another_worktrees_index(repo: Path) -> None:
    host = Files.at(repo)
    moved = repo.parent / "moved"
    git.run(["worktree", "move", str(host.folder), str(moved)], repo)
    shutil.copytree(moved, host.folder)
    before = git.head(moved)
    with pytest.raises(HostError, match="setup --files"):
        host.open_issue("Copied", "", [])
    with pytest.raises(HostError, match="setup --files"):
        files.make(repo)
    assert git.head(moved) == before
    assert not git.run(["status", "--porcelain"], moved)


def test_redirected_issues_worktree_is_refused(repo: Path) -> None:
    host = Files.at(repo)
    moved = repo.parent / "moved"
    git.run(["worktree", "move", str(host.folder), str(moved)], repo)
    host.folder.symlink_to(moved, target_is_directory=True)
    with pytest.raises(HostError, match="setup --files"):
        host.open_issue("Redirected", "", [])
    assert not list(moved.rglob("*.md"))


@pytest.mark.parametrize("switch", [["-c", "other"], ["--detach"]])
def test_writes_refuse_a_switched_issues_worktree(
    repo: Path, switch: list[str]
) -> None:
    host = Files.at(repo)
    host.open_issue("One", "original", [])
    folder = host.folder
    git.run(["switch", *switch], folder)
    head = git.head(folder)
    path = folder / "issues/1-one.md"
    original = path.read_bytes()
    with pytest.raises(HostError, match="pacenotes"):
        host.edit_body(1, "changed")
    assert path.read_bytes() == original
    assert git.head(folder) == head
    assert not git.run(["status", "--porcelain"], folder)


def test_foreign_issues_branch_is_refused_even_at_setup(repo: Path) -> None:
    host = Files.at(repo)
    folder = host.folder
    git.run(["worktree", "remove", str(folder)], repo)
    git.run(["init", "-b", store.BRANCH, str(folder)], repo)
    git.run(["commit", "--allow-empty", "-m", "foreign"], folder)
    head = git.head(folder)
    with pytest.raises(HostError, match="setup --files"):
        host.open_issue("Foreign", "", [])
    with pytest.raises(HostError, match="setup --files"):
        files.make(repo)
    assert git.head(folder) == head
    assert not git.run(["status", "--porcelain"], folder)


def test_linked_code_checkout_commits_only_on_issues_branch(repo: Path) -> None:
    tree = repo.parent / "linked"
    git.run(["worktree", "add", "-b", "feature", str(tree)], repo)
    before = git.head(tree)
    host = Files.at(tree)
    issues = git.head(host.folder)
    host.open_issue("Shared", "", [])
    assert git.head(tree) == before
    assert git.head(host.folder) != issues
    assert git.head(host.folder) == git.run(["rev-parse", store.BRANCH], tree).strip()


def test_a_worktree_of_a_branch_reads_and_writes_the_main_checkouts_issues(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    git.run(["add", "--", str(config.REPO_FILE)], repo)
    git.run(["commit", "--quiet", "-m", "files"], repo)
    tree = repo.parent / "tree"
    git.run(["worktree", "add", "--quiet", "-b", "feat-1", str(tree)], repo)
    monkeypatch.chdir(tree)

    assert main(["new", "bug", "--title", "From the tree"]) == 0
    assert main(["set", "1", "--status", "doing"]) == 0

    assert not (tree / store.PLACE).exists()
    folder = repo / store.PLACE
    stored = Files(folder)._read(folder / "issues/1-from-the-tree.md")
    assert "status:doing" in stored.labels


def _tree(repo: Path, config_text: str | None) -> Path:
    """A worktree on a branch of its own, its `.pacenotes/config.yaml` that text, or
    none."""
    tree = repo.parent / "tree"
    git.run(["worktree", "add", "--quiet", "-b", "feat-1", str(tree)], repo)
    if config_text is not None:
        (tree / config.REPO_FILE).parent.mkdir(exist_ok=True)
        (tree / config.REPO_FILE).write_text(config_text, encoding="utf-8")
    return tree


@pytest.mark.parametrize("tree_says", [None, "host: github\n"])
def test_the_main_checkouts_host_files_holds_in_a_worktree_whatever_its_branch(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tree_says: str | None,
) -> None:
    tree = _tree(repo, tree_says)
    monkeypatch.chdir(tree)

    assert isinstance(hosts.find(None), Files)
    assert main(["new", "bug", "--title", "From the tree"]) == 0
    assert main(["show", "1", "--comments", "none"]) == 0
    assert main(["next"]) == 0

    assert "From the tree" in capsys.readouterr().out
    assert (repo / store.PLACE / "issues/1-from-the-tree.md").is_file()


def test_a_checkout_at_home_keeps_its_issues_in_files_in_every_worktree(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("HOME", str(repo))
    assert isinstance(hosts.find(None), Files)
    assert main(["new", "bug", "--title", "At home"]) == 0

    monkeypatch.chdir(_tree(repo, "host: github\n"))
    assert isinstance(hosts.find(None), Files)
    assert main(["show", "1", "--comments", "none"]) == 0
    assert "At home" in capsys.readouterr().out


def test_the_host_a_checkout_at_home_says_decides_for_its_worktrees_once_overridden(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(repo))
    claude = repo / ".claude" / "pacenotes.yaml"
    claude.parent.mkdir()
    claude.write_text("host: github\n", encoding="utf-8")
    (repo / config.REPO_FILE).write_text("host: gitlab\n", encoding="utf-8")
    git.run(["remote", "set-url", "origin", "git@code.example.org:o/r.git"], repo)
    assert isinstance(hosts.find(None), GitHub)

    monkeypatch.chdir(_tree(repo, "host: files\n"))
    assert isinstance(hosts.find(None), GitHub)


def test_setup_files_in_a_worktree_names_the_file_whose_host_decides(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("HOME", str(repo))
    (repo / config.REPO_FILE).write_text("host: gitlab\n", encoding="utf-8")
    claude = repo / ".claude" / "pacenotes.yaml"
    claude.parent.mkdir()
    claude.write_text("host: github\n", encoding="utf-8")
    monkeypatch.chdir(_tree(repo, None))

    assert main(["setup", "--files"]) == 1

    said = "host: github, set in ~/.claude/pacenotes.yaml, decides for every worktree"
    assert f"the main checkout {repo}: {said}" in capsys.readouterr().err


def test_config_shows_in_a_worktree_the_host_in_force(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    tree = _tree(repo, "host: github\nnext: {limit: 2}\n")
    monkeypatch.chdir(tree)
    capsys.readouterr()

    assert main(["config", "host"]) == 0
    assert main(["config", "next.limit"]) == 0

    assert capsys.readouterr().out == "files\n2\n"


def test_a_broken_main_checkout_file_is_named_from_a_worktree(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (repo / config.REPO_FILE).write_text("host: [\n", encoding="utf-8")
    tree = _tree(repo, "host: files\n")
    monkeypatch.chdir(tree)

    assert main(["show", "1"]) == 1

    assert (
        f"the main checkout {repo}: .pacenotes/config.yaml" in capsys.readouterr().err
    )


def test_a_worktree_tells_the_host_when_the_main_checkout_does_not(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (repo / config.REPO_FILE).write_text("next: {limit: 3}\n", encoding="utf-8")
    tree = _tree(repo, "host: files\n")

    monkeypatch.chdir(repo)
    assert isinstance(hosts.find(None), GitHub)
    monkeypatch.chdir(tree)
    assert isinstance(hosts.find(None), Files)


@pytest.mark.parametrize(
    ("main_says", "tree_says", "base"),
    [
        ("host: files\nbase_branch: main\n", "base_branch: feat-1\n", "main"),
        ("base_branch: main\n", "host: files\nbase_branch: feat-1\n", "feat-1"),
    ],
)
def test_base_branch_comes_from_the_file_that_says_host(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    main_says: str,
    tree_says: str,
    base: str,
) -> None:
    (repo / config.REPO_FILE).write_text(main_says, encoding="utf-8")
    tree = _tree(repo, tree_says)
    monkeypatch.chdir(tree)

    found = hosts.find(None)

    assert isinstance(found, Files)
    assert found.settings().default_branch == base


@pytest.mark.parametrize(
    ("main_says", "done"),
    [("host: github\n", False), ("host: files\n", True), (None, True)],
)
def test_setup_files_in_a_worktree_holds_unless_the_main_checkout_says_another_host(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    main_says: str | None,
    done: bool,
) -> None:
    root = tmp_path / "repo"
    files_repo.identity(monkeypatch)
    root.mkdir()
    git.run(["init", "--quiet", "-b", "main"], root)
    git.run(["commit", "--quiet", "--allow-empty", "-m", "init"], root)
    git.run(["remote", "add", "origin", "git@github.com:o/r.git"], root)
    if main_says is not None:
        (root / config.REPO_FILE).parent.mkdir()
        (root / config.REPO_FILE).write_text(main_says, encoding="utf-8")
    tree = _tree(root, None)
    monkeypatch.chdir(tree)

    assert main(["setup", "--files", "--apply", "--no-commit"]) == (0 if done else 1)

    if done:
        assert isinstance(hosts.find(None), Files)
    else:
        err = capsys.readouterr().err
        said = "host: github, set in .pacenotes/config.yaml, decides"
        assert f"the main checkout {root}: {said}" in err
        assert not (root / store.PLACE).exists()
        assert not (tree / config.REPO_FILE).exists()


def test_checks_says_the_files_run_none(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = repo / store.PLACE
    files_repo.write(folder, 1, title="One", body="Closes")
    files_repo.change(folder, 2, head="feat-1", body="Closes #1", closes=[1])

    assert main(["checks", "1"]) == 0

    assert "change request #2: Files runs no checks" in capsys.readouterr().out


def test_two_issues_opened_at_once_get_two_numbers(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    host = Files(repo / store.PLACE)
    highest = Files._highest

    def slow(self: Files) -> int:
        found = highest(self)
        time.sleep(0.3)
        return found

    monkeypatch.setattr(Files, "_highest", slow)
    opened: list[int] = []
    runs = [
        threading.Thread(
            target=lambda t=t: opened.append(host.open_issue(t, "", []).number)
        )
        for t in ("One", "Two")
    ]
    for run in runs:
        run.start()
    for run in runs:
        run.join()

    assert sorted(opened) == [1, 2]


def test_each_change_is_one_commit_of_the_issues_branch_alone(repo: Path) -> None:
    folder = repo / store.PLACE
    host = Files(folder)
    opened = host.open_issue("One", "Body", ["type:bug"])
    (repo / "staged.txt").write_text("mine", encoding="utf-8")
    git.run(["add", "staged.txt"], repo)
    head = git.head(repo)
    before = _log(folder)

    host.label(opened.number, add=["size:S"])

    assert _log(folder) == ["issue 1: labels +size:S", *before]
    touched = git.run(["show", "--format=", "--name-only", "HEAD"], folder).split()
    assert touched == ["issues/1-one.md"]
    assert git.head(repo) == head
    assert git.run(["diff", "--cached", "--name-only"], repo).split() == ["staged.txt"]


def test_the_files_link_nothing_and_their_settings_are_gits(repo: Path) -> None:
    host = Files(repo / store.PLACE)
    addresses = host.links()

    assert addresses.home == ""
    assert addresses.file("a" * 40, "src/a.py", 3) == ""
    assert host.settings().default_branch == "main"
    assert host.has_commit(git.head(repo))
    assert not host.has_commit("f" * 40)


def test_a_folder_in_the_way_of_the_issues_worktree_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "t")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "t@example.org")
    root.mkdir()
    git.run(["init", "--quiet", "-b", "main"], root)
    (root / store.PLACE).mkdir(parents=True)

    with pytest.raises(HostError, match="is not the worktree of pacenotes"):
        files.create(root)


def _hooks_folder(repo: Path) -> Path:
    hooks = Path(git.run(["rev-parse", "--git-path", "hooks"], repo).strip())
    return hooks if hooks.is_absolute() else repo / hooks


def _refusing_hooks(hooks: Path, *names: str) -> Path:
    """Hooks that leave a mark when they run, then refuse; the mark's folder."""
    hooks.mkdir(parents=True, exist_ok=True)
    marks = hooks.parent / "marks"
    marks.mkdir(exist_ok=True)
    for name in names:
        hook = hooks / name
        hook.write_text(f"#!/bin/sh\ntouch {marks / name}\nexit 1\n", encoding="utf-8")
        hook.chmod(0o755)
    return marks


ISSUE_HOOKS = [
    "pre-commit",
    "prepare-commit-msg",
    "commit-msg",
    "post-commit",
    "reference-transaction",
]


@pytest.mark.parametrize("hook", ISSUE_HOOKS)
def test_the_codes_commit_hooks_do_not_run_on_the_issues_branch(
    repo: Path, hook: str
) -> None:
    marks = _refusing_hooks(_hooks_folder(repo), hook)
    folder = repo / store.PLACE

    Files(folder).open_issue("One", "", [])

    assert _log(folder)[0] == "issue 1: opened, One"
    assert git.run(["status", "--porcelain"], folder) == ""
    assert list(marks.iterdir()) == []


def test_hooks_named_by_the_repositorys_hooks_path_do_not_run_on_the_issues(
    repo: Path,
) -> None:
    husky = repo / ".husky"
    marks = _refusing_hooks(husky, *ISSUE_HOOKS)
    git.run(["config", "core.hooksPath", str(husky)], repo)
    folder = repo / store.PLACE

    Files(folder).open_issue("One", "", [])

    assert _log(folder)[0] == "issue 1: opened, One"
    assert list(marks.iterdir()) == []


@pytest.mark.parametrize("hook", ["pre-commit", "prepare-commit-msg", "commit-msg"])
def test_the_codes_own_commits_keep_their_hooks(repo: Path, hook: str) -> None:
    _refusing_hooks(_hooks_folder(repo), hook)
    (repo / "code.txt").write_text("x", encoding="utf-8")

    with pytest.raises(git.GitError):
        git.commit(repo, [repo / "code.txt"], "code")


def test_the_codes_checkout_hook_does_not_run_when_the_issues_worktree_is_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    files_repo.identity(monkeypatch)
    git.run(["init", "--quiet", "-b", "main"], root)
    git.run(["commit", "--quiet", "--allow-empty", "-m", "start"], root)
    marks = _refusing_hooks(
        _hooks_folder(root), "post-checkout", "reference-transaction"
    )

    files.create(root)

    assert list(marks.iterdir()) == []
    assert (root / store.PLACE).is_dir()


def test_issues_cut_at_a_limit_are_the_newest(repo: Path) -> None:
    folder = repo / store.PLACE
    for number in range(1, 5):
        files_repo.write(folder, number, title="map", body="trips on the map")

    found = Files(folder).issues(words="map", limit=2)

    assert [issue.number for issue in found] == [4, 3]


@pytest.mark.parametrize("change", ["rename", "delete"])
def test_a_label_renamed_or_deleted_is_written_whole_or_not_at_all(
    repo: Path, change: str
) -> None:
    folder = repo / store.PLACE
    host = Files(folder)
    host.put_label(Label("Bug", "ff0000", ""))
    first = files_repo.write(folder, 1, labels=["Bug"])
    second = files_repo.write(folder, 2, labels=["Bug", "size:S"])
    git.commit(folder, [first, second], "issues")
    broken = folder / "issues/3-broken.md"
    broken.write_text("no front matter\n", encoding="utf-8")
    before, labels = _log(folder), (folder / files.LABELS).read_text(encoding="utf-8")

    def changed() -> None:
        if change == "rename":
            host.rename_label("Bug", Label("type:bug", "d73a4a", ""))
        else:
            host.delete_label("Bug")

    with pytest.raises(HostError, match=r"3-broken\.md has no front matter"):
        changed()

    assert (_log(folder), (folder / files.LABELS).read_text(encoding="utf-8")) == (
        before,
        labels,
    )
    broken.unlink()
    changed()
    touched = git.run(["show", "--format=", "--name-only", "HEAD"], folder).split()
    assert sorted(touched) == ["issues/1-issue.md", "issues/2-issue.md", files.LABELS]
    assert _log(folder)[1:] == before
    assert "Bug" not in host._read(second).labels


def test_the_issues_branch_starts_with_a_commit_saying_what_it_holds(
    repo: Path,
) -> None:
    folder = repo / store.PLACE

    roots = git.run(["rev-list", "--max-parents=0", store.BRANCH], repo).split()
    held = git.run(["ls-tree", "--name-only", store.BRANCH], repo).split()

    assert len(roots) == 1
    assert held == [store.MARK]
    assert git.file_at(store.BRANCH, store.MARK, repo) == "holds: issues\n"
    with pytest.raises(git.GitError):
        git.run(["merge-base", "main", store.BRANCH], repo)
    assert _log(folder) == ["pacenotes: the issues"]


def test_link_runs_without_change_requests(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = repo / store.PLACE
    body = "<!-- pacenotes:section specs -->\n## Specs\n\nIn `README.md`.\n"
    files_repo.write(folder, 1, title="One", body=body)

    assert main(["link", "1"]) == 0

    assert "#1: no link to add in the issue" in capsys.readouterr().out
    assert Files(folder)._read(folder / "issues/1-issue.md").body == body


@pytest.mark.parametrize("blocker", [1, 9])
def test_an_issue_waits_only_on_another_that_exists(repo: Path, blocker: int) -> None:
    folder = repo / store.PLACE
    host = Files(folder)
    host.open_issue("One", "", [])
    host.open_issue("Two", "", [])
    before = _log(folder)

    with pytest.raises(HostError, match=f"#1 cannot wait on #{blocker}"):
        host.wait_on(1, add=[blocker])

    assert _log(folder) == before
    host.wait_on(1, add=[2])
    assert host.issue(1).waits_on == ("#2",)


def test_setup_files_refuses_a_configuration_that_is_not_a_mapping(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (repo / config.REPO_FILE).write_text("- host\n", encoding="utf-8")

    assert main(["setup", "--files", "--apply"]) == 1

    assert "must be a mapping of keys" in capsys.readouterr().err
    assert (repo / config.REPO_FILE).read_text(encoding="utf-8") == "- host\n"


def test_setup_files_from_a_worktree_leaves_the_folder_out_of_the_main_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    main_checkout = tmp_path / "repo"
    main_checkout.mkdir()
    files_repo.identity(monkeypatch)
    git.run(["init", "--quiet", "-b", "main"], main_checkout)
    git.run(["commit", "--quiet", "--allow-empty", "-m", "start"], main_checkout)
    tree = tmp_path / "tree"
    git.run(["worktree", "add", "--quiet", "-b", "feat-1", str(tree)], main_checkout)

    files.create(tree)

    assert (main_checkout / store.PLACE).is_dir()
    status = git.run(["status", "--porcelain", "--untracked-files=all"], main_checkout)
    assert status == ""


def test_setup_files_makes_again_a_folder_deleted_by_hand(repo: Path) -> None:
    folder = repo / store.PLACE
    Files(folder).open_issue("One", "", [])
    shutil.rmtree(folder)

    files.create(repo)

    assert Files(folder).issue(1).title == "One"


def _worktrees(root: Path) -> list[str]:
    listed = git.run(["worktree", "list", "--porcelain"], root).splitlines()
    return [line for line in listed if line.startswith("worktree ")]


def _code(root: Path, monkeypatch: pytest.MonkeyPatch, origin: bool) -> Path:
    """A repository whose issues are in files, set up as `setup --files` does, with no
    origin or a bare one beside it."""
    files_repo.identity(monkeypatch)
    root.mkdir()
    git.run(["init", "--quiet", "-b", "main"], root)
    git.run(["commit", "--quiet", "--allow-empty", "-m", "init"], root)
    if origin:
        bare = root.parent / "origin.git"
        git.run(["init", "--quiet", "--bare", str(bare)], root)
        git.run(["remote", "add", "origin", str(bare)], root)
        git.run(["push", "--quiet", "-u", "origin", "main"], root)
        git.run(["remote", "set-head", "origin", "main"], root)
    monkeypatch.chdir(root)
    assert main(["setup", "--files", "--apply"]) == 0
    if origin:
        git.run(["push", "--quiet", "origin", "main"], root)
    return root


def _built(
    root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> Path:
    """Issue #1 built on its branch, in a worktree, its change request recorded."""
    acceptance = tmp_path / "acceptance.md"
    acceptance.write_text("When x, then y.\n", encoding="utf-8")
    assert main(["new", "feature", "--title", "Trips", "--size", "S"]) == 0
    assert main(["section", "1", "--fill", f"acceptance={acceptance}"]) == 0
    assert main(["check", "1", "--all", "--ready"]) == 0
    assert main(["set", "1", "--status", "doing"]) == 0
    tree = tmp_path / "tree"
    git.run(["worktree", "add", "--quiet", "-b", "feat-1-trips", str(tree)], root)
    monkeypatch.chdir(tree)
    (tree / "trips.txt").write_text("trips\n", encoding="utf-8")
    git.run(["add", "trips.txt"], tree)
    git.run(["commit", "--quiet", "-m", "feat: trips"], tree)
    capsys.readouterr()
    assert main(["pr", "1"]) == 0
    out = capsys.readouterr().out
    assert "change request #2 opened as a draft, closing #1" in out
    pushed = git.has_remote(root)
    assert ("feat-1-trips: not pushed, the repository has no remote" in out) != pushed
    return tree


def test_a_files_review_refuses_another_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    git.run(["switch", "-c", "another"], tree)
    report = tmp_path / "review.json"
    report.write_text("[]")
    for action in (
        ["brief", str(report), "--commit", f"{git.head(root)}...{git.head(tree)}"],
        ["pass", str(report)],
    ):
        assert main(["review", "1", *action]) == 1
        assert "source branch `feat-1-trips`" in capsys.readouterr().err
    assert not Files(root / store.PLACE).change_request(2).comments


def _reviewed_and_accepted(
    tree: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    *,
    found: bool = False,
) -> None:
    """AC-1 proved, and a review whose one pass found nothing, or one major defect."""
    defect = {
        "criticality": "major",
        "pre_existing": False,
        "file": "trips.txt",
        "line": 1,
        "title": "Wrong trips",
        "problem": "p",
        "scenario": "s",
        "consequence": "c",
    }
    assert main(["ac", "1", "AC-1", "--proof", "tests/test_x.py::test_y"]) == 0
    native = tmp_path / "native.json"
    native.write_text("[]", encoding="utf-8")
    span = f"{git.merge_base('main', tree)}...{git.head(tree)}"
    assert main(["review", "1", "brief", str(native), "--commit", span]) == 0
    capsys.readouterr()
    assert main(["review", "1", "--json"]) == 0
    opened = json.loads(capsys.readouterr().out)["opened"]["id"]
    told = tmp_path / "told.json"
    told.write_text(
        json.dumps({"brief": opened, "findings": [defect] * found, "reopened": {}}),
        encoding="utf-8",
    )
    assert main(["review", "1", "pass", str(told)]) == 0
    capsys.readouterr()


@pytest.mark.parametrize("method", ["squash", "merge", "rebase"])
def test_an_issue_goes_from_new_to_merge_with_no_remote_and_only_git(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    method: str,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    ran: list[str] = []
    started = subprocess.Popen

    class Recorded(started):  # type: ignore[misc,valid-type]
        def __init__(self, args: list[str], *rest: object, **given: object) -> None:
            ran.append(Path(args[0]).name)
            super().__init__(args, *rest, **given)

    monkeypatch.setattr(subprocess, "Popen", Recorded)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    folder = root / store.PLACE
    change = Files(folder)._one_change(2)
    assert (change.branch, change.base, change.closes, change.draft) == (
        "feat-1-trips",
        "main",
        [1],
        True,
    )
    _reviewed_and_accepted(tree, tmp_path, capsys)
    review = Files(folder).change_request(2).comments
    assert [c.body.startswith("<!-- pacenotes:review -->") for c in review] == [True]

    assert main(["merge", "1", "--method", method]) == 0

    out = capsys.readouterr().out
    assert "main: nothing pushed nor pulled, the repository has no remote" in out
    assert f"change request #2 merged ({method})" in out
    assert "#1 closed, -status:doing" in out
    assert (root / "trips.txt").read_text(encoding="utf-8") == "trips\n"
    subjects = git.run(["log", "--format=%s", "main"], root).splitlines()
    assert (
        subjects[0]
        == {
            "squash": "feat: trips (change request 2)",
            "merge": "Merge branch 'feat-1-trips'",
            "rebase": "feat: trips",
        }[method]
    )
    merged = Files(folder)._one_change(2)
    assert (merged.state, merged.draft) == ("merged", False)
    assert Files(folder).issue(1).state == "closed"
    assert set(ran) == {"git"}


@pytest.mark.parametrize("held", ["no review", "review", "criteria", "behind"])
def test_merge_with_the_files_keeps_its_gates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    held: str,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    if held != "no review":
        _reviewed_and_accepted(tree, tmp_path, capsys, found=held == "review")
    if held == "criteria":
        assert main(["ac", "1", "AC-1", "--reset"]) == 0
    if held == "behind":
        git.run(["commit", "--quiet", "--allow-empty", "-m", "later"], root)
    before = git.head(root)
    capsys.readouterr()

    assert main(["merge", "1"]) == 1

    said = {
        "no review": "is not reviewed clean: no pass, on change request #2",
        "review": "is not reviewed clean: F1 open",
        "criteria": "is not accepted",
        "behind": "lacks 1 commit of main",
    }[held]
    assert said in capsys.readouterr().err
    assert git.head(root) == before
    assert Files(root / store.PLACE)._one_change(2).state == "open"
    assert Files(root / store.PLACE).issue(1).state == "open"


GATES_OFF = "acceptance: false\nreview: {mode: none}\n"


@pytest.mark.parametrize("target", [True, False], ids=["target", "branch alone"])
def test_the_gates_turned_off_on_the_local_base_branch_hold_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    target: bool,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)

    def turn_off(where: Path) -> None:
        with (where / config.REPO_FILE).open("a", encoding="utf-8") as out:
            out.write(GATES_OFF)
        git.run(["commit", "--quiet", "-am", "chore: fewer gates"], where)
        config._loaded.clear()

    if target:
        turn_off(root)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    if not target:
        turn_off(tree)
    assert main(["show", "1"]) == 0
    assert "next: merge, review turned off" in capsys.readouterr().out

    assert main(["merge", "1"]) == (0 if target else 1)

    said = capsys.readouterr()
    if target:
        assert "#1 review: Turned off by the configuration." in said.out
        assert "#1 acceptance: turned off by the configuration" in said.out
    else:
        assert "turns off the review main asks for" in said.err
    state = Files(root / store.PLACE)._one_change(2).state
    assert state == ("merged" if target else "open")


@pytest.mark.parametrize("hide_handles", [False, True])
def test_with_an_origin_the_branch_and_the_base_are_pushed(
    hide_handles: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    bare = tmp_path / "origin.git"
    assert git.run(["rev-parse", "feat-1-trips"], bare) == git.run(
        ["rev-parse", "HEAD"], tree
    )
    _reviewed_and_accepted(tree, tmp_path, capsys)

    if hide_handles:
        is_dir = Path.is_dir
        monkeypatch.setattr(
            Path, "is_dir", lambda path: path.parent != FD_FOLDER and is_dir(path)
        )
    assert main(["merge", "1", "--method", "squash"]) == 0

    out = capsys.readouterr().out
    assert (
        git.run(["log", "-1", "--format=%s", "main"], bare).strip()
        == "feat: trips (change request 2)"
    )
    if hide_handles or not HAS_HANDLES:
        assert "not deleted on origin: cannot verify push destination" in out
        assert git.resolve("refs/heads/feat-1-trips", bare) == git.head(tree)
    else:
        assert "feat-1-trips deleted on origin" in out
        with pytest.raises(git.GitError):
            git.run(["rev-parse", "--verify", "refs/heads/feat-1-trips"], bare)


@pytest.mark.parametrize("method", ["squash", "merge"])
def test_a_merge_pushed_to_origin_names_none_of_the_files_numbers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    method: str,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    brief = tmp_path / "brief.md"
    brief.write_text("Trips are listed.\n", encoding="utf-8")
    assert main(["pr", "1", "--fill", f"brief={brief}"]) == 0
    assert "Closes #1" in Files(root / store.PLACE).change_request(2).body
    _reviewed_and_accepted(tree, tmp_path, capsys)

    assert main(["merge", "1", "--method", method]) == 0

    message = git.run(["log", "-1", "--format=%B", "main"], tmp_path / "origin.git")
    assert "Trips are listed." in message
    assert re.search(r"#\d", message) is None
    assert Files(root / store.PLACE).issue(1).state == "closed"


def test_the_issues_branch_names_none_of_its_numbers_as_the_hosts_do(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    assert main(["merge", "1", "--method", "squash"]) == 0
    out = capsys.readouterr().out
    folder = root / store.PLACE
    host = Files(folder)
    (review,) = host.change_request(2).comments
    host.edit_comment(review, "edited")
    host.delete_comment(host.change_request(2).comments[0])

    subjects = _log(folder)

    assert [s for s in subjects if re.search(r"#\d", s)] == []
    for subject in (
        "issue 1: opened, Trips",
        "issue 1: labels +status:doing -status:ready",
        "change request 2: opened, feat-1-trips",
        "change request 2: comment",
        "change request 2: comment edited",
        "change request 2: comment deleted",
        "change request 2: merged (squash)",
    ):
        assert subject in subjects
    assert "change request #2 merged (squash)" in out
    assert "#1 closed" in out


def test_a_merge_with_the_base_checked_out_nowhere_uses_a_worktree_of_its_own(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    git.run(["switch", "--quiet", "-c", "elsewhere"], root)
    listed = _worktrees(root)

    assert main(["merge", "1", "--method", "merge"]) == 0

    assert git.run(["log", "-1", "--format=%s", "main"], root).startswith("Merge")
    assert _worktrees(root) == listed


@pytest.mark.parametrize("method", ["merge", "squash", "rebase"])
@pytest.mark.parametrize(
    "local", ["trips.txt", "trips.txt/local", "parent", "unrelated"]
)
def test_offline_merge_preserves_ignored_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    method: str,
    local: str,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    host = Files.at(tree)
    if local == "parent":
        (tree / local).mkdir()
        git.run(["mv", "trips.txt", "parent/file"], tree)
        git.run(["commit", "-m", "move"], tree)
    with (root / ".git/info/exclude").open("a") as out:
        out.write("\ntrips.txt\nunrelated\nparent\n")
    path = root / local
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(b"private\x00content")
    before = git.head(root)
    index = git.run(["write-tree"], root)
    if local == "unrelated":
        host.merge(2, method)
        assert host.state(2) == "merged"
        assert (root / "trips.txt").read_text() == "trips\n"
    else:
        with pytest.raises(HostError, match="overwritten"):
            host.merge(2, method)
        assert git.head(root) == before
        assert git.run(["write-tree"], root) == index
        assert host.state(2) == "open"
        assert host.issue(1).state == "open"
    assert path.read_bytes() == b"private\x00content"


@pytest.mark.parametrize("method", ["merge", "squash"])
def test_offline_merge_checks_the_result_of_diverging_branches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, method: str
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(tree)], root)
    (tree / "settings").write_text("incoming")
    git.run(["add", "settings"], tree)
    git.run(["commit", "-m", "settings"], tree)
    git.run(["commit", "--allow-empty", "-m", "diverge"], root)
    host = Files.at(tree)
    host.open_change_request("main", "other", "Settings", "")
    with (root / ".git/info/exclude").open("a") as out:
        out.write("\nsettings\n")
    (root / "settings").write_text("local")
    before = git.head(root)
    with pytest.raises(HostError, match="overwritten"):
        host.merge(1, method)
    assert git.head(root) == before
    assert (root / "settings").read_text() == "local"
    assert host.state(1) == "open"
    (root / "settings").unlink()
    host.merge(1, method)
    assert (root / "settings").read_text() == "incoming"
    assert host.state(1) == "merged"


@pytest.mark.skipif(os.name == "nt", reason="POSIX filenames")
@pytest.mark.parametrize("filename", [b"local\rname", b"local\xffname"])
def test_offline_merge_checks_literal_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, filename: bytes
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(tree)], root)
    name = os.fsdecode(filename)
    (tree / name).write_text("incoming")
    git.run(["add", name], tree)
    git.run(["commit", "-m", "settings"], tree)
    with (root / ".git/info/exclude").open("a") as out:
        out.write("\nlocal*\n")
    (root / name).write_text("mine")
    host = Files.at(tree)
    host.open_change_request("main", "other", "Settings", "")
    with pytest.raises(HostError, match="overwritten"):
        host.merge(1, "merge")
    assert (root / name).read_text() == "mine"


@pytest.mark.parametrize("case", ["divergent", "ignored", "hook", "strategy"])
def test_offline_merge_preserves_base_configuration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(tree)], root)
    (tree / "settings").write_text("incoming")
    git.run(["add", "settings"], tree)
    git.run(["commit", "-m", "settings"], tree)
    if case not in ("ignored", "strategy"):
        git.run(["commit", "--allow-empty", "-m", "diverge"], root)
    with (root / ".git/info/exclude").open("a") as out:
        out.write("\nsettings\n.local-hooks\n")
    host = Files.at(tree)
    host.open_change_request("main", "other", "Settings", "")
    if case == "hook":
        git.run(["config", "core.hooksPath", ".local-hooks"], root)
        hook = root / ".local-hooks/pre-merge-commit"
        hook.parent.mkdir()
        (root / ".merge-freeze").touch()
        with (root / ".git/info/exclude").open("a") as out:
            out.write(".merge-freeze\n")
        hook.write_text(
            "#!/bin/sh\ntest ! -f .merge-freeze || { echo blocked >&2; exit 1; }\n"
        )
        hook.chmod(0o755)
        before = git.head(root)
        with pytest.raises(HostError, match="blocked"):
            host.merge(1, "merge")
        assert git.head(root) == before
        assert host.state(1) == "open"
        return
    if case == "strategy":
        git.run(["config", "pull.twohead", "ours"], root)
    else:
        git.run(["config", "branch.main.mergeOptions", "-s ours"], root)
    if case in ("ignored", "strategy"):
        (root / "settings").write_text("mine")
    host.merge(1, "merge")
    assert git.holds(git.head(root), git.head(tree), root)
    if case in ("ignored", "strategy"):
        assert (root / "settings").read_text() == "mine"
    else:
        assert not (root / "settings").exists()


@pytest.mark.parametrize("operation", ["merge", "cherry-pick", "revert", "none"])
def test_offline_merge_preserves_base_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(tree)], root)
    git.run(["commit", "--allow-empty", "-m", "incoming"], tree)
    host = Files.at(tree)
    host.open_change_request("main", "other", "Other", "")
    before = git.head(root)
    if operation == "none":
        git.run(["update-ref", "ORIG_HEAD", git.head(tree)], root)
        host.merge(1, "merge")
        assert git.resolve("ORIG_HEAD", root) == before
        return
    if operation == "merge":
        git.run(["merge", "--no-commit", "--no-ff", "-s", "ours", "other"], root)
        marker = "MERGE_HEAD"
    else:
        marker = "CHERRY_PICK_HEAD" if operation == "cherry-pick" else "REVERT_HEAD"
        git.run(["update-ref", marker, git.head(tree)], root)
    assert not git.dirty(root)
    with pytest.raises(HostError, match=marker):
        host.merge(1, "merge")
    assert git.head(root) == before
    assert git.resolve(marker, root) == git.head(tree)
    assert host.state(1) == "open"


@pytest.mark.parametrize(
    "case",
    ["diverged", "linear", "policy", "empty", "alternate", "bare", "unset", "shared"],
)
def test_offline_merge_uses_base_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(tree)], root)
    git.run(["commit", "--allow-empty", "-m", "incoming"], tree)
    git.run(["config", "extensions.worktreeConfig", "true"], root)
    if case != "linear":
        git.run(["commit", "--allow-empty", "-m", "diverge"], root)
    git.run(["config", "user.useConfigOnly", "true"], root)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    git.run(["switch", "--detach"], root)
    local = tmp_path / "local"
    git.run(["worktree", "add", str(local), "main"], root)
    identity = tmp_path / "identity"
    if case in ("policy", "empty", "alternate"):
        value = "" if case == "empty" else "false"
        identity.write_text(f"[user]\n    useConfigOnly = {value}\n")
        monkeypatch.setenv("EMAIL", "local@example.org")
    elif case == "bare":
        git.run(["config", "user.useConfigOnly", "false"], root)
        identity.write_text("[user]\n    useConfigOnly\n")
        monkeypatch.setenv("EMAIL", "local@example.org")
    elif case == "unset":
        git.run(["config", "--unset", "user.useConfigOnly"], root)
        monkeypatch.setenv("EMAIL", "local@example.org")
        only_preview = tmp_path / "policy"
        only_preview.write_text("[user]\n    useConfigOnly = true\n")
        git.run(
            [
                "config",
                "includeIf.gitdir:**/worktrees/pacenotes-preview-*.path",
                str(only_preview),
            ],
            root,
        )
    else:
        if case == "shared":
            git.run(["config", "user.email", "shared@example.org"], root)
        identity.write_text("[user]\n    email = local@example.org\n")
    git.run(
        ["config", "--worktree", "includeIf.onbranch:main.path", str(identity)], local
    )
    monkeypatch.delenv("GIT_COMMITTER_EMAIL")
    if case == "alternate":
        alternate = tmp_path / "alternate"
        alternate.write_text("[user]\n    useConfigOnly = true\n")
        monkeypatch.setenv("GIT_CONFIG", str(alternate))
    if case == "bare":
        before = git.head(local)
        with pytest.raises(git.GitError):
            files._check_offline_merge(local, "main", before, git.head(tree), "merge")
        assert git.head(local) == before
        return
    files._merged_by_git(tree, "main", git.head(tree), "merge", "Merge", "", 1)
    assert git.run(["log", "-1", "--format=%ce"], local).strip() == "local@example.org"


def test_offline_merge_previews_branch_rename_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    (root / "old").mkdir()
    (root / "old/anchor").write_text("anchor")
    git.run(["add", "old"], root)
    git.run(["commit", "-m", "original directory"], root)
    tree = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(tree)], root)
    (tree / "old/incoming").write_text("incoming")
    git.run(["add", "old/incoming"], tree)
    git.run(["commit", "-m", "incoming"], tree)
    git.run(["mv", "old", "new"], root)
    git.run(["commit", "-m", "rename directory"], root)
    git.run(["config", "merge.directoryRenames", "false"], root)
    settings = tmp_path / "main.conf"
    settings.write_text("[merge]\n    directoryRenames = true\n")
    git.run(["config", "includeIf.onbranch:main.path", str(settings)], root)
    (root / "new/incoming").write_text("local")
    with (root / ".git/info/exclude").open("a") as out:
        out.write("\n/new/incoming\n")
    host = Files.at(tree)
    host.open_change_request("main", "other", "Other", "")
    with pytest.raises(HostError, match="overwritten"):
        host.merge(1, "merge")
    assert (root / "new/incoming").read_text() == "local"
    assert host.state(1) == "open"


@pytest.mark.parametrize("method", ["merge", "squash", "rebase"])
def test_remote_candidate_can_replace_its_own_generated_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, method: str
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    (root / ".gitignore").write_text("generated.txt\n")
    git.run(["add", ".gitignore"], root)
    git.run(["commit", "-m", "ignore generated"], root)
    git.run(["push", "origin", "main"], root)
    tree = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(tree)], root)
    (tree / "generated.txt").write_text("incoming")
    git.run(["add", "-f", "generated.txt"], tree)
    git.run(["commit", "-m", "incoming"], tree)
    host = Files.at(tree)
    host.open_change_request("main", "other", "Other", "")
    hook = root / ".git/hooks/post-checkout"
    hook.write_text(
        "#!/bin/sh\ngit symbolic-ref -q HEAD || echo generated >generated.txt\n"
    )
    hook.chmod(0o755)
    host.merge(1, method)
    assert (root / "generated.txt").read_text() == "incoming"
    assert host.state(1) == "merged"


@pytest.mark.parametrize("trouble", ["dirty", "conflict"])
def test_a_merge_git_cannot_make_changes_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    trouble: str,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    if trouble == "dirty":
        (root / ".gitignore").write_text("changed\n", encoding="utf-8")
    else:
        (root / "trips.txt").write_text("other\n", encoding="utf-8")
        git.run(["add", "trips.txt"], root)
        git.run(["commit", "--quiet", "-m", "other trips"], root)
    before = git.head(root)
    capsys.readouterr()

    assert main(["merge", "1", "--method", "merge", "--force"]) == 1

    said = "has changes not committed" if trouble == "dirty" else "cannot be merged"
    assert said in capsys.readouterr().err
    assert git.head(root) == before
    if trouble == "conflict":
        assert not git.dirty(root)
    assert Files(root / store.PLACE)._one_change(2).state == "open"


@pytest.mark.parametrize("method", ["squash", "merge"])
def test_a_merge_with_an_issue_file_unreadable_refuses_before_git_merges(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    method: str,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    folder = root / store.PLACE
    broken = folder / "issues/3-broken.md"
    broken.write_text("---\nnumber: [\n---\n", encoding="utf-8")
    before = git.head(root)
    capsys.readouterr()

    assert main(["merge", "1", "--method", method]) == 1

    assert "3-broken.md" in capsys.readouterr().err
    assert git.head(root) == before
    assert Files(folder)._one_change(2).state == "open"


def _behind(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    *,
    origin: bool,
    conflict: bool = False,
) -> tuple[Path, Path]:
    """The base, which allows a branch behind it, and that branch, a commit behind."""
    root = _code(tmp_path / "repo", monkeypatch, origin=origin)
    (root / ".pacenotes/config.yaml").write_text(
        "host: files\nbase_branch: main\nmerge: {up_to_date: false}\n",
        encoding="utf-8",
    )
    git.run(["commit", "--quiet", "-am", "allow a branch behind"], root)
    if origin:
        git.run(["push", "--quiet", "origin", "main"], root)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    name = "trips.txt" if conflict else "other.txt"
    (root / name).write_text("other\n", encoding="utf-8")
    git.run(["add", name], root)
    git.run(["commit", "--quiet", "-m", "other"], root)
    if origin:
        git.run(["push", "--quiet", "origin", "main"], root)
    capsys.readouterr()
    return root, tree


@pytest.mark.parametrize("origin", [False, True])
@pytest.mark.parametrize("method", ["squash", "merge"])
def test_files_merge_a_branch_behind_its_base_once_it_allows_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    method: str,
    origin: bool,
) -> None:
    root, _ = _behind(tmp_path, monkeypatch, capsys, origin=origin)

    assert main(["merge", "1", "--method", method]) == 0

    assert (
        "change request #2 up-to-date check: turned off by the configuration "
        "(it lacks 1 commit of main)" in capsys.readouterr().out
    )
    assert (root / "trips.txt").is_file()
    assert (root / "other.txt").is_file()
    assert Files(root / store.PLACE)._one_change(2).state == "merged"


@pytest.mark.parametrize("origin", [False, True])
@pytest.mark.parametrize(
    ("method", "conflict"), [("squash", True), ("merge", True), ("rebase", False)]
)
def test_files_name_the_update_skill_for_a_branch_git_cannot_merge_as_it_is(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    method: str,
    conflict: bool,
    origin: bool,
) -> None:
    root, _ = _behind(tmp_path, monkeypatch, capsys, origin=origin, conflict=conflict)
    before = git.head(root)

    assert main(["merge", "1", "--method", method]) == 1

    err = capsys.readouterr().err
    assert "cannot be merged into main" in err
    assert "The `pacenotes:update` skill brings it up to date with main" in err
    assert git.head(root) == before
    assert not git.dirty(root)


def test_files_name_no_update_for_a_merge_a_hook_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root, _ = _behind(tmp_path, monkeypatch, capsys, origin=False)
    hook = root / ".git/hooks/pre-merge-commit"
    hook.write_text("#!/bin/sh\necho no >&2\nexit 1\n")
    hook.chmod(0o755)

    assert main(["merge", "1", "--method", "merge"]) == 1

    err = capsys.readouterr().err
    assert "cannot be merged into main" in err
    assert "pacenotes:update" not in err


def test_a_squash_of_a_branch_behind_is_finished_by_running_it_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root, tree = _behind(tmp_path, monkeypatch, capsys, origin=False)
    with monkeypatch.context() as failed:
        _record_fails(failed)
        assert main(["merge", "1", "--method", "squash"]) == 1
    assert "disk full" in capsys.readouterr().err
    (root / "trips.txt").write_text("changed since\n", encoding="utf-8")
    git.run(["commit", "--quiet", "-am", "trips changed"], root)
    merged = git.head(root)

    assert Files.at(tree).behind(2) == 0
    assert main(["merge", "1", "--method", "squash"]) == 0

    assert git.head(root) == merged
    assert Files(root / store.PLACE)._one_change(2).state == "merged"


def _record_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    """The change request cannot be recorded merged, once git has merged it."""
    saved = Files._save_change

    def failing(
        self: Files, change: files._Change, message: str, *rest: object
    ) -> None:
        if message.startswith("merged"):
            raise HostError("disk full")
        saved(self, change, message, *rest)  # type: ignore[arg-type]

    monkeypatch.setattr(Files, "_save_change", failing)


def test_files_merge_commits_even_with_no_commit_configured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    git.run(["config", "branch.main.mergeOptions", "--no-commit"], root)
    before, source = git.head(root), git.head(tree)
    host = Files.at(tree)

    host.merge(2, "merge")

    assert git.run(["show", "-s", "--format=%P"], root).strip() == f"{before} {source}"
    assert not git.dirty(root)
    assert host.state(2) == "merged"
    assert host.issue(1).state == "closed"


@pytest.mark.parametrize("method", ["merge", "rebase"])
@pytest.mark.parametrize("origin", [False, True])
def test_files_merge_rejects_success_without_the_source(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    method: str,
    origin: bool,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=origin)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    before = git.head(root)
    host = Files.at(tree)
    run = git.run

    def skipped(args: list[str], cwd: Path, **kwargs: bool) -> str:
        if args[0] == "merge":
            return ""
        return run(args, cwd, **kwargs)

    monkeypatch.setattr(git, "run", skipped)
    with pytest.raises(HostError, match="does not contain"):
        host.merge(2, method)

    assert git.head(root) == before
    assert host.state(2) == "open"
    assert host.issue(1).state == "open"
    if origin:
        assert git.resolve("refs/heads/main", tmp_path / "origin.git") == before


@pytest.mark.parametrize(
    ("first", "again"), [("squash", "merge"), ("merge", "squash"), ("rebase", "squash")]
)
def test_a_merge_stopped_after_git_merged_is_finished_by_running_it_again(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    first: str,
    again: str,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    folder = root / store.PLACE
    with monkeypatch.context() as failed:
        _record_fails(failed)
        assert main(["merge", "1", "--method", first]) == 1
    assert "disk full" in capsys.readouterr().err
    merged = git.head(root)
    assert Files(folder)._one_change(2).state == "open"
    assert Files(folder).behind(2) == 0

    assert main(["merge", "1", "--method", again]) == 0

    assert git.head(root) == merged
    assert Files(folder)._one_change(2).state == "merged"
    assert Files(folder).issue(1).state == "closed"


@pytest.mark.parametrize("moved", [False, True])
def test_a_squash_stopped_after_git_is_still_seen_once_the_base_came_into_the_branch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    moved: bool,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    folder = root / store.PLACE
    with monkeypatch.context() as failed:
        _record_fails(failed)
        assert main(["merge", "1", "--method", "squash"]) == 1
    if moved:
        (root / "later.txt").write_text("later\n", encoding="utf-8")
        git.run(["add", "later.txt"], root)
        git.run(["commit", "--quiet", "-m", "feat: later"], root)
    merged = git.head(root)
    git.run(["merge", "--quiet", "--no-edit", "main"], tree)
    assert Files(folder).behind(2) == 0

    assert main(["merge", "1", "--method", "squash"]) == 0

    assert git.head(root) == merged
    assert Files(folder)._one_change(2).state == "merged"


def test_a_squash_stopped_after_git_of_a_branch_behind_its_base_is_finished(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    git.run(["commit", "--quiet", "--allow-empty", "-m", "feat: before"], root)
    (root / "b.txt").write_text("b\n", encoding="utf-8")
    git.run(["add", "b.txt"], root)
    git.run(["commit", "--quiet", "-m", "feat: b"], root)
    folder = root / store.PLACE
    with monkeypatch.context() as failed:
        _record_fails(failed)
        assert main(["merge", "1", "--method", "squash", "--force"]) == 1
    merged = git.head(root)

    assert main(["merge", "1", "--method", "squash", "--force"]) == 0

    assert git.head(root) == merged
    assert Files(folder)._one_change(2).state == "merged"


def test_only_a_squash_of_this_change_request_is_its_merge(repo: Path) -> None:
    git.run(["switch", "--quiet", "-c", "feat-1"], repo)
    git.run(["commit", "--quiet", "--allow-empty", "-m", "feat: one"], repo)
    git.run(["switch", "--quiet", "main"], repo)
    for subject in ("feat: x (change request 12)", "feat: y (change request 3)"):
        git.run(["commit", "--quiet", "--allow-empty", "-m", subject], repo)

    assert [files._holds(repo, "main", "feat-1", n) for n in (2, 3, 12)] == [
        False,
        True,
        True,
    ]


@pytest.mark.parametrize(
    ("line", "later"), [(9, "line nine\n"), (2, "line other\n"), (2, "line 2\n")]
)
def test_a_squash_stopped_after_git_is_seen_once_the_base_changed_its_files_since(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    line: int,
    later: str,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    lines = [f"line {n}\n" for n in range(10)]
    (root / "a.txt").write_text("".join(lines), encoding="utf-8")
    git.run(["add", "a.txt"], root)
    git.run(["commit", "--quiet", "-m", "feat: a"], root)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    lines[2] = "line two\n"
    (tree / "a.txt").write_text("".join(lines), encoding="utf-8")
    git.run(["commit", "--quiet", "-am", "feat: line two"], tree)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    folder = root / store.PLACE
    with monkeypatch.context() as failed:
        _record_fails(failed)
        assert main(["merge", "1", "--method", "squash"]) == 1
    lines[line] = later
    (root / "a.txt").write_text("".join(lines), encoding="utf-8")
    git.run(["commit", "--quiet", "-am", "feat: later"], root)
    later = git.head(root)
    assert Files(folder).behind(2) == 0

    assert main(["merge", "1", "--method", "squash"]) == 0

    assert git.head(root) == later
    assert not git.dirty(root)
    squash_msg = git.run(["rev-parse", "--git-path", "SQUASH_MSG"], root).strip()
    assert not (root / squash_msg).exists()
    assert Files(folder)._one_change(2).state == "merged"


def test_a_squash_stopped_after_git_takes_what_the_branch_gained_since(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    folder = root / store.PLACE
    with monkeypatch.context() as failed:
        _record_fails(failed)
        assert main(["merge", "1", "--method", "squash"]) == 1
    git.run(["merge", "--quiet", "--no-edit", "main"], tree)
    (tree / "fix.txt").write_text("fix\n", encoding="utf-8")
    git.run(["add", "fix.txt"], tree)
    git.run(["commit", "--quiet", "-m", "fix: trips"], tree)

    assert main(["merge", "1", "--method", "squash"]) == 0

    assert (root / "fix.txt").read_text(encoding="utf-8") == "fix\n"
    assert Files(folder)._one_change(2).state == "merged"


@pytest.mark.parametrize("method", ["squash", "merge"])
def test_a_refused_push_leaves_the_base_and_running_merge_again_merges_and_records(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    method: str,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    bare = tmp_path / "origin.git"
    hook = _refusing(bare)
    published = git.resolve("main", bare)
    before = git.head(root)
    folder = root / store.PLACE

    assert main(["merge", "1", "--method", method]) == 1

    err = capsys.readouterr().err
    assert "origin refused the push of main" in err
    assert "main is left as it was and nothing is recorded" in err
    assert git.head(root) == before
    assert git.resolve("main", bare) == published
    assert Files(folder)._one_change(2).state == "open"
    assert Files(folder).issue(1).state == "open"
    assert git.resolve("feat-1-trips", bare)

    hook.unlink()
    assert main(["merge", "1", "--method", method]) == 0

    assert git.resolve("main", bare) == git.head(root) != published
    assert (root / "trips.txt").read_text(encoding="utf-8") == "trips\n"
    assert Files(folder)._one_change(2).state == "merged"
    assert Files(folder).issue(1).state == "closed"


def _refusing(bare: Path) -> Path:
    """Origin refuses every push, until the hook returned is removed."""
    hook = bare / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho refused >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    return hook


@pytest.mark.parametrize("method", ["squash", "merge"])
def test_a_refused_push_is_merged_again_on_origin_s_base_once_it_moved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    method: str,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    bare = tmp_path / "origin.git"
    hook = _refusing(bare)
    assert main(["merge", "1", "--method", method]) == 1
    hook.unlink()
    other = tmp_path / "other"
    git.run(["clone", "--quiet", "-b", "main", str(bare), str(other)], tmp_path)
    git.run(["commit", "--quiet", "--allow-empty", "-m", "feat: other"], other)
    git.run(["push", "--quiet", "origin", "main"], other)
    capsys.readouterr()

    assert main(["merge", "1", "--method", method]) == 1
    assert "lacks 1 commit of main" in capsys.readouterr().err
    git.run(["merge", "--quiet", "--no-edit", "origin/main"], tree)
    assert main(["merge", "1", "--method", method]) == 0

    subjects = git.run(["log", "--format=%s", "main"], bare).splitlines()
    assert "feat: other" in subjects
    assert git.resolve("main", bare) == git.head(root)
    assert Files(root / store.PLACE)._one_change(2).state == "merged"


def test_the_change_request_template_of_the_files_is_the_one_pr_fills(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    template = root / ".pacenotes/templates/change_request.md"
    template.write_text("## What it does\n\nCloses #\n", encoding="utf-8")
    git.run(["commit", "--quiet", "-am", "our template"], root)

    _built(root, tmp_path, monkeypatch, capsys)

    assert "pacenotes:section" not in Files(root / store.PLACE)._one_change(2).body
    assert main(["template", "pr"]) == 0
    assert "## What it does" in capsys.readouterr().out
    kinds = [p.name for p in templates.issue_templates(root, templates.FILES_LAYOUT)]
    assert "change_request.md" not in kinds


def test_a_change_request_that_cannot_be_opened_leaves_no_folder(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = repo / store.PLACE
    files_repo.write(folder, 1, title="One")
    host = Files(folder)

    def broken(path: Path, text: str) -> None:
        raise HostError("disk full")

    monkeypatch.setattr(host, "_write", broken)
    with pytest.raises(HostError, match="disk full"):
        host.open_change_request("main", "feat-1", "One", "Closes #1")

    assert not (folder / files.CHANGES / "2").exists()
    assert Files(folder).issue(1).title == "One"


def _index_lock(folder: Path) -> Path:
    """The lock that keeps git from staging or committing in the issues' worktree."""
    return folder / git.run(["rev-parse", "--git-path", "index.lock"], folder).strip()


def _commented(folder: Path) -> None:
    """Issue #1, and its change request #2 with one comment, all committed."""
    first = files_repo.write(folder, 1, title="One")
    change = files_repo.change(folder, 2, head="feat-1", comments=[("t", "Hello")])
    git.commit(folder, [first, change, change.parent / "1.md"], "issues")


def _held(folder: Path) -> dict[str, bytes]:
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file() and path.name != ".git"
    }


WRITERS = {
    "edit": lambda host: host.edit_body(1, "Changed"),
    "label": lambda host: host.label(1, add=["size:S"]),
    "labels": lambda host: host.put_label(Label("Bug", "ff0000", "")),
    "open": lambda host: host.open_issue("Two", "Body", []),
    "change": lambda host: host.edit_change_request(2, body="Closes #1"),
    "comment": lambda host: host.comment(2, "Again"),
    "edit comment": lambda host: host.edit_comment(
        host.change_request(2).comments[0], "Edited"
    ),
    "delete comment": lambda host: host.delete_comment(
        host.change_request(2).comments[0]
    ),
}


@pytest.mark.parametrize("failing", ["staging", "commit"])
@pytest.mark.parametrize("writer", sorted(WRITERS))
def test_a_change_whose_commit_fails_leaves_the_issues_as_they_were(
    repo: Path, monkeypatch: pytest.MonkeyPatch, writer: str, failing: str
) -> None:
    folder = repo / store.PLACE
    _commented(folder)
    before, log = _held(folder), _log(folder)
    if failing == "staging":
        _index_lock(folder).write_text("", encoding="utf-8")
    else:
        run = git.run

        def refused(args: list[str], cwd: Path, **kwargs: bool) -> str:
            if "commit" in args:
                raise git.GitError("disk full")
            return run(args, cwd, **kwargs)

        monkeypatch.setattr(git, "run", refused)

    with pytest.raises(HostError) as raised:
        WRITERS[writer](Files(folder))

    said = str(raised.value)
    assert "so nothing is changed; run the command again" in said
    assert "written but not committed" not in said
    assert _held(folder) == before
    assert _log(folder) == log
    monkeypatch.undo()
    _index_lock(folder).unlink(missing_ok=True)
    assert git.run(["status", "--porcelain"], folder) == ""


def test_a_change_interrupted_once_committed_is_kept(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = repo / store.PLACE
    first = files_repo.write(folder, 1, title="One")
    git.commit(folder, [first], "one")
    commit = git.commit

    def interrupted(*args: object, **kwargs: bool) -> bool:
        commit(*args, **kwargs)  # type: ignore[arg-type]
        raise KeyboardInterrupt

    monkeypatch.setattr(git, "commit", interrupted)

    with pytest.raises(KeyboardInterrupt):
        Files(folder).edit_body(1, "Changed")

    monkeypatch.undo()
    assert Files(folder)._read(first).body == "Changed"
    assert _log(folder)[0] == "issue 1: body"
    assert git.run(["status", "--porcelain"], folder) == ""


def test_a_change_whose_files_cannot_be_put_back_names_them(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = repo / store.PLACE
    first = files_repo.write(folder, 1, title="One")
    git.commit(folder, [first], "one")
    _index_lock(folder).write_text("", encoding="utf-8")
    host = Files(folder)
    write = host._write

    def once(path: Path, data: bytes) -> None:
        monkeypatch.setattr(host, "_write", _refused)
        write(path, data)

    def _refused(path: Path, data: bytes) -> None:
        raise OSError("read-only file system")

    monkeypatch.setattr(host, "_write", once)

    with pytest.raises(HostError, match=r"not committed .*1-issue\.md cannot be put"):
        host.edit_body(1, "Changed")

    assert host._read(first).body == "Changed"


def test_a_command_whose_change_cannot_be_committed_says_nothing_changed(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = repo / store.PLACE
    first = files_repo.write(folder, 1, title="One", labels=["status:ready"])
    git.commit(folder, [first], "one")
    lock = _index_lock(folder)
    lock.write_text("", encoding="utf-8")
    capsys.readouterr()

    assert main(["set", "1", "--status", "doing"]) == 1

    assert "so nothing is changed; run the command again" in capsys.readouterr().err
    assert Files(folder).issue(1).labels == ("status:ready",)
    lock.unlink()
    assert main(["set", "1", "--status", "doing"]) == 0
    assert Files(folder).issue(1).labels == ("status:doing",)


def test_a_merge_whose_record_cannot_be_committed_records_it_when_run_again(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    folder = root / store.PLACE
    lock = _index_lock(folder)
    merged_by_git = files._merged_by_git

    def locked_after(*args: object) -> str:
        pushed = merged_by_git(*args)  # type: ignore[arg-type]
        lock.write_text("", encoding="utf-8")
        return pushed

    with monkeypatch.context() as failed:
        failed.setattr(files, "_merged_by_git", locked_after)
        assert main(["merge", "1", "--method", "squash"]) == 1
    err = capsys.readouterr().err
    assert "main holds the merge, pushed when there is an origin, but change " in err
    assert "#2 is not recorded merged" in err
    assert "run again records it, without merging again" in err
    merged = git.head(root)
    assert Files(folder)._one_change(2).state == "open"
    assert Files(folder).issue(1).state == "open"
    lock.unlink()

    assert main(["merge", "1", "--method", "squash"]) == 0

    assert git.head(root) == merged
    assert Files(folder)._one_change(2).state == "merged"
    assert Files(folder).issue(1).state == "closed"
    assert git.run(["status", "--porcelain"], folder) == ""
    assert "change request 2: merged (squash)" in _log(folder)


def test_a_squash_merges_a_base_the_checkout_has_only_from_origin(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    git.run(["switch", "--quiet", "-c", "elsewhere"], root)
    git.run(["branch", "--quiet", "-D", "main"], root)

    assert main(["merge", "1", "--method", "squash"]) == 0

    bare = tmp_path / "origin.git"
    assert (
        git.run(["log", "-1", "--format=%s", "main"], bare)
        == "feat: trips (change request 2)\n"
    )


def test_only_named_issues_are_checked_for_closure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = Files(tmp_path)
    for n in range(1, 21):
        files_repo.write(tmp_path, n, title="Example")
    files_repo.change(tmp_path, 21, head="topic", body="Closes #1 and closes #99")
    checked = []
    original = files.closes

    def counted(body: str, number: int) -> bool:
        checked.append(number)
        return original(body, number)

    monkeypatch.setattr(files, "closes", counted)
    assert host.issue(1).closed_by == (21,)
    assert checked == [1]


def test_issue_disappears_before_recording(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    folder = root / store.PLACE
    before = git.head(root)
    original = Files._all

    def remove_issue(host: Files):
        if git.head(root) != before:
            (folder / "issues/1-trips.md").unlink()
        return original(host)

    monkeypatch.setattr(Files, "_all", remove_issue)
    assert main(["merge", "1", "--method", "merge"]) != 0
    err = capsys.readouterr().err
    assert "holds the merge" in err
    assert "closing issues changed" in err
    assert Files(folder)._one_change(2).state == "open"


def test_the_merge_closes_the_issues_the_description_closes_as_edited_by_hand(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    folder = root / store.PLACE
    assert main(["new", "feature", "--title", "Other"]) == 0
    assert (
        main(["section", "3", "--fill", f"acceptance={tmp_path / 'acceptance.md'}"])
        == 0
    )
    path = folder / files.CHANGES / "2" / files.CHANGE
    path.write_text(path.read_text() + "Closes #3\n")
    before = git.head(root)
    assert main(["merge", "1", "--method", "merge"]) != 0
    assert "#3 is not accepted" in capsys.readouterr().err
    assert git.head(root) == before
    assert Files(folder).issue(3).state == "open"

    assert main(["ac", "3", "AC-1", "--proof", "tests/test_x.py::test_y"]) == 0
    assert main(["merge", "1", "--method", "merge"]) == 0
    assert [Files(folder).issue(n).state for n in (1, 3)] == ["closed", "closed"]
    path.write_text(path.read_text().replace("Closes #3", ""))
    assert Files(folder)._one_change(2).closes == [1, 3]


@pytest.mark.parametrize("when", ["removed", "before_git", "after_git"])
def test_changed_closing_set(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    when: str,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    folder = root / store.PLACE
    assert main(["new", "feature", "--title", "Other"]) == 0
    path = folder / files.CHANGES / "2" / files.CHANGE
    if when == "removed":
        Files(folder).edit_change_request(2, body="Closes #1\nCloses #3\n")
        path.write_text(path.read_text().replace("Closes #3", ""))
        assert main(["merge", "1", "--method", "merge"]) == 0
        assert Files(folder).issue(3).state == "open"
        return

    before = git.head(root)
    target, name = (
        (files, "_merged_by_git") if when == "after_git" else (Files, "behind")
    )
    original = getattr(target, name)

    def edit(*args, **kwargs):
        result = original(*args, **kwargs)
        path.write_text(path.read_text() + "Closes #3\n")
        return result

    monkeypatch.setattr(target, name, edit)
    assert main(["merge", "1", "--method", "merge"]) != 0
    assert "closing issues changed" in capsys.readouterr().err
    assert (git.head(root) != before) == (when == "after_git")
    assert Files(folder)._one_change(2).state == "open"
    assert [Files(folder).issue(n).state for n in (1, 3)] == ["open", "open"]


def test_the_merge_leaves_an_issue_already_closed_as_it_was(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    folder = root / store.PLACE
    files_repo.write(folder, 3, title="Done", state="closed")
    git.commit(folder, [folder], "#3 closed", hooks=False)
    before = (folder / "issues/3-issue.md").read_text(encoding="utf-8")
    path = folder / files.CHANGES / "2" / files.CHANGE
    path.write_text(path.read_text(encoding="utf-8") + "Closes #3\n", encoding="utf-8")

    assert main(["merge", "1", "--method", "merge"]) == 0

    assert (folder / "issues/3-issue.md").read_text(encoding="utf-8") == before


def test_a_merge_into_another_branch_than_the_default_closes_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    folder = root / store.PLACE
    assert main(["new", "feature", "--title", "Stacked"]) == 0
    git.run(["branch", "feat-0-below"], root)
    git.run(["branch", "feat-1-above"], root)
    files_repo.change(folder, 2, head="feat-1-above", base="feat-0-below")
    git.commit(
        folder,
        [folder / files.CHANGES],
        "change request 2: opened, feat-1-above",
        hooks=False,
    )
    Files(folder).edit_change_request(2, body="Closes #1\n")

    Files(folder).merge(2, "merge")

    assert Files(folder)._one_change(2).state == "merged"
    assert Files(folder).issue(1).state == "open"


def test_a_remote_not_named_origin_is_still_pushed_to_and_refused_by_name(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    bare = tmp_path / "other.git"
    git.run(["init", "--quiet", "--bare", str(bare)], root)
    git.run(["remote", "add", "other", str(bare)], root)
    assert main(["new", "feature", "--title", "Trips"]) == 0
    tree = tmp_path / "tree"
    git.run(["worktree", "add", "--quiet", "-b", "feat-1-trips", str(tree)], root)
    monkeypatch.chdir(tree)
    git.run(["commit", "--quiet", "--allow-empty", "-m", "feat: trips"], tree)

    assert main(["pr", "1"]) == 1

    assert "origin" in capsys.readouterr().err


@pytest.mark.parametrize("main_checkout_on", ["feat-9-other", "feat-1-trips"])
def test_with_no_remote_change_requests_go_into_the_branch_setup_wrote(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    main_checkout_on: str,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    assert config.at(root).get("base_branch") == "main"
    assert main(["new", "feature", "--title", "Trips"]) == 0
    git.run(["switch", "--quiet", "-c", main_checkout_on], root)
    if main_checkout_on == "feat-1-trips":
        tree = root
    else:
        tree = tmp_path / "tree"
        git.run(["worktree", "add", "--quiet", "-b", "feat-1-trips", str(tree)], root)
    monkeypatch.chdir(tree)
    git.run(["commit", "--quiet", "--allow-empty", "-m", "feat: trips"], tree)

    assert main(["pr", "1"]) == 0

    assert Files(root / store.PLACE)._one_change(2).base == "main"


CONVENTIONAL = """#!/bin/sh
grep -qE '^(feat|fix|docs|Merge)' "$1" || { echo "not conventional" >&2; exit 1; }
"""


@pytest.mark.parametrize("method", ["squash", "merge", "rebase"])
def test_a_merge_passes_a_commit_hook_that_checks_the_convention(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    method: str,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    hook = root / ".git" / "hooks" / "commit-msg"
    hook.write_text(CONVENTIONAL, encoding="utf-8")
    hook.chmod(0o755)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    git.run(["commit", "--quiet", "--allow-empty", "-m", "fix: trips again"], tree)
    _reviewed_and_accepted(tree, tmp_path, capsys)

    assert main(["merge", "1", "--method", method]) == 0

    subject = git.run(["log", "-1", "--format=%s", "main"], root).strip()
    assert (
        subject
        == {
            "squash": "feat: trips (change request 2)",
            "merge": "Merge branch 'feat-1-trips'",
            "rebase": "fix: trips again",
        }[method]
    )


def test_a_squash_of_signed_commits_shown_with_their_signature_keeps_their_subject(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    _sign_commits(root, tmp_path)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)

    assert main(["merge", "1", "--method", "squash"]) == 0

    subject = git.run(["log", "-1", "--no-show-signature", "--format=%s", "main"], root)
    assert subject == "feat: trips (change request 2)\n"


@pytest.fixture
def bare_clone_off_its_head(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A bare clone whose `HEAD` is `develop`, its worktrees `aa` on `feat` and `zz`
    on `other`, none on `develop`: the one commands run in is `zz`."""
    files_repo.identity(monkeypatch)
    source = tmp_path / "source"
    source.mkdir()
    git.run(["init", "--quiet", "-b", "develop"], source)
    git.run(["commit", "--quiet", "--allow-empty", "-m", "init"], source)
    bare = tmp_path / "repo.git"
    git.run(["clone", "--quiet", "--bare", str(source), str(bare)], tmp_path)
    for name, branch in (("aa", "feat"), ("zz", "other")):
        git.run(
            ["worktree", "add", "--quiet", "-b", branch, str(tmp_path / name)], bare
        )
    monkeypatch.chdir(tmp_path / "zz")
    return tmp_path / "zz"


def test_setup_files_in_a_bare_clone_names_its_head_branch_as_base_branch(
    bare_clone_off_its_head: Path,
) -> None:
    assert main(["setup", "--files", "--apply", "--no-commit"]) == 0

    written = config.at(bare_clone_off_its_head).get("base_branch")
    assert written == "develop"


def test_the_files_of_a_bare_clone_tell_its_head_branch_for_the_default_one(
    bare_clone_off_its_head: Path,
) -> None:
    files.create(bare_clone_off_its_head)
    host = Files(files.folder_of(bare_clone_off_its_head), bare_clone_off_its_head)

    assert host.settings().default_branch == "develop"


def _sealed_as(tree: Path, number: int = 1) -> dict[str, str] | None:
    return seal_of(Files(tree.parent / "repo" / store.PLACE).issue(number).body)


def test_a_criterion_changed_after_its_seal_holds_the_merge_until_sealed_again(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    folder = root / store.PLACE
    sealed = _sealed_as(tree)
    assert sealed is not None
    assert list(sealed) == ["AC-1"]
    _reviewed_and_accepted(tree, tmp_path, capsys)
    assert _sealed_as(tree) == sealed
    body = Files(folder).issue(1).body
    Files(folder).edit_body(1, body.replace("When x, then y.", "When x, then z."))
    capsys.readouterr()

    assert main(["merge", "1"]) == 1
    err = capsys.readouterr().err
    assert "changed since their seal: AC-1 reworded" in err
    assert "`pacenotes seal 1` once the criteria changed are approved" in err

    assert main(["ac", "1"]) == 0
    assert "seal: changed since, AC-1 reworded" in capsys.readouterr().out
    assert main(["show", "1", "--comments", "none"]) == 0
    assert "seal: changed since, AC-1 reworded" in capsys.readouterr().out

    assert main(["seal", "1"]) == 0
    assert "criteria sealed, AC-1, taking in AC-1 reworded" in capsys.readouterr().out
    assert main(["ac", "1"]) == 0
    assert "seal: the criteria match it" in capsys.readouterr().out

    assert main(["merge", "1"]) == 0
    assert Files(folder).issue(1).state == "closed"


def test_a_fill_of_the_criteria_keeps_their_seal_whatever_the_file_holds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    sealed = _sealed_as(tree)
    forged = tmp_path / "forged.md"
    forged.write_text(
        "When x, then y.\nWhen a, then b.\n\n<!-- pacenotes:ac-sealed AC-1=00000000 "
        "AC-2=00000000 -->\n",
        encoding="utf-8",
    )
    specs = tmp_path / "specs.md"
    specs.write_text("More said.\n", encoding="utf-8")

    assert main(["section", "1", "--fill", f"acceptance={forged}"]) == 0
    assert _sealed_as(tree) == sealed
    assert main(["section", "1", "--fill", f"specs={specs}"]) == 0
    assert _sealed_as(tree) == sealed
    capsys.readouterr()
    assert main(["ac", "1"]) == 0
    out = capsys.readouterr().out
    assert "seal: changed since, AC-2 added" in out
    assert "out of format" not in out


def test_overlapping_merges_preserve_the_successful_push(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fcntl = pytest.importorskip("fcntl")
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    host = Files.at(root)
    for branch in ("one", "two"):
        tree = tmp_path / branch
        git.run(["worktree", "add", "-b", branch, str(tree)], root)
        (tree / branch).write_text(branch)
        git.run(["add", branch], tree)
        git.run(["commit", "-m", branch], tree)
        host.open_change_request("main", branch, branch, "")
    other = Files.at(tmp_path / "two")
    pushing = threading.Event()
    waiting = threading.Event()
    flock = fcntl.flock
    run = git.run

    def observe(fd: int, flags: int) -> None:
        # Let the first push fail once the second merge is actually blocked.
        try:
            flock(fd, flags | fcntl.LOCK_NB)
        except BlockingIOError:
            waiting.set()
            flock(fd, flags)

    def refuse(args, cwd, **kwargs):
        if args[0] == "push" and not pushing.is_set():
            pushing.set()
            assert waiting.wait(10)
            raise git.GitError("refused")
        return run(args, cwd, **kwargs)

    def second() -> None:
        try:
            assert pushing.wait(10)
            other.merge(2, "merge")
        finally:
            waiting.set()

    monkeypatch.setattr(fcntl, "flock", observe)
    monkeypatch.setattr(git, "run", refuse)
    worker = threading.Thread(target=second)
    worker.start()
    try:
        with pytest.raises(HostError, match="origin refused"):
            host.merge(1, "merge")
    finally:
        worker.join(15)
    assert not worker.is_alive()
    assert git.head(root) == git.resolve("main", tmp_path / "origin.git")
    assert (root / "two").exists()
    assert not (root / "one").exists()
    assert host.state(1) == "open"
    assert host.state(2) == "merged"
    assert sum("merged (" in line for line in _log(host.folder)) == 1


@pytest.mark.parametrize("move", ["commit", "switch", "detach"])
def test_failed_push_preserves_an_independent_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    move: str,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    host = Files.at(tree)
    run = git.run
    changed = []

    def refuse(args, cwd, **kwargs):
        if args[0] == "push":
            command = {
                "commit": ["commit", "--allow-empty", "-m", "independent"],
                "switch": ["switch", "-c", "other"],
                "detach": ["switch", "--detach"],
            }[move]
            run(command, root)
            changed.append(git.head(root))
            raise git.GitError("refused")
        return run(args, cwd, **kwargs)

    monkeypatch.setattr(git, "run", refuse)
    with pytest.raises(HostError, match="changed during the push"):
        host.merge(2, "merge")
    assert changed == [git.head(root)]
    assert host.state(2) == "open"


def test_refused_restoration_preserves_base_and_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    path = root / "settings.txt"
    path.write_text("before")
    git.run(["add", path.name], root)
    git.run(["commit", "-m", "settings"], root)
    git.run(["push", "origin", "main"], root)
    tree = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(tree)], root)
    git.run(["rm", path.name], tree)
    git.run(["commit", "-m", "remove settings"], tree)
    host = Files.at(tree)
    host.open_change_request("main", "other", "Delete", "")
    before = git.head(root)
    attempted = []
    run = git.run

    def refuse(args, cwd, **kwargs):
        if args[0] == "push":
            attempted.append(git.head(root))
            path.write_text("independent")
            raise git.GitError("refused")
        return run(args, cwd, **kwargs)

    monkeypatch.setattr(git, "run", refuse)
    with pytest.raises(HostError, match="origin refused"):
        host.merge(1, "merge")
    assert attempted == [before] == [git.head(root)]
    assert git.run(["diff", "--cached", "--name-only"], root) == ""
    assert path.read_text() == "independent"
    assert host.state(1) == "open"


@pytest.mark.parametrize("errors", [[], [errno.EACCES, errno.EDEADLK], [errno.EIO]])
def test_windows_merge_lock_handles_contention(
    repo: Path, monkeypatch: pytest.MonkeyPatch, errors: list[int]
) -> None:
    remaining = iter(errors)
    acquired = []

    def locking(fd: int, mode: int, size: int) -> None:
        error = next(remaining, None)
        if error is not None:
            raise OSError(error, "lock failed")
        acquired.append(True)

    host = Files.at(repo)
    monkeypatch.setitem(
        sys.modules, "msvcrt", SimpleNamespace(LK_LOCK=1, locking=locking)
    )
    monkeypatch.setattr(sys, "platform", "win32")
    if errno.EIO in errors:
        with (
            pytest.raises(HostError, match="cannot be locked"),
            host._locked(files.MERGE_LOCK),
        ):
            pytest.fail("unavailable lock")
    else:
        with host._locked(files.MERGE_LOCK):
            assert acquired == [True]


@pytest.mark.parametrize("obstacle", ["switch", "index", "reflog", "stage"])
def test_failed_push_never_writes_to_the_base_checkout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    obstacle: str,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    side = tmp_path / "side"
    git.run(["worktree", "add", "-b", "other", str(side)], root)
    (side / "side.txt").write_text("side")
    git.run(["add", "side.txt"], side)
    git.run(["commit", "-m", "side"], side)
    git.run(["worktree", "remove", str(side)], root)
    run = git.run
    before = git.head(root)
    log = root / ".git/logs/refs/heads/main"
    lock = _index_lock(root)
    seen = []

    def refuse(args, cwd, **kwargs):
        if args[0] == "push":
            seen.append(git.head(root))
            if obstacle == "switch":
                run(["switch", "other"], root)
            elif obstacle == "index":
                lock.write_text("held")
            elif obstacle == "reflog":
                log.chmod(0o444)
            else:
                (root / "mine").write_text("new")
                run(["add", "mine"], root)
            raise git.GitError("refused")
        return run(args, cwd, **kwargs)

    monkeypatch.setattr(git, "run", refuse)
    try:
        with pytest.raises(HostError, match="origin refused"):
            Files.at(tree).merge(2, "merge")
    finally:
        log.chmod(0o644)
    assert seen == [before] == [git.resolve("main", root)]
    assert not (root / "trips.txt").exists()
    if obstacle == "switch":
        assert git.branch(root) == "other"
        assert (root / "side.txt").exists()
    if obstacle == "index":
        assert lock.read_text() == "held"
    assert git.run(["diff", "--cached", "--name-only"], root).strip() == (
        "mine" if obstacle == "stage" else ""
    )


def test_pushed_merge_retries_after_local_fast_forward_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    host = Files.at(tree)
    run = git.run
    before = git.head(root)
    lock = _index_lock(root)

    def hold(args, cwd, **kwargs):
        result = run(args, cwd, **kwargs)
        if args[0] == "push":
            lock.write_text("held")
        return result

    with monkeypatch.context() as blocked:
        blocked.setattr(git, "run", hold)
        with pytest.raises(HostError, match="pushed"):
            host.merge(2, "squash")
    pushed = git.resolve("main", tmp_path / "origin.git")
    assert pushed != before == git.head(root)
    assert host.state(2) == "open"
    lock.unlink()
    host.merge(2, "squash")
    assert git.head(root) == pushed
    assert host.state(2) == "merged"


def test_merge_refuses_an_inherited_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _refusing(tmp_path / "origin.git")
    monkeypatch.setenv("GIT_INDEX_FILE", str(root / ".git/index"))
    with pytest.raises(HostError, match="GIT_INDEX_FILE"):
        Files.at(tree).merge(2, "merge")
    assert not git.dirty(root)


@pytest.mark.parametrize("obstacle", ["ref", "reflog", "ignored", "switch"])
def test_failed_publication_leaves_the_checkout_alone(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    obstacle: str,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    run = git.run
    before = git.head(root)
    log = root / ".git/logs/refs/heads/main"
    lock = root / ".git/refs/heads/main.lock"
    pushed = False
    git.run(["branch", "elsewhere"], root)

    def obstruct(args, cwd, **kwargs):
        nonlocal pushed
        result = run(args, cwd, **kwargs)
        if args[0] == "push":
            pushed = True
            if obstacle == "ref":
                lock.write_text("held")
            elif obstacle == "reflog":
                log.chmod(0o444)
                if os.access(log, os.W_OK):
                    pytest.skip("reflog writable despite permissions")
            elif obstacle == "ignored":
                with (root / ".git/info/exclude").open("a") as out:
                    out.write("\ntrips.txt\n")
                (root / "trips.txt").write_text("mine")
        elif (
            pushed
            and obstacle == "switch"
            and args[0] == "rev-parse"
            and args[-1] == "HEAD"
            and cwd == root
        ):
            pushed = False
            run(["switch", "elsewhere"], root)
        return result

    monkeypatch.setattr(git, "run", obstruct)
    host = Files.at(tree)
    try:
        with pytest.raises(HostError, match="pushed"):
            host.merge(2, "merge")
    finally:
        log.chmod(0o644)
    assert git.resolve("main", root) == before == git.resolve("elsewhere", root)
    assert not git.dirty(root)
    if obstacle == "ignored":
        assert (root / "trips.txt").read_text() == "mine"
    assert host.state(2) == "open"


def test_switched_checkout_never_publishes_another_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    before = git.head(root)
    lookup = files._checkout_of

    def change(root_dir: Path, branch: str) -> Path | None:
        checkout = lookup(root_dir, branch)
        git.run(["switch", "-c", "other"], root)
        git.run(["commit", "--allow-empty", "-m", "independent"], root)
        return checkout

    monkeypatch.setattr(files, "_checkout_of", change)
    with pytest.raises(HostError, match="no longer checked out"):
        Files.at(tree).merge(2, "merge")
    assert git.resolve("main", tmp_path / "origin.git") == before


@pytest.mark.parametrize("fail", ["read-tree", "replace", "old-git", "other-device"])
def test_failed_checkout_publication_can_be_retried(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fail: str,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    host = Files.at(tree)
    before = git.head(root)
    run = git.run
    replace = os.replace

    def stop_checkout(args, cwd, **kwargs):
        if fail == "old-git" and any(arg.startswith("--attr-source=") for arg in args):
            raise git.GitError("unknown option: --attr-source")
        if (
            fail == "read-tree"
            and args[0] == "read-tree"
            and "-u" in args
            and "--dry-run" not in args
            and cwd == root
        ):
            raise git.GitError("filter failed")
        return run(args, cwd, **kwargs)

    def stop_publication(src, dst):
        if dst == root / ".git/index":
            raise PermissionError("locked")
        replace(src, dst)

    with monkeypatch.context() as blocked:
        blocked.setattr(git, "run", stop_checkout)
        if fail != "read-tree":
            blocked.setattr(os, "replace", stop_publication)
        if fail == "other-device":
            rename = os.rename

            def reject_cross_device(src, dst):
                if Path(dst).is_relative_to(root / ".git"):
                    raise OSError(errno.EXDEV, "Invalid cross-device link")
                rename(src, dst)

            blocked.setattr(os, "rename", reject_cross_device)
        with pytest.raises(HostError, match="pushed") as error:
            host.merge(2, "merge")
    pushed = git.resolve("main", tmp_path / "origin.git")
    recoveries = list((root / ".git").glob("pacenotes-recovery-*"))
    if fail == "other-device":
        assert not recoveries
        recoveries = list(tmp_path.glob("pacenotes-recovery-*"))
    if fail != "read-tree":
        [folder] = recoveries
        assert str(folder) in str(error.value)
        assert not folder.stat().st_mode & 0o077
        assert (folder / "trips.txt").read_text() == "trips\n"
    else:
        assert not recoveries
    assert pushed != before == git.head(root)
    assert not git.dirty(root)
    assert not (root / "trips.txt").exists()
    assert host.state(2) == "open"
    host.merge(2, "merge")
    assert git.head(root) == pushed
    assert host.state(2) == "merged"


@pytest.mark.parametrize("extra", ["none", "ignored", "untracked"])
def test_publication_replaces_only_tracked_directories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extra: str
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    (root / "config").mkdir()
    (root / "config/default").write_text("tracked")
    git.run(["add", "config/default"], root)
    git.run(["commit", "-m", "defaults"], root)
    git.run(["push", "origin", "main"], root)
    tree = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(tree)], root)
    git.run(["rm", "-r", "config"], tree)
    (tree / "config").write_text("new")
    git.run(["add", "config"], tree)
    git.run(["commit", "-m", "flatten"], tree)
    host = Files.at(tree)
    host.open_change_request("main", "other", "Flatten", "")
    if extra == "none":
        host.merge(1, "merge")
        assert (root / "config").read_text() == "new"
        assert not git.dirty(root)
        return
    if extra == "ignored":
        with (root / ".git/info/exclude").open("a") as out:
            out.write("\nconfig/mine\n")
    (root / "config/mine").write_text("keep")
    with pytest.raises(HostError, match="overwritten"):
        host.merge(1, "merge")
    assert (root / "config/mine").read_text() == "keep"
    assert not git.dirty(root)


def test_untracked_obstacle_stops_the_push(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    before = git.head(root)
    (root / "trips.txt").write_text("mine")
    with pytest.raises(HostError, match="overwritten"):
        Files.at(tree).merge(2, "merge")
    assert before == git.head(root) == git.resolve("main", tmp_path / "origin.git")
    assert (root / "trips.txt").read_text() == "mine"


def test_partial_checkout_failure_restores_written_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    (root / "old").write_text("before")
    git.run(["add", "old"], root)
    git.run(["commit", "-m", "old"], root)
    git.run(["push", "origin", "main"], root)
    before = git.head(root)
    tree = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(tree)], root)
    git.run(["rm", "old"], tree)
    (tree / "added").write_text("new")
    (tree / "z").write_text("last")
    git.run(["add", "added", "z"], tree)
    git.run(["commit", "-m", "new"], tree)
    host = Files.at(tree)
    host.open_change_request("main", "other", "Update", "")
    run = git.run

    def partial(args, cwd, **kwargs):
        if (
            args[0] == "read-tree"
            and "-u" in args
            and "--dry-run" not in args
            and cwd == root
        ):
            (root / "old").unlink()
            (root / "added").write_text("new")
            raise git.GitError("filter failed on z")
        return run(args, cwd, **kwargs)

    with monkeypatch.context() as broken:
        broken.setattr(git, "run", partial)
        with pytest.raises(HostError, match="pushed"):
            host.merge(1, "merge")
    assert git.head(root) == before
    assert (root / "old").read_text() == "before"
    assert not (root / "added").exists()
    assert not git.dirty(root)
    host.merge(1, "merge")
    assert host.state(1) == "merged"


@pytest.mark.parametrize(
    "kind", ["file-to-directory", "filter", "independent", "carriage-return"]
)
def test_failed_checkout_preserves_real_contents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    name = "a\rb" if kind == "carriage-return" else "a"
    if kind == "carriage-return" and os.name == "nt":
        pytest.skip("unsupported filename on Windows")
    (root / name).write_text("before")
    git.run(["add", name], root)
    git.run(["commit", "-m", "old"], root)
    git.run(["push", "origin", "main"], root)
    tree = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(tree)], root)
    if kind == "file-to-directory":
        (tree / name).unlink()
        (tree / name).mkdir()
        (tree / name / "b").write_text("new")
    elif kind == "independent":
        (tree / "mine").write_text("candidate")
    else:
        (tree / name).write_text("after")
    git.run(["add", "-A"], tree)
    git.run(["commit", "-m", "new"], tree)
    host = Files.at(tree)
    host.open_change_request("main", "other", "Update", "")
    run = git.run

    def fail(args, cwd, **kwargs):
        if (
            cwd == root
            and args[0] == "read-tree"
            and "-u" in args
            and "--dry-run" not in args
        ):
            if kind == "filter":
                (root / name).unlink()
            elif kind == "independent":
                (root / "mine").write_text("independent")
            else:
                run(args, cwd, **kwargs)
            raise git.GitError("interrupted")
        if kind == "filter" and "restore" in args:
            raise git.GitError("filter still failing")
        return run(args, cwd, **kwargs)

    monkeypatch.setattr(git, "run", fail)
    with pytest.raises(HostError, match="pushed"):
        host.merge(1, "merge")
    assert (root / name).read_text() == "before"
    if kind == "independent":
        assert (root / "mine").read_text() == "independent"
    assert not git.dirty(root)


def test_changed_tip_blocks_the_candidate_before_push(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    before = git.head(root)
    merge = files._merge_by

    def advance(*args):
        merge(*args)
        git.run(["commit", "--allow-empty", "-m", "independent"], root)

    monkeypatch.setattr(files, "_merge_by", advance)
    with pytest.raises(HostError, match="changed before publication"):
        Files.at(tree).merge(2, "merge")
    assert git.resolve("main", tmp_path / "origin.git") == before
    assert _log(root)[0] == "independent"


@pytest.mark.parametrize("direction", ["link-to-dir", "dir-to-link"])
@pytest.mark.parametrize("rollback", [True, False])
def test_publish_tracked_link_transition(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, direction: str, rollback: bool
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "file").write_text("independent")

    def create(folder: Path, link: bool) -> None:
        if link:
            (folder / "a").symlink_to(outside, target_is_directory=True)
        else:
            (folder / "a").mkdir()
            (folder / "a/file").write_text("tracked")
        git.run(["add", "a"], folder)
        git.run(["commit", "-m", "change"], folder)

    link = direction == "link-to-dir"
    create(root, link)
    git.run(["push", "origin", "main"], root)
    tree = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(tree)], root)
    git.run(["rm", "-r", "a"], tree)
    create(tree, not link)
    host = Files.at(tree)
    host.open_change_request("main", "other", "Update", "")
    replace = os.replace

    def stop(src, dst):
        if dst == root / ".git/index":
            raise PermissionError("locked")
        replace(src, dst)

    if rollback:
        monkeypatch.setattr(os, "replace", stop)
        with pytest.raises(HostError, match="locked"):
            host.merge(1, "merge")
    else:
        host.merge(1, "merge")
    assert (root / "a").is_symlink() == (link if rollback else not link)
    assert (outside / "file").read_text() == "independent"
    assert not git.dirty(root)


@pytest.mark.parametrize(
    "source",
    [
        "constant",
        "commit",
        "index",
        "contents",
        "edit",
        "attributes",
        "autocrlf",
        "driver",
        "early",
        "readonly",
        "partial",
        "partial-edit",
        "partial-attributes",
        "partial-legacy",
        "partial-detached",
        "partial-real",
        "partial-pid",
        "partial-once",
        "partial-pid-raw",
        "partial-pid-edit",
        "partial-prefix",
        "partial-prefix-real",
    ],
)
def test_restore_respects_worktree_specific_filters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    git.run(["config", "extensions.worktreeConfig", "true"], root)
    driver = "unset" if source == "driver" else "local"
    (root / ".gitattributes").write_text(
        "report.txt text\n" if source == "autocrlf" else f"report.txt filter={driver}\n"
    )
    fails_late = source in (
        "partial-real",
        "partial-pid",
        "partial-once",
        "partial-prefix-real",
    )
    if fails_late:
        (root / ".gitattributes").write_text(
            "report.txt filter=local\nz filter=reject\n"
        )
    if source == "partial-legacy":
        (root / ".gitattributes").write_text("report.txt crlf\n")
    if source == "partial-detached":
        (root / ".gitattributes").write_text("report.txt text\n")
    (root / "report.txt").write_text("old\n")
    (root / "version").write_text("prior")
    git.run(["add", ".gitattributes", "report.txt", "version"], root)
    git.run(["commit", "-m", "old"], root)
    git.run(["push", "origin", "main"], root)
    tree = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(tree)], root)
    if fails_late:
        (tree / "z").write_text("rejected")
        git.run(["add", "z"], tree)
    (tree / "report.txt").write_text("new\n")
    (tree / "version").write_text("next")
    git.run(["commit", "-am", "new"], tree)
    host = Files.at(tree)
    host.open_change_request("main", "other", "Update", "")
    replace = os.replace

    run = git.run

    def configure(args, cwd, **kwargs):
        if args[0] == "push":
            assert (cwd / "report.txt").read_text() == "new\n"
            if fails_late:
                reject = (
                    "echo edited:new > report.txt; false"
                    if source == "partial-prefix-real"
                    else "false"
                )
                git.run(["config", "--worktree", "filter.reject.smudge", reject], root)
                git.run(
                    ["config", "--worktree", "filter.reject.required", "true"], root
                )
            if source == "partial-legacy":
                git.run(["config", "--worktree", "core.eol", "crlf"], root)
            if source == "partial-detached":
                (cwd / "report.txt").write_bytes(b"new\r\n")
            if source == "autocrlf":
                git.run(["config", "--worktree", "core.autocrlf", "true"], root)
            git.run(
                [
                    "config",
                    "--worktree",
                    f"filter.{driver}.smudge",
                    {
                        "partial-once": (
                            'if mkdir .git/once 2>/dev/null; then sed "s/^/first:/"; '
                            'else sed "s/^/later:/"; fi'
                        ),
                        "partial-pid-raw": 'sed "s/^/$$:/"',
                        "partial-pid": 'sed "s/^/$$:/"',
                        "partial-pid-edit": 'sed "s/^/$$:/"',
                        "contents": 'sed "s/^/$(git show :version):/"',
                        "commit": 'sed "s/^/$(git rev-parse HEAD):/"',
                        "index": 'sed "s/^/${GIT_INDEX_FILE##*/}:/"',
                    }.get(source, "sed 's/^/base:/'"),
                ],
                root,
            )
            git.run(
                ["config", "--worktree", f"filter.{driver}.clean", "sed 's/^[^:]*://'"],
                root,
            )
        if (
            source.startswith("partial")
            and not fails_late
            and args[0] == "read-tree"
            and "-u" in args
            and "--dry-run" not in args
            and cwd == root
        ):
            (root / "report.txt").write_bytes(
                {
                    "partial-legacy": b"new\r\n",
                    "partial-detached": b"new\n",
                    "partial-edit": b"new\n",
                    "partial-pid-raw": b"new\n",
                    "partial-prefix": b"edited:new\n",
                    "partial-pid-edit": b"314:edited\n",
                }.get(source, b"base:new\n")
            )
            if source == "partial-attributes":
                (root / ".gitattributes").write_text("report.txt -filter\n")
            raise git.GitError("later filter locked")
        result = run(args, cwd, **kwargs)
        if (
            source == "early"
            and args[0] == "read-tree"
            and "-u" in args
            and "--dry-run" not in args
            and cwd == root
        ):
            (root / "report.txt").write_text("new\n")
        return result

    monkeypatch.setattr(git, "run", configure)

    def stop(src, dst):
        if dst == root / ".git/index":
            prefix = {
                "contents": "prior",
                "commit": git.head(root),
                "index": "index.lock",
            }.get(source, "base")
            if source == "autocrlf":
                assert (root / "report.txt").read_bytes() == b"new\r\n"
            elif source != "early":
                assert (root / "report.txt").read_text() == f"{prefix}:new\n"
            if source == "attributes":
                (root / ".gitattributes").write_text("report.txt -filter\n")
            if source == "readonly":
                src.chmod(0o400)
            if source == "edit":
                (root / "report.txt").write_text("new\n")
            raise PermissionError("locked")
        replace(src, dst)

    monkeypatch.setattr(os, "replace", stop)
    with pytest.raises(
        HostError,
        match="independent change"
        if source
        in (
            "edit",
            "early",
            "partial-edit",
            "partial-pid-raw",
            "partial-pid-edit",
            "partial-prefix",
            "partial-prefix-real",
        )
        else ("pushed" if fails_late else "locked"),
    ):
        host.merge(1, "merge")
    if source in ("partial-prefix", "partial-prefix-real"):
        assert (root / "report.txt").read_text() == "edited:new\n"
        return
    if source == "partial-pid-edit":
        assert (root / "report.txt").read_text() == "314:edited\n"
        return
    if source in ("edit", "early", "partial-edit", "partial-pid-raw"):
        assert (root / "report.txt").read_text() == "new\n"
        return
    assert (root / "report.txt").read_text() == "old\n"
    if source not in ("attributes", "partial-attributes"):
        assert not git.dirty(root)


def test_restore_continues_after_an_independent_file_blocks_a_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    for name in ("a", "z"):
        (root / name).write_text("before")
    git.run(["add", "a", "z"], root)
    git.run(["commit", "-m", "old"], root)
    git.run(["push", "origin", "main"], root)
    tree = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(tree)], root)
    git.run(["rm", "a", "z"], tree)
    (tree / "a").mkdir()
    (tree / "a/added").write_text("new")
    git.run(["add", "a"], tree)
    git.run(["commit", "-m", "new"], tree)
    host = Files.at(tree)
    host.open_change_request("main", "other", "Update", "")
    replace = os.replace

    def stop(src, dst):
        if dst == root / ".git/index":
            (root / "a/mine").write_text("independent")
            raise PermissionError("locked")
        replace(src, dst)

    monkeypatch.setattr(os, "replace", stop)
    with pytest.raises(HostError, match="could not fully restore the checkout: a:"):
        host.merge(1, "merge")
    assert (root / "a/mine").read_text() == "independent"
    assert (root / "z").read_text() == "before"
    assert not (root / "a/added").exists()


@pytest.mark.parametrize("kind", ["attributes", "edit", "mode", "link", "filtered"])
def test_restore_reports_independent_edits_and_preserves_originals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    file = root / "report"
    if kind == "link":
        file.symlink_to("old")
    else:
        file.write_bytes(b"old\n")
    if kind == "filtered":
        git.run(["config", "filter.skip.clean", "sed '/^independent/d'"], root)
        (root / ".gitattributes").write_text("report filter=skip\n")
        git.run(["add", ".gitattributes"], root)
    git.run(["add", "report"], root)
    git.run(["commit", "-m", "old"], root)
    git.run(["push", "origin", "main"], root)
    tree = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(tree)], root)
    if kind == "link":
        (tree / "report").unlink()
        (tree / "report").symlink_to("new")
    else:
        (tree / "report").write_bytes(b"new\n")
    if kind == "attributes":
        (tree / ".gitattributes").write_text("report text eol=crlf\n")
    git.run(["add", "-A"], tree)
    git.run(["commit", "-m", "new"], tree)
    host = Files.at(tree)
    host.open_change_request("main", "other", "Update", "")
    replace = os.replace

    def stop(src, dst):
        if dst == root / ".git/index":
            if kind == "link":
                file.unlink()
                os.symlink("new/", file)
            elif kind == "mode":
                file.chmod(0o755)
            elif kind in ("filtered", "edit"):
                file.write_bytes(b"new\nindependent\n")
            raise PermissionError("locked")
        replace(src, dst)

    monkeypatch.setattr(os, "replace", stop)
    with pytest.raises(
        HostError,
        match="locked" if kind == "attributes" else "could not fully restore.*report",
    ):
        host.merge(1, "merge")
    if kind == "link":
        assert os.readlink(file) == "new/"
    elif kind == "mode":
        assert file.stat().st_mode & 0o100
    elif kind == "attributes":
        assert file.read_bytes() == b"old\n"
    else:
        assert file.read_bytes() == b"new\nindependent\n"


@pytest.mark.parametrize("binary", [True, False])
def test_compare_checkout_streams_large_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, binary: bool
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    other = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(other)], root)
    path = Path("large")
    if binary:
        git.run(["config", "core.autocrlf", "true"], root)
    content = (b"\0" if binary else b"") + b"x" * 1048576 + b"\n"
    (root / path).write_bytes(content)
    (other / path).write_bytes(content)
    git.run(["add", "large"], other)
    git.run(["commit", "-m", "large"], other)
    read = Path.read_bytes
    run = subprocess.run

    def bounded(file):
        if file.name == "large":
            pytest.fail("read the entire file into memory")
        return read(file)

    def stream(args, **kwargs):
        if "cat-file" in args:
            assert "--filters" not in args
            assert not kwargs.get("capture_output")
            assert kwargs["stdout"] != subprocess.PIPE
        return run(args, **kwargs)

    monkeypatch.setattr(Path, "read_bytes", bounded)
    monkeypatch.setattr(subprocess, "run", stream)
    assert git._matches_checkout(root, other, path)
    (root / path).write_bytes(content + b"other")
    assert not git._matches_checkout(root, other, path)


@pytest.mark.parametrize(
    "edit", ["rewrite", "replace", "link", "during_hash", "during_rename", "unchanged"]
)
def test_restore_revalidates_earlier_paths_before_removal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, edit: str
) -> None:
    root, candidate, backup = (tmp_path / name for name in ("here", "other", "backup"))
    for folder in (root, candidate, backup):
        folder.mkdir()
        (folder / "a").write_text("new")
        (folder / "z").write_text("new")
    (backup / "0").write_text("before")
    (backup / "1").write_text("before")
    first = root / "a"
    digest = git._digest
    classified = False

    def save_while_hashing(path):
        result = digest(path)
        if path == first and classified and edit == "during_hash":
            new = root / "save"
            new.write_text("editor")
            new.replace(first)
        return result

    rename = os.rename

    def save_at_rename(src, dst):
        if src == first and edit == "during_rename":
            new = root / "save"
            new.write_text("editor")
            new.replace(first)
        rename(src, dst)

    monkeypatch.setattr(os, "rename", save_at_rename)
    monkeypatch.setattr(git, "_digest", save_while_hashing)

    def change(
        cwd: Path, other: Path, path: Path, index: Path | None, rendered: Path
    ) -> bool:
        nonlocal classified
        if path.name == "z":
            classified = True
            if edit == "rewrite":
                first.write_text("editor")
            elif edit == "replace":
                new = root / "save"
                new.write_text("new")
                new.replace(first)
            elif edit == "link":
                first.unlink()
                first.symlink_to("elsewhere")
        return git._matches(cwd / path, other / path)

    monkeypatch.setattr(git, "_matches_checkout", change)
    paths = [Path("a"), Path("z")]
    if edit == "unchanged":
        git._restore_paths(root, candidate, backup, paths)
        assert first.read_text() == "before"
    else:
        with pytest.raises(git.GitError, match="a: independent change"):
            git._restore_paths(root, candidate, backup, paths)
        if edit == "link":
            assert os.readlink(first) == "elsewhere"
        else:
            assert first.read_text() == (
                "editor"
                if edit in ("rewrite", "during_hash", "during_rename")
                else "new"
            )
    assert (root / "z").read_text() == "before"


@pytest.mark.parametrize("event", ["open", "double", "added"])
def test_failed_removal_keeps_displaced_files_accessible(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, event: str
) -> None:
    root, candidate, backup = (tmp_path / name for name in ("here", "other", "backup"))
    for directory in (root, candidate, backup):
        directory.mkdir()
    path = root / "a"
    path.write_text("new")
    (candidate / "a").write_text("new")
    if event != "added":
        (backup / "0").write_text("original")
    rename = os.rename

    def replace(src, dst):
        if event == "double":
            new = root / "editor"
            new.write_text("first")
            new.replace(path)
        rename(src, dst)
        if event != "open":
            path.write_text("second")

    monkeypatch.setattr(os, "rename", replace)
    monkeypatch.setattr(git, "_matches_checkout", lambda *args: True)
    with path.open("a") as editor:
        if event == "open":
            git._restore_paths(root, candidate, backup, [Path("a")])
            editor.write(" updated")
        else:
            with pytest.raises(git.GitError, match="independent change"):
                git._restore_paths(root, candidate, backup, [Path("a")])
    assert path.read_text() == ("original" if event == "open" else "second")
    assert (backup / "displaced/a").read_text() == {
        "double": "first",
        "added": "new",
        "open": "new updated",
    }[event]


def test_restore_needs_no_hard_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved = tmp_path / "saved"
    saved.write_text("before")
    here = tmp_path / "file"

    def unavailable(*args, **kwargs):
        raise OSError(errno.ENOTSUP, "no hard links")

    monkeypatch.setattr(os, "link", unavailable)
    git._restore_missing(saved, here)
    assert here.read_text() == "before"
    here.write_text("independent")
    with pytest.raises(FileExistsError):
        git._restore_missing(saved, here)
    assert here.read_text() == "independent"


@pytest.mark.parametrize("event", ["copy-error", "editor", "normal"])
def test_restore_never_exposes_a_partial_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, event: str
) -> None:
    saved = tmp_path / "saved"
    saved.write_bytes(b"before")
    here = tmp_path / "file"

    def interrupt(source, target, *args, **kwargs):
        target.write(source.read(2))
        target.flush()
        if event == "copy-error":
            raise OSError("copy failed")
        if event == "editor":
            here.write_bytes(b"independent")
        target.write(source.read())

    monkeypatch.setattr(shutil, "copyfileobj", interrupt)
    if event == "normal":
        git._restore_missing(saved, here)
        assert here.read_bytes() == b"before"
    elif event == "editor":
        with pytest.raises(FileExistsError):
            git._restore_missing(saved, here)
        assert here.read_bytes() == b"independent"
    else:
        with pytest.raises(OSError, match="copy failed"):
            git._restore_missing(saved, here)
        assert not here.exists()


@pytest.mark.parametrize(
    "setting", ["yes", "on", "1", "TRUE", "true", "false", "input", "0", "off", "no"]
)
def test_partial_checkout_uses_git_boolean_values_for_autocrlf(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, setting: str
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    other = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(other)], root)
    path = Path("report")
    (other / path).write_bytes(b"line\n")
    git.run(["add", "report"], other)
    git.run(["commit", "-m", "report"], other)
    git.run(["config", "core.autocrlf", setting], root)
    expected = (
        b"line\r\n" if setting in ("yes", "on", "1", "TRUE", "true") else b"line\n"
    )
    (root / path).write_bytes(expected)
    assert git._matches_checkout(root, other, path)
    (root / path).write_bytes(b"independent")
    assert not git._matches_checkout(root, other, path)


@pytest.mark.parametrize("full", ["none", "primary", "sibling"])
def test_recovery_spans_multiple_devices(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, full: str
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    (root / "nested").mkdir()
    paths = [Path("a"), Path("nested/b")]
    for path in paths:
        (root / path).write_text("before")
    git.run(["add", "a", "nested/b"], root)
    git.run(["commit", "-m", "old"], root)
    git.run(["push", "origin", "main"], root)
    tree = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(tree)], root)
    for path in paths:
        (tree / path).write_text("after")
    git.run(["commit", "-am", "new"], tree)
    host = Files.at(tree)
    host.open_change_request("main", "other", "Update", "")
    status = git.run(["status", "--porcelain"], root)
    replace = os.replace
    rename = os.rename

    def stop(src, dst):
        if dst == root / ".git/index":
            raise PermissionError("locked")
        replace(src, dst)

    def cross_device(src, dst):
        if src == root / "nested/b" and not Path(dst).is_relative_to(root / "nested"):
            raise OSError(errno.EXDEV, "mounted")
        rename(src, dst)

    mkdir = Path.mkdir

    def restrict(directory, *args, **kwargs):
        if directory.name == "nested" and directory.parent.name.startswith(
            "pacenotes-recovery-"
        ):
            parent = directory.parent.parent
            if (full == "primary" and parent == root / ".git") or (
                full == "sibling" and parent == root.parent
            ):
                raise OSError(errno.ENOSPC, "full")
        mkdir(directory, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", restrict)
    monkeypatch.setattr(os, "replace", stop)
    monkeypatch.setattr(os, "rename", cross_device)
    with pytest.raises(HostError, match="pushed") as error:
        host.merge(1, "merge")
    for path in paths:
        assert (root / path).read_text() == "before"
    assert git.run(["status", "--porcelain"], root) == status
    [first] = (root / ".git").glob("pacenotes-recovery-*")
    [second] = (root / "nested").glob(".pacenotes-recovery-*")
    assert str(first) in str(error.value)
    assert str(second) in str(error.value)
    assert (first / "a").read_text() == "after"
    assert (second / "files/nested/b").read_text() == "after"


@pytest.mark.parametrize(
    "event", ["file-to-dir", "bind", "control", "read-only", "denied"]
)
def test_recovery_across_bind_mount(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, event: str
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    (root / "config").write_text("before")
    git.run(["add", "config"], root)
    git.run(["commit", "-m", "old"], root)
    git.run(["push", "origin", "main"], root)
    before = git.head(root)
    tree = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(tree)], root)
    if event == "bind":
        (tree / "config").write_text("new")
    else:
        (tree / "config").unlink()
        (tree / "config").mkdir()
        (tree / "config/default").write_text("new")
    git.run(["add", "config"], tree)
    git.run(["commit", "-m", "new"], tree)
    host = Files.at(tree)
    host.open_change_request("main", "other", "Update", "")
    rename, replace = os.rename, os.replace

    def stop(src, dst):
        if dst == root / ".git/index":
            raise PermissionError("locked")
        replace(src, dst)

    def cross(src, dst):
        if (
            event != "control"
            and Path(src).is_relative_to(root / "config")
            and (
                Path(dst).is_relative_to(root / ".git")
                or not Path(dst).is_relative_to(root)
            )
        ):
            raise OSError(errno.EXDEV, "mounted")
        rename(src, dst)

    mkdir = git.tempfile.mkdtemp

    def restrict(*args, **kwargs):
        if kwargs.get("dir") == root.parent:
            if event == "read-only":
                raise OSError(errno.EROFS, "read-only mount")
            if event == "denied":
                raise PermissionError("restricted")
        return mkdir(*args, **kwargs)

    monkeypatch.setattr(git.tempfile, "mkdtemp", restrict)
    monkeypatch.setattr(os, "replace", stop)
    monkeypatch.setattr(os, "rename", cross)
    with pytest.raises(HostError, match="pushed"):
        host.merge(1, "merge")
    assert git.head(root) == before
    assert (root / "config").read_text() == "before"


@pytest.mark.parametrize(
    "event", ["space", "editor", "unsupported", "link-full", "link-limit"]
)
def test_restore_no_links_never_copies_into_the_final_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, event: str
) -> None:
    saved = tmp_path / "saved"
    saved.write_bytes(b"abcdefgh")
    here = tmp_path / "file"

    def unavailable(*args, **kwargs):
        if event == "link-full":
            raise OSError(errno.ENOSPC, "full")
        if event == "link-limit":
            raise OSError(errno.EMLINK, "link limit")
        raise OSError(errno.ENOTSUP, "no hard links")

    def copy(source, target, *args, **kwargs):
        target.write(source.read(4))
        target.flush()
        if here.exists():
            if event == "space":
                raise OSError(errno.ENOSPC, "only space for one copy")
            here.chmod(0o600)
            here.write_bytes(b"EDITOR!!")
        target.write(source.read())

    monkeypatch.setattr(os, "link", unavailable)
    monkeypatch.setattr(shutil, "copyfileobj", copy)
    if event == "unsupported":
        monkeypatch.setattr(git, "_rename_exclusive", unavailable, raising=False)
        with pytest.raises(OSError, match="original retained") as error:
            git._restore_missing(saved, here)
        [folder] = tmp_path.glob(".pacenotes-recovery-*")
        assert str(folder) in str(error.value)
        assert (folder / "original").read_bytes() == b"abcdefgh"
        assert not here.exists()
        return
    git._restore_missing(saved, here)
    assert here.read_bytes() == b"abcdefgh"
    assert not list(tmp_path.glob(".pacenotes-recovery-*"))


@pytest.mark.parametrize(
    "case",
    [
        "ordinary",
        "full",
        "file-to-dir",
        "dir-to-file",
        "no-rename",
        "no-links",
        "no-primitives",
        "no-primitives-update",
    ],
)
def test_publication_materializes_each_smudge_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    git.run(["config", "extensions.worktreeConfig", "true"], root)
    (root / ".gitattributes").write_text("*.txt filter=local\n")
    if case == "no-primitives-update":
        (root / "nested").mkdir()
        (root / "nested/a '$(echo hi)'.txt").write_text("before\n")
        git.run(["add", "nested"], root)
    if case == "file-to-dir":
        (root / "nested").write_text("before")
        git.run(["add", "nested"], root)
    elif case == "dir-to-file":
        (root / "entry.txt").mkdir()
        (root / "entry.txt" / "old").write_text("before")
        git.run(["add", "entry.txt"], root)
    git.run(["add", ".gitattributes"], root)
    git.run(["commit", "-m", "attributes"], root)
    git.run(["push", "origin", "main"], root)
    tree = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(tree)], root)
    name = "nested/a '$(echo hi)'.txt"
    if case == "file-to-dir":
        git.run(["rm", "nested"], tree)
    if case == "dir-to-file":
        name = "entry.txt"
        git.run(["rm", "-r", name], tree)
    elif case != "no-primitives-update":
        (tree / "nested").mkdir()
    (tree / name).write_text("new\n")
    git.run(["add", name], tree)
    git.run(["commit", "-m", "new"], tree)
    git.run(
        [
            "config",
            "--worktree",
            "filter.local.smudge",
            "echo %f >> .git/calls; sed 's/^/base:/'",
        ],
        root,
    )
    git.run(["config", "--worktree", "filter.local.clean", "sed 's/^base://'"], root)
    host = Files.at(tree)
    host.open_change_request("main", "other", "Update", "")
    run = subprocess.run

    def restrict(args, **kwargs):
        if case == "full" and "cat-file" in args and "--filters" in args:
            output = kwargs["stdout"]
            if not isinstance(output.name, int) and not Path(
                output.name
            ).is_relative_to(root):
                raise OSError(errno.ENOSPC, "temporary volume full")
        return run(args, **kwargs)

    def unsupported(*args, **kwargs):
        raise OSError(errno.ENOTSUP, "not supported")

    if case == "no-rename" or case.startswith("no-primitives"):
        monkeypatch.setattr(git, "_rename_exclusive", unsupported)
    if case == "no-links" or case.startswith("no-primitives"):
        monkeypatch.setattr(os, "link", unsupported)
    monkeypatch.setattr(subprocess, "run", restrict)
    host.merge(1, "merge")
    assert (root / name).read_text() == "base:new\n"
    assert (root / ".git/calls").read_text() == name + "\n"
    assert not git.dirty(root)


@pytest.mark.parametrize(
    "event",
    [
        "reject",
        "partial",
        "edit",
        "success",
        "old-sparse",
        "unsupported",
        "unsupported-edit",
    ],
)
def test_partial_checkout_restores_variable_process_filter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, event: str
) -> None:
    monkeypatch.setattr(git.tempfile, "tempdir", str(tmp_path))
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    git.run(["config", "extensions.worktreeConfig", "true"], root)
    (root / ".gitattributes").write_text("report filter=local\nz filter=local\n")
    (root / "report").write_text("old\n")
    git.run(["add", ".gitattributes", "report"], root)
    git.run(["commit", "-m", "original"], root)
    git.run(["push", "origin", "main"], root)
    tree = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(tree)], root)
    (tree / "report").write_text("new\n")
    (tree / "z").write_text(
        "reject" if event == "old-sparse" or event.startswith("unsupported") else event
    )
    git.run(["add", "report", "z"], tree)
    git.run(["commit", "-m", "new"], tree)
    # A Git protocol v2 filter: a fresh process writes different bytes.
    (root / ".git/process.py").write_text(r"""
import os
import sys

def read():
    result = []
    while True:
        header = sys.stdin.buffer.read(4)
        if not header:
            sys.exit(0)
        size = int(header, 16)
        if not size:
            return result
        result.append(sys.stdin.buffer.read(size - 4))

def send(*lines):
    for line in lines:
        sys.stdout.buffer.write(b"%04x" % (len(line) + 4) + line)
    sys.stdout.buffer.write(b"0000")
    sys.stdout.buffer.flush()

read()
send(b"git-filter-server\n", b"version=2\n")
read()
send(b"capability=clean\n", b"capability=smudge\n")
while True:
    header = read()
    data = b"".join(read())
    if b"command=clean\n" in header:
        data = data.split(b":", 1)[-1]
    elif data == b"reject":
        if os.path.exists(".git/edit"):
            with open("report", "w") as stream:
                stream.write("edited:new\n")
            open(".git/rejected","w").close()
        send(b"status=error\n")
        continue
    else:
        with open(".git/calls","a") as stream:
            stream.write("report\n")
        prefix = str(os.getpid()).encode()
        if os.path.exists(".git/rejected"):
            prefix = b"edited"
        data = prefix + b":" + data
    send(b"status=success\n")
    send(data)
    send()
""")
    run = git.run

    def enable(args, cwd, **kwargs):
        if args[0] == "push":
            if event == "old-sparse":
                run(["sparse-checkout", "set", "--cone", ".pacenotes"], root)
            run(
                [
                    "config",
                    "--worktree",
                    "filter.local.process",
                    f'"{sys.executable}" .git/process.py',
                ],
                root,
            )
            run(["config", "--worktree", "filter.local.required", "true"], root)
        return run(args, cwd, **kwargs)

    subprocess_run = subprocess.run

    def older_git(args, **kwargs):
        if event == "old-sparse" and "check-rules" in args:
            return subprocess.CompletedProcess(args, 129)
        return subprocess_run(args, **kwargs)

    monkeypatch.setattr(subprocess, "run", older_git)
    monkeypatch.setattr(git, "run", enable)
    host = Files.at(tree)
    host.open_change_request("main", "other", "Update", "")
    if event == "success":
        host.merge(1, "merge")
        assert (root / "report").read_text().endswith(":new\n")
        assert (root / "z").read_text().endswith(":success")
        assert not git.dirty(root)
        assert not list(tmp_path.glob("pacenotes-originals-*"))
        return
    if event.startswith("unsupported"):
        if event == "unsupported-edit":
            (root / ".git/edit").touch()

        def unavailable(*args, **kwargs):
            raise OSError(errno.ENOTSUP, "not supported")

        monkeypatch.setattr(os, "link", unavailable)
        monkeypatch.setattr(git, "_rename_exclusive", unavailable)
        with pytest.raises(
            HostError, match=r"left in place.*original retained"
        ) as error:
            host.merge(1, "merge")
        [folder] = tmp_path.glob("pacenotes-originals-*")
        assert f"report: original retained at {folder / '0'}" in str(error.value)
        assert (folder / "0").read_text() == "old\n"
        assert (root / "report").read_text().endswith(":new\n")
        if event == "unsupported-edit":
            assert (root / "report").read_text() == "edited:new\n"
        assert (root / ".git/calls").read_text() == "report\n"
        return
    install = git._install_exclusive

    def interrupt(source, destination):
        if destination == root / "z":
            assert (root / "report").read_text().endswith(":new\n")
            if event == "edit":
                (root / "report").write_text("edited:new\n")
            raise OSError("interrupted")
        install(source, destination)

    monkeypatch.setattr(git, "_install_exclusive", interrupt)
    with pytest.raises(
        HostError, match="independent change" if event == "edit" else "pushed"
    ):
        host.merge(1, "merge")
    assert not (root / "z").exists()
    if event == "edit":
        assert (root / "report").read_text() == "edited:new\n"
        return
    assert (root / "report").read_text() == "old\n"
    assert not git.dirty(root)
    assert not list(tmp_path.glob("pacenotes-originals-*"))


@pytest.mark.parametrize("executable", [False, True])
def test_filtered_mode_comes_from_the_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, executable: bool
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    git.run(["config", "extensions.worktreeConfig", "true"], root)
    git.run(["config", "core.filemode", "false"], root)
    (root / ".gitattributes").write_text("deploy filter=local\n")
    git.run(["add", ".gitattributes"], root)
    git.run(["commit", "-m", "attributes"], root)
    git.run(["push", "origin", "main"], root)
    tree = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(tree)], root)
    for name in ("deploy", "control"):
        (tree / name).write_text("new\n")
    git.run(["add", "deploy", "control"], tree)
    if executable:
        git.run(["update-index", "--chmod=+x", "deploy", "control"], tree)
    git.run(["commit", "-m", "files"], tree)
    run = git.run

    def configure(args, cwd, **kwargs):
        if args[0] == "push":
            (cwd / "deploy").chmod(0o644 if executable else 0o777)
            run(["config", "--worktree", "filter.local.smudge", "cat"], root)
        return run(args, cwd, **kwargs)

    monkeypatch.setattr(git, "run", configure)
    host = Files.at(tree)
    host.open_change_request("main", "other", "Update", "")
    host.merge(1, "merge")
    assert (root / "deploy").stat().st_mode == (root / "control").stat().st_mode


@pytest.mark.parametrize(("cone", "old"), [(True, False), (False, False), (True, True)])
def test_filtered_publication_respects_the_base_sparse_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cone: bool, old: bool
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    git.run(["config", "extensions.worktreeConfig", "true"], root)
    (root / ".gitattributes").write_text("*.bin filter=local\n")
    git.run(["add", ".gitattributes"], root)
    git.run(["commit", "-m", "attributes"], root)
    git.run(["push", "origin", "main"], root)
    tree = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(tree)], root)
    for folder in ("assets", "src"):
        (tree / folder).mkdir()
        (tree / folder / "file.bin").write_text("new\n")
    git.run(["add", "assets", "src"], tree)
    git.run(["commit", "-m", "files"], tree)
    run = git.run

    def configure(args, cwd, **kwargs):
        if args[0] == "push":
            assert (cwd / "assets/file.bin").is_file()
            patterns = (
                ["--cone", "src", ".pacenotes"]
                if cone
                else ["--no-cone", "/*", "!/assets/"]
            )
            run(["sparse-checkout", "set", *patterns], root)
            run(
                [
                    "config",
                    "--worktree",
                    "filter.local.smudge",
                    "echo %f >> .git/calls; sed 's/^/base:/'",
                ],
                root,
            )
            run(
                ["config", "--worktree", "filter.local.clean", "sed 's/^base://'"], root
            )
        return run(args, cwd, **kwargs)

    subprocess_run = subprocess.run

    def older_git(args, **kwargs):
        if old and "check-rules" in args:
            return subprocess.CompletedProcess(args, 129)
        return subprocess_run(args, **kwargs)

    monkeypatch.setattr(subprocess, "run", older_git)
    monkeypatch.setattr(git, "run", configure)
    host = Files.at(tree)
    host.open_change_request("main", "other", "Update", "")
    host.merge(1, "merge")
    assert not (root / "assets/file.bin").exists()
    assert (root / "src/file.bin").read_text() == "base:new\n"
    assert (root / ".git/calls").read_text() == "src/file.bin\n"
    assert git.run(["ls-files", "-t", "assets/file.bin"], root).startswith("S ")
    assert not git.dirty(root)


@pytest.mark.parametrize("old_directory", [True, False])
def test_blocked_originals_survive_direct_checkout_type_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, old_directory: bool
) -> None:
    monkeypatch.setattr(git.tempfile, "tempdir", str(tmp_path))
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    git.run(["config", "extensions.worktreeConfig", "true"], root)
    (root / ".gitattributes").write_text("*.txt filter=local\n")
    parent = Path("entry.txt")
    old = [parent / "a.txt", parent / "b.txt"] if old_directory else [parent]
    if old_directory:
        (root / parent).mkdir()
    for path in old:
        (root / path).write_text(f"old {path}\n")
    git.run(["add", ".gitattributes", "entry.txt"], root)
    git.run(["commit", "-m", "original"], root)
    git.run(["push", "origin", "main"], root)
    tree = tmp_path / "other"
    git.run(["worktree", "add", "-b", "other", str(tree)], root)
    git.run(["rm", "-r", "entry.txt"], tree)
    new = parent if old_directory else parent / "new.txt"
    (tree / new).parent.mkdir(exist_ok=True)
    (tree / new).write_text("new\n")
    git.run(["add", "entry.txt"], tree)
    git.run(["commit", "-m", "replace"], tree)
    git.run(["config", "--worktree", "filter.local.clean", "sed 's/^local://'"], root)
    git.run(["config", "--worktree", "filter.local.smudge", "sed 's/^/local:/'"], root)
    for path in old:
        (root / path).write_text(f"local:old {path}\n")
    git.run(["add", "entry.txt"], root)
    before = git.head(root)
    host = Files.at(tree)
    host.open_change_request("main", "other", "Update", "")
    replace = os.replace

    def stop(source, destination):
        if destination == root / ".git/index":
            assert (root / new).read_text() == "local:new\n"
            raise OSError("index locked")
        replace(source, destination)

    def unsupported(*args, **kwargs):
        raise OSError(errno.ENOTSUP, "not supported")

    monkeypatch.setattr(os, "replace", stop)
    monkeypatch.setattr(os, "link", unsupported)
    monkeypatch.setattr(git, "_rename_exclusive", unsupported)
    with pytest.raises(HostError, match="left in place") as error:
        host.merge(1, "merge")
    assert git.head(root) == before
    assert (root / new).read_text() == "local:new\n"
    [folder] = tmp_path.glob("pacenotes-originals-*")
    assert not folder.stat().st_mode & 0o077
    for path in old:
        [copy] = [
            item
            for item in folder.iterdir()
            if item.name.isdigit() and item.read_text() == f"local:old {path}\n"
        ]
        assert f"{path}: original retained at {copy}" in str(error.value)


@pytest.mark.parametrize("base", ["ahead", "diverged", "stale"])
def test_merge_refuses_unpublished_base_commits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, base: str
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    bare = tmp_path / "origin.git"
    tree = tmp_path / "topic"
    git.run(["worktree", "add", "-b", "topic", str(tree)], root)
    git.run(["commit", "--allow-empty", "-m", "topic"], tree)
    host = Files.at(tree)
    request = host.open_change_request("main", "topic", "Topic", "")
    (root / "private").write_text("private")
    git.run(["add", "private"], root)
    git.run(["commit", "-m", "private"], root)
    local = git.head(root)
    if base == "diverged":
        git.run(["push", "origin", "topic:main"], root)
    if base == "stale":
        git.run(["config", "--unset-all", "remote.origin.fetch"], root)
        git.run(["update-ref", "refs/remotes/origin/main", local], root)
    remote = git.resolve("main", bare)

    with pytest.raises(HostError, match="reconcile main with origin/main"):
        host.merge(request.number, "merge")

    assert git.head(root) == local
    assert git.resolve("main", bare) == remote
    assert host.change_request(request.number).state == "open"
    assert not git.dirty(root)


def test_merge_uses_the_fetched_base_even_when_a_local_branch_shadows_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    bare = tmp_path / "origin.git"
    tree = tmp_path / "topic"
    git.run(["worktree", "add", "-b", "topic", str(tree)], root)
    git.run(["commit", "--allow-empty", "-m", "remote update"], tree)
    git.run(["push", "origin", "topic:main"], tree)
    git.run(["commit", "--allow-empty", "-m", "private"], tree)
    private = git.head(tree)
    git.run(["branch", "origin/main", private], tree)
    git.run(["reset", "--soft", "HEAD~"], tree)
    git.run(["commit", "--allow-empty", "-m", "topic"], tree)
    host = Files.at(tree)
    request = host.open_change_request("main", "topic", "Topic", "")

    host.merge(request.number, "merge")

    assert git.head(root) == git.resolve("main", bare)
    assert git.holds(git.head(root), git.head(tree), bare)
    assert not git.holds(git.head(root), private, root)
    assert host.change_request(request.number).state == "merged"


@needs_handles
def test_cleanup_preserves_new_remote_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    bare = tmp_path / "origin.git"
    ref = "refs/heads/feat-1-trips"
    run = git.run
    newer = ""

    def advance(args, cwd, **kwargs):
        nonlocal newer
        if "push" in args and "--delete" in args:
            run(["commit", "--allow-empty", "-m", "new work"], tree)
            newer = git.head(tree)
            run(["push", "origin", ref], tree)
        return run(args, cwd, **kwargs)

    monkeypatch.setattr(git, "run", advance)
    assert main(["merge", "1", "--method", "squash"]) == 0
    assert Files(root / store.PLACE).state(2) == "merged"
    assert newer
    assert git.resolve(ref, bare) == newer
    assert "not deleted" in capsys.readouterr().out


def test_no_op_squash_keeps_the_source_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    bare = tmp_path / "origin.git"
    ref = "refs/heads/feat-1-trips"
    source = git.head(tree)
    # The base acquired the same changes independently, without the source commit.
    git.run(["merge", "--squash", source], root)
    git.run(["commit", "-m", "Independent change"], root)
    git.run(["push", "origin", "main"], root)
    before = git.head(root)

    assert main(["merge", "1", "--method", "squash", "--force"]) == 0

    assert git.head(root) == before
    assert git.resolve(ref, bare) == source
    assert "not deleted" in capsys.readouterr().out


@pytest.mark.parametrize("source", ["local", "remote", "missing"])
def test_a_tag_cannot_stand_in_for_the_source_branch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    source: str,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=source == "remote")
    tree = _built(root, tmp_path, monkeypatch, capsys)
    tip = git.head(tree)
    monkeypatch.chdir(root)
    branch = "feat-1-trips"
    if source != "local":
        git.run(["worktree", "remove", str(tree)], root)
        git.run(["branch", "-D", branch], root)
    git.run(["tag", branch], root)
    git.run(["tag", f"refs/heads/{branch}"], root)
    host = Files.at(root)

    if source == "missing":
        with pytest.raises(HostError, match="no branch"):
            host.merge(2, "merge")
        assert host.state(2) == "open"
        assert host.issue(1).state == "open"
        assert not git.holds(git.head(root), tip, root)
    else:
        host.merge(2, "merge")
        assert git.holds(git.head(root), tip, root)
        assert host.state(2) == "merged"
        assert host.issue(1).state == "closed"


@pytest.mark.parametrize("source", ["advanced", "deleted", "local"])
def test_a_files_merge_refreshes_only_a_remote_source(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    source: str,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    tip = git.head(tree)
    monkeypatch.chdir(root)
    branch = "feat-1-trips"
    if source != "local":
        git.run(["worktree", "remove", str(tree)], root)
        git.run(["branch", "-D", branch], root)
    other = tmp_path / "other"
    bare = tmp_path / "origin.git"
    git.run(["clone", "-b", branch, str(bare), str(other)], root)
    git.run(["commit", "--allow-empty", "-m", "New work"], other)
    newer = git.head(other)
    git.run(["push", "origin", branch], other)
    assert git.resolve(f"origin/{branch}", root) == tip
    host = Files.at(root)
    if source == "deleted":
        git.run(["push", "origin", "--delete", branch], other)
        with pytest.raises(HostError):
            host.merge(2, "merge")
        assert host.state(2) == "open"
        assert host.issue(1).state == "open"
        assert not git.holds(git.head(root), tip, root)
    else:
        merged = host.merge(2, "merge")
        expected = tip if source == "local" else newer
        assert merged == (branch, expected)
        assert git.holds(git.resolve("main", bare), expected, bare)
        assert host.state(2) == "merged"
        assert host.issue(1).state == "closed"


@pytest.mark.parametrize("source", ["local", "remote", "deleted"])
def test_a_files_merge_rechecks_the_source_checked_by_behind(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    source: str,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    monkeypatch.chdir(root)
    branch = "feat-1-trips"
    bare = tmp_path / "origin.git"
    if source != "local":
        git.run(["worktree", "remove", str(tree)], root)
        git.run(["branch", "-D", branch], root)
        tree = tmp_path / "other"
        git.run(["clone", "-b", branch, str(bare), str(tree)], root)
    host = Files.at(root)
    before = git.head(root)
    assert host.behind(2) == 0
    message = host.merge_message(2, "squash")
    git.run(["commit", "--allow-empty", "-m", "New work"], tree)
    if source == "remote":
        git.run(["push", "origin", branch], tree)
    elif source == "deleted":
        git.run(["push", "origin", "--delete", branch], tree)
    with pytest.raises(HostError):
        host.merge(2, "squash", message)
    assert git.resolve("main", bare) == before
    assert host.state(2) == "open"
    assert host.issue(1).state == "open"
    if source != "deleted":
        assert host.behind(2) == 0
        assert host.merge(2, "merge") == (branch, git.head(tree))


@pytest.mark.parametrize("origin", [False, True])
@pytest.mark.parametrize("method", ["merge", "squash"])
def test_a_files_merge_rechecks_the_base_checked_by_behind(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    origin: bool,
    method: str,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=origin)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    host = Files.at(tree)
    before = git.head(root)
    assert host.behind(2) == 0
    message = host.merge_message(2, method)
    other = root
    bare = tmp_path / "origin.git"
    if origin:
        other = tmp_path / "other"
        git.run(["clone", "-b", "main", str(bare), str(other)], tmp_path)
    git.run(["commit", "--allow-empty", "-m", "New base"], other)
    newer = git.head(other)
    if origin:
        git.run(["push", "origin", "main"], other)

    with pytest.raises(HostError, match="base branch changed"):
        host.merge(2, method, message)
    assert git.head(root) == (before if origin else newer)
    if origin:
        assert git.resolve("main", bare) == newer
    assert host.state(2) == "open"
    assert host.issue(1).state == "open"

    # A fresh check sees the lag and the caller can explicitly accept it.
    assert host.behind(2) == 1
    assert main(["merge", "1", "--method", method, "--force"]) == 0
    assert git.holds(git.head(root), newer, root)
    assert host.state(2) == "merged"
    assert host.issue(1).state == "closed"


@pytest.mark.parametrize("method", ["merge", "squash"])
def test_a_local_base_move_during_the_merge_is_preserved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    method: str,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    host = Files.at(tree)
    assert host.behind(2) == 0
    original = files._merge_by
    moved = ""

    def advance(*args):
        nonlocal moved
        git.run(["commit", "--allow-empty", "-m", "New base"], root)
        moved = git.head(root)
        original(*args)

    monkeypatch.setattr(files, "_merge_by", advance)
    with pytest.raises(HostError, match="checkout changed"):
        host.merge(2, method)
    assert moved
    assert git.head(root) == moved
    assert not (root / "trips.txt").exists()
    assert host.state(2) == "open"
    assert host.issue(1).state == "open"


def test_an_offline_base_advance_cannot_skip_the_check_as_already_merged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    host = Files.at(tree)
    assert host.behind(2) == 0
    git.run(["merge", "--ff-only", git.head(tree)], root)
    with pytest.raises(HostError, match="base branch changed"):
        host.merge(2, "merge")
    assert host.state(2) == "open"
    assert host.issue(1).state == "open"
    assert host.behind(2) == 0
    host.merge(2, "merge")
    assert host.state(2) == "merged"


@pytest.mark.parametrize("held", [False, True])
def test_a_checkout_hook_cannot_change_the_candidate_base(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    held: bool,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    bare = tmp_path / "origin.git"
    if held:
        git.run(["push", "origin", "HEAD:main"], tree)
    before = git.resolve("main", bare)
    host = Files.at(tree)
    assert host.behind(2) == 0
    hook = root / ".git/hooks/post-checkout"
    hook.write_text(
        "#!/bin/sh\ngit symbolic-ref -q HEAD || git commit --allow-empty -m hook\n"
    )
    hook.chmod(0o755)
    with pytest.raises(HostError, match="checkout changed"):
        host.merge(2, "merge")
    assert git.resolve("main", bare) == before
    assert git.resolve("feat-1-trips", bare) == git.head(tree)
    assert host.state(2) == "open"
    assert host.issue(1).state == "open"


@pytest.mark.parametrize("spelling", ["fork", "dot", "end-dot"])
def test_cleanup_skips_a_worktree_specific_fork(
    spelling: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    bare, fork = tmp_path / "origin.git", tmp_path / "fork.git"
    git.run(["clone", "--bare", str(bare), str(fork)], root)
    git.run(["config", "extensions.worktreeConfig", "true"], root)
    address = {
        "fork": str(fork),
        "dot": f"{tmp_path}/./origin.git",
        "end-dot": f"{bare}/.",
    }[spelling]
    git.run(["config", "--worktree", f"url.{address}.insteadOf", str(bare)], tree)
    assert git.run(["remote", "get-url", "--push", "origin"], tree).strip() == address
    assert git.run(["remote", "get-url", "--push", "origin"], root).strip() == str(bare)
    ref = "refs/heads/feat-1-trips"
    tip = git.resolve(ref, fork)
    assert main(["merge", "1", "--method", "squash"]) == 0
    assert git.resolve("refs/heads/main", bare) == git.head(root)
    assert git.resolve(ref, fork) == tip
    if spelling == "fork" or not HAS_HANDLES:
        assert "not deleted on origin" in capsys.readouterr().out
    else:
        assert "feat-1-trips deleted on origin" in capsys.readouterr().out
        with pytest.raises(git.GitError):
            git.resolve(ref, bare)


@pytest.mark.parametrize("redirect", [True, False])
def test_cleanup_respects_git_suffix_fallbacks(
    redirect: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    bare, fork = tmp_path / "origin.git", tmp_path / "fork.git"
    git.run(["clone", "--bare", str(bare), str(fork)], root)
    shared, alias = tmp_path / "origin", tmp_path / "fork"
    git.run(["remote", "set-url", "origin", str(shared)], root)
    git.run(["config", "extensions.worktreeConfig", "true"], root)
    if redirect:
        shared.mkdir()
        alias.symlink_to(shared, target_is_directory=True)
        git.run(["config", "--worktree", f"url.{alias}.insteadOf", str(shared)], tree)
    ref = "refs/heads/feat-1-trips"
    tip = git.resolve(ref, fork)
    assert main(["merge", "1", "--method", "squash"]) == 0
    assert git.resolve("refs/heads/main", bare) == git.head(root)
    assert git.resolve(ref, fork) == tip
    if redirect or not HAS_HANDLES:
        assert "not deleted on origin" in capsys.readouterr().out
    else:
        assert "feat-1-trips deleted on origin" in capsys.readouterr().out
        with pytest.raises(git.GitError):
            git.resolve(ref, bare)


@pytest.mark.parametrize("fallback", [True, False])
def test_cleanup_preserves_a_replacement_repository(
    fallback: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    bare, fork = tmp_path / "origin.git", tmp_path / "fork.git"
    git.run(["clone", "--bare", str(bare), str(fork)], root)
    address = tmp_path / "origin" if fallback else bare
    git.run(["remote", "set-url", "origin", str(address)], root)
    if fallback:
        git.run(["config", "extensions.worktreeConfig", "true"], root)
        git.run(
            ["config", "--worktree", f"url.{address}/..insteadOf", str(address)], tree
        )
    ref = "refs/heads/feat-1-trips"
    tip = git.resolve(ref, fork)
    run = git.run

    def replace_after_push(args, cwd, **kwargs):
        result = run(args, cwd, **kwargs)
        if args[0] == "push" and args[-1].endswith(":refs/heads/main"):
            if not fallback:
                bare.rename(tmp_path / "original.git")
            fork.rename(address)
        return result

    monkeypatch.setattr(git, "run", replace_after_push)
    assert main(["merge", "1", "--method", "squash"]) == 0
    assert not fork.exists()
    assert git.resolve(ref, address) == tip
    assert "not deleted on origin" in capsys.readouterr().out


def test_cleanup_rechecks_the_destination_across_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    bare, staged = tmp_path / "origin.git", tmp_path / "staged.git"
    git.run(["clone", "--bare", str(bare), str(staged)], root)
    shared = tmp_path / "origin"
    git.run(["remote", "set-url", "origin", str(shared)], root)
    git.run(["config", "extensions.worktreeConfig", "true"], root)
    git.run(["config", "--worktree", f"url.{bare}.insteadOf", str(shared)], tree)
    ref = "refs/heads/feat-1-trips"
    tip = git.resolve(ref, bare)
    run = git.run

    def install_before_push(args, cwd, **kwargs):
        if args[0] == "push" and args[-1].endswith(":refs/heads/main"):
            staged.rename(shared)
        return run(args, cwd, **kwargs)

    monkeypatch.setattr(git, "run", install_before_push)
    assert main(["merge", "1", "--method", "squash"]) == 0
    assert git.resolve("refs/heads/main", shared) == git.head(root)
    assert git.resolve(ref, bare) == tip
    assert "not deleted on origin" in capsys.readouterr().out


@pytest.mark.parametrize("during", ["publish", "delete"])
def test_cleanup_stays_with_the_published_repo(
    during: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    bare, staged = tmp_path / "origin.git", tmp_path / "staged.git"
    git.run(["clone", "--bare", str(bare), str(staged)], root)
    original = tmp_path / "original.git"
    ref = "refs/heads/feat-1-trips"
    tip = git.resolve(ref, bare)
    run = git.run

    def swap(args, cwd, **kwargs):
        if "push" not in args or ("--delete" in args) != (during == "delete"):
            return run(args, cwd, **kwargs)
        bare.rename(original)
        staged.rename(bare)
        try:
            return run(args, cwd, **kwargs)
        finally:
            bare.rename(staged)
            original.rename(bare)

    monkeypatch.setattr(git, "run", swap)
    assert main(["merge", "1", "--method", "squash"]) == 0
    untouched = bare if during == "publish" else staged
    assert git.resolve(ref, untouched) == tip


def test_cleanup_preserves_a_pinned_path_despite_rewrites(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files_repo.identity(monkeypatch)
    root = tmp_path / "project"
    bare = tmp_path / "origin.git"
    git.run(["init", "--quiet", str(root)], tmp_path)
    git.run(["init", "--quiet", "--bare", str(bare)], tmp_path)
    git.run(["remote", "add", "origin", str(bare)], root)
    git.run(["commit", "--allow-empty", "-m", "initial"], root)
    git.run(["push", "origin", "HEAD:refs/heads/topic"], root)
    git.run(["config", "url.other.insteadOf", "/proc/"], root)
    with git.cleanup_destination(root) as address:
        if not address:
            pytest.skip("no stable directory handle")
        git.delete_merged(root, "topic", git.head(root), address)
    with pytest.raises(git.GitError):
        git.resolve("refs/heads/topic", bare)


@pytest.mark.parametrize("escape", ["%FF", "%FE", "%00"])
def test_cleanup_skips_ambiguous_file_urls(tmp_path: Path, escape: str) -> None:
    # Distinct filesystem bytes can collapse to one Unicode replacement.
    # A NUL must never reach the subprocess argument list.
    replacement = tmp_path / "\ufffd"
    git.run(["init", "--bare", "--quiet", str(replacement)], tmp_path)
    assert not files._destination(f"{tmp_path.as_uri()}/{escape}", tmp_path)
    assert files._destination(replacement.as_uri(), tmp_path) == files._destination(
        str(replacement), tmp_path
    )


@pytest.mark.parametrize("rewrite", [False, True])
@needs_handles
def test_local_cleanup_uses_origin_with_an_explicit_push_url(
    rewrite: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    if rewrite:
        git.run(["config", f"url.{tmp_path}/other/.pushInsteadOf", "/proc/"], root)
        git.run(
            ["remote", "set-url", "--push", "origin", str(tmp_path / "origin.git")],
            root,
        )
    bare = tmp_path / "origin.git"
    tracking = "refs/remotes/origin/feat-1-trips"
    assert git.resolve(tracking, root) == git.head(tree)
    assert main(["merge", "1", "--method", "squash"]) == 0
    with pytest.raises(git.GitError):
        git.resolve("refs/heads/feat-1-trips", bare)
    with pytest.raises(git.GitError):
        git.resolve(tracking, root)


@needs_handles
def test_cleanup_never_rereads_origins_push_urls_for_deletion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    bare, other = tmp_path / "origin.git", tmp_path / "other.git"
    git.run(["clone", "--bare", str(bare), str(other)], root)
    run = git.run

    def change_origin(args, cwd, **kwargs):
        if "push" in args and "--delete" in args:
            run(["remote", "set-url", "--push", "origin", str(other)], tree)
        return run(args, cwd, **kwargs)

    monkeypatch.setattr(git, "run", change_origin)
    assert main(["merge", "1", "--method", "squash"]) == 0
    assert git.resolve("refs/heads/feat-1-trips", other) == git.head(tree)
    with pytest.raises(git.GitError):
        git.resolve("refs/heads/feat-1-trips", bare)


def test_cleanup_checks_the_published_base_for_network_remotes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=True)
    tree = _built(root, tmp_path, monkeypatch, capsys)
    _reviewed_and_accepted(tree, tmp_path, capsys)
    bare, other = tmp_path / "origin.git", tmp_path / "other.git"
    git.run(["clone", "--bare", str(bare), str(other)], root)
    run = git.run
    deletions = []
    monkeypatch.setattr(
        git, "origin_destination", lambda cwd: "https://git.example.test/team/r.git"
    )

    def publish_elsewhere(args, cwd, **kwargs):
        if "push" in args and "--delete" in args:
            deletions.append(args)
            return ""
        if args[0] == "push" and args[-1].endswith(":refs/heads/main"):
            return run(["push", "--quiet", str(other), args[-1]], cwd)
        return run(args, cwd, **kwargs)

    monkeypatch.setattr(git, "run", publish_elsewhere)
    assert main(["merge", "1", "--method", "squash"]) == 0
    assert git.resolve("refs/heads/main", other) == git.head(root)
    assert git.resolve("refs/heads/main", bare) != git.head(root)
    assert deletions == []
    assert "cannot verify push destination" in capsys.readouterr().out


@pytest.mark.parametrize("as_url", [False, True])
@pytest.mark.parametrize("separator", ["\u2028", "\u2029", "\u0085", "\v", "\r"])
def test_cleanup_keeps_unicode_separators_in_a_local_path(
    tmp_path: Path, as_url: bool, separator: str
) -> None:
    root = tmp_path / "project"
    bare = tmp_path / f"archive{separator}transit.git"
    git.run(["init", "--quiet", str(root)], tmp_path)
    git.run(["init", "--quiet", "--bare", str(bare)], tmp_path)
    address = bare.as_uri() if as_url else str(bare)
    git.run(["remote", "add", "origin", address], root)
    assert git.origin_destination(root) == address
    assert git.local_repository(address, root) == bare
