"""What waits on the user upstream, and their answers there, through the host a fork's
checkout is given, on GitHub and on GitLab."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from pacenotes import gh, github, hosts
from pacenotes.cli import main
from pacenotes.commands import follow

from . import test_contribution as contributing
from .conftest import FakeGh, FakeGlab

pytestmark = [pytest.mark.spawns, pytest.mark.real_host]

UP, FORK = contributing.UP, contributing.FORK
HOME = f"https://github.com/{UP}"
fork = contributing.fork
Run = Callable[..., tuple[int, str, str]]


def at(hour: int, day: int = 10) -> str:
    return f"2026-12-{day:02d}T{hour:02d}:00:00Z"


@pytest.fixture(autouse=True)
def noon(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(follow, "now", lambda: at(12, 20))
    monkeypatch.setattr(time, "sleep", lambda seconds: None)


@pytest.fixture
def run(capsys: pytest.CaptureFixture[str]) -> Run:
    def called(*argv: str) -> tuple[int, str, str]:
        code = main(list(argv))
        shown = capsys.readouterr()
        return code, shown.out, shown.err

    return called


def _lines(out: str) -> list[str]:
    """What waits, without the line that gives the time of the next pass."""
    return [line for line in out.splitlines() if "next pass:" not in line]


# GitHub


@dataclass
class There:
    """Upstream on GitHub: its issues and pull requests, each answer cut in pages of
    `size`, and the calls it got."""

    fake: FakeGh
    items: dict[int, dict[str, Any]] = field(default_factory=dict)
    size: int = 100
    searched: list[str] = field(default_factory=list)
    mutated: list[dict[str, str]] = field(default_factory=list)
    unread: set[int] = field(default_factory=set)
    mergeable: list[str] = field(default_factory=list)
    reply_state: str = "SUBMITTED"
    named: str = UP
    total: int = 0
    topics: dict[int, dict[str, Any]] = field(default_factory=dict)
    commented: set[int] = field(default_factory=set)
    torn: set[str] = field(default_factory=set)
    no_topics: str = ""

    def add(self, number: int, kind: str = "PullRequest", **more: Any) -> None:
        page = "pull" if kind == "PullRequest" else "issues"
        item = {
            "__typename": kind,
            "title": f"Title {number}",
            "url": f"{HOME}/{page}/{number}",
            "state": "OPEN",
            "closedAt": None,
            "viewerDidAuthor": True,
            "comments": [],
        }
        if kind == "PullRequest":
            item |= {
                "mergeable": "MERGEABLE",
                "reviews": [],
                "reviewThreads": [],
                "timelineItems": {"nodes": []},
                "commits": {"nodes": []},
            }
        self.items[number] = {**item, **more}

    def discuss(self, number: int, *comments: dict[str, Any], **more: Any) -> None:
        self.topics[number] = {
            "__typename": "Discussion",
            "title": f"Title {number}",
            "url": f"{HOME}/discussions/{number}",
            "state": "OPEN",
            "closedAt": None,
            "viewerDidAuthor": True,
            "comments": list(comments),
            **more,
        }

    def _page(self, nodes: list[Any], after: str) -> dict[str, Any]:
        start = int(after or 0)
        end = min(start + self.size, len(nodes))
        info = {"hasNextPage": end < len(nodes), "endCursor": str(end) if nodes else ""}
        return {"nodes": nodes[start:end], "pageInfo": info}

    def _under(self, comment: dict[str, Any], after: str = "") -> dict[str, Any]:
        return {**comment, "replies": self._page(comment["replies"], after)}

    def _topic(self, query: str, given: dict[str, str]) -> Any:
        said = {
            remark["id"]: (number, comment, remark)
            for number, topic in self.topics.items()
            for comment in topic["comments"]
            for remark in (comment, *comment["replies"])
        }
        if query == github.REPLIES:
            if given["comment"] in self.torn:
                raise gh.GhError("HTTP 502")
            return {"node": self._under(said[given["comment"]][1], given["after"])}
        if query == github.TOPIC_OF:
            if given["thread"] not in said:
                return {"node": {}}
            number, comment, remark = said[given["thread"]]
            above = None if remark is comment else {"id": comment["id"]}
            topic = {"id": f"D{number}"}
            return {"node": {"id": remark["id"], "replyTo": above, "discussion": topic}}
        if query == github.REPLY_IN_TOPIC:
            text = Path(given["body"].removeprefix("@")).read_text(encoding="utf-8")
            self.mutated.append({**given, "body": text})
            url = f"{HOME}/discussions/3#discussioncomment-5"
            return {"addDiscussionComment": {"comment": {"url": url}}}
        number = int(given["number"])
        if number not in self.topics:
            raise gh.GhError(
                f"Could not resolve to a Discussion with the number of {number}."
            )
        if query == github.TOPIC_ID:
            return {"repository": {"discussion": {"id": f"D{number}"}}}
        assert query == github.TOPIC
        topic = self.topics[number]
        page = self._page(topic["comments"], given.get("after", ""))
        page["nodes"] = [self._under(comment) for comment in page["nodes"]]
        found = {**topic, "closed": topic["state"] != "OPEN", "comments": page}
        return {"repository": {"discussion": found}}

    def _found(self, search: str, topics: bool) -> list[int]:
        assert f"repo:{self.named} " in search
        self.searched.append(search)
        found = []
        for number, item in (self.topics if topics else self.items).items():
            mine = "author:@me" in search and (not topics or item["viewerDidAuthor"])
            if not (mine or ("commenter:@me" in search and number in self.commented)):
                continue
            since = re.search(r"closed:>=(\S+)", search)
            ended = item["state"] != "OPEN"
            if ended == bool(since) and (not since or item["closedAt"] >= since[1]):
                found.append(number)
        return found

    def _graphql(self, query: str, given: dict[str, str]) -> Any:
        if self.no_topics and "discussion" in query.lower():
            raise gh.GhError(self.no_topics)
        if query == github.UPSTREAM_NOW:
            return {"repository": {"nameWithOwner": self.named}}
        if query in (github.SEARCH, github.SEARCH_TOPICS):
            topics = query == github.SEARCH_TOPICS
            items = self.topics if topics else self.items
            nodes = [
                {"__typename": items[n]["__typename"], "number": n}
                for n in self._found(given["search"], topics)
            ]
            page = self._page(nodes, given.get("after", ""))
            return {"search": {"count": self.total or len(nodes), **page}}
        if query == github.MERGEABLE:
            pull = {"mergeable": self.mergeable.pop(0)}
            return {"repository": {"pullRequest": pull}}
        if query == github.THREAD_OF:
            pull = {"number": 9, "repository": {"nameWithOwner": UP}}
            known = given["thread"] == "T1"
            return {"node": {"pullRequest": pull} if known else None}
        if query == github.REPLY:
            text = Path(given["body"].removeprefix("@")).read_text(encoding="utf-8")
            self.mutated.append({**given, "body": text})
            url = f"{HOME}/pull/9#discussion_r5"
            comment = {"url": url, "state": self.reply_state}
            return {"addPullRequestReviewThreadReply": {"comment": comment}}
        if query != github.DISCUSSION:
            return self._topic(query, given)
        number = int(given["number"])
        if number in self.unread:
            raise gh.GhError("HTTP 502")
        item = dict(self.items[number])
        for part in ("comments", "reviews", "reviewThreads"):
            if part in item:
                item[part] = self._page(item[part], given.get(part, ""))
        found = {"issueOrPullRequest": item}
        return {"viewer": {"login": "me"}, "repository": found}

    def run(
        self, args: Sequence[str], repo: str | None = None, accept: Any = ()
    ) -> str:
        if list(args[:2]) != ["api", "graphql"]:
            return self.fake.run(args, repo, accept)
        self.fake.calls.append(list(args))
        given = dict(arg.split("=", 1) for arg in args if "=" in arg)
        return json.dumps({"data": self._graphql(given.pop("query"), given)})


def said(
    author: str, when: str, body: str = "Please rename it.", **more: Any
) -> dict[str, Any]:
    """A remark, the user's own for `me`; its address ends with its author and date."""
    return {
        "id": f"{author}-{when}",
        "url": f"{HOME}/pull/9#{author}-{when}",
        "body": body,
        "createdAt": when,
        "publishedAt": when,
        "viewerDidAuthor": author == "me",
        "authorAssociation": "NONE",
        "author": {"__typename": "User", "login": author},
        "reactionGroups": [{"viewerHasReacted": False}],
        **more,
    }


