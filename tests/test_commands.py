from __future__ import annotations

import argparse
import json
import re
from collections.abc import Sequence
from pathlib import Path

import pytest

from pacenotes.cli import (
    PRIORITY_CHOICES,
    SIZE_CHOICES,
    TEMPLATE_KINDS,
    build_parser,
    main,
)
from pacenotes.commands.labels import Plan
from pacenotes.commands.labels import plan as plan_labels
from pacenotes.github import label_of
from pacenotes.schema import KIND_LABELS, LABELS, PRIORITIES, SIZES
from pacenotes.templates import KINDS as TEMPLATES
from tests.conftest import FakeGh, FakeGit, issue

ROOT = Path(__file__).parent.parent
DOCS = [
    ROOT / "README.md",
    ROOT / "plugin" / "README.md",
    *(ROOT / "docs").glob("*.md"),
]
LIST = ("issue", "list")
LABEL_LIST = ("label", "list")


def plan(existing: list[dict[str, str]]) -> Plan:
    return plan_labels([label_of(label) for label in existing])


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


def test_label_descriptions_fit_what_github_takes() -> None:
    assert all(len(label.description) <= 100 for label in LABELS)


def test_the_cli_offers_the_sizes_the_schema_has() -> None:
    assert SIZE_CHOICES == SIZES


def test_the_kinds_are_the_templates() -> None:
    assert set(KIND_LABELS) == set(TEMPLATE_KINDS) == set(TEMPLATES)
    for kind, template in TEMPLATES.items():
        assert KIND_LABELS[kind] in template.labels
        assert KIND_LABELS[kind] in {label.name for label in LABELS}


def test_a_repository_with_every_label_has_nothing_to_change() -> None:
    found = plan([*_ours(), {"name": "area:ui", "color": "000000"}])

    assert (found.create, found.update) == ([], [])
    assert [label.name for label in found.others] == ["area:ui"]


def test_a_missing_label_is_created_and_a_different_one_updated() -> None:
    existing = [
        e
        for e in _ours(**{"priority:high": {"color": "ffffff"}})
        if e["name"] != "priority:medium"
    ]

    found = plan(existing)

    assert [label.name for label in found.create] == ["priority:medium"]
    assert [label.name for label in found.update] == ["priority:high"]


def _old(name: str, description: str) -> dict[str, str]:
    return {"name": name, "color": "b60205", "description": description}


OLD = [
    _old("P1", "Priority: now"),
    _old("P2", "Priority: next"),
    _old("P3", "Priority: later"),
]


def _without_priorities() -> list[dict[str, str]]:
    return [e for e in _ours() if not e["name"].startswith("priority:")]


def test_the_cli_offers_the_priorities_the_schema_has() -> None:
    assert PRIORITY_CHOICES == PRIORITIES


def test_a_label_under_an_old_name_is_renamed_not_created() -> None:
    found = plan([*_without_priorities(), *OLD])

    assert [(old, label.name) for old, label in found.rename] == [
        ("P1", "priority:high"),
        ("P2", "priority:medium"),
        ("P3", "priority:low"),
    ]
    assert found.create == found.update == found.merge == found.others == []


def test_a_label_in_another_case_takes_its_exact_name() -> None:
    existing = [e for e in _ours() if e["name"] != "priority:high"]

    found = plan([*existing, _old("Priority:High", "Urgent"), OLD[0]])

    assert [(old, label.name) for old, label in found.rename] == [
        ("Priority:High", "priority:high")
    ]
    assert [(old, label.name) for old, label in found.merge] == [
        ("P1", "priority:high")
    ]
    assert found.create == found.update == found.others == []


def test_a_label_of_the_repository_named_as_an_old_one_is_left_alone() -> None:
    found = plan([*_without_priorities(), _old("P1", "Phase 1")])

    assert [label.name for label in found.create] == [
        "priority:high",
        "priority:medium",
        "priority:low",
    ]
    assert found.rename == found.merge == []
    assert [label.name for label in found.others] == ["P1"]


