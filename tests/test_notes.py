"""The fork's notes, in contribution mode: what pacenotes keeps of upstream's issues and
pull requests where upstream does not take it, on real git repositories."""

from __future__ import annotations

import json
import shlex
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, cast

import pytest

from pacenotes import (
    acceptance,
    criteria_there,
    gh,
    git,
    github,
    gitlab,
    hosts,
    notes,
    store,
)
from pacenotes.cli import main
from pacenotes.description import without_anchors
from pacenotes.host import (
    Host,
    HostError,
    IncompleteRead,
    Inheritance,
    InheritedTemplate,
)
from pacenotes.issues import Issue
from pacenotes.schema import LABELS
from pacenotes.upstream import OF_ITS_OWNER, Upstream, digest

from . import files_repo
from . import test_contribution as contributing
from .conftest import FakeGh, FakeGlab, issue

pytestmark = [pytest.mark.spawns, pytest.mark.real_host]

UP, FORK = contributing.UP, contributing.FORK
HOME = f"https://github.com/{UP}"
CONFIG = f"repos/{UP}/contents/.pacenotes/config.yaml?ref=main"
MARKED = "<!-- pacenotes:template feature -->\n"
fork = contributing.fork


@dataclass
class World:
    """Upstream on GitHub: issue 7, the pull request 9 once opened, and what was
    written there."""

    fake: FakeGh
    issue: dict[str, Any]
    pull: dict[str, Any] = field(default_factory=dict)
    head: Callable[[], str] = str
    writes: list[list[str]] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)
    editable: bool = False
    meanwhile: Callable[[], None] = lambda: None

    def labels(self, *names: str, may: bool) -> None:
        contributing._permissions(self.fake, *(["triage"] if may else []))
        listed = [{"name": name} for name in names]
        self.fake.on("label", "list", returns=listed)

    def adopts_pacenotes(self) -> None:
        self.fake.on("api", CONFIG, returns="review: {passes: 3}\n")

    def run(
        self, args: Sequence[str], repo: str | None = None, accept: Any = ()
    ) -> str:
        what = tuple(args[:2])
        given = list(args)
        text = None
        if "--body-file" in given:
            text = _read(given[given.index("--body-file") + 1])
        text = next((_read(a[6:]) for a in given if a.startswith("body=@")), text)
        reads = what in {("issue", "view"), ("pr", "view"), ("pr", "list")}
        if not reads and (what[0] in ("issue", "pr") or "-X" in given):
            self.writes.append(given)
            self.texts += [text] if text is not None else []
        if what == ("repo", "view"):
            return json.dumps({"url": HOME})
        if "number=7" in given and what == ("api", "graphql"):
            self.meanwhile()
            found = {"body": self.issue["body"], "viewerCanUpdate": self.editable}
            return json.dumps({"data": {"repository": {"issue": found}}})
        if what == ("issue", "view"):
            if args[2] != "7":
                return json.dumps({**issue(int(args[2])), "state": "OPEN"})
            return json.dumps(self.issue)
        if what == ("issue", "create"):
            self.issue["body"] = text
            return f"{HOME}/issues/7\n"
        if what == ("issue", "edit"):
            names = [label["name"] for label in self.issue["labels"]]
            if text is not None:
                self.issue["body"] = text
            if "--add-label" in given:
                names += given[given.index("--add-label") + 1].split(",")
            if "--remove-label" in given:
                gone = given[given.index("--remove-label") + 1].split(",")
                names = [name for name in names if name not in gone]
            self.issue["labels"] = [{"name": name} for name in names]
            return ""
        if what == ("api", f"repos/{UP}/pulls"):
            self.pull = contributing._pull(9, FORK, body=text, comments=[])
            closing = [{"number": 9, "url": f"{HOME}/pull/9"}]
            self.issue["closedByPullRequestsReferences"] = closing
            return json.dumps({"number": 9, "html_url": f"{HOME}/pull/9"})
        if what == ("pr", "list"):
            return json.dumps([self.pull] if self.pull else [])
        if what == ("pr", "view"):
            return json.dumps({**self.pull, "headRefOid": self.head()})
        if what == ("pr", "edit"):
            self.pull |= {"body": text} if text is not None else {}
            return ""
        if what == ("pr", "ready"):
            self.pull["isDraft"] = False
            return ""
        if what == ("pr", "comment"):
            comment = {
                "body": text,
                "url": f"{HOME}/pull/9#issuecomment-1",
                "viewerDidAuthor": True,
            }
            self.pull["comments"] = [comment]
            return f"{comment['url']}\n"
        if what == ("api", f"repos/{UP}/issues/comments/1"):
            self.pull["comments"][0]["body"] = text
            return ""
        if what[0] == "api" and what[1].startswith(f"repos/{UP}/commits/"):
            return "{}"
        return self.fake.run(args, repo, accept)


def _read(path: str) -> str:
    return Path(path).read_bytes().decode()


@pytest.fixture
def up(fork: Path, fake_gh: FakeGh, monkeypatch: pytest.MonkeyPatch) -> World:
    world = World(fake_gh, contributing._item(state="OPEN", comments=[]))
    world.head = lambda: git.head(fork)
    monkeypatch.setattr(gh, "run", world.run)
    monkeypatch.setattr(gh, "has_commit", lambda sha, repo: True)
    monkeypatch.setattr(hosts, "matches_remote", lambda repo, address: True)
    return world


def _file(root: Path, name: str, text: str) -> str:
    path = root.parent / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def _clone(fork: Path, name: str = "other") -> Path:
    """Another clone of the fork, on another machine."""
    there = fork.parent / name
    git.run(["clone", "--quiet", str(fork.parent / "me/r"), str(there)], fork.parent)
    git.run(["remote", "add", "upstream", str(fork.parent / "up/r")], there)
    return there


def _go(monkeypatch: pytest.MonkeyPatch, root: Path) -> None:
    monkeypatch.chdir(root)
    contributing._forget(monkeypatch)


def _noted(root: Path) -> list[str]:
    """The subjects of the notes' commits on origin, the newest first."""
    log = ["log", "--format=%s", "refs/heads/pacenotes"]
    return git.run(log, root.parent / "me/r").splitlines()


def _refined(root: Path) -> None:
    """Issue 7 on a template in the notes, one criterion, ready."""
    assert main(["set", "7", "--kind", "bug", "--size", "S"]) == 0
    assert main(["adopt", "7", "--apply"]) == 0
    text = _file(root, "ac.md", "When a trip ends, then it is listed.\n")
    assert main(["section", "7", "--fill", f"acceptance={text}"]) == 0
    assert main(["check", "7", "--all", "--ready"]) == 0


def _proposed(root: Path) -> None:
    """The branch of issue 7, its pull request opened."""
    assert main(["start", "feat-7-trips"]) == 0
    contributing._commit(root, "trips.txt")
    text = _file(root, "body.md", "What it does.\n")
    assert main(["pr", "7", "--body", text]) == 0


def _passed(root: Path, capsys: pytest.CaptureFixture[str], number: str = "7") -> None:
    """A review pass that finds nothing."""
    start = git.run(["merge-base", "HEAD", "upstream/main"], root).strip()
    found = _file(root, "native.json", "[]")
    capsys.readouterr()
    span = f"{start}...{git.head(root)}"
    assert main(["review", number, "brief", found, "--commit", span]) == 0
    brief = capsys.readouterr().out.split('{"brief": "')[1].split('"')[0]
    answer = {"brief": brief, "findings": [], "dismissed": {}, "known": {}}
    given = _file(root, "answer.json", json.dumps({**answer, "reopened": {}}))
    assert main(["review", number, "pass", given]) == 0


# An upstream that does not use pacenotes


@pytest.mark.parametrize("may", [False, True])
def test_nothing_of_pacenotes_is_written_on_an_upstream_that_does_not_use_it(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str], may: bool
) -> None:
    up.labels(*(label.name for label in LABELS), "area", may=may)
    if may:
        up.fake.on(
            *("api", f"repos/{UP}"),
            returns={
                "default_branch": "main",
                "permissions": {"triage": True, "push": True},
            },
        )
    body = _file(fork, "new.md", f"Trips are lost.\n{MARKED}")
    new = ["new", "bug", "--title", "Trips", "--body", body, "--label", "area"]
    assert main([*new, "--priority", "high", "--blocked-by", "3"]) == 0
    _refined(fork)
    assert main(["set", "7", "--status", "doing", "--blocked-by", "4"]) == 0
    _proposed(fork)
    _passed(fork, capsys)
    assert main(["ac", "7", "AC-1", "--proof", "seen"]) == 0
    assert main(["seal", "7"]) == 0
    assert main(["link", "7"]) == 0
    assert main(["pr", "7", "--ready"]) == 0

    assert up.issue["body"] == "Trips are lost.\n"
    labels = [w[w.index("--label") + 1] for w in up.writes if "--label" in w]
    assert labels == (["area"] if may else [])
    assert up.pull["body"] == "What it does.\n\nCloses #7\n"
    assert up.pull["comments"] == []
    assert not any("pacenotes" in text for text in up.texts)
    assert [write[:2] for write in up.writes] == [
        ["issue", "create"],
        ["api", f"repos/{UP}/pulls"],
        ["pr", "ready"],
    ]