REACTED = {"reactionGroups": [{"viewerHasReacted": False}, {"viewerHasReacted": True}]}
MAINTAINER = {"authorAssociation": "MEMBER"}


def review(author: str, when: str, state: str, body: str = "") -> dict[str, Any]:
    more = {"state": state, "submittedAt": when, "authorCanPushToRepository": False}
    return said(author, when, body, **more)


def thread(id: str, *remarks: dict[str, Any], resolved: bool = False) -> dict[str, Any]:
    nodes = [{"state": "SUBMITTED", **remark} for remark in remarks]
    return {"id": id, "isResolved": resolved, "comments": {"nodes": nodes}}


def commit(when: str, author: str = "me", committer: str = "me") -> dict[str, Any]:
    def person(login: str) -> dict[str, Any]:
        return {"user": {"login": login} if login else None}

    people = {"author": person(author), "committer": person(committer)}
    return {"nodes": [{"commit": {"committedDate": when, **people}}]}


def forced(who: str, when: str) -> dict[str, Any]:
    nodes = [{"createdAt": when, "actor": {"login": who}}]
    return {"timelineItems": {"nodes": nodes}}


@pytest.fixture
def there(fork: Path, fake_gh: FakeGh, monkeypatch: pytest.MonkeyPatch) -> There:
    found = There(fake_gh)
    monkeypatch.setattr(gh, "run", found.run)
    fake_gh.on("pr", "checks", returns=[])
    return found


def _include(root: Path, *numbers: int) -> None:
    contributing._config(root, f"contribution: {{include: {list(numbers)}}}\n")


def test_what_others_said_last_waits_the_maintainers_first(
    there: There, run: Run
) -> None:
    there.add(9, comments=[said("me", at(8)), said("bob", at(9))])
    there.add(7, "Issue", comments=[said("ann", at(11), **MAINTAINER)])
    there.add(8, comments=[said("eve", at(10)), said("me", at(11))])

    code, out, _ = run("follow")

    where = f"{HOME}/pull/9"
    assert code == 0
    assert out.splitlines() == [
        f"#7 · comment · @ann (maintainer) · 10 d · Title 7 · {where}#ann-{at(11)}",
        f"PR #9 · comment · @bob · 10 d · Title 9 · {where}#bob-{at(9)}",
        "next pass: --since 2026-12-20T11:50:00Z",
    ]


def test_a_reaction_is_the_last_word_on_what_came_before_it(
    there: There, run: Run
) -> None:
    there.add(9, comments=[said("bob", at(8)), said("bob", at(9), **REACTED)])
    there.add(
        8, comments=[said("bob", at(8), **REACTED), said("eve", at(9), "Another.")]
    )

    _, out, _ = run("follow")

    assert [line.split(" · ")[2] for line in _lines(out)] == ["@eve"]


