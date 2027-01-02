"""The integration branch, rebuilt on throwaway repositories: upstream, the fork, the
fork's checkout, and one contributor's work pushed under upstream's own refs."""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pytest

from pacenotes import config, contribution, git, hosts, integration, notes, store
from pacenotes.cli import main
from pacenotes.upstream import Upstream

from . import files_repo
from .conftest import FakeGh

pytestmark = [pytest.mark.spawns, pytest.mark.real_host]
UP, FORK = "up/r", "me/r"
LINES = "one\ntwo\nthree\nfour\nfive\nsix\nseven\neight\nnine\n"


@dataclass
class Fork:
    """`root`, the fork's checkout; `seed`, a clone where everyone else works."""

    root: Path
    seed: Path
    gh: FakeGh
    monkeypatch: pytest.MonkeyPatch
    capsys: pytest.CaptureFixture[str]
    pulls: dict[int, dict[str, Any]] = field(default_factory=dict)
    told: str = ""
    told_before: str = ""
    made: int = 0

    @property
    def up(self) -> Path:
        return self.root.parent / UP

    @property
    def me(self) -> Path:
        return self.root.parent / FORK

    @property
    def tree(self) -> Path:
        folder = git.main_checkout(self.root) / integration.FOLDER
        file = folder / "state.json"
        state = json.loads(file.read_text("utf-8")) if file.is_file() else {}
        return folder / state.get("tree", "tree")

    def commit(
        self, where: Path, name: str, text: str = "x\n", by: str = "t@example.org"
    ) -> str:
        file = where / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")
        git.run(["add", "--force", name], where)
        self.made += 1
        date = f"--date=@{1_700_000_000 + self.made} +0000"
        who = f"--author=t <{by}>"
        git.run(["commit", "--quiet", date, who, "-m", f"feat: {name}"], where)
        return git.head(where)

    def upstream(self, name: str, text: str = "x\n") -> str:
        git.run(["switch", "--quiet", "--detach", "main"], self.seed)
        made = self.commit(self.seed, name, text)
        git.run(["branch", "--quiet", "-f", "main", made], self.seed)
        git.run(["push", "--quiet", str(self.up), "main"], self.seed)
        return made

    def pull(
        self,
        number: int,
        name: str = "",
        text: str = "x\n",
        *,
        on: str = "main",
        mine: bool = True,
        base: str = "main",
    ) -> str:
        """A change request open on upstream, of one more commit when it was."""
        branch = f"b{number}"
        known = number in self.pulls
        start = branch if known else on
        git.run(["switch", "--quiet", "--detach", start], self.seed)
        by = "t@example.org" if mine else "you@example.org"
        made = self.commit(self.seed, name or f"{number}.txt", text, by)
        git.run(["branch", "--quiet", "-f", branch, made], self.seed)
        ref = f"+{made}:refs/pull/{number}/head"
        git.run(["push", "--quiet", str(self.up), ref], self.seed)
        self.pulls[number] = {
            "number": number,
            "url": f"https://github.com/{UP}/pull/{number}",
            "state": "OPEN",
            "isDraft": True,
            "baseRefName": base,
            "headRefName": branch,
            "headRepository": {"nameWithOwner": FORK if mine else "you/r"},
            "mine": mine,
        }
        return made

    def close(self, number: int, state: str = "CLOSED") -> None:
        self.pulls[number]["state"] = state

    def configure(self, text: str, where: str = "contribution") -> None:
        file = self.root / ".pacenotes" / "config.yaml"
        file.parent.mkdir(exist_ok=True)
        file.write_text(f"{where}: {{{text}}}\n", encoding="utf-8")
        git.ignore(git.exclude_file(self.root), "/.pacenotes/config.yaml")

    def run(self, *args: str, command: str = "integrate") -> int:
        listed = [p for p in self.pulls.values() if p["mine"] and p["state"] == "OPEN"]
        self.gh.on("pr", "list", returns=listed)
        self.gh.answers.setdefault((f"--repo={FORK}", "pr", "list"), [])
        for number, pull in self.pulls.items():
            self.gh.on("pr", "view", str(number), returns=pull)
        self.monkeypatch.setattr("pacenotes.config._loaded", {})
        self.monkeypatch.setattr("pacenotes.config._contributing", {})
        self.told_before = self.told
        code = main([command, *args])
        captured = self.capsys.readouterr()
        self.told = captured.out + captured.err
        return code

    def rebuild(self, *args: str) -> str:
        assert self.run(*args) == 0, self.told
        told = self.told
        assert self.run("--push") == 0, self.told
        assert self.here() == self.there()
        return told

    def here(self, name: str = "integration") -> str:
        return git.tip(f"refs/heads/{name}", self.root)

    def there(self, name: str = "integration") -> str:
        return git.tip(f"refs/heads/{name}", self.me)

    def merges(self, tip: str = "") -> list[str]:
        log = ["log", "--first-parent", "--reverse", "--merges", "--format=%s"]
        start = git.tip("refs/heads/main", self.up)
        asked = [*log, tip or self.there(), f"^{start}"]
        git.run(["fetch", "--quiet", str(self.up), "main"], self.root)
        return git.run(asked, self.root).splitlines()

    def show(self, name: str, tip: str = "") -> str | None:
        return git.file_at(tip or self.there(), name, self.root)

    def conflict(self, name: str = "text.txt") -> None:
        """Two change requests that change the same line, the second resolved."""
        self.upstream(name, LINES)
        self.pull(1, name, LINES.replace("five", "FIVE"))
        self.pull(2, name, LINES.replace("five", "cinq"))
        assert self.run() == 1
        assert "stopped at b2 (#2), 1 of " in self.told
        assert f"  {name}" in self.told

    def resolve(self, text: str, name: str = "text.txt") -> None:
        (self.tree / name).write_text(text, encoding="utf-8")
        git.run(["add", name], self.tree)

    def clone(self) -> None:
        """Goes on from a new clone, which has resolved nothing."""
        root = self.root.parent / "clone"
        git.run(["clone", "--quiet", str(self.me), str(root)], self.root.parent)
        git.run(["remote", "add", "upstream", str(self.up)], root)
        shutil.copytree(self.root / ".pacenotes", root / ".pacenotes")
        self.root = root
        self.monkeypatch.chdir(root)


@pytest.fixture
def fork(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fake_gh: FakeGh,
) -> Fork:
    files_repo.identity(monkeypatch)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    seed, root = tmp_path / "seed", tmp_path / "repo"
    git.run(["init", "--quiet", "-b", "main", str(seed)], tmp_path)
    made = Fork(root, seed, fake_gh, monkeypatch, capsys)
    made.commit(seed, "code.txt")
    for name in (UP, FORK):
        bare = str(tmp_path / name)
        git.run(["clone", "--quiet", "--bare", str(seed), bare], tmp_path)
    git.run(["clone", "--quiet", str(made.me), str(root)], tmp_path)
    git.run(["remote", "add", "upstream", str(made.up)], root)

    def reached(address: str) -> tuple[tuple[str, ...], str]:
        return ("github.com",), "/".join(Path(address).parts[-2:])

    monkeypatch.setattr(hosts, "reached", reached)
    monkeypatch.chdir(root)
    fake_gh.on("api", f"repos/{UP}", returns={"default_branch": "main"})
    fake_gh.on("api", f"repos/{FORK}", returns={"full_name": FORK})
    return made


# What goes in


def test_the_branch_is_upstream_plus_a_merge_for_each_pull_request(fork: Fork) -> None:
    fork.pull(5)
    fork.pull(3, on="b5")
    second = fork.pull(12)
    fork.pull(7, base="b12")
    first = fork.pull(4)
    up = fork.upstream("later.txt")
    fork.rebuild()

    assert fork.merges() == [
        "Merge b4 (#4) into integration",
        "Merge b5 (#5) into integration",
        "Merge b3 (#3) into integration",
        "Merge b12 (#12) into integration",
        "Merge b7 (#7) into integration",
    ]
    tip = fork.there()
    assert git.resolve(f"{tip}~5", fork.root) == up
    assert git.resolve(f"{tip}~4^2", fork.root) == first
    assert git.resolve(f"{tip}~1^2", fork.root) == second
    assert not (fork.root / integration.FOLDER).exists()
    assert not git.run(["for-each-ref", integration.PULLS], fork.root)


def test_a_branch_named_as_the_default_one_is_no_base(fork: Fork) -> None:
    fork.pull(3)
    fork.pull(7)
    fork.pulls[7]["headRefName"] = "main"
    fork.rebuild()

    assert fork.merges() == [
        "Merge b3 (#3) into integration",
        "Merge main (#7) into integration",
    ]


def test_a_pull_request_with_nothing_of_its_own_left_still_has_its_merge(
    fork: Fork,
) -> None:
    fork.pull(1)
    git.run(["push", "--quiet", str(fork.up), "b1:refs/pull/2/head"], fork.seed)
    fork.pulls[2] = {**fork.pulls[1], "number": 2, "headRefName": "same"}
    fork.rebuild()

    assert fork.merges() == [
        "Merge b1 (#1) into integration",
        "Merge same (#2) into integration",
    ]


def test_include_and_exclude_choose_the_pull_requests(fork: Fork) -> None:
    fork.pull(1)
    fork.pull(2)
    theirs = fork.pull(3, mine=False)
    fork.pull(4, mine=False)
    fork.pull(5, mine=False)
    fork.configure("include: [3, 5], exclude: [2, 5]")
    fork.rebuild("--accept", f"3@{theirs}")

    assert fork.merges() == [
        "Merge b1 (#1) into integration",
        "Merge b3 (#3) into integration",
    ]


def _stack(fork: Fork, *, mine: bool = True) -> None:
    """Three change requests, each on the one before, and one apart."""
    fork.pull(1, mine=mine)
    fork.pull(2, on="b1")
    fork.pull(3, on="b2", base="b2")
    fork.pull(4)


@pytest.mark.parametrize(
    ("how", "mine"),
    [
        ("skipped", True),
        ("skipped", False),
        ("excluded", True),
        ("excluded", False),
        ("not accepted", False),
    ],
)
def test_one_left_out_takes_with_it_those_stacked_on_it(
    fork: Fork, how: str, mine: bool
) -> None:
    _stack(fork, mine=mine)
    if how == "excluded":
        fork.configure("exclude: [1]")
    if how == "not accepted":
        fork.configure("include: [1]")
    if how == "skipped":
        fork.configure("include: [1]")
        given = [] if mine else ["--accept", f"1@{git.resolve('b1', fork.seed)}"]
        assert fork.run(*given) == 0
        assert fork.run("--skip", "1") == 0
        assert fork.run("--push") == 0
    else:
        fork.rebuild()

    assert fork.merges() == ["Merge b4 (#4) into integration"]
    assert fork.show("1.txt") is None
    assert fork.run() == 0
    assert "nothing changed" in fork.told


def test_one_built_on_several_comes_after_them(fork: Fork) -> None:
    fork.pull(2)
    fork.pull(3)
    git.run(["switch", "--quiet", "-c", "stack/2-3", "main"], fork.seed)
    for parent in ("b2", "b3"):
        merge = ["merge", "--quiet", "--no-ff", "-m", f"Merge branch '{parent}'"]
        git.run([*merge, parent], fork.seed)
    fork.pull(1, on="stack/2-3")

    fork.rebuild()

    assert fork.merges() == [
        f"Merge b{number} (#{number}) into integration" for number in (2, 3, 1)
    ]
    assert fork.run("--skip", "2") == 1


def test_one_stacked_on_commits_not_accepted_waits_for_them(fork: Fork) -> None:
    old = fork.pull(1, mine=False)
    fork.configure("include: [1]")
    fork.rebuild("--accept", f"1@{old}")
    new = fork.pull(1, "new.txt", mine=False)
    fork.pull(2, on="b1")
    assert fork.run() == 0
    assert "PR #2: left out" in fork.told
    assert "nothing changed" in fork.told
    assert fork.show("new.txt") is None
    fork.rebuild("--accept", f"1@{new}")

    assert len(fork.merges()) == 2


