"""Where a review is kept: the pull request, and the issue for one not moved yet."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from pacenotes import gh, git
from pacenotes.cli import main
from pacenotes.commands.review import program
from pacenotes.github import GitHub, GitHubAddresses, issue_of
from pacenotes.review import DISMISSED, Review
from pacenotes.review_comment import MARKER, of_comment, render
from pacenotes.review_place import load, pull_request
from pacenotes.sections import fill
from pacenotes.templates import render as template

from .conftest import FakeGh, FakeGit

SKILLS = {
    p.name for p in (Path(__file__).parent.parent / "plugin" / "skills").iterdir()
}

REPO = "https://github.com/o/r"
HEAD, BASE = "a" * 40, "b" * 40
BUG = {
    "criticality": "major",
    "title": "Off by one",
    "problem": "The last is skipped.",
    "scenario": "Three.",
    "consequence": "Two.",
}


class Host:
    """Issues 7 and 8 and their pull requests, whose comments are kept."""

    def __init__(self, fake_gh: FakeGh, fake_git: FakeGit) -> None:
        self.heads = {9: "trips", 20: "develop"}
        self.forks: set[int] = set()
        self.fake, self.answer = fake_gh, fake_gh.run
        self.comments: dict[str, list[dict[str, Any]]] = {
            "issues/7": [],
            "issues/8": [],
        }
        self.pulls = {9: {"state": "OPEN", "mergedAt": None}}
        self.sizes: dict[int, str | None] = {7: "M", 8: "M"}
        self.unlinked: set[int] = set()
        self.bodies: dict[int, str] = {}
        self.posted = 100
        self.lost = False
        self.status: str | None = None
        self.state = "OPEN"
        self.acceptance = ""

    def put(self, place: str, review: Review, mine: bool = True) -> None:
        self._post(place, render(review, GitHubAddresses(REPO)), mine)

    def _post(self, place: str, body: str, mine: bool = True) -> str:
        self.posted += 1
        url = f"{REPO}/{place}#issuecomment-{self.posted}"
        comment = {"url": url, "body": body, "viewerDidAuthor": mine}
        self.comments.setdefault(place, []).append(comment)
        return url

    def reviews(self, place: str) -> list[Review]:
        found = self.comments.get(place, [])
        return [of_comment(c["body"]) for c in found if MARKER in c["body"]]

    def run(self, args: Sequence[str], repo: str | None = None) -> str:
        kind, action = args[0], args[1]
        if (kind, action) == ("issue", "view"):
            return json.dumps(self._issue(args[2]))
        if (kind, action) == ("pr", "view"):
            fields = args[args.index("--json") + 1].split(",")
            pull = self._pull(int(args[2]))
            return json.dumps({name: pull[name] for name in fields})
        if (kind, action) == ("pr", "list"):
            head, fields = (
                args[args.index("--head") + 1],
                args[args.index("--json") + 1],
            )
            every = args[args.index("--state") + 1] == "all"
            found = [self._pull(n) for n in self.pulls if self._head(n) == head]
            return json.dumps(
                [
                    {name: pull[name] for name in fields.split(",")}
                    for pull in found
                    if every or pull["state"] == "OPEN"
                ]
            )
        if (kind, action) == ("pr", "comment"):
            self.fake.calls.append(list(args))
            body = Path(args[args.index("--body-file") + 1]).read_text("utf-8")
            kept = "cut" if self.lost else body
            return self._post(f"pull/{args[2]}", kept)
        if kind == "api" and "/issues/comments/" in action:
            self.fake.calls.append(list(args))
            return self._edit(action.rsplit("/", 1)[-1], args)
        return self.answer(args, repo)

    def _head(self, number: int) -> str:
        return self.heads.get(number, f"trips-{number}")

    def _issue(self, number: str) -> dict[str, Any]:
        linked = sorted(self.pulls.keys() - self.unlinked)
        refs = [{"number": n, "url": f"{REPO}/pull/{n}"} for n in linked]
        return {
            "number": int(number),
            "title": "Trips",
            "state": self.state,
            "labels": [
                {"name": f"size:{size}"} for size in [self.sizes[int(number)]] if size
            ]
            + [{"name": f"status:{s}"} for s in [self.status] if s],
            "url": f"{REPO}/issues/{number}",
            "body": fill(template("bug", "en"), {"acceptance": self.acceptance}),
            "comments": self.comments[f"issues/{number}"],
            "closedByPullRequestsReferences": refs,
        }

    def _pull(self, number: int) -> dict[str, Any]:
        return {
            "number": number,
            "title": "Trips",
            "url": f"{REPO}/pull/{number}",
            "baseRefName": "develop",
            "isDraft": False,
            "isCrossRepository": number in self.forks,
            "headRefName": self._head(number),
            "headRepository": {"nameWithOwner": "contributor/r"},
            "headRefOid": "a" * 40,
            "body": self.bodies.get(number, "Closes #7 and fixes #8"),
            "comments": self.comments.get(f"pull/{number}", []),
            "closingIssuesReferences": [
                {"number": n, "url": f"{REPO}/issues/{n}"} for n in self.sizes
            ],
            **self.pulls[number],
        }

    def _edit(self, comment_id: str, args: Sequence[str]) -> str:
        for found in self.comments.values():
            for comment in found:
                if not comment["url"].endswith(f"-{comment_id}"):
                    continue
                if "DELETE" in args:
                    found.remove(comment)
                else:
                    path = next(a for a in args if a.startswith("body=@"))[6:]
                    comment["body"] = Path(path).read_text("utf-8")
                return ""
        raise AssertionError(f"no comment {comment_id}")


@pytest.fixture
def host(fake_gh: FakeGh, fake_git: FakeGit, monkeypatch: pytest.MonkeyPatch) -> Host:
    made = Host(fake_gh, fake_git)
    monkeypatch.setattr(gh, "run", made.run)
    fake_gh.on("api", returns={"default_branch": "develop"})
    fake_gh.on("repo", "view", returns={"nameWithOwner": "o/r"})
    fake_git.on("fetch")
    fake_git.on("merge-base", returns=f"{BASE}\n")
    fake_git.on("rev-parse", returns=f"{HEAD}\n")
    fake_git.on("status", returns="")
    fake_git.on("branch", "--show-current", returns="trips\n")
    return made


def _review(*reports: Any, at: str = "2026-12-10 10:00") -> Review:
    review = Review()
    for report in reports:
        review.record(HEAD, BASE, at, report)
    return review


def _file(tmp_path: Path, data: Any) -> str:
    path = tmp_path / "data.json"
    path.write_text(json.dumps(data))
    return str(path)


def test_a_pass_is_written_on_the_pull_request(host: Host, tmp_path: Path) -> None:
    empty = _file(tmp_path, [])

    assert main(["review", "7", "pass", empty]) == 0
    assert main(["review", "7", "brief", empty, "--commit", f"{BASE}...{HEAD}"]) == 0

    [review] = host.reviews("pull/9")
    assert len(review.passes) == 1
    assert review.opened
    assert host.comments["issues/7"] == []


def test_issues_closed_by_one_pull_request_share_its_review(
    host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    host.put("pull/9", _review([BUG]))

    for number in ("7", "8"):
        assert main(["review", number]) == 0
        assert "F1 major · Off by one → open" in capsys.readouterr().out


OPEN, MERGED, CLOSED = "OPEN", "MERGED", "CLOSED"


@pytest.mark.parametrize(
    ("branch", "states", "unlinked", "expected"),
    [
        ("trips", {9: OPEN}, {}, 9),
        ("trips", {9: OPEN, 12: OPEN}, {}, 9),
        ("trips", {9: MERGED, 12: OPEN}, {}, 9),
        ("trips", {9: CLOSED, 12: OPEN}, {}, 12),
        ("trips", {9: CLOSED}, {}, None),
        ("trips", {9: OPEN, 12: MERGED}, {9}, 9),
        ("trips-12", {9: OPEN, 12: OPEN}, {}, 12),
        ("not-pushed", {9: OPEN, 12: OPEN}, {}, 12),
        ("develop", {9: OPEN}, {}, 9),
        ("develop", {9: OPEN, 12: OPEN, 15: MERGED}, {}, 12),
        ("develop", {9: CLOSED, 12: MERGED, 15: MERGED}, {}, 12),
        ("develop", {}, {}, None),
        (None, {9: OPEN, 12: OPEN}, {}, 12),
    ],
)
def test_the_review_is_on_the_branchs_pull_request_else_the_newest(
    host: Host,
    fake_git: FakeGit,
    branch: str | None,
    states: dict[int, str],
    unlinked: set[int],
    expected: int | None,
) -> None:
    merged = {12: "2026-12-09T00:00:00Z", 15: "2026-12-01T00:00:00Z"}
    host.pulls = {
        n: {"state": state, "mergedAt": merged.get(n)} for n, state in states.items()
    }
    host.unlinked = set(unlinked)
    if branch is None:
        fake_git.on("branch", fails="not a git repository")
        fake_git.on("branch", "--show-current", fails="not a git repository")
    else:
        fake_git.on("branch", "--show-current", returns=f"{branch}\n")

    found = pull_request(7, issue_of(host._issue("7")), GitHub(None))

    assert (found and found.number) == expected


def test_a_branchs_pull_request_for_something_else_is_not_the_issues(
    host: Host,
) -> None:
    host.pulls[12] = {"state": "OPEN", "mergedAt": None}
    host.unlinked = {9}
    host.bodies = {9: "Closes #70"}

    found = pull_request(7, issue_of(host._issue("7")), GitHub(None))

    assert found
    assert found.number == 12


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (f"Closes {REPO}/issues/7", 9),
        ("Closes https://github.com/other/r/issues/7", 12),
        (f"Closes {REPO}/issues/70", 12),
    ],
)
def test_a_branchs_pull_request_closing_the_issue_by_its_link_is_the_issues(
    host: Host, body: str, expected: int
) -> None:
    host.pulls[12] = {"state": "OPEN", "mergedAt": None}
    host.unlinked = {9}
    host.bodies = {9: body}

    found = pull_request(7, issue_of(host._issue("7")), GitHub(None))

    assert found
    assert found.number == expected


def test_a_pull_request_linked_by_hand_is_the_branchs(host: Host) -> None:
    host.pulls[12] = {"state": "OPEN", "mergedAt": None}
    host.bodies = {9: "What and why."}

    found = pull_request(7, issue_of(host._issue("7")), GitHub(None))

    assert found
    assert found.number == 9


def test_a_branch_with_no_pull_request_never_merges_another_ones(
    host: Host, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    host.pulls = {20: {"state": "OPEN", "mergedAt": None}}
    fake_git.on("branch", "--show-current", returns="feat-7\n")
    fake_git.on("config", returns="refs/heads/develop\n")

    assert main(["merge", "7", "--force"]) == 1
    assert 'no pull requests found for branch "feat-7"' in capsys.readouterr().err
    assert not any(call[:2] == ["pr", "merge"] for call in host.fake.calls)


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        ({9: CLOSED, 14: OPEN, 15: CLOSED}, 14),
        ({9: MERGED, 14: MERGED}, 14),
        ({9: CLOSED, 14: MERGED}, 14),
        ({9: OPEN, 14: OPEN}, 14),
        ({9: CLOSED, 14: CLOSED}, 12),
    ],
)
def test_of_several_for_one_branch_the_open_one_comes_first(
    host: Host, states: dict[int, str], expected: int
) -> None:
    host.pulls = {
        n: {"state": state, "mergedAt": "2026-12-01T00:00:00Z"}
        for n, state in {**states, 12: OPEN}.items()
    }
    host.heads.update({14: "trips", 15: "trips"})

    found = pull_request(7, issue_of(host._issue("7")), GitHub(None))

    assert found
    assert found.number == expected


def test_a_closed_pull_request_is_not_hidden_by_an_older_merged_one(
    host: Host, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    host.pulls = {
        9: {"state": "MERGED", "mergedAt": "2026-12-01T00:00:00Z"},
        14: {"state": "CLOSED", "mergedAt": None},
    }
    host.heads[14] = "trips"

    assert main(["merge", "7"]) == 1
    assert "PR #14 is closed without being merged" in capsys.readouterr().err
    assert not any("--delete" in call for call in fake_git.calls)


def test_the_open_pull_request_is_not_hidden_by_a_newer_closed_one(
    host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    host.pulls[14] = {"state": "CLOSED", "mergedAt": None}
    host.heads[14] = "trips"
    host.put("pull/9", _review([BUG]))

    assert main(["merge", "7"]) == 1
    assert "F1 open, on PR #9" in capsys.readouterr().err


def test_a_release_merged_from_the_default_branch_is_not_its_pull_request(
    host: Host, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    host.pulls[20] = {"state": "MERGED", "mergedAt": "2026-12-01T00:00:00Z"}
    host.put("pull/9", _review([BUG]))
    fake_git.on("branch", "--show-current", returns="develop\n")

    assert main(["review", "7"]) == 0
    assert f"pull request: {REPO}/pull/9\n" in capsys.readouterr().out
    assert main(["merge", "7"]) == 1
    assert 'no pull requests found for branch "develop"' in capsys.readouterr().err
    assert not any("--delete" in call for call in fake_git.calls)


def test_a_release_open_from_the_default_branch_is_its_pull_request(
    host: Host, fake_git: FakeGit
) -> None:
    host.pulls = {20: {"state": "OPEN", "mergedAt": None}, 21: host.pulls[9]}
    fake_git.on("branch", "--show-current", returns="develop\n")

    found = pull_request(7, issue_of(host._issue("7")), GitHub(None))

    assert found
    assert found.number == 20


@pytest.mark.parametrize("action", ["brief", "pass"])
@pytest.mark.parametrize("source", ["another", "detached", "fork", "unrelated"])
def test_a_link_to_the_issue_does_not_authorize_an_unrelated_checkout(
    host: Host,
    fake_git: FakeGit,
    tmp_path: Path,
    action: str,
    source: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    if source == "fork":
        host.forks = {9}
    elif source != "unrelated":
        fake_git.on(
            "branch", "--show-current", returns="another" if source == "another" else ""
        )
    if source != "another":
        host.pulls[9]["headRefOid"] = "b" * 40
        fake_git.on("merge-base", "--is-ancestor", fails="not an ancestor")
    args = ["--commit", f"{BASE}...{HEAD}"] if action == "brief" else []
    assert main(["review", "7", action, _file(tmp_path, []), *args]) == 1
    assert "trips" in capsys.readouterr().err
    assert host.reviews("pull/9") == []


@pytest.mark.parametrize("fork", [True, False])
def test_a_pass_accepts_local_fixes_on_the_source_branch(
    host: Host, tmp_path: Path, fork: bool
) -> None:
    if fork:
        host.forks = {9}
    host.pulls[9]["headRefOid"] = "c" * 40
    empty = _file(tmp_path, [])
    assert main(["review", "7", "pass", empty]) == 0
    assert main(["review", "7", "brief", empty, "--commit", f"{BASE}...{HEAD}"]) == 0
    [review] = host.reviews("pull/9")
    assert review.passes[0].head == HEAD
    assert review.opened
    assert review.opened.head == HEAD


def _merge_refs(fake_git: FakeGit, *refs: str) -> None:
    key = "branch.trips.merge"
    fake_git.on(
        "config",
        "--null",
        "--get-all",
        key,
        returns="\0".join((*refs, "")),
    )


@pytest.mark.parametrize("fork", [True, False])
@pytest.mark.parametrize("action", ["brief", "pass"])
@pytest.mark.parametrize(
    "tracking",
    [
        "amend",
        "descendant",
        "other",
        "other-tip",
        "other-ref",
        "unknown",
        "restricted",
        "lookalike",
        "port",
        "missing",
    ],
)
def test_a_tracked_review_uses_the_source_repository_and_ref(
    host: Host,
    fake_git: FakeGit,
    tmp_path: Path,
    fork: bool,
    action: str,
    tracking: str,
) -> None:
    if fork:
        host.forks = {9}
    host.pulls[9]["headRefOid"] = "c" * 40
    if tracking == "other-tip":
        host.pulls[9]["headRefOid"] = HEAD
    if tracking == "missing":
        if not fork:
            host.pulls[9]["url"] = ""
        host.pulls[9]["headRepository"] = None
    wrong = tracking in ("other", "other-tip", "restricted")
    remote = "fork" if fork != wrong else "origin"
    ref = "elsewhere" if tracking == "other-ref" else "trips"
    config = ("config", "--default", "", "--get")
    fake_git.on(*config, "branch.trips.remote", returns=remote)
    _merge_refs(fake_git, f"refs/heads/{ref}")
    if tracking == "restricted":
        fake_git.on("for-each-ref", returns=" ")
    repo = "contributor/r" if remote == "fork" else "o/r"
    address = f"https://github.com/{repo}.git"
    if tracking == "lookalike":
        address = f"github.com/{repo}.git"
    if tracking == "port":
        address = f"https://github.com:1234/{repo}.git"
    fake_git.on(
        "remote",
        "get-url",
        remote,
        returns=address,
        fails="unknown" if tracking == "unknown" else None,
    )
    if tracking == "amend":
        fake_git.on("merge-base", "--is-ancestor", fails="amended")
    allowed = tracking in ("amend", "descendant")
    args = ["--commit", f"{BASE}...{HEAD}"] if action == "brief" else []
    result = main(["review", "7", action, _file(tmp_path, []), *args])
    assert result == (0 if allowed else 1)
    assert bool(host.reviews("pull/9")) == allowed


@pytest.mark.parametrize("kind", ["tip", "descendant", "unrelated", "missing-remote"])
def test_a_fetch_remote_alone_does_not_make_an_upstream(
    host: Host, fake_git: FakeGit, tmp_path: Path, kind: str
) -> None:
    config = ("config", "--default", "", "--get")
    if kind == "missing-remote":
        _merge_refs(fake_git, "refs/heads/trips")
    else:
        fake_git.on(*config, "branch.trips.remote", returns="origin")
    if kind in ("descendant", "unrelated"):
        host.pulls[9]["headRefOid"] = "c" * 40
    if kind == "unrelated":
        fake_git.on("merge-base", "--is-ancestor", fails="unrelated")
    expected = 0 if kind in ("tip", "descendant") else 1
    assert main(["review", "7", "pass", _file(tmp_path, [])]) == expected


@pytest.mark.parametrize("first", ["trips", "other", ""])
@pytest.mark.parametrize("last", ["trips", "other", ""])
def test_only_the_first_merge_ref_names_the_upstream(
    host: Host, fake_git: FakeGit, tmp_path: Path, first: str, last: str
) -> None:
    config = ("config", "--default", "", "--get")
    refs = [f"refs/heads/{name}" if name else "" for name in (first, last)]
    fake_git.on(*config, "branch.trips.remote", returns="origin")
    _merge_refs(fake_git, *refs)
    fake_git.on("remote", "get-url", "origin", returns=REPO)
    expected = 0 if first == "trips" else 1
    assert main(["review", "7", "pass", _file(tmp_path, [])]) == expected


def test_only_a_standalone_pass_accepts_a_detached_published_tip(
    host: Host, fake_git: FakeGit, tmp_path: Path
) -> None:
    fake_git.on("branch", "--show-current", returns="")
    report = _file(tmp_path, [])
    assert main(["review", "7", "brief", report, "--commit", f"{BASE}...{HEAD}"]) == 1
    assert host.reviews("pull/9") == []
    assert main(["review", "7", "pass", report]) == 0


def test_review_does_not_prescribe_a_pass_on_an_unrelated_branch(
    host: Host, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_git.on("branch", "--show-current", returns="another")
    assert main(["review", "7"]) == 0
    out = capsys.readouterr().out
    assert "source branch `trips`" in out
    assert "code-review" not in out
    assert "brief FILE" not in out


def test_a_forks_branch_of_the_same_name_is_another_one(
    host: Host, tmp_path: Path
) -> None:
    host.pulls[12] = {"state": "OPEN", "mergedAt": None}
    host.heads[12] = "trips"
    host.forks = {12}

    assert main(["review", "7", "pass", _file(tmp_path, [BUG])]) == 0

    assert len(host.reviews("pull/9")) == 1
    assert host.reviews("pull/12") == []


def test_a_branch_named_with_digits_is_no_number(
    host: Host, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    host.heads[9] = "12"
    host.pulls[12] = {"state": "OPEN", "mergedAt": None}
    host.put("pull/9", _review([BUG]))
    fake_git.on("branch", "--show-current", returns="12\n")

    assert main(["review", "7"]) == 0
    assert f"pull request: {REPO}/pull/9\n" in capsys.readouterr().out
    assert main(["merge", "7"]) == 1
    assert "#7 is not reviewed clean: F1 open, on PR #9" in capsys.readouterr().err


def test_a_failed_call_never_sends_the_review_elsewhere(
    host: Host, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    host.pulls[12] = {"state": "OPEN", "mergedAt": None}

    def refused(args: Sequence[str], repo: str | None = None) -> str:
        if list(args[:2]) == ["pr", "list"]:
            raise gh.GhError("HTTP 502")
        return host.run(args, repo)

    monkeypatch.setattr(gh, "run", refused)
    assert main(["review", "7", "pass", _file(tmp_path, [])]) == 1
    assert host.comments == {"issues/7": [], "issues/8": []}


def test_a_pull_request_of_another_repository_is_not_the_issues(host: Host) -> None:
    item = host._issue("7")
    item["closedByPullRequestsReferences"] = [
        {"number": 9, "url": "https://github.com/o/other/pull/9"}
    ]

    host.pulls = {}

    assert pull_request(7, issue_of(item), GitHub(None)) is None


def test_without_a_pull_request_nothing_is_written(
    host: Host, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    host.pulls = {}
    empty = _file(tmp_path, [])

    for action in (
        ["brief", empty, "--commit", f"{BASE}...{HEAD}"],
        ["pass", empty],
        ["skip", "F1"],
        ["move"],
    ):
        assert main(["review", "7", *action]) == 1
        assert "`pacenotes pr 7` opens it" in capsys.readouterr().err
    assert host.comments == {"issues/7": [], "issues/8": []}

    assert main(["review", "7"]) == 0
    assert "next: `pacenotes pr 7` opens the pull request" in capsys.readouterr().out


def test_the_merge_waits_for_the_review_of_the_pull_request(
    host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    host.put("pull/9", _review([BUG]))

    assert main(["merge", "7"]) == 1
    assert "#7 is not reviewed clean: F1 open" in capsys.readouterr().err


def test_the_merge_waits_for_a_review_still_on_the_issue(
    host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    host.put("issues/7", _review([BUG]))

    assert main(["merge", "7"]) == 1
    assert "#7 is not reviewed clean: F1 open" in capsys.readouterr().err


def test_move_takes_the_review_to_the_pull_request(
    host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    review = _review([BUG])
    host.put("issues/7", review)
    host._post("issues/7", "A question?")

    assert main(["review", "7", "move"]) == 0

    assert capsys.readouterr().out == f"#7: review moved to {REPO}/pull/9\n"
    assert [r.to_json() for r in host.reviews("pull/9")] == [review.to_json()]
    assert [c["body"] for c in host.comments["issues/7"]] == ["A question?"]

    assert main(["review", "7", "move"]) == 0
    assert "nothing to move" in capsys.readouterr().out
    assert len(host.comments["pull/9"]) == 1


def test_move_finishes_what_was_left_without_posting_twice(host: Host) -> None:
    review = _review([BUG])
    host.put("issues/7", review)
    host.put("pull/9", review)

    assert main(["review", "7", "move"]) == 0
    assert len(host.reviews("pull/9")) == 1
    assert host.comments["issues/7"] == []


def test_the_issues_review_is_left_when_the_copy_is_not_the_same(
    host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    host.put("issues/7", _review([BUG]))
    host.lost = True

    assert main(["review", "7", "move"]) == 1
    assert "does not show the same one" in capsys.readouterr().err
    assert len(host.reviews("issues/7")) == 1


def test_the_issues_review_is_left_when_the_copy_is_not_posted(
    host: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    host.put("issues/7", _review([BUG]))

    def refused(args: Sequence[str], repo: str | None = None) -> str:
        if list(args[:2]) == ["pr", "comment"]:
            raise gh.GhError("HTTP 403")
        return host.run(args, repo)

    monkeypatch.setattr(gh, "run", refused)
    assert main(["review", "7", "move"]) == 1
    assert len(host.reviews("issues/7")) == 1


def test_a_command_that_changes_a_review_on_the_issue_moves_it(
    host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    host.put("issues/7", _review([BUG]))
    assert main(["review", "7"]) == 0
    assert "F1 major · Off by one → open" in capsys.readouterr().out
    assert len(host.reviews("issues/7")) == 1

    assert main(["review", "7", "dismiss", "F1", "--reason", "No loop there."]) == 0

    [moved] = host.reviews("pull/9")
    assert moved.findings[0].status == "dismissed"
    assert host.comments["issues/7"] == []


def _under_way() -> Review:
    review = Review()
    review.open_pass(HEAD, BASE, BASE, [], branch="trips")
    return review


def _dismissed() -> Review:
    review = _review([BUG])
    review.settle(["F1"], "dismissed", note="No loop there.")
    return review


@pytest.mark.parametrize(
    ("on_issue", "on_pull"),
    [
        (_review([BUG]), _review([], at="2026-12-11 09:00")),
        (_under_way(), _review([BUG])),
        (_dismissed(), _review([BUG])),
        (_review([BUG]), _dismissed()),
    ],
)
def test_another_review_on_the_pull_request_leaves_the_issues(
    host: Host,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    on_issue: Review,
    on_pull: Review,
) -> None:
    host.put("issues/7", on_issue)
    host.put("pull/9", on_pull)
    said = f"the one on {REPO}/pull/9 is another review"

    assert main(["review", "7", "move"]) == 1
    assert said in capsys.readouterr().err
    assert main(["review", "7", "pass", _file(tmp_path, [])]) == 0
    assert said in capsys.readouterr().out

    [left] = host.reviews("issues/7")
    assert left.to_json() == on_issue.to_json()
    assert len(host.reviews("pull/9")[0].passes) == 2


def test_an_action_whose_move_fails_is_not_recorded(
    host: Host, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    host.put("issues/7", _review([BUG]))
    report = _file(tmp_path, [BUG])

    def refused(args: Sequence[str], repo: str | None = None) -> str:
        if "DELETE" in args:
            raise gh.GhError("HTTP 502")
        return host.run(args, repo)

    monkeypatch.setattr(gh, "run", refused)
    for _ in range(2):
        assert main(["review", "7", "pass", report]) == 1
        assert len(host.reviews("pull/9")[0].passes) == 1
        assert len(host.reviews("issues/7")) == 1

    monkeypatch.setattr(gh, "run", host.run)
    assert main(["review", "7", "pass", report]) == 0
    [review] = host.reviews("pull/9")
    assert (len(review.passes), len(review.findings)) == (2, 2)
    assert host.comments["issues/7"] == []


def test_only_the_users_own_review_is_read(host: Host) -> None:
    host.put("issues/7", _review([BUG]), mine=False)
    host.put("pull/9", _review([BUG]), mine=False)

    item = issue_of(host._issue("7"))
    assert load(item, pull_request(7, item, GitHub(None)), None) == Review()


@pytest.mark.parametrize("place", ["pull/9", "issues/7"])
def test_show_says_where_the_review_stands_without_printing_it(
    host: Host, capsys: pytest.CaptureFixture[str], place: str
) -> None:
    host.put(place, _review([BUG]))
    host._post("issues/7", "A question?")

    assert main(["show", "7", "--json"]) == 0
    found = json.loads(capsys.readouterr().out)
    assert found["pull_request"] == f"{REPO}/pull/9"
    assert found["review"] == "In progress, pass 1: F1 to settle."
    assert [c["body"] for c in found["comments"]] == ["A question?"]


def test_show_gives_the_pull_request_in_one_line(
    host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["show", "7"]) == 0
    out = capsys.readouterr().out
    assert f"pull request: {REPO}/pull/9\nreview: Not reviewed yet.\n" in out


def test_a_comment_that_quotes_the_marker_is_not_the_review(
    host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    host.put("pull/9", _review([BUG]))
    host._post("pull/9", f"The marker `{MARKER}` must stay.")

    assert main(["review", "7"]) == 0
    assert "F1 major · Off by one → open" in capsys.readouterr().out


def test_show_prints_someone_elses_review_without_its_state(
    host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    host.put("issues/7", _review([BUG]), mine=False)

    assert main(["show", "7"]) == 0

    out = capsys.readouterr().out
    assert "review: Not reviewed yet." in out
    assert "Comments: 1" in out
    assert "Off by one" in out
    assert "review-state" not in out


def test_show_gives_the_issue_when_its_review_cannot_be_read(
    host: Host, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    host._post("pull/9", f"{MARKER}\n## Review")
    assert main(["show", "7"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("#7 Trips (open)")
    assert f"pull request: {REPO}/pull/9\n" in out
    assert "review: cannot be read, the review comment has lost its state" in out

    def refused(args: Sequence[str], repo: str | None = None) -> str:
        if list(args[:2]) == ["pr", "view"]:
            raise gh.GhError("HTTP 502")
        return host.run(args, repo)

    monkeypatch.setattr(gh, "run", refused)
    assert main(["show", "7"]) == 0
    assert "review: cannot be read, HTTP 502" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("merged", "places", "said"),
    [
        (9, {"pull/9": [BUG]}, "not reviewed clean: F1 open"),
        (9, {"issues/7": [BUG]}, "not reviewed clean: F1 open"),
        (9, {"pull/9": [BUG], "pull/12": []}, "not reviewed clean: F1 open"),
        (9, {"pull/9": [], "pull/12": [BUG]}, "not accepted"),
        (9, {"pull/12": [BUG]}, "not reviewed clean: no pass, on PR #9"),
        (9, {}, "not reviewed clean: no pass, on PR #9"),
        (12, {"pull/9": [], "pull/12": [BUG]}, "not reviewed clean: F1 open"),
        (12, {"pull/9": [BUG], "pull/12": []}, "not accepted"),
    ],
)
def test_the_merge_waits_for_the_review_of_the_pull_request_it_merges(
    host: Host,
    capsys: pytest.CaptureFixture[str],
    merged: int,
    places: dict[str, Any],
    said: str,
) -> None:
    host.pulls[12] = {"state": "OPEN", "mergedAt": None}
    for place, report in places.items():
        host.put(place, _review(report))

    assert main(["merge", "7", "--pr", str(merged)]) == 1

    assert f"#7 is {said}" in capsys.readouterr().err


def test_a_pass_run_in_a_branch_holds_the_merge_of_that_branch(
    host: Host, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    host.pulls[12] = {"state": "OPEN", "mergedAt": None}

    assert main(["review", "7", "pass", _file(tmp_path, [BUG])]) == 0
    assert host.comments.get("pull/12") is None
    assert f"pull request: {REPO}/pull/9\n" in capsys.readouterr().out
    assert main(["merge", "7"]) == 1
    said = "#7 is not reviewed clean: F1 open, on PR #9 (pacenotes review 7, run on its"
    assert f"{said} branch trips;" in capsys.readouterr().err


def test_a_shared_review_is_made_against_every_issue(
    host: Host, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    empty = _file(tmp_path, [])

    assert main(["review", "8", "brief", empty, "--commit", f"{BASE}...{HEAD}"]) == 0

    out = capsys.readouterr().out
    assert "`trips` of issue #8 and issue #7, in the checkout" in out
    show = f"{program()} show"
    assert (
        f"- The spec: `{show} 8 --comments none` and `{show} 7 --comments none` "
        "(the body"
    ) in out


@pytest.mark.parametrize(
    ("sizes", "level"),
    [
        ({7: "XS", 8: "L"}, "high"),
        ({7: "L", 8: "XS"}, "high"),
        ({7: "XS", 8: "S"}, "medium"),
        ({7: "XS", 8: None}, "high"),
    ],
)
def test_a_shared_review_takes_the_level_of_the_largest_issue(
    host: Host,
    capsys: pytest.CaptureFixture[str],
    sizes: dict[int, str | None],
    level: str,
) -> None:
    host.sizes = sizes

    assert main(["review", "7"]) == 0
    assert f'args "{level} --include-nits' in capsys.readouterr().out


@pytest.mark.parametrize(
    "state",
    [
        "{",
        "[]",
        "null",
        '{"findings": [{"id": "F1"}]}',
        '{"findings": [{"severity": "new", "title": "A"}]}',
        '{"passes": [{"number": 1, "later": true}]}',
        '{"opened": {"head": "a"}}',
    ],
)
def test_a_state_that_cannot_be_read_is_said(
    host: Host, capsys: pytest.CaptureFixture[str], state: str
) -> None:
    host._post("pull/9", f"{MARKER}\n<!-- pacenotes:review-state {state} -->")

    assert main(["show", "7"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("#7 Trips (open)")
    assert "review: cannot be read, the state of the review comment" in out

    assert main(["merge", "7"]) == 1
    assert "the state of the review comment cannot be read" in capsys.readouterr().err


PENDING = "- [ ] <!-- pacenotes:ac AC-1 --> **AC-1** When it runs, then it ends."
VERIFIED = "- [x] <!-- pacenotes:ac AC-1 --> **AC-1** When it runs, then it ends."
NIT = {**BUG, "criticality": "minor", "title": "Typo"}


def _fixed(review: Review) -> Review:
    review.fix("F1", "c" * 40, test="t::a")
    return review


@pytest.mark.parametrize(
    ("state", "status", "review", "criteria", "said"),
    [
        ("CLOSED", "doing", None, VERIFIED, "nothing, the issue is closed"),
        ("OPEN", "blocked", None, VERIFIED, "nothing until it is unblocked"),
        ("OPEN", "refine", None, VERIFIED, "refine, not specified yet"),
        ("OPEN", None, None, VERIFIED, "refine, not specified yet"),
        ("OPEN", "ready", [[]], VERIFIED, "implement, ready to build"),
        ("OPEN", "doing", None, VERIFIED, "implement, not reviewed yet"),
        ("OPEN", "doing", [[BUG]], VERIFIED, "review, F1 open"),
        ("OPEN", "doing", [[NIT]], VERIFIED, "review, F1 to settle"),
        (
            "OPEN",
            "doing",
            "fixed",
            VERIFIED,
            "review, F1 fixed, not reviewed again",
        ),
        ("OPEN", "doing", [[]], PENDING, "verify, AC-1 pending"),
        ("OPEN", "doing", [[]], "", "verify, no acceptance criteria"),
        ("OPEN", "doing", [[]], VERIFIED, "merge, reviewed clean and accepted"),
    ],
)
def test_show_ends_with_the_step_of_the_first_case_that_holds(
    host: Host,
    capsys: pytest.CaptureFixture[str],
    state: str,
    status: str | None,
    review: Any,
    criteria: str,
    said: str,
) -> None:
    host.state, host.status, host.acceptance = state, status, criteria
    if review == "fixed":
        host.put("pull/9", _fixed(_review([BUG])))
    elif review is not None:
        host.put("pull/9", _review(*review))

    assert main(["show", "7", "--comments", "none"]) == 0
    assert capsys.readouterr().out.endswith(f"\nnext: {said}\n")

    assert main(["show", "7", "--json"]) == 0
    skill, _, why = said.partition(", ")
    if skill not in SKILLS:
        skill, why = "", said
    assert json.loads(capsys.readouterr().out)["next"] == {
        "skill": skill or None,
        "why": why,
    }


@pytest.mark.parametrize("other", [NIT, {**BUG, "pre_existing": True}])
def test_show_settles_open_findings_before_reviewing_a_fix(
    host: Host, capsys: pytest.CaptureFixture[str], other: dict[str, Any]
) -> None:
    host.status, host.acceptance = "doing", VERIFIED
    host.put("pull/9", _fixed(_review([BUG, other])))

    assert main(["show", "7"]) == 0
    assert capsys.readouterr().out.endswith("\nnext: review, F2 to settle\n")
    assert main(["show", "7", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["next"]["why"] == "F2 to settle"


def test_show_cannot_tell_the_step_when_the_review_cannot_be_read(
    host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    host.status, host.acceptance = "doing", VERIFIED
    host._post("pull/9", f"{MARKER}\n## Review")

    assert main(["show", "7"]) == 0

    out = capsys.readouterr().out
    assert out.startswith("#7 Trips (open)")
    assert out.endswith("\nnext: cannot tell, the review cannot be read\n")


def test_show_sends_a_first_pass_under_way_to_the_review(
    host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    host.status, host.acceptance = "doing", VERIFIED
    review = Review()
    review.open_pass(HEAD, BASE, BASE, [], branch="trips")
    host.put("pull/9", review)

    assert main(["show", "7"]) == 0

    assert capsys.readouterr().out.endswith("\nnext: review, pass 1 under way\n")


def _reopened() -> Review:
    review = _review([BUG])
    review.fix("F1", "c" * 40, test="tests/test_a.py::test_last")
    report = {"reopened": {"F1": "the first is skipped now."}, "findings": []}
    review.record("e" * 40, BASE, "2026-12-11 10:00", report)
    return review


def _refixed(review: Review) -> Review:
    review.fix("F1", "d" * 40, test="tests/test_a.py::test_last")
    return review


def _held(review: Review) -> Review:
    report = {"reopened": {}, "findings": []}
    review.record("f" * 40, BASE, "2026-12-11 11:00", report)
    return review


def _dismissed(review: Review) -> Review:
    review.settle(["F1"], DISMISSED, note="the first is counted by the caller.")
    return review


def _rule(tmp_path: Path, text: str = "Every item is counted once.\n- three") -> str:
    path = tmp_path / "rule.md"
    path.write_text(text)
    return str(path)


def test_check_prints_the_task_of_whoever_checks_a_reopened_fix(
    host: Host,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host.put("pull/9", _reopened())
    fake_git.on("merge-base", "--is-ancestor", "e" * 40, "HEAD")
    fake_git.on("status", "--porcelain", returns=" M src/count.py\n?? tests/t.py\n")
    before = json.dumps(host.comments, sort_keys=True)

    assert main(["review", "7", "check", "F1", "--rule", _rule(tmp_path)]) == 0

    task = capsys.readouterr().out
    assert (
        "The finding, F1 major: Off by one.\nThe last is skipped. Three. Two." in task
    )
    assert "pass 2 reopened it, because the first is skipped now." in task
    assert "Every item is counted once.\n- three\n" in task
    assert (
        f"all that changed since `{'e' * 40}`, the commit pass 2 read, committed or\n"
        f"not: `git diff {'e' * 40}` and `git status`, the new files it lists included"
    ) in task
    said = " ".join(task.split())
    assert "never change, stash, reset or check out anything there" in said
    assert "fails without" not in said
    assert (
        "The rules: the repository's `CLAUDE.md` and `AGENTS.md` files, those of the "
        "folders the change touches included."
    ) in said
    assert "Your last message, in English (en):" in task
    show = f"{program()} show"
    assert (
        f"The spec:\n`{show} 7 --comments none` and `{show} 8 --comments none`."
    ) in task
    assert json.dumps(host.comments, sort_keys=True) == before
    assert not [c for c in host.fake.calls if "PATCH" in c or "POST" in c]


def test_check_takes_a_reopened_fix_again_once_its_new_fix_is_recorded(
    host: Host,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host.put("pull/9", _refixed(_reopened()))
    fake_git.on("merge-base", "--is-ancestor", "e" * 40, "HEAD")
    fake_git.on("status", "--porcelain", returns=" M src/count.py\n")

    assert main(["review", "7", "check", "F1", "--rule", _rule(tmp_path)]) == 0

    task = capsys.readouterr().out
    assert "pass 2 reopened it, because the first is skipped now." in task
    assert f"`git diff {'e' * 40}` and `git status`" in task
    assert "git diff HEAD" not in task
    assert "a fix not committed yet" not in task


@pytest.mark.parametrize(
    ("make", "changes", "rule", "said"),
    [
        (lambda: _review([BUG]), " M a.py\n", "r", "F1 was never fixed"),
        (lambda: _fixed(_review([BUG])), " M a.py\n", "r", "F1 was never reopened"),
        (
            lambda: _held(_refixed(_reopened())),
            " M a.py\n",
            "r",
            "pass 3 found F1's fix to hold",
        ),
        (
            lambda: _held(_fixed(_review([BUG]))),
            " M a.py\n",
            "r",
            "pass 2 found F1's fix to hold",
        ),
        (lambda: _dismissed(_reopened()), " M a.py\n", "r", "F1 is dismissed"),
        (_reopened, "", "r", "nothing is changed since the last commit"),
        (_reopened, " M a.py\n", "  \n", "the rule's file is empty"),
    ],
)
def test_check_refuses_what_it_cannot_check(
    host: Host,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    make: Any,
    changes: str,
    rule: str,
    said: str,
) -> None:
    host.put("pull/9", make())
    fake_git.on("merge-base", "--is-ancestor")
    fake_git.on("status", "--porcelain", returns=changes)

    assert main(["review", "7", "check", "F1", "--rule", _rule(tmp_path, rule)]) == 1

    out, err = capsys.readouterr()
    assert out == ""
    assert said in err


@pytest.mark.parametrize("content", [None, "é".encode("latin-1")])
def test_check_without_its_rule_file_says_so(
    host: Host,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    content: bytes | None,
) -> None:
    host.put("pull/9", _reopened())
    rule = tmp_path / "rule.md"
    if content is not None:
        rule.write_bytes(content)

    assert main(["review", "7", "check", "F1", "--rule", str(rule)]) == 1

    said = "no such file" if content is None else "not UTF-8"
    assert capsys.readouterr().err == f"pacenotes: --rule {rule}: {said}\n"


def test_check_gives_why_the_latest_fix_did_not_hold(
    host: Host,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    review = _reopened()
    review.fix("F1", "d" * 40, test="tests/test_a.py::test_last")
    report = {"reopened": {"F1": "the last is counted twice now."}, "findings": []}
    review.record("f" * 40, BASE, "2026-12-11 11:00", report)
    host.put("pull/9", review)
    fake_git.on("merge-base", "--is-ancestor")
    fake_git.on("status", "--porcelain", returns=" M a.py\n")

    assert main(["review", "7", "check", "F1", "--rule", _rule(tmp_path)]) == 0

    assert "pass 3 reopened it, because the last is counted twice now." in (
        capsys.readouterr().out
    )


@pytest.mark.spawns
def test_a_new_file_alone_is_a_change_to_check(tmp_path: Path) -> None:
    _committed(tmp_path)
    assert not git.changed(tmp_path)

    (tmp_path / "test_a.py").write_text("t\n")
    assert git.changed(tmp_path)


def _committed(root: Path) -> None:
    author = ["-c", "user.name=t", "-c", "user.email=t@example.org"]
    git.run(["init", "--quiet"], root)
    (root / "src").mkdir()
    (root / "src" / "a.py").write_text("a\n")
    git.run(["add", "src"], root)
    git.run([*author, "commit", "--quiet", "--no-verify", "-m", "a"], root)


@pytest.mark.spawns
@pytest.mark.parametrize(
    ("here", "rule", "other", "is_changed"),
    [
        (".", "rule.md", None, False),
        ("src", "src/notes/rule.md", None, False),
        ("src", "docs/rule.md", None, False),
        ("src", "../outside/rule.md", None, False),
        ("src", "../outside/rule.md", "src/a.py", True),
        ("src", "src/notes/rule.md", "docs/b.md", True),
        (".", "src/a.py", None, False),
        ("src", "src/a.py", "src/b.py", True),
    ],
)
def test_the_rule_file_is_no_change_from_wherever_check_runs(
    tmp_path: Path, here: str, rule: str, other: str | None, is_changed: bool
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _committed(root)
    path = root / rule
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("the rule\n")
    if other is not None:
        (root / other).parent.mkdir(parents=True, exist_ok=True)
        (root / other).write_text("changed\n")

    assert git.changed(root / here, leaving=path) is is_changed


@pytest.mark.spawns
def test_a_rule_file_linked_from_outside_is_no_change(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _committed(root)
    (tmp_path / "rule.md").write_text("the rule\n")
    (root / "rule.md").symlink_to(tmp_path / "rule.md")

    assert not git.changed(root / "src", leaving=root / "rule.md")


def test_check_refuses_a_checkout_without_the_commit_reviewed(
    host: Host,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host.put("pull/9", _reopened())
    fake_git.on("merge-base", "--is-ancestor", fails="not an ancestor")
    fake_git.on("status", "--porcelain", returns=" M a.py\n")

    assert main(["review", "7", "check", "F1", "--rule", _rule(tmp_path)]) == 1

    out, err = capsys.readouterr()
    assert out == ""
    assert "does not hold `eeeeeee`, which pass 2 read" in err


def test_check_takes_the_rule_file_for_no_change(
    host: Host,
    fake_git: FakeGit,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host.put("pull/9", _reopened())
    monkeypatch.chdir(tmp_path)
    fake_git.on("merge-base", "--is-ancestor")
    fake_git.on("status", "--porcelain", returns="?? rule.md\0")
    fake_git.on("rev-parse", "--show-toplevel", returns=f"{tmp_path}\n")

    assert main(["review", "7", "check", "F1", "--rule", _rule(tmp_path)]) == 1

    assert "nothing is changed since the last commit" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("assistant", "told"), [([], ""), (["--assistant", "codex"], " --assistant codex")]
)
def test_a_check_task_runs_the_cli_for_the_assistant_it_was_given_for(
    host: Host,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    assistant: list[str],
    told: str,
) -> None:
    host.put("pull/9", _reopened())
    fake_git.on("merge-base", "--is-ancestor", "e" * 40, "HEAD")
    fake_git.on("status", "--porcelain", returns=" M src/count.py\n")

    rule = _rule(tmp_path)
    assert main([*assistant, "review", "7", "check", "F1", "--rule", rule]) == 0

    assert f"`{program()}{told} show 7 --comments none`" in capsys.readouterr().out
