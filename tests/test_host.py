"""The port to the git host: its tests, written once against the port and run against
each adapter, and what keeps the rest of pacenotes out of any host's own words."""

from __future__ import annotations

import inspect
import re
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, Protocol

import pytest

from pacenotes import github, host, proof
from pacenotes.cli import main
from pacenotes.host import CHANGE_REQUESTS, WAITS_ON, Host, Settings
from pacenotes.issues import Comment
from pacenotes.links import unlinked
from pacenotes.schema import Label
from tests.conftest import FakeGh, FakeGit

SOURCE = Path(github.__file__).parent
ADAPTERS = {"github.py", "gh.py"}
GITHUB_WORDS = re.compile(
    r"\bgh\.|from pacenotes import [^\n]*\bgh\b|pacenotes\.gh\b|`gh "
    r"|blockedBy|closedBy|stateReason|createdAt|closedAt|viewerDidAuthor"
    r"|nameWithOwner|headRefName|baseRefName|isCrossRepository|isDraft|mergedAt"
    r"|closingIssuesReferences|viewerMergeBodyText|graphql|\"default_branch\""
    r"|allow_\w+_merge|merge_commit_message|delete_branch_on_merge|PR_BODY"
    r"|/blob/|/issues/|/pull/|/commit/|#L\d|actions/runs|issuecomment"
)
# A closing line names an issue by its link as every host of issues writes it.
CLOSING_LINK = "https?://[^\\s,]+/issues/\\d+"
SHA = "a" * 40


class World(Protocol):
    """What a host holds, set in the port's words, and what was written to it."""

    def host(self) -> Host: ...

    def issue(
        self,
        number: int,
        *,
        title: str = "",
        labels: Sequence[Label] = (),
        body: str = "",
        state: str = "open",
        waits_on: Sequence[tuple[int, str]] = (),
        closed_by: Sequence[int] = (),
        comments: Sequence[Comment] = (),
    ) -> None: ...

    def labels(self, *labels: Label) -> None: ...

    def carrying(self, name: str, *issues: tuple[int, list[str]]) -> None: ...

    def commit(self, sha: str, there: bool) -> None: ...

    def run_link(self) -> str: ...

    def settings(self, settings: Settings) -> None: ...

    def change_request(
        self,
        number: int,
        *,
        head: str,
        state: str = "open",
        draft: bool = False,
        merged_at: str = "",
        from_fork: bool = False,
        body: str = "",
        closes: Sequence[int] = (),
        comments: Sequence[tuple[str, str, bool]] = (),
    ) -> None:
        """The change request, closing these issues of the repository and one of
        another, with these comments: author, body, whether the user's."""
        ...

    def merge_text(self, text: str) -> None: ...

    def written(self) -> list[tuple[Any, ...]]: ...