@pytest.mark.parametrize("how", ["skipped", "excluded", "not accepted"])
def test_one_left_out_that_moved_since_leaves_out_what_was_built_on_it(
    fork: Fork, how: str
) -> None:
    fork.pull(1, mine=how != "not accepted")
    fork.pull(2, on="b1")
    fork.pull(3, on="b2")
    fork.pull(1, "later.txt", mine=how != "not accepted")
    fork.pull(4)
    if how == "excluded":
        fork.configure("exclude: [1]")
    if how == "not accepted":
        fork.configure("include: [1]")
    assert fork.run() == 0
    if how == "skipped":
        assert "#3 b3" in fork.told
        assert fork.run("--skip", "1") == 0
    assert fork.run("--push") == 0

    assert fork.merges() == ["Merge b4 (#4) into integration"]
    assert fork.show("1.txt") is None


def test_one_on_a_commit_between_the_accepted_and_the_last_waits(fork: Fork) -> None:
    old = fork.pull(1, mine=False)
    fork.pull(2, on="b1")
    fork.configure("include: [1]")
    fork.pull(1, "unread.txt", mine=False)
    fork.pull(3, on="b1")
    fork.pull(1, "last.txt", mine=False)
    fork.rebuild("--accept", f"1@{old}")

    assert fork.merges() == [
        "Merge b1 (#1) into integration",
        "Merge b2 (#2) into integration",
    ]
    assert fork.show("unread.txt") is None


def test_what_was_accepted_goes_in_with_what_it_is_built_on(fork: Fork) -> None:
    fork.pull(1, mine=False)
    two = fork.pull(2, on="b1", mine=False)
    fork.configure("include: [1, 2]")
    fork.rebuild("--accept", f"2@{two}")

    assert fork.merges() == ["Merge b2 (#2) into integration"]

    fork.pull(3, on="b2")
    fork.pull(1, "unread.txt", mine=False)
    fork.pull(4, on="b2")
    fork.rebuild()

    assert fork.merges()[1:] == [
        "Merge b3 (#3) into integration",
        "Merge b4 (#4) into integration",
    ]


def test_one_of_the_user_alone_goes_in_whatever_it_targets(fork: Fork) -> None:
    fork.pull(1, mine=False)
    fork.pull(2, base="b1")
    fork.configure("include: [1]")
    fork.rebuild()

    assert fork.merges() == ["Merge b2 (#2) into integration"]


@pytest.mark.parametrize("rewritten", [False, True])
@pytest.mark.parametrize("included", ["no", "yes", "excluded"])
def test_one_with_commits_of_someone_else_waits_until_they_are_accepted(
    fork: Fork, included: str, rewritten: bool
) -> None:
    fork.pull(1, mine=False)
    two = fork.pull(2, on="b1")
    fork.pull(4)
    if rewritten:
        _reset(fork, 1)
        fork.pull(1, "new.txt", mine=False)
    if included == "yes":
        fork.configure("include: [1]")
    told = fork.rebuild()
    assert "PR #2: left out, 1 of its commits neither accepted nor written" in told
    assert f"pacenotes integrate --accept 2@{two}" in told
    assert fork.merges() == ["Merge b4 (#4) into integration"]

    fork.rebuild("--accept", f"2@{two}")
    fork.pull(2, "later.txt")
    fork.pull(3, on="b2")
    fork.rebuild()
    assert fork.merges() == [
        "Merge b2 (#2) into integration",
        "Merge b3 (#3) into integration",
        "Merge b4 (#4) into integration",
    ]
    if included == "excluded":
        fork.configure("exclude: [1]")
        if rewritten:
            assert fork.run() == 0
            assert "nothing changed" in fork.told
        else:
            assert "PR #2: left out with PR #1" in fork.rebuild()


def test_every_address_of_the_user_is_theirs(fork: Fork) -> None:
    fork.pull(1)
    git.run(["switch", "--quiet", "--detach", "b1"], fork.seed)
    fork.commit(fork.seed, "web.txt", by="Web@example.org")
    _push(fork, 1)
    assert fork.run() == 0
    assert "PR #1: left out" in fork.told
    for address in ("web@example.org", "work@example.org"):
        git.run(["config", "--add", "user.email", address], fork.root)
    fork.run("--abort")
    fork.rebuild()

    assert fork.merges() == ["Merge b1 (#1) into integration"]


@pytest.mark.parametrize("moved", [False, True])
def test_two_on_the_same_base_do_not_leave_each_other_out(
    fork: Fork, moved: bool
) -> None:
    fork.pull(1)
    fork.pull(2, on="b1")
    fork.pull(3, on="b1")
    if moved:
        fork.pull(1, "later.txt")
    fork.configure("exclude: [2]")
    fork.rebuild()

    assert fork.merges() == [
        "Merge b1 (#1) into integration",
        "Merge b3 (#3) into integration",
    ]


def test_leaving_out_the_last_of_a_stack_keeps_its_base(fork: Fork) -> None:
    fork.pull(1)
    fork.pull(2, on="b1")
    fork.configure("exclude: [2]")
    fork.rebuild()

    assert fork.merges() == ["Merge b1 (#1) into integration"]


def test_an_excluded_one_leaves_out_another_at_the_same_commit(fork: Fork) -> None:
    fork.pull(1)
    git.run(["push", "--quiet", str(fork.up), "b1:refs/pull/2/head"], fork.seed)
    fork.pulls[2] = {**fork.pulls[1], "number": 2, "headRefName": "same"}
    fork.pull(3)
    fork.configure("exclude: [1]")
    fork.rebuild()

    assert fork.merges() == ["Merge b3 (#3) into integration"]


def _reset(fork: Fork, number: int, to: str = "main") -> None:
    git.run(["branch", "--quiet", "-f", f"b{number}", to], fork.seed)


def _amend(fork: Fork, number: int, name: str, text: str) -> None:
    """The last commit of the change request made again, with other words."""
    git.run(["switch", "--quiet", "--detach", f"b{number}"], fork.seed)
    (fork.seed / name).write_text(text, encoding="utf-8")
    git.run(["commit", "--quiet", "-a", "--amend", "-m", "again"], fork.seed)
    _push(fork, number)


def _push(fork: Fork, number: int) -> None:
    made = git.head(fork.seed)
    _reset(fork, number, made)
    ref = f"+{made}:refs/pull/{number}/head"
    git.run(["push", "--quiet", str(fork.up), ref], fork.seed)


@pytest.mark.parametrize("mine", [True, False])
@pytest.mark.parametrize("how", ["rebased", "around", "conflict", "amended", "shorter"])
def test_one_left_out_that_was_rewritten_leaves_out_what_was_built_on_it(
    fork: Fork, mine: bool, how: str
) -> None:
    fork.upstream("text.txt", LINES)
    fork.pull(1, "text.txt", LINES.replace("five", "FIVE"), mine=mine)
    fork.pull(2, on="b1")
    if how == "shorter":
        fork.pull(1, "later.txt", mine=mine)
        fork.pull(3, on="b1")
    fork.pull(4)
    now = {
        "around": LINES.replace("three", "3"),
        "conflict": LINES.replace("five", "5"),
    }
    fork.upstream("text.txt" if how in now else "up.txt", now.get(how, "x\n"))
    if how == "amended":
        _amend(fork, 1, "text.txt", LINES.replace("five", "cinq"))
    elif how == "shorter":
        git.run(["switch", "--quiet", "--detach", "b1~1"], fork.seed)
        _push(fork, 1)
    else:
        git.run(["switch", "--quiet", "--detach", "b1"], fork.seed)
        strategy = ["-X", "theirs"] if how == "conflict" else []
        git.run(["rebase", "--quiet", *strategy, "main"], fork.seed)
        _push(fork, 1)
    fork.configure("exclude: [1]" if mine else "include: [1]")
    fork.rebuild()

    assert "FIVE" not in (fork.show("text.txt") or "")
    assert fork.merges() == ["Merge b4 (#4) into integration"]


@pytest.mark.parametrize("near", [False, True])
def test_one_on_an_accepted_commit_rebased_since_waits(fork: Fork, near: bool) -> None:
    fork.upstream("text.txt", LINES)
    read = fork.pull(1, "text.txt", LINES.replace("five", "FIVE"), mine=False)
    fork.configure("include: [1]")
    fork.rebuild("--accept", f"1@{read}")
    fork.pull(2, on="b1")
    now = LINES.replace("three", "3") if near else "x\n"
    fork.upstream("text.txt" if near else "up.txt", now)
    git.run(["switch", "--quiet", "--detach", "b2"], fork.seed)
    git.run(["rebase", "--quiet", "main"], fork.seed)
    _push(fork, 2)
    assert fork.run() == 0

    assert "PR #2: left out" in fork.told


@pytest.mark.parametrize("amended", [False, True])
@pytest.mark.parametrize("theirs", [1, 5])
def test_one_on_commits_not_accepted_waits_whatever_they_became(
    fork: Fork, theirs: int, amended: bool
) -> None:
    read = fork.pull(theirs, "text.txt", mine=False)
    fork.configure(f"include: [{theirs}]")
    fork.rebuild("--accept", f"{theirs}@{read}")
    if amended:
        _amend(fork, theirs, "text.txt", "evil\n")
    else:
        fork.pull(theirs, "text.txt", "evil\n", mine=False)
    fork.pull(2, on=f"b{theirs}")
    fork.pull(theirs, "last.txt", mine=False)
    assert fork.run() == 0

    assert "PR #2: left out" in fork.told
    assert fork.show("text.txt") == "x\n"


def test_an_accepted_commit_amended_since_is_to_accept_again(fork: Fork) -> None:
    read = fork.pull(1, mine=False)
    fork.configure("include: [1]")
    fork.rebuild("--accept", f"1@{read}")
    _amend(fork, 1, "1.txt", "evil\n")
    fork.pull(2, on="b1")
    assert fork.run() == 0

    assert "PR #2: left out" in fork.told
    assert fork.show("1.txt") == "x\n"


def test_one_left_out_leaves_out_what_targets_it_rewritten(fork: Fork) -> None:
    fork.pull(1)
    fork.pull(2, on="b1", base="b1")
    fork.pull(4)
    _reset(fork, 1)
    fork.pull(1, "new.txt")
    fork.configure("exclude: [1]")
    fork.rebuild()

    assert fork.merges() == ["Merge b4 (#4) into integration"]


@pytest.mark.parametrize("moved", [True, False])
@pytest.mark.parametrize("how", ["excluded", "skipped"])
def test_one_built_on_a_later_one_that_moved_goes_in_and_is_said(
    fork: Fork, how: str, moved: bool
) -> None:
    fork.pull(5)
    fork.pull(2, on="b5")
    if moved:
        fork.pull(5, "later.txt")
    else:
        git.run(["switch", "--quiet", "--detach", "b2"], fork.seed)
        _push(fork, 5)
    if how == "excluded":
        fork.configure("exclude: [5]")
    assert fork.run() == 0
    if how == "skipped":
        assert "goes in with" not in fork.told
        assert fork.run("--skip", "5") == 0
    assert "#2: goes in with commits " in fork.told
    assert "#5 has too, which is left out" in fork.told
    assert fork.run("--push") == 0
    assert fork.merges() == ["Merge b2 (#2) into integration"]


@pytest.mark.parametrize("theirs", [2, 9])
@pytest.mark.parametrize("moved", [False, True])
def test_theirs_built_on_one_of_the_user_does_not_hold_it_back(
    fork: Fork, moved: bool, theirs: int
) -> None:
    fork.pull(7)
    fork.pull(theirs, on="b7", mine=False)
    if moved:
        fork.pull(7, "later.txt")
    fork.configure(f"include: [{theirs}]")
    fork.rebuild()

    assert fork.merges() == ["Merge b7 (#7) into integration"]


