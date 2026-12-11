"""The pull request's template, and the description `pr` writes, keeps and tells."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from pacenotes import description, gh, git
from pacenotes.cli import main
from pacenotes.templates import PR, body_for, languages, pr_templates, render

from .conftest import FakeGh, FakeGit

HEAD, OLD = "a" * 40, "b" * 40
IDS = ["brief", "cause", "changes", "decisions", "to_know"]
FOREIGN = "## What\n\n## Why\n"


class Host:
    """Issue 7 and the pull request of the branch `trips`, None until it is opened."""

    def __init__(self, fake_gh: FakeGh, root: Path) -> None:
        self.fake, self.root = fake_gh, root
        self.body: str | None = None
        self.label = "type:feature"
        self.settings = {"default_branch": "develop", "allow_squash_merge": True}

    def run(self, args: Sequence[str], repo: str | None = None) -> str:
        self.fake.calls.append(list(args))
        kind, action = args[0], args[1]
        if "--body-file" in args:
            text = Path(args[args.index("--body-file") + 1]).read_text("utf-8")
            if (kind, action) != ("pr", "merge"):
                self.body = text
            self.fake.body_files.append(text)
        if (kind, action) == ("pr", "create"):
            return "https://github.com/o/r/pull/9\n"
        if (kind, action) == ("pr", "list"):
            listed = {"number": 9, "url": "u", "baseRefName": "develop"}
            return json.dumps(
                [{**listed, "body": self.body}] if self.body is not None else []
            )
        if (kind, action) == ("issue", "view"):
            return json.dumps({"title": "Trips", "labels": [{"name": self.label}]})
        if kind == "api":
            return json.dumps(self.settings)
        if kind == "repo":
            return json.dumps({"nameWithOwner": "o/r"})
        return ""

    def pr(self, *args: str, **contents: str) -> int:
        """Runs `pacenotes pr 7`, with these sections."""
        fills = []
        for name, text in contents.items():
            path = self.root / name
            path.write_text(text, encoding="utf-8")
            fills += ["--fill", f"{name}={path}"]
        return main(["pr", "7", *args, *fills])

    def section(self, name: str) -> str:
        assert self.body is not None
        return next(s.content for s in description.sections(self.body) if s.id == name)


@pytest.fixture
def host(
    tmp_path: Path, fake_gh: FakeGh, fake_git: FakeGit, monkeypatch: pytest.MonkeyPatch
) -> Host:
    (tmp_path / ".git").mkdir()
    made = Host(fake_gh, tmp_path)
    monkeypatch.setattr(gh, "run", made.run)
    fake_git.on("branch", "--show-current", returns="trips\n")
    fake_git.on("rev-parse", "HEAD", returns=f"{HEAD}\n")
    fake_git.on("merge-base", "--is-ancestor")
    fake_git.on("fetch")
    fake_git.on("log", returns="")
    fake_git.on("push")
    return made


def _pushed(fake_git: FakeGit) -> bool:
    return any(call[0] == "push" for call in fake_git.calls)


def _foreign(root: Path, name: str = ".github/PULL_REQUEST_TEMPLATE.md") -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(FOREIGN, encoding="utf-8")
    return path


# the template


@pytest.mark.parametrize("lang", languages())
def test_the_template_has_its_sections_to_fill_and_closes_an_issue(lang: str) -> None:
    text = render(PR, lang)

    assert text.startswith(
        f"<!-- pacenotes:template pr -->\n<!-- pacenotes:lang {lang} -->\n"
    )
    assert text.endswith("\n<!-- pacenotes:closes -->\nCloses #\n")
    assert [s.id for s in description.sections(text)] == IDS
    assert description.empty(text) == IDS
    assert not description.says(text)


def test_template_pr_prints_the_repositorys_else_pacenotes_own(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".git").mkdir()

    assert main(["template", "pr"]) == 0
    shown = capsys.readouterr()
    assert shown.out == render(PR)
    assert shown.err == "template: pacenotes (en)\nlanguage: English (en)\n"

    own = tmp_path / "docs" / "pull_request_template.md"
    own.parent.mkdir()
    own.write_text(render(PR, "fr").replace("Changements", "Ce qui change"), "utf-8")
    assert main(["template", "pr"]) == 0
    shown = capsys.readouterr()
    assert "Ce qui change" in shown.out
    assert shown.err.startswith("template: docs/pull_request_template.md\n")

    own.write_text(FOREIGN, "utf-8")
    assert main(["template", "pr"]) == 0
    shown = capsys.readouterr()
    assert shown.out == FOREIGN
    assert "docs/pull_request_template.md, not pacenotes'" in shown.err
    assert "--body FILE" in shown.err


@pytest.mark.parametrize(
    "name",
    [
        ".github/pull_request_template.md",
        "PULL_REQUEST_TEMPLATE.md",
        "docs/Pull_Request_Template.txt",
        ".github/PULL_REQUEST_TEMPLATE/feature.md",
    ],
)
def test_a_pull_request_template_is_found_where_github_reads_it(
    tmp_path: Path, name: str
) -> None:
    path = _foreign(tmp_path, name)
    _foreign(tmp_path, "src/pull_request_template.md")
    _foreign(tmp_path, "docs/pull_request_template.md.orig")
    _foreign(tmp_path, "docs/pull_request_template.html")

    assert pr_templates(tmp_path) == [path]


def test_the_pull_request_template_alone_tells_the_repositorys_language(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / "pull_request_template.md").write_text(render(PR, "fr"), "utf-8")

    assert main(["template", "bug"]) == 0

    assert "language: Français (fr)" in capsys.readouterr().err


# setup


@pytest.fixture
def labelled(tmp_path: Path, fake_gh: FakeGh) -> Path:
    (tmp_path / ".git").mkdir()
    fake_gh.on("label", "list", returns=[])
    fake_gh.on("label", "create")
    fake_gh.on("issue", "list", returns=[])
    return tmp_path


def test_setup_writes_the_pull_request_template_and_commits_it_with_the_others(
    labelled: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    committed: list[list[str]] = []
    monkeypatch.setattr(
        git, "commit", lambda root, paths, _: committed.append([*map(str, paths)])
    )
    written = labelled / ".github" / "pull_request_template.md"

    assert main(["setup", "--lang", "fr"]) == 0
    assert "+ .github/pull_request_template.md\n" in capsys.readouterr().out
    assert not written.exists()

    assert main(["setup", "--lang", "fr", "--apply"]) == 0
    assert written.read_text("utf-8") == render(PR, "fr")
    assert len(committed) == 1
    assert len(committed[0]) == 4
    assert str(written) in committed[0]

    capsys.readouterr()
    assert main(["setup"]) == 0
    assert "= .github/pull_request_template.md\n" in capsys.readouterr().out


def test_setup_overwrites_a_customized_one_with_force_only(
    labelled: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    own = labelled / "docs" / "pull_request_template.md"
    own.parent.mkdir()
    custom = render(PR).replace("To know", "Watch out")
    own.write_text(custom, "utf-8")

    assert main(["setup", "--apply", "--no-commit"]) == 0
    assert "~ docs/pull_request_template.md (differs" in capsys.readouterr().out
    assert own.read_text("utf-8") == custom

    assert main(["setup", "--apply", "--no-commit", "--force"]) == 0
    assert own.read_text("utf-8") == render(PR)
    assert pr_templates(labelled) == [own]


def test_setup_leaves_a_template_that_is_not_pacenotes(
    labelled: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    own = _foreign(labelled, "PULL_REQUEST_TEMPLATE.md")

    assert main(["setup", "--apply", "--no-commit", "--force"]) == 0

    out = capsys.readouterr().out
    assert "Pull request template kept: PULL_REQUEST_TEMPLATE.md" in out
    assert own.read_text("utf-8") == FOREIGN
    assert pr_templates(labelled) == [own]


# the opening


def test_pr_opens_with_the_sections_given(
    host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    own = host.root / ".github" / "pull_request_template.md"
    own.parent.mkdir()
    own.write_text(render(PR).replace("### 🔧 Changes", "### What moves"), "utf-8")

    assert host.pr(brief="Riders see their trips.\n", changes="- A list.\n") == 0

    assert host.body
    assert "### 🗣️ In short\n\nRiders see their trips.\n\n---\n" in host.body
    assert "### What moves\n\n- A list.\n\n---\n" in host.body
    assert host.body.endswith("\n<!-- pacenotes:closes -->\nCloses #7\n")
    assert "<!-- The choices a reader would question" in host.body
    assert capsys.readouterr().out == (
        "PR #9 opened as a draft, closing #7: https://github.com/o/r/pull/9\n"
        "description: up to date\nempty: decisions, to_know\n"
    )


def test_pr_opens_with_the_template_to_fill_when_nothing_is_given(
    host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    assert host.pr() == 0

    assert host.body
    assert host.body.startswith("<!-- pacenotes:template pr -->\n")
    assert host.body.endswith("Closes #7\n")
    out = capsys.readouterr().out
    assert "description: none yet\nempty: brief, changes, decisions, to_know\n" in out


@pytest.mark.parametrize(
    ("label", "given", "expected"),
    [
        ("type:feature", {}, False),
        ("type:bug", {}, True),
        ("bug", {}, True),
        ("type:feature", {"cause": "A race."}, True),
    ],
)
def test_the_root_cause_is_a_bugs_unless_given(
    host: Host, label: str, given: dict[str, str], expected: bool
) -> None:
    host.label = label

    assert host.pr(brief="Trips.", **given) == 0

    assert host.body
    found = [s.id for s in description.sections(host.body)]
    assert found == [name for name in IDS if expected or name != "cause"]


def test_a_repository_with_its_own_template_gets_no_section(
    host: Host, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _foreign(host.root)

    assert host.pr(brief="Trips.") == 1
    err = capsys.readouterr().err
    assert "PULL_REQUEST_TEMPLATE.md" in err
    assert "`--body FILE`" in err
    assert host.body is None
    assert not _pushed(fake_git)

    assert host.pr() == 0
    assert host.body == "Closes #7\n"


# an open one


def test_filling_a_section_leaves_the_others_as_they_are(host: Host) -> None:
    assert host.pr(brief="Trips.", changes="- A list.") == 0
    assert host.body
    host.body = host.body.replace("- A list.", "- A list, by hand.").replace(
        "\n", "\r\n"
    )

    assert host.pr(to_know="Nothing.") == 0

    assert host.section("brief") == "Trips."
    assert host.section("changes") == "- A list, by hand."
    assert host.section("to_know") == "Nothing."
    assert host.section("decisions").startswith("<!-- The choices")


def test_filling_the_last_section_drops_no_issue_it_closes(host: Host) -> None:
    assert host.pr(brief="Trips.") == 0
    assert main(["pr", "8"]) == 0
    assert host.body
    host.body += "\nThanks to all.\n"

    assert host.pr(to_know="Update first.") == 0

    assert host.section("to_know") == "Update first."
    assert host.body.endswith("Closes #7\n\nCloses #8\n\nThanks to all.\n")


def test_without_the_anchor_the_last_lines_close_the_issues(host: Host) -> None:
    assert host.pr(brief="Trips.") == 0
    assert host.body
    host.body = host.body.replace("<!-- pacenotes:closes -->\n", "")
    host.body += "- Fixes o/r#8, closes #9.\n"

    assert host.pr(to_know="Update first.") == 0

    assert host.section("to_know") == "Update first."
    assert host.body.endswith("\nCloses #7\n- Fixes o/r#8, closes #9.\n")


def test_a_section_it_lacks_is_added_where_the_template_has_it(host: Host) -> None:
    assert host.pr(brief="Trips.") == 0

    assert host.pr(cause="A race.") == 0

    assert host.body
    assert [s.id for s in description.sections(host.body)] == IDS
    assert host.section("cause") == "A race."


def test_a_description_that_only_closes_issues_gets_the_template(host: Host) -> None:
    host.body = "Closes #7\nCloses #8\n"

    assert host.pr(brief="Trips.") == 0

    assert host.section("brief") == "Trips."
    assert host.body.endswith("<!-- pacenotes:closes -->\nCloses #7\nCloses #8\n")


@pytest.mark.parametrize(
    ("body", "given", "told"),
    [
        ("By hand.\n\nCloses #7\n", "brief", "has no section"),
        ("Closes #7\n", "nope", "no section 'nope'"),
    ],
)
def test_a_section_with_nowhere_to_go_is_refused_before_anything_is_done(
    host: Host,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    body: str,
    given: str,
    told: str,
) -> None:
    host.body = body

    assert host.pr(**{given: "Trips."}) == 1

    err = capsys.readouterr().err
    assert told in err
    assert "`--body FILE`" in err
    assert host.body == body
    assert not _pushed(fake_git)


def test_body_and_fill_are_not_given_together(host: Host, fake_git: FakeGit) -> None:
    (host.root / "body.md").write_text("Whole.", "utf-8")

    assert host.pr("--body", "body.md", brief="Trips.") == 1
    assert host.body is None
    assert not _pushed(fake_git)


def test_the_number_left_out_by_hand_is_completed(host: Host) -> None:
    host.body = render(PR).replace("\n", "\r\n")

    assert host.pr() == 0

    assert host.body.endswith("<!-- pacenotes:closes -->\nCloses #7\n")


def test_a_number_left_out_in_the_text_is_not_the_one_completed() -> None:
    shown = "As so:\n\n```\nCloses #\n```\n"

    assert description.with_closes(shown, 7) == f"{shown}\nCloses #7\n"
    assert description.with_closes(f"{shown}\nCloses #\n", 7) == (
        f"{shown}\nCloses #7\n"
    )


# where it stands


def test_a_description_written_names_its_commit(host: Host) -> None:
    (host.root / "body.md").write_text("Whole.\n", "utf-8")

    assert host.pr(brief="Trips.") == 0
    assert host.body
    assert host.body.startswith(f"<!-- pacenotes:written {HEAD} -->\n")

    host.body = host.body.replace(HEAD, OLD)
    assert host.pr("--title", "Trips") == 0
    assert description.written_at(host.body) == OLD

    assert host.pr(changes="A list.") == 0
    assert host.body.count("pacenotes:written") == 1
    assert description.written_at(host.body) == HEAD

    assert host.pr("--body", "body.md") == 0
    assert host.body == f"<!-- pacenotes:written {HEAD} -->\nWhole.\n\nCloses #7\n"


def test_pr_gives_the_commits_made_since(
    host: Host, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    host.body = f"<!-- pacenotes:written {OLD} -->\nTrips.\n\nCloses #7\n"
    fake_git.on("log", returns="feat: a map\nfix: the map\n")

    assert host.pr() == 0

    assert capsys.readouterr().out == (
        "PR #9 pushed: u\n"
        "description: 2 commit(s) since it was written\n"
        "  feat: a map\n  fix: the map\n"
    )
    log = next(call for call in fake_git.calls if call[0] == "log")
    assert log[-3:] == ["HEAD", "^origin/develop", f"^{OLD}"]


@pytest.mark.parametrize("gone", [True, False])
def test_pr_gives_all_the_commits_when_it_names_none_of_the_branch(
    host: Host, fake_git: FakeGit, capsys: pytest.CaptureFixture[str], gone: bool
) -> None:
    written = f"<!-- pacenotes:written {OLD} -->\n" if gone else ""
    host.body = f"{written}Trips.\n\nCloses #7\n"
    fake_git.on("merge-base", "--is-ancestor", fails="")
    fake_git.on("log", returns="feat: a map\n")

    assert host.pr() == 0

    assert "commit(s)" in capsys.readouterr().out
    log = next(call for call in fake_git.calls if call[0] == "log")
    assert log[-2:] == ["HEAD", "^origin/develop"]


def test_pr_alone_changes_nothing_of_an_open_one(
    host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    host.body = "By hand.\r\n\r\nCloses #7"

    assert host.pr() == 0

    assert host.body == "By hand.\r\n\r\nCloses #7"
    assert not any(call[:2] == ["pr", "edit"] for call in host.fake.calls)

    host.body = "By hand."
    assert host.pr() == 0
    assert host.body == "By hand.\n\nCloses #7\n"


@pytest.mark.parametrize("body", ["", "Closes #7", "Closes #7, closes #8\n"])
def test_a_description_that_only_closes_issues_is_none(
    host: Host, fake_git: FakeGit, capsys: pytest.CaptureFixture[str], body: str
) -> None:
    host.body = body

    assert host.pr() == 0

    assert "description: none yet\n" in capsys.readouterr().out
    assert not any(call[0] == "log" for call in fake_git.calls)


@pytest.mark.spawns
def test_the_commits_since_are_the_branchs_own(tmp_path: Path) -> None:
    def run(*args: str, cwd: Path = tmp_path) -> str:
        who = ["-c", "user.name=T", "-c", "user.email=t@example.com"]
        done = subprocess.run(
            ["git", *who, *args], cwd=cwd, capture_output=True, text=True, check=True
        )
        return done.stdout.strip()

    def commit(subject: str, cwd: Path) -> str:
        run("commit", "--allow-empty", "-q", "-m", subject, cwd=cwd)
        return run("rev-parse", "HEAD", cwd=cwd)

    origin, clone = tmp_path / "origin", tmp_path / "clone"
    run("init", "-q", "-b", "develop", str(origin))
    commit("chore: start", origin)
    run("clone", "-q", str(origin), str(clone))
    run("switch", "-q", "-c", "trips", cwd=clone)
    first = commit("feat: trips", clone)
    commit("chore: someone else's", origin)
    run("fetch", "-q", "origin", cwd=clone)
    run("merge", "-q", "--no-edit", "origin/develop", cwd=clone)
    commit("fix: trips", clone)

    assert git.own_subjects(first, "develop", clone) == ["fix: trips"]
    assert git.own_subjects("", "develop", clone) == ["feat: trips", "fix: trips"]


# the merge


def test_the_message_of_a_commit_holds_what_github_shows() -> None:
    kept = "Run ``<!-- x -->`` once.\n\n```html\n<!-- shown -->\n```"
    body = description.fill(
        body_for(PR, "en", Path("/"))[0].replace("Closes #", "Closes #7"),
        {"brief": "Trips.<!-- a note -->", "changes": kept},
        "",
        with_cause=False,
    )

    assert description.commit_message(description.signed(body, HEAD)) == (
        f"### 🗣️ In short\n\nTrips.\n\n### 🔧 Changes\n\n{kept}\n\nCloses #7\n"
    )


@pytest.mark.parametrize(
    ("method", "setting", "given"),
    [
        ("squash", "squash_merge_commit_message", True),
        ("merge", "merge_commit_message", True),
        ("squash", "merge_commit_message", False),
        ("rebase", "squash_merge_commit_message", False),
    ],
)
def test_merge_gives_the_message_when_github_would_take_the_description(
    fake_gh: FakeGh, fake_git: FakeGit, method: str, setting: str, given: bool
) -> None:
    pull = {
        "number": 9,
        "url": "u",
        "state": "OPEN",
        "mergedAt": None,
        "isDraft": False,
        "isCrossRepository": True,
        "baseRefName": "develop",
        "headRefName": "trips",
        "body": f"<!-- pacenotes:written {HEAD} -->\r\nTrips.\r\n\r\nCloses #7",
        "comments": [],
        "closingIssuesReferences": [],
    }
    fake_gh.on("pr", "view", returns=pull)
    fake_gh.on("pr", "view", "9", "--json", "state", returns={"state": "MERGED"})
    fake_gh.on("pr", "merge")
    fake_gh.on("api", returns={"default_branch": "develop", setting: "PR_BODY"})
    fake_gh.on("repo", "view", returns={"nameWithOwner": "o/r"})
    view = {"state": "CLOSED", "body": "", "labels": [], "comments": []}
    fake_gh.on("issue", "view", returns=view)
    fake_git.on("worktree", "list", returns="worktree /repo\n")
    fake_git.on("branch", "--show-current", returns="trips\n")

    argv = ["merge", "7", "--pr", "9", "--method", method, "--force"]
    assert main(argv) == 0

    [merged] = [call for call in fake_gh.calls if call[:2] == ["pr", "merge"]]
    assert merged[3] == f"--{method}"
    assert ("--body-file" in merged) == given
    assert fake_gh.body_files == (["Trips.\n\nCloses #7\n"] if given else [])
