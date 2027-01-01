"""Local change requests: those open on the fork alone, integrated, opened, published
and kept from upstream."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from pacenotes import git, github, gitlab, hosts, numbers
from pacenotes.cli import main
from pacenotes.upstream import Upstream

from .conftest import FakeGh, FakeGlab
from .test_integrate import FORK, LINES, UP, Fork, fork

__all__ = ["fork"]

pytestmark = [pytest.mark.spawns, pytest.mark.real_host]
OTHER = "you@example.org"


@dataclass
class Local:
    """The fork's own pull requests, over those of upstream in `fork`."""

    fork: Fork
    pulls: dict[int, dict[str, Any]] = field(default_factory=dict)

    def list(self) -> None:
        opened = [p for p in self.pulls.values() if p["state"] == "OPEN"]
        self.fork.gh.on("pr", "list", returns=opened, repo=FORK)
        for number, pull in self.pulls.items():
            self.fork.gh.on("pr", "view", str(number), returns=pull, repo=FORK)

    def add(self, number: int, branch: str, base: str = "main") -> None:
        """Opens one from that branch of the fork."""
        self.pulls[number] = {
            "number": number,
            "url": f"https://github.com/{FORK}/pull/{number}",
            "state": "OPEN",
            "isDraft": True,
            "baseRefName": base,
            "headRefName": branch,
            "isCrossRepository": False,
            "title": f"Keep {branch}",
            "body": "Why it is kept.",
        }
        self.list()

    def pull(
        self,
        number: int,
        name: str = "",
        text: str = "x\n",
        *,
        on: str = "main",
        base: str = "main",
        by: str = "t@example.org",
    ) -> str:
        """One open on the fork, of one commit, on branch `k<number>`."""
        seed, branch = self.fork.seed, f"k{number}"
        start = branch if number in self.pulls else on
        git.run(["switch", "--quiet", "--detach", start], seed)
        made = self.fork.commit(seed, name or f"k{number}.txt", text, by)
        self.at(branch, made)
        self.add(number, branch, base)
        return made

    def at(self, branch: str, commit: str) -> None:
        seed = self.fork.seed
        git.run(["branch", "--quiet", "-f", branch, commit], seed)
        ref = f"+{commit}:refs/heads/{branch}"
        git.run(["push", "--quiet", str(self.fork.me), ref], seed)

    def close(self, number: int) -> None:
        self.pulls[number]["state"] = "CLOSED"
        self.list()

    def switch(self, branch: str) -> None:
        git.run(["fetch", "--quiet", "--all"], self.fork.root)
        git.run(["switch", "--quiet", branch], self.fork.root)


@pytest.fixture
def local(fork: Fork) -> Local:
    made = Local(fork)
    made.list()
    return made


# Their numbers


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("12", 12),
        ("#12", 12),
        ("!12", 12),
        ("local-3", -3),
        ("#local-3", None),
        ("local-0", None),
        ("-3", None),
        ("", None),
    ],
)
def test_a_number_is_read_as_it_is_written(text: str, number: int | None) -> None:
    assert numbers.given(text) == number


# integrate


def test_local_ones_are_merged_between_upstream_s_and_the_fork_s_own(
    fork: Fork, local: Local
) -> None:
    fork.pull(12)
    local.pull(3)
    own = fork.commit(fork.root, "own.txt")
    git.run(["push", "--quiet", "origin", f"{own}:refs/heads/fork"], fork.root)

    fork.rebuild()

    assert fork.merges() == [
        "Merge b12 (#12) into integration",
        "Merge k3 (local-3) into integration",
        "Merge fork into integration",
    ]
    assert fork.show("k3.txt") == "x\n"


def test_each_goes_in_after_the_one_it_is_stacked_on(fork: Fork, local: Local) -> None:
    base = local.pull(3)
    git.run(["branch", "--quiet", "-f", "k3", base], fork.seed)
    fork.pull(12, on="k3")
    fork.pull(13)
    local.pull(4, on="b13")
    local.pull(2, on="k4", base="k4")

    fork.rebuild()

    order = [title.split()[1] for title in fork.merges()]
    assert sorted(order) == ["b12", "b13", "k2", "k3", "k4"]
    assert order.index("k3") < order.index("b12")
    assert order.index("b13") < order.index("k4") < order.index("k2")