def test_nothing_waiting_is_one_line(there: There, run: Run) -> None:
    there.add(9, comments=[said("bob", at(8)), said("me", at(9))])

    assert run("follow") == (
        0,
        "nothing waits on you; next pass: --since 2026-12-20T11:50:00Z\n",
        f"contribution mode: upstream is {UP}, the fork is {FORK}\n",
    )


def test_the_review_comment_pacenotes_keeps_is_no_word_of_the_user(
    there: There, run: Run
) -> None:
    kept = said("me", at(9), "<!-- pacenotes:review -->\nclean")
    there.add(9, comments=[said("bob", at(8)), kept])

    assert "@bob" in run("follow")[1]


def test_a_push_answers_a_review_not_a_thread_nor_a_comment(
    there: There, run: Run
) -> None:
    there.add(
        9,
        comments=[said("bob", at(8))],
        reviews=[review("ann", at(9), "CHANGES_REQUESTED")],
        reviewThreads=[thread("T1", said("ann", at(9)))],
        commits=commit(at(10)),
    )

    _, out, _ = run("follow")

    assert [line.split(" · ")[1] for line in _lines(out)] == ["comment", "thread"]


@pytest.mark.parametrize(
    ("pushed", "answered"),
    [
        ({"commits": commit(at(8))}, False),
        ({"commits": commit(at(10), "ann", "ann")}, False),
        ({"commits": commit(at(10), "ann", "me")}, True),
        ({"commits": commit(at(10), "", "")}, True),
        ({"commits": commit(at(10), "", "web-flow")}, False),
        ({"commits": commit(at(10), "me", "web-flow")}, True),
        ({"commits": commit(at(10), "me", "")}, True),
        ({"commits": commit(at(10), "me", "ann")}, False),
        ({"commits": commit(at(10), "ann", "")}, False),
        ({"commits": commit(at(10), "me", "web-flow"), **forced("ann", at(11))}, False),
        ({"commits": commit(at(12), "me", "me"), **forced("ann", at(11))}, True),
        ({"viewerDidAuthor": False, "commits": commit(at(10))}, False),
        *((forced(who, at(10)), who == "me") for who in ("me", "ann")),
    ],
)
def test_the_push_that_answers_is_the_users_after_the_review_on_their_own(
    there: There, run: Run, pushed: dict[str, Any], answered: bool
) -> None:
    there.add(9, reviews=[review("ann", at(9), "CHANGES_REQUESTED")], **pushed)

    _, out, _ = run("follow")

    assert ("review: changes requested" not in out) is answered


def test_a_review_that_only_opens_threads_is_told_by_them(
    there: There, run: Run
) -> None:
    pending = review("ann", at(10), "PENDING", "Not sent.")
    there.add(
        9,
        reviews=[review("ann", at(9), "COMMENTED"), pending],
        reviewThreads=[
            thread("T1", said("me", at(8)), said("ann", at(9))),
            thread("T2", said("ann", at(9)), said("me", at(10))),
            thread("T3", said("ann", at(9)), resolved=True),
            thread("T4", said("ann", at(9), **REACTED)),
            thread("T5", said("ann", at(9)), said("me", at(10), state="PENDING")),
        ],
    )

    _, out, _ = run("follow", "--json")

    assert [r["thread"] for r in json.loads(out)["requests"]] == ["T1", "T5"]


def drafted(author: str, when: str, published: str) -> dict[str, Any]:
    return said(author, when) | {"publishedAt": published}


@pytest.mark.parametrize(
    ("remarks", "since", "waits"),
    [
        ([drafted("ann", at(9), at(11))], at(10), True),
        ([drafted("ann", at(9), at(11)), said("me", at(10))], at(8), True),
        ([drafted("ann", at(9), at(9))], at(10), False),
        ([said("ann", at(9)), drafted("me", at(8), at(10))], at(8), False),
    ],
)
def test_a_remark_drafted_in_a_review_is_dated_when_it_was_sent(
    there: There, run: Run, remarks: list[dict[str, Any]], since: str, waits: bool
) -> None:
    there.add(9, reviewThreads=[thread("T1", *remarks)])

    _, out, _ = run("follow", "--since", since)

    assert ("thread" in out) is waits


def test_a_review_is_dated_when_it_was_sent(there: There, run: Run) -> None:
    drafted = {"createdAt": at(8), "publishedAt": at(8)}
    there.add(
        9,
        comments=[said("me", at(9))],
        reviews=[review("ann", at(10), "APPROVED") | drafted],
    )

    assert "@ann" in run("follow", "--since", at(9))[1]


def test_failing_checks_and_a_conflict_of_ones_own_wait(there: There, run: Run) -> None:
    there.add(9, mergeable="UNKNOWN")
    there.mergeable = ["UNKNOWN", "CONFLICTING"]
    there.add(8, viewerDidAuthor=False, mergeable="CONFLICTING")
    failed = {"bucket": "fail", "link": "https://ci/1", "completedAt": at(9)}
    there.fake.on(
        *("pr", "checks", "9"),
        returns=[
            {"name": "tests", **failed},
            {"name": "lint", **failed, "completedAt": at(8)},
            {"name": "docs", "bucket": "pass", "completedAt": at(9)},
        ],
    )

    _, out, _ = run("follow")

    assert _lines(out) == [
        "PR #9 · checks: tests, lint · 10 d · Title 9 · https://ci/1",
        f"PR #9 · conflict · Title 9 · {HOME}/pull/9",
    ]
    assert not [c for c in there.fake.calls if c[:3] == ["pr", "checks", "8"]]


def test_a_check_with_no_end_has_no_date(there: There, run: Run) -> None:
    there.add(9)
    ended = {"bucket": "fail", "completedAt": "0001-01-01T00:00:00Z"}
    there.fake.on("pr", "checks", "9", returns=[{"name": "ci", **ended}])

    _, out, _ = run("follow", "--since", at(0, 19))

    assert _lines(out) == [f"PR #9 · checks: ci · Title 9 · {HOME}/pull/9"]