class GitHubWorld:
    URL = "https://github.com/o/r"

    def __init__(self, fake: FakeGh) -> None:
        self.fake = fake
        self.items: dict[int, dict[str, Any]] = {}
        self.pulls: dict[int, dict[str, Any]] = {}
        self.comment_urls: dict[str, str] = {}
        for prefix in (
            ("issue", "edit"),
            ("label", "create"),
            ("label", "edit"),
            ("label", "delete"),
            ("pr", "edit"),
            ("pr", "ready"),
            ("pr", "merge"),
            ("api",),
        ):
            fake.on(*prefix)

    def host(self) -> Host:
        return github.GitHub("o/r")

    def issue(
        self,
        number: int,
        *,
        title: str = "",
        labels: Sequence[Label] = (),
        body: str = "",
        state: str = "open",
        waits_on: Sequence[tuple[int, str]] = (),
        closed_by: Sequence[int] = (),
        comments: Sequence[Comment] = (),
    ) -> None:
        item = {
            "number": number,
            "title": title,
            "labels": [vars(label) for label in labels],
            "body": body,
            "state": state.upper(),
            "url": f"{self.URL}/issues/{number}",
            "createdAt": "2026-01-01T00:00:00Z",
            "blockedBy": {
                "nodes": [
                    {
                        "number": other,
                        "state": other_state.upper(),
                        "url": f"{self.URL}/issues/{other}",
                    }
                    for other, other_state in waits_on
                ]
            },
            "closedByPullRequestsReferences": [
                {"number": pull, "url": f"{self.URL}/pull/{pull}"} for pull in closed_by
            ],
            "comments": [
                {
                    "author": {"login": comment.author},
                    "createdAt": comment.created_at,
                    "body": comment.body,
                    "url": comment.url,
                    "viewerDidAuthor": comment.own,
                }
                for comment in comments
            ],
        }
        self.items[number] = item
        self.fake.on("issue", "view", str(number), returns=item)
        self.fake.on("issue", "list", returns=list(self.items.values()))
        self.fake.on("issue", "create", returns=f"{self.URL}/issues/{number}\n")

    def labels(self, *labels: Label) -> None:
        self.fake.on("label", "list", returns=[vars(label) for label in labels])

    def carrying(self, name: str, *issues: tuple[int, list[str]]) -> None:
        lines = "".join(
            f'{{"number": {n}, "labels": {list(names)!r}}}\n'.replace("'", '"')
            for n, names in issues
        )
        for state in ("open", "all"):
            path = f"repos/o/r/issues?labels={name}&state={state}&per_page=100"
            self.fake.on("api", path, returns=lines)

    def commit(self, sha: str, there: bool) -> None:
        path = f"repos/o/r/commits/{sha}"
        if there:
            self.fake.on("api", path, returns="")
        else:
            self.fake.on("api", path, fails="gh: Not Found (HTTP 404)")

    def run_link(self) -> str:
        return f"{self.URL}/actions/runs/123"

    def settings(self, settings: Settings) -> None:
        describing = {
            key: "PR_BODY" if method in settings.describing else "COMMIT_MESSAGES"
            for method, key in (
                ("squash", "squash_merge_commit_message"),
                ("merge", "merge_commit_message"),
            )
        }
        item = {
            "default_branch": settings.default_branch,
            "allow_squash_merge": "squash" in settings.methods,
            "allow_rebase_merge": "rebase" in settings.methods,
            "allow_merge_commit": "merge" in settings.methods,
            "delete_branch_on_merge": settings.deletes_merged,
            **describing,
        }
        self.fake.on("api", "repos/o/r", returns=item)

    def change_request(
        self,
        number: int,
        *,
        head: str,
        state: str = "open",
        draft: bool = False,
        merged_at: str = "",
        from_fork: bool = False,
        body: str = "",
        closes: Sequence[int] = (),
        comments: Sequence[tuple[str, str, bool]] = (),
    ) -> None:
        url = f"{self.URL}/pull/{number}"
        notes = []
        for index, (author, text, own) in enumerate(comments, start=number * 100):
            self.comment_urls[str(index)] = f"{url}#issuecomment-{index}"
            notes.append(
                {
                    "author": {"login": author},
                    "createdAt": "2026-01-01T00:00:00Z",
                    "body": text,
                    "url": f"{url}#issuecomment-{index}",
                    "viewerDidAuthor": own,
                }
            )
        item = {
            "id": f"PR_{number}",
            "number": number,
            "url": url,
            "state": state.upper(),
            "isDraft": draft,
            "mergedAt": merged_at or None,
            "baseRefName": "develop",
            "headRefName": head,
            "isCrossRepository": from_fork,
            "body": body,
            "comments": notes,
            "closingIssuesReferences": [
                {"number": n, "url": f"{self.URL}/issues/{n}"} for n in closes
            ]
            + [{"number": 99, "url": "https://github.com/other/r/issues/99"}],
        }
        self.pulls[number] = item
        self.fake.on("pr", "view", str(number), returns=item)
        for listed in ("open", "all"):
            found = [
                p
                for p in self.pulls.values()
                if p["headRefName"] == head
                and (listed == "all" or p["state"] == "OPEN")
            ]
            self.fake.on("pr", "list", "--head", head, "--state", listed, returns=found)
        self.fake.on("pr", "create", returns=f"{url}\n")
        self.fake.on("pr", "comment", returns=f"{url}#issuecomment-1\n")

    def merge_text(self, text: str) -> None:
        answer = {"data": {"node": {"viewerMergeBodyText": text}}}
        self.fake.on("api", "graphql", returns=answer)

    def written(self) -> list[tuple[Any, ...]]:
        found: list[tuple[Any, ...]] = []
        bodies = iter(self.fake.body_files)
        for call in self.fake.calls:
            match call:
                case ["issue", "edit", number, "--body-file", _, *_]:
                    found.append(("body", int(number), next(bodies)))
                case ["issue", "edit", number, option, names, *_]:
                    sign = "+" if option.startswith("--add") else "-"
                    what = "label" if option.endswith("label") else "wait"
                    found.append((what, int(number), sign, names.split(",")))
                case ["issue", "create", "--title", title, "--body-file", _, *rest]:
                    labels = rest[1].split(",") if rest[:1] == ["--label"] else []
                    found.append(("open", title, labels, next(bodies)))
                case ["label", "create", name, "--color", color, _, text, *_]:
                    found.append(("put", Label(name, color, text)))
                case ["label", "edit", old, "--name", name, _, color, _, text, *_]:
                    found.append(("rename", old, Label(name, color, text)))
                case ["label", "delete", name, *_]:
                    found.append(("delete", name))
                case ["api", path, "-f", given, *_] if path.endswith("/labels"):
                    number = int(path.split("/")[-2])
                    found.append(("give", number, given.split("=", 1)[1]))
                case ["pr", "create", "--draft", "--base", base, "--head", head, *rest]:
                    title = rest[rest.index("--title") + 1]
                    found.append(("open change", base, head, title, next(bodies)))
                case ["pr", "edit", number, *rest]:
                    title = (
                        rest[rest.index("--title") + 1] if "--title" in rest else None
                    )
                    body = next(bodies) if "--body-file" in rest else None
                    found.append(("edit change", int(number), title, body))
                case ["pr", "ready", number, *_]:
                    found.append(("ready", int(number)))
                case ["pr", "merge", number, method, *rest]:
                    message = next(bodies) if "--body-file" in rest else None
                    found.append(("merge", int(number), method[2:], message))
                case ["pr", "comment", number, *_]:
                    found.append(("comment", int(number), next(bodies)))
                case ["api", path, "-X", "PATCH", *_]:
                    where = self.comment_urls[path.rsplit("/", 1)[-1]]
                    found.append(("edit comment", where, next(bodies)))
                case ["api", path, "-X", "DELETE", *_]:
                    where = self.comment_urls[path.rsplit("/", 1)[-1]]
                    found.append(("delete comment", where))
        return found