@pytest.mark.parametrize("how", ["skip", "exclude"])
def test_one_left_out_takes_those_stacked_on_it(
    fork: Fork, local: Local, how: str
) -> None:
    fork.pull(3)
    local.pull(3)
    local.pull(4, on="k3", base="k3")
    if how == "exclude":
        fork.configure("exclude: [local-3]")
        fork.rebuild()
    else:
        assert fork.run() == 0, fork.told
        assert fork.run("--skip", "local-3") == 0, fork.told
        assert fork.run("--push") == 0, fork.told

    assert fork.merges() == ["Merge b3 (#3) into integration"]
    assert "local-4" in fork.told + fork.told_before

    assert fork.run() == 0
    assert "nothing changed, nothing to build" in fork.told


def test_the_same_number_upstream_is_left_out_by_its_own_name(
    fork: Fork, local: Local
) -> None:
    fork.pull(3)
    local.pull(3)
    fork.configure("exclude: [3]")

    fork.rebuild()

    assert fork.merges() == ["Merge k3 (local-3) into integration"]


def test_code_the_user_did_not_write_waits(fork: Fork, local: Local) -> None:
    fork.pull(3)
    made = local.pull(3, by=OTHER)

    told = fork.rebuild()

    assert fork.merges() == ["Merge b3 (#3) into integration"]
    assert f"--accept local-3@{made}" in told

    told = fork.rebuild("--accept", f"local-3@{made}")

    assert fork.merges()[1:] == ["Merge k3 (local-3) into integration"]
    assert fork.run() == 0
    assert "nothing changed, nothing to build" in fork.told


def test_what_was_accepted_stays_accepted_once_published(
    fork: Fork, local: Local
) -> None:
    made = local.pull(3, by=OTHER)
    fork.rebuild("--accept", f"local-3@{made}")

    publish(fork, local, 3, 20)
    fork.rebuild()

    assert fork.merges() == ["Merge k3 (#20) into integration"]


@pytest.mark.parametrize("included", [True, False])
def test_someone_else_s_branch_of_the_same_name_is_another(
    fork: Fork, local: Local, included: bool
) -> None:
    local.pull(3)
    fork.rebuild()
    local.close(3)
    made = fork.pull(20, mine=False)
    fork.pulls[20]["headRefName"] = "k3"
    fork.configure(f"include: [{20 if included else ''}]")

    told = fork.rebuild()

    assert fork.merges() == []
    assert (f"--accept 20@{made}" in told) == included


def test_a_finished_build_is_replaced_by_one_with_a_local_fix(
    fork: Fork, local: Local
) -> None:
    fork.upstream("text.txt", LINES)
    fork.pull(1, "text.txt", LINES.replace("five", "FIVE"))
    fork.pull(2, "text.txt", LINES.replace("five", "cinq"))
    assert fork.run() == 1
    fork.resolve(LINES.replace("five", "FIVE cinq"))
    assert fork.run("--continue") == 0, fork.told

    local.pull(3)
    assert fork.run() == 0, fork.told
    assert fork.run("--push") == 0, fork.told

    assert "Merge k3 (local-3) into integration" in fork.merges()
    assert "FIVE cinq" in (fork.show("text.txt") or "")


def test_a_finished_build_without_a_skipped_local_one_is_left(
    fork: Fork, local: Local
) -> None:
    fork.pull(1)
    local.pull(3)
    assert fork.run() == 0
    assert fork.run("--skip", "local-3") == 0, fork.told

    fork.pull(2)
    assert fork.run() == 1

    assert "a build is finished" in fork.told


@pytest.mark.parametrize("act", ["--continue", "--skip", "--abort", "--push"])
def test_a_build_an_earlier_version_left_goes_on(
    fork: Fork, local: Local, act: str
) -> None:
    fork.upstream("text.txt", LINES)
    fork.pull(1, "text.txt", LINES.replace("five", "FIVE"))
    fork.pull(2, "text.txt", LINES.replace("five", "cinq"))
    assert fork.run() == 1
    if act != "--skip":
        fork.resolve(LINES)
    if act == "--push":
        assert fork.run("--continue") == 0, fork.told
    file = fork.tree.parent / "state.json"
    state = json.loads(file.read_text("utf-8"))
    del state["moved"]
    file.write_text(json.dumps(state), encoding="utf-8")

    assert fork.run(act, *(["2"] if act == "--skip" else [])) == 0, fork.told