def test_since_keeps_what_is_newer_and_tells_what_ended(there: There, run: Run) -> None:
    there.add(9, comments=[said("bob", at(8)), said("eve", at(10))])
    there.add(8, state="MERGED", closedAt=at(11), comments=[said("ann", at(11))])
    there.add(7, "Issue", state="CLOSED", closedAt=at(10))
    there.add(6, state="MERGED", closedAt=at(8), comments=[said("ann", at(11))])

    _, out, _ = run("follow", "--since", "2026-12-10T11:00:00+02:00")

    assert [line.split(" · ")[:2] for line in _lines(out)] == [
        ["PR #9", "comment"],
        ["PR #8", "comment"],
        ["PR #8", "merged"],
        ["#7", "closed"],
    ]
    assert f"repo:{UP} is:closed closed:>={at(9)} author:@me" in there.searched


@pytest.mark.parametrize(("minute", "kept"), [("11:49", False), ("11:51", True)])
def test_the_next_pass_goes_back_over_what_a_late_answer_or_clock_would_hide(
    there: There, run: Run, minute: str, kept: bool
) -> None:
    there.add(9)
    after = json.loads(run("follow", "--json")[1])["next_since"]
    there.add(9, comments=[said("ann", f"2026-12-20T{minute}:00Z")])
    there.add(8, state="MERGED", closedAt=f"2026-12-20T{minute}:00Z")

    _, out, _ = run("follow", "--since", after)

    assert ("@ann" in out, "merged" in out) == (kept, kept)


def test_a_time_that_is_none_is_refused(there: There, run: Run) -> None:
    code, _, err = run("follow", "--since", "yesterday")

    assert code == 1
    assert "--since yesterday" in err


def test_a_bots_comment_is_left_out(there: There, run: Run) -> None:
    app = {"__typename": "Bot", "login": "coverage"}
    program = said("coverage", at(9), **REACTED) | {"author": app}
    there.add(
        9,
        comments=[
            said("bob", at(8)),
            program,
            said("k8s-ci-robot", at(10)),
            said("release_bot", at(10)),
            said("abbot", at(11)),
        ],
        reviewThreads=[thread("T1", program)],
    )

    _, out, _ = run("follow")

    assert [line.split(" · ")[2] for line in _lines(out)] == ["@bob", "@abbot"]


def test_someone_who_may_push_maintains_wherever_they_write(
    there: There, run: Run
) -> None:
    told = review("ann", at(9), "APPROVED") | {"authorCanPushToRepository": True}
    there.add(9, reviews=[told, review("me", at(10), "COMMENTED", "Thanks.")])
    there.add(7, "Issue", comments=[said("bob", at(8)), said("ann", at(9))])

    _, out, _ = run("follow")

    assert [line.split(" · ")[2] for line in _lines(out)] == [
        "@ann (maintainer)",
        "@bob",
    ]


@pytest.mark.parametrize("size", [1, 2, 3])
def test_every_page_is_read(there: There, run: Run, size: int) -> None:
    there.size = size
    for number in (7, 8, 9):
        there.add(
            number,
            comments=[said("bob", at(h)) for h in range(5)],
            reviews=[review("ann", at(9), "APPROVED")],
            reviewThreads=[thread(f"T{n}", said("eve", at(n))) for n in range(4)],
        )

    _, out, _ = run("follow", "--json")

    assert len(json.loads(out)["requests"]) == 3 * (5 + 1 + 4)


def test_what_is_not_read_is_told_never_as_nothing(there: There, run: Run) -> None:
    there.add(9, comments=[said("bob", at(8)), said("me", at(9))])
    there.add(8)
    there.unread = {8}

    code, out, err = run("follow", "--since", at(1))

    assert code == 1
    assert out == f"not everything could be read; next pass: --since {at(1)}\n"
    assert "PR #8 not read whole, HTTP 502" in err


def test_checks_and_a_conflict_not_told_are_unread(there: There, run: Run) -> None:
    there.add(9, mergeable="UNKNOWN", comments=[said("bob", at(8))])
    there.mergeable = ["UNKNOWN"] * 3
    there.fake.on("pr", "checks", "9", fails="HTTP 500")

    code, out, _ = run("follow", "--json")

    told = json.loads(out)
    assert code == 1
    assert [r["author"] for r in told["requests"]] == ["bob"]
    assert [u["why"] for u in told["unread"]] == [
        "GitHub does not say yet if it conflicts",
        "its checks: HTTP 500",
    ]
    assert told["next_since"] == ""


def test_a_search_the_host_cuts_is_refused(there: There, run: Run) -> None:
    there.add(9)
    there.total = 1001

    code, out, err = run("follow")

    assert (code, out) == (1, "")
    assert "stops at 1000 results" in err


def test_a_renamed_upstream_is_searched_by_its_present_name(
    there: There, run: Run
) -> None:
    there.named = "moved/now"
    there.add(9, comments=[said("bob", at(8))])

    assert "@bob" in run("follow")[1]


def test_those_included_are_followed_while_open(
    there: There, fork: Path, run: Run
) -> None:
    _include(fork, 5, 6)
    others = {"viewerDidAuthor": False, "comments": [said("bob", at(8))]}
    there.add(5, **others)
    there.add(6, **others, state="CLOSED", closedAt=at(9))
    there._found = lambda search, topics: []  # type: ignore[method-assign]

    _, out, _ = run("follow")

    assert [line.split(" · ")[0] for line in _lines(out)] == ["PR #5"]