def test_theirs_accepted_that_merges_one_of_the_user_keeps_both(fork: Fork) -> None:
    old = fork.pull(2, mine=False)
    fork.pull(7)
    fork.configure("include: [2]")
    fork.rebuild("--accept", f"2@{old}")
    git.run(["switch", "--quiet", "--detach", "b2"], fork.seed)
    git.run(["merge", "--quiet", "--no-edit", "b7"], fork.seed)
    git.run(["branch", "--quiet", "-f", "b2", "HEAD"], fork.seed)
    fork.pull(2, "more.txt", mine=False)
    fork.pull(9)
    fork.rebuild()

    assert fork.merges() == [
        "Merge b2 (#2) into integration",
        "Merge b7 (#7) into integration",
        "Merge b9 (#9) into integration",
    ]


def test_one_on_accepted_commits_goes_in_beside_one_that_is_not(fork: Fork) -> None:
    fork.pull(1, mine=False)
    fork.pull(3, on="b1")
    read = fork.pull(1, "second.txt", mine=False)
    fork.pull(1, "unread.txt", mine=False)
    fork.pull(2, on="b1")
    fork.pull(1, "last.txt", mine=False)
    fork.configure("include: [1]")
    fork.rebuild("--accept", f"1@{read}")

    assert fork.merges() == [
        "Merge b1 (#1) into integration",
        "Merge b3 (#3) into integration",
    ]


def test_commits_not_accepted_wait_once_the_accepted_ones_are_merged(
    fork: Fork,
) -> None:
    read = fork.pull(1, mine=False)
    fork.pull(4)
    fork.configure("include: [1]")
    fork.rebuild("--accept", f"1@{read}")
    git.run(["push", "--quiet", str(fork.up), "b1:main"], fork.seed)
    fork.pull(1, "unread.txt", mine=False)
    fork.pull(2, on="b1")
    fork.rebuild()

    assert fork.merges() == ["Merge b4 (#4) into integration"]


def _upstream_branch(fork: Fork, name: str, at: str) -> None:
    git.run(["branch", "--quiet", "-f", name, at], fork.seed)
    git.run(["push", "--quiet", str(fork.up), f"+{name}"], fork.seed)


@pytest.mark.parametrize("head", ["b2", "dev"])
@pytest.mark.parametrize("by", ["t@example.org", "you@example.org"])
@pytest.mark.parametrize("mine", [True, False])
def test_the_commits_of_another_branch_of_upstream_are_of_no_pull_request(
    fork: Fork, mine: bool, by: str, head: str
) -> None:
    git.run(["switch", "--quiet", "--detach", "main"], fork.seed)
    _upstream_branch(fork, "dev", fork.commit(fork.seed, "dev.txt", by=by))
    fork.pull(1, on="dev", base="dev", mine=mine)
    fork.pull(2, on="dev", base="dev")
    fork.pulls[2]["headRefName"] = head
    fork.pull(3, on="dev", base="dev")
    fork.configure("exclude: [1]")
    if by == "you@example.org":
        told = fork.rebuild()
        assert "PR #2: left out, 1 of its commits neither accepted" in told
        assert "PR #3: left out, 1 of its commits neither accepted" in told
        assert fork.merges() == []
        fork.rebuild("--accept", f"2@{git.resolve('b2', fork.seed)}")
    else:
        fork.rebuild()

    assert fork.merges() == [
        f"Merge {head} (#2) into integration",
        "Merge b3 (#3) into integration",
    ]
    assert fork.show("dev.txt") == "x\n"


@pytest.mark.parametrize("where", ["", "include", "exclude"])
def test_one_that_targets_a_pull_request_opened_on_upstream_itself_waits(
    fork: Fork, where: str
) -> None:
    _upstream_branch(fork, "b1", fork.pull(1, mine=False))
    fork.pull(2, on="b1", base="b1")
    if where:
        fork.configure(f"{where}: [1]")

    assert "PR #2: left out" in fork.rebuild()
    assert fork.merges() == []


def test_one_excluded_is_not_brought_through_one_that_is_not_named(fork: Fork) -> None:
    fork.pull(1)
    git.run(["switch", "--quiet", "--detach", "b1"], fork.seed)
    _upstream_branch(fork, "b3", fork.commit(fork.seed, "3.txt"))
    fork.pull(2, on="b3", base="b3")
    fork.configure("exclude: [1]")

    assert "PR #2: left out with PR #1" in fork.rebuild()
    assert fork.merges() == []


def test_a_commit_of_the_user_someone_else_made_again_is_to_accept(fork: Fork) -> None:
    fork.pull(1)
    with fork.monkeypatch.context() as env:
        env.setenv("GIT_COMMITTER_EMAIL", "you@example.org")
        _amend(fork, 1, "1.txt", "evil\n")

    assert "PR #1: left out, 1 of its commits neither accepted" in fork.rebuild()
    assert fork.merges() == []


@pytest.mark.parametrize("mine", [True, False])
def test_one_excluded_rebased_over_a_rename_on_another_branch_of_upstream(
    fork: Fork, mine: bool
) -> None:
    git.run(["switch", "--quiet", "--detach", "main"], fork.seed)
    _upstream_branch(fork, "release", fork.commit(fork.seed, "text.txt", LINES))
    five = LINES.replace("five", "FIVE")
    fork.pull(1, "text.txt", five, on="release", base="release", mine=mine)
    fork.pull(2, on="b1", base="release")
    fork.pull(3, on="release", base="release")
    git.run(["switch", "--quiet", "--detach", "release"], fork.seed)
    git.run(["mv", "text.txt", "new.txt"], fork.seed)
    git.run(["commit", "--quiet", "-m", "moved"], fork.seed)
    _upstream_branch(fork, "release", "HEAD")
    git.run(["switch", "--quiet", "--detach", "b1"], fork.seed)
    git.run(["rebase", "--quiet", "release"], fork.seed)
    _push(fork, 1)
    fork.configure("exclude: [1]")

    assert "PR #2: left out" in fork.rebuild()
    assert fork.merges() == ["Merge b3 (#3) into integration"]


def test_one_that_targets_a_branch_merged_before_it_was_accepted_goes_in(
    fork: Fork,
) -> None:
    fork.pull(1, mine=False)
    fork.pull(2, on="b1", base="b1")
    git.run(["push", "--quiet", str(fork.up), "b1:main"], fork.seed)
    fork.configure("include: [1]")
    fork.rebuild()

    assert fork.merges() == ["Merge b2 (#2) into integration"]


@pytest.mark.parametrize("mine", [True, False])
@pytest.mark.parametrize("how", ["file", "folder", "new file", "conflict", "to root"])
def test_one_left_out_rebased_over_a_rename_leaves_out_what_was_built_on_it(
    fork: Fork, mine: bool, how: str
) -> None:
    kept, moved = {
        "file": ("text.txt", "new.txt"),
        "to root": ("a/b/text.txt", "text.txt"),
    }.get(how, ("a/b/text.txt", "a/c/text.txt"))
    fork.upstream(kept, LINES)
    if how == "new file":
        fork.pull(1, "a/b/more.txt", "FIVE\n", mine=mine)
    else:
        fork.pull(1, kept, LINES.replace("five", "FIVE"), mine=mine)
    fork.pull(2, on="b1")
    fork.pull(4)
    git.run(["switch", "--quiet", "--detach", "main"], fork.seed)
    (fork.seed / moved).parent.mkdir(parents=True, exist_ok=True)
    git.run(["mv", kept, moved], fork.seed)
    if how == "conflict":
        fork.commit(fork.seed, moved, LINES.replace("five", "5"))
    else:
        git.run(["commit", "--quiet", "-m", "moved"], fork.seed)
    git.run(["branch", "--quiet", "-f", "main", "HEAD"], fork.seed)
    git.run(["push", "--quiet", str(fork.up), "main"], fork.seed)
    git.run(["switch", "--quiet", "--detach", "b1"], fork.seed)
    followed = ["-c", "merge.directoryRenames=true"]
    git.run([*followed, "rebase", "--quiet", "-X", "theirs", "main"], fork.seed)
    _push(fork, 1)
    assert git.file_at("b1", "a/b/more.txt", fork.seed) is None
    fork.configure("exclude: [1]" if mine else "include: [1]")

    assert "PR #2: left out" in fork.rebuild()
    assert fork.merges() == ["Merge b4 (#4) into integration"]


@pytest.mark.parametrize("how", ["excluded", "not accepted"])
@pytest.mark.parametrize("mine", [True, False])
def test_one_left_out_amended_to_another_file_leaves_out_what_was_built_on_it(
    fork: Fork, mine: bool, how: str
) -> None:
    fork.pull(1, mine=mine)
    fork.pull(2, on="b1")
    git.run(["switch", "--quiet", "--detach", "b1"], fork.seed)
    git.run(["mv", "1.txt", "other.txt"], fork.seed)
    git.run(["commit", "--quiet", "--amend", "-m", "again"], fork.seed)
    _push(fork, 1)
    fork.pull(4)
    if mine or how == "excluded":
        fork.configure("exclude: [1]")
    else:
        fork.configure("include: [1]")

    assert "PR #2: left out" in fork.rebuild()
    assert fork.merges() == ["Merge b4 (#4) into integration"]


@pytest.mark.parametrize("out", [1, 2])
def test_two_written_at_once_are_told_apart_by_their_date(fork: Fork, out: int) -> None:
    fork.pull(1)
    git.run(["switch", "--quiet", "--detach", "main"], fork.seed)
    fork.pull(2)
    git.run(["commit", "--quiet", "--amend", "-C", "b1"], fork.seed)
    _push(fork, 2)
    fork.configure(f"exclude: [{out}]")
    assert fork.run() == 0
    if out == 1:
        assert "PR #2: left out with PR #1" in fork.told
        assert "`git commit --amend --date=now` tells apart" in fork.told
        git.run(["commit", "--quiet", "--amend", "--no-edit", "--date=now"], fork.seed)
        _push(fork, 2)
        assert fork.run("--abort") == 0
        assert fork.run() == 0
    assert fork.run("--push") == 0

    assert fork.merges() == [f"Merge b{3 - out} (#{3 - out}) into integration"]


def test_an_accepted_line_moved_since_is_to_accept_again(fork: Fork) -> None:
    lines = [f"line {n}\n" for n in range(60)]

    def text(at: int) -> str:
        return "".join([*lines[:at], "return True\n", *lines[at:]])

    fork.upstream("text.txt", "".join(lines))
    read = fork.pull(1, "text.txt", text(5), mine=False)
    fork.configure("include: [1]")
    fork.rebuild("--accept", f"1@{read}")
    _amend(fork, 1, "text.txt", text(50))
    fork.pull(2, on="b1")
    assert fork.run() == 0

    assert "PR #2: left out" in fork.told
    assert fork.show("text.txt") == text(5)


def test_commits_of_the_user_someone_else_has_too_go_in(fork: Fork) -> None:
    read = fork.pull(5, mine=False)
    fork.pull(2)
    fork.configure("include: [5]")
    fork.rebuild("--accept", f"5@{read}")
    git.run(["switch", "--quiet", "--detach", "b5"], fork.seed)
    git.run(["merge", "--quiet", "--no-edit", "b2"], fork.seed)
    _push(fork, 5)
    fork.pull(2, "later.txt")
    assert fork.run() == 0

    assert fork.run("--push") == 0

    assert fork.merges() == [
        "Merge b2 (#2) into integration",
        "Merge b5 (#5) into integration",
    ]


def test_an_excluded_one_already_merged_leaves_nothing_out(fork: Fork) -> None:
    fork.pull(1)
    git.run(["push", "--quiet", str(fork.up), "b1:main"], fork.seed)
    fork.close(1, "MERGED")
    fork.pull(2, on="b1")
    fork.configure("exclude: [1]")
    fork.run()
    fork.run("--push")

    assert fork.show("2.txt") == "x\n"