def publish(fork: Fork, local: Local, number: int, there: int) -> None:
    """Upstream has the local one now, which is closed."""
    commit = git.tip(f"refs/heads/k{number}", fork.me)
    local.close(number)
    ref = f"+{commit}:refs/pull/{there}/head"
    git.run(["push", "--quiet", str(fork.up), ref], fork.seed)
    fork.pulls[there] = {
        **local.pulls[number],
        "number": there,
        "state": "OPEN",
        "url": f"https://github.com/{UP}/pull/{there}",
        "headRepository": {"nameWithOwner": FORK},
        "mine": True,
    }


def test_a_branch_open_in_both_goes_in_once(fork: Fork, local: Local) -> None:
    fork.pull(12)
    local.at("b12", git.tip("refs/heads/b12", fork.seed))
    local.add(3, "b12")

    fork.rebuild()

    assert fork.merges() == ["Merge b12 (#12) into integration"]


def test_a_branch_that_gathers_others_is_none_of_them(fork: Fork, local: Local) -> None:
    local.pull(3)
    fork.rebuild()
    local.add(4, "integration")

    assert fork.run() == 0

    assert "nothing changed, nothing to build" in fork.told


def test_unreadable_local_ones_stop_the_build(fork: Fork, local: Local) -> None:
    fork.pull(12)
    local.pull(3)
    fork.rebuild()
    at = fork.there()
    fork.pull(13)
    fork.gh.on("pr", "list", fails="HTTP 502", repo=FORK)

    assert fork.run() == 1

    assert "HTTP 502" in fork.told
    assert (fork.here(), fork.there()) == (at, at)


def test_a_fork_that_takes_none_has_none(fork: Fork) -> None:
    there = {"full_name": FORK, "has_pull_requests": False}
    fork.gh.on("api", f"repos/{FORK}", returns=there)
    fork.gh.on("pr", "list", fails="none here", repo=FORK)
    fork.pull(12)

    fork.rebuild()

    assert fork.merges() == ["Merge b12 (#12) into integration"]


def test_nothing_changed_builds_nothing(fork: Fork, local: Local) -> None:
    fork.pull(12)
    local.pull(3)
    fork.rebuild()

    assert fork.run() == 0
    assert "nothing changed, nothing to build" in fork.told

    local.close(3)
    fork.rebuild()
    assert fork.merges() == ["Merge b12 (#12) into integration"]


def test_a_resolved_conflict_is_not_asked_again_once_published(
    fork: Fork, local: Local
) -> None:
    fork.upstream("text.txt", LINES)
    fork.pull(1, "text.txt", LINES.replace("five", "FIVE"))
    local.pull(3, "text.txt", LINES.replace("five", "cinq"))
    assert fork.run() == 1
    assert "stopped at k3 (local-3)" in fork.told
    assert "--skip local-3`" in fork.told
    fork.resolve(LINES.replace("five", "FIVE cinq"))
    assert fork.run("--continue") == 0, fork.told
    assert fork.run("--push") == 0

    publish(fork, local, 3, 20)
    fork.rebuild()

    assert fork.merges()[-1] == "Merge k3 (#20) into integration"
    assert "FIVE cinq" in (fork.show("text.txt") or "")


@pytest.mark.parametrize(
    "given", [("--skip", "fork-3"), ("--accept", "local-3@abc"), ("--accept", "3")]
)
def test_a_name_that_is_none_is_refused(
    fork: Fork, local: Local, given: tuple[str, str]
) -> None:
    local.pull(3)
    assert fork.run() == 0

    assert fork.run(*given) == 1

    assert "local-N" in fork.told


# pr --local


def _opens(fork: Fork, where: str, number: int, **fails: str) -> None:
    url = f"https://github.com/{where}/pull/{number}"
    if where == FORK:
        fork.gh.on("pr", "create", returns=f"{url}\n", repo=FORK, **fails)
        return
    made = {"number": number, "html_url": url}
    fork.gh.on("api", f"repos/{where}/pulls", returns=made, **fails)
    tree = f"repos/{where}/git/trees/main?recursive=1"
    fork.gh.on("api", tree, returns={"tree": [], "truncated": False})


def _text(fork: Fork, text: str) -> str:
    file = fork.root.parent / "text.md"
    file.write_text(text, encoding="utf-8")
    return str(file)