def test_what_others_wrote_carries_no_control_sequence(there: There, run: Run) -> None:
    evil = "\x1b]0;owned\x07\x9b31m\u202eab\r\nc"
    there.add(9, title=evil, comments=[said("bob", at(8), evil)])

    plain = run("follow")[1]
    told = json.loads(run("follow", "--json")[1])["requests"][0]

    assert "]0;owned31mab c · https" in plain
    assert (told["title"], told["text"]) == ("]0;owned31mab\nc", "]0;owned31mab\nc")


def talk(first: dict[str, Any], *replies: dict[str, Any]) -> dict[str, Any]:
    """A comment of a Discussion with its replies."""
    said = [{"deletedAt": None, **remark} for remark in (first, *replies)]
    return {**said[0], "replies": said[1:]}


def test_a_comment_on_a_discussion_waits_with_the_rest(there: There, run: Run) -> None:
    there.add(9, comments=[said("bob", at(8))])
    there.discuss(3, talk(said("ann", at(9), **MAINTAINER)))

    code, out, _ = run("follow")

    ann = f"{HOME}/pull/9#ann-{at(9)}"
    assert code == 0
    assert _lines(out) == [
        f"discussion #3 · comment · @ann (maintainer) · 10 d · Title 3 · {ann}",
        f"PR #9 · comment · @bob · 10 d · Title 9 · {HOME}/pull/9#bob-{at(8)}",
    ]


def _waiting(run: Run) -> list[tuple[str, str, str]]:
    found = json.loads(run("follow", "--json")[1])["requests"]
    return [(r["thread"], r["kind"], r["text"]) for r in found]


def test_a_comment_of_the_user_answers_all_that_was_said_before_it(
    there: There, run: Run
) -> None:
    there.discuss(
        3,
        talk(said("ann", at(7)), said("bob", at(8))),
        talk(said("eve", at(8), "Old."), said("eve", at(10), "New.")),
        talk(said("me", at(9))),
    )

    assert _waiting(run) == [(f"eve-{at(8)}", "thread", "@eve: New.")]


@pytest.mark.parametrize(
    "answered",
    [
        talk(said("ann", at(7)), said("me", at(9))),
        talk(said("ann", at(7), **REACTED)),
        talk(said("ann", at(7)), said("bob", at(8), **REACTED)),
    ],
)
def test_a_reply_or_a_reaction_answers_its_conversation_alone(
    there: There, run: Run, answered: dict[str, Any]
) -> None:
    there.discuss(3, answered, talk(said("eve", at(6), "Why?")))

    assert _waiting(run) == [(f"eve-{at(6)}", "comment", "@eve: Why?")]


def test_every_reply_after_the_users_last_word_there_is_given(
    there: There, run: Run
) -> None:
    there.discuss(
        3,
        talk(
            said("me", at(6)),
            said("ann", at(7), "Read."),
            said("me", at(8)),
            said("ann", at(9), "One."),
            said("release_bot", at(9), "Beep."),
            said("bob", at(10), "Two."),
        ),
    )

    code, out, _ = run("follow", "--json")

    [request] = json.loads(out)["requests"]
    assert code == 0
    assert request["text"] == "@ann: One.\n\n@bob: Two."
    assert (request["thread"], request["author"]) == (f"me-{at(6)}", "bob")
    assert (request["discussion"], request["change_request"]) == (True, False)


def test_a_deleted_comment_says_nothing_and_keeps_its_replies(
    there: There, run: Run
) -> None:
    gone = {"deletedAt": at(11), "body": ""}
    there.discuss(
        3,
        talk(said("me", at(9), **gone), said("bob", at(8), "Still here.")),
        talk(said("ann", at(8), **gone)),
    )

    assert _waiting(run) == [(f"me-{at(9)}", "thread", "@bob: Still here.")]


def test_a_discussion_of_another_the_user_replied_in_is_followed(
    there: There, run: Run
) -> None:
    replied = talk(said("ann", at(7)), said("me", at(8)), said("ann", at(9)))
    there.discuss(3, replied, viewerDidAuthor=False)
    there.discuss(4, talk(said("ann", at(9))), viewerDidAuthor=False)
    there.commented = {3}

    _, out, _ = run("follow")

    assert [line.split(" · ")[0] for line in _lines(out)] == ["discussion #3"]


@pytest.mark.parametrize(
    ("mine", "said_there", "waits"),
    [
        (False, [], ["ann"]),
        (False, [talk(said("me", at(5)))], ["ann", "bob", "eve"]),
        (False, [talk(said("me", at(9, 11), deletedAt=at(10, 11)))], ["ann"]),
        (True, [], ["ann", "bob", "eve"]),
    ],
)
def test_in_the_discussion_of_another_only_ones_own_conversations_wait(
    there: There,
    run: Run,
    mine: bool,
    said_there: list[dict[str, Any]],
    waits: list[str],
) -> None:
    there.discuss(
        3,
        talk(said("ann", at(6)), said("me", at(7)), said("ann", at(8))),
        talk(said("bob", at(9))),
        talk(said("eve", at(6), **REACTED), said("eve", at(10))),
        *said_there,
        viewerDidAuthor=mine,
    )
    there.commented = {3}

    _, out, _ = run("follow", "--json")

    assert [r["author"] for r in json.loads(out)["requests"]] == waits


def test_a_discussion_closed_since_is_told_as_ended(there: There, run: Run) -> None:
    there.discuss(3, state="CLOSED", closedAt=at(11))
    there.discuss(4, state="CLOSED", closedAt=at(8))
    there.add(8, state="MERGED", closedAt=at(11))

    _, out, _ = run("follow", "--since", at(9))
    ended = json.loads(run("follow", "--json", "--since", at(9))[1])["ended"]

    assert _lines(out)[1] == (
        f"discussion #3 · closed · Title 3 · {HOME}/discussions/3"
    )
    assert [(e["number"], e["discussion"]) for e in ended] == [(8, False), (3, True)]


