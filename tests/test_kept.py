"""An issue of upstream kept on the fork: marked, built, reviewed, proved and made
ready on its local change request, nothing shown upstream until it is published."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from pacenotes import gh, git, glab, hosts, notes
from pacenotes.cli import main

from . import test_contribution as contributing
from .conftest import FakeGh
from .test_gitlab_flow import BASE, URL, GitLabServer
from .test_notes import HOME, World, _file, _noted, _passed, _read

pytestmark = [pytest.mark.spawns, pytest.mark.real_host]
UP, FORK = contributing.UP, contributing.FORK
MINE = f"https://github.com/{FORK}"
BRANCH = "feat-7-trips"
fork = contributing.fork
Capsys = pytest.CaptureFixture[str]


@dataclass
class Both(World):
    """Upstream as `World` has it, and the pull requests of the fork's repository, by
    their number, with what was written there."""

    mine: dict[int, dict[str, Any]] = field(default_factory=dict)
    here: list[list[str]] = field(default_factory=list)
    opens: bool = True
    closes: bool = True

    def run(
        self, args: Sequence[str], repo: str | None = None, accept: Any = ()
    ) -> str:
        given = list(args)
        if args[0] == "api" and args[1].startswith(f"repos/{FORK}/issues/comments/"):
            self.here.append(given)
            number = int(args[1].rsplit("/", 1)[1])
            text = next(_read(a[6:]) for a in given if a.startswith("body=@"))
            self.mine[number]["comments"][0]["body"] = text
            return ""
        if args[0] == "repo" and FORK in args:
            return json.dumps({"url": MINE})
        if repo != FORK or args[0] != "pr":
            if args[:2] == ["api", f"repos/{UP}/pulls"] and not self.opens:
                raise gh.GhError("HTTP 500")
            return super().run(args, repo, accept)
        act = args[1]
        if act == "list":
            opened = [p for p in self.mine.values() if p["state"] == "OPEN"]
            named = given[given.index("--head") + 1] if "--head" in given else ""
            return json.dumps([p for p in opened if named in ("", p["headRefName"])])
        if act == "view":
            return json.dumps({**self.mine[int(args[2])], "headRefOid": self.head()})
        if act == "checks":
            return self.fake.run(args, repo, accept)
        self.here.append(given)
        text = ""
        if "--body-file" in given:
            text = _read(given[given.index("--body-file") + 1])
        if act == "create":
            return self._opened(given, text)
        pull = self.mine[int(args[2])]
        if act == "edit" and "--body-file" in given:
            pull["body"] = text
        elif act == "ready":
            pull["isDraft"] = False
        elif act == "close":
            if not self.closes:
                raise gh.GhError("HTTP 502")
            pull["state"] = "CLOSED"
        elif act == "comment":
            url = f"{pull['url']}#issuecomment-{args[2]}"
            pull["comments"] = [{"body": text, "url": url, "viewerDidAuthor": True}]
            return f"{url}\n"
        return ""

    def _opened(self, given: list[str], text: str) -> str:
        number = len(self.mine) + 3
        self.mine[number] = {
            "number": number,
            "url": f"{MINE}/pull/{number}",
            "state": "OPEN",
            "isDraft": True,
            "baseRefName": given[given.index("--base") + 1],
            "headRefName": given[given.index("--head") + 1],
            "title": given[given.index("--title") + 1],
            "body": text,
            "comments": [],
        }
        return f"{MINE}/pull/{number}\n"


@pytest.fixture
def both(fork: Path, fake_gh: FakeGh, monkeypatch: pytest.MonkeyPatch) -> Both:
    """Upstream uses pacenotes, and lets the user label, edit and push."""
    world = Both(fake_gh, contributing._item(state="OPEN", comments=[]))
    world.head = lambda: git.head(fork)
    monkeypatch.setattr(gh, "run", world.run)
    monkeypatch.setattr(gh, "has_commit", lambda sha, repo: repo == FORK)
    monkeypatch.setattr(hosts, "matches_remote", lambda repo, address: True)
    contributing._permissions(fake_gh, "triage", "push")
    names = ("bug", "status:refine", "status:ready", "status:doing", "size:S")
    fake_gh.on("label", "list", returns=[{"name": name} for name in names])
    world.editable = True
    world.adopts_pacenotes()
    return world


def _plain(both: Both) -> None:
    """Upstream without pacenotes."""
    del both.fake.answers["api", f"repos/{UP}/contents/.pacenotes/config.yaml?ref=main"]


def _started(root: Path) -> None:
    assert main(["start", BRANCH]) == 0
    contributing._commit(root, "trips.txt")


def _opened(root: Path, *args: str) -> None:
    """Issue 7 marked, its branch and its local pull request."""
    assert main(["set", "7", "--local"]) == 0
    _started(root)
    assert main(["pr", "7", *(args or _brief(root))]) == 0


def _brief(root: Path) -> tuple[str, str]:
    return "--fill", f"brief={_file(root, 'brief.md', 'What it does.')}"


def _refined(root: Path) -> None:
    assert main(["set", "7", "--kind", "bug", "--size", "S"]) == 0
    assert main(["adopt", "7", "--lang", "en", "--apply"]) == 0
    text = _file(root, "ac.md", "When a trip ends, then it is listed.\n")
    assert main(["section", "7", "--fill", f"acceptance={text}"]) == 0
    assert main(["check", "7", "--all", "--ready"]) == 0


def _told(capsys: Capsys, *args: str, code: int = 0) -> str:
    capsys.readouterr()
    got = main([*args])
    captured = capsys.readouterr()
    assert got == code, captured.out + captured.err
    return captured.out + captured.err


# The mark


def test_the_mark_is_in_the_note_alone(fork: Path, both: Both, capsys: Capsys) -> None:
    told = _told(capsys, "set", "7", "--local")

    assert "#7: kept on the fork" in told
    assert both.writes == both.here == []
    note = notes.Notes.at(fork).issue(7)
    assert note is not None
    assert (note.local, note.request) == ("kept", 0)
    shown = _told(capsys, "show", "7")
    assert "kept on the fork: not opened yet, nothing is shown upstream" in shown
    assert "upstream's text changed" not in shown
    assert json.loads(_told(capsys, "show", "7", "--json"))["local"] == "not opened yet"
    before = _noted(fork)
    _told(capsys, "set", "7", "--local")
    assert _noted(fork) == before


def test_the_mark_is_told_with_the_labels(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    told = _told(capsys, "set", "7", "--local", "--status", "doing")

    assert "kept on the fork" in told
    assert "+status:doing" in told
    assert main(["set", "7", "--no-local"]) == 0
    told = _told(capsys, "set", "7", "--local", "--status", "ready", code=1)
    assert "is not ready" in told
    assert "done on #7: kept on the fork" in told


@pytest.mark.parametrize("case", ["no fork", "takes none", "shown already"])
def test_an_issue_that_cannot_be_kept_is_refused(
    fork: Path, both: Both, capsys: Capsys, case: str
) -> None:
    if case == "no fork":
        git.run(["remote", "remove", "upstream"], fork)
        why = "not in contribution mode"
    elif case == "takes none":
        turned_off = {"full_name": FORK, "has_pull_requests": False}
        both.fake.on("api", f"repos/{FORK}", returns=turned_off)
        why = "takes no pull request"
    else:
        both.pull = contributing._pull(9, FORK, body="Closes #7", comments=[])
        linked = [{"number": 9, "url": f"{HOME}/pull/9"}]
        both.issue["closedByPullRequestsReferences"] = linked
        why = "shown upstream already, by your open pull request #9"

    assert why in _told(capsys, "set", "7", "--local", "--status", "doing", code=1)

    assert both.writes == both.here == []
    assert "pacenotes" not in git.run(["branch", "--list", "pacenotes"], fork)


def test_someone_else_s_pull_request_does_not_hold_the_mark(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    both.pull = contributing._pull(9, "you/r", body="Closes #7", comments=[])
    linked = [{"number": 9, "url": f"{HOME}/pull/9"}]
    both.issue["closedByPullRequestsReferences"] = linked

    _opened(fork)

    assert BRANCH in _told(capsys, "branch", "7")
    assert "local-3" in _told(capsys, "show", "7")


@pytest.mark.parametrize("uses", [True, False])
def test_what_a_marked_issue_says_stays_on_the_fork(
    fork: Path, both: Both, capsys: Capsys, uses: bool
) -> None:
    if not uses:
        _plain(both)
    assert main(["set", "7", "--local"]) == 0

    _refined(fork)
    told = _told(capsys, "set", "7", "--status", "doing", "--blocked-by", "8")
    assert main(["ac", "7", "AC-1", "--proof", "seen"]) == 0

    assert both.writes == []
    assert "not upstream, which lacks them" not in told
    shown = _told(capsys, "show", "7")
    assert "bug" in shown
    assert "doing" in shown
    assert "waits on #8" in shown
    assert "AC-1 [verified] When a trip ends" in shown
    assert "criteria: in the fork's note" in shown


def test_criteria_upstream_holds_are_proved_on_the_fork(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    _plain(both)
    _refined(fork)
    there = both.issue["body"]
    assert "When a trip ends" in there
    assert main(["set", "7", "--local"]) == 0

    assert main(["ac", "7", "AC-1", "--proof", "seen"]) == 0

    assert both.issue["body"] == there
    assert "AC-1 [verified]" in _told(capsys, "show", "7")
    assert main(["set", "7", "--no-local"]) == 0
    assert "AC-1 [verified]" in _told(capsys, "show", "7")
    assert both.issue["body"] == there
    assert main(["ac", "7", "AC-1", "--proof", "seen again"]) == 0
    assert "seen again" in both.issue["body"]


@pytest.mark.parametrize("changed", [False, True])
def test_a_text_kept_on_the_fork_goes_upstream_once_shown(
    fork: Path, both: Both, capsys: Capsys, changed: bool
) -> None:
    assert main(["set", "7", "--local"]) == 0
    _refined(fork)
    assert main(["set", "7", "--no-local"]) == 0
    assert both.writes == []
    if changed:
        both.issue["body"] = "Another why."

    assert main(["ac", "7", "AC-1", "--proof", "seen"]) == 0

    assert ("When a trip ends" in both.issue["body"]) == (not changed)
    assert "AC-1 [verified]" in _told(capsys, "show", "7")


# Its pull request


def test_pr_opens_it_on_the_fork(fork: Path, both: Both, capsys: Capsys) -> None:
    _opened(fork)

    told = capsys.readouterr().out
    assert "local-3 opened as a draft on the fork" in told
    assert "description: up to date" in told
    assert both.writes == []
    pull = both.mine[3]
    assert (pull["title"], pull["baseRefName"]) == ("Trips", "main")
    assert "What it does." in pull["body"]
    assert "pacenotes:section" in pull["body"]
    assert "Closes" not in pull["body"]

    contributing._commit(fork, "more.txt")
    told = _told(capsys, "pr", "7")
    assert "local-3 pushed" in told
    assert "1 commit(s) since it was written" in told
    text = _file(fork, "changes.md", "More of it.")
    assert "body updated" in _told(capsys, "pr", "7", "--fill", f"changes={text}")
    assert "More of it." in both.mine[3]["body"]
    assert "What it does." in both.mine[3]["body"]
    assert "kept on the fork: local-3" in _told(capsys, "show", "7")
    assert both.writes == []


def test_fill_without_the_number_keeps_the_other_sections(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    _opened(fork)
    text = _file(fork, "changes.md", "More of it.")

    _told(capsys, "pr", "--local", "--fill", f"changes={text}")

    assert "More of it." in both.mine[3]["body"]
    assert "What it does." in both.mine[3]["body"]
    _told(capsys, "pr", "--local", "--title", "Trips, sorted")
    assert "What it does." in both.mine[3]["body"]


def test_fill_opens_one_without_an_issue(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    _started(fork)

    _told(capsys, "pr", "--local", "--title", "Trips", *_brief(fork))

    assert "What it does." in both.mine[3]["body"]


def test_pr_follows_the_rules_of_a_description_for_upstream(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    _plain(both)
    assert main(["set", "7", "--local"]) == 0
    _started(fork)

    assert "upstream does not use pacenotes" in _told(
        capsys, "pr", "7", *_brief(fork), code=1
    )
    _told(capsys, "pr", "7", "--body", _file(fork, "b.md", "What it does.\n"))

    assert "What it does." in both.mine[3]["body"]
    assert "section" not in both.mine[3]["body"]


def test_pr_local_marks_the_issue(fork: Path, both: Both, capsys: Capsys) -> None:
    _started(fork)

    told = _told(capsys, "pr", "7", "--local", *_brief(fork))

    assert "#7: kept on the fork" in told
    assert "kept on the fork: local-3" in _told(capsys, "show", "7")
    assert both.writes == []


def test_one_opened_by_hand_is_taken_up(fork: Path, both: Both, capsys: Capsys) -> None:
    _started(fork)
    assert main(["pr", "--local", "--title", "Trips"]) == 0

    told = _told(capsys, "pr", "7", "--local")

    assert "local-3 pushed" in told
    assert list(both.mine) == [3]
    assert "kept on the fork: local-3" in _told(capsys, "show", "7")


@pytest.mark.parametrize(
    ("text", "why"),
    [
        (f"See {UP}#12.", "names nothing of upstream"),
        (f"See {HOME}/pull/12.", "names nothing of upstream"),
        ("What.\n\nCloses #7\n", "the description closes #7"),
        ("It implements #7.", "the description closes #7"),
        ("Resolving issue #7.", "the description closes #7"),
    ],
)
def test_pr_refuses_a_text_that_names_an_issue(
    fork: Path, both: Both, capsys: Capsys, text: str, why: str
) -> None:
    _started(fork)
    body = _file(fork, "b.md", text)

    assert why in _told(capsys, "pr", "7", "--local", "--body", body, code=1)

    assert both.writes == both.here == []
    assert not contributing._on_origin(fork, BRANCH)
    assert "kept on the fork" not in _told(capsys, "show", "7")


def test_one_about_an_issue_closes_none_without_its_number_either(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    _opened(fork)
    before = both.mine[3]["body"]
    body = _file(fork, "b.md", "What.\n\nCloses #7\n")

    told = _told(capsys, "pr", "--local", "--body", body, code=1)

    assert "the description closes #7" in told
    assert both.mine[3]["body"] == before


def test_an_issue_has_one_local_pull_request(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    _opened(fork)
    git.run(["switch", "--quiet", "-c", "feat-7-other", "upstream/main"], fork)
    contributing._commit(fork, "other.txt")

    told = _told(capsys, "pr", "7", *_brief(fork), code=1)
    assert f"#7 has PR local-3 already, on {BRANCH}" in told

    both.mine[3]["state"] = "CLOSED"
    _told(capsys, "pr", "7", *_brief(fork))
    assert "kept on the fork: local-4" in _told(capsys, "show", "7")


def test_one_may_hold_several_issues(fork: Path, both: Both, capsys: Capsys) -> None:
    _opened(fork)
    _told(capsys, "pr", "8", "--local")
    assert list(both.mine) == [3]

    _told(capsys, "pr", "--publish")

    assert "Closes #7" in both.pull["body"]
    assert "Closes #8" in both.pull["body"]
    assert "kept on the fork" not in _told(capsys, "show", "8")


def test_the_work_goes_on_with_it(fork: Path, both: Both, capsys: Capsys) -> None:
    _opened(fork)

    told = _told(capsys, "branch", "7")
    assert told.startswith(f"{BRANCH}\n")
    assert "pull request local-3: its work goes on there" in told
    told = _told(capsys, "branch", "local-3", "--pr")
    assert told.startswith(f"{BRANCH}\n")
    assert "its base: main" in told
    assert "PR local-3 closes #7: its work goes on by that issue" in told
    assert "take it with --pr" in _told(capsys, "branch", "local-3", code=1)
    both.mine[3]["state"] = "CLOSED"
    assert "it is closed" in _told(capsys, "branch", "local-3", "--pr", code=1)


@pytest.mark.parametrize("asked", [("7",), ("local-3", "--pr")])
def test_checks_are_the_fork_s(
    fork: Path,
    both: Both,
    capsys: Capsys,
    monkeypatch: pytest.MonkeyPatch,
    asked: tuple[str, ...],
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr("pacenotes.github.GitHub._ci_seen", lambda *_: False)
    _opened(fork)
    both.fake.on("pr", "checks", "3", fails="no checks reported on the branch")

    told = _told(capsys, "checks", *asked, "--watch")
    assert "PR local-3: no check on its last commit" in told
    assert "the repository runs none" in told

    failed = [{"name": "tests", "bucket": "fail", "link": "", "completedAt": ""}]
    both.fake.on("pr", "checks", "3", returns=failed)
    assert "failed left" in _told(capsys, "checks", *asked, code=1)
    assert "take it with --pr" in _told(capsys, "checks", "local-3", code=1)


# Its review and its gates


@pytest.mark.parametrize("uses", [True, False])
def test_its_review_is_a_comment_there(
    fork: Path, both: Both, capsys: Capsys, uses: bool
) -> None:
    if not uses:
        _plain(both)
    _opened(fork, "--body", _file(fork, "b.md", "What it does.\n"))
    _passed(fork, capsys)

    [comment] = both.mine[3]["comments"]
    assert "pacenotes:review" in comment["body"]
    assert f"{MINE}/commit/" in comment["body"] or f"{MINE}/compare/" in comment["body"]
    assert HOME not in comment["body"]
    assert both.writes == []
    assert notes.Notes.at(fork).pull(3) is None
    assert "next: none, the review is clean" in _told(capsys, "review", "7")


def _finds(
    root: Path, capsys: Capsys, title: str, code: int = 0, number: str = "7"
) -> str:
    """A pass whose reviewer keeps one minor finding of that title."""
    start = git.run(["merge-base", "HEAD", "upstream/main"], root).strip()
    span = f"{start}...{git.head(root)}"
    found = _file(root, "native.json", "[]")
    told = _told(capsys, "review", number, "brief", found, "--commit", span)
    finding = {
        "title": title,
        "file": "trips.txt",
        "line": 1,
        "criticality": "minor",
        "origin": "change",
        "problem": "One.",
        "scenario": "Two.",
        "consequence": "Three.",
    }
    answer = {
        "brief": told.split('{"brief": "')[1].split('"')[0],
        "findings": [finding],
        "dismissed": {},
        "known": {},
        "reopened": {},
    }
    given = _file(root, "answer.json", json.dumps(answer))
    return _told(capsys, "review", number, "pass", given, code=code)


def test_a_review_that_names_upstream_is_refused(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    _opened(fork)

    told = _finds(fork, capsys, f"As in {HOME}/issues/12", code=1)

    assert f"names {UP}/issues/12" in told
    [comment] = both.mine[3]["comments"]
    assert "issues/12" not in comment["body"]
    assert both.writes == []


def test_an_issue_a_finding_is_filed_as_links_to_none_of_the_fork(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    _opened(fork)
    _finds(fork, capsys, "It skips one")

    _told(capsys, "review", "7", "file", "F1", "--issue", "45")

    [comment] = both.mine[3]["comments"]
    shown = comment["body"].partition("pacenotes:review-state")[0]
    assert "#45" in shown
    assert shown.count("#45") == shown.count("`#45`") + shown.count("<code>#45</code>")


def test_a_fix_links_to_the_fork(fork: Path, both: Both, capsys: Capsys) -> None:
    _opened(fork)
    _finds(fork, capsys, "It skips one")
    contributing._commit(fork, "fixed.txt")
    assert main(["pr", "7"]) == 0

    _told(capsys, "review", "7", "fix", "F1")

    [comment] = both.mine[3]["comments"]
    assert f"{MINE}/commit/{git.head(fork)}" in comment["body"]


def test_ready_passes_the_same_gates(fork: Path, both: Both, capsys: Capsys) -> None:
    assert main(["set", "7", "--local"]) == 0
    assert "has no open pull request there" in _told(
        capsys, "pr", "7", "--ready", code=1
    )
    _refined(fork)
    _opened(fork)

    assert "not reviewed clean" in _told(capsys, "pr", "7", "--ready", code=1)
    _passed(fork, capsys)
    assert "AC-1" in _told(capsys, "pr", "7", "--ready", code=1)
    assert both.mine[3]["isDraft"]
    assert main(["ac", "7", "AC-1", "--proof", "seen"]) == 0
    git.run(["switch", "--quiet", "main"], fork)
    assert f"not on {BRANCH}" in _told(capsys, "pr", "7", "--ready", code=1)
    git.run(["switch", "--quiet", BRANCH], fork)
    assert "PR local-3 marked ready" in _told(capsys, "pr", "7", "--ready")

    assert not both.mine[3]["isDraft"]
    assert both.writes == []


def test_it_is_not_merged(fork: Path, both: Both, capsys: Capsys) -> None:
    _opened(fork)
    here = list(both.here)

    told = _told(capsys, "merge", "7", "--force", code=1)

    assert "#7 is kept on the fork: it is not merged" in told
    assert both.writes == []
    assert both.here == here


def test_the_mark_stays_while_it_is_open(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    _opened(fork)

    told = _told(capsys, "set", "7", "--no-local", code=1)
    assert "#7 has an open pull request local-3" in told
    assert "kept on the fork" in _told(capsys, "show", "7")

    both.mine[3]["state"] = "CLOSED"
    _told(capsys, "set", "7", "--no-local")
    assert "kept on the fork" not in _told(capsys, "show", "7")


def test_what_is_set_as_the_mark_goes_is_upstream_s(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    _opened(fork)

    _told(capsys, "set", "7", "--no-local", "--status", "doing", code=1)
    assert "doing" not in _told(capsys, "show", "7")

    both.mine[3]["state"] = "CLOSED"
    _told(capsys, "set", "7", "--no-local", "--status", "doing")
    assert any("status:doing" in call for call in both.writes)


# Its publication


@pytest.mark.parametrize("numbered", [True, False])
@pytest.mark.parametrize("uses", [True, False])
def test_publish_takes_its_review_upstream(
    fork: Path, both: Both, capsys: Capsys, uses: bool, numbered: bool
) -> None:
    if not uses:
        _plain(both)
    _opened(fork, "--body", _file(fork, "b.md", "What it does.\n"))
    _passed(fork, capsys)

    told = _told(capsys, "pr", *(["7"] if numbered else []), "--publish")

    assert "PR #9 opened as a draft, closing #7" in told
    assert "local-3: its review is taken to PR #9" in told
    assert "What it does." in both.pull["body"]
    assert "Closes #7" in both.pull["body"]
    assert both.mine[3]["state"] == "CLOSED"
    assert "kept on the fork" not in _told(capsys, "show", "7")
    assert bool(both.pull["comments"]) == uses
    told = _told(capsys, "review", "7")
    assert "next: none, the review is clean" in told
    assert "Commits were made since" not in told

    contributing._commit(fork, "more.txt")
    assert main(["pr", "7"]) == 0
    assert "Commits were made since" in _told(capsys, "review", "7")


def test_publish_refuses_an_issue_kept_with_another(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    _opened(fork)
    git.run(["switch", "--quiet", "-c", "feat-8-other", "upstream/main"], fork)
    contributing._commit(fork, "other.txt")
    assert main(["pr", "8", "--local", *_brief(fork)]) == 0
    here = list(both.here)

    told = _told(capsys, "pr", "7", "--publish", code=1)

    assert f"#7 has PR local-3 already, on {BRANCH}, and this is feat-8-other" in told
    assert both.writes == []
    assert both.here == here


@pytest.mark.parametrize("cut", [False, True])
def test_publish_shows_an_issue_its_pull_request_was_not_opened_for(
    fork: Path, both: Both, capsys: Capsys, cut: bool
) -> None:
    _started(fork)
    assert main(["pr", "--local", "--title", "Trips", *_brief(fork)]) == 0
    assert main(["set", "7", "--local"]) == 0
    if cut:
        with pytest.MonkeyPatch.context() as fails:
            fails.setattr("pacenotes.upstream.Upstream.show_again", _fails)
            _told(capsys, "pr", "7", "--publish", code=1)
        assert both.mine[3]["state"] == "CLOSED"

    _told(capsys, "pr", "7", "--publish")

    assert "Closes #7" in both.pull["body"]
    assert both.mine[3]["state"] == "CLOSED"
    assert "kept on the fork" not in _told(capsys, "show", "7")
    assert "#9 pushed" in _told(capsys, "pr", "7")


@pytest.mark.parametrize("cut", ["opened", "closed", "marked"])
def test_a_publication_cut_short_goes_on(
    fork: Path,
    both: Both,
    capsys: Capsys,
    monkeypatch: pytest.MonkeyPatch,
    cut: str,
) -> None:
    _opened(fork)
    _passed(fork, capsys)
    if cut == "opened":
        both.opens = False
    elif cut == "closed":
        both.closes = False
    else:
        fails = pytest.MonkeyPatch()
        fails.setattr("pacenotes.upstream.Upstream.show_again", _fails)
        _told(capsys, "pr", "--publish", code=1)
        fails.undo()
    if cut != "marked":
        _told(capsys, "pr", "--publish", code=1)
    assert "kept on the fork: local-3" in _told(capsys, "show", "7")
    both.opens = both.closes = True

    _told(capsys, "pr", "--publish")

    made = [call for call in both.writes if f"repos/{UP}/pulls" in call]
    assert len(made) == 1
    assert len(both.pull["comments"]) == 1
    assert both.mine[3]["state"] == "CLOSED"
    assert "kept on the fork" not in _told(capsys, "show", "7")
    assert "has no local pull request" in _told(capsys, "pr", "--publish", code=1)


def _fails(*_: Any) -> None:
    raise notes.HostError("the notes cannot be written")


def test_publish_keeps_the_review_upstream_has(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    _opened(fork)
    _passed(fork, capsys)
    both.closes = False
    _told(capsys, "pr", "--publish", code=1)
    both.closes = True
    both.pull["comments"][0]["body"] += "Changed since.\n"

    _told(capsys, "pr", "--publish")

    assert both.pull["comments"][0]["body"].endswith("Changed since.\n")


# GitLab


@dataclass
class GitLab:
    """Two projects that keep what they are told, upstream's and the fork's."""

    up: GitLabServer = field(default_factory=GitLabServer)
    me: GitLabServer = field(default_factory=GitLabServer)
    head: str = ""
    written: list[tuple[str, str]] = field(default_factory=list)

    def run(self, args: Sequence[str], hostname: str) -> str:
        endpoint, *options = args
        method = options[options.index("-X") + 1] if "-X" in options else "GET"
        sent: dict[str, Any] = {}
        if "--input" in options:
            path = Path(options[options.index("--input") + 1])
            sent = json.loads(path.read_text(encoding="utf-8"))
        server, name = self.up, UP
        if endpoint.startswith(f"projects/{FORK.replace('/', '%2F')}"):
            server, name = self.me, FORK
        opening = method == "POST" and endpoint.endswith("/merge_requests")
        if opening and sent.get("target_project_id") == 1:
            server, name = self.up, UP
        if method != "GET":
            self.written.append((name, endpoint.split("%2Fr", 1)[1]))
        if sent.get("state_event") == "close":
            number = int(endpoint.rsplit("/", 1)[1])
            server.requests[number]["state"] = "closed"
            return "{}"
        for own in (UP, FORK):
            project = f"projects/{own.replace('/', '%2F')}"
            endpoint = endpoint.replace(project, BASE)
        answer = server.run([endpoint, *options], hostname)
        found = json.loads(answer) if answer[:1] in "[{" else answer
        for item in found if isinstance(found, list) else [found]:
            if isinstance(item, dict) and "source_branch" in item:
                item |= {"source_project_id": 2, "sha": self.head or git.head(Path())}
                item["target_project_id"] = 1 if name == UP else 2
        return json.dumps(found).replace(URL, f"https://gitlab.com/{name}")


def test_gitlab_s_goes_from_its_mark_to_its_publication(
    fork: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    lab = GitLab()

    def reached(address: str) -> tuple[tuple[str, ...], str]:
        return ("gitlab.com",), "/".join(Path(address).parts[-2:])

    monkeypatch.setattr(hosts, "reached", reached)
    monkeypatch.setattr(hosts, "matches_remote", lambda repo, address: True)
    monkeypatch.setattr(glab, "run", lab.run)
    monkeypatch.setattr("time.sleep", lambda _: None)
    for number, server in ((1, lab.up), (2, lab.me)):
        name = UP if number == 1 else FORK
        rights = {"project_access": {"access_level": 40}}
        server.project |= {
            "id": number,
            "path_with_namespace": name,
            "permissions": rights,
        }
    lab.up.files["main", ".pacenotes/config.yaml"] = "review: {passes: 3}\n"
    lab.up.issues[7] = {
        "iid": 7,
        "title": "Trips",
        "description": "Why.",
        "labels": [],
        "state": "opened",
        "web_url": f"{URL}/-/issues/7",
        "created_at": "2026-12-01T00:00:00Z",
    }

    assert main(["set", "7", "--local", "--status", "doing"]) == 0
    _refined(fork)
    _started(fork)
    _told(capsys, "pr", "7", *_brief(fork))
    _passed(fork, capsys)
    assert main(["ac", "7", "AC-1", "--proof", "seen"]) == 0
    assert "MR local-1 marked ready" in _told(capsys, "pr", "7", "--ready")
    assert {name for name, _ in lab.written} == {FORK}
    assert not lab.me.requests[1]["draft"]
    [note] = lab.me.notes["merge_requests/1"]
    assert "pacenotes:review" in note["body"]

    told = _told(capsys, "pr", "--publish")

    assert "MR !1 opened as a draft, closing #7" in told
    assert "Closes #7" in lab.up.requests[1]["description"]
    assert len(lab.up.notes["merge_requests/1"]) == 1
    assert lab.me.requests[1]["state"] == "closed"
    assert "kept on the fork" not in _told(capsys, "show", "7")
    assert "the review is clean" in _told(capsys, "review", "7")