def _work(fork: Fork, branch: str = "keep") -> str:
    base = git.fetched_base("main", fork.root)
    git.run(["switch", "--quiet", "--no-track", "-c", branch, base], fork.root)
    return fork.commit(fork.root, "keep.txt")


def _written(fork: Fork, repo: str) -> list[list[str]]:
    """The calls that write to that repository."""
    acts = {"create", "edit", "close", "comment", "ready", "merge"}
    return [
        call
        for call in fork.gh.calls
        if ("-X" in call and call[1].startswith(f"repos/{repo}"))
        or (repo in call and acts & {*call[:2]})
    ]


def test_local_opens_on_the_fork_and_writes_nothing_upstream(
    fork: Fork, local: Local
) -> None:
    fork.upstream("later.txt")
    made = _work(fork)
    _opens(fork, FORK, 3)

    text = _text(fork, "Why it is kept.\n")
    code = fork.run("--local", "--title", "Keep it", "--body", text, command="pr")

    assert code == 0, fork.told
    assert "local-3 opened as a draft on the fork" in fork.told
    assert fork.there("keep") == made
    assert fork.there("main") == git.tip("refs/heads/main", fork.up)
    [sent] = _written(fork, FORK)
    assert sent[:4] == ["pr", "create", "--draft", "--base"]
    assert {"main", "keep", "Keep it"} <= {*sent}
    assert fork.gh.body_files == ["Why it is kept.\n"]
    assert _written(fork, UP) == []


def test_local_updates_the_one_open(fork: Fork, local: Local) -> None:
    local.pull(3)
    local.switch("k3")
    made = fork.commit(fork.root, "more.txt")
    fork.gh.on("pr", "edit")

    code = fork.run("--local", "--body", _text(fork, "Now.\n"), command="pr")

    assert code == 0, fork.told
    assert "local-3 pushed, body updated" in fork.told
    assert fork.there("k3") == made
    assert fork.gh.body_files == ["Now.\n"]
    assert _written(fork, UP) == []


def test_local_takes_its_title_from_the_issue(fork: Fork, local: Local) -> None:
    _work(fork)
    _opens(fork, FORK, 3)
    _opens(fork, UP, 20)
    url = f"https://github.com/{UP}/issues/7"
    found = {"number": 7, "title": "Trips", "state": "OPEN", "url": url, "labels": []}
    fork.gh.on("issue", "view", "7", returns=found)

    assert fork.run("7", "--local", command="pr") == 0, fork.told

    assert "Trips" in _written(fork, FORK)[0]
    assert fork.gh.body_files == [""]


@pytest.mark.parametrize(
    "text",
    [
        f"See {UP}#7.",
        f"See {UP.upper()}#7.",
        f"See https://github.com/{UP}/issues/7",
        f"See [it](https://github.com/{UP}/pull/7#discussion).",
    ],
)
@pytest.mark.parametrize("where", ["title", "body"])
def test_local_refuses_a_text_that_names_upstream(
    fork: Fork, local: Local, text: str, where: str
) -> None:
    _work(fork)
    given = ["--title", text if where == "title" else "Keep it"]
    given += ["--body", _text(fork, text if where == "body" else "Why.")]

    assert fork.run("--local", *given, command="pr") == 1

    assert "names nothing of upstream" in fork.told
    assert fork.there("keep") == ""
    assert _written(fork, FORK) == []


def test_local_refuses_a_commit_message_that_names_upstream(
    fork: Fork, local: Local
) -> None:
    _work(fork)
    amend = ["commit", "--quiet", "--amend", "-m"]
    git.run([*amend, f"fix: trips\n\nSee {UP}#7."], fork.root)
    _opens(fork, FORK, 3)

    assert fork.run("--local", "--title", "Keep it", command="pr") == 1
    assert f"names {UP}#7" in fork.told
    assert fork.there("keep") == ""

    git.run([*amend, "fix: trips, see #7"], fork.root)
    assert fork.run("--local", "--title", "Keep it", command="pr") == 0, fork.told


@pytest.mark.parametrize(
    "text", ["See #7.", f"See {FORK}#7.", f"See x{UP}#7.", f"The code of {UP}."]
)
def test_local_takes_a_text_that_names_none_of_it(
    fork: Fork, local: Local, text: str
) -> None:
    _work(fork)
    _opens(fork, FORK, 3)

    assert fork.run("--local", "--title", text, command="pr") == 0, fork.told


