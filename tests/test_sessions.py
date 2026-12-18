from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest

from pacenotes import sessions
from pacenotes.cli import main
from pacenotes.sessions import CANNOT_TELL, HELD, LEFT, NOT_HERE, Holders
from pacenotes.templates import render, split_meta
from tests.conftest import FakeGh, FakeGit, issue

GONE = 2**30
MAIN = Path("/work/repo")
TREE = MAIN / ".claude" / "worktrees" / "feat-3-underway"


@pytest.fixture(autouse=True)
def checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The checkout and the issue's worktree are folders of the test's own."""
    main = tmp_path / "repo"
    monkeypatch.setattr(sys.modules[__name__], "MAIN", main)
    monkeypatch.setattr(
        sys.modules[__name__],
        "TREE",
        main / ".claude" / "worktrees" / "feat-3-underway",
    )


@pytest.fixture
def claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Claude Code's folder of the sessions running on the machine, empty."""
    folder = tmp_path / "claude"
    (folder / "sessions").mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(folder))
    return folder / "sessions"


def _session(
    sessions_folder: Path, label: str, cwd: Path, pid: int | None = None, **more: Any
) -> None:
    pid = os.getpid() if pid is None else pid
    found = {"pid": pid, "sessionId": f"id-{label}", "cwd": str(cwd), "name": label}
    path = sessions_folder / f"{label}.json"
    path.write_text(json.dumps({**found, **more}), encoding="utf-8")


def _worktrees(
    fake_git: FakeGit,
    *trees: tuple[Path, str],
    gone: tuple[Path, ...] = (),
    locked: tuple[Path, ...] = (),
) -> None:
    """The folders git lists, made but those gone."""
    for path, _ in trees:
        if path not in gone + locked:
            path.mkdir(parents=True, exist_ok=True)
    listed = "".join(
        f"worktree {path}\0HEAD abc\0"
        + (f"branch refs/heads/{branch}\0" if branch else "detached\0")
        + (
            "prunable gitdir file points to non-existent location\0"
            if path in gone
            else ""
        )
        + ("locked claude agent\0" if path in locked else "")
        + "\0"
        for path, branch in trees
    )
    fake_git.on("worktree", "list", "--porcelain", "-z", returns=listed)


def _owns(branch: str) -> bool:
    return branch.startswith("feat-3-")


def _no_heads() -> list[str]:
    return []


def _next(fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]) -> list[str]:
    fake_gh.on("issue", "list", returns=[issue(3, "status:doing", title="Underway")])
    assert main(["next"]) == 0
    return capsys.readouterr().out.splitlines()