@pytest.mark.parametrize("size", [1, 2, 3])
def test_every_page_of_a_discussion_is_read(there: There, run: Run, size: int) -> None:
    there.size = size
    there.discuss(
        3,
        *(
            talk(
                said(f"p{n}", at(1)),
                *(said(f"p{n}", at(h), f"{h}") for h in range(2, 7)),
            )
            for n in range(5)
        ),
    )

    texts = [text for _, _, text in _waiting(run)]

    assert [text.count("@") for text in texts] == [6] * 5


def test_a_discussion_not_read_whole_is_told_as_unread(there: There, run: Run) -> None:
    there.size = 1
    long = talk(said("ann", at(7)), said("bob", at(8)), said("bob", at(9)))
    there.discuss(3, long)
    there.torn = {f"ann-{at(7)}"}

    code, out, err = run("follow")

    assert code == 1
    assert "nothing waits" not in out
    assert "discussion #3 not read whole, HTTP 502" in err


def test_a_failed_search_of_discussions_hides_nothing_else(
    there: There, run: Run
) -> None:
    there.add(9, comments=[said("bob", at(8))])
    there.add(8, state="MERGED", closedAt=at(11))
    there.discuss(3, talk(said("ann", at(9))))
    there.no_topics = "Field 'discussionCount' doesn't exist"

    code, out, err = run("follow", "--since", at(1))

    assert code == 1
    assert [line.split(" · ")[:2] for line in _lines(out)] == [
        ["PR #9", "comment"],
        ["PR #8", "merged"],
    ]
    assert f"not everything could be read; next pass: --since {at(1)}\n" in out
    assert f"Discussions not read whole, {there.no_topics}" in err


def test_a_search_of_discussions_the_host_cuts_is_unread(
    there: There, run: Run
) -> None:
    there.discuss(3)
    answer = there._graphql

    def cut(query: str, given: dict[str, str]) -> Any:
        there.total = 1001 if query == github.SEARCH_TOPICS else 0
        return answer(query, given)

    there._graphql = cut  # type: ignore[method-assign]

    code, out, _ = run("follow", "--json")

    [unread] = json.loads(out)["unread"]
    assert (code, unread["name"]) == (1, "Discussions")
    assert "stops at 1000 results" in unread["why"]


def _text(root: Path, text: str = "Done, see the last commit.\n") -> str:
    path = root / "reply.md"
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_a_reply_goes_upstream_as_it_is(there: There, fork: Path, run: Run) -> None:
    url = f"{HOME}/pull/9#issuecomment-3"
    posted = ("api", f"repos/{UP}/issues/9/comments")
    there.fake.on(*posted, returns={"html_url": url})

    assert run("reply", "9", "--body", _text(fork)) == (0, f"{url}\n", "")
    assert there.fake.body_files == ["Done, see the last commit.\n"]


@pytest.mark.parametrize("option", ["--pr", "--issue"])
@pytest.mark.parametrize("number", [9, 7])
def test_a_reply_to_the_other_kind_is_not_posted(
    there: There, fork: Path, run: Run, option: str, number: int
) -> None:
    about = {"pull_request": {"url": "x"}} if number == 9 else {}
    there.fake.on("api", f"repos/{UP}/issues/{number}", returns=about)
    posted = ("api", f"repos/{UP}/issues/{number}/comments")
    there.fake.on(*posted, returns={"html_url": HOME})

    code, _, _ = run("reply", str(number), option, "--body", _text(fork))

    right = (option == "--pr") == (number == 9)
    assert (code == 0, bool(there.fake.body_files)) == (right, right)


def test_a_reply_goes_in_its_thread(there: There, fork: Path, run: Run) -> None:
    code, out, _ = run("reply", "9", "--pr", "--thread", "T1", "--body", _text(fork))

    assert (code, out) == (0, f"{HOME}/pull/9#discussion_r5\n")
    assert there.mutated == [{"thread": "T1", "body": "Done, see the last commit.\n"}]


@pytest.mark.parametrize(("number", "id"), [("8", "T1"), ("9", "T2")])
def test_a_thread_of_another_pull_request_gets_nothing(
    there: There, fork: Path, run: Run, number: str, id: str
) -> None:
    code, _, err = run("reply", number, "--thread", id, "--body", _text(fork))

    assert (code, there.mutated) == (1, [])
    assert f"{id} is no review thread of PR #{number}" in err


def test_a_reply_left_in_a_review_not_submitted_is_told(
    there: There, fork: Path, run: Run
) -> None:
    there.reply_state = "PENDING"

    code, _, err = run("reply", "9", "--thread", "T1", "--body", _text(fork))

    assert code == 1
    assert "submit that review" in err


@pytest.mark.parametrize("id", [f"ann-{at(7)}", f"bob-{at(8)}"])
def test_a_reply_goes_under_the_comment_of_a_discussion(
    there: There, fork: Path, run: Run, id: str
) -> None:
    there.discuss(3, talk(said("ann", at(7)), said("bob", at(8))))

    sent = ("reply", "3", "--discussion", "--thread", id, "--body", _text(fork))

    assert run(*sent) == (0, f"{HOME}/discussions/3#discussioncomment-5\n", "")
    text = "Done, see the last commit.\n"
    assert there.mutated == [{"topic": "D3", "thread": f"ann-{at(7)}", "body": text}]


def test_a_reply_without_a_thread_is_a_comment_on_the_discussion(
    there: There, fork: Path, run: Run
) -> None:
    there.discuss(3)

    code, _, _ = run("reply", "3", "--discussion", "--body", _text(fork))

    text = "Done, see the last commit.\n"
    assert (code, there.mutated) == (0, [{"topic": "D3", "body": text}])