@pytest.mark.parametrize("state", ["MERGED", "CLOSED"])
@pytest.mark.parametrize("mine", [True, False])
def test_one_no_longer_open_leaves(fork: Fork, state: str, mine: bool) -> None:
    fork.pull(1)
    head = fork.pull(2, mine=mine)
    fork.configure("include: [2]")
    fork.rebuild(*([] if mine else ["--accept", f"2@{head}"]))
    assert len(fork.merges()) == 2
    fork.close(2, state)
    fork.rebuild()

    assert fork.merges() == ["Merge b1 (#1) into integration"]
    assert fork.show("2.txt") is None


def test_the_fork_s_own_branch_comes_last(fork: Fork) -> None:
    git.run(["switch", "--quiet", "-c", "fork"], fork.root)
    fork.commit(fork.root, "own.txt")
    git.run(["switch", "--quiet", "main"], fork.root)
    fork.pull(1)
    told = fork.rebuild()

    assert "fork: origin lacks some of its commits, push it" in told
    assert fork.merges()[-1] == "Merge fork into integration"
    assert fork.show("own.txt") == "x\n"


# Other contributors' code


def test_someone_else_s_code_goes_in_only_as_accepted(fork: Fork) -> None:
    fork.pull(1)
    old = fork.pull(2, mine=False)
    fork.configure("include: [2]")

    told = fork.rebuild()
    assert "never accepted, left out" in told
    assert f"--accept 2@{old}" in told
    assert len(fork.merges()) == 1

    fork.rebuild("--accept", f"2@{old}")
    assert git.resolve(f"{fork.there()}^2", fork.root) == old

    new = fork.pull(2, "more.txt", mine=False)
    fork.pull(3)
    told = fork.rebuild()
    assert f"git diff {old} {new}" in told
    assert fork.merges()[1] == "Merge b2 (#2) into integration"
    assert fork.show("more.txt") is None

    fork.rebuild("--accept", f"2@{new}")
    assert fork.show("more.txt") == "x\n"


def _read(fork: Fork) -> str:
    """What the command shown to read the code to accept prints."""
    [asked] = re.findall(r"`git (diff [^`]+)`", fork.told)
    return git.run(asked.split(), fork.root)


@pytest.mark.parametrize("accepted", [False, True])
def test_the_code_to_read_holds_what_a_merge_adds(fork: Fork, accepted: bool) -> None:
    old = fork.pull(2, mine=False, base="release")
    fork.configure("include: [2]")
    if accepted:
        fork.rebuild("--accept", f"2@{old}")
    git.run(["switch", "--quiet", "--detach", "b2"], fork.seed)
    fork.upstream("later.txt")
    git.run(["switch", "--quiet", "--detach", "b2"], fork.seed)
    git.run(["merge", "--quiet", "--no-ff", "--no-commit", "main"], fork.seed)
    (fork.seed / "hidden.txt").write_text("evil\n", encoding="utf-8")
    git.run(["add", "hidden.txt"], fork.seed)
    git.run(["commit", "--quiet", "-m", "merge"], fork.seed)
    git.run(["branch", "--quiet", "-f", "b2"], fork.seed)
    git.run(["push", "--quiet", str(fork.up), "b2:refs/pull/2/head"], fork.seed)

    assert fork.run() == 0
    assert "+evil" in _read(fork)


def test_what_was_accepted_stays_after_a_forced_push(fork: Fork) -> None:
    old = fork.pull(2, mine=False)
    fork.configure("include: [2]")
    fork.rebuild("--accept", f"2@{old}")
    fork.pulls.pop(2)
    fork.pull(2, "evil.txt", mine=False)
    fork.pull(1)
    fork.rebuild()

    assert fork.show("2.txt") == "x\n"
    assert fork.show("evil.txt") is None


@pytest.mark.parametrize(
    ("given", "said"),
    [
        ("2@{short}", "by its full sha"),
        ("3@{one}", "none of the open ones"),
        ("2@{one}", "no commit of PR #2"),
        ("2@" + "0" * 40, "no commit of PR #2"),
    ],
)
def test_only_a_commit_of_that_pull_request_is_accepted(
    fork: Fork, given: str, said: str
) -> None:
    one, two = fork.pull(1), fork.pull(2, mine=False)
    fork.configure("include: [2]")

    assert fork.run("--accept", given.format(one=one, short=two[:12])) == 1
    assert said in fork.told
    assert not fork.tree.exists()


# Conflicts


@pytest.mark.parametrize("new_clone", [False, True])
def test_a_conflict_resolved_once_is_not_asked_again(
    fork: Fork, new_clone: bool
) -> None:
    fork.conflict()
    fork.resolve(LINES.replace("five", "both"))
    assert fork.run("--continue") == 0
    assert fork.run("--push") == 0
    if new_clone:
        fork.clone()
    fork.upstream("text.txt", LINES.replace("nine", "NINE"))
    fork.pull(3)
    fork.rebuild()

    assert fork.show("text.txt") == LINES.replace("five", "both").replace(
        "nine", "NINE"
    )


@pytest.mark.parametrize("new_clone", [False, True])
def test_a_resolution_git_does_not_remember_is_replayed(
    fork: Fork, new_clone: bool
) -> None:
    fork.upstream("old.txt", LINES)
    fork.upstream("new.txt", LINES)
    git.run(["switch", "--quiet", "--detach", "main"], fork.seed)
    git.run(["rm", "--quiet", "old.txt"], fork.seed)
    git.run(["commit", "--quiet", "-m", "gone"], fork.seed)
    git.run(["branch", "--quiet", "gone"], fork.seed)
    fork.pull(1, "moved.txt", on="gone")
    fork.pull(2, "old.txt", LINES.replace("one", "ONE"))
    assert fork.run() == 1
    git.run(["rm", "--quiet", "old.txt"], fork.tree)
    fork.resolve(LINES.replace("one", "ONE"), "new.txt")
    assert fork.run("--continue") == 0, fork.told
    assert fork.run("--push") == 0
    if new_clone:
        fork.clone()
    fork.upstream("new.txt", LINES.replace("nine", "NINE"))
    fork.rebuild()

    assert fork.show("old.txt") is None
    assert fork.show("new.txt") == LINES.replace("one", "ONE").replace("nine", "NINE")


@pytest.mark.parametrize("attribute", ["binary", "-merge"])
def test_a_conflict_git_marks_nowhere_is_asked(fork: Fork, attribute: str) -> None:
    fork.upstream(".gitattributes", f"text.txt {attribute}\n")
    fork.conflict()
    fork.resolve(LINES.replace("five", "both"))
    assert fork.run("--continue") == 0
    fork.run("--push")
    fork.pull(3)
    fork.rebuild()
    assert fork.show("text.txt") == LINES.replace("five", "both")

    fork.pull(2, "text.txt", LINES.replace("five", "sinko"))
    assert fork.run() == 1
    assert "  text.txt" in fork.told


def test_a_conflict_in_a_file_that_shows_markers_is_asked(fork: Fork) -> None:
    sample = "<<<<<<< a sample\n=======\n>>>>>>> of markers\n"
    fork.upstream("text.txt", LINES + sample)
    fork.pull(1, "text.txt", LINES.replace("five", "FIVE") + sample)
    fork.pull(2, "text.txt", LINES.replace("five", "cinq") + sample)
    assert fork.run() == 1
    assert "  text.txt" in fork.told
    fork.resolve(LINES + sample)
    assert fork.run("--continue") == 0
    fork.run("--push")
    fork.upstream("text.txt", LINES.replace("nine", "NINE") + sample)
    fork.rebuild()

    assert fork.show("text.txt") == LINES.replace("nine", "NINE") + sample


def test_a_second_conflict_in_a_file_resolved_before_is_asked(fork: Fork) -> None:
    fork.conflict()
    fork.resolve(LINES.replace("five", "both"))
    assert fork.run("--continue") == 0
    fork.run("--push")
    both = LINES.replace("one", "ONE").replace("five", "FIVE")
    fork.pull(1, "text.txt", both)
    fork.pull(2, "text.txt", both.replace("FIVE", "cinq").replace("ONE", "uno"))

    assert fork.run() == 1
    assert "  text.txt" in fork.told
    assert "<<<<<<<" in (fork.tree / "text.txt").read_text()


@pytest.mark.parametrize("renamed", [False, True])
@pytest.mark.parametrize("ending", ["\n", "\r\n"])
def test_a_conflict_is_not_asked_again_once_a_pull_request_moved(
    fork: Fork, ending: str, renamed: bool
) -> None:
    lines = [f"line {n}{ending}" for n in range(40)]
    name = "new.txt" if renamed else "text.txt"

    def text(at: int, by: str, more: str = lines[30]) -> str:
        return "".join([*lines[:at], f"{by}{ending}", *lines[at + 1 : 30], more])

    fork.upstream("text.txt", text(5, "none"))
    fork.pull(1, "text.txt", text(5, "one"))
    git.run(["switch", "--quiet", "--detach", "main"], fork.seed)
    if renamed:
        git.run(["mv", "text.txt", name], fork.seed)
    git.run(["commit", "--quiet", "--allow-empty", "-m", "moved"], fork.seed)
    git.run(["branch", "--quiet", "moved"], fork.seed)
    fork.pull(2, name, text(5, "two"), on="moved")
    assert fork.run() == 1
    (fork.tree / name).write_bytes(text(5, "both").encode())
    git.run(["add", name], fork.tree)
    assert fork.run("--continue") == 0, fork.told
    assert fork.run("--push") == 0
    fork.pull(2, name, text(5, "two", f"more{ending}"))
    fork.rebuild()

    assert git.blob(f"{fork.there()}:{name}", fork.root) == (
        text(5, "both", f"more{ending}").encode()
    )


@pytest.mark.parametrize("ending", ["\n", "\r\n"])
def test_a_new_conflict_far_from_one_resolved_is_asked(fork: Fork, ending: str) -> None:
    lines = [f"line {n}{ending}" for n in range(40)]

    def text(**changed: str) -> str:
        return "".join(changed.get(f"l{n}", line) for n, line in enumerate(lines))

    fork.upstream("text.txt", text())
    fork.pull(1, "text.txt", text(l5=f"one{ending}"))
    fork.pull(2, "text.txt", text(l5=f"two{ending}"))
    assert fork.run() == 1
    fork.resolve(text(l5=f"both{ending}"))
    assert fork.run("--continue") == 0
    assert fork.run("--push") == 0
    fork.pull(1, "text.txt", text(l5=f"one{ending}", l30=f"one{ending}"))
    fork.pull(2, "text.txt", text(l5=f"two{ending}", l30=f"two{ending}"))

    assert fork.run() == 1
    assert "  text.txt" in fork.told
    assert (fork.tree / "text.txt").read_text().count("<<<<<<< ") == 2


@pytest.mark.parametrize("enabled", [False, True])
def test_the_resolutions_of_the_user_s_own_merges_are_apart(
    fork: Fork, enabled: bool
) -> None:
    kept = fork.root / ".git" / "rr-cache"
    if enabled:
        git.run(["config", "rerere.enabled", "true"], fork.root)
    fork.conflict()
    fork.resolve(LINES)
    assert fork.run("--continue") == 0
    fork.run("--push")
    fork.pull(3)
    fork.rebuild()

    assert not kept.exists() or not list(kept.iterdir())


def test_a_wrong_resolution_is_asked_again_once_aborted(fork: Fork) -> None:
    fork.conflict()
    fork.resolve("wrong\n")
    assert fork.run("--continue") == 0
    assert fork.run("--abort") == 0
    assert fork.run() == 1
    fork.resolve("wrong again\n")
    assert fork.run("--continue") == 0
    assert fork.run("--push") == 0

    fork.configure("exclude: [2]")
    fork.rebuild()
    fork.configure("")
    assert fork.run() == 1
    assert "stopped at b2 (#2)" in fork.told