@pytest.mark.parametrize(
    ("case", "why"),
    [
        ("main", "no change of its own"),
        ("fork", "no change of its own"),
        ("stack/3-4", "never proposed itself"),
        ("integration", "gathers every open"),
        ("from it", "holds a merge of integration"),
        ("proposed", "proposed upstream already"),
        ("no title", "needs --title"),
        ("off", "turned off"),
    ],
)
def test_local_refuses_what_is_no_change_to_keep(
    fork: Fork, local: Local, case: str, why: str
) -> None:
    title = [] if case == "no title" else ["--title", "Keep it"]
    if case == "from it":
        fork.pull(12)
        fork.rebuild()
        git.run(["switch", "--quiet", "-c", "keep", "integration"], fork.root)
    elif case not in ("main", "integration"):
        _work(fork, case if case in ("fork", "stack/3-4") else "keep")
    elif case == "integration":
        _work(fork, case)
    if case == "proposed":
        fork.pull(12)
        fork.pulls[12]["headRefName"] = "keep"
    if case == "off":
        there = {"full_name": FORK, "has_pull_requests": False}
        fork.gh.on("api", f"repos/{FORK}", returns=there)

    assert fork.run("--local", *title, command="pr") == 1

    assert why in fork.told
    assert _written(fork, FORK) == []
    assert fork.there("keep") == ""


def test_local_says_a_default_branch_that_holds_its_own(
    fork: Fork, local: Local
) -> None:
    fork.upstream("later.txt")
    own = fork.commit(fork.root, "own.txt")
    git.run(["push", "--quiet", "origin", "main"], fork.root)
    _work(fork)
    _opens(fork, FORK, 3)

    assert fork.run("--local", "--title", "Keep it", command="pr") == 0, fork.told

    assert "main: holds 1 commit(s) upstream lacks, left as it is" in fork.told
    assert fork.there("main") == own


# The guard


def _proposes(fork: Fork, *args: str) -> int:
    url = f"https://github.com/{UP}/issues/7"
    found = {"number": 7, "title": "Trips", "state": "OPEN", "url": url, "labels": []}
    fork.gh.on("issue", "view", "7", returns={**found, "body": "Why."})
    fork.gh.on("pr", "close", repo=FORK)
    _opens(fork, UP, 20)
    return fork.run(*args, command="pr")


@pytest.mark.parametrize("case", ["its own", "on it", "a part of it"])
def test_pr_refuses_what_is_kept_on_the_fork(
    fork: Fork, local: Local, case: str
) -> None:
    first = local.pull(3)
    local.pull(3, "second.txt")
    local.switch("k3")
    if case != "its own":
        git.run(["switch", "--quiet", "-c", "feat"], fork.root)
    if case == "a part of it":
        git.run(["reset", "--quiet", "--hard", first], fork.root)
    elif case == "on it":
        fork.commit(fork.root, "feat.txt")

    assert _proposes(fork, "7", "--body", _text(fork, "Text.")) == 1

    assert "local-3" in fork.told
    assert "pacenotes pr --publish" in fork.told
    assert _written(fork, UP) == []
    assert fork.there("feat") == ""


@pytest.mark.parametrize("case", ["apart", "under it", "shown upstream"])
def test_pr_proposes_what_is_not(fork: Fork, local: Local, case: str) -> None:
    if case == "under it":
        _work(fork, "feat")
        git.run(["push", "--quiet", "origin", "feat"], fork.root)
        git.run(["fetch", "--quiet", str(fork.me), "feat:feat"], fork.seed)
        local.pull(3, on="feat", base="feat")
    elif case == "shown upstream":
        fork.pull(12)
        local.at("b12", git.tip("refs/heads/b12", fork.seed))
        local.pull(3, on="b12")
        local.switch("b12")
        git.run(["switch", "--quiet", "-c", "feat"], fork.root)
        fork.commit(fork.root, "feat.txt")
        fork.gh.on("pr", "list", "--head", returns=[], repo=UP)
    else:
        local.pull(3)
        _work(fork, "feat")

    assert _proposes(fork, "7", "--body", _text(fork, "Text.")) == 0, fork.told

    assert len(_written(fork, UP)) == 1


# pr --publish


