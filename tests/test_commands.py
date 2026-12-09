from __future__ import annotations

import json

import pytest

from pacenotes.cli import main
from pacenotes.commands.labels import plan
from pacenotes.schema import LABELS
from tests.conftest import FakeGh, issue

LIST = ("issue", "list")
LABEL_LIST = ("label", "list")


def _ours(**changes: dict[str, str]) -> list[dict[str, str]]:
    found = []
    for label in LABELS:
        entry = {
            "name": label.name,
            "color": label.color.upper(),
            "description": label.description,
        }
        entry.update(changes.get(label.name, {}))
        found.append(entry)
    return found


def test_a_repository_with_every_label_has_nothing_to_change() -> None:
    found = plan([*_ours(), {"name": "area:ui", "color": "000000"}])

    assert (found.create, found.update) == ([], [])
    assert found.others == ["area:ui"]


def test_a_missing_label_is_created_and_a_different_one_updated() -> None:
    existing = [e for e in _ours(P1={"color": "ffffff"}) if e["name"] != "P2"]

    found = plan(existing)

    assert [label.name for label in found.create] == ["P2"]
    assert [label.name for label in found.update] == ["P1"]


def test_labels_changes_nothing_without_apply(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on(*LABEL_LIST, returns=[e for e in _ours() if e["name"] != "P2"])

    assert main(["labels"]) == 0

    assert fake_gh.calls == [
        ["label", "list", "--limit", "500", "--json", "name,color,description"]
    ]
    out = capsys.readouterr().out
    assert "+ P2: Priority: next" in out
    assert "--apply" in out


def test_labels_apply_creates_and_updates_with_force(fake_gh: FakeGh) -> None:
    existing = [e for e in _ours(P1={"description": "old"}) if e["name"] != "P2"]
    fake_gh.on(*LABEL_LIST, returns=existing)
    fake_gh.on("label", "create")

    assert main(["labels", "--apply", "--repo", "o/r"]) == 0

    created = [call for call in fake_gh.calls if call[:2] == ["label", "create"]]
    assert [call[2] for call in created] == ["P2", "P1"]
    assert all("--force" in call and call[-2:] == ["--repo", "o/r"] for call in created)


def test_next_lists_the_best_first_then_those_in_progress(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on(
        *LIST,
        returns=[
            issue(1, "P3", title="Later"),
            issue(2, "P1", "status:ready", "bug", "size:S", title="Crash"),
            issue(3, "status:doing", title="Underway"),
        ],
    )

    assert main(["next"]) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[1].split() == ["#2", "ready", "P1", "bug", "size:S", "Crash"]
    assert lines[2].split() == ["#1", "-", "P3", "-", "-", "Later"]
    assert lines[3] == "Being built:"
    assert lines[4].split()[0] == "#3"


def test_next_json_and_limit(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on(*LIST, returns=[issue(1, "P1"), issue(2, "P2"), issue(3, "P3")])

    assert main(["next", "--json", "--limit", "2"]) == 0

    found = json.loads(capsys.readouterr().out)
    assert [i["number"] for i in found["next"]] == [1, 2]
    assert found["next"][0]["priority"] == "P1"
    assert found["doing"] == found["blocked"] == []


def test_status_replaces_the_issue_status(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on("issue", "view", returns=issue(7, "bug", "status:refine"))
    fake_gh.on("issue", "edit")

    assert main(["status", "7", "ready"]) == 0

    assert fake_gh.calls[-1] == [
        "issue",
        "edit",
        "7",
        "--add-label",
        "status:ready",
        "--remove-label",
        "status:refine",
    ]
    assert capsys.readouterr().out == "#7: status:ready (was status:refine)\n"


def test_status_none_removes_it_and_an_unchanged_one_edits_nothing(
    fake_gh: FakeGh,
) -> None:
    fake_gh.on("issue", "view", returns=issue(7, "status:doing"))
    fake_gh.on("issue", "edit")

    assert main(["status", "7", "doing"]) == 0
    assert main(["status", "7", "none"]) == 0

    edits = [call for call in fake_gh.calls if call[:2] == ["issue", "edit"]]
    assert edits == [["issue", "edit", "7", "--remove-label", "status:doing"]]


def test_a_missing_status_label_points_to_labels_apply(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on("issue", "view", returns=issue(7))
    fake_gh.on("issue", "edit", fails="'status:ready' not found")

    assert main(["status", "7", "ready"]) == 1

    assert "pacenotes labels --apply" in capsys.readouterr().err


def test_no_command_prints_the_help_and_exits_2(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main([]) == 2
    assert "COMMAND" in capsys.readouterr().out


def test_gh_missing_is_said_plainly(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import subprocess

    def missing(*args: object, **kwargs: object) -> None:
        raise FileNotFoundError("gh")

    monkeypatch.setattr(subprocess, "run", missing)

    assert main(["next"]) == 1
    assert "`gh` is not installed" in capsys.readouterr().err


def test_a_failing_gh_call_shows_its_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import subprocess

    def failing(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        assert argv[:3] == ["gh", "issue", "list"]
        assert argv[-2:] == ["--repo", "o/r"]
        return subprocess.CompletedProcess(argv, 1, "", "HTTP 404: Not Found\n")

    monkeypatch.setattr(subprocess, "run", failing)

    assert main(["next", "--repo", "o/r"]) == 1
    assert capsys.readouterr().err == "pacenotes: HTTP 404: Not Found\n"