@pytest.mark.parametrize(
    ("number", "id", "told"),
    [
        ("4", f"ann-{at(7)}", "is no comment of discussion #4"),
        ("3", "T1", "T1 is no comment of discussion #3"),
        ("9", f"ann-{at(7)}", "Could not resolve to a Discussion"),
        ("9", "", "Could not resolve to a Discussion"),
    ],
)
def test_a_reply_elsewhere_than_the_discussion_posts_nothing(
    there: There, fork: Path, run: Run, number: str, id: str, told: str
) -> None:
    there.add(9)
    there.discuss(3, talk(said("ann", at(7))))
    there.discuss(4)

    named = ("reply", number, "--discussion", "--thread", id)
    code, out, err = run(*named, "--body", _text(fork))

    assert (code, out, there.mutated) == (1, "", [])
    assert told in err


@pytest.mark.parametrize("other", ["--pr", "--issue"])
def test_a_discussion_is_neither_an_issue_nor_a_pull_request(
    there: There, fork: Path, run: Run, other: str
) -> None:
    with pytest.raises(SystemExit):
        run("reply", "3", "--discussion", other, "--body", _text(fork))
    assert there.fake.calls == []


@pytest.mark.parametrize("text", [" \n", "x" * 262_145])
def test_a_text_the_host_would_not_take_is_not_sent(
    there: There, fork: Path, run: Run, text: str
) -> None:
    code, _, err = run("reply", "9", "--body", _text(fork, text))

    assert code == 1
    assert "--body" in err
    assert there.fake.calls == []


@pytest.mark.parametrize("argv", [["follow"], ["reply", "9", "--body", "reply.md"]])
@pytest.mark.parametrize(
    ("text", "told"),
    [
        ("contribution: {enabled: false}\n", "not in contribution mode"),
        ("host: files\n", "Files has no comments on issues"),
    ],
)
def test_out_of_contribution_mode_nothing_is_asked(
    there: There, fork: Path, run: Run, argv: list[str], text: str, told: str
) -> None:
    contributing._config(fork, text)
    _text(fork)

    code, out, err = run(*argv)

    assert (code, out) == (1, "")
    assert told in err
    assert there.fake.calls == []


# GitLab


@dataclass
class Project:
    """Upstream on GitLab: issue 7 and merge request 9 share no number, 5 is both's."""

    fake: FakeGlab
    base: str = f"projects/{UP.replace('/', '%2F')}"

    def item(self, kind: str, number: int, *notes: list[Any], **more: Any) -> None:
        page = "work_items" if kind == "issues" else kind
        item = {
            "iid": number,
            "title": f"Title {number}",
            "web_url": f"https://gitlab.com/{UP}/-/{page}/{number}",
            "state": "opened",
            "author": {"id": 1},
            "has_conflicts": False,
            "detailed_merge_status": "mergeable",
            **more,
        }
        self.fake.on("GET", f"{self.base}/{kind}/{number}", returns=item)
        path = f"{self.base}/{kind}/{number}/discussions"
        told = [{"id": f"d{n[0]['id']}", "notes": n} for n in notes]
        self.fake.on("GET", path, returns=told)
        self.listed[kind].append(item)

    listed: dict[str, list[Any]] = field(
        default_factory=lambda: {"issues": [], "merge_requests": []}
    )
    wrote: list[dict[str, Any]] = field(default_factory=list)


def note(id: int, who: int, when: str, body: str = "Why?", **more: Any) -> dict:
    names = {1: "me", 2: "ann", 3: "bob", 4: "project_1_bot_x"}
    author = {"id": who, "username": names[who]}
    return {"id": id, "author": author, "created_at": when, "body": body, **more}


@pytest.fixture
def project(
    fork: Path, fake_glab: FakeGlab, monkeypatch: pytest.MonkeyPatch
) -> Project:
    def reached(address: str) -> tuple[tuple[str, ...], str]:
        return ("gitlab.com",), "/".join(Path(address).parts[-2:])

    monkeypatch.setattr(hosts, "reached", reached)
    found = Project(fake_glab)
    about = {"id": 50, "web_url": f"https://gitlab.com/{UP}"}
    fake_glab.on("GET", found.base, returns=about)
    fake_glab.on("GET", "user", returns={"id": 1})
    for user in (2, 3, 4):
        fake_glab.on("GET", f"users/{user}", returns={"bot": user == 4})
        missing = {"fails": "404 Not found"} if user != 2 else {}
        member = f"{found.base}/members/all/{user}"
        fake_glab.on("GET", member, returns={"access_level": 30}, **missing)

    def listed(path: str) -> list[Any]:
        kind = urlsplit(path).path.rsplit("/", 1)[1]
        asked = parse_qs(urlsplit(path).query)
        mine = asked["scope"] == ["created_by_me"]
        return [
            item
            for item in found.listed[kind]
            if (
                item["author"]["id"] == 1
                if mine
                else str(item["iid"]) in asked["iids[]"]
            )
            and ("updated_after" in asked or item["state"] == "opened")
        ]

    def events(path: str) -> list[Any]:
        asked = parse_qs(urlsplit(path).query)
        page = int(asked["page"][0])
        return found.wrote[page - 1 : page] if asked["action"] == ["commented"] else []

    for kind in found.listed:
        fake_glab.on("GET", f"{found.base}/{kind}", returns=listed)
    fake_glab.on("GET", "users/1/events", returns=events)
    return found


def _wrote(kind: str, number: int, project: int = 50) -> dict[str, Any]:
    return {
        "project_id": project,
        "note": {"noteable_type": kind, "noteable_iid": number},
    }


