from __future__ import annotations

import json
from pathlib import Path

import pytest

from pacenotes.cli import main
from pacenotes.schema import LABELS
from tests.conftest import FakeGh, FakeGit

OURS = [
    {"name": label.name, "color": label.color, "description": label.description}
    for label in LABELS
]
OWN = [
    {"name": "Roadmap"},
    {"name": "infra"},
    {"name": "enhancement"},
    {"name": "needs=triage"},
]


@pytest.fixture
def checkout(
    fake_git: FakeGit, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)


def _carrying(fake_gh: FakeGh, label: str, *issues: tuple[int, list[str]]) -> None:
    lines = [json.dumps({"number": n, "labels": names}) for n, names in issues]
    path = f"repos/o/r/issues?labels={label}&state=open&per_page=100"
    fake_gh.on("api", path, returns="".join(f"{line}\n" for line in lines))


def _labels(fake_gh: FakeGh, labels: list[dict[str, str]]) -> None:
    lines = "".join(json.dumps(label) + "\n" for label in labels)
    fake_gh.on("api", "repos/o/r/labels?per_page=100", returns=lines)


@pytest.fixture
def repository(fake_gh: FakeGh) -> FakeGh:
    fake_gh.on("label", "list", returns=[*OURS, *OWN])
    _labels(fake_gh, [*OURS, *OWN])
    fake_gh.on("repo", "view", returns={"nameWithOwner": "o/r"})
    fake_gh.on("issue", "edit")
    fake_gh.on("issue", "list", returns=[])
    return fake_gh


def _added(fake_gh: FakeGh) -> list[tuple[str, str]]:
    return [
        (call[2], call[4])
        for call in fake_gh.calls
        if call[:2] == ["issue", "edit"] and call[3] == "--add-label"
    ]


