from __future__ import annotations

import pytest

from pacenotes.cli import main
from pacenotes.commands import checks
from pacenotes.host import Check
from tests.conftest import FakeGh, FakeGit
from tests.test_host import GitHubWorld


@pytest.fixture
def world(fake_gh: FakeGh, fake_git: FakeGit) -> GitHubWorld:
    world = GitHubWorld(fake_gh)
    world.issue(5, closed_by=[9])
    world.change_request(9, head="trips", closes=[5])
    fake_git.on("branch", "--show-current", returns="trips\n")
    fake_gh.on(
        "repo", "view", "--json", "nameWithOwner", returns={"nameWithOwner": "o/r"}
    )
    return world


def test_checks_all_passed_exit_zero(
    world: GitHubWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    world.checks(9, Check("tests", "passed", "https://h/1"), Check("docs", "skipped"))

    assert main(["checks", "5"]) == 0

    out = capsys.readouterr().out
    assert "passed   tests  https://h/1" in out
    assert "skipped  docs" in out
    assert out.splitlines()[-1] == "PR #9: 2 check(s), none failed nor pending"


@pytest.mark.parametrize("state", ["failed", "pending"])
def test_a_check_failed_or_pending_exits_one(
    world: GitHubWorld, capsys: pytest.CaptureFixture[str], state: str
) -> None:
    world.checks(9, Check("tests", "passed"), Check("build", state))

    assert main(["checks", "5"]) == 1

    assert capsys.readouterr().out.splitlines()[-1] == (
        f"PR #9: 2 check(s), {state} left"
    )


def test_watch_waits_until_none_is_pending(
    world: GitHubWorld,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    world.checks(9, Check("tests", "pending"))
    waited: list[float] = []

    def wait(seconds: float) -> None:
        waited.append(seconds)
        world.checks(9, Check("tests", "passed"))

    monkeypatch.setattr(checks.time, "sleep", wait)

    assert main(["checks", "5", "--watch"]) == 0

    assert waited == [checks.WAIT]
    assert capsys.readouterr().out.startswith("passed  tests")


def test_no_check_yet_is_not_green(
    world: GitHubWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    world.checks(9)

    assert main(["checks", "5"]) == 1

    assert capsys.readouterr().out == "PR #9: no check on its last commit yet\n"


def test_watch_waits_for_the_first_check(
    world: GitHubWorld,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    world.checks(9)
    waited: list[float] = []

    def wait(seconds: float) -> None:
        waited.append(seconds)
        if len(waited) == 2:
            world.checks(9, Check("tests", "passed"))

    monkeypatch.setattr(checks.time, "sleep", wait)

    assert main(["checks", "5", "--watch"]) == 0

    assert waited == [checks.WAIT, checks.WAIT]
    assert capsys.readouterr().out.startswith("passed  tests")


def test_a_repository_that_runs_no_check_passes_once_the_watch_is_over(
    world: GitHubWorld,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    world.checks(9)
    waited: list[float] = []
    monkeypatch.setattr(checks.time, "sleep", waited.append)

    assert main(["checks", "5", "--watch"]) == 0

    assert len(waited) == checks.FIRST_TRIES - 1
    assert capsys.readouterr().out == (
        "PR #9: no check on its last commit after 5 minutes: the repository runs none\n"
    )


def test_an_issue_without_a_pull_request_is_said(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    GitHubWorld(fake_gh).issue(5)
    fake_gh.on("pr", "list", returns=[])
    fake_git.on("branch", "--show-current", returns="trips\n")

    assert main(["checks", "5"]) == 1

    assert capsys.readouterr().err == "pacenotes: #5 has no pull request\n"


def test_a_check_cancelled_on_github_failed(fake_gh: FakeGh) -> None:
    from pacenotes.github import GitHub

    fake_gh.on(
        "pr", "checks", "9", returns=[{"name": "ci", "bucket": "cancel", "link": ""}]
    )

    assert GitHub("o/r").checks(9) == [Check("ci", "failed")]


def test_watch_does_not_wait_on_a_blocked_check(
    world: GitHubWorld,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from pacenotes.github import GitHub

    found = [Check("tests", "passed"), Check("deploy", "blocked")]
    monkeypatch.setattr(GitHub, "checks", lambda self, number: found)
    waited: list[float] = []
    monkeypatch.setattr(checks.time, "sleep", waited.append)

    assert main(["checks", "5", "--watch"]) == 1

    assert waited == []
    assert capsys.readouterr().out.splitlines()[-1] == (
        "PR #9: 2 check(s), blocked left"
    )


def test_a_ci_that_never_reports_on_the_last_commit_is_not_green(
    world: GitHubWorld,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from pacenotes.github import GitHub

    monkeypatch.setattr(GitHub, "checks", lambda self, number: None)
    waited: list[float] = []
    monkeypatch.setattr(checks.time, "sleep", waited.append)

    assert main(["checks", "5", "--watch"]) == 1

    assert len(waited) == checks.FIRST_TRIES - 1
    assert capsys.readouterr().out == "PR #9: no check on its last commit yet\n"


@pytest.mark.parametrize("ran", [True, False])
def test_watch_reads_checks_beyond_the_latest_hundred_commits(
    world: GitHubWorld,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    ran: bool,
) -> None:
    world.checks(9)
    world.earlier_checks(*([None] * 100), previous="older", total=102 if ran else 101)
    world.earlier_checks(
        "SUCCESS" if ran else None,
        before="older",
        previous="oldest" if ran else None,
        total=102 if ran else 101,
    )
    monkeypatch.setattr("time.sleep", lambda _: None)

    assert main(["checks", "5", "--watch"]) == int(ran)
    assert ("runs none" in capsys.readouterr().out) is not ran
    pages = [call for call in world.fake.calls if call[:2] == ["api", "graphql"]]
    assert len(pages) == 2 * checks.FIRST_TRIES
    assert "before=older" in pages[1]
    assert "before:$before" in pages[0][3]


@pytest.mark.parametrize("cursor", ["", "older"])
def test_watch_refuses_incomplete_check_history(
    world: GitHubWorld,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    cursor: str,
) -> None:
    world.checks(9)
    world.earlier_checks(None, previous="older", total=3)
    world.earlier_checks(None, before="older", previous=cursor, total=3)
    monkeypatch.setattr("time.sleep", lambda _: pytest.fail("unexpected wait"))

    assert main(["checks", "5", "--watch"]) == 1
    assert "check history" in capsys.readouterr().err


def test_unreadable_history_is_no_proof_that_ci_is_absent(
    world: GitHubWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    world.fake.on("pr", "checks", "9", fails="no checks reported")
    world.fake.on("api", "graphql", returns="{")

    assert main(["checks", "5", "--watch"]) == 1
    assert "check history" in capsys.readouterr().err


@pytest.mark.parametrize(("total", "tip"), [(1325, "tip"), (250, "changed")])
def test_watch_requires_the_full_commit_count(
    world: GitHubWorld,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    total: int,
    tip: str,
) -> None:
    world.checks(9)
    world.earlier_checks(*([None] * 100), previous="older", total=total)
    world.earlier_checks(
        *([None] * 100), before="older", previous="oldest", total=total
    )
    world.earlier_checks(*([None] * 50), before="oldest", total=total, tip=tip)
    monkeypatch.setattr("time.sleep", lambda _: None)

    assert main(["checks", "5", "--watch"]) == 1
    assert "check history" in capsys.readouterr().err
