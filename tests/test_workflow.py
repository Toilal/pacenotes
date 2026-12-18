"""The commands that move an issue along: new, set, check, adopt and setup."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from pacenotes import git, sections
from pacenotes.cli import main
from pacenotes.schema import LABELS
from pacenotes.sections import checks, fill, parse, tick
from pacenotes.templates import GITHUB_LAYOUT, render, split_meta
from tests.conftest import FakeGh, gitignore_as_committed, issue

FEATURE = split_meta(render("feature"))[1]
ACCEPTED = fill(
    FEATURE,
    {"acceptance": "- [ ] <!-- pacenotes:ac AC-1 --> **AC-1** When x, then y."},
)


def _without(body: str, section: str) -> str:
    prefix, found = parse(body)
    return sections.render(prefix, [s for s in found if s.id != section])


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / ".git").mkdir()
    gitignore_as_committed(monkeypatch)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _view(fake_gh: FakeGh, *labels: str, body: str = FEATURE) -> None:
    fake_gh.on("issue", "view", returns={**issue(7, *labels), "body": body})


def test_new_opens_the_issue_from_its_template_filled_and_labelled(
    repo: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    brief = repo / "brief.md"
    brief.write_text("Riders see their trips.\n")
    fake_gh.on("issue", "create", returns="https://github.com/o/r/issues/12\n")

    assert (
        main(
            [
                "new",
                "feature",
                "--title",
                "Trips",
                "--priority",
                "medium",
                "--size",
                "M",
                "--label",
                "area:ui",
                "--fill",
                f"brief={brief}",
            ]
        )
        == 0
    )

    call = fake_gh.calls[-1]
    assert call[:4] == ["issue", "create", "--title", "Trips"]
    assert (
        call[call.index("--label") + 1]
        == "type:feature,status:refine,priority:medium,size:M,area:ui"
    )
    _, found = parse(fake_gh.body_files[-1])
    assert found[0].content == "Riders see their trips."
    assert found[1].empty
    assert capsys.readouterr().out == "#12 https://github.com/o/r/issues/12\n"


def test_new_into_a_repository_without_the_labels_points_to_setup(
    repo: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on(
        "issue", "create", fails="could not add label: 'status:refine' not found"
    )

    assert main(["new", "bug", "--title", "Crash"]) == 1
    assert "pacenotes setup --apply" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("there", "argv", "priority"),
    [
        (["P2"], [], ["P2"]),
        (["priority:medium"], [], ["priority:medium"]),
        (["priority:medium"], ["--priority", "high"], ["priority:high"]),
        (["P2"], ["--priority", "high"], ["priority:high"]),
    ],
)
def test_new_reads_an_old_priority_in_the_repositorys_template(
    fake_gh: FakeGh,
    tmp_path: Path,
    there: list[str],
    argv: list[str],
    priority: list[str],
) -> None:
    folder = tmp_path / ".github" / "ISSUE_TEMPLATE"
    folder.mkdir(parents=True)
    (tmp_path / ".git").mkdir()
    text = render("bug").replace('"status:refine"', '"status:refine", "P2"', 1)
    (folder / "bug.md").write_text(text, encoding="utf-8")
    labels = [{"name": name, "description": "Priority: next"} for name in there]
    fake_gh.on("label", "list", returns=labels)
    fake_gh.on("issue", "create", returns="https://github.com/o/r/issues/12\n")

    assert main(["new", "bug", "--title", "T", *argv]) == 0

    create = fake_gh.calls[-1]
    given = create[create.index("--label") + 1].split(",")
    assert given == ["type:bug", "status:refine", *priority]


@pytest.mark.parametrize(
    ("has", "added"),
    [
        ([], "type:bug,status:refine,priority:medium"),
        ([{"name": "priority:low"}], "type:bug,status:refine"),
    ],
)
def test_adopt_reads_an_old_priority_in_the_repositorys_template(
    fake_gh: FakeGh, tmp_path: Path, has: list[dict[str, str]], added: str
) -> None:
    folder = tmp_path / ".github" / "ISSUE_TEMPLATE"
    folder.mkdir(parents=True)
    (tmp_path / ".git").mkdir()
    text = render("bug").replace('"status:refine"', '"status:refine", "P2"', 1)
    (folder / "bug.md").write_text(text, encoding="utf-8")
    fake_gh.on("label", "list", returns=[{"name": "priority:medium"}])
    item = {**issue(7, "bug"), "body": "It crashes."}
    item["labels"] += has
    fake_gh.on("issue", "view", returns=item)
    fake_gh.on("issue", "edit")

    assert main(["adopt", "7", "--apply"]) == 0

    labels, body = [c for c in fake_gh.calls if c[:2] == ["issue", "edit"]]
    assert labels == ["issue", "edit", "7", "--add-label", added]
    assert "--body-file" in body


def test_set_kind_takes_the_template_and_sets_its_label(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _view(fake_gh, "type:bug", "priority:low")
    fake_gh.on("issue", "edit")

    assert main(["set", "7", "--kind", "feature"]) == 0

    assert [call[-2:] for call in fake_gh.calls[-2:]] == [
        ["--add-label", "type:feature"],
        ["--remove-label", "type:bug"],
    ]
    assert capsys.readouterr().out == "#7: +type:feature -type:bug\n"


def test_set_replaces_each_group_given_and_leaves_the_others(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _view(fake_gh, "bug", "priority:low", "size:S", "status:refine", "area:ui")
    fake_gh.on("issue", "edit")

    assert main(["set", "7", "--priority", "high", "--status", "doing"]) == 0

    edit = ["issue", "edit", "7"]
    assert fake_gh.calls[-2:] == [
        [*edit, "--add-label", "priority:high,status:doing"],
        [*edit, "--remove-label", "priority:low,status:refine"],
    ]
    assert (
        capsys.readouterr().out
        == "#7: +priority:high +status:doing -priority:low -status:refine\n"
    )


@pytest.mark.parametrize(
    ("description", "removed"),
    [("Priority: next", ["--remove-label", "P2"]), ("Phase 2", [])],
)
def test_set_a_priority_takes_off_the_one_under_its_old_name(
    fake_gh: FakeGh, description: str, removed: list[str]
) -> None:
    old = {"name": "P2", "description": description}
    fake_gh.on("issue", "view", returns={"number": 7, "labels": [old], "body": ""})
    fake_gh.on("issue", "edit")

    assert main(["set", "7", "--priority", "medium"]) == 0

    edit = ["issue", "edit", "7"]
    changes = [[*edit, "--add-label", "priority:medium"]]
    assert fake_gh.calls[1:] == changes + ([[*edit, *removed]] if removed else [])


@pytest.mark.parametrize("argv", [["set", "7"], ["new", "bug", "--title", "T"]])
def test_an_unknown_priority_is_refused_with_those_there_are(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        main([*argv, "--priority", "P1"])

    error = capsys.readouterr().err
    assert all(priority in error for priority in ("high", "medium", "low"))


def test_set_status_none_removes_it(fake_gh: FakeGh) -> None:
    _view(fake_gh, "status:doing")
    fake_gh.on("issue", "edit")

    assert main(["set", "7", "--status", "none"]) == 0
    assert fake_gh.calls[-1] == ["issue", "edit", "7", "--remove-label", "status:doing"]


def test_set_ready_waits_for_every_readiness_box(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _view(fake_gh, "status:refine", body=tick(FEATURE, ["context", "specs"]))
    fake_gh.on("issue", "edit")

    assert main(["set", "7", "--status", "ready"]) == 1
    err = capsys.readouterr().err
    assert "unticked acceptance, out_of_scope, questions" in err
    assert not [c for c in fake_gh.calls if c[:2] == ["issue", "edit"]]

    assert main(["set", "7", "--status", "ready", "--force"]) == 0


def test_set_ready_once_all_ticked(fake_gh: FakeGh) -> None:
    _view(fake_gh, "status:refine", body=tick(ACCEPTED, None))
    fake_gh.on("issue", "edit")

    assert main(["set", "7", "--status", "ready"]) == 0


def test_set_ready_waits_for_acceptance_criteria_in_format(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _view(fake_gh, body=tick(FEATURE, None))
    assert main(["set", "7", "--status", "ready"]) == 1
    assert "no acceptance criteria" in capsys.readouterr().err

    _view(
        fake_gh, body=tick(fill(FEATURE, {"acceptance": "AC-1 When x, then y."}), None)
    )
    assert main(["set", "7", "--status", "ready"]) == 1
    assert "1 acceptance line(s) out of format" in capsys.readouterr().err


@pytest.mark.parametrize(
    "argv",
    [["set", "7", "--status", "ready"], ["check", "7", "--all", "--ready"]],
)
def test_ready_waits_for_an_acceptance_section_and_names_what_adds_it(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    body = tick(_without(ACCEPTED, "acceptance"), None)
    _view(fake_gh, "status:refine", body=body)
    fake_gh.on("issue", "edit")

    assert main(argv) == 1

    assert capsys.readouterr().err == (
        "pacenotes: #7 is not ready: no acceptance section "
        "(`pacenotes section 7 --fill acceptance=FILE` adds it, or --force)\n"
    )
    assert not [c for c in fake_gh.calls if "--add-label" in c]


def test_set_ready_force_passes_an_issue_without_acceptance_section(
    fake_gh: FakeGh,
) -> None:
    _view(fake_gh, "status:refine", body=tick(_without(ACCEPTED, "acceptance"), None))
    fake_gh.on("issue", "edit")

    assert main(["set", "7", "--status", "ready", "--force"]) == 0
    assert any("status:ready" in call for call in fake_gh.calls)


def test_set_ready_gives_a_kind_first_to_an_issue_whose_kind_nothing_tells(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    body = _without(ACCEPTED, "acceptance").replace(
        "<!-- pacenotes:template feature -->\n", ""
    )
    _view(fake_gh, "status:refine", body=tick(body, None))

    assert main(["set", "7", "--status", "ready"]) == 1

    assert (
        "(`pacenotes set 7 --kind KIND`, then `pacenotes section 7 --fill "
        "acceptance=FILE`, add it, or --force)" in capsys.readouterr().err
    )


def test_set_ready_points_an_issue_on_no_template_to_adopt(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _view(fake_gh, "status:refine", body="Free text.")

    assert main(["set", "7", "--status", "ready"]) == 1

    err = capsys.readouterr().err
    assert "no acceptance section" in err
    assert "`pacenotes adopt 7 --lang LANG --apply` puts it on a template" in err


def test_set_without_anything_to_set_says_so(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["set", "7"]) == 1
    assert "nothing to set" in capsys.readouterr().err


def test_check_ticks_the_boxes_named_and_says_what_is_left(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _view(fake_gh)
    fake_gh.on("issue", "edit")

    assert main(["check", "7", "context", "acceptance"]) == 0

    assert checks(fake_gh.body_files[-1]) == [
        ("context", True),
        ("specs", False),
        ("acceptance", True),
        ("out_of_scope", False),
        ("questions", False),
    ]
    assert capsys.readouterr().out == (
        "#7: readiness 2/5, unticked: specs, out_of_scope, questions\n"
    )


def test_check_an_unknown_box_names_those_there_are(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _view(fake_gh)

    assert main(["check", "7", "nope"]) == 1
    assert "boxes: context, specs" in capsys.readouterr().err


def test_check_all_then_uncheck(fake_gh: FakeGh) -> None:
    _view(fake_gh, body=tick(FEATURE, None))
    fake_gh.on("issue", "edit")

    assert main(["check", "7", "questions", "--uncheck"]) == 0
    assert ("questions", False) in checks(fake_gh.body_files[-1])


@pytest.mark.parametrize("ready", ["status:ready", "STATUS:Ready"])
def test_adopt_shows_the_plan_then_rewrites_keeping_the_text(
    ready: str, repo: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on(
        "issue",
        "list",
        returns=[
            {**issue(1, "bug", ready), "body": "It crashes.\n\nOn login."},
            {**issue(2, "type:tech", "status:todo"), "body": ""},
            {**issue(5, "documentation"), "body": "From GitHub's defaults."},
            {**issue(3), "body": "No kind."},
            {**issue(4, "type:feature"), "body": FEATURE},
        ],
    )
    fake_gh.on("issue", "edit")

    assert main(["adopt", "--all"]) == 0
    out = capsys.readouterr().out
    assert "+ #1 on the bug template" in out
    assert "+ #2 on the tech template" in out
    assert "? #3 has no kind label" in out
    assert "= #4 already on a template" in out
    assert "+ #5 on the tech template" in out
    assert not fake_gh.body_files

    assert main(["adopt", "--all", "--apply"]) == 0
    edits = [c[2:] for c in fake_gh.calls if c[:2] == ["issue", "edit"]]
    assert edits[::2] == [
        ["1", "--add-label", "type:bug"],
        ["2", "--add-label", "status:refine"],
        ["5", "--add-label", "type:tech,status:refine"],
    ]
    assert [edit[:2] for edit in edits[1::2]] == [
        [number, "--body-file"] for number in ("1", "2", "5")
    ]
    _, found = parse(fake_gh.body_files[0])
    assert found[1].id == "context"
    assert found[1].content == "> It crashes.\n>\n> On login."


def test_adopt_needs_issues_or_all(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["adopt"]) == 1
    assert "--all" in capsys.readouterr().err


def test_setup_shows_everything_and_changes_nothing_without_apply(
    repo: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on("label", "list", returns=[])
    fake_gh.on("issue", "list", returns=[{**issue(1, "bug"), "body": "x"}])

    assert main(["setup", "--lang", "fr"]) == 0

    out = capsys.readouterr().out
    assert "+ status:ready" in out
    assert "+ .github/ISSUE_TEMPLATE/feature.md" in out
    assert "+ #1 on the bug template" in out
    assert "--apply" in out
    assert not (repo / GITHUB_LAYOUT.issues).exists()
    assert all(c[1] == "list" for c in fake_gh.calls)


def test_setup_apply_creates_labels_writes_and_commits_templates(
    repo: Path,
    fake_gh: FakeGh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_gh.on("label", "list", returns=[])
    fake_gh.on("label", "create")
    committed: list[list[str]] = []
    monkeypatch.setattr(
        git,
        "commit",
        lambda root, paths, message: committed.append([p.name for p in paths]) or True,
    )

    assert main(["setup", "--lang", "fr", "--apply"]) == 0

    assert sum(c[:2] == ["label", "create"] for c in fake_gh.calls) == len(LABELS)
    assert (repo / GITHUB_LAYOUT.issues / "bug.md").read_text() == render("bug", "fr")
    written = ["feature.md", "bug.md", "tech.md", "pull_request_template.md"]
    assert committed == [[*written, ".gitignore"]]
    assert not [c for c in fake_gh.calls if c[:2] == ["issue", "list"]]
    assert "Committed: chore: add pacenotes' templates" in capsys.readouterr().out


def test_setup_apply_adopt_rewrites_the_open_issues(
    repo: Path, fake_gh: FakeGh
) -> None:
    fake_gh.on("label", "list", returns=[])
    fake_gh.on("label", "create")
    fake_gh.on("issue", "list", returns=[{**issue(1, "bug"), "body": "x"}])
    fake_gh.on("issue", "edit")

    assert main(["setup", "--apply", "--adopt", "--no-commit"]) == 0
    edits = [c[2:4] for c in fake_gh.calls if c[:2] == ["issue", "edit"]]
    assert edits == [["1", "--add-label"], ["1", "--body-file"]]


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout


@pytest.mark.spawns
def test_git_commit_commits_those_paths_alone_and_once(tmp_path: Path) -> None:
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.name", "T")
    _git(tmp_path, "config", "user.email", "t@example.com")
    (tmp_path / "other.txt").write_text("staged elsewhere")
    _git(tmp_path, "add", "other.txt")
    template = tmp_path / "bug.md"
    template.write_text("x")

    assert git.commit(tmp_path, [template], "chore: templates") is True
    assert git.commit(tmp_path, [template], "chore: templates") is False

    assert _git(tmp_path, "log", "--format=%s").splitlines() == ["chore: templates"]
    assert _git(tmp_path, "show", "--name-only", "--format=").split() == ["bug.md"]
    assert "other.txt" in _git(tmp_path, "diff", "--cached", "--name-only")


def test_json_of_new(
    repo: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on("issue", "create", returns="https://github.com/o/r/issues/3\n")

    assert main(["new", "tech", "--title", "Bump", "--label", "area:ci", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "number": 3,
        "url": "https://github.com/o/r/issues/3",
        "labels": ["type:tech", "status:refine", "area:ci"],
    }


def test_set_what_the_issue_already_has_changes_nothing(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _view(fake_gh, "priority:medium")

    assert main(["set", "7", "--priority", "medium"]) == 0

    assert capsys.readouterr().out == "#7: nothing to change\n"
    assert not any(call[:2] == ["issue", "edit"] for call in fake_gh.calls)


def test_set_takes_nothing_off_when_the_label_to_add_is_missing(
    fake_gh: FakeGh,
) -> None:
    _view(fake_gh, "priority:low")
    fake_gh.on("issue", "edit", fails="'priority:high' not found")

    assert main(["set", "7", "--priority", "high"]) == 1

    assert not any("--remove-label" in call for call in fake_gh.calls)


def test_set_a_missing_label_points_to_setup(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _view(fake_gh)
    failed = (
        "failed to update https://github.com/o/r/issues/7: 'priority:high' not found"
    )
    fake_gh.on("issue", "edit", fails=f"{failed}\nfailed to update 1 issue")

    assert main(["set", "7", "--priority", "high"]) == 1

    assert "pacenotes setup --apply" in capsys.readouterr().err


def test_check_needs_boxes_or_all(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", "7"]) == 1
    assert "--all" in capsys.readouterr().err


def test_adopt_a_missing_label_points_to_setup(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on("issue", "view", returns={**issue(1, "bug"), "body": "It crashes."})
    fake_gh.on("issue", "edit", fails="could not add label: 'type:bug' not found")

    assert main(["adopt", "1", "--apply"]) == 1

    assert not fake_gh.body_files
    assert "pacenotes setup --apply" in capsys.readouterr().err


@pytest.mark.parametrize("doing", ["status:doing", "status:Doing"])
@pytest.mark.parametrize("status", ["blocked", "none", "doing"])
def test_set_preserves_custom_status(fake_gh: FakeGh, status: str, doing: str) -> None:
    _view(fake_gh, "status:todo", doing)
    fake_gh.on("issue", "edit")

    assert main(["set", "7", "--status", status]) == 0
    edits = [c[3:] for c in fake_gh.calls if c[:2] == ["issue", "edit"]]
    expected = [["--add-label", "status:blocked"]] if status == "blocked" else []
    if status != "doing":
        expected.append(["--remove-label", doing])
    assert edits == expected