@pytest.mark.usefixtures("checkout")
def test_the_plan_counts_the_issues_a_mapping_labels_and_changes_nothing(
    repository: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _carrying(repository, "Roadmap", (1, ["Roadmap"]), (2, ["Roadmap", "type:bug"]))

    assert main(["setup", "--map", "Roadmap=type:feature"]) == 0

    out = capsys.readouterr().out
    assert "+ Roadmap → type:feature: 1 open issue(s) get it, 1 keep the type" in out
    assert "write the templates, give the issues the labels mapped, and" in out
    assert _added(repository) == []
    assert not any(
        call[0] == "label" and call[1] != "list" for call in repository.calls
    )


@pytest.mark.usefixtures("checkout")
def test_applied_a_mapping_adds_the_label_and_keeps_the_old_one(
    repository: FakeGh,
) -> None:
    _carrying(
        repository,
        "Roadmap",
        (1, ["Roadmap"]),
        (2, ["Roadmap", "type:bug"]),
        (3, ["Roadmap", "priority:low"]),
    )
    repository.on("label", "create")

    assert (
        main(["setup", "--apply", "--no-commit", "--map", "roadmap=type:feature"]) == 0
    )

    assert _added(repository) == [("1", "type:feature"), ("3", "type:feature")]
    assert not any("--remove-label" in call for call in repository.calls)
    assert not any(call[:2] == ["label", "delete"] for call in repository.calls)


@pytest.mark.usefixtures("checkout")
def test_the_first_of_two_mappings_of_one_group_wins(
    repository: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _carrying(repository, "Roadmap", (1, ["Roadmap", "infra"]), (2, ["Roadmap"]))
    _carrying(repository, "infra", (1, ["Roadmap", "infra"]), (3, ["infra"]))
    argv = ["setup", "--map", "Roadmap=type:feature", "--map", "infra=type:tech"]

    assert main(argv) == 0
    out = capsys.readouterr().out
    assert "+ infra → type:tech: 1 open issue(s) get it, 1 keep the type" in out

    repository.on("label", "create")
    assert main([*argv, "--apply", "--no-commit"]) == 0
    assert _added(repository) == [
        ("1", "type:feature"),
        ("2", "type:feature"),
        ("3", "type:tech"),
    ]


@pytest.mark.usefixtures("checkout")
def test_one_label_may_be_mapped_to_labels_of_several_groups(
    repository: FakeGh,
) -> None:
    _carrying(repository, "Roadmap", (1, ["Roadmap"]))
    repository.on("label", "create")
    argv = ["--map", "Roadmap=type:feature", "--map", "Roadmap=priority:low"]

    assert main(["setup", "--apply", "--no-commit", *argv]) == 0

    assert _added(repository) == [("1", "type:feature"), ("1", "priority:low")]


def _adopted(fake_gh: FakeGh) -> list[str]:
    return [body.split("\n", 1)[0] for body in fake_gh.body_files]


@pytest.mark.usefixtures("checkout")
@pytest.mark.parametrize(
    ("old", "new", "template"),
    [("Roadmap", "type:feature", "feature"), ("enhancement", "type:tech", "tech")],
)
def test_an_issue_given_its_kind_by_a_mapping_is_adopted_in_the_same_run(
    repository: FakeGh,
    capsys: pytest.CaptureFixture[str],
    old: str,
    new: str,
    template: str,
) -> None:
    _carrying(repository, old, (7, [old]))
    labels = [{"name": old}]
    listed = [{"number": 7, "title": "Old", "labels": labels, "body": "Text."}]
    repository.on("issue", "list", returns=listed)

    assert main(["setup", "--map", f"{old}={new}", "--adopt"]) == 0
    assert f"+ #7 on the {template} template" in capsys.readouterr().out

    repository.on("label", "create")
    applied = [{**listed[0], "labels": [*labels, {"name": new}]}]
    repository.on("issue", "list", returns=applied)
    assert (
        main(["setup", "--map", f"{old}={new}", "--apply", "--adopt", "--no-commit"])
        == 0
    )
    assert _adopted(repository) == [f"<!-- pacenotes:template {template} -->"]


@pytest.mark.usefixtures("checkout")
@pytest.mark.parametrize(
    ("argv", "told"),
    [
        (["roadmap"], "write it OLD=NEW"),
        (["roadmap="], "write it OLD=NEW"),
        (["missing=type:bug"], "the repository has no label missing"),
        (["Roadmap=type:epic"], "type:epic is not one of pacenotes' labels"),
        (
            ["Roadmap=type:feature", "roadmap=type:tech"],
            "Roadmap is mapped twice to a type label",
        ),
    ],
)
def test_a_mapping_that_cannot_hold_is_refused_before_any_change(
    repository: FakeGh,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    told: str,
) -> None:
    maps = [part for text in argv for part in ("--map", text)]

    assert main(["setup", "--apply", "--adopt", *maps]) == 1

    assert told in capsys.readouterr().err
    assert [call[0] for call in repository.calls if call[0] != "repo"] == ["api"]
    assert not (tmp_path / ".github").exists()


@pytest.mark.usefixtures("checkout")
def test_pull_requests_carrying_the_label_are_left_out(repository: FakeGh) -> None:
    _carrying(repository, "Roadmap")

    assert main(["setup", "--map", "Roadmap=type:feature"]) == 0

    listed = next(call for call in repository.calls if "issues?" in call[1])
    assert listed[listed.index("--jq") + 1].startswith(
        ".[] | select(.pull_request == null) |"
    )
    assert "--paginate" in listed


@pytest.mark.usefixtures("checkout")
def test_a_label_past_the_first_hundreds_is_mapped(repository: FakeGh) -> None:
    many = [{"name": f"area-{n}"} for n in range(600)]
    _labels(repository, [*OURS, *many, {"name": "legacy"}])
    _carrying(repository, "legacy", (5, ["legacy"]))

    assert main(["setup", "--map", "legacy=type:bug"]) == 0

    listed = next(call for call in repository.calls if "labels?" in call[1])
    assert "--paginate" in listed


@pytest.mark.usefixtures("checkout")
def test_a_label_holding_an_equals_sign_is_mapped(repository: FakeGh) -> None:
    _carrying(repository, "needs%3Dtriage", (8, ["needs=triage"]))
    repository.on("label", "create")

    argv = ["setup", "--apply", "--no-commit", "--map", "needs=triage=status:refine"]
    assert main(argv) == 0

    assert _added(repository) == [("8", "status:refine")]


P1 = {"name": "P1", "color": "b60205", "description": "Priority: now"}
WITHOUT_HIGH = [label for label in OURS if label["name"] != "priority:high"]


@pytest.mark.usefixtures("checkout")
def test_a_label_setup_renames_counts_by_its_new_name_in_the_plan(
    repository: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _labels(repository, [*WITHOUT_HIGH, P1, {"name": "urgent"}])
    _carrying(repository, "urgent", (4, ["P1", "urgent"]))

    assert main(["setup", "--map", "urgent=priority:medium"]) == 0

    out = capsys.readouterr().out
    assert "+ urgent → priority:medium: 0 open issue(s) get it, 1 keep" in out


@pytest.mark.usefixtures("checkout")
def test_a_label_setup_renames_cannot_be_mapped(
    repository: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _labels(repository, [*WITHOUT_HIGH, P1])

    assert main(["setup", "--apply", "--map", "P1=size:M"]) == 1

    assert "P1 is pacenotes' priority:high, which setup gives its name" in (
        capsys.readouterr().err
    )
