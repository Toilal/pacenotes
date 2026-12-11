from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import pytest

from pacenotes.cli import SIZE_CHOICES, TEMPLATE_KINDS, build_parser, main
from pacenotes.commands.labels import plan
from pacenotes.schema import KIND_LABELS, LABELS, SIZES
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
    assert "writes the issue templates" in out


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
    command = r"pacenotes\s+([a-z]+)\b([^`\n]*)"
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
    existing = [e for e in _ours(P1={"description": "old"}) if e["name"] != "P2"]
    fake_gh.on(*LABEL_LIST, returns=existing)
    fake_gh.on("label", "create")

    assert main(["setup", "--apply", "--no-commit", "--repo", "o/r"]) == 0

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
