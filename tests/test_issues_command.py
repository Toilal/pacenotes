"""`pacenotes issues` lists every issue, the open ones then the closed ones, each with
where it stands and its "In short" text."""

from __future__ import annotations

import json
from typing import Any

import pytest

from pacenotes.cli import main
from pacenotes.sections import fill
from pacenotes.templates import render as template

from .conftest import FakeGh


def _item(number: int, state: str = "OPEN", **more: Any) -> dict[str, Any]:
    return {
        "number": number,
        "title": f"Issue {number}",
        "state": state,
        "stateReason": more.pop("reason", None),
        "labels": [{"name": label} for label in more.pop("labels", [])],
        "body": more.pop("body", ""),
        "closedAt": more.pop("closed_at", None),
        "url": f"https://github.com/o/r/issues/{number}",
    }


@pytest.fixture
def listed(fake_gh: FakeGh) -> list[dict[str, Any]]:
    items = [
        _item(3, labels=["type:bug", "priority:high", "size:S", "status:ready"]),
        _item(9, labels=["type:feature"]),
        _item(1, "CLOSED", reason="COMPLETED", closed_at="2026-12-01T00:00:00Z"),
        _item(2, "CLOSED", reason="NOT_PLANNED", closed_at="2026-12-03T00:00:00Z"),
        _item(4, "CLOSED", reason="DUPLICATE", closed_at="2026-12-02T00:00:00Z"),
        _item(5, "CLOSED", reason=None, closed_at="2026-11-01T00:00:00Z"),
    ]
    fake_gh.on("issue", "list", returns=items)
    return items


@pytest.mark.usefixtures("listed")
def test_the_open_issues_come_first_then_the_closed_ones_latest_first(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["issues"]) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines == [
        "#9 open · feature · Issue 9",
        "#3 ready · bug · priority:high · size:S · Issue 3",
        "#2 turned down · Issue 2",
        "#4 duplicate · Issue 4",
        "#1 done · Issue 1",
        "#5 done · Issue 5",
    ]


def test_an_issue_on_no_template_or_with_no_text_has_its_line_alone(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on(
        "issue",
        "list",
        returns=[
            _item(8, body=template("feature", "en")),
            _item(7, body="Free text, on no template."),
        ],
    )

    assert main(["issues"]) == 0

    assert capsys.readouterr().out == "#8 open · Issue 8\n#7 open · Issue 7\n"


def test_the_in_short_text_is_given_without_its_hints(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    body = fill(template("feature", "en"), {"brief": "First line.\r\n\r\nSecond line."})
    fake_gh.on("issue", "list", returns=[_item(7, body=body)])

    assert main(["issues"]) == 0

    assert capsys.readouterr().out == "#7 open · Issue 7\n  First line. Second line.\n"


@pytest.mark.usefixtures("listed")
def test_the_list_is_given_as_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["issues", "--json"]) == 0

    rows = json.loads(capsys.readouterr().out)
    assert [(r["number"], r["state"]) for r in rows] == [
        (9, "open"),
        (3, "ready"),
        (2, "turned down"),
        (4, "duplicate"),
        (1, "done"),
        (5, "done"),
    ]
    assert rows[1] == {
        "number": 3,
        "title": "Issue 3",
        "state": "ready",
        "kind": "bug",
        "priority": "high",
        "size": "S",
        "brief": "",
        "url": "https://github.com/o/r/issues/3",
    }


def test_as_many_issues_as_the_limit_may_leave_some_out(
    listed: list[dict[str, Any]], fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["issues", "--limit", "6"]) == 0
    assert "6 issues read, there may be more: --limit 12" in capsys.readouterr().err
    assert fake_gh.calls[0][:6] == ["issue", "list", "--state", "all", "--limit", "6"]

    assert main(["issues", "--limit", "7"]) == 0
    assert capsys.readouterr().err == ""


def test_the_in_short_text_is_given_as_written_without_its_links(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    blob = f"https://github.com/o/r/blob/{'a' * 40}/src/app.py#L3"
    body = fill(template("feature", "en"), {"brief": f"Fix [`src/app.py:3`]({blob})."})
    fake_gh.on("issue", "list", returns=[_item(7, body=body)])

    assert main(["issues"]) == 0

    assert capsys.readouterr().out == "#7 open · Issue 7\n  Fix `src/app.py:3`.\n"