def test_labels_says_which_would_be_renamed_and_changes_nothing(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on(*LABEL_LIST, returns=[*_without_priorities(), *OLD])

    assert main(["labels"]) == 0

    out = capsys.readouterr().out
    assert "+ priority:high, renamed from P1: Priority: now\n" in out
    assert "creates or renames (+)" in out
    assert len(fake_gh.calls) == 1


def test_labels_changes_nothing_without_apply(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on(
        *LABEL_LIST, returns=[e for e in _ours() if e["name"] != "priority:medium"]
    )

    assert main(["labels"]) == 0

    assert fake_gh.calls == [
        ["label", "list", "--limit", "10000", "--json", "name,color,description"]
    ]
    out = capsys.readouterr().out
    assert "+ priority:medium: Priority: next" in out
    assert "`pacenotes setup --apply` creates" in out


def test_labels_says_what_each_label_means(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    own = {"name": "area:ui", "color": "000000", "description": "The screens"}
    fake_gh.on(*LABEL_LIST, returns=[*_ours(), own, {"name": "wip"}])

    assert main(["labels"]) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[: len(LABELS)] == [f"= {x.name}: {x.description}" for x in LABELS]
    assert lines[len(LABELS) + 1 :] == ["  area:ui: The screens", "  wip"]


def test_labels_points_to_setup_on_the_repository_asked(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on(*LABEL_LIST, returns=[])

    assert main(["labels", "--repo", "o/b"]) == 0

    out = capsys.readouterr().out
    assert "`pacenotes setup --apply --repo o/b` creates" in out
    assert "writes the templates of the issues and of the pull requests" in out


def test_labels_up_to_date_points_to_nothing(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on(*LABEL_LIST, returns=_ours())

    assert main(["labels"]) == 0

    assert "setup" not in capsys.readouterr().out


@pytest.mark.parametrize("argv", [["labels", "--apply"], ["templates"]])
def test_setup_alone_creates_labels_and_writes_templates(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as refused:
        main(argv)

    assert refused.value.code == 2
    assert argv[-1] in capsys.readouterr().err


def _commands(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    return {
        name: command
        for action in parser._actions
        if isinstance(action, argparse._SubParsersAction)
        for name, command in action.choices.items()
    }


def _options(parser: argparse.ArgumentParser) -> set[str]:
    own = {option for action in parser._actions for option in action.option_strings}
    return own.union(*(_options(sub) for sub in _commands(parser).values()))


@pytest.mark.parametrize("path", DOCS, ids=lambda p: str(p.relative_to(ROOT)))
def test_the_docs_name_only_commands_and_options_there_are(path: Path) -> None:
    commands = _commands(build_parser())
    parts = re.split(r"^```.*$", path.read_text(), flags=re.M)
    command = r"pacenotes\s+([a-z-]+)\b([^`\n]*)"
    shown = [
        *re.findall(f"`{command}", "\n".join(parts[0::2])),
        *re.findall(f"^{command}", "\n".join(parts[1::2]), flags=re.M),
    ]
    for name, rest in shown:
        assert name in commands
        assert set(re.findall(r"--[a-z-]+", rest)) <= _options(commands[name]), name


def test_setup_creates_and_updates_labels_with_force(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    fake_git.on("remote", "-v", returns="origin\tgit@github.com:o/r.git (fetch)\n")
    existing = [
        e
        for e in _ours(**{"priority:high": {"description": "old"}})
        if e["name"] != "priority:medium"
    ]
    fake_gh.on(*LABEL_LIST, returns=existing)
    fake_gh.on("label", "create")

    assert main(["setup", "--apply", "--no-commit", "--repo", "o/r"]) == 0

    created = [call for call in fake_gh.calls if call[:2] == ["label", "create"]]
    assert [call[2] for call in created] == ["priority:medium", "priority:high"]
    assert all("--force" in call and call[-2:] == ["--repo", "o/r"] for call in created)


@pytest.fixture
def checkout(
    fake_git: FakeGit, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)


@pytest.mark.usefixtures("checkout")
def test_setup_renames_the_labels_under_their_old_names(fake_gh: FakeGh) -> None:
    fake_gh.on(*LABEL_LIST, returns=[*_without_priorities(), OLD[0]])
    fake_gh.on("label")

    assert main(["setup", "--apply", "--no-commit"]) == 0

    changes = [call[1:3] for call in fake_gh.calls if call[1] != "list"]
    assert changes == [
        ["edit", "P1"],
        ["create", "priority:medium"],
        ["create", "priority:low"],
    ]
    assert fake_gh.calls[1][3:] == [
        "--name",
        "priority:high",
        "--color",
        "b60205",
        "--description",
        "Priority: now",
    ]


@pytest.mark.usefixtures("checkout")
def test_setup_gives_the_new_label_to_the_issues_before_the_old_one_goes(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on(*LABEL_LIST, returns=[*_ours(), OLD[0]])
    fake_gh.on("label", "delete")
    fake_gh.on("repo", "view", returns={"nameWithOwner": "o/r"})
    carrying = [(1, ["P1"]), (2, ["P1", "priority:low"]), (3, ["bug", "P1"])]
    lines = [json.dumps({"number": n, "labels": names}) for n, names in carrying]
    fake_gh.on("api", returns="\n".join(lines) + "\n")

    assert main(["setup", "--apply", "--no-commit"]) == 0

    listed, *changes = [c for c in fake_gh.calls[1:] if c[0] != "repo"]
    assert listed[1] == "repos/o/r/issues?labels=P1&state=all&per_page=100"
    assert "--paginate" in listed
    given = ["-f", "labels[]=priority:high", "--silent"]
    assert changes == [
        ["api", "repos/o/r/issues/1/labels", *given],
        ["api", "repos/o/r/issues/3/labels", *given],
        ["label", "delete", "P1", "--yes"],
    ]
    assert "~ P1 → priority:high, which its issues get" in capsys.readouterr().out


def test_next_lists_the_best_first_then_those_in_progress(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on(
        *LIST,
        returns=[
            issue(1, "priority:low", title="Later"),
            issue(2, "priority:high", "status:ready", "bug", "size:S", title="Crash"),
            issue(3, "status:doing", title="Underway"),
        ],
    )

    assert main(["next"]) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[1].split() == [
        "#2",
        "ready",
        "priority:high",
        "bug",
        "size:S",
        "Crash",
    ]
    assert lines[2].split() == ["#1", "-", "priority:low", "-", "-", "Later"]
    assert lines[3].startswith("Being built, and who holds each")
    assert lines[4].split()[0] == "#3"
    assert lines[5].split("held by: ")[1].startswith("cannot tell, no Claude Code")


def test_next_json_and_limit(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on(
        *LIST,
        returns=[
            issue(1, "priority:high"),
            issue(2, "priority:medium"),
            issue(3, "priority:low"),
        ],
    )

    assert main(["next", "--json", "--limit", "2"]) == 0

    found = json.loads(capsys.readouterr().out)
    assert [i["number"] for i in found["next"]] == [1, 2]
    assert found["next"][0]["priority"] == "high"
    assert found["doing"] == found["blocked"] == []


def test_next_limit_lists_a_better_issue_beyond_the_first_five_hundred(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    older = issue(1, "status:ready", "priority:high", "type:bug", title="Urgent")
    newer = [issue(number, "status:ready", "priority:low") for number in range(2, 502)]
    fake_gh.on(*LIST, returns=[*newer, older])

    assert main(["next", "--limit", "1"]) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[1].split()[0] == "#1"
    assert "Urgent" in lines[1]
    assert main(["next", "--limit", "1", "--json"]) == 0
    found = json.loads(capsys.readouterr().out)
    assert [row["number"] for row in found["next"]] == [1]


@pytest.mark.parametrize("fail_at", [2, 6])
def test_next_reports_an_incomplete_issue_read(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], fail_at: int
) -> None:
    from pacenotes import gh

    asked: list[str] = []

    def run(args: Sequence[str], repo: str | None = None) -> str:
        if args[:2] == ["repo", "view"]:
            return json.dumps({"url": "https://example.org/o/r"})
        assert args[:2] == ["api", "graphql"]
        assert "--hostname" in args
        assert "example.org" in args
        assert "owner=o" in args
        assert "name=r" in args
        cursor = next((arg for arg in args if arg.startswith("after=")), "")
        asked.append(cursor)
        if len(asked) == fail_at:
            raise gh.GhError("HTTP 502: Bad Gateway")
        start = (len(asked) - 1) * 100
        nodes = [
            {
                **issue(n, "status:blocked"),
                "labels": {"nodes": [{"name": "status:blocked"}]},
            }
            for n in range(start + 1, start + 101)
        ]
        page = {
            "nodes": nodes,
            "pageInfo": {"hasNextPage": True, "endCursor": str(len(asked))},
        }
        return json.dumps({"data": {"repository": {"issues": page}}})

    monkeypatch.setattr(gh, "run", run)
    assert main(["next"]) == 0
    out, err = capsys.readouterr()
    assert asked == [""] + [f"after={n}" for n in range(1, fail_at)]
    assert "the issue list is incomplete: HTTP 502: Bad Gateway" in err
    assert "No open issue to take." not in out
    assert f"among the {(fail_at - 1) * 100} issues read" in out
    asked.clear()
    assert main(["next", "--json"]) == 0
    found = json.loads(capsys.readouterr().out)
    assert found["incomplete"] == "HTTP 502: Bad Gateway"
    assert found["next"] == []
    assert len(found["blocked"]) == (fail_at - 1) * 100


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
        assert argv[:3] == ["gh", "repo", "view"]
        assert argv[3] == "o/r"
        return subprocess.CompletedProcess(argv, 1, "", "HTTP 404: Not Found\n")

    monkeypatch.setattr(subprocess, "run", failing)

    assert main(["next", "--repo", "o/r"]) == 1
    assert capsys.readouterr().err == "pacenotes: HTTP 404: Not Found\n"


WRITING = {
    "set": ["set", "7", "--status", "doing"],
    "check": ["check", "7", "--all"],
    "section --fill": ["section", "7", "--fill", "context=c.md"],
    "ac --proof": ["ac", "7", "AC-1", "--proof", "seen"],
    "ac --format": ["ac", "7", "--format"],
    "review dismiss": ["review", "7", "dismiss", "F1", "--reason", "no"],
    "review pass": ["review", "7", "pass", "p.json"],
    "review check": ["review", "7", "check", "F1", "--rule", "r.md"],
    "pr": ["pr", "7"],
    "merge": ["merge", "7"],
    "link": ["link", "7"],
    "adopt --apply": ["adopt", "7", "--apply"],
}


@pytest.mark.parametrize("command", list(WRITING))
@pytest.mark.parametrize("before", [False, True])
def test_a_command_that_writes_refuses_another_repository(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    command: str,
    before: bool,
) -> None:
    argv = WRITING[command]
    given = ["--repo", "o/other"]
    if before and argv[0] == "review":
        argv = [*argv[:2], *given, *argv[2:]]
    else:
        argv = [*argv, *given]

    assert main(argv) == 1

    assert capsys.readouterr().err == (
        "pacenotes: --repo o/other is not this checkout's repository: a command that "
        "writes goes only to it, run it from a checkout of o/other\n"
    )
    assert fake_gh.calls == []
    assert fake_git.calls == [["remote"], ["remote", "get-url", "origin"]]


def test_a_command_that_writes_to_the_checkout_s_repository_reaches_it_as_without_it(
    fake_gh: FakeGh, fake_git: FakeGit
) -> None:
    fake_gh.on("issue", "view", returns=issue(7, "type:bug"))
    fake_gh.on("issue", "edit")

    assert main(["set", "7", "--priority", "high", "--repo", "O/R"]) == 0

    assert fake_gh.calls
    assert not [call for call in fake_gh.calls if "--repo" in call]


def test_a_command_that_writes_outside_a_checkout_refuses_a_repository(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_git.on("remote", fails="fatal: not a git repository")

    assert main(["set", "7", "--status", "doing", "--repo", "o/r"]) == 1

    assert "--repo o/r is not this checkout's repository" in capsys.readouterr().err
    assert fake_gh.calls == []


def test_decisions_add_takes_no_repository() -> None:
    with pytest.raises(SystemExit):
        build_parser().parse_args(
            ["decisions", "add", "--issue", "7", "--title", "T", "--repo", "o/other"]
        )


@pytest.mark.parametrize(
    "argv",
    [
        ["section", "7"],
        ["ac", "7"],
        ["review", "7"],
    ],
)
def test_a_command_that_only_reads_keeps_another_repository(
    fake_gh: FakeGh, fake_git: FakeGit, argv: list[str]
) -> None:
    fake_gh.on("issue", "view", fails="gh: Could not resolve to an issue")

    assert main([*argv, "--repo", "o/other"]) == 1

    assert fake_gh.calls[0][-2:] == ["--repo", "o/other"]
    assert fake_git.calls == []


def test_template_writes_no_file() -> None:
    with pytest.raises(SystemExit):
        build_parser().parse_args(["template", "bug", "--output", "out.md"])


def test_next_ignores_custom_status(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on(*LIST, returns=[issue(1), issue(2, "status:todo")])

    assert main(["next", "--json"]) == 0
    ranked = json.loads(capsys.readouterr().out)["next"]
    assert [(i["number"], i["status"]) for i in ranked] == [(1, None), (2, None)]


@pytest.mark.parametrize("ready", ["status:ready", "Status:Ready"])
def test_next_finds_ready_after_custom_status(
    ready: str, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on(*LIST, returns=[issue(1), issue(2, "status:todo", ready)])

    assert main(["next", "--json"]) == 0
    ranked = json.loads(capsys.readouterr().out)["next"]
    assert [(i["number"], i["status"]) for i in ranked] == [(2, "ready"), (1, None)]


def test_next_reports_a_null_blocker_on_a_later_page(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    earlier = [issue(n, "status:blocked") for n in range(1, 101)]
    unreadable = {**issue(101), "blockedBy": {"nodes": [None]}}
    fake_gh.on(*LIST, returns=[*earlier, unreadable])

    assert main(["next", "--json"]) == 0
    captured = capsys.readouterr()
    found = json.loads(captured.out)
    assert "the issue list is incomplete" in captured.err
    assert found["incomplete"]
    assert found["next"] == []
    assert len(found["blocked"]) == 100