def test_a_session_in_the_issues_worktree_holds_it(
    claude: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _session(claude, "other", TREE / "plugin")
    _worktrees(fake_git, (MAIN, "develop"), (TREE, "feat-3-underway"))

    lines = _next(fake_gh, capsys)

    assert lines[-1].split("held by: ")[1] == (
        f"session other (pid {os.getpid()}) in {TREE / 'plugin'}"
    )


def test_an_issue_checked_out_here_with_no_session_in_it_is_left(
    claude: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _session(claude, "elsewhere", MAIN)
    _worktrees(fake_git, (MAIN, "develop"), (TREE, "worktree-feat-3-underway"))

    lines = _next(fake_gh, capsys)

    assert lines[-1].split("held by: ")[1] == f"no session, left in {TREE}"


def test_an_issue_checked_out_nowhere_here_is_not_here(
    claude: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _worktrees(fake_git, (MAIN, "develop"))
    fake_gh.on("issue", "view", returns={**issue(3), "state": "OPEN", "body": ""})

    lines = _next(fake_gh, capsys)

    assert lines[-1].split("held by: ")[1] == (
        "no session here, its branch is checked out in no folder of this machine"
    )


def test_with_no_session_folder_it_cannot_tell(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    lines = _next(fake_gh, capsys)

    assert (
        lines[-1]
        .split("held by: ")[1]
        .startswith("cannot tell, no Claude Code session folder at ")
    )


def test_a_session_file_it_cannot_read_makes_it_unable_to_tell(
    claude: Path, fake_git: FakeGit
) -> None:
    (claude / "broken.json").write_text("{not json", encoding="utf-8")
    (claude / "odd.json").write_text('{"pid": "1"}', encoding="utf-8")
    _worktrees(fake_git, (TREE, "feat-3-underway"))

    for name in ("broken", "odd"):
        hold = Holders(MAIN).of(_owns, _no_heads)
        assert hold.answer == CANNOT_TELL
        assert f"{name}.json" in hold.why
        (claude / f"{name}.json").unlink()

    assert Holders(MAIN).of(_owns, _no_heads).answer == LEFT


def test_on_windows_it_cannot_tell(
    claude: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")

    hold = Holders(MAIN).of(_owns, _no_heads)

    assert hold.answer == CANNOT_TELL
    assert "Windows" in hold.why


def test_a_session_ended_or_the_current_one_holds_nothing(
    claude: Path, fake_git: FakeGit, monkeypatch: pytest.MonkeyPatch
) -> None:
    _session(claude, "ended", TREE, pid=GONE)
    _session(claude, "me", TREE)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "id-me")
    _worktrees(fake_git, (MAIN, "develop"), (TREE, "feat-3-underway"))

    assert Holders(MAIN).of(_owns, _no_heads).answer == LEFT

    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID")
    held = Holders(MAIN).of(_owns, _no_heads)
    assert held.answer == HELD
    assert [s.name for s in held.sessions] == ["me"]


def test_a_session_in_a_worktree_inside_the_main_checkout_is_in_that_worktree(
    claude: Path, fake_git: FakeGit
) -> None:
    other = MAIN / ".claude" / "worktrees" / "bug-9-else"
    _session(claude, "on-nine", other)
    _worktrees(fake_git, (MAIN, "feat-3-underway"), (other, "bug-9-else"))

    hold = Holders(MAIN).of(_owns, _no_heads)

    assert (hold.answer, hold.folders) == (LEFT, (MAIN,))


def test_the_head_of_its_pull_request_is_its_branch_when_none_is_named_for_it(
    claude: Path, fake_git: FakeGit
) -> None:
    custom = MAIN / ".claude" / "worktrees" / "custom"
    _session(claude, "custom", custom)
    _worktrees(fake_git, (MAIN, "develop"), (custom, "my-own-name"))

    hold = Holders(MAIN).of(_owns, lambda: ["my-own-name"])

    assert hold.answer == HELD


def test_the_pull_requests_are_asked_only_when_no_branch_named_for_it_is_here(
    claude: Path, fake_git: FakeGit
) -> None:
    _worktrees(fake_git, (TREE, "feat-3-underway"))

    def refused() -> list[str]:
        raise AssertionError("the pull requests were asked")

    assert Holders(MAIN).of(_owns, refused).answer == LEFT


def test_an_issue_not_built_here_is_said_so(claude: Path, fake_git: FakeGit) -> None:
    _worktrees(fake_git, (MAIN, "develop"))

    assert Holders(MAIN).of(_owns, _no_heads).answer == NOT_HERE


def test_an_unnamed_session_is_named_by_its_process(
    claude: Path, fake_git: FakeGit
) -> None:
    _session(claude, "x", TREE, name="")
    _worktrees(fake_git, (TREE, "feat-3-underway"))

    held = Holders(MAIN).of(_owns, _no_heads)

    assert held.said() == f"session of pid {os.getpid()} in {TREE}"


def test_another_repository_than_this_folders_cannot_tell(
    claude: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_git.on("remote", "-v", returns="origin git@github.com:o/r.git (fetch)\n")
    fake_gh.on("issue", "list", returns=[issue(3, "status:doing")])

    assert main(["next", "--repo", "someone/else", "--json"]) == 0

    held = json.loads(capsys.readouterr().out)["doing"][0]["held_by"]
    assert held["answer"] == CANNOT_TELL
    assert held["why"] == "this folder is no checkout of someone/else"


def test_next_json_gives_who_holds_each_issue_being_built(
    claude: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _session(claude, "other", TREE)
    _worktrees(fake_git, (TREE, "feat-3-underway"))
    fake_gh.on("issue", "list", returns=[issue(3, "status:doing")])

    assert main(["next", "--json"]) == 0

    held = json.loads(capsys.readouterr().out)["doing"][0]["held_by"]
    assert held["answer"] == HELD
    assert held["sessions"] == [{"name": "other", "pid": os.getpid(), "cwd": str(TREE)}]
    assert held["folders"] == [str(TREE)]


def test_the_sessions_folder_is_claude_codes_own(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    assert sessions.folder() == tmp_path / "home" / ".claude" / "sessions"

    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "other"))
    assert sessions.folder() == tmp_path / "other" / "sessions"


def _shown(
    fake_gh: FakeGh, fake_git: FakeGit, status: str, capsys: pytest.CaptureFixture[str]
) -> str:
    fake_git.on("branch", fails="not a git repository")
    fake_gh.on(
        "issue",
        "view",
        returns={
            **issue(3, "type:feature", status, title="Underway"),
            "state": "OPEN",
            "body": split_meta(render("feature"))[1],
            "comments": [],
        },
    )
    assert main(["show", "3", "--comments", "none"]) == 0
    return capsys.readouterr().out


def test_show_says_who_holds_an_issue_being_built(
    claude: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _session(claude, "other", TREE)
    _worktrees(fake_git, (MAIN, "develop"), (TREE, "feat-3-underway"))

    out = _shown(fake_gh, fake_git, "status:doing", capsys)

    assert f"\nheld by: session other (pid {os.getpid()}) in {TREE}\n" in out


def test_show_says_nothing_of_who_holds_an_issue_not_being_built(
    claude: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out = _shown(fake_gh, fake_git, "status:ready", capsys)

    assert "held by" not in out
    assert not [call for call in fake_git.calls if call[:2] == ["worktree", "list"]]


def _closed_by_nine(fake_gh: FakeGh, head: str = "my-own-name") -> None:
    fake_gh.on("issue", "list", returns=[issue(3, "status:doing")])
    fake_gh.on(
        "issue",
        "view",
        returns={
            **issue(3, "status:doing"),
            "state": "OPEN",
            "body": "",
            "closedByPullRequestsReferences": [
                {"number": 9, "url": "https://github.com/o/r/pull/9"}
            ],
        },
    )
    fake_gh.on(
        "pr",
        "view",
        returns={
            "number": 9,
            "url": "https://github.com/o/r/pull/9",
            "state": "OPEN",
            "headRefName": head,
        },
    )


def test_next_finds_the_branch_of_the_issues_pull_request_as_show_does(
    claude: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    custom = MAIN / ".claude" / "worktrees" / "custom"
    _session(claude, "custom", custom)
    _worktrees(fake_git, (MAIN, "develop"), (custom, "my-own-name"))
    _closed_by_nine(fake_gh)

    assert main(["next", "--json"]) == 0

    held = json.loads(capsys.readouterr().out)["doing"][0]["held_by"]
    assert (held["answer"], held["folders"]) == (HELD, [str(custom)])


def test_a_pull_request_that_cannot_be_read_makes_it_unable_to_tell(
    claude: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _worktrees(fake_git, (MAIN, "develop"))
    _closed_by_nine(fake_gh)
    fake_gh.on("pr", "view", fails="gh: API rate limit exceeded")

    assert main(["next", "--json"]) == 0

    held = json.loads(capsys.readouterr().out)["doing"][0]["held_by"]
    assert held["answer"] == CANNOT_TELL
    assert held["why"] == (
        "its pull requests cannot be read: gh: API rate limit exceeded"
    )


@pytest.mark.skipif(not Path("/proc/self/stat").exists(), reason="Linux's /proc")
def test_a_process_that_took_an_ended_sessions_pid_holds_nothing(
    claude: Path, fake_git: FakeGit
) -> None:
    started = sessions._started(os.getpid())
    _session(claude, "ended", TREE, procStart="1")
    _worktrees(fake_git, (TREE, "feat-3-underway"))

    assert started is not None
    assert Holders(MAIN).of(_owns, _no_heads).answer == LEFT

    _session(claude, "ended", TREE, procStart=started)
    assert Holders(MAIN).of(_owns, _no_heads).answer == HELD


def test_a_worktree_whose_folder_is_gone_holds_the_issue_nowhere(
    claude: Path, fake_git: FakeGit
) -> None:
    _worktrees(fake_git, (MAIN, "develop"), (TREE, "feat-3-underway"), gone=(TREE,))

    assert Holders(MAIN).of(_owns, _no_heads).answer == NOT_HERE


@pytest.mark.parametrize("pid", ["0", "-1", "true"])
def test_a_session_file_with_no_process_id_cannot_be_read(
    claude: Path, pid: str
) -> None:
    (claude / "odd.json").write_text(f'{{"pid": {pid}, "cwd": "/x"}}', encoding="utf-8")

    hold = Holders(MAIN).of(_owns, _no_heads)

    assert hold.answer == CANNOT_TELL
    assert "odd.json is not a Claude Code session" in hold.why


@pytest.mark.parametrize(
    ("state", "rebased", "answer"),
    [
        ("rebase-merge", "feat-3-underway", HELD),
        ("rebase-apply", "feat-3-underway", HELD),
        ("rebase-merge", "bug-9-else", NOT_HERE),
        ("", "", NOT_HERE),
    ],
)
def test_a_worktree_rebasing_the_issues_branch_is_the_issues(
    claude: Path,
    fake_git: FakeGit,
    tmp_path: Path,
    state: str,
    rebased: str,
    answer: str,
) -> None:
    gitdir = tmp_path / "gitdir"
    gitdir.mkdir()
    if state:
        (gitdir / state).mkdir()
        (gitdir / state / "head-name").write_text(
            f"refs/heads/{rebased}\n", encoding="utf-8"
        )
    fake_git.on("rev-parse", "--absolute-git-dir", returns=f"{gitdir}\n")
    _session(claude, "rebasing", TREE)
    _worktrees(fake_git, (MAIN, "develop"), (TREE, ""))

    assert Holders(MAIN).of(_owns, _no_heads).answer == answer


@pytest.mark.parametrize("branch", ["feat-3-underway", ""])
def test_a_locked_worktree_whose_folder_is_gone_holds_the_issue_nowhere(
    claude: Path, fake_git: FakeGit, branch: str
) -> None:
    _worktrees(fake_git, (MAIN, "develop"), (TREE, branch), locked=(TREE,))

    assert Holders(MAIN).of(_owns, _no_heads).answer == NOT_HERE
    assert ["rev-parse", "--absolute-git-dir"] not in fake_git.calls


def test_a_folder_made_again_where_a_worktree_was_is_no_worktree(
    claude: Path, fake_git: FakeGit
) -> None:
    _worktrees(fake_git, (MAIN, "develop"), (TREE, ""), gone=(TREE,))
    TREE.mkdir(parents=True)

    assert Holders(MAIN).of(_owns, _no_heads).answer == NOT_HERE
    assert ["rev-parse", "--absolute-git-dir"] not in fake_git.calls


def test_a_session_in_a_worktree_whose_folder_is_gone_holds_no_outer_folder(
    claude: Path, fake_git: FakeGit
) -> None:
    gone = MAIN / ".claude" / "worktrees" / "bug-9-else"
    _session(claude, "in-gone", gone)
    _worktrees(
        fake_git, (MAIN, "feat-3-underway"), (gone, "bug-9-else"), locked=(gone,)
    )

    hold = Holders(MAIN).of(_owns, _no_heads)

    assert (hold.answer, hold.folders) == (LEFT, (MAIN,))


def test_next_only_offers_abandoned_work_after_its_blocker_closes(
    claude: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _worktrees(fake_git, (MAIN, "develop"), (TREE, "feat-3-underway"))
    doing = issue(3, "status:doing")
    blocker = issue(2)
    blocker["state"] = "OPEN"
    doing["blockedBy"] = {"nodes": [blocker], "totalCount": 1}
    fake_gh.on("issue", "list", returns=[doing])

    assert main(["next"]) == 0
    out = capsys.readouterr().out
    assert "Blocked:" in out
    assert "Issue 3 (waits on #2)" in out
    assert "held by:" not in out
    assert main(["next", "--json"]) == 0
    found = json.loads(capsys.readouterr().out)
    assert found["next"] == found["doing"] == []
    (waiting,) = found["blocked"]
    assert waiting["number"] == 3
    assert waiting["status"] == "doing"
    assert waiting["waits_on"] == ["#2"]

    blocker["state"] = "CLOSED"
    assert main(["next"]) == 0
    assert f"held by: no session, left in {TREE}" in capsys.readouterr().out
    assert main(["next", "--json"]) == 0
    found = json.loads(capsys.readouterr().out)
    assert found["blocked"] == []
    assert found["doing"][0]["held_by"]["answer"] == LEFT