def test_publish_opens_it_upstream_then_closes_the_local_one(
    fork: Fork, local: Local
) -> None:
    local.pull(3)
    local.switch("k3")

    assert _proposes(fork, "7", "--publish") == 0, fork.told

    assert "PR #20 opened as a draft, closing #7" in fork.told
    assert f"local-3 closed: https://github.com/{FORK}/pull/3" in fork.told
    [sent] = _written(fork, UP)
    assert "title=Keep k3" in sent
    assert fork.gh.body_files[0].startswith("Why it is kept.")
    assert "Closes #7" in fork.gh.body_files[0]
    assert _written(fork, FORK) == [["pr", "close", "3", "--repo", FORK]]
    calls = fork.gh.calls
    assert calls.index(sent) < calls.index(_written(fork, FORK)[0])


def test_publish_takes_the_text_given_and_no_issue(fork: Fork, local: Local) -> None:
    local.pull(3)
    local.switch("k3")
    given = ["--title", "Trips", "--body", _text(fork, "For them.")]

    assert _proposes(fork, "--publish", *given) == 0, fork.told

    assert "title=Trips" in _written(fork, UP)[0]
    assert "For them." in fork.gh.body_files[0]
    assert "Closes" not in fork.gh.body_files[0]


def test_one_not_opened_upstream_stays_open_here(fork: Fork, local: Local) -> None:
    local.pull(3)
    local.switch("k3")
    fork.gh.on("pr", "close", repo=FORK)
    _opens(fork, UP, 20, fails="HTTP 500")

    assert fork.run("--publish", command="pr") == 1

    assert "HTTP 500" in fork.told
    assert _written(fork, FORK) == []


@pytest.mark.parametrize("case", ["target", "commits", "moved since"])
def test_publish_refuses_one_stacked_on_another(
    fork: Fork, local: Local, case: str
) -> None:
    local.pull(3)
    local.pull(4, on="k3", base="k3" if case == "target" else "main")
    if case == "moved since":
        local.pull(3, "more.txt")
    local.switch("k4")

    assert _proposes(fork, "--publish") == 1

    assert "local-3 (k3)" in fork.told
    assert _written(fork, UP) == _written(fork, FORK) == []


def test_publish_refuses_one_stacked_on_another_opened_after_it(
    fork: Fork, local: Local
) -> None:
    local.pull(4)
    local.pull(3, on="k4")
    local.switch("k3")

    assert _proposes(fork, "--publish") == 1

    assert "local-4 (k4)" in fork.told


@pytest.mark.parametrize("pushed", [True, False])
@pytest.mark.parametrize("how", ["pr 7", "publish again"])
def test_one_open_upstream_is_pushed_with_a_local_one_on_it(
    fork: Fork, local: Local, how: str, pushed: bool
) -> None:
    local.pull(3)
    local.pull(4, on="k3")
    local.switch("k3")
    fork.pull(20)
    fork.pulls[20] |= {"headRefName": "k3", "body": "Closes #7"}
    if how == "pr 7":
        local.close(3)
    if not pushed:
        fork.commit(fork.root, "more.txt")
        made = fork.commit(fork.root, "again.txt")
        git.run(["fetch", "--quiet", str(fork.root), made], fork.seed)
        git.run(["switch", "--quiet", "--detach", made], fork.seed)
        local.at("k4", fork.commit(fork.seed, "on.txt"))

    args = ["7"] if how == "pr 7" else ["--publish"]
    assert _proposes(fork, *args) == 0, fork.told

    assert fork.there("k3") == git.head(fork.root)


def test_one_open_upstream_still_refuses_what_it_takes_of_a_local_one(
    fork: Fork, local: Local
) -> None:
    local.pull(4)
    local.at("b12", git.tip("refs/heads/main", fork.seed))
    local.switch("b12")
    fork.commit(fork.root, "mine.txt")
    git.run(["push", "--quiet", "origin", "b12"], fork.root)
    fork.pull(12)
    git.run(["merge", "--quiet", "origin/k4"], fork.root)

    assert _proposes(fork, "7") == 1

    assert "local-4 (k4)" in fork.told