def test_on_gitlab_what_waits_is_read_from_the_discussions(
    project: Project, run: Run
) -> None:
    settles = {"resolvable": True, "resolved": False}
    project.item(
        "merge_requests",
        9,
        [note(1, 2, at(8), "requested changes", system=True)],
        [note(2, 1, at(9), "added 2 commits\n\n<ul></ul>", system=True)],
        [note(3, 3, at(9), "approved this merge request", system=True)],
        [note(4, 2, at(8), **settles)],
        [note(5, 2, at(8), **settles), note(6, 1, at(9), **settles)],
        [note(7, 2, at(8), **settles | {"resolved": True})],
        [note(8, 4, at(10))],
        has_conflicts=True,
    )
    project.item("issues", 7, [note(20, 1, at(8))], [note(21, 3, at(10))])
    reactions = f"{project.base}/merge_requests/9/notes/4/award_emoji"
    project.fake.on("GET", reactions, returns=[{"user": {"id": 3}}])
    award = f"{project.base}/issues/7/notes/21/award_emoji"
    project.fake.on("GET", award, returns=[])

    code, out, _ = run("follow")

    home = f"https://gitlab.com/{UP}/-"
    request = f"{home}/merge_requests/9"
    assert code == 0
    assert _lines(out) == [
        f"MR !9 · thread · @ann (maintainer) · 10 d · Title 9 · {request}#note_4",
        f"MR !9 · review: approved · @bob · 10 d · Title 9 · {request}#note_3",
        f"#7 · comment · @bob · 10 d · Title 7 · {home}/work_items/7#note_21",
        f"MR !9 · conflict · Title 9 · {request}",
    ]

    project.fake.on("GET", award, returns=[{"user": {"id": 1}}])
    assert "#7 " not in run("follow")[1]


def test_on_gitlab_those_the_user_wrote_on_are_followed(
    project: Project, run: Run
) -> None:
    others = {"author": {"id": 2}}
    project.item("issues", 7, [note(20, 1, at(8))], [note(21, 1, at(9))], **others)
    project.item("issues", 6, [note(23, 1, at(9))], **others)
    project.item(
        "merge_requests",
        9,
        [note(22, 1, at(9))],
        **others,
        state="merged",
        merged_at="2026-12-10T12:30:00.000+02:00",
    )
    project.wrote = [
        _wrote("Issue", 6, project=51),
        _wrote("MergeRequest", 9),
        _wrote("WorkItem", 7),
    ]
    host = hosts.find(None)

    assert host.followed() == [(7, False)]
    assert host.followed(at(10)) == [(7, False), (9, True)]
    assert host.followed(at(11)) == [(7, False)]
    assert "MR !9 · merged" in run("follow", "--since", at(10))[1]


@pytest.mark.parametrize("kind", ["issues", "merge_requests"])
def test_on_gitlab_who_maintains_may_not_be_told(
    project: Project, run: Run, kind: str
) -> None:
    settles = {"resolvable": True, "resolved": False}
    project.item(kind, 7, [note(21, 2, at(9), **settles)])
    member = f"{project.base}/members/all/2"
    project.fake.on("GET", member, fails="403 Forbidden")
    award = f"{project.base}/{kind}/7/notes/21/award_emoji"
    project.fake.on("GET", award, returns=[])

    code, out, err = run("follow")

    assert (code, len(_lines(out))) == (0, 1)
    assert "does not say who maintains upstream" in err


def test_on_gitlab_an_answer_cut_short_is_unread(project: Project, run: Run) -> None:
    project.item("issues", 7)
    path = f"{project.base}/issues/7/discussions"
    project.fake.on("GET", path, returns=[{"id": "d1"}])

    code, out, err = run("follow")

    assert code == 1
    assert "nothing waits" not in out
    assert "#7 not read whole" in err


def test_on_gitlab_a_reply_says_which_of_the_two(
    project: Project, fork: Path, run: Run
) -> None:
    for kind, number in (("issues", 5), ("merge_requests", 5), ("issues", 7)):
        project.item(kind, number)
    project.fake.on("GET", f"{project.base}/merge_requests/7", fails="404 Not found")
    for path in ("issues/5", "merge_requests/5", "issues/7"):
        sent = f"{project.base}/{path}/notes"
        project.fake.on("POST", sent, returns={"id": 3})
    text = _text(fork)
    home = f"https://gitlab.com/{UP}/-"

    code, _, err = run("reply", "5", "--body", text)
    assert (code, "say which, --issue or --pr" in err) == (1, True)
    assert run("reply", "5", "--pr", "--body", text)[1] == (
        f"{home}/merge_requests/5#note_3\n"
    )
    assert run("reply", "5", "--issue", "--body", text)[1] == (
        f"{home}/issues/5#note_3\n"
    )
    assert run("reply", "7", "--body", text)[1] == f"{home}/issues/7#note_3\n"
    sent = [call for call in project.fake.calls if call[0] == "POST"]
    assert {call[2]["body"] for call in sent} == {"Done, see the last commit.\n"}


def test_on_gitlab_a_reply_goes_in_its_thread(
    project: Project, fork: Path, run: Run
) -> None:
    sent = f"{project.base}/merge_requests/9/discussions/d%2F4/notes"
    project.fake.on("POST", sent, returns={"id": 3})
    text = _text(fork)

    _, out, _ = run("reply", "9", "--thread", "d/4", "--body", text)
    code, _, err = run("reply", "9", "--issue", "--thread", "d4", "--body", text)

    assert out == f"https://gitlab.com/{UP}/-/merge_requests/9#note_3\n"
    assert (code, "not on an issue" in err) == (1, True)


def test_on_gitlab_a_reply_to_a_discussion_is_refused_by_name(
    project: Project, fork: Path, run: Run
) -> None:
    code, out, err = run("reply", "9", "--discussion", "--body", _text(fork))

    assert (code, out) == (1, "")
    assert (
        "GitLab has no Discussions, which `pacenotes reply --discussion` needs" in err
    )
    assert project.fake.calls == []
