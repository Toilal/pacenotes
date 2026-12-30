"""The pull request's template, and the description `pr` writes, keeps and tells."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from pacenotes import description, gh, git
from pacenotes.cli import main
from pacenotes.sections import SectionError
from pacenotes.templates import PR, body_for, languages, pr_templates, render

from .conftest import FakeGh, FakeGit, behind, gitignore_as_committed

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
        if (kind, action) == ("pr", "view"):
            return json.dumps({"body": self.body})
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
    assert description.empty(text, render(PR)) == IDS
    assert not description.says(text, render(PR))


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
def labelled(tmp_path: Path, fake_gh: FakeGh, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / ".git").mkdir()
    gitignore_as_committed(monkeypatch)
    fake_gh.on("label", "list", returns=[])
    fake_gh.on("label", "create")
    fake_gh.on("issue", "list", returns=[])
    return tmp_path


def test_setup_writes_the_pull_request_template_and_commits_it_with_the_others(
    labelled: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fake_git: FakeGit,
) -> None:
    fake_git.on("status")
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
    assert len(committed[0]) == 5
    assert str(written) in committed[0]

    capsys.readouterr()
    assert main(["setup"]) == 0
    assert "= .github/pull_request_template.md\n" in capsys.readouterr().out


def test_setup_overwrites_a_customized_one_with_force_only(
    labelled: Path, capsys: pytest.CaptureFixture[str], fake_git: FakeGit
) -> None:
    fake_git.on("status")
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


def _latin(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(f"{text}Résumé\n".encode("latin-1"))


def test_templates_in_another_encoding_stop_no_other_command(
    labelled: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _latin(labelled / "docs" / "pull_request_template.txt", "")
    _latin(labelled / ".github" / "ISSUE_TEMPLATE" / "other.md", "")

    assert main(["template", "bug"]) == 0
    assert main(["setup", "--apply", "--no-commit"]) == 0

    out = capsys.readouterr().out
    assert "Pull request template kept: docs/pull_request_template.txt" in out
    assert "Other templates kept: other.md" in out


def test_a_template_to_fill_in_another_encoding_is_named(
    labelled: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _latin(labelled / "pull_request_template.md", "")
    feature = labelled / ".github" / "ISSUE_TEMPLATE" / "feature.md"
    _latin(feature, "<!-- pacenotes:template feature -->\n")

    for kind, path in (("pr", "pull_request_template.md"), ("feature", "feature.md")):
        assert main(["template", kind]) == 1
        assert f"{path} is not UTF-8" in capsys.readouterr().err
    assert main(["template", "tech"]) == 0
    assert main(["setup"]) == 0
    assert "~ .github/ISSUE_TEMPLATE/feature.md" in capsys.readouterr().out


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


# the parts a description is cut into

SHOWN = (
    "As so:\n\n```markdown\n<!-- pacenotes:section changes -->\n### Changes\n\n---\n\n"
    "<!-- pacenotes:closes -->\nCloses #\n```\n\nThat is all."
)


def _described(**contents: str) -> str:
    return description.with_closes(
        description.fill(render(PR), contents, render(PR), with_cause=True), 7
    )


def _section(body: str, name: str) -> str:
    return next(s.content for s in description.sections(body) if s.id == name)


@pytest.mark.parametrize(
    "body",
    [
        "",
        "By hand.\n\n---\n\nMore.\n\nCloses #7\n",
        render(PR),
        _described(brief=SHOWN, to_know="Last."),
        _described(brief="Trips.").replace("<!-- pacenotes:closes -->\n", ""),
        f"{_described(brief='Trips.')}\n<!-- pacenotes:section more -->\n### More\n",
    ],
)
def test_the_parts_joined_again_are_the_description(body: str) -> None:
    assert "".join(part.text for part in description._parts(body)) == body


@pytest.mark.parametrize(
    "closing",
    [
        "Closes #7 and closes #8",
        "Closes #7, #8",
        "Closes #7\nCloses https://github.com/o/r/issues/8",
        "Closes #7\nCloses #8\n\nThanks to all.",
        "Thanks to all.\n\nCloses #7 (trips), fixes #8 (map).",
        "Closes #7\n\n---\n\nSent from a phone.",
    ],
)
def test_without_its_anchor_what_follows_the_last_section_is_kept(closing: str) -> None:
    body = _described(to_know="Old.")
    body = body.replace("<!-- pacenotes:closes -->\nCloses #7\n", f"{closing}\n")

    after = description.fill(body, {"to_know": "New."}, render(PR), with_cause=True)

    assert after.endswith(f"\n\nNew.\n\n---\n\n{description.CLOSES}\n{closing}\n")
    assert "Old." not in after
    again = description.fill(after, {"to_know": "New."}, render(PR), with_cause=True)
    assert again == after


def test_without_anchor_nor_line_between_sections_the_closing_lines_are_kept() -> None:
    body = "<!-- pacenotes:section to_know -->\n### To know\n\nOld.\n\nFixes #8: map.\n"

    after = description.fill(body, {"to_know": "New."}, render(PR), with_cause=True)

    assert after == (
        "<!-- pacenotes:section to_know -->\n### To know\n\nNew.\n\n"
        "<!-- pacenotes:closes -->\nFixes #8: map.\n"
    )


@pytest.mark.parametrize("fence", ["```", "~~~", "````"])
def test_what_code_shows_is_text(fence: str) -> None:
    shown = SHOWN.replace("```", fence)
    body = _described(brief=shown, changes="- A list.")

    assert [s.id for s in description.sections(body)] == IDS
    assert _section(body, "brief") == shown
    assert _section(body, "changes") == "- A list."
    assert body.endswith("<!-- pacenotes:closes -->\nCloses #7\n")
    assert f"### 🗣️ In short\n\n{shown}\n\n### 🔧" in description.commit_message(
        body, render(PR)
    )

    after = description.fill(body, {"brief": "Short."}, render(PR), with_cause=True)
    assert after == _described(brief="Short.", changes="- A list.")


@pytest.mark.parametrize("comment", ["<!-->", "<!--->", "Empty <!--> here."])
def test_a_comment_that_ends_where_it_opens_hides_no_section(
    host: Host, comment: str
) -> None:
    assert host.pr(brief=comment, changes="- A list.") == 0
    present = [s.id for s in description.sections(host.body or "")]
    assert present == ["brief", "changes", "decisions", "to_know"]

    assert host.pr(brief="Short.") == 0

    assert host.section("changes") == "- A list."


@pytest.mark.parametrize(
    "shown", ["- ```sh\n  ls\n  ```", "* ```\n  ls\n  ```", "1. ~~~\n   ls\n   ~~~"]
)
def test_a_code_block_opened_on_a_list_items_line_is_one(
    host: Host, shown: str
) -> None:
    assert host.pr(brief=shown, changes="- A list.", decisions=shown) == 0
    present = [s.id for s in description.sections(host.body or "")]
    assert present == ["brief", "changes", "decisions", "to_know"]
    assert description.closes(f"{shown}\n\nCloses #8\n\n```\nx\n```\n", 8)

    assert host.pr(brief="Short.") == 0

    assert host.section("brief") == "Short."
    assert host.section("changes") == "- A list."
    assert host.section("decisions") == shown


@pytest.mark.parametrize(
    "text",
    [
        "```\nCloses #7\n```",
        "Write `Closes #7` there.",
        "<!-- Closes #7 -->",
        "Closes `this` #7",
        "~~~\nCloses #\n~~~",
    ],
)
def test_an_issue_named_where_github_does_not_read_it_is_not_closed(text: str) -> None:
    assert not description.closes(text, 7)
    assert description.with_closes(text, 7) == f"{text}\n\nCloses #7\n"


def test_an_anchor_within_a_line_or_a_comment_is_text() -> None:
    body = _described(
        brief="Its <!-- pacenotes:section changes --> anchor.",
        changes="<!-- as so:\n<!-- pacenotes:section brief -->\nDone.",
    )

    assert [s.id for s in description.sections(body)] == IDS


def test_the_closing_lines_may_come_before_the_sections(
    host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    closing = "<!-- pacenotes:closes -->\nCloses #\n"
    text = render(PR).replace(closing, "")
    text = text.replace(
        "<!-- pacenotes:section brief", f"{closing}\n<!-- pacenotes:section brief"
    )
    own = host.root / "pull_request_template.md"
    own.write_text(text, "utf-8")

    assert host.pr(brief="Trips.") == 0
    assert host.pr(cause="A race.", changes="- A list.") == 0

    assert host.body
    assert [s.id for s in description.sections(host.body)] == IDS
    assert host.section("brief") == "Trips."
    assert host.body.index("Closes #7") < host.body.index("pacenotes:section brief")
    assert host.body.count("Closes #") == 1
    assert host.body.count("<!-- pacenotes:closes -->") == 1
    assert "up to date" in capsys.readouterr().out


def test_an_anchor_with_nothing_after_it_still_starts_the_closing_lines() -> None:
    body = _described(to_know="Old.").replace("\nCloses #7\n", "")
    assert body.endswith("<!-- pacenotes:closes -->")

    after = description.fill(body, {"to_know": "New."}, render(PR), with_cause=True)
    after = description.with_closes(after, 7)

    assert after.endswith("\n\nNew.\n\n---\n\n<!-- pacenotes:closes -->\n\nCloses #7\n")


@pytest.mark.parametrize("between", ["\n\n", "\n- ", "\n## ", "\n> ", "\n1. "])
def test_lone_backticks_of_two_blocks_hold_no_code(between: str) -> None:
    body = f"Use the ` key.<!-- a note -->{between}And ` again.\n\nCloses #7\n"

    assert description.commit_message(body, render(PR)) == body.replace(
        "<!-- a note -->", ""
    )


def _last(content: str) -> str:
    """A description of one section, with no anchor for its closing lines."""
    section = "<!-- pacenotes:section to_know -->\n### To know"
    return f"{section}\n\n{content}\n\n---\n\nCloses #8\n"


def _anchored(body: str) -> str:
    return body.replace("\nCloses #8\n", f"\n{description.CLOSES}\nCloses #8\n")


@pytest.mark.parametrize(
    "content",
    [
        "One.\n\n---\n\nTwo.",
        "One.\n\n---\n\n---\n\nTwo.",
        "```yaml\na: 1\n\n---\n\nb: 2\n```",
        "`A title`\n---\nTwo.",
    ],
)
def test_a_line_drawn_in_the_last_section_does_not_end_it(content: str) -> None:
    body = _last(content)

    assert _section(body, "to_know") == content
    after = description.fill(body, {"to_know": "New."}, render(PR), with_cause=True)
    assert after == _anchored(_last("New."))


@pytest.mark.parametrize(
    "shown",
    [
        "````md\n```\n<!-- pacenotes:section brief -->\n````",
        "~~~~md\n~~~\n<!-- pacenotes:section brief -->\n~~~~",
        "```md\n<!-- pacenotes:section brief -->\n`````",
        "~~~md\n<!-- pacenotes:section brief -->\n~~~~~",
    ],
)
def test_a_code_block_ends_at_a_fence_at_least_as_long_as_its_own(shown: str) -> None:
    body = _last(f"{shown}\n\nAfter.")

    assert [s.id for s in description.sections(body)] == ["to_know"]
    body = body.replace("After.", "<!-- pacenotes:section more -->")
    assert [s.id for s in description.sections(body)] == ["to_know", "more"]


def test_a_line_drawn_in_code_ends_no_section() -> None:
    shown = "```yaml\na: 1\n\n---\n\nb: 2\n```"
    body = _last(shown).replace("\n```\n\n---\n", "\n```\n")

    assert _section(body, "to_know") == shown


def test_a_code_block_never_closed_hides_no_section() -> None:
    body = "~~~~\n" + _last("Old.") + "~~~\n"

    assert [s.id for s in description.sections(body)] == ["to_know"]


@pytest.mark.parametrize("opened", ["```", "~~~", "  ````md", "<!--"])
@pytest.mark.parametrize("option", ["--fill brief", "--body"])
def test_what_is_never_closed_is_refused(
    host: Host,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    opened: str,
    option: str,
) -> None:
    text = host.root / "text.md"
    text.write_text(f"```\nOne.\n```\n\n{opened}\nTwo.\n", "utf-8")
    given = {"--fill brief": f"--fill=brief={text}", "--body": f"--body={text}"}

    assert host.pr(given[option]) == 1

    told = f"{option}: a code block or a comment is never closed"
    assert told in capsys.readouterr().err
    assert host.body is None
    assert not _pushed(fake_git)


def test_a_section_is_not_added_to_a_description_left_open(
    host: Host, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    body = _last("Old.") + "\n<!-- never closed\n"
    host.body = body

    assert host.pr(brief="Trips.") == 1

    assert "the pull request's description: a code block" in capsys.readouterr().err
    assert host.body == body
    assert not _pushed(fake_git)


@pytest.mark.parametrize(
    "content", ["Written `<!--` or <!-- as is.", "A <!-- note\nhere -->."]
)
def test_a_comment_opened_within_a_line_ends_with_its_paragraph(content: str) -> None:
    body = _described(brief=content, changes="- A list.")

    assert [s.id for s in description.sections(body)] == IDS
    assert _section(body, "brief") == content


def test_a_code_block_closed_is_taken(host: Host) -> None:
    shown = "```\nOne.\n```"

    assert host.pr(brief=shown) == 0
    assert host.section("brief") == shown


def test_an_escaped_backtick_opens_no_code() -> None:
    body = "The \\` key.<!-- a note --> Its ` too.\n\nCloses #7\n"

    assert description.commit_message(body, render(PR)) == body.replace(
        "<!-- a note -->", ""
    )


def test_text_beside_an_anchor_makes_it_no_anchor() -> None:
    body = _last("Old.").replace("Old.", "<!-- pacenotes:section brief --> is one.")

    assert [s.id for s in description.sections(body)] == ["to_know"]


def test_the_last_number_left_out_is_the_one_completed() -> None:
    assert description.with_closes("Closes #\n\nCloses #\n", 7) == (
        "Closes #\n\nCloses #7\n"
    )


def test_a_section_is_added_first_below_closing_lines_that_come_first() -> None:
    text = render(PR)
    closing = text[text.index("<!-- pacenotes:closes") :]
    changes = "<!-- pacenotes:section changes -->\n### Changes\n\nA list."

    after = description.fill(closing + changes, {"brief": "T."}, text, with_cause=True)

    assert [s.id for s in description.sections(after)] == ["brief", "changes"]
    assert after.startswith(closing)
    after = description.fill(after, {"to_know": "Last."}, text, with_cause=True)
    assert "\n\nA list.\n\n<!-- pacenotes:section to_know -->\n" in after


def test_a_section_the_template_ends_with_is_added_apart_from_the_next() -> None:
    template = "<!-- pacenotes:section brief -->\n### In short"

    after = description.fill(_last("Old."), {"brief": "T."}, template, with_cause=True)

    added = "<!-- pacenotes:section brief -->\n### In short\n\nT.\n\n"
    assert after == added + _anchored(_last("Old."))


def test_text_written_after_the_closing_lines_is_a_description() -> None:
    body = render(PR).replace("Closes #", "Closes #7")

    assert not description.says(body, render(PR))
    assert description.says(f"{body}\nThanks to all.\n", render(PR))


def test_the_closing_lines_are_no_section_to_fill() -> None:
    with pytest.raises(SectionError, match="no section 'closes'"):
        description.fill(_last("Old."), {"closes": "x"}, render(PR), with_cause=True)


def test_a_template_that_closes_nothing_gets_the_closing_lines_at_its_end() -> None:
    template = _last("To fill.").replace("Closes #8\n", "")

    assert description.laid_on(template, "Closes #8\n") == _last("To fill.")


def test_the_templates_line_is_completed_when_a_section_closes_the_issue(
    host: Host,
) -> None:
    assert host.pr(brief="Fixes #7, at last.") == 0

    assert host.body
    assert host.body.endswith("<!-- pacenotes:closes -->\nCloses #7\n")


# where it stands
@pytest.mark.parametrize("ending", ["\n", "\r\n", "", " \t\n"])
def test_signing_accepts_complete_marker_lines(ending: str) -> None:
    body = f"<!-- pacenotes:written {OLD} -->{ending}"
    assert description.written_at(body) == OLD
    assert description.signed(body, HEAD) == description.signed("", HEAD)


@pytest.mark.parametrize("commit", [OLD, "b" * 64])
def test_signing_preserves_inline_markers(commit: str) -> None:
    body = f"<!-- pacenotes:written {commit} --> Migration notes."
    assert description.written_at(body) == ""
    signed = description.signed(body, OLD)
    assert signed.endswith(body)
    assert (
        description.signed(signed, HEAD) == f"<!-- pacenotes:written {HEAD} -->\n{body}"
    )


@pytest.mark.parametrize("old", [OLD, "b" * 64])
@pytest.mark.parametrize("new", [HEAD, "a" * 64])
def test_signing_replaces_the_full_commit_marker(old: str, new: str) -> None:
    body = description.signed("Trips.", old)
    assert description.written_at(body) == old
    assert description.signed(body, new) == f"<!-- pacenotes:written {new} -->\nTrips."


def test_signing_repairs_duplicate_sha256_markers() -> None:
    marker = f"<!-- pacenotes:written {'b' * 64} -->\n"
    body = description.signed(marker + marker + "Trips.", HEAD)
    assert body == f"<!-- pacenotes:written {HEAD} -->\nTrips."


@pytest.mark.parametrize("commit", ["", "b" * 41, "b" * 63, "b" * 65, "z" * 64])
def test_signing_keeps_handwritten_content(commit: str) -> None:
    prefix = f"<!-- pacenotes:written {commit} -->\n" if commit else ""
    body = prefix + "Trips."
    assert description.written_at(body) == ""
    assert (
        description.signed(body, HEAD) == f"<!-- pacenotes:written {HEAD} -->\n{body}"
    )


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
    assert log[-3:] == ["HEAD", "^FETCH_HEAD", f"^{OLD}"]


@pytest.mark.parametrize("gone", [True, False])
def test_pr_gives_all_the_commits_when_it_names_none_of_the_branch(
    host: Host, fake_git: FakeGit, capsys: pytest.CaptureFixture[str], gone: bool
) -> None:
    written = f"<!-- pacenotes:written {OLD} -->\n" if gone else ""
    host.body = f"{written}Trips.\n\nCloses #7\n"
    fake_git.on("merge-base", "--is-ancestor", fails="")
    fake_git.on("log", returns="feat: a map\n")

    assert host.pr() == 0

    told = "the branch no longer has" if gone else "written by hand, the branch has 1"
    out = capsys.readouterr().out
    assert f"description: {told}" in out
    assert "\n  feat: a map\n" in out
    log = next(call for call in fake_git.calls if call[0] == "log")
    assert log[-2:] == ["HEAD", "^FETCH_HEAD"]


def test_an_edit_made_during_the_push_is_kept(
    host: Host, fake_git: FakeGit, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert host.pr(brief="Trips.", changes="- A list.") == 0

    def run(args: Sequence[str], cwd: Path, **options: Any) -> str:
        if args[0] == "push" and host.body:
            host.body = host.body.replace("- A list.", "- A list, by hand.")
        return fake_git.run(args, cwd, **options)

    monkeypatch.setattr(git, "run", run)

    assert host.pr(to_know="Nothing.") == 0

    assert host.section("changes") == "- A list, by hand."
    assert host.section("to_know") == "Nothing."


def test_commits_that_cannot_be_told_do_not_stop_the_push(
    host: Host, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    host.body = "By hand.\n\nCloses #7\n"
    fake_git.on("fetch", fails="no such ref")

    assert host.pr() == 0

    assert _pushed(fake_git)
    assert "the commits since are not known (no such ref)" in capsys.readouterr().out

    host.body = "Closes #7\n"
    assert host.pr(brief="Trips.") == 0
    assert "description: up to date\n" in capsys.readouterr().out


def test_what_the_template_shows_is_not_a_description(
    host: Host,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    box = "- [ ] changelog updated"
    text = render(PR).replace("\n### ⚠️ To know\n", f"\n### ⚠️ To know\n\n{box}\n")
    text = text.replace("\n### 🔍 Root cause\n", "\n### 🔍 Root cause\n\nTo tell.\n")
    (host.root / "pull_request_template.md").write_text(f"Be kind.\n\n{text}", "utf-8")

    assert host.pr() == 0
    assert host.pr() == 0
    assert host.body
    assert box in host.body
    assert "To tell." not in host.body
    left = "empty: brief, changes, decisions, to_know\n"
    assert capsys.readouterr().out.count(f"description: none yet\n{left}") == 2

    assert host.pr(brief="Trips.") == 0
    blank = (host.root / "pull_request_template.md").read_text("utf-8")
    message = description.commit_message(host.body, blank)
    assert message == "### 🗣️ In short\n\nTrips.\n\nCloses #7\n"

    with_box = host.body
    host.body = host.body.replace(box, "")
    capsys.readouterr()
    assert host.pr() == 0
    assert f"\n{left.replace('brief, ', '')}" in capsys.readouterr().out

    host.body = with_box.replace("- [ ]", "- [x]")
    assert host.pr() == 0
    assert "empty: changes, decisions\n" in capsys.readouterr().out


def test_a_repositorys_own_template_left_as_it_is_is_no_description(
    host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    _foreign(host.root)
    host.body = f"{FOREIGN}\nCloses #7\n".replace("\n", "\r\n")

    assert host.pr() == 0
    assert "description: none yet\n" in capsys.readouterr().out

    host.body = host.body.replace("## Why", "## Why\r\n\r\nTrips.")
    assert host.pr() == 0
    assert "description: up to date\n" not in capsys.readouterr().out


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

    run("push", "-q", "origin", "trips", cwd=clone)
    single = tmp_path / "single"
    run("clone", "-q", "--single-branch", "-b", "trips", str(origin), str(single))
    assert git.own_subjects(first, "develop", single) == ["fix: trips"]


# the merge


def test_the_message_of_a_commit_holds_what_github_shows() -> None:
    kept = "Run ``<!-- x -->`` once.\n\n```html\n<!-- shown -->\n```"
    body = description.fill(
        body_for(PR, "en", Path("/"))[0].replace("Closes #", "Closes #7"),
        {"brief": "Trips.<!-- a note -->", "changes": kept},
        "",
        with_cause=False,
    )

    assert description.commit_message(description.signed(body, HEAD), render(PR)) == (
        f"### 🗣️ In short\n\nTrips.\n\n### 🔧 Changes\n\n{kept}\n\nCloses #7\n"
    )


@pytest.mark.parametrize(
    ("before", "closing", "kept"),
    [
        ("", "Closes #7", ""),
        ("", "Closes #7\nPart of #12", "\n\nPart of #12"),
        ("", "Closes #7, the trips half", ""),
        ("", "Closes #7\n`Closes #8` is code", "\n\n`Closes #8` is code"),
        ("Context line\nCloses #1\n\n", "Closes #7", ""),
        ("", "The trips half, closes #7", ""),
        ("", "Part of #12, closes #7\nSee the map.", "\n\nSee the map."),
        ("", "Closes\n#7\nSee the map.", "\n\nSee the map."),
        ("Context line\nThe trips, also closes #9\n\n", "Closes #7", ""),
        ("", "Closes owner/repo#7", ""),
        ("", "Closes https://example.com/o/r/issues/7", ""),
        ("", "Closes https://example.com/o/r/-/work_items/7", ""),
        ("", "Closes #", ""),
        ("Context line\nThe trips, also fixes o/r#7\n\n", "Closes #7", ""),
        ("", "Closing #7", ""),
        ("", "Implements #7", ""),
        ("", "Fixes issue #7", ""),
        ("", "Fixing issues #7 and #8", ""),
        ("Context line\nThe trips, resolving #9\n\n", "Closes #7", ""),
        (
            "",
            "Closes #7\nThe implementation #3 asked.",
            "\n\nThe implementation #3 asked.",
        ),
    ],
)
def test_the_message_of_a_commit_can_leave_out_what_closes_issues(
    before: str, closing: str, kept: str
) -> None:
    body = description.fill(
        body_for(PR, "en", Path("/"))[0].replace("Closes #", closing),
        {"brief": "Trips, as #3 asked, which fixes #4."},
        "",
        with_cause=False,
    )

    message = description.commit_message(before + body, render(PR), closing=False)

    shown = "### 🗣️ In short\n\nTrips, as #3 asked, which fixes #4."
    preamble = "Context line\n\n" if before else ""
    assert message == f"{preamble}{shown}{kept}\n"


def _merged(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    method: str = "squash",
    setting: str = "squash_merge_commit_message",
    githubs: str = "Trips.\r\n\r\nCloses #7",
    body: str = "Trips.\r\n\r\nCloses #7",
) -> list[str]:
    """Merges the pull request 9, whose own message GitHub would write as `githubs`."""
    behind(fake_gh, 0)
    pull = {
        "number": 9,
        "url": "u",
        "state": "OPEN",
        "mergedAt": None,
        "isDraft": False,
        "isCrossRepository": True,
        "baseRefName": "develop",
        "headRefName": "trips",
        "headRefOid": "a" * 40,
        "body": f"<!-- pacenotes:written {HEAD} -->\r\n{body}",
        "comments": [],
        "closingIssuesReferences": [],
    }
    fake_gh.on("pr", "view", returns=pull)
    fake_gh.on("pr", "view", "9", "--json", "state", returns={"state": "MERGED"})
    fake_gh.on("pr", "view", "9", "--json", "id", returns={"id": "PR_9"})
    fake_gh.on("pr", "merge")
    fake_gh.on("api", returns={"default_branch": "develop", setting: "PR_BODY"})
    node = {"data": {"node": {"viewerMergeBodyText": githubs}}}
    fake_gh.on("api", "graphql", returns=node)
    fake_gh.on("repo", "view", returns={"nameWithOwner": "o/r"})
    view = {"state": "CLOSED", "body": "", "labels": [], "comments": []}
    fake_gh.on("issue", "view", returns=view)
    fake_git.on("worktree", "list", returns="worktree /repo\0\0")
    fake_git.on("branch", "--show-current", returns="trips\n")

    assert main(["merge", "7", "--pr", "9", "--method", method, "--force"]) == 0

    [merged] = [call for call in fake_gh.calls if call[:2] == ["pr", "merge"]]
    assert merged[3] == f"--{method}"
    assert merged[4:6] == ["--match-head-commit", "a" * 40]
    assert ("--body-file" in merged) == bool(fake_gh.body_files)
    return fake_gh.body_files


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
    written = _merged(fake_gh, fake_git, method, setting)

    assert written == (["Trips.\n\nCloses #7\n"] if given else [])
    asked = [call for call in fake_gh.calls if call[:2] == ["api", "graphql"]]
    sent = ["id=PR_9", f"method={method.upper()}"]
    assert [[call[-3], call[-1]] for call in asked] == [sent] * given


CREDITS = "Signed-off-by: A <a@example.com>\nCo-authored-by: B <b@example.com>"


@pytest.mark.parametrize(
    ("ending", "added"),
    [
        (f"\n\n---------\n\n{CREDITS}", f"\n\n{CREDITS}"),
        (f"\r\n\r\n{CREDITS}\r\n", f"\n\n{CREDITS}"),
        ("\n\nSee-also: the map", ""),
        ("\n\nWith B.\nCo-authored-by: B <b@example.com>", ""),
    ],
)
def test_the_message_keeps_the_co_authors_github_names(
    fake_gh: FakeGh, fake_git: FakeGit, ending: str, added: str
) -> None:
    [message] = _merged(fake_gh, fake_git, githubs=f"Trips.\n\nCloses #7{ending}")

    assert message == f"Trips.\n\nCloses #7{added}\n"


def test_the_co_authors_a_description_names_are_not_named_twice(
    fake_gh: FakeGh, fake_git: FakeGit
) -> None:
    body = f"Closes #7\n\n{CREDITS}"

    assert _merged(fake_gh, fake_git, githubs=body, body=body) == [f"{body}\n"]


def test_the_commit_holds_nothing_of_a_template_left_as_it_is(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / ".git").mkdir()
    _foreign(tmp_path)
    monkeypatch.chdir(tmp_path)

    body = f"{FOREIGN}\nCloses #7\n"
    assert _merged(fake_gh, fake_git, githubs=body, body=body) == ["Closes #7\n"]


def test_the_numbers_a_description_may_close_are_those_a_keyword_names() -> None:
    body = (
        "Closes #7\nfixes https://gitlab.example.com/g/r/-/issues/12 and resolves #3.\n"
        "Closes https://gitlab.example.com/g/r/-/work_items/14\n"
        "See #9, and `Closes #5` in code."
    )

    assert description.closing_numbers(body) == [3, 7, 12, 14]