def test_a_refined_issue_and_its_review_are_read_on_another_clone(
    fork: Path,
    up: World,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    up.labels(may=False)
    _refined(fork)
    _proposed(fork)
    _passed(fork, capsys)
    assert git.status(".pacenotes", fork) == ""
    other = _clone(fork)
    _go(monkeypatch, other)
    capsys.readouterr()

    assert main(["show", "7"]) == 0
    shown = capsys.readouterr().out
    assert main(["ac", "7"]) == 0
    assert "AC-1  pending   When a trip ends, then it is listed." in (
        capsys.readouterr().out
    )
    assert main(["section", "7", "context"]) == 0
    assert "> Why." in capsys.readouterr().out
    assert main(["review", "7"]) == 0
    assert "after 1 pass: nothing left to settle" in capsys.readouterr().out

    assert "bug · size:S · ready" in shown
    assert "contribution mode: upstream's issue, the fork is me/r" in shown
    assert "note: .pacenotes/store/issues/7.md" in shown
    assert "after 1 pass: nothing left to settle" in shown
    assert "upstream's text changed" not in shown
    assert (other / ".pacenotes/store/pulls/9.md").is_file()


def test_next_ranks_by_the_notes(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str]
) -> None:
    up.labels(may=False)
    assert main(["set", "7", "--priority", "high", "--blocked-by", "3"]) == 0
    assert main(["set", "8", "--priority", "low"]) == 0
    listed = [
        {**issue(n), "state": "OPEN", "url": f"{HOME}/issues/{n}"} for n in (3, 7, 8)
    ]
    up.fake.on("issue", "list", returns=listed)
    up.fake.on("repo", "view", returns={"url": HOME})
    capsys.readouterr()

    assert main(["next", "--json"]) == 0

    found = json.loads(capsys.readouterr().out)
    assert [i["number"] for i in found["next"]] == [8, 3]
    assert [i["number"] for i in found["blocked"]] == [7]


def test_show_says_that_upstream_s_text_changed(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str]
) -> None:
    up.labels(may=False)
    _refined(fork)
    capsys.readouterr()
    assert main(["show", "7"]) == 0
    assert "text changed" not in capsys.readouterr().out

    up.issue["body"] = "Why, and how.\n"

    assert main(["show", "7"]) == 0
    out = capsys.readouterr().out
    assert "upstream's text changed since the note was taken" in out
    assert "> Why." in out
    assert main(["show", "7", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["upstream_changed_since"]
    assert main(["check", "7", "--all", "--uncheck"]) == 0
    capsys.readouterr()
    assert main(["show", "7"]) == 0
    assert "upstream's text changed" in capsys.readouterr().out


def test_a_note_of_labels_alone_is_about_the_text_they_were_last_set_on(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str]
) -> None:
    up.labels(may=False)
    assert main(["set", "7", "--size", "S"]) == 0
    up.issue["body"] = "Why, and how.\n"
    assert main(["show", "7"]) == 0
    assert "text changed" in capsys.readouterr().out

    assert main(["set", "7", "--size", "M"]) == 0
    capsys.readouterr()
    assert main(["show", "7"]) == 0

    out = capsys.readouterr().out
    assert "text changed" not in out
    assert "Why, and how." in out


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("given", [["--fill", "brief={}"], []])
def test_pr_refuses_a_description_in_sections(
    fork: Path,
    up: World,
    capsys: pytest.CaptureFixture[str],
    given: list[str],
    existing: bool,
) -> None:
    if existing:
        _proposed(fork)
        up.writes.clear()
    else:
        assert main(["start", "feat-7-trips"]) == 0
        contributing._commit(fork, "trips.txt")
    text = _file(fork, "brief.md", "Trips.\n")

    done = main(["pr", "7", *(arg.format(text) for arg in given)])

    assert done == (0 if existing and not given else 1)
    assert ("--body FILE" in capsys.readouterr().err) is bool(done)
    assert up.writes == []


def test_the_description_is_published_as_it_is_given(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str]
) -> None:
    _proposed(fork)
    assert "description: up to date" in capsys.readouterr().out
    contributing._commit(fork, "more.txt")
    up.writes.clear()

    assert main(["pr", "7"]) == 0
    out = capsys.readouterr().out
    assert "1 commit(s) since it was written" in out
    assert "feat: more.txt" in out
    assert up.writes == []

    shown = "```\n<!-- pacenotes:closes -->\n```\n"
    text = _file(fork, "body.md", f"{MARKED}Both.\n\n{shown}\nFixes #7\n")
    assert main(["pr", "7", "--body", text]) == 0
    assert "description: up to date" in capsys.readouterr().out
    assert up.pull["body"] == f"Both.\n\n{shown}\nFixes #7\n"


def test_new_takes_the_whole_text(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str]
) -> None:
    text = _file(fork, "brief.md", "Trips.\n")

    assert main(["new", "bug", "--title", "T", "--fill", f"brief={text}"]) == 1
    assert "--body FILE" in capsys.readouterr().err
    assert main(["new", "bug", "--title", "T"]) == 1
    assert "--body FILE" in capsys.readouterr().err
    assert up.writes == []


def test_no_template_of_pacenotes_is_given_for_a_pull_request(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["template", "pr"]) == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "--body FILE" in captured.err

    (fork / "PULL_REQUEST_TEMPLATE.md").write_text("## Why\n", encoding="utf-8")
    assert main(["template", "pr"]) == 0
    assert capsys.readouterr().out == "## Why\n"
    assert main(["template", "bug"]) == 0
    captured = capsys.readouterr()
    assert "pacenotes:section" in captured.out
    assert "`pacenotes new bug --body FILE`" in captured.err
    assert "upstream having no template of its own" in captured.err
    folder = fork / ".github/ISSUE_TEMPLATE"
    folder.mkdir(parents=True)
    assert main(["template", "bug"]) == 0
    assert "templates, in .github/ISSUE_TEMPLATE" in capsys.readouterr().err