def test_publish_fills_sections_in_the_local_description(
    fork: Fork, local: Local
) -> None:
    local.pull(3)
    local.pulls[3]["body"] = (
        "<!-- pacenotes:section brief -->\n### In short\n\nOld.\n\n"
        "<!-- pacenotes:section changes -->\n### Changes\n\nThe rest.\n"
    )
    local.list()
    local.switch("k3")
    fork.monkeypatch.setattr(Upstream, "_uses_pacenotes", True)
    brief = f"brief={_text(fork, 'New.')}"

    assert _proposes(fork, "7", "--publish", "--fill", brief) == 0, fork.told

    [body] = fork.gh.body_files
    assert "New." in body
    assert "The rest." in body
    assert "Old." not in body


def test_publish_refuses_to_fill_a_description_without_sections(
    fork: Fork, local: Local
) -> None:
    local.pull(3)
    local.switch("k3")
    fork.monkeypatch.setattr(Upstream, "_uses_pacenotes", True)
    brief = f"brief={_text(fork, 'New.')}"

    assert _proposes(fork, "7", "--publish", "--fill", brief) == 1

    assert "has no section" in fork.told
    assert _written(fork, UP) == _written(fork, FORK) == []


@pytest.mark.parametrize("text", ["```sh\nls\n", "<!-- to do\n"])
def test_a_description_left_open_is_refused(
    fork: Fork, local: Local, text: str
) -> None:
    local.pull(3)
    local.switch("k3")
    at = fork.commit(fork.root, "more.txt")

    assert fork.run("--local", "--body", _text(fork, text), command="pr") == 1
    assert "never closed" in fork.told

    local.pulls[3]["body"] = text
    local.list()
    assert _proposes(fork, "7", "--publish") == 1
    assert "local-3: a code block or a comment is never closed" in fork.told

    assert fork.there("k3") != at
    assert _written(fork, UP) == _written(fork, FORK) == []


def test_one_from_the_fork_s_default_branch_holds_nothing_up(
    fork: Fork, local: Local
) -> None:
    local.pull(3)
    local.add(5, "main", "production")
    local.switch("k3")

    assert _proposes(fork, "--publish") == 0, fork.told


@pytest.mark.parametrize("moved", [False, True])
def test_publish_takes_one_another_is_stacked_on(
    fork: Fork, local: Local, moved: bool
) -> None:
    local.pull(3)
    local.pull(4, on="k3")
    if moved:
        local.pull(3, "more.txt")
    local.switch("k3")

    assert _proposes(fork, "--publish") == 0, fork.told


def test_a_publication_cut_short_is_finished(fork: Fork, local: Local) -> None:
    local.pull(3)
    local.switch("k3")
    fork.pull(20)
    fork.pulls[20] |= {"headRefName": "k3", "body": "Why."}

    assert _proposes(fork, "--publish") == 0, fork.told

    assert "local-3 closed" in fork.told


def test_publish_needs_a_local_one(fork: Fork, local: Local) -> None:
    _work(fork)

    assert _proposes(fork, "--publish") == 1

    assert "keep has no local pull request" in fork.told


@pytest.mark.parametrize(
    "args",
    [
        (),
        ("--pr",),
        ("--ready",),
        ("7", "--ready", "--local"),
        ("7", "--pr", "--publish"),
        ("--local", "--fill", "brief=text.md"),
    ],
)
def test_options_that_do_not_go_together_are_refused(
    fork: Fork, local: Local, args: tuple[str, ...]
) -> None:
    _work(fork)

    assert fork.run(*args, command="pr") == 1

    assert _written(fork, FORK) == _written(fork, UP) == []


# GitLab


@pytest.fixture
def merge_requests(
    fork: Fork, fake_glab: FakeGlab, monkeypatch: pytest.MonkeyPatch
) -> Callable[[str, list[dict[str, Any]]], None]:
    """Sets the merge requests open in a project, on a fork on GitLab."""

    def reached(address: str) -> tuple[tuple[str, ...], str]:
        return ("gitlab.com",), "/".join(Path(address).parts[-2:])

    monkeypatch.setattr(hosts, "reached", reached)
    for number, name in ((1, UP), (2, FORK)):
        path = f"projects/{name.replace('/', '%2F')}"
        told = {"id": number, "default_branch": "main", "path_with_namespace": name}
        fake_glab.on("GET", path, returns=told)
        fake_glab.on("GET", f"{path}/merge_requests", returns=[])

    def opened(name: str, found: list[dict[str, Any]]) -> None:
        path = f"projects/{name.replace('/', '%2F')}/merge_requests"
        fake_glab.on("GET", path, returns=found)

    return opened