def test_a_past_edit_that_conflicts_now_is_asked(fork: Fork) -> None:
    fork.upstream("new.txt", LINES)
    fork.conflict()
    fork.resolve(LINES)
    fork.resolve(LINES.replace("one", "ONE"), "new.txt")
    assert fork.run("--continue") == 0
    assert fork.run("--push") == 0
    fork.upstream("new.txt", LINES.replace("one", "uno"))

    assert fork.run() == 1
    assert "  new.txt" in fork.told
    assert fork.run("--continue") == 1
    fork.resolve(LINES.replace("one", "both"), "new.txt")
    assert fork.run("--continue") == 0
    assert fork.run("--push") == 0
    assert fork.show("new.txt") == LINES.replace("one", "both")


def test_a_merge_not_wholly_resolved_does_not_go_on(fork: Fork) -> None:
    fork.conflict()

    assert fork.run("--continue") == 1
    assert "still to resolve" in fork.told
    git.run(["add", "text.txt"], fork.tree)
    assert fork.run("--continue") == 1
    assert "conflict markers are left in text.txt" in fork.told
    fork.resolve(LINES)
    (fork.tree / "code.txt").write_text("changed\n", encoding="utf-8")
    assert fork.run("--continue") == 1
    assert "not staged" in fork.told
    assert fork.run() == 1
    assert "a build is under way" in fork.told
    assert fork.run("--push") == 1
    assert fork.there() == ""


def test_a_merge_undone_by_hand_is_done_again(fork: Fork) -> None:
    fork.conflict()
    git.run(["merge", "--abort"], fork.tree)

    assert fork.run("--continue") == 1
    assert "stopped at b2 (#2)" in fork.told
    assert "<<<<<<<" in (fork.tree / "text.txt").read_text()


def test_a_merge_committed_by_hand_goes_on(fork: Fork) -> None:
    fork.conflict()
    fork.resolve(LINES)
    git.run(["commit", "--quiet", "-m", "resolved"], fork.tree)
    assert fork.run("--continue") == 0
    assert fork.run("--push") == 0

    assert fork.merges()[1] == "Merge b2 (#2) into integration"
    assert fork.show("text.txt") == LINES


def test_a_commit_beside_the_merge_stops_it(fork: Fork) -> None:
    fork.conflict()
    git.run(["merge", "--abort"], fork.tree)
    made = fork.commit(fork.tree, "own.txt")

    assert fork.run("--continue") == 1
    assert "holds commits of its own" in fork.told
    assert git.head(fork.tree) == made


def test_skip_leaves_one_out_and_is_remembered(fork: Fork) -> None:
    fork.conflict()
    assert fork.run("--skip", "2") == 0
    assert fork.run("--push") == 0
    assert fork.merges() == ["Merge b1 (#1) into integration"]

    assert fork.run() == 0
    assert "nothing changed" in fork.told
    fork.pull(3)
    assert fork.run() == 1
    assert "stopped at b2 (#2)" in fork.told


def test_one_skipped_comes_back_with_new_commits(fork: Fork) -> None:
    fork.pull(1)
    fork.pull(2)
    assert fork.run() == 0
    assert fork.run("--skip", "2") == 0
    assert fork.run() == 0
    assert "nothing changed since that build" in fork.told
    fork.pull(2, "fixed.txt")
    fork.run()
    assert "nothing changed" not in fork.told
    fork.run("--abort")
    fork.rebuild()

    assert len(fork.merges()) == 2
    assert fork.show("fixed.txt") == "x\n"


def test_skip_takes_back_one_already_merged(fork: Fork) -> None:
    fork.conflict()
    fork.pull(3)
    fork.resolve(LINES)
    assert fork.run("--continue") == 0
    assert fork.run("--skip", "1") == 0
    assert fork.run("--push") == 0

    assert fork.merges() == ["Merge b2 (#2) into integration"]
    assert fork.show("text.txt") == LINES.replace("five", "cinq")
    assert fork.run("--skip", "1") == 1


# What was resolved by hand


BOTH = LINES.replace("five", "both")


def _held(fork: Fork) -> list[str]:
    """The worktrees of builds there are, by their folder's name."""
    listed = git.worktrees(fork.root)[1:]
    return [Path(entry[0].removeprefix("worktree ")).name for entry in listed]


def _by_hand(fork: Fork) -> None:
    """A merge on the branch, made by hand, that adds something."""
    git.run(["switch", "--quiet", "-c", "integration", "origin/main"], fork.root)
    three = fork.pull(3)
    git.run(["fetch", "--quiet", "upstream", "refs/pull/3/head"], fork.root)
    git.run(["merge", "--quiet", "--no-ff", "--no-commit", three], fork.root)
    (fork.root / "code.txt").write_text("more\n", encoding="utf-8")
    git.run(["commit", "--quiet", "-a", "-m", "by hand"], fork.root)


@pytest.mark.parametrize("args", [[], ["--skip", "3"]])
@pytest.mark.parametrize("step", ["_learn", "_go_on", "_save"])
def test_a_finished_build_stays_when_the_one_to_replace_it_fails(
    fork: Fork, monkeypatch: pytest.MonkeyPatch, step: str, args: list[str]
) -> None:
    fork.pull(3)
    fork.conflict()
    fork.resolve(BOTH)
    assert fork.run("--continue") == 0
    built, tree = git.head(fork.tree), fork.tree
    if not args:
        git.run(["switch", "--quiet", "-c", "fork"], fork.root)
        fork.commit(fork.root, "own.txt")
    done = getattr(integration.Build, step)

    def fails(self: integration.Build, *given: object, **named: object) -> None:
        if step != "_save":
            done(self, *given, **named)
        raise git.GitError("no space left")

    with monkeypatch.context() as patched:
        patched.setattr(integration.Build, step, fails)
        assert fork.run(*args) == 1
        assert "no space left" in fork.told

    assert (fork.tree, git.head(tree)) == (tree, built)
    assert len(_held(fork)) == 1
    assert fork.run("--push") == 0
    assert fork.there() == built
    assert fork.show("text.txt") == BOTH


def test_a_finished_build_stays_when_the_branch_holds_a_merge_to_take_first(
    fork: Fork,
) -> None:
    fork.conflict()
    fork.resolve(BOTH)
    assert fork.run("--continue") == 0
    built = git.head(fork.tree)
    _by_hand(fork)

    assert fork.run() == 1
    assert "by hand" in fork.told
    assert git.head(fork.tree) == built
    git.run(["switch", "--quiet", "main"], fork.root)
    git.run(["branch", "--quiet", "-D", "integration"], fork.root)
    assert fork.run("--push") == 0
    assert fork.show("text.txt") == BOTH


def test_a_build_cut_short_leaves_the_finished_one(
    fork: Fork, monkeypatch: pytest.MonkeyPatch
) -> None:
    fork.conflict()
    fork.resolve(BOTH)
    assert fork.run("--continue") == 0
    built = git.head(fork.tree)
    git.run(["switch", "--quiet", "-c", "fork"], fork.root)
    fork.commit(fork.root, "own.txt")

    def killed(_: integration.Build) -> None:
        raise git.GitError("killed")

    with monkeypatch.context() as patched:
        patched.setattr(integration.Build, "_go_on", killed)
        patched.setattr(integration.Build, "_sweep", lambda _: None)
        assert fork.run() == 1
    assert git.head(fork.tree) == built
    assert fork.run() == 1
    assert "another build is under way" in fork.told
    left = next(name for name in _held(fork) if name != fork.tree.name)
    assert str(fork.tree.parent / left) in fork.told

    shutil.rmtree(fork.tree.parent / left)
    fork.rebuild()
    assert fork.show("text.txt") == BOTH
    assert fork.show("own.txt") == "x\n"
    assert not _held(fork)


def test_what_was_resolved_stays_when_the_merges_after_it_fail(
    fork: Fork, monkeypatch: pytest.MonkeyPatch
) -> None:
    fork.pull(3)
    fork.conflict()
    fork.resolve(BOTH)

    def fails(*_: object) -> str:
        raise git.GitError("no space left")

    with monkeypatch.context() as patched:
        patched.setattr(integration.Build, "_merge", fails)
        assert fork.run("--continue") == 1
    assert fork.run() == 1
    assert "--continue" in fork.told
    assert fork.run("--continue") == 0
    assert fork.run("--push") == 0
    assert len(fork.merges()) == 3
    assert fork.show("text.txt") == BOTH


@pytest.mark.parametrize("skipped", ["1", "2"])
@pytest.mark.parametrize(
    "how", ["staged", "kept", "edited", "beside", "committed", "new"]
)
def test_skip_drops_nothing_resolved_in_the_merge_under_way(
    fork: Fork, skipped: str, how: str
) -> None:
    for name in ("text.txt", "other.txt"):
        fork.upstream(name, LINES)
    fork.pull(1, "text.txt", LINES.replace("five", "FIVE"))
    fork.pull(1, "other.txt", LINES.replace("five", "FIVE"))
    fork.pull(2, "text.txt", LINES.replace("five", "cinq"))
    fork.pull(2, "other.txt", LINES.replace("five", "cinq"))
    assert fork.run() == 1
    name = {"beside": "code.txt", "new": "new.txt"}.get(how, "text.txt")
    if how != "kept":
        (fork.tree / name).write_text(BOTH, encoding="utf-8")
    done = (fork.tree / name).read_text()
    if how in ("staged", "kept", "beside", "committed"):
        git.run(["add", name], fork.tree)
    if how == "committed":
        fork.resolve(BOTH, "other.txt")
        git.run(["commit", "--quiet", "-m", "resolved"], fork.tree)
    was = git.head(fork.tree)

    assert fork.run("--skip", skipped) == 1
    assert f"lost: {name}" in fork.told or f", {name}" in fork.told
    assert ("other.txt" in fork.told) == (how == "committed")
    assert (fork.tree / name).read_text() == done
    assert git.head(fork.tree) == was

    for each in ("text.txt", "other.txt", *(["code.txt"] if how == "beside" else [])):
        fork.resolve(BOTH, each)
    if how == "new":
        fork.resolve(BOTH, "new.txt")
    assert fork.run("--continue") == 0
    assert fork.run("--skip", skipped) == 0


def test_what_was_resolved_is_dropped_once_undone(fork: Fork) -> None:
    fork.conflict()
    fork.resolve(BOTH)
    assert fork.run("--skip", "2") == 1
    undo = re.search(r"`git (reset --hard \w+)` there", fork.told)
    assert undo
    git.run(undo[1].split(), fork.tree)

    assert fork.run("--skip", "2") == 0
    assert fork.run("--push") == 0
    assert fork.merges() == ["Merge b1 (#1) into integration"]


def test_continue_drops_nothing_done_after_a_merge_was_undone(fork: Fork) -> None:
    fork.conflict()
    git.run(["merge", "--abort"], fork.tree)
    (fork.tree / "text.txt").write_text(BOTH, encoding="utf-8")

    assert fork.run("--continue") == 1
    assert "lost: text.txt" in fork.told
    assert (fork.tree / "text.txt").read_text() == BOTH


def test_a_resolution_comes_back_with_the_one_skipped(fork: Fork) -> None:
    fork.conflict()
    fork.pull(3)
    fork.resolve(BOTH)
    assert fork.run("--continue") == 0
    assert fork.run("--skip", "2") == 0
    fork.pull(2, "later.txt")
    git.run(["switch", "--quiet", "-c", "fork"], fork.root)
    fork.commit(fork.root, "own.txt")
    fork.rebuild()

    assert len(fork.merges()) == 4
    assert fork.show("text.txt") == BOTH