def test_the_templates_upstream_inherits_are_its_own(
    fork: Path,
    up: World,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    given = (
        InheritedTemplate("bug.md", "What broke?\n"),
        InheritedTemplate("pull_request_template.md", "- [ ] Tested\n", True),
    )
    inherited = Inheritance("up/.github", given)
    monkeypatch.setattr(github.GitHub, "inherited", lambda self: inherited)

    assert main(["template", "pr"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "- [ ] Tested\n"
    assert "pull_request_template.md of up/.github" in captured.err
    assert main(["template", "bug"]) == 0
    assert "upstream inherits of up/.github: bug.md" in capsys.readouterr().err


# The criteria in the issue of an upstream that does not use pacenotes

THEIRS = "### What happened\r\n\r\nTrips are lost.  \r\n"
STARTED = "pacenotes: the notes"
FIRST = "When a trip ends, then it is listed."


def _criteria(root: Path, *lines: str) -> str:
    return _file(root, "ac.md", "".join(f"{line}\n" for line in lines))


def _without_block(text: str) -> str:
    start = text.index("<!-- pacenotes:criteria -->")
    end = "<!-- pacenotes:criteria-end -->\r\n"
    return text[:start] + text[text.index(end) + len(end) :]


def test_the_criteria_are_kept_in_an_issue_the_user_may_edit(
    fork: Path,
    up: World,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    up.labels(may=False)
    up.editable = True
    up.issue["body"] = THEIRS

    _refined(fork)
    _proposed(fork)
    _passed(fork, capsys)
    assert main(["ac", "7", "AC-1", "--proof", "seen"]) == 0

    text = up.issue["body"]
    assert _without_block(text) == f"{THEIRS}\r\n"
    assert text[len(THEIRS) :].splitlines() == [
        "",
        "<!-- pacenotes:criteria -->",
        "### Acceptance criteria",
        "",
        f"- [x] <!-- pacenotes:ac AC-1 --> **AC-1** {FIRST}",
        "  👁️ seen",
        "",
        "<!-- pacenotes:ac-sealed AC-1=" + acceptance.fingerprint(FIRST) + " -->",
        "",
        "<!-- pacenotes:criteria-end -->",
    ]
    note = (fork / ".pacenotes/store/issues/7.md").read_text(encoding="utf-8")
    assert FIRST not in note
    assert "pacenotes:section specs" not in text
    assert "--add-label" not in str(up.writes)
    assert up.pull["comments"] == []
    capsys.readouterr()
    assert main(["show", "7"]) == 0
    shown = capsys.readouterr().out
    assert "criteria: in upstream's issue" in shown
    assert "acceptance 1/1 verified" in shown
    assert "seal: the criteria match it" in shown
    assert "text changed" not in shown
    assert main(["pr", "7", "--ready"]) == 0

    _go(monkeypatch, _clone(fork))
    capsys.readouterr()
    assert main(["ac", "7"]) == 0
    assert "AC-1  verified" in capsys.readouterr().out


def test_an_issue_opened_with_its_criteria_has_them_read_back(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str]
) -> None:
    up.labels(may=False)
    up.editable = True
    text = "## Problem\n\nTrips.\n\n## Acceptance criteria\n\nSee below.\n\n## More\n"
    body = _file(fork, "new.md", text)
    given = f"acceptance={_criteria(fork, FIRST)}"

    new = ["new", "bug", "--title", "T", "--body", body]
    assert main([*new, "--fill", given]) == 0

    opened = up.issue["body"]
    block = opened[opened.index("<!-- pacenotes:criteria -->") :]
    assert opened.index("See below.") < opened.index(FIRST) < opened.index("## More")
    assert "#" not in block[: block.index("<!-- pacenotes:criteria-end -->")]
    assert not (fork / ".pacenotes/store/issues/7.md").read_text("utf-8").count(FIRST)
    capsys.readouterr()
    assert main(["ac", "7"]) == 0
    assert "AC-1  pending" in capsys.readouterr().out
    assert main(["section", "7", "--fill", f"brief={body}"]) == 1
    assert "pacenotes adopt 7" in capsys.readouterr().err
    assert main(["ac", "7", "AC-1", "--proof", "seen"]) == 0
    assert "- [x] <!-- pacenotes:ac AC-1" in up.issue["body"]
    assert main(["adopt", "7", "--apply"]) == 0
    assert "- [x] <!-- pacenotes:ac AC-1" in up.issue["body"]
    capsys.readouterr()
    assert main(["show", "7"]) == 0
    shown = capsys.readouterr().out
    assert "> See below." in shown
    assert f"> - [x] **AC-1** {FIRST}" not in shown
    assert "acceptance 1/1 verified" in shown


def test_new_titles_the_criteria_in_the_issue_s_language(fork: Path, up: World) -> None:
    up.labels(may=False)
    body = _file(fork, "new.md", "Les trajets sont perdus.\n")
    given = f"acceptance={_criteria(fork, 'Quand un trajet finit, alors il est là.')}"
    new = ["new", "bug", "--title", "T", "--lang", "fr", "--body", body]

    assert main([*new, "--fill", given]) == 0

    assert "\n## Critères d'acceptation\n" in up.issue["body"]
    assert main([*new, "--fill", given, "--fill", f"brief={body}"]) == 1


def test_a_maintainer_s_edit_is_never_overwritten(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Made between the reading of the issue and the writing of its criteria."""
    up.labels(may=False)
    up.editable = True
    _refined(fork)

    def reworded() -> None:
        up.issue["body"] = up.issue["body"].replace("Why.", "Why, and how.")

    up.meanwhile = reworded
    assert main(["ac", "7", "AC-1", "--proof", "seen"]) == 0
    assert up.issue["body"].startswith("Why, and how.\n")
    assert "- [x] <!-- pacenotes:ac AC-1" in up.issue["body"]

    def another() -> None:
        up.issue["body"] = up.issue["body"].replace("it is listed", "it is shown")

    up.meanwhile = another
    capsys.readouterr()
    assert main(["ac", "7", "AC-1", "--reset"]) == 1
    assert "changed in upstream's issue meanwhile" in capsys.readouterr().err
    assert "- [x] <!-- pacenotes:ac AC-1" in up.issue["body"]
    assert "it is shown" in up.issue["body"]
    assert main(["show", "7"]) == 0
    assert "changed since, AC-1 reworded" in capsys.readouterr().out


def test_criteria_removed_upstream_are_said_and_not_put_back(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str]
) -> None:
    up.labels(may=False)
    up.editable = True
    _refined(fork)
    up.issue["body"] = "Why."
    capsys.readouterr()

    assert main(["show", "7"]) == 0
    captured = capsys.readouterr()
    assert captured.err.count("no longer in upstream's issue") == 1
    assert "text changed" not in captured.out
    assert (
        main(["section", "7", "--fill", f"brief={_criteria(fork, 'In short.')}"]) == 0
    )
    assert up.issue["body"] == "Why."

    text = _criteria(fork, "When it ends, then it is there.")
    assert main(["section", "7", "--fill", f"acceptance={text}"]) == 0
    assert "**AC-1** When it ends, then it is there." in up.issue["body"]


def test_the_criteria_of_a_note_go_in_the_issue_once_the_user_may_edit_it(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str]
) -> None:
    up.labels(may=False)
    _refined(fork)
    capsys.readouterr()
    assert main(["show", "7"]) == 0
    assert "criteria: in the fork's note" in capsys.readouterr().out
    assert up.issue["body"] == "Why."

    up.editable = True
    assert main(["set", "7", "--size", "M"]) == 0
    assert up.issue["body"] == "Why."
    assert main(["ac", "7", "AC-1", "--proof", "seen"]) == 0

    assert "- [x] <!-- pacenotes:ac AC-1" in up.issue["body"]
    note = (fork / ".pacenotes/store/issues/7.md").read_text(encoding="utf-8")
    assert FIRST not in note


def test_the_note_s_criteria_do_not_replace_others_written_upstream(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str]
) -> None:
    up.labels(may=False)
    _refined(fork)
    others = criteria_there.put("Why.", "- [ ] Theirs", "Acceptance criteria")
    up.issue["body"] = others
    up.editable = True
    capsys.readouterr()

    assert main(["ac", "7", "AC-1", "--proof", "seen"]) == 0

    assert "kept in the fork's notes" in capsys.readouterr().err
    assert up.issue["body"] == others
    assert main(["ac", "7"]) == 0
    assert "AC-1  verified" in capsys.readouterr().out


def test_criteria_upstream_holds_are_settled_in_the_note_without_the_right_to_edit(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str]
) -> None:
    up.labels(may=False)
    up.editable = True
    _refined(fork)
    there = up.issue["body"]
    up.editable = False

    assert main(["ac", "7", "AC-1", "--proof", "seen"]) == 0

    assert up.issue["body"] == there
    capsys.readouterr()
    assert main(["ac", "7"]) == 0
    assert "AC-1  verified" in capsys.readouterr().out
    up.editable = True
    assert main(["ac", "7", "AC-1", "--proof", "seen again"]) == 0
    assert "seen again" in up.issue["body"]


@pytest.mark.parametrize(
    "gone", ["<!-- pacenotes:criteria-end -->", "<!-- pacenotes:criteria -->"]
)
def test_criteria_whose_anchors_were_broken_are_left_as_they_are(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str], gone: str
) -> None:
    up.labels(may=False)
    up.editable = True
    _refined(fork)
    broken = up.issue["body"].replace(gone, "")
    up.issue["body"] = broken
    capsys.readouterr()

    assert main(["show", "7"]) == 0
    assert "are not both there once" in capsys.readouterr().err
    text = _criteria(fork, "When it ends, then it is there.")
    assert main(["section", "7", "--fill", f"acceptance={text}"]) == 1

    assert up.issue["body"] == broken


def test_criteria_are_not_written_where_a_block_left_open_would_hide_them(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str]
) -> None:
    up.labels(may=False)
    up.editable = True
    up.issue["body"] = "Why.\n\n```\nlog\n"
    assert main(["set", "7", "--kind", "bug"]) == 0
    assert main(["adopt", "7", "--apply"]) == 0

    given = f"acceptance={_criteria(fork, FIRST)}"
    assert main(["section", "7", "--fill", given]) == 1

    assert "never closes a code block" in capsys.readouterr().err
    assert up.issue["body"] == "Why.\n\n```\nlog\n"


@pytest.mark.parametrize(
    ("text", "written"),
    [
        ("", "[## T]"),
        ("Why.", "Why.\n\n[## T]"),
        ("Why.\n", "Why.\n\n[## T]"),
        ("# A\n\n### B\nb\n", "# A\n\n### B\nb\n\n[# T]"),
        ("### B\nb\n", "### B\nb\n\n[### T]"),
        ("## T\n\nx\n\n## B\n", "## T\n\nx\n\n[]\n## B\n"),
        (
            "## ✅ Definition of Done:\n### a\nx\n",
            "## ✅ Definition of Done:\n### a\nx\n\n[]",
        ),
        ("## Critères d'acceptation\n# B\n", "## Critères d'acceptation\n\n[]\n# B\n"),
        ("```\n## T\n```\n", "```\n## T\n```\n\n[## T]"),
    ],
)
def test_where_the_criteria_go_in_a_text(text: str, written: str) -> None:
    def shown(content: str) -> str:
        before, _, rest = written.partition("[")
        heading, _, after = rest.partition("]")
        lines = ["<!-- pacenotes:criteria -->", *([heading, ""] if heading else [])]
        lines += [content, "", "<!-- pacenotes:criteria-end -->", ""]
        return before + "\n".join(lines) + after

    once = criteria_there.put(text, "- one", "T")

    assert once == shown("- one")
    assert criteria_there.put(once, "- two", "Other") == shown("- two")
    assert digest(once) == digest(text)
    crlf = criteria_there.put(text.replace("\n", "\r\n"), "- one", "T")
    if "\n" in text:
        assert crlf == shown("- one").replace("\n", "\r\n")


# An upstream that uses it


@pytest.mark.parametrize("by", ["configuration", "template"])
def test_upstream_s_own_pacenotes_is_followed(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str], by: str
) -> None:
    up.labels("type:bug", "status:refine", may=True)
    if by == "configuration":
        up.adopts_pacenotes()
    else:
        path = ".github/ISSUE_TEMPLATE/feature.md"
        tree = {"tree": [{"path": path, "type": "blob"}]}
        up.fake.on("api", f"repos/{UP}/git/trees/main?recursive=1", returns=tree)
        up.fake.on("api", "-H", returns=MARKED)
    text = _file(fork, "brief.md", "Trips are lost.\n")
    new = ["new", "bug", "--title", "T", "--size", "S", "--fill", f"brief={text}"]

    assert main(new) == 0

    assert "<!-- pacenotes:section brief -->" in up.issue["body"]
    labels = [w[w.index("--label") + 1] for w in up.writes if "--label" in w]
    assert labels == ["type:bug,status:refine"]
    up.issue["labels"] = [{"name": n} for n in ("type:bug", "status:refine")]
    assert main(["set", "7", "--status", "doing", "--size", "M"]) == 0
    assert up.issue["labels"] == [{"name": "type:bug"}]
    capsys.readouterr()
    assert main(["show", "7"]) == 0
    out = capsys.readouterr().out
    assert "bug · size:M · doing" in out
    assert "text changed" not in out

    assert main(["start", "feat-7-trips"]) == 0
    contributing._commit(fork, "trips.txt")
    assert main(["pr", "7", "--fill", f"brief={text}"]) == 0
    assert "<!-- pacenotes:section brief -->" in up.pull["body"]
    _passed(fork, capsys)
    assert "<!-- pacenotes:review -->" in up.pull["comments"][0]["body"]
    assert not (fork / ".pacenotes/store/pulls").exists()


@pytest.mark.parametrize("push", [False, True])
def test_the_text_goes_upstream_where_the_user_may_push(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str], push: bool
) -> None:
    up.adopts_pacenotes()
    up.labels(may=False)
    given = ["triage", "push"] if push else ["triage"]
    contributing._permissions(up.fake, *given)

    assert main(["set", "7", "--kind", "bug"]) == 0
    assert main(["adopt", "7", "--apply"]) == 0

    assert ("pacenotes:section" in up.issue["body"]) is push
    capsys.readouterr()
    assert main(["show", "7"]) == 0
    out = capsys.readouterr().out
    assert "> Why." in out
    assert "text changed" not in out


def test_a_text_kept_in_the_notes_stays_there(fork: Path, up: World) -> None:
    up.adopts_pacenotes()
    up.labels(may=False)
    _refined(fork)
    contributing._permissions(up.fake, "triage", "push")

    assert main(["check", "7", "--all", "--uncheck"]) == 0

    assert up.issue["body"] == "Why."


# Ready, not merged


def test_ready_passes_the_gates_of_a_merge(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str]
) -> None:
    up.labels(may=False)
    _refined(fork)
    _proposed(fork)
    capsys.readouterr()

    assert main(["pr", "7", "--ready"]) == 1
    err = capsys.readouterr().err
    assert "#7 is not reviewed clean: no pass" in err
    assert "--force" not in err
    _passed(fork, capsys)
    capsys.readouterr()
    assert main(["pr", "7", "--ready"]) == 1
    err = capsys.readouterr().err
    assert "AC-1" in err
    assert "--force" not in err
    assert up.pull["isDraft"]

    assert main(["ac", "7", "AC-1", "--proof", "seen"]) == 0
    capsys.readouterr()
    assert main(["pr", "7", "--ready"]) == 0
    assert "PR #9 marked ready, not merged" in capsys.readouterr().out
    assert not up.pull["isDraft"]
    assert up.writes[-1] == ["pr", "ready", "9"]
    assert main(["pr", "7", "--ready"]) == 0
    assert "PR #9 already ready" in capsys.readouterr().out


def test_ready_follows_the_fork_s_gates_where_upstream_has_none(
    fork: Path, up: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _proposed(fork)
    contributing._config(fork, "acceptance: false\nreview: {mode: none}\n")
    contributing._forget(monkeypatch)

    assert main(["pr", "7", "--ready"]) == 0

    assert not up.pull["isDraft"]


@pytest.mark.parametrize("case", ["merged", "other issue", "with a title"])
def test_ready_refuses_what_is_not_to_mark(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str], case: str
) -> None:
    _proposed(fork)
    more = ["--title", "T"] if case == "with a title" else []
    if case == "merged":
        up.pull["state"] = "MERGED"
    if case == "other issue":
        up.pull["body"] = "Closes #8"

    assert main(["pr", "7", "--ready", *more]) == 1

    told = {
        "merged": "is merged",
        "other issue": "does not close #7",
        "with a title": "only marks it ready",
    }
    assert told[case] in capsys.readouterr().err
    assert up.pull["isDraft"]


# Setting up


@pytest.mark.parametrize(
    "options",
    [
        [],
        ["--apply"],
        ["--apply", "--adopt", "--force"],
        ["--apply", "--map", "bug=type:bug"],
        ["--apply", "--org"],
        ["--apply", "--files"],
        ["--lang", "fr"],
        ["--only", "r"],
    ],
)
def test_setup_writes_nothing(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str], options: list[str]
) -> None:
    before = git.run(["for-each-ref"], fork), sorted(fork.rglob("*"))

    assert main(["setup", *options]) == 0

    out = capsys.readouterr().out
    assert f"contributes to {UP} from its fork {FORK}" in out
    assert "needs no setup" in out
    assert (git.run(["for-each-ref"], fork), sorted(fork.rglob("*"))) == before
    assert git.run(["status", "--porcelain"], fork) == ""
    assert up.fake.calls == []
    assert up.writes == []


@pytest.mark.parametrize("name", sorted(OF_ITS_OWNER))
def test_no_command_sets_upstream_up(fork: Path, up: World, name: str) -> None:
    with pytest.raises(HostError, match="its owner's to do"):
        getattr(hosts.find(None), name)


# The notes' branch


def _keep_from(origin: Path, why: str = "") -> None:
    """Origin refuses every push, or takes them again."""
    hook = origin / "hooks" / "pre-receive"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f"#!/bin/sh\necho '{why}' >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    if not why:
        hook.unlink()


def test_a_push_that_fails_is_said_and_the_next_one_takes_the_note(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str]
) -> None:
    up.labels(may=False)
    origin = fork.parent / "me/r"
    _keep_from(origin, "closed for the night")

    assert main(["set", "7", "--size", "S"]) == 0

    captured = capsys.readouterr()
    assert captured.out == "#7: +size:S\n"
    assert "not pushed to origin" in captured.err
    assert "closed for the night" in captured.err
    assert main(["show", "7"]) == 0
    assert "size:S" in capsys.readouterr().out

    _keep_from(origin)
    assert main(["set", "8", "--size", "M"]) == 0
    assert capsys.readouterr().err == ""
    told = ["issue 8: labels +size:M", "issue 7: labels +size:S", STARTED]
    assert _noted(fork) == told


def test_notes_started_out_of_reach_of_origin_are_merged_with_its_own(
    fork: Path,
    up: World,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    up.labels(may=False)
    other = _clone(fork)
    assert main(["set", "7", "--size", "S"]) == 0
    _go(monkeypatch, other)
    git.run(["remote", "set-url", "origin", str(other / "gone")], other)
    assert main(["set", "8", "--size", "M"]) == 0
    assert "cannot be read from origin" in capsys.readouterr().err

    git.run(["remote", "set-url", "origin", str(fork.parent / "me/r")], other)
    assert main(["set", "9", "--size", "L"]) == 0

    captured = capsys.readouterr()
    assert captured.err == ""
    folder = other / ".pacenotes/store/issues"
    assert sorted(path.name for path in folder.iterdir()) == ["7.md", "8.md", "9.md"]
    listed = ["ls-tree", "-r", "--name-only", "pacenotes"]
    there = git.run(listed, fork.parent / "me/r").splitlines()
    assert there == ["issues/7.md", "issues/8.md", "issues/9.md", store.MARK]


def _deleted(fork: Path) -> None:
    """The notes deleted on origin and here, but for their last fetch."""
    git.run(["update-ref", "-d", store.HERE], fork.parent / "me/r")
    if (fork / store.PLACE).exists():
        git.run(["worktree", "remove", "--force", str(fork / store.PLACE)], fork)
        git.run(["branch", "--quiet", "-D", store.BRANCH], fork)
    assert store.has(fork, store.TRACKED)


def test_notes_deleted_do_not_come_back(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str]
) -> None:
    up.labels(may=False)
    assert main(["set", "7", "--size", "S"]) == 0
    assert main(["fork", "set", "next.limit", "9"]) == 0
    _deleted(fork)
    capsys.readouterr()

    assert main(["show", "7"]) == 0
    assert "size:S" not in capsys.readouterr().out
    assert store.has(fork, store.TRACKED)

    assert main(["set", "8", "--size", "M"]) == 0

    assert "origin has no branch pacenotes any more" in capsys.readouterr().err
    assert _noted(fork) == ["issue 8: labels +size:M", STARTED]
    listed = ["ls-tree", "-r", "--name-only", store.BRANCH]
    there = git.run(listed, fork.parent / "me/r").splitlines()
    assert there == ["issues/8.md", store.MARK]


def _dropped(fork: Path) -> list[str]:
    """The commits set aside, each under a ref that names it."""
    listed = ["for-each-ref", "--format=%(objectname) %(refname)", store.DROPPED]
    found = [line.split() for line in git.run(listed, fork).splitlines()]
    assert all(ref == f"{store.DROPPED}/{sha[:7]}" for sha, ref in found)
    return [sha for sha, _ in found]


def _brought_back(err: str) -> None:
    """Runs the command the message gives."""
    command = err.split("bring its notes back with `")[1].split("`")[0]
    subprocess.run(shlex.split(command), check=True, capture_output=True)


def test_the_last_fetch_of_deleted_notes_is_set_aside_once(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """The first change pushes the notes, which are then on origin again."""
    notes.Notes.at(fork).change_issue(7, "body", _worded("First.\n"))
    _deleted(fork)
    last = git.resolve(store.TRACKED, fork)
    kept = notes.Notes.at(fork)

    kept.change_issue(8, "body", _worded("Mine.\n"))
    kept.change_issue(8, "body", _worded("Yours.\n"))

    assert capsys.readouterr().err.count("is set aside") == 1
    assert _dropped(fork) == [last]
    assert git.resolve(store.TRACKED, fork) == git.resolve(store.HERE, fork)


def test_the_notes_set_aside_are_brought_back_by_the_command_told(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str]
) -> None:
    up.labels(may=False)
    assert main(["set", "7", "--size", "S"]) == 0
    assert main(["fork", "set", "next.limit", "9"]) == 0
    _deleted(fork)
    last = git.resolve(store.TRACKED, fork)
    capsys.readouterr()
    assert main(["set", "8", "--size", "M"]) == 0
    err = capsys.readouterr().err
    assert f"{store.DROPPED}/{last[:7]}" in err

    _brought_back(err)

    kept = notes.Notes.at(fork).issues()
    assert {n: note.labels for n, note in kept.items()} == {
        7: ["size:S"],
        8: ["size:M"],
    }
    assert (fork / store.PLACE / notes.CONFIG).read_text() == "next:\n  limit: 9\n"
    assert main(["set", "9", "--size", "L"]) == 0
    assert git.is_ancestor(last, fork.parent / "me/r", store.HERE)


@pytest.mark.parametrize("case", ["refused", "same", "upstream", "commit"])
def test_a_change_not_written_leaves_the_last_fetch(
    fork: Path, up: World, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    notes.Notes.at(fork).change_issue(7, "body", _worded("First.\n"))
    _deleted(fork)
    last = git.resolve(store.TRACKED, fork)
    kept = notes.Notes.at(fork)

    def fails(*_: object, **__: object) -> None:
        raise HostError("no")

    if case == "same":
        kept.change_issue(8, "body", lambda note: None)
    else:
        if case == "commit":
            monkeypatch.setattr(store.Store, "_commit", fails)
        with pytest.raises(HostError, match="no"):
            kept.change_issue(
                *(8, "body", fails if case == "refused" else _worded("Mine.\n")),
                upstream=fails if case == "upstream" else None,
            )

    assert git.resolve(store.TRACKED, fork) == last
    assert _dropped(fork) == []


def test_another_machine_s_notes_not_merged_here_are_set_aside(
    fork: Path, up: World
) -> None:
    """Both sides changed a note, so origin's were never merged here."""
    here = notes.Notes.at(fork)
    here.change_issue(7, "body", _worded("First.\n"))
    other = _clone(fork)
    _keep_from(fork.parent / "me/r", "closed")
    here.change_issue(7, "body", _worded("Here.\n"))
    _keep_from(fork.parent / "me/r")
    notes.Notes.at(other).change_issue(7, "body", _worded("There.\n"))
    assert notes.Notes.at(fork).issue(7)
    theirs = git.resolve(store.TRACKED, fork)
    assert not git.is_ancestor(theirs, fork, store.HERE)
    git.run(["update-ref", "-d", store.HERE], fork.parent / "me/r")

    notes.Notes.at(fork).change_issue(8, "body", _worded("Mine.\n"))

    assert _dropped(fork) == [theirs]
    assert not git.is_ancestor(theirs, fork.parent / "me/r", store.HERE)


@pytest.mark.parametrize("tracks", [True, False])
@pytest.mark.parametrize("here", [True, False])
@pytest.mark.parametrize("at", [1, 2])
def test_two_commands_at_once_after_the_notes_were_deleted(
    fork: Path,
    up: World,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    at: int,
    here: bool,
    tracks: bool,
) -> None:
    """The other command runs whole once this one has seen that origin has no notes, or
    once their folder is made; a push moves the last fetch, or no refspec does."""
    notes.Notes.at(fork).change_issue(7, "body", _worded("First.\n"))
    if here:
        git.run(["update-ref", "-d", store.HERE], fork.parent / "me/r")
    else:
        _deleted(fork)
    last = git.resolve(store.TRACKED, fork)
    if not tracks:
        git.run(["config", "remote.origin.fetch", "+refs/heads/main:refs/x/main"], fork)
    mine, other = notes.Notes.at(fork), notes.Notes.at(fork)
    opened, seen = mine._open, 0

    def meanwhile(*, making: bool = False) -> bool:
        nonlocal seen
        there = opened(making=making)
        seen += 1
        if seen == at:
            other.change_issue(8, "body", _worded("Theirs.\n"))
        return there

    monkeypatch.setattr(mine, "_open", meanwhile)

    mine.change_issue(9, "body", _worded("Mine.\n"))

    assert seen == 2
    before = ["issue 7: body"] if here else []
    assert _noted(fork) == ["issue 9: body", "issue 8: body", *before, STARTED]
    assert _dropped(fork) == [last]
    assert "not pushed" not in capsys.readouterr().err


@pytest.mark.parametrize("answers", [True, False])
def test_origin_is_asked_again_before_the_last_fetch_is_set_aside(
    fork: Path,
    up: World,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    answers: bool,
) -> None:
    """Meanwhile another machine pushes new notes, or origin gets out of reach."""
    notes.Notes.at(fork).change_issue(7, "body", _worded("First.\n"))
    other = _clone(fork)
    git.run(["update-ref", "-d", f"refs/remotes/origin/{store.BRANCH}"], other)
    _deleted(fork)
    last = git.resolve(store.TRACKED, fork)
    commit = store.Store._commit
    mine = notes.Notes.at(fork)

    def then(self: store.Store, *given: Any) -> None:
        commit(self, *given)
        if self is not mine:
            return
        if answers:
            notes.Notes.at(other).change_issue(8, "body", _worded("Theirs.\n"))
        else:
            gone = str(fork.parent / "gone/r")
            git.run(["remote", "set-url", "origin", gone], fork)

    monkeypatch.setattr(store.Store, "_commit", then)

    mine.change_issue(9, "body", _worded("Mine.\n"))

    assert _dropped(fork) == []
    if answers:
        there = notes.Notes.at(fork).issues()
        assert sorted(there) == [8, 9]
        assert "issue 9: body" in _noted(fork)
    else:
        assert git.resolve(store.TRACKED, fork) == last
        assert "not pushed to origin" in capsys.readouterr().err


def test_the_last_fetch_is_set_aside_where_text_given_to_git_ends_in_crlf(
    fork: Path, up: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As on Windows, where Python writes each line end so to a program."""
    notes.Notes.at(fork).change_issue(7, "body", _worded("First.\n"))
    _deleted(fork)
    last = git.resolve(store.TRACKED, fork)
    ran = git.run

    def run(*args: Any, given: str = "", **more: Any) -> str:
        return ran(*args, given=given.replace("\n", "\r\n"), **more)

    monkeypatch.setattr(git, "run", run)

    notes.Notes.at(fork).change_issue(8, "body", _worded("Mine.\n"))

    assert _dropped(fork) == [last]
    assert _noted(fork) == ["issue 8: body", STARTED]


def test_a_branch_in_the_way_seen_after_the_commit_leaves_the_note_kept(
    fork: Path,
    up: World,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    notes.Notes.at(fork).change_issue(7, "body", _worded("First.\n"))
    _deleted(fork)
    last = git.resolve(store.TRACKED, fork)
    commit = store.Store._commit

    def then(*given: Any) -> None:
        commit(*given)
        taken = f"{store.HERE}/x"
        git.run(["update-ref", taken, "main"], fork.parent / "me/r")

    monkeypatch.setattr(store.Store, "_commit", then)

    notes.Notes.at(fork).change_issue(
        8, "body", _worded("Mine.\n"), upstream=lambda: None
    )

    err = capsys.readouterr().err
    assert "the notes are kept in" in err
    assert "leaves no room for pacenotes" in err
    assert git.resolve(store.TRACKED, fork) == last


def test_a_last_fetch_that_goes_away_meanwhile_does_not_keep_from_pushing(
    fork: Path,
    up: World,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """As a `git fetch --prune` run while origin is asked again."""
    notes.Notes.at(fork).change_issue(7, "body", _worded("First.\n"))
    _deleted(fork)
    last = git.resolve(store.TRACKED, fork)
    mine, asked = notes.Notes.at(fork), 0
    on_origin = mine._on_origin

    def then() -> str:
        nonlocal asked
        asked += 1
        tip = on_origin()
        if asked == 2:
            git.run(["update-ref", "-d", store.TRACKED], fork)
        return tip

    monkeypatch.setattr(mine, "_on_origin", then)

    mine.change_issue(8, "body", _worded("Mine.\n"))

    assert asked == 2
    assert _noted(fork) == ["issue 8: body", STARTED]
    assert _dropped(fork) == [last]
    assert "not pushed" not in capsys.readouterr().err


def test_a_last_fetch_that_holds_no_notes_is_set_aside_with_nothing_to_bring_back(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str]
) -> None:
    git.run(["update-ref", store.TRACKED, "main"], fork)
    last = git.resolve(store.TRACKED, fork)

    notes.Notes.at(fork).change_issue(8, "body", _worded("Mine.\n"))

    err = capsys.readouterr().err
    assert f"is set aside at {store.DROPPED}/{last[:7]}\n" in err
    assert _dropped(fork) == [last]
    assert _noted(fork) == ["issue 8: body", STARTED]


def test_notes_deleted_on_origin_alone_are_pushed_again(fork: Path, up: World) -> None:
    up.labels(may=False)
    assert main(["set", "7", "--size", "S"]) == 0
    git.run(["update-ref", "-d", store.HERE], fork.parent / "me/r")

    assert main(["set", "8", "--size", "M"]) == 0

    told = ["issue 8: labels +size:M", "issue 7: labels +size:S", STARTED]
    assert _noted(fork) == told


def test_notes_out_of_reach_go_on_from_those_last_fetched(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str]
) -> None:
    up.labels(may=False)
    assert main(["set", "7", "--size", "S"]) == 0
    _deleted(fork)
    git.run(["remote", "set-url", "origin", str(fork.parent / "gone/r")], fork)

    assert main(["set", "8", "--size", "M"]) == 0

    assert "cannot be read from origin" in capsys.readouterr().err
    folder = fork / store.PLACE / "issues"
    assert sorted(path.name for path in folder.iterdir()) == ["7.md", "8.md"]
    assert git.is_ancestor(store.TRACKED, fork, store.BRANCH)


@pytest.mark.parametrize("where", ["exclude", "global"])
@pytest.mark.parametrize("rule", ["issues/", "pulls/", "*.md"])
def test_a_note_is_kept_whatever_git_ignores(
    fork: Path, up: World, monkeypatch: pytest.MonkeyPatch, rule: str, where: str
) -> None:
    files_repo.ignoring(fork, rule, where, monkeypatch)
    kept = notes.Notes.at(fork)

    kept.change_issue(7, "body", _worded("Mine.\n"))
    kept.change_pull(9, "review", lambda note: setattr(note, "review", "Clean.\n"))

    told = ["change request 9: review", "issue 7: body", STARTED]
    assert _noted(fork) == told


def test_a_note_pushed_from_elsewhere_during_a_change_is_merged(
    fork: Path, up: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Origin moves once this clone has read it, before it pushes."""
    up.labels(may=False)
    assert main(["set", "7", "--size", "S"]) == 0
    other = _clone(fork)
    commit = store.Store._commit
    raced: list[bool] = []

    def racing(self: store.Store, *args: Any) -> None:
        commit(self, *args)
        if not raced:
            raced.append(True)
            elsewhere = notes.Notes.at(other)
            elsewhere.change_issue(9, "body", _worded("Elsewhere.\n"))

    monkeypatch.setattr(store.Store, "_commit", racing)

    assert main(["set", "8", "--size", "M"]) == 0

    folder = fork / ".pacenotes/store/issues"
    assert sorted(path.name for path in folder.iterdir()) == ["7.md", "8.md", "9.md"]
    assert _noted(fork)[0] == "notes merged"


def _worded(text: str) -> Callable[[notes.IssueNote], None]:
    def change(note: notes.IssueNote) -> None:
        note.body = text

    return change


def test_the_same_note_changed_on_two_machines_is_refused(
    fork: Path,
    up: World,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    up.labels(may=False)
    assert main(["set", "7", "--size", "S"]) == 0
    other = _clone(fork)
    origin = fork.parent / "me/r"
    _keep_from(origin, "closed")
    assert main(["set", "7", "--size", "M"]) == 0
    _keep_from(origin)
    _go(monkeypatch, other)
    assert main(["set", "7", "--size", "L"]) == 0
    _go(monkeypatch, fork)
    capsys.readouterr()

    assert main(["set", "7", "--size", "XS"]) == 1

    err = capsys.readouterr().err
    assert "issues/7.md of the notes changed on another machine too" in err
    assert main(["show", "7"]) == 0
    captured = capsys.readouterr()
    assert "size:M" in captured.out
    assert "neither is overwritten" in captured.err
    assert "size:L" in git.run(["show", "pacenotes:issues/7.md"], origin)

    assert main(["set", "8", "--size", "S"]) == 0
    assert "not pushed to origin" in capsys.readouterr().err

    folder = fork / ".pacenotes/store"
    merge = ["merge", "--quiet", "-X", "theirs", "origin/pacenotes"]
    git.run(["fetch", "--quiet", "origin"], fork)
    git.run(merge, folder)
    assert main(["set", "7", "--size", "XS"]) == 0
    assert capsys.readouterr().err == ""
    assert "size:XS" in git.run(["show", "pacenotes:issues/7.md"], origin)


def test_the_notes_are_one_for_every_worktree(
    fork: Path, up: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    up.labels(may=False)
    tree = fork.parent / "tree"
    git.run(["worktree", "add", "--quiet", str(tree)], fork)
    _go(monkeypatch, tree)

    assert main(["set", "7", "--size", "S"]) == 0

    assert (fork / ".pacenotes/store/issues/7.md").is_file()
    assert not (tree / ".pacenotes").exists()
    exclude = (fork / ".git/info/exclude").read_text(encoding="utf-8")
    assert exclude.splitlines().count(store.IGNORED) == 1
    assert git.run(["status", "--porcelain"], fork) == ""


def test_reading_an_issue_without_a_note_starts_none(fork: Path, up: World) -> None:
    assert main(["show", "7"]) == 0
    assert main(["set", "7", "--status", "none"]) == 0

    assert not (fork / ".pacenotes").exists()
    assert "refs/heads/pacenotes" not in git.run(["for-each-ref"], fork)


def test_a_folder_in_the_place_of_the_notes_is_left_as_it_is(
    fork: Path, up: World, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = fork / ".pacenotes/store"
    folder.mkdir(parents=True)
    (folder / "mine.txt").write_text("Mine.\n", encoding="utf-8")

    assert main(["set", "7", "--size", "S"]) == 1

    assert "is not the worktree of pacenotes" in capsys.readouterr().err
    assert [path.name for path in folder.iterdir()] == ["mine.txt"]


def test_the_notes_folder_removed_is_made_again(fork: Path, up: World) -> None:
    up.labels(may=False)
    assert main(["set", "7", "--size", "S"]) == 0
    folder = fork / ".pacenotes/store"
    subprocess.run(["rm", "-r", str(folder)], check=True)

    assert main(["show", "7"]) == 0

    assert (folder / "issues/7.md").is_file()


@pytest.mark.parametrize(
    ("front", "told"),
    [
        ("number: 8", "says number 8"),
        ("number: 7\nlabels: [1]", "needs a list as `labels`"),
        ("number: 7\nwaits_on: 3", "needs a list as `waits_on`"),
    ],
)
def test_a_note_that_cannot_be_read_is_said(
    fork: Path,
    up: World,
    capsys: pytest.CaptureFixture[str],
    front: str,
    told: str,
) -> None:
    up.labels(may=False)
    assert main(["set", "7", "--size", "S"]) == 0
    path = fork / ".pacenotes/store/issues/7.md"
    path.write_text(f"---\n{front}\n---\n", encoding="utf-8")

    assert main(["show", "7"]) == 1

    assert told in capsys.readouterr().err


def _conflicting(
    fork: Path, monkeypatch: pytest.MonkeyPatch, folder: str, change: Callable[[], None]
) -> Path:
    """The note of issue 7, or of pull request 9, changed here and on another machine,
    this clone's not pushed. Returns the other clone."""
    other = _clone(fork)
    origin = fork.parent / "me/r"
    _keep_from(origin, "closed")
    change()
    _keep_from(origin)
    there = notes.Notes.at(other)
    if folder == store.ISSUES:
        there.change_issue(7, "size", lambda note: setattr(note, "labels", ["size:XL"]))
    else:
        there.change_pull(9, "review", lambda note: setattr(note, "review", "Theirs."))
    contributing._forget(monkeypatch)
    return other


def _merging(fork: Path) -> Path:
    """The user merges origin's notes, and the merge conflicts."""
    folder = fork / ".pacenotes/store"
    git.run(["fetch", "--quiet", "origin"], fork)
    with pytest.raises(git.GitError):
        git.run(["merge", "--quiet", "origin/pacenotes"], folder)
    return folder / "issues/7.md"


@pytest.mark.parametrize("fails", [False, True])
def test_a_merge_under_way_in_the_notes_is_left_alone(
    fork: Path,
    up: World,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fails: bool,
) -> None:
    up.labels(may=False)
    assert main(["set", "7", "--size", "S"]) == 0
    assert main(["set", "8", "--size", "S"]) == 0
    run = git.run

    def before_2_44(args: Sequence[str], *more: Any, **named: Any) -> str:
        if args[0] == "show-ref" and not args[-1].startswith("refs/"):
            raise git.GitError(f"{args[-1]} is not a valid ref")
        return run(args, *more, **named)

    monkeypatch.setattr(git, "run", before_2_44)
    other = _conflicting(
        fork, monkeypatch, store.ISSUES, lambda: _done("set", "7", "--size", "M")
    )
    path = _merging(fork)
    assert "<<<<" in path.read_text(encoding="utf-8")
    path.write_text("Resolved by hand, not committed.\n", encoding="utf-8")
    notes.Notes.at(other).change_issue(8, "body", _worded("Again.\n"))
    if fails:

        def cut(*args: Any, **more: Any) -> None:
            raise git.GitError("network down")

        monkeypatch.setattr(git, "fetch", cut)
    listed = [{**issue(n), "state": "OPEN", "url": HOME} for n in (7, 8)]
    up.fake.on("issue", "list", returns=listed)
    up.fake.on("repo", "view", returns={"url": HOME})
    capsys.readouterr()

    assert main(["show", "7"]) == 0
    captured = capsys.readouterr()
    assert "size:M" in captured.out
    assert "a merge is under way" in captured.err
    assert main(["next"]) == 0
    assert main(["set", "8", "--size", "L"]) == 1
    assert "a merge is under way" in capsys.readouterr().err

    assert path.read_text(encoding="utf-8") == "Resolved by hand, not committed.\n"
    git.run(["rev-parse", "--verify", "MERGE_HEAD"], path.parent)


@pytest.mark.parametrize("fails", [False, True])
def test_a_merge_begun_while_the_notes_are_fetched_is_left_alone(
    fork: Path,
    up: World,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fails: bool,
) -> None:
    up.labels(may=False)
    assert main(["set", "7", "--size", "S"]) == 0
    other = _clone(fork)
    theirs = notes.Notes.at(other)
    theirs.change_issue(8, "body", _worded("Theirs.\n"))
    folder = fork / ".pacenotes/store"
    path = folder / "issues/7.md"
    fetch = git.fetch

    def meanwhile(*args: Any, **more: Any) -> None:
        fetch(*args, **more)
        git.run(["merge", "--no-ff", "--no-commit", store.TRACKED], folder)
        path.write_text("Resolved by hand.\n", encoding="utf-8")
        if fails:
            raise git.GitError("network down")

    monkeypatch.setattr(git, "fetch", meanwhile)
    capsys.readouterr()

    assert main(["show", "7"]) == 0

    assert "size:S" in capsys.readouterr().out
    assert path.read_text(encoding="utf-8") == "Resolved by hand.\n"
    assert store.marked(folder, "MERGE_HEAD")


def test_a_merge_of_the_notes_that_fails_is_given_up(
    fork: Path,
    up: World,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    up.labels(may=False)
    other = _clone(fork)
    assert main(["set", "7", "--size", "S"]) == 0
    theirs = notes.Notes.at(other)
    theirs.change_issue(8, "body", _worded("Theirs.\n"))
    origin = fork.parent / "me/r"
    _keep_from(origin, "closed")
    folder = fork / ".pacenotes/store"
    path = folder / "issues/7.md"
    text = path.read_text(encoding="utf-8").replace("size:S", "size:M")
    path.write_text(text, encoding="utf-8")
    git.run(["commit", "--quiet", "-am", "here"], folder)
    git.run(["config", "commit.gpgsign", "true"], fork)
    git.run(["config", "gpg.program", "false"], fork)
    contributing._forget(monkeypatch)
    capsys.readouterr()

    assert main(["show", "7"]) == 0

    captured = capsys.readouterr()
    assert "size:M" in captured.out
    assert "origin's cannot be taken" in captured.err
    assert not store.marked(folder, "MERGE_HEAD")
    assert git.run(["status", "--porcelain"], folder) == ""


def _done(*args: str) -> None:
    assert main(list(args)) == 0


def test_a_fetch_that_fails_leaves_the_notes_as_they_are(
    fork: Path,
    up: World,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    up.labels(may=False)
    assert main(["set", "7", "--size", "S"]) == 0
    notes.Notes.at(_clone(fork)).change_issue(8, "body", _worded("Theirs.\n"))

    def cut(*args: Any, **more: Any) -> None:
        raise git.GitError("network down")

    monkeypatch.setattr(git, "fetch", cut)
    capsys.readouterr()

    assert main(["show", "7"]) == 0

    captured = capsys.readouterr()
    assert "size:S" in captured.out
    assert "origin's cannot be taken: network down" in captured.err


@pytest.mark.parametrize("noted", [False, True])
def test_the_notes_are_read_where_git_s_folder_cannot_be_written(
    fork: Path,
    up: World,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    noted: bool,
) -> None:
    up.labels(may=False)
    if noted:
        assert main(["set", "7", "--size", "S"]) == 0
    lock = fork / ".git" / store.LOCK
    lock.unlink(missing_ok=True)
    (fork / ".git").chmod(0o555)
    capsys.readouterr()
    try:
        assert main(["show", "7"]) == 0
        captured = capsys.readouterr()
        assert main(["set", "7", "--size", "M"]) == 1
        refused = capsys.readouterr().err
    finally:
        (fork / ".git").chmod(0o755)

    assert ("size:S" in captured.out) is noted
    assert "not brought up to date: the notes cannot be locked" in captured.err
    assert "the notes cannot be locked" in refused


def test_a_description_whose_note_is_refused_is_not_published(
    fork: Path,
    up: World,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _proposed(fork)

    def reviewed() -> None:
        ours = notes.Notes.at(fork)
        ours.change_pull(9, "review", lambda note: setattr(note, "review", "Ours."))

    _conflicting(fork, monkeypatch, notes.PULLS, reviewed)
    contributing._commit(fork, "more.txt")
    up.writes.clear()

    text = _file(fork, "body.md", "Changed.\n")
    assert main(["pr", "7", "--body", text]) == 1

    assert "pulls/9.md of the notes changed on another machine" in (
        capsys.readouterr().err
    )
    assert up.writes == []


# Over what upstream says


class _There:
    """Upstream, answering what a test gives it."""

    lacks: frozenset[str] = frozenset()

    def __init__(self, *found: Issue, uses: bool = True) -> None:
        self.found = {item.number: item for item in found}
        self.uses = uses
        self.done: list[tuple[Any, ...]] = []

    def issue(self, number: int, *, comments: bool = False) -> Issue:
        return self.found[number]

    def issues(self, **asked: Any) -> list[Issue]:
        raise IncompleteRead("page 2", list(self.found.values()))

    def may_label(self) -> bool:
        return True

    def labels(self) -> list[Any]:
        return [label for label in LABELS if label.name != "size:M"]

    def inherited_labels(self) -> list[Any]:
        return []

    def label(self, number: int, **changed: Any) -> None:
        self.done.append(("label", number, changed))

    def wait_on(self, number: int, **changed: Any) -> None:
        self.done.append(("wait_on", number, changed))


def _over(there: _There, root: Path) -> Upstream:
    host = Upstream(cast("Host", there), root)
    host.__dict__["_uses_pacenotes"] = there.uses
    return host


def _of(number: int, *labels: str, **more: Any) -> Issue:
    found = github.issue_of(contributing._item(*labels, state="OPEN"))
    return replace(found, number=number, **more)


def test_a_label_upstream_takes_is_no_longer_the_note_s(fork: Path) -> None:
    there = _There(_of(7, "size:S", "status:ready", "area"))
    host = _over(there, fork)

    host.label(7, add=["size:M"], remove=["size:S"])
    assert there.done == [("label", 7, {"add": [], "remove": ["size:S"]})]
    there.found[7] = _of(7, "status:ready", "area")
    assert host.issue(7).labels == ("size:M", "status:ready", "area")

    host.label(7, add=["size:L"], remove=["size:M"])
    there.found[7] = _of(7, "size:L", "status:ready", "area")
    assert host.issue(7).labels == ("size:L", "status:ready", "area")


def test_what_the_note_hides_of_upstream_s_comes_back(fork: Path) -> None:
    waits = {"waits_on": ("#3",), "blockers": (3,)}
    there = _There(_of(7, "type:bug", **waits), _of(3), _of(4), uses=False)
    host = _over(there, fork)

    host.label(7, remove=["type:bug"])
    host.wait_on(7, add=[4], remove=[3])
    assert host.issue(7).labels == ()
    assert host.issue(7).waits_on == ("#4",)
    assert host.issue(7).blockers == (4,)
    there.found[4] = _of(4, state="closed")
    assert _over(there, fork).issue(7).waits_on == ()

    host.label(7, add=["type:bug"])
    host.wait_on(7, add=[3], remove=[4])
    assert host.issue(7).labels == ("type:bug",)
    assert host.issue(7).waits_on == ("#3",)
    assert there.done == []
    with pytest.raises(HostError, match="cannot wait on itself"):
        host.wait_on(7, add=[7])


def test_a_label_the_note_took_the_place_of_leaves_with_it(fork: Path) -> None:
    """Upstream gives the issue a label of a group the note already has one of."""
    there = _There(_of(7))
    host = _over(there, fork)
    host.label(7, add=["size:M"])
    there.found[7] = _of(7, "size:S", "area")
    host = _over(there, fork)
    assert host.issue(7).labels == ("size:M", "area")

    host.label(7, add=["size:L"], remove=["size:M"])

    assert there.done == [("label", 7, {"add": ["size:L"], "remove": ["size:S"]})]


@pytest.mark.parametrize("uses", [False, True])
def test_a_status_removed_does_not_give_back_upstream_s(fork: Path, uses: bool) -> None:
    there = _There(_of(7), uses=False)
    _over(there, fork).label(7, add=["status:doing"])
    there.found[7] = _of(7, "status:ready", "size:S")
    there.uses = uses
    host = _over(there, fork)

    host.label(7, remove=["status:doing"])

    gone = {"add": [], "remove": ["status:ready"]}
    assert there.done == ([("label", 7, gone)] if uses else [])
    there.found[7] = _of(7, *(["status:ready"] if not uses else []), "size:S")
    assert host.issue(7).labels == ("size:S",)


def test_two_labels_shown_of_a_group_are_not_both_removed(fork: Path) -> None:
    there = _There(_of(7, "size:S", "size:L"))

    _over(there, fork).label(7, remove=["size:L"])

    assert there.done == [("label", 7, {"add": [], "remove": ["size:L"]})]


def test_a_label_of_a_group_further_up_is_upstream_s(fork: Path) -> None:
    there = _There(_of(7, "size:S"))
    above = [label for label in LABELS if label.name == "size:M"]
    there.inherited_labels = lambda: above  # type: ignore[method-assign]

    _over(there, fork).label(7, add=["size:M"], remove=["size:S"])

    given = {"add": ["size:M"], "remove": ["size:S"]}
    assert there.done == [("label", 7, given)]


@pytest.mark.parametrize(
    ("name", "uses", "said"),
    [
        ("regresion", False, True),
        ("regresion", True, True),
        ("size:M", True, True),
        ("size:M", False, False),
    ],
)
def test_a_label_upstream_could_have_had_is_said_to_be_in_the_notes(
    fork: Path, capsys: pytest.CaptureFixture[str], name: str, uses: bool, said: bool
) -> None:
    _over(_There(_of(7), uses=uses), fork).label(7, add=[name])

    err = capsys.readouterr().err
    assert ("#7: kept in the fork's notes, not upstream" in err) is said


def test_an_issue_waited_on_that_cannot_be_read_counts_as_open(
    fork: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    class Gone(_There):
        def issue(self, number: int, *, comments: bool = False) -> Issue:
            if number not in self.found:
                raise HostError("HTTP 410")
            return self.found[number]

    there = Gone(_of(7), _of(3), uses=False)
    _over(there, fork).wait_on(7, add=[3])
    del there.found[3]
    host = _over(there, fork)

    assert host.issue(7).waits_on == ("#3",)
    assert "#3, waited on, is counted open" in capsys.readouterr().err
    host.wait_on(7, remove=[3])
    assert host.issue(7).waits_on == ()


def test_links_go_upstream_where_it_takes_them(fork: Path) -> None:
    there = _There(_of(7), _of(3))
    host = _over(there, fork)

    host.wait_on(7, add=[3])

    assert there.done == [("wait_on", 7, {"add": [3], "remove": []})]
    assert not (fork / ".pacenotes").exists()


def test_issues_read_in_part_have_their_notes(fork: Path) -> None:
    there = _There(_of(7), uses=False)
    host = _over(there, fork)
    host.label(7, add=["size:S"])

    with pytest.raises(IncompleteRead) as read:
        host.issues(limit=None)

    assert [item.labels for item in read.value.issues] == [("size:S",)]


@pytest.mark.parametrize(
    ("text", "left"),
    [
        ("a\n<!-- pacenotes:closes -->\nb\n", "a\nb\n"),
        ("a <!-- pacenotes:ac AC-1 --> b", "a  b"),
        ("<!-- a hint -->\n`<!-- pacenotes:x -->`", None),
        ("<!-- pacenotes:x --><!-- pacenotes:y -->\nb", "\nb"),
    ],
)
def test_only_pacenotes_comments_are_taken_out(text: str, left: str | None) -> None:
    assert without_anchors(text) == (text if left is None else left)


def test_a_digest_leaves_out_the_blanks_a_host_trims() -> None:
    assert digest("a  \r\nb\n\n") == digest("a\nb")
    assert digest("a\nb") != digest("a\nc")


def test_who_may_edit_an_issue_is_asked_of_gitlab(fake_glab: FakeGlab) -> None:
    host = gitlab.GitLab(UP, "gitlab.com", FORK)
    fake_glab.on("GET", "projects/up%2Fr", returns={"path_with_namespace": UP})
    issue = {"description": "a\r\nb", "userPermissions": {"updateIssue": True}}
    fake_glab.on("POST", "graphql", returns={"data": {"project": {"issue": issue}}})

    assert host.editable_body(7) == ("a\r\nb", True)
    assert fake_glab.calls[-1][2]["variables"] == {"path": UP, "iid": "7"}
    issue["userPermissions"] = {"updateIssue": False}
    assert host.editable_body(7) == ("a\r\nb", False)
    fake_glab.on("POST", "graphql", returns={"data": {"project": None}})
    with pytest.raises(HostError, match="cannot be read"):
        host.editable_body(7)


def test_pushing_on_gitlab_takes_a_developer(fake_glab: FakeGlab) -> None:
    host = gitlab.GitLab(UP, "gitlab.com", FORK)
    given = {"project_access": {"access_level": 20}, "group_access": None}
    fake_glab.on("GET", "projects/up%2Fr", returns={"id": 1, "permissions": given})
    fake_glab.on("GET", "user", returns={"id": 5})
    fake_glab.on("GET", "projects/1/members/all/5", returns={"access_level": 20})

    assert host.may_label()
    assert not host.may_push()
    fake_glab.on("GET", "projects/1/members/all/5", returns={"access_level": 30})
    assert host.may_push()
