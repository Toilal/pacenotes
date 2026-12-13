"""An issue that waits on another one, through GitHub's *blocked by* links: left out of
what to take until its blockers are closed."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pacenotes.cli import main
from pacenotes.github import issue_of
from pacenotes.issues import held, ranked
from tests.conftest import FakeGh, FakeGit, issue


def _blocker(number: int, state: str = "OPEN", repo: str = "o/r") -> dict[str, Any]:
    return {
        "number": number,
        "state": state,
        "title": f"Issue {number}",
        "url": f"https://github.com/{repo}/issues/{number}",
    }


def _waiting(
    number: int, *blockers: dict[str, Any], labels: tuple[str, ...] = ()
) -> dict[str, Any]:
    found = issue(number, *labels)
    found["blockedBy"] = {"nodes": list(blockers), "totalCount": len(blockers)}
    return found


def test_an_issue_waits_on_its_open_blockers_alone() -> None:
    item = _waiting(
        5,
        _blocker(2),
        _blocker(3, "CLOSED"),
        _blocker(9, repo="other/place"),
    )

    assert issue_of(item).waits_on == ("#2", "other/place#9")
    assert issue_of(issue(5)).waits_on == ()


@pytest.mark.parametrize("state", ["OPEN", "CLOSED"])
def test_next_holds_an_issue_while_its_blocker_is_open(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str], state: str
) -> None:
    fake_gh.on(
        "issue",
        "list",
        returns=[
            _waiting(5, _blocker(2, state), labels=("status:ready", "priority:high")),
            issue(2, "priority:low"),
        ],
    )

    assert main(["next"]) == 0
    out = capsys.readouterr().out
    taken, _, blocked = out.partition("Blocked:")
    if state == "OPEN":
        assert "#5" not in taken
        assert "Issue 5 (waits on #2)" in blocked
    else:
        assert taken.splitlines()[1].split()[0] == "#5"
        assert not blocked

    assert main(["next", "--json"]) == 0
    found = json.loads(capsys.readouterr().out)
    to_take = [i["number"] for i in found["next"]]
    held = {i["number"]: i["waits_on"] for i in found["blocked"]}
    if state == "OPEN":
        assert (to_take, held) == ([2], {5: ["#2"]})
    else:
        assert (to_take, held) == ([5, 2], {})


def test_an_issue_being_built_stays_with_those_being_built() -> None:
    doing = issue_of(_waiting(5, _blocker(2), labels=("status:doing",)))

    assert ranked([doing]) == []
    assert held([doing]) == []


def test_next_asks_github_for_the_links(fake_gh: FakeGh) -> None:
    fake_gh.on("issue", "list", returns=[])

    assert main(["next"]) == 0

    assert "blockedBy" in fake_gh.calls[0][fake_gh.calls[0].index("--json") + 1]


def test_show_names_the_open_blockers_and_runs_nothing_until_they_close(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_git.on("branch", fails="not a git repository")
    shown = _waiting(5, _blocker(2), _blocker(3, "CLOSED"), labels=("status:ready",))
    fake_gh.on("issue", "view", returns={**shown, "state": "OPEN", "comments": []})

    assert main(["show", "5"]) == 0
    out = capsys.readouterr().out
    assert "\nwaits on #2\n" in out
    assert out.endswith("next: nothing until #2 is closed\n")

    assert main(["show", "5", "--json"]) == 0
    found = json.loads(capsys.readouterr().out)
    assert found["waits_on"] == ["#2"]
    assert found["next"] == {"skill": None, "why": "nothing until #2 is closed"}


def test_new_opens_the_issue_blocked_by_those_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_gh: FakeGh
) -> None:
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    fake_gh.on("issue", "create", returns="https://github.com/o/r/issues/12\n")

    fake_gh.on("issue", "edit")

    assert main(["new", "feature", "--title", "T", "--blocked-by", "2", "3"]) == 0

    create, link = fake_gh.calls
    assert "--blocked-by" not in create
    assert link == ["issue", "edit", "12", "--add-blocked-by", "2,3"]


def test_new_whose_links_fail_gives_the_issue_it_opened(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    fake_gh.on("issue", "create", returns="https://github.com/o/r/issues/12\n")
    fake_gh.on("issue", "edit", fails="issue #999 not found")

    assert main(["new", "feature", "--title", "T", "--blocked-by", "999"]) == 1

    out, err = capsys.readouterr()
    assert out == "#12 https://github.com/o/r/issues/12\n"
    assert "#12 is opened, not its links: issue #999 not found" in err
    assert "pacenotes set 12 --blocked-by" in err


def _links(fake_gh: FakeGh, *blockers: dict[str, Any]) -> None:
    fake_gh.on("issue", "view", returns=_waiting(7, *blockers))


def test_set_adds_and_removes_links_alone(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _links(fake_gh, _blocker(4))
    fake_gh.on("issue", "edit")

    assert main(["set", "7", "--blocked-by", "2", "3", "--not-blocked-by", "4"]) == 0

    assert fake_gh.calls[1:] == [
        ["issue", "edit", "7", "--add-blocked-by", "2,3"],
        ["issue", "edit", "7", "--remove-blocked-by", "4"],
    ]
    assert capsys.readouterr().out == (
        "#7: +blocked-by:#2 +blocked-by:#3 -blocked-by:#4\n"
    )


def test_set_changes_labels_and_links_together(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on(
        "issue", "view", returns={**_waiting(7, labels=("priority:low",)), "body": ""}
    )
    fake_gh.on("issue", "edit")

    assert main(["set", "7", "--priority", "high", "--blocked-by", "2"]) == 0

    assert capsys.readouterr().out == (
        "#7: +priority:high -priority:low +blocked-by:#2\n"
    )


def test_set_with_nothing_names_the_links_too(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["set", "7"]) == 1

    assert "--blocked-by" in capsys.readouterr().err


def test_show_waits_on_several_blockers_in_one_sentence(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_git.on("branch", fails="not a git repository")
    shown = _waiting(5, _blocker(2), _blocker(3), labels=("status:ready",))
    fake_gh.on("issue", "view", returns={**shown, "state": "OPEN", "comments": []})

    assert main(["show", "5"]) == 0

    out = capsys.readouterr().out
    assert "\nwaits on #2, #3\n" in out
    assert out.endswith("next: nothing until #2 and #3 are closed\n")


def test_search_json_gives_what_an_issue_waits_on(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on("issue", "list", returns=[{**_waiting(5, _blocker(2)), "state": "OPEN"}])

    assert main(["search", "trips", "--json"]) == 0

    assert "blockedBy" in fake_gh.calls[0][fake_gh.calls[0].index("--json") + 1]
    assert json.loads(capsys.readouterr().out)[0]["waits_on"] == ["#2"]


def test_set_changes_only_the_links_that_differ(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _links(fake_gh, _blocker(2, "CLOSED"), _blocker(9, repo="other/place"))
    fake_gh.on("issue", "edit")

    assert (
        main(["set", "7", "--blocked-by", "2", "3", "3", "--not-blocked-by", "9"]) == 0
    )

    assert fake_gh.calls[1:] == [["issue", "edit", "7", "--add-blocked-by", "3"]]
    assert capsys.readouterr().out == "#7: +blocked-by:#3\n"

    assert main(["set", "7", "--blocked-by", "2"]) == 0
    assert capsys.readouterr().out == "#7: nothing to change\n"


def test_set_failing_on_a_link_says_what_it_changed_already(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on(
        "issue", "view", returns={**_waiting(7, labels=("priority:low",)), "body": ""}
    )
    fake_gh.on("issue", "edit")
    fake_gh.on("issue", "edit", "7", "--add-blocked-by", fails="issue #99 not found")

    assert main(["set", "7", "--priority", "high", "--blocked-by", "99"]) == 1

    assert (
        capsys.readouterr()
        .err.rstrip()
        .endswith("issue #99 not found (done on #7: +priority:high -priority:low)")
    )


def test_set_failing_before_any_change_says_the_error_alone(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _links(fake_gh)
    fake_gh.on("issue", "edit", "7", "--add-blocked-by", fails="issue #99 not found")

    assert main(["set", "7", "--blocked-by", "99"]) == 1

    assert capsys.readouterr().err.rstrip().endswith("issue #99 not found")


def _viewed(fake_gh: FakeGh, *issues: dict[str, Any]) -> None:
    for item in issues:
        answer = {"state": "OPEN", "comments": [], **item}
        fake_gh.on("issue", "view", str(item["number"]), returns=answer)


def _series(capsys: pytest.CaptureFixture[str], *numbers: int) -> dict[int, Any]:
    assert main(["next", *map(str, numbers), "--json"]) == 0
    found = json.loads(capsys.readouterr().out)
    return {i["number"]: (i["start"], i["after"], i["why"]) for i in found["series"]}


def test_a_series_starts_its_independent_issues_together(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _viewed(fake_gh, issue(4, "status:ready"), issue(7, "status:refine"))

    assert main(["next", "7", "4"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "Series of 2, up to 3 at once (autopilot.parallel):"
    assert [line.split()[0] for line in lines[1:]] == ["#7", "#4"]
    assert all(line.endswith("→ now") for line in lines[1:])


def test_a_series_starts_an_issue_once_the_one_it_waits_on_is_closed(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _viewed(fake_gh, issue(2, "status:ready"), _waiting(5, _blocker(2)))

    assert _series(capsys, 5, 2) == {5: ("after", [2], ""), 2: ("now", [], "")}
    assert main(["next", "5", "2"]) == 0
    assert "Issue 5 (waits on #2) → after #2" in capsys.readouterr().out

    _viewed(
        fake_gh, {**issue(2), "state": "CLOSED"}, _waiting(5, _blocker(2, "CLOSED"))
    )

    assert _series(capsys, 5, 2) == {5: ("now", [], ""), 2: ("left", [], "closed")}


def test_a_series_leaves_what_cannot_start_and_says_why(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _viewed(
        fake_gh,
        issue(1, "status:blocked"),
        _waiting(2, _blocker(1)),
        _waiting(3, _blocker(9)),
        _waiting(4, _blocker(5)),
        _waiting(5, _blocker(4)),
        _waiting(6, _blocker(2)),
        _waiting(7, _blocker(8)),
        issue(8),
        _waiting(10, _blocker(4)),
        _waiting(11, _blocker(12)),
        _waiting(12, _blocker(13)),
        _waiting(13, _blocker(11)),
    )

    assert _series(capsys, 1, 2, 3, 4, 5, 6, 7, 8, 10, 11, 12, 13) == {
        1: ("left", [], "blocked"),
        2: ("left", [], "after #1, left"),
        3: ("left", [], "waits on #9"),
        4: ("left", [], "waits on each other: #4, #5"),
        5: ("left", [], "waits on each other: #4, #5"),
        6: ("left", [], "after #2, left"),
        7: ("after", [8], ""),
        8: ("now", [], ""),
        10: ("left", [], "after #4, left"),
        11: ("left", [], "waits on each other: #11, #12, #13"),
        12: ("left", [], "waits on each other: #11, #12, #13"),
        13: ("left", [], "waits on each other: #11, #12, #13"),
    }


@pytest.mark.parametrize(("written", "parallel"), [("", 3), ("1", 1), ("5", 5)])
def test_a_series_says_how_many_run_at_once(
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    written: str,
    parallel: int,
) -> None:
    if written:
        config = tmp_path / "home" / ".pacenotes" / "config.yaml"
        config.parent.mkdir(parents=True)
        config.write_text(f"autopilot: {{parallel: {written}}}\n")
    _viewed(fake_gh, issue(4))

    assert main(["next", "4", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["parallel"] == parallel


def test_a_series_takes_no_limit(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["next", "4", "--limit", "2"]) == 2
    assert "not both" in capsys.readouterr().err
    assert fake_gh.calls == []