def _request(number: int, name: str, branch: str) -> dict[str, Any]:
    return {
        "iid": number,
        "web_url": f"https://gitlab.com/{name}/-/merge_requests/{number}",
        "state": "opened",
        "draft": True,
        "title": f"Draft: Keep {branch}",
        "description": "Why it is kept.",
        "source_branch": branch,
        "target_branch": "main",
        "source_project_id": 2,
        "target_project_id": 1 if name == UP else 2,
    }


def _ran(fork: Fork, *args: str) -> int:
    fork.monkeypatch.setattr("pacenotes.config._loaded", {})
    fork.monkeypatch.setattr("pacenotes.config._contributing", {})
    code = main([*args])
    captured = fork.capsys.readouterr()
    fork.told = captured.out + captured.err
    return code


def test_gitlab_s_are_integrated_opened_and_published(
    fork: Fork,
    fake_glab: FakeGlab,
    merge_requests: Callable[[str, list[dict[str, Any]]], None],
) -> None:
    there = f"projects/{FORK.replace('/', '%2F')}/merge_requests"
    made = _work(fork)
    body = _text(fork, "Why it is kept.")
    fake_glab.on("POST", there, returns=_request(3, FORK, "keep"))

    named = _text(fork, f"See https://gitlab.com/{UP}/-/work_items/7")
    assert _ran(fork, "pr", "--local", "--title", "Keep", "--body", named) == 1
    assert "names nothing of upstream" in fork.told
    body = _text(fork, "Why it is kept.")
    assert _ran(fork, "pr", "--local", "--title", "Keep", "--body", body) == 0, (
        fork.told
    )

    sent = [sent for method, _, sent in fake_glab.calls if method == "POST"]
    assert [fields.get("target_project_id") for fields in sent] == [None]
    assert sent[0]["source_branch"] == "keep"
    assert fork.there("keep") == made

    merge_requests(FORK, [_request(3, FORK, "keep")])
    assert _ran(fork, "integrate") == 0, fork.told
    assert _ran(fork, "integrate", "--push") == 0, fork.told
    assert fork.merges() == ["Merge keep (local-3) into integration"]

    git.run(["switch", "--quiet", "keep"], fork.root)
    fake_glab.on("GET", f"{there}/3", returns=_request(3, FORK, "keep"))
    for more in ("closes_issues", "notes"):
        fake_glab.on("GET", f"{there}/3/{more}", returns=[])
    fake_glab.on("POST", there, returns=_request(20, UP, "keep"))
    fake_glab.on("PUT", f"{there}/3", returns={})
    assert _ran(fork, "pr", "--publish") == 0, fork.told

    *_, (_, _, opened) = [c for c in fake_glab.calls if c[0] == "POST"]
    assert opened["target_project_id"] == 1
    assert opened["title"] == "Draft: Keep keep"
    closed = [(path, sent) for method, path, sent in fake_glab.calls if method == "PUT"]
    assert closed == [(f"{there}/3", {"state_event": "close"})]


@pytest.mark.parametrize("name", [UP, "new/proj"])
def test_upstream_renamed_is_known_by_both_names(
    fake_gh: FakeGh, fake_glab: FakeGlab, name: str
) -> None:
    fake_gh.on("api", f"repos/{UP}", returns={"full_name": "new/proj"})
    told = {"id": 1, "path_with_namespace": "new/proj"}
    fake_glab.on("GET", "projects/up%2Fr", returns=told)

    hub = github.GitHub(UP, FORK).mentioned(f"{name}#7, x.com/{name}/pull/8, a/b#9")
    lab = gitlab.GitLab(UP, "gitlab.com", FORK).mentioned(
        f"{name}!7, x.com/{name}/-/issues/8, a/b#9"
    )

    assert hub == [f"{name}#7", f"{name}/pull/8"]
    assert lab == [f"{name}!7", f"{name}/-/issues/8"]


@pytest.mark.parametrize("level", ["disabled", "enabled"])
def test_a_fork_on_gitlab_may_have_them_turned_off(
    fake_glab: FakeGlab, level: str
) -> None:
    told = {"id": 2, "merge_requests_access_level": level}
    fake_glab.on("GET", "projects/me%2Fr", returns=told)

    found = gitlab.GitLab(UP, "gitlab.com", FORK).own_fork()

    assert (found is None) == (level == "disabled")