@pytest.fixture(params=["github"])
def world(request: pytest.FixtureRequest, fake_gh: FakeGh) -> World:
    return GitHubWorld(fake_gh)


def test_an_issue_is_read_in_pacenotes_words(world: World) -> None:
    old = Label("P1", "b60205", "Priority: now")
    mine = Comment("me", "2026-02-03T04:05:06Z", "said", "https://h/c/1", True)
    theirs = Comment("you", "2026-02-04T04:05:06Z", "too", "https://h/c/2", False)
    world.issue(
        7,
        title="Inbox",
        labels=[Label("type:bug", "", ""), old],
        body="text\r\nmore",
        waits_on=[(2, "open"), (3, "closed")],
        closed_by=[9],
        comments=[mine, theirs],
    )

    found = world.host().issue(7, comments=True)

    assert (found.number, found.title, found.state) == (7, "Inbox", "open")
    assert found.labels == ("type:bug", "priority:high")
    assert [label.name for label in found.host_labels] == ["type:bug", "P1"]
    assert found.body == "text\nmore"
    assert (found.waits_on, found.blockers) == (("#2",), (2, 3))
    assert found.closed_by == (9,)
    assert found.comments == (mine, theirs)


def test_a_closed_issue_says_so(world: World) -> None:
    world.issue(4, state="closed")

    found = world.host().issue(4)

    assert (found.state, found.closed_as) == ("closed", "done")


def test_issues_are_listed_in_pacenotes_words(world: World) -> None:
    world.issue(1, title="One", labels=[Label("status:ready", "", "")])
    world.issue(2, title="Two", state="closed")

    found = world.host().issues(closed=True)

    assert [(i.number, i.title, i.state, i.status) for i in found] == [
        (1, "One", "open", "ready"),
        (2, "Two", "closed", None),
    ]


def test_an_issue_opened_gives_its_number_and_address(world: World) -> None:
    world.issue(12)

    opened = world.host().open_issue("Title", "Body", ["type:bug", "size:S"])

    assert opened.number == 12
    assert opened.url.endswith("12")
    assert world.written() == [("open", "Title", ["type:bug", "size:S"], "Body")]


def test_an_issue_is_written_label_wait_and_body(world: World) -> None:
    world.issue(5)
    host = world.host()

    host.label(5, add=["size:S"], remove=["size:M"])
    host.wait_on(5, add=[2, 3])
    host.wait_on(5, remove=[4])
    host.edit_body(5, "new text")

    assert world.written() == [
        ("label", 5, "+", ["size:S"]),
        ("label", 5, "-", ["size:M"]),
        ("wait", 5, "+", ["2", "3"]),
        ("wait", 5, "-", ["4"]),
        ("body", 5, "new text"),
    ]