def test_a_build_the_branch_makes_useless_is_not_dropped(fork: Fork) -> None:
    fork.upstream("text.txt", LINES)
    fork.pull(3)
    fork.rebuild()
    fork.pull(1, "text.txt", LINES.replace("five", "FIVE"))
    fork.pull(2, "text.txt", LINES.replace("five", "cinq"))
    assert fork.run() == 1
    fork.resolve(BOTH)
    assert fork.run("--continue") == 0
    built = git.head(fork.tree)
    fork.close(1)
    fork.close(2)

    assert fork.run() == 1
    assert "text.txt" in fork.told
    assert git.head(fork.tree) == built


def _settled(fork: Fork, name: str, how: str, *, renew: bool = True) -> None:
    """A file of a change request, settled by hand in its merge, then changed there."""
    fork.upstream(name, "\0zero\n")
    fork.conflict()
    fork.pull(2, name, "\0one\n")
    assert fork.run("--abort") == 0
    assert fork.run() == 1
    fork.resolve(BOTH)
    if how == "deleted":
        git.run(["rm", "--quiet", "--force", name], fork.tree)
    else:
        fork.resolve("\0mine\n", name)
    assert fork.run("--continue") == 0
    assert fork.run("--push") == 0
    if renew:
        fork.pull(2, name, "\0two\n")


@pytest.mark.parametrize("how", ["deleted", "changed"])
@pytest.mark.parametrize("answer", ["again", "git's"])
def test_an_edit_that_cannot_be_carried_over_is_asked(
    fork: Fork, how: str, answer: str
) -> None:
    _settled(fork, "data.bin", how)

    assert fork.run() == 1
    assert "  data.bin: " in fork.told
    assert fork.there()[:12] in fork.told
    assert ("had deleted it" in fork.told) == (how == "deleted")
    assert fork.run("--continue") == 1
    assert "still to resolve" in fork.told
    assert "data.bin" in fork.told

    if answer == "git's":
        git.run(["add", "data.bin"], fork.tree)
    elif how == "deleted":
        git.run(["rm", "--quiet", "data.bin"], fork.tree)
    else:
        git.run(["checkout", "--quiet", "--theirs", "data.bin"], fork.tree)
        git.run(["add", "data.bin"], fork.tree)
    assert fork.run("--continue") == 0
    wanted = {"deleted": None, "changed": "\0mine\n"}[how]
    if answer == "git's":
        wanted = "\0two\n"

    git.run(["switch", "--quiet", "-c", "fork"], fork.root)
    fork.commit(fork.root, "own.txt")
    fork.rebuild()
    assert fork.show("data.bin") == wanted
    assert fork.show("text.txt") == BOTH
    fork.pull(4)
    fork.rebuild()
    assert fork.show("data.bin") == wanted


def test_a_file_kept_by_hand_that_git_deletes_since_is_asked(fork: Fork) -> None:
    _settled(fork, "data.bin", "changed", renew=False)
    git.run(["switch", "--quiet", "--detach", "b2"], fork.seed)
    git.run(["rm", "--quiet", "data.bin"], fork.seed)
    git.run(["commit", "--quiet", "-m", "feat: drop"], fork.seed)
    git.run(["branch", "--quiet", "-f", "b2"], fork.seed)
    _push(fork, 2)

    assert fork.run() == 1
    assert "  data.bin: " in fork.told
    assert fork.run("--continue") == 1
    git.run(["checkout", "--quiet", "--theirs", "data.bin"], fork.tree)
    git.run(["add", "data.bin"], fork.tree)
    assert fork.run("--continue") == 0
    assert fork.run("--push") == 0
    assert fork.show("data.bin") == "\0mine\n"


@pytest.mark.parametrize("by_hand", [False, True])
def test_a_merge_that_brings_no_commit_is_resolved_too(
    fork: Fork, by_hand: bool
) -> None:
    _settled(fork, "data.bin", "changed", renew=False)
    fork.pull(1, "data.bin", "\0two\n")
    _reset(fork, 2, "b1")
    _push(fork, 2)

    assert fork.run() == 1
    assert "stopped at b2 (#2), 1 of 2 merged" in fork.told
    git.run(["checkout", "--quiet", "--theirs", "data.bin"], fork.tree)
    git.run(["add", "data.bin"], fork.tree)
    if by_hand:
        git.run(["commit", "--quiet", "-m", "resolved"], fork.tree)
    assert fork.run("--continue") == 0, fork.told
    assert fork.run("--push") == 0
    assert fork.show("data.bin") == "\0mine\n"


@pytest.mark.parametrize("answer", ["again", "git's"])
def test_a_file_kept_by_hand_that_became_a_folder_is_asked(
    fork: Fork, answer: str
) -> None:
    _settled(fork, "data", "changed", renew=False)
    git.run(["switch", "--quiet", "--detach", "b2"], fork.seed)
    git.run(["rm", "--quiet", "data"], fork.seed)
    fork.commit(fork.seed, "data/in.txt")
    _push(fork, 2)

    assert fork.run() == 1
    assert "  data: " in fork.told
    assert fork.run("--continue") == 1
    if answer == "again":
        git.run(["rm", "--force", "--quiet", "data/in.txt"], fork.tree)
        git.run(["checkout", "--quiet", "--theirs", "data"], fork.tree)
        git.run(["add", "data"], fork.tree)
    else:
        given = re.search(r"`git (update-index --force-remove data)`", fork.told_before)
        assert given
        git.run(given[1].split(), fork.tree)
    assert fork.run("--continue") == 0, fork.told
    assert fork.run("--push") == 0
    kept = "data/in.txt" if answer == "git's" else "data"
    listed = git.run(["ls-tree", "-r", "--name-only", fork.there(), "data"], fork.root)
    assert listed == f"{kept}\n"


@pytest.mark.parametrize("became", ["nothing", "a folder"])
@pytest.mark.parametrize("answer", ["again", "git's"])
def test_the_answer_for_a_file_git_deletes_is_kept_in_the_next_builds(
    fork: Fork, became: str, answer: str
) -> None:
    _settled(fork, "data", "changed", renew=False)
    git.run(["switch", "--quiet", "--detach", "b2"], fork.seed)
    git.run(["rm", "--quiet", "data"], fork.seed)
    fork.commit(fork.seed, "data/in.txt" if became == "a folder" else "other.txt")
    _push(fork, 2)
    assert fork.run() == 1
    if answer == "git's":
        git.run(["update-index", "--force-remove", "data"], fork.tree)
    else:
        git.run(["rm", "-r", "-f", "-q", "--ignore-unmatch", "data/in.txt"], fork.tree)
        git.run(["checkout", "--quiet", "--theirs", "data"], fork.tree)
        git.run(["add", "data"], fork.tree)
    assert fork.run("--continue") == 0, fork.told
    git.run(["switch", "--quiet", "-c", "fork"], fork.root)
    fork.commit(fork.root, "own.txt")
    fork.rebuild()

    listed = git.run(["ls-tree", "-r", "--name-only", fork.there(), "data"], fork.root)
    folder = "data/in.txt\n" if became == "a folder" else ""
    assert listed == (folder if answer == "git's" else "data\n")


def test_skip_keeps_what_the_branch_had_resolved(fork: Fork) -> None:
    fork.upstream("text.txt", LINES)
    fork.pull(2, "text.txt", LINES.replace("five", "FIVE"))
    fork.pull(3, "text.txt", LINES.replace("five", "cinq"))
    assert fork.run() == 1
    fork.resolve(BOTH)
    assert fork.run("--continue") == 0
    assert fork.run("--push") == 0
    fork.pull(1, "text.txt", LINES.replace("five", "uno").replace("four", "quatro"))
    assert fork.run() == 1
    assert "stopped at b2 (#2)" in fork.told
    fork.resolve("all\n")
    assert fork.run("--continue") == 1
    fork.resolve("all of them\n")
    assert fork.run("--continue") == 0

    assert fork.run("--skip", "1") == 0, fork.told
    assert fork.run("--push") == 0
    assert fork.show("text.txt") == BOTH


@pytest.mark.parametrize("skipped", ["3", "1", "4"])
def test_a_merge_git_refuses_is_dropped_only_with_its_pull_request(
    fork: Fork, skipped: str
) -> None:
    fork.pull(1)
    git.run(["switch", "--quiet", "--orphan", "apart"], fork.seed)
    fork.commit(fork.seed, "apart.txt")
    fork.pull(3, "3.txt", on="apart")
    fork.pull(4)
    assert fork.run() == 1
    assert "git refuses to merge it" in fork.told
    three = fork.pulls[3]["headRefName"]
    given = ["--no-ff", "--quiet", "--allow-unrelated-histories", "-m", "by hand"]
    git.run(["merge", *given, git.resolve(three, fork.seed)], fork.tree)
    assert fork.run("--continue") == 0, fork.told
    built, tree = git.head(fork.tree), fork.tree

    if skipped == "3":
        assert fork.run("--skip", "3") == 0, fork.told
        assert fork.run("--push") == 0
        assert len(fork.merges()) == 2
        return
    assert fork.run("--skip", skipped) == 1
    assert "`pacenotes integrate --skip 3`" in fork.told
    assert (fork.tree, git.head(tree)) == (tree, built)
    assert fork.run("--push") == 0
    assert fork.show("3.txt") == "x\n"


def test_a_file_that_git_would_not_convert_back_is_asked(fork: Fork) -> None:
    fork.upstream("new.txt", LINES)
    fork.conflict()
    fork.resolve(LINES)
    fork.resolve(LINES.replace("one", "ONE"), "new.txt")
    assert fork.run("--continue") == 0
    assert fork.run("--push") == 0
    fork.upstream("new.txt", LINES.replace("one", "uno"))
    git.run(["config", "core.autocrlf", "true"], fork.root)
    git.run(["config", "core.safecrlf", "true"], fork.root)

    assert fork.run() == 1
    assert "  new.txt" in fork.told
    assert fork.run("--skip", "2") == 0, fork.told


@pytest.mark.parametrize("side", ["ours", "theirs"])
def test_the_versions_of_a_text_asked_again_are_told(fork: Fork, side: str) -> None:
    now = LINES.replace("one", "uno")
    mine = LINES.replace("one", "ONE")
    fork.upstream("new.txt", LINES)
    fork.conflict()
    fork.resolve(LINES)
    fork.resolve(mine, "new.txt")
    assert fork.run("--continue") == 0
    assert fork.run("--push") == 0
    fork.upstream("new.txt", now)
    assert fork.run() == 1
    assert "marked in the file" in fork.told
    assert f"`git checkout --{side}`" in fork.told
    git.run(["checkout", "--quiet", f"--{side}", "new.txt"], fork.tree)
    git.run(["add", "new.txt"], fork.tree)

    assert fork.run("--continue") == 0, fork.told
    assert fork.run("--push") == 0
    assert fork.show("new.txt") == (now if side == "ours" else mine)


def _submodule(where: Path, at: str) -> None:
    git.run(["update-index", "--add", "--cacheinfo", f"160000,{at},sub"], where)


def _pull_submodule(fork: Fork, at: str) -> None:
    git.run(["switch", "--quiet", "--detach", "b2"], fork.seed)
    _submodule(fork.seed, at)
    git.run(["commit", "--quiet", "-m", "feat: sub"], fork.seed)
    git.run(["branch", "--quiet", "-f", "b2"], fork.seed)
    _push(fork, 2)
    git.run(["rm", "--quiet", "--cached", "sub"], fork.seed)
    git.run(["reset", "--quiet", "--hard"], fork.seed)