def test_the_repositorys_labels_are_read_and_written(world: World) -> None:
    ours = Label("size:S", "c2e0c6", "One module")
    world.labels(ours, Label("area:ui", "000000", ""))
    world.carrying("old", (3, ["old", "bug"]))
    host = world.host()

    assert host.labels() == [ours, Label("area:ui", "000000", "")]
    assert host.carrying("old", closed=True, change_requests=True) == [
        (3, ["old", "bug"])
    ]
    host.put_label(ours)
    host.rename_label("small", ours)
    host.give_label(3, "size:S")
    host.delete_label("old")

    assert world.written() == [
        ("put", ours),
        ("rename", "small", ours),
        ("give", 3, "size:S"),
        ("delete", "old"),
    ]


def test_whether_a_commit_is_on_the_host(world: World) -> None:
    world.commit("b" * 40, there=True)
    world.commit("c" * 40, there=False)
    host = world.host()

    assert host.has_commit("b" * 40)
    assert not host.has_commit("c" * 40)


def test_a_link_into_the_code_reads_back_as_it_was_given(world: World) -> None:
    world.issue(1)
    host = world.host()
    addresses = host.links(host.issue(1).url)

    test = addresses.file(SHA, "tests/test_a.py", 3)
    line = proof.shown("tests/test_a.py::test_b", lambda path, name: test)
    code = f"[`src/app.py:3`]({addresses.file(SHA, 'src/app.py', 3)})"
    commit = f"[`{SHA[:7]}`]({addresses.commit(SHA)})"

    assert proof.given(line) == (proof.TEST, "tests/test_a.py::test_b")
    assert unlinked(f"{code} and {commit}", addresses.home) == (
        f"`src/app.py:3` and `{SHA[:7]}`"
    )
    assert addresses.compare(SHA, SHA) == ""
    assert addresses.compare(SHA, "b" * 40)
    assert addresses.is_run(world.run_link())
    assert not addresses.is_run(addresses.commit(SHA))


def test_the_repositorys_settings_are_read(world: World) -> None:
    every = Settings(
        "develop",
        methods=frozenset({"squash", "rebase", "merge"}),
        describing=frozenset({"squash", "merge"}),
        deletes_merged=True,
    )
    none = Settings("main")

    world.settings(every)
    assert world.host().settings() == every
    world.settings(none)
    assert world.host().settings() == none


def test_a_change_request_is_read_in_pacenotes_words(world: World) -> None:
    world.change_request(
        9,
        head="trips",
        state="merged",
        draft=True,
        merged_at="2026-02-02T00:00:00Z",
        body="text\r\nmore",
        closes=[7, 8],
        comments=[("me", "ours", True), ("you", "theirs", False)],
    )
    host = world.host()

    found = host.change_request(9)

    assert (found.number, found.state, found.draft, found.from_fork) == (
        9,
        "merged",
        True,
        False,
    )
    assert (found.merged_at, found.base, found.head) == (
        "2026-02-02T00:00:00Z",
        "develop",
        "trips",
    )
    assert found.url.endswith("9")
    assert found.body == "text\nmore"
    assert found.closes == (7, 8)
    assert [(c.author, c.body, c.own) for c in found.comments] == [
        ("me", "ours", True),
        ("you", "theirs", False),
    ]
    assert host.state(9) == "merged"


def test_the_change_requests_of_a_branch_fork_told_apart(world: World) -> None:
    world.change_request(9, head="trips", state="closed")
    world.change_request(12, head="trips")
    world.change_request(14, head="trips", from_fork=True)
    world.change_request(20, head="other")
    host = world.host()

    every = host.change_requests("trips", closed=True)
    opened = host.change_requests("trips")

    assert sorted((p.number, p.state, p.from_fork) for p in every) == [
        (9, "closed", False),
        (12, "open", False),
        (14, "open", True),
    ]
    assert sorted(p.number for p in opened) == [12, 14]


def test_a_change_request_is_opened_edited_made_ready_and_merged(
    world: World,
) -> None:
    world.change_request(9, head="trips")
    world.merge_text("Body.\r\n\r\nCo-authored-by: A <a@b.c>")
    host = world.host()

    opened = host.open_change_request("develop", "trips", "Title", "Body")
    host.edit_change_request(9, title="New")
    host.edit_change_request(9, body="Text")
    host.edit_change_request(9)
    host.mark_ready(9)
    message = host.merge_message(9, "squash")
    host.merge(9, "rebase")
    host.merge(9, "squash", "Message")

    assert (opened.number, opened.draft) == (9, True)
    assert opened.url.endswith("9")
    assert message == "Body.\n\nCo-authored-by: A <a@b.c>"
    assert world.written() == [
        ("open change", "develop", "trips", "Title", "Body"),
        ("edit change", 9, "New", None),
        ("edit change", 9, None, "Text"),
        ("ready", 9),
        ("merge", 9, "rebase", None),
        ("merge", 9, "squash", "Message"),
    ]


def test_the_users_comments_on_a_change_request(world: World) -> None:
    world.change_request(9, head="trips", comments=[("me", "ours", True)])
    host = world.host()
    [mine] = host.change_request(9).comments

    posted = host.comment(9, "New")
    host.edit_comment(mine, "Changed")
    host.delete_comment(mine)

    assert posted.startswith(host.change_request(9).url)
    assert world.written() == [
        ("comment", 9, "New"),
        ("edit comment", mine.url, "Changed"),
        ("delete comment", mine.url),
    ]


def _sources() -> Iterator[tuple[str, str]]:
    for path in sorted(SOURCE.rglob("*.py")):
        name = path.relative_to(SOURCE).as_posix()
        if name not in ADAPTERS:
            text = path.read_text(encoding="utf-8")
            yield (
                name,
                text.replace(CLOSING_LINK, "") if name == "description.py" else text,
            )


def test_no_code_outside_the_adapter_names_githubs_own_words() -> None:
    found = [
        f"{name}: {hit[0]}"
        for name, text in _sources()
        for hit in GITHUB_WORDS.finditer(text)
    ]

    assert found == []
    assert len(list(_sources())) > 30


def test_the_closing_link_is_the_one_github_word_left_out() -> None:
    assert CLOSING_LINK in (SOURCE / "description.py").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("lacking", "argv"),
    [
        (WAITS_ON, ["set", "5", "--blocked-by", "2"]),
        (WAITS_ON, ["set", "5", "--not-blocked-by", "2", "--kind", "bug"]),
        (WAITS_ON, ["new", "feature", "--title", "T", "--blocked-by", "2"]),
        (CHANGE_REQUESTS, ["pr", "5"]),
        (CHANGE_REQUESTS, ["review", "5"]),
        (CHANGE_REQUESTS, ["review", "5", "fix", "F1", "--commit", "abc1234"]),
        (CHANGE_REQUESTS, ["merge", "5"]),
    ],
)
def test_what_the_host_lacks_is_named_and_nothing_changes(
    fake_gh: FakeGh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    lacking: str,
    argv: list[str],
) -> None:
    class Lacking(github.GitHub):
        lacks = frozenset({lacking})

    monkeypatch.setattr(github, "GitHub", Lacking)

    assert main(argv) == 1

    assert f"GitHub has no {lacking}, which " in capsys.readouterr().err
    assert fake_gh.calls == []


def test_the_commands_reach_the_host_through_the_adapter_alone(
    fake_gh: FakeGh, fake_git: FakeGit, monkeypatch: pytest.MonkeyPatch
) -> None:
    callers: set[str] = set()
    answer = fake_gh.run

    def run(args: Sequence[str], repo: str | None = None) -> str:
        frame = next(
            f
            for f in inspect.stack()[1:]
            if f.frame.f_globals["__name__"] != "pacenotes.gh"
        )
        callers.add(frame.frame.f_globals["__name__"])
        return answer(args, repo)

    monkeypatch.setattr(github.gh, "run", run)
    world = GitHubWorld(fake_gh)
    world.issue(
        5, title="T", labels=[Label("type:bug", "", "")], body="b", closed_by=[9]
    )
    world.labels(Label("type:bug", "", ""))
    world.settings(Settings("develop", frozenset({"squash"}), frozenset({"squash"})))
    world.change_request(9, head="trips", body="Closes #5", closes=[5])
    world.merge_text("Body.")
    fake_gh.on("repo", "view", returns={"nameWithOwner": "o/r", "url": world.URL})
    fake_git.on()
    fake_git.on("branch", "--show-current", returns="trips\n")
    fake_git.on("rev-parse", returns=f"{SHA}\n")

    for argv in (
        ["next"],
        ["search", "inbox"],
        ["issues"],
        ["set", "5", "--size", "S", "--blocked-by", "2"],
        ["check", "5", "--all"],
        ["labels"],
        ["new", "bug", "--title", "T"],
        ["pr", "5", "--title", "T"],
        ["review", "5"],
        ["merge", "5", "--force"],
    ):
        main(argv)

    made = {tuple(call[:2]) for call in fake_gh.calls}
    assert {("pr", "list"), ("pr", "edit"), ("pr", "merge"), ("api", "graphql")} <= made
    assert callers == {"pacenotes.github"}


def test_a_host_error_is_said_by_the_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def failing(self: github.GitHub, number: int, *, comments: bool = False) -> None:
        raise host.HostError("the host is down")

    monkeypatch.setattr(github.GitHub, "issue", failing)

    assert main(["check", "5", "--all"]) == 1

    assert capsys.readouterr().err == "pacenotes: the host is down\n"