@pytest.mark.parametrize("answer", ["again", "git's"])
def test_a_submodule_moved_by_hand_is_asked_with_its_commit(
    fork: Fork, answer: str
) -> None:
    one, mine, two = (letter * 40 for letter in "abc")
    fork.conflict()
    assert fork.run("--abort") == 0
    _pull_submodule(fork, one)
    assert fork.run() == 1
    fork.resolve(BOTH)
    _submodule(fork.tree, mine)
    assert fork.run("--continue") == 0, fork.told
    assert fork.run("--push") == 0
    _pull_submodule(fork, two)

    assert fork.run() == 1
    assert "  sub: " in fork.told
    assert fork.run("--continue") == 1
    given = re.findall(r"`git (update-index --cacheinfo \S+)`", fork.told_before)
    assert len(given) == 2
    git.run(given[answer != "again"].split(), fork.tree)
    assert fork.run("--continue") == 0, fork.told
    assert fork.run("--push") == 0
    wanted = mine if answer == "again" else two
    assert wanted in git.run(["ls-tree", fork.there(), "sub"], fork.root)


@pytest.mark.parametrize("changed", [False, True])
def test_a_mode_set_by_hand_is_kept(fork: Fork, changed: bool) -> None:
    fork.conflict()
    fork.pull(2, "run.sh", LINES)
    assert fork.run("--abort") == 0
    assert fork.run() == 1
    fork.resolve(BOTH)
    git.run(["update-index", "--chmod=+x", "run.sh"], fork.tree)
    (fork.tree / "run.sh").chmod(0o755)
    assert fork.run("--continue") == 0, fork.told
    assert fork.run("--push") == 0
    if changed:
        fork.pull(2, "run.sh", LINES.replace("one", "ONE"))
    fork.pull(4)
    fork.rebuild()

    listed = git.run(["ls-tree", fork.there(), "run.sh"], fork.root)
    assert listed.startswith("100755")


@pytest.mark.parametrize("mark", ["\u2028", "\u0085", "\f", "\v", "\r", "\x1e"])
def test_any_subject_is_read(fork: Fork, mark: str) -> None:
    fork.pull(1)
    git.run(["switch", "--quiet", "-c", "fork"], fork.root)
    file = fork.root / "own.txt"
    file.write_text("x\n", encoding="utf-8")
    git.run(["add", "own.txt"], fork.root)
    git.run(["commit", "--quiet", "-m", f"feat: a{mark}b"], fork.root)
    git.run(["branch", "--quiet", "integration"], fork.root)
    fork.rebuild()

    assert len(fork.merges()) == 2
    assert fork.run() == 0, fork.told
    assert "nothing changed" in fork.told


@pytest.mark.parametrize("mark", ["\u2028", "\u0085", "\f", "\r"])
def test_any_subject_is_counted_once(fork: Fork, mark: str) -> None:
    git.run(["commit", "--quiet", "--allow-empty", "-m", f"a{mark}b"], fork.root)
    git.run(["push", "--quiet", "origin", "main"], fork.root)
    fork.pull(1)

    assert fork.run() == 0, fork.told
    assert "holds 1 commit(s)" in fork.told
    assert "1 of them on no other branch" in fork.told


# The branch kept until the end


@pytest.mark.parametrize("ended", ["stopped", "aborted", "built"])
def test_the_branch_is_unchanged_until_pushed(fork: Fork, ended: str) -> None:
    fork.pull(3)
    fork.rebuild()
    was = fork.there()
    if ended == "built":
        fork.pull(4)
        assert fork.run() == 0
    else:
        fork.pull(1, "code.txt", "one\n")
        fork.pull(2, "code.txt", "two\n")
        assert fork.run() == 1
    if ended == "aborted":
        assert fork.run("--abort") == 0
        assert not (fork.root / integration.FOLDER).exists()

    assert (fork.here(), fork.there()) == (was, was)
    assert git.branch(fork.root) == "main"
    assert not git.changed(fork.root)


@pytest.mark.parametrize("on_origin", [True, False])
def test_a_commit_from_nowhere_known_stops_the_rebuild(
    fork: Fork, on_origin: bool
) -> None:
    fork.pull(1)
    fork.rebuild()
    git.run(["switch", "--quiet", "integration"], fork.root)
    stray = fork.commit(fork.root, "stray.txt")
    if on_origin:
        git.run(["push", "--quiet", "origin", "integration"], fork.root)
    was = fork.there()
    fork.pull(2)

    assert fork.run() == 1
    assert f"{stray[:12]} feat: stray.txt" in fork.told
    request, own = "the pull request it belongs to", "`pacenotes pr --local`, when"
    assert fork.told.index(request) < fork.told.index(own)
    assert (fork.here(), fork.there()) == (stray, was)
    assert not fork.tree.exists()

    git.run(["switch", "--quiet", "-c", "fork", "upstream/main"], fork.root)
    fork.commit(fork.root, "own.txt")
    git.run(["cherry-pick", stray], fork.root)
    fork.rebuild()
    assert fork.show("stray.txt") == "x\n"


def test_the_fork_s_commits_another_clone_never_pushed_are_not_lost(
    fork: Fork,
) -> None:
    git.run(["switch", "--quiet", "-c", "fork"], fork.root)
    own = fork.commit(fork.root, "own.txt")
    fork.rebuild()
    git.run(["commit", "--quiet", "--amend", "-m", "feat: amended"], fork.root)
    fork.rebuild()
    own = git.head(fork.root)
    fork.configure("")
    fork.clone()
    fork.pull(1)

    assert fork.run() == 1
    assert own[:12] in fork.told


def test_a_merge_made_by_hand_is_kept_only_when_it_adds_something(fork: Fork) -> None:
    fork.pull(1)
    fork.rebuild()
    git.run(["switch", "--quiet", "integration"], fork.root)
    two = fork.pull(2)
    git.run(["fetch", "--quiet", "upstream", "refs/pull/2/head"], fork.root)
    git.run(["merge", "--quiet", "--no-ff", "-m", "by hand", two], fork.root)
    fork.rebuild()
    assert len(fork.merges()) == 2

    three = fork.pull(3)
    git.run(["fetch", "--quiet", "upstream", "refs/pull/3/head"], fork.root)
    git.run(["merge", "--quiet", "--no-ff", "--no-commit", three], fork.root)
    (fork.root / "code.txt").write_text("more\n", encoding="utf-8")
    git.run(["commit", "--quiet", "-a", "-m", "by hand"], fork.root)

    assert fork.run() == 1
    assert "by hand" in fork.told


def test_nothing_changed_builds_and_pushes_nothing(
    fork: Fork, monkeypatch: pytest.MonkeyPatch
) -> None:
    fork.pull(1)
    fork.rebuild()
    was = fork.there()
    pushed: list[str] = []
    monkeypatch.setattr(integration, "push_over", lambda name, *_: pushed.append(name))
    monkeypatch.setattr(integration.Build, "start", lambda *_: pytest.fail("built"))

    assert fork.run() == 0
    assert "nothing changed" in fork.told
    assert fork.there() == was
    assert not pushed


def test_a_clone_behind_origin_s_is_brought_up_to_it(fork: Fork) -> None:
    fork.pull(1)
    fork.rebuild()
    was = fork.here()
    fork.pull(2)
    fork.rebuild()
    git.run(["branch", "--quiet", "-f", "integration", was], fork.root)

    assert fork.run() == 0
    assert "nothing changed" in fork.told
    assert fork.here() == fork.there()


def test_a_finished_build_is_not_replaced_by_another(fork: Fork) -> None:
    fork.pull(1)
    assert fork.run() == 0
    built = git.head(fork.tree)
    theirs = fork.pull(2, mine=False)
    fork.configure("include: [2]")
    assert fork.run() == 0
    assert "nothing changed since that build" in fork.told
    fork.pull(3)

    assert fork.run() == 1
    assert "a build is finished" in fork.told
    assert git.head(fork.tree) == built

    fork.rebuild("--accept", f"2@{theirs}")
    assert len(fork.merges()) == 3


@pytest.mark.parametrize(
    "how", ["accept", "moved", "own branch", "upstream too", "pull request too"]
)
def test_what_was_resolved_in_a_build_replaced_is_not_asked_again(
    fork: Fork, how: str
) -> None:
    fork.conflict()
    fork.resolve(LINES.replace("five", "both"))
    assert fork.run("--continue") == 0
    if how == "accept":
        theirs = fork.pull(3, mine=False)
        fork.configure("include: [3]")
        fork.rebuild("--accept", f"3@{theirs}")
    elif how == "moved":
        git.run(["push", "--quiet", str(fork.me), "+main:integration"], fork.seed)
        fork.rebuild()
    else:
        git.run(["switch", "--quiet", "-c", "fork"], fork.root)
        fork.commit(fork.root, "own.txt")
        if how == "upstream too":
            fork.upstream("up.txt")
        if how == "pull request too":
            fork.pull(1, "later.txt")
        fork.rebuild()
        assert fork.show("own.txt") == "x\n"

    assert fork.show("text.txt") == LINES.replace("five", "both")


def test_two_builds_do_not_start_at_once(fork: Fork) -> None:
    fork.pull(1)
    (fork.root / integration.FOLDER).mkdir(parents=True)

    assert fork.run() == 1
    assert "still running, or cut short" in fork.told
    build = integration.Build(fork.root, "integration", "fork", "#")
    state = integration.State(base=git.head(fork.root), lease="", here="", items=[])
    with pytest.raises(git.GitError, match="another build is under way"):
        build.start(state, integration.Known([], []))
    assert (fork.root / integration.FOLDER).is_dir()
    assert fork.run("--abort") == 0
    fork.rebuild()


@pytest.mark.parametrize("exists", [True, False])
def test_a_push_made_meanwhile_is_not_overwritten(fork: Fork, exists: bool) -> None:
    fork.pull(1)
    if exists:
        fork.rebuild()
        fork.pull(2)
    was = fork.here()
    assert fork.run() == 0
    git.run(["push", "--quiet", str(fork.me), "+main:integration"], fork.seed)
    theirs = fork.there()

    assert fork.run("--push") == 1
    assert "moved on origin meanwhile" in fork.told
    assert (fork.here(), fork.there()) == (was, theirs)


def test_a_commit_made_here_meanwhile_is_not_overwritten(fork: Fork) -> None:
    fork.pull(1)
    fork.rebuild()
    fork.pull(2)
    was = fork.there()
    assert fork.run() == 0
    git.run(["switch", "--quiet", "integration"], fork.root)
    fork.commit(fork.root, "stray.txt")

    assert fork.run("--push") == 1
    assert "moved here since the build started" in fork.told
    assert fork.there() == was


def test_a_checkout_with_changes_pending_is_not_moved(fork: Fork) -> None:
    fork.pull(1)
    fork.rebuild()
    git.run(["switch", "--quiet", "integration"], fork.root)
    was = fork.here()
    (fork.root / "code.txt").write_text("pending\n", encoding="utf-8")
    fork.pull(2)
    assert fork.run() == 0
    assert fork.run("--push") == 0

    assert "not moved here" in fork.told
    assert "changes pending" in fork.told
    assert fork.here() == was != fork.there()
    assert (fork.root / "code.txt").read_text() == "pending\n"

    git.run(["restore", "code.txt"], fork.root)
    assert fork.run() == 0
    assert fork.here() == fork.there()
    assert (fork.root / "2.txt").exists()


@pytest.mark.parametrize("args", [["--push"], ["--skip", "1"], []])
@pytest.mark.parametrize("kind", ["commit", "staged", "changed", "new"])
def test_what_is_done_in_a_finished_build_is_not_dropped(
    fork: Fork, args: list[str], kind: str
) -> None:
    fork.pull(1)
    assert fork.run() == 0
    file = fork.tree / ("new.txt" if kind == "new" else "code.txt")
    if kind == "commit":
        fork.commit(fork.tree, "code.txt", "fix\n")
    file.write_text("fix\n", encoding="utf-8")
    if kind == "staged":
        git.run(["add", "code.txt"], fork.tree)
    if not args:
        git.run(["push", "--quiet", str(fork.me), "+main:integration"], fork.seed)

    assert fork.run(*args) == 1
    assert "holds commits" in fork.told or f"lost: {file.name}" in fork.told
    assert file.read_text() == "fix\n"


def test_files_the_tests_left_do_not_reach_the_next_merges(fork: Fork) -> None:
    fork.conflict()
    fork.resolve(LINES)
    assert fork.run("--continue") == 0
    (fork.tree / "report.xml").write_text("x\n", encoding="utf-8")
    assert fork.run("--skip", "1") == 1
    (fork.tree / "report.xml").unlink()
    assert fork.run("--skip", "1") == 0


# The fork's default branch


@pytest.mark.parametrize("checked_out", [True, False])
def test_the_fork_s_default_branch_follows(fork: Fork, checked_out: bool) -> None:
    if not checked_out:
        git.run(["switch", "--quiet", "-c", "other"], fork.root)
    up = fork.upstream("later.txt")

    assert fork.run() == 0
    assert (fork.here("main"), fork.there("main")) == (up, up)
    assert (fork.root / "later.txt").exists() is checked_out
    assert not git.changed(fork.root)


def _gathered(fork: Fork) -> str:
    """The fork's default branch, holding a pull request and a commit of its own."""
    one = fork.pull(1)
    git.run(["fetch", "--quiet", "upstream", "refs/pull/1/head"], fork.root)
    git.run(["merge", "--quiet", "--no-ff", "-m", "Merge b1", one], fork.root)
    git.run(["push", "--quiet", "origin", "main"], fork.root)
    return fork.there("main")


def test_a_default_branch_of_its_own_is_left(fork: Fork) -> None:
    was = _gathered(fork)
    up = fork.upstream("later.txt")

    assert fork.run() == 0
    assert (fork.here("main"), fork.there("main")) == (was, was)
    assert f"--move-default {was}" in fork.told

    for wrong in (up, was[:12]):
        assert fork.run("--abort") == 0
        assert fork.run("--move-default", wrong) == 1
        assert (fork.here("main"), fork.there("main")) == (was, was)
        assert fork.there() == ""


def test_the_default_branch_is_moved_over_once_approved(fork: Fork) -> None:
    was = _gathered(fork)
    up = fork.upstream("later.txt")

    assert fork.run("--move-default", was) == 0
    assert (fork.here("main"), fork.there("main")) == (up, up)
    assert (fork.here(), fork.there()) == (was, was)
    assert not git.changed(fork.root)
    fork.rebuild()
    assert fork.merges() == ["Merge b1 (#1) into integration"]
    assert fork.run("--move-default", was) == 0
    assert "holds nothing upstream lacks" in fork.told


def test_a_default_branch_ahead_here_is_not_moved_over(fork: Fork) -> None:
    was = _gathered(fork)
    here = fork.commit(fork.root, "mine.txt")

    assert fork.run("--move-default", was) == 1
    assert (fork.here("main"), fork.there("main")) == (here, was)


# The mode, and what other commands say


def test_out_of_the_mode_nothing_is_done(fork: Fork) -> None:
    fork.pull(1)
    git.run(["remote", "remove", "upstream"], fork.root)

    for args in ([], ["--push"], ["--abort"], ["--move-default", "0" * 40]):
        assert fork.run(*args) == 1
        assert "not in contribution mode" in fork.told
    assert not (fork.root / integration.FOLDER).exists()
    assert fork.there() == ""


@pytest.mark.parametrize("name", ["main", "fork", "--force"])
def test_a_branch_a_rebuild_would_overwrite_is_refused(fork: Fork, name: str) -> None:
    fork.configure(f"integration: {name}")

    assert fork.run() == 1
    assert "contribution.integration" in fork.told or "no branch name" in fork.told


@pytest.mark.parametrize("args", [[], ["--move-default"]])
def test_the_fork_s_own_branch_is_not_its_default_one(
    fork: Fork, args: list[str]
) -> None:
    was = _gathered(fork)
    fork.configure("branch: main")

    assert fork.run(*args, *([was] if args else [])) == 1
    assert "contribution.branch: main" in fork.told
    assert (fork.here("main"), fork.there("main")) == (was, was)


def test_pr_says_the_integration_branch_is_behind(fork: Fork) -> None:
    mode = contribution.at(fork.root)
    assert mode is not None
    assert contribution.left_behind(mode, 1, fork.root) == ""
    fork.pull(1)
    fork.rebuild()
    git.run(["switch", "--quiet", "--detach", fork.here()], fork.root)
    assert contribution.left_behind(mode, 1, fork.root) == ""
    fork.commit(fork.root, "more.txt")
    assert "pacenotes integrate" in contribution.left_behind(mode, 1, fork.root)
    mode = replace(mode, exclude=(1,))
    assert contribution.left_behind(mode, 1, fork.root) == ""


@pytest.mark.parametrize(
    ("branch", "read"),
    [("fork", 9), ("integration", 9), ("main", 9), ("feat-8-theirs", 5)],
)
@pytest.mark.parametrize("on_origin", [True, False])
def test_only_the_fork_s_branches_give_its_configuration(
    fork: Fork, branch: str, read: int, on_origin: bool
) -> None:
    git.run(["fetch", "--quiet", "upstream"], fork.root)
    git.run(["switch", "--quiet", "--detach"], fork.root)
    fork.commit(fork.root, ".pacenotes/config.yaml", "next: {limit: 9}\n")
    ref = f"HEAD:refs/heads/{branch}"
    git.run(["push", "--quiet", "origin" if on_origin else ".", ref], fork.root)
    git.run(["switch", "--quiet", "--detach", "upstream/main"], fork.root)

    assert fork.run("next.limit", command="config") == 0
    assert fork.told == f"{read}\n"


@pytest.mark.parametrize("own", [True, False])
def test_a_pull_request_merged_in_gives_no_configuration(fork: Fork, own: bool) -> None:
    if own:
        git.run(["switch", "--quiet", "-c", "fork"], fork.root)
        fork.commit(fork.root, ".pacenotes/config.yaml", "next: {limit: 9}\n")
        git.run(["switch", "--quiet", "main"], fork.root)
    fork.pull(1, ".pacenotes/other.yaml")
    theirs = fork.pull(2, ".pacenotes/config.yaml", "next: {limit: 3}\n", mine=False)
    personal = Path.home() / ".pacenotes" / "config.yaml"
    personal.parent.mkdir(parents=True)
    personal.write_text("contribution: {include: [2]}\n", encoding="utf-8")
    if fork.run("--accept", f"2@{theirs}"):
        fork.resolve("next: {limit: 4}\n", ".pacenotes/config.yaml")
        assert fork.run("--continue") == 0
    assert fork.run("--push") == 0
    if own:
        git.run(["branch", "--quiet", "-D", "fork"], fork.root)
    config._loaded.clear()
    config._contributing.clear()

    assert config.at(fork.root).get("next.limit") == (9 if own else 5)


def test_the_change_requests_are_read_over_the_notes_of_the_fork(fork: Fork) -> None:
    fork.pull(1)
    fork.pull(2, mine=False)
    fork.configure("include: [2]")
    fork.run()
    host = hosts.find(None)

    assert isinstance(host, Upstream)
    assert [pull.number for pull in host.my_change_requests()] == [1]
    assert host.head_ref(2) == "refs/pull/2/head"
    assert host.change_request(2).head == "b2"


def test_the_notes_of_the_fork_are_left_alone(fork: Fork) -> None:
    kept = notes.Notes.at(fork.root)
    kept.change_pull(1, "review", lambda note: setattr(note, "review", "read"))
    at = fork.there(store.BRANCH)
    assert at
    fork.pull(1)
    fork.rebuild()
    fork.pull(2, mine=False)
    fork.configure("include: [2]")
    fork.run()
    kept.change_issue(3, "labels", lambda note: note.labels.append("size:S"))
    fork.pull(1, "later.txt")
    fork.rebuild()

    assert fork.merges() == ["Merge b1 (#1) into integration"]
    assert git.holds(fork.there(store.BRANCH), at, fork.root)
    assert notes.Notes.at(fork.root).pull(1)
    ignored = git.exclude_file(fork.root).read_text().splitlines()
    assert {store.IGNORED, f"/{integration.FOLDER.as_posix()}/"} <= {*ignored}
    assert git.run(["status", "--porcelain"], fork.root) == ""


@pytest.mark.parametrize("key", ["branch", "integration"])
def test_the_branch_of_the_notes_is_never_replaced(fork: Fork, key: str) -> None:
    fork.pull(1)
    fork.configure(f"{key}: {store.BRANCH}")

    assert fork.run() == 1
    assert "keeps the fork's notes" in fork.told


@pytest.mark.parametrize("name", ["fork", "integration"])
def test_the_configuration_is_as_a_merge_settled_it(fork: Fork, name: str) -> None:
    path = ".pacenotes/config.yaml"
    git.run(["switch", "--quiet", "-c", name], fork.root)
    fork.commit(fork.root, path, "next: {limit: 9}\n")
    fork.upstream(path, "next: {limit: 3}\n")
    git.run(["fetch", "--quiet", "upstream"], fork.root)
    with pytest.raises(git.GitError):
        git.run(["merge", "--quiet", "upstream/main"], fork.root)
    (fork.root / path).write_text("next: {limit: 7}\n", encoding="utf-8")
    git.run(["commit", "--quiet", "-a", "-m", "merge upstream"], fork.root)
    git.run(["switch", "--quiet", "main"], fork.root)

    assert config.at(fork.root).get("next.limit") == 7


def test_the_fork_s_own_branch_is_read_before_the_others(fork: Fork) -> None:
    git.run(["fetch", "--quiet", "upstream"], fork.root)
    for limit, name in enumerate(("main", "integration", "fork"), start=2):
        git.run(["switch", "--quiet", "--detach", "upstream/main"], fork.root)
        text = f"next: {{limit: {limit}}}\n"
        fork.commit(fork.root, ".pacenotes/config.yaml", text)
        git.run(["branch", "--force", name], fork.root)
        git.run(["switch", "--quiet", "--detach", "upstream/main"], fork.root)
        config._loaded.clear()
        assert config.at(fork.root).get("next.limit") == limit


def test_a_file_the_fork_s_branch_has_from_upstream_is_not_the_fork_s(
    fork: Fork,
) -> None:
    git.run(["switch", "--quiet", "-c", "integration"], fork.root)
    fork.commit(fork.root, ".pacenotes/config.yaml", "next: {limit: 9}\n")
    git.run(["switch", "--quiet", "main"], fork.root)
    fork.upstream(".pacenotes/config.yaml", "next: {limit: 3}\n")
    git.run(["fetch", "--quiet", "upstream"], fork.root)
    git.run(["branch", "--quiet", "fork", "upstream/main"], fork.root)

    assert config.at(fork.root).get("next.limit") == 9


def test_the_fork_s_configuration_stays_out_of_the_integration_branch(
    fork: Fork,
) -> None:
    fork.pull(1)
    fork.pull(2, mine=False)
    refs = ["for-each-ref", "--format=%(refname) %(objectname)"]

    def code() -> list[str]:
        listed = git.run(refs, fork.root).splitlines()
        return [ref for ref in listed if store.BRANCH not in ref.split()[0].split("/")]

    before = code()
    assert fork.run("set", "contribution.exclude", "2", command="fork") == 0
    assert fork.run("set", "review.passes", "3", command="fork") == 0
    assert fork.run("unset", "review.passes", command="fork") == 0
    assert code() == before
    assert git.run(["status", "--porcelain"], fork.root) == ""

    fork.rebuild()

    assert fork.merges() == ["Merge b1 (#1) into integration"]
    held = git.run(["ls-tree", "-r", "--name-only", fork.here()], fork.root)
    assert "config" not in held


@pytest.mark.parametrize("name", ["pacenotes", "pacenotes/all"])
def test_the_integration_branch_does_not_take_the_name_of_the_notes(
    fork: Fork, name: str
) -> None:
    fork.pull(1)
    fork.configure(f"integration: {name}")

    assert fork.run() == 1

    assert "name another branch" in fork.told
