"""The base branch of several pull requests, built on throwaway repositories."""

from __future__ import annotations

import json
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from pacenotes import contribution, git, integration, stack

from .test_integrate import LINES, UP, Fork, fork
from .test_local import Local, local

__all__ = ["fork", "local"]

pytestmark = [pytest.mark.spawns, pytest.mark.real_host]
FILE = "text.txt"


@dataclass
class Stack:
    """`fork`, whose pull requests are also branches of origin."""

    fork: Fork

    def pull(
        self, number: int, name: str = "", text: str = "x\n", on: str = "main"
    ) -> str:
        made = self.fork.pull(number, name, text, on=on)
        ref = f"+{made}:refs/heads/b{number}"
        git.run(["push", "--quiet", str(self.fork.me), ref], self.fork.seed)
        return made

    def merge(self, number: int) -> str:
        """Upstream merges it, squashed."""
        seed = self.fork.seed
        git.run(["switch", "--quiet", "--detach", "main"], seed)
        git.run(["merge", "--quiet", "--squash", f"b{number}"], seed)
        git.run(["commit", "--quiet", "-m", f"squash {number}"], seed)
        made = git.head(seed)
        git.run(["branch", "--quiet", "-f", "main", made], seed)
        git.run(["push", "--quiet", str(self.fork.up), "main"], seed)
        self.fork.close(number, "MERGED")
        return made

    def run(self, *args: str) -> int:
        return self.fork.run(*args, command="stack")

    def built(self, *args: str) -> str:
        """The commit of the base branch the command names."""
        assert self.run(*args) == 0, self.fork.told
        return self.fork.here(self.named)

    @property
    def named(self) -> str:
        """What is on stdout, which the fork's runner puts first."""
        return self.fork.told.splitlines()[0]

    @property
    def told(self) -> str:
        return self.fork.told

    @property
    def tree(self) -> Path:
        folder = git.main_checkout(self.fork.root) / stack.FOLDER
        state = json.loads((folder / "state.json").read_text("utf-8"))
        return folder / str(state["tree"])

    def resolve(self, text: str) -> None:
        (self.tree / FILE).write_text(text, encoding="utf-8")
        git.run(["add", FILE], self.tree)

    def conflict(self) -> None:
        self.fork.upstream(FILE, LINES)
        self.pull(1, FILE, LINES.replace("five", "FIVE"))
        self.pull(2, FILE, LINES.replace("five", "cinq"))
        assert self.run("1", "2") == 1
        assert "stack/1-2: stopped at b2 (#2), 1 of 2 merged" in self.told
        assert f"  {FILE}" in self.told
        assert str(self.tree) in self.told

    def change(self, name: str, on: str, file: str = "own.txt") -> str:
        """A change made from that base branch, left for the default one."""
        root = self.fork.root
        git.run(["switch", "--quiet", "--no-track", "-c", name, on], root)
        made = self.fork.commit(root, file)
        git.run(["switch", "--quiet", "main"], root)
        return made

    def moves(self) -> list[str]:
        return [
            line.strip() for line in self.told.splitlines() if " rebase --onto " in line
        ]

    def own(self, name: str, base: str) -> list[str]:
        asked = ["log", "--format=%s", f"^{base}", name]
        return git.run(asked, self.fork.root).splitlines()


@pytest.fixture
def base(fork: Fork) -> Stack:
    return Stack(fork)


def _holds(base: Stack, tip: str, *commits: str) -> bool:
    return all(git.holds(tip, sha, base.fork.root) for sha in commits)


# What is built


def test_it_holds_upstream_and_the_last_commit_of_each(base: Stack) -> None:
    three, twelve = base.pull(3), base.pull(12)
    up = base.fork.upstream("later.txt")
    on = git.branch(base.fork.root)

    tip = base.built("12", "#3", "3")

    assert base.named == "stack/3-12"
    assert _holds(base, tip, up, three, twelve)
    assert base.fork.merges(tip) == [
        "Merge b3 (#3) into stack/3-12",
        "Merge b12 (#12) into stack/3-12",
    ]
    assert git.branch(base.fork.root) == on
    assert base.fork.there("stack/3-12") == ""
    assert not (base.fork.root / stack.FOLDER).exists()
    config = git.run(["config", "--list"], base.fork.root)
    assert "branch.stack/3-12" not in config


def test_only_its_name_is_on_stdout(
    base: Stack, capsys: pytest.CaptureFixture[str]
) -> None:
    base.pull(1)
    base.pull(2)
    base.built("1", "2")
    from pacenotes.cli import main

    assert main(["stack", "1", "2"]) == 0
    assert capsys.readouterr().out == "stack/1-2\n"


def test_nothing_changed_leaves_it_at_the_same_commit(base: Stack) -> None:
    base.pull(1)
    base.pull(2)
    tip = base.built("1", "2")

    assert base.built("2", "1") == tip
    assert f"stack/1-2: up to date, at {tip}" in base.told


@pytest.mark.parametrize("what", ["a parent", "a parent rewritten", "upstream"])
def test_what_changed_since_has_it_built_again(base: Stack, what: str) -> None:
    base.pull(1)
    old = base.pull(2)
    before = base.built("1", "2")
    if what == "a parent":
        new = base.pull(2, "more.txt")
    elif what == "upstream":
        new = base.fork.upstream("later.txt")
    else:
        git.run(["branch", "--quiet", "-f", "b2", "main"], base.fork.seed)
        new = base.pull(2, "again.txt")

    tip = base.built("1", "2")

    assert _holds(base, tip, new)
    assert f"it was at {before}" in base.told
    assert _holds(base, tip, old) == (what != "a parent rewritten")


def test_it_takes_a_parent_as_origin_has_it(base: Stack) -> None:
    base.pull(1)
    base.pull(2)
    made = base.pull(2, "more.txt")
    git.run(
        ["push", "--quiet", str(base.fork.up), "+b2~1:refs/pull/2/head"], base.fork.seed
    )

    assert _holds(base, base.built("1", "2"), made)


def test_one_merged_upstream_is_left_out(base: Stack) -> None:
    for number in (1, 2, 3):
        base.pull(number)
    base.built("1", "2", "3")
    first = base.merge(1)

    tip = base.built("1", "2", "3")

    assert base.named == "stack/2-3"
    assert _holds(base, tip, first)
    assert not _holds(base, tip, git.resolve("b1", base.fork.seed))
    assert "#1: merged, upstream/main has its code" in base.told
    assert "git branch -D stack/1-2-3" in base.told


def test_with_all_merged_the_base_is_upstream_s_default_branch(base: Stack) -> None:
    base.pull(1)
    base.pull(2)
    former = base.built("1", "2")
    base.change("feat-7-trips", "stack/1-2")
    base.merge(1)
    base.merge(2)

    assert base.run("1", "2") == 0

    assert base.named == "upstream/main"
    assert base.moves() == [f"git rebase --onto upstream/main {former} feat-7-trips"]
    assert "git branch -D stack/1-2" in base.told
    names = [n for n in stack.heads(base.fork.root) if n.startswith("stack/")]
    assert names == ["stack/1-2"]


@pytest.mark.parametrize(
    ("case", "why"),
    [
        ("closed", "#2: closed without being merged"),
        ("elsewhere", "#2: merged into next, not into main"),
        ("someone else's", "#2: someone else's"),
        ("not on origin", "#2: no such branch on origin"),
    ],
)
def test_one_it_cannot_take_is_refused(base: Stack, case: str, why: str) -> None:
    base.pull(1)
    if case == "someone else's":
        base.fork.pull(2, mine=False)
    elif case == "not on origin":
        base.fork.pull(2)
    else:
        base.pull(2)
        base.fork.close(2, "CLOSED" if case == "closed" else "MERGED")
        base.fork.pulls[2]["baseRefName"] = "next" if case == "elsewhere" else "main"

    assert base.run("1", "2") == 1

    assert why in base.told
    assert not [n for n in stack.heads(base.fork.root) if n.startswith("stack/")]
    assert not (base.fork.root / stack.FOLDER).exists()


@pytest.mark.parametrize(
    "args", [(), ("1", "--abort"), ("1", "--continue"), ("local#1",), ("x",)]
)
def test_what_it_is_given_is_checked(base: Stack, args: tuple[str, ...]) -> None:
    base.pull(1)

    assert base.run(*args) == 1
    assert not [n for n in stack.heads(base.fork.root) if n.startswith("stack/")]


@pytest.mark.parametrize("act", ["--continue", "--abort"])
def test_with_no_build_under_way(base: Stack, act: str) -> None:
    assert base.run(act) == (1 if act == "--continue" else 0)


def test_out_of_contribution_mode_it_is_refused(base: Stack) -> None:
    base.pull(1)
    git.run(["remote", "remove", "upstream"], base.fork.root)

    assert base.run("1") == 1

    assert "not in contribution mode" in base.told


def test_the_documented_line_makes_no_branch_when_it_fails(base: Stack) -> None:
    docs = Path(__file__).parents[1] / "docs" / "cli.md"
    found = [
        line
        for line in docs.read_text(encoding="utf-8").splitlines()
        if "pacenotes stack 12 13)" in line
    ]
    assert found
    for line in found:
        for does, made in (("false", False), ("echo main", True)):
            run = line.replace("pacenotes stack 12 13", does)
            subprocess.run(["sh", "-c", run], cwd=base.fork.root, check=False)
            assert bool(base.fork.here("feat-15-share")) == made


# The changes made from it


def test_a_change_is_moved_even_several_builds_later(base: Stack) -> None:
    base.pull(1)
    base.pull(2)
    former = base.built("1", "2")
    base.change("feat-7-trips", "stack/1-2")
    assert base.run("1", "2") == 0
    assert base.moves() == []
    for name in ("more.txt", "again.txt"):
        base.pull(2, name)
        tip = base.built("1", "2")
    assert base.moves() == [f"git rebase --onto stack/1-2 {former} feat-7-trips"]

    git.run(shlex.split(base.moves()[0])[1:], base.fork.root)

    assert base.own("feat-7-trips", tip) == ["feat: own.txt"]
    assert base.run("1", "2") == 0
    assert base.moves() == []


def test_a_change_is_moved_to_the_base_of_those_left(base: Stack) -> None:
    for number in (1, 2, 3):
        base.pull(number)
    first = base.built("1", "2", "3")
    base.change("feat-7-trips", "stack/1-2-3")
    base.merge(1)
    second = base.built("1", "2", "3")
    base.change("feat-8-share", "stack/2-3", "share.txt")
    base.merge(2)

    tip = base.built("1", "2", "3")

    assert base.named == "stack/3"
    assert base.moves() == [
        f"git rebase --onto stack/3 {first} feat-7-trips",
        f"git rebase --onto stack/3 {second} feat-8-share",
    ]
    for line in base.moves():
        git.run(shlex.split(line)[1:], base.fork.root)
    assert base.own("feat-7-trips", tip) == ["feat: own.txt"]
    assert base.own("feat-8-share", tip) == ["feat: share.txt"]


def test_a_change_in_a_worktree_is_moved_there(base: Stack) -> None:
    base.pull(1)
    former = base.built("1")
    base.change("feat-7-trips", "stack/1")
    tree = base.fork.root.parent / "a tree"
    git.run(["worktree", "add", "--quiet", str(tree), "feat-7-trips"], base.fork.root)
    base.pull(1, "more.txt")

    tip = base.built("1")

    assert base.moves() == [
        f"git -C '{tree}' rebase --onto stack/1 {former} feat-7-trips"
    ]
    git.run(shlex.split(base.moves()[0])[1:], base.fork.root)
    assert base.own("feat-7-trips", tip) == ["feat: own.txt"]


def test_changes_built_on_one_another_stay_so(base: Stack) -> None:
    root = base.fork.root
    base.pull(1)
    former = base.built("1")
    seven = base.change("feat-7-trips", "stack/1")
    nine = base.change("feat-9-share", "feat-7-trips", "share.txt")
    base.change("feat-8-list", "feat-9-share", "list.txt")
    git.run(["branch", "feat-9-too", "feat-9-share"], root)
    base.pull(1, "more.txt")

    tip = base.built("1")

    assert base.moves() == [
        f"git rebase --onto stack/1 {former} feat-7-trips",
        f"git rebase --onto feat-7-trips {seven} feat-9-share",
        f"git rebase --onto feat-9-share {nine} feat-9-too",
        f"git rebase --onto feat-9-too {nine} feat-8-list",
    ]
    for line in base.moves():
        git.run(shlex.split(line)[1:], root)
    assert base.own("feat-8-list", tip) == [
        "feat: list.txt",
        "feat: share.txt",
        "feat: own.txt",
    ]
    assert base.own("feat-9-share", base.fork.here("feat-7-trips")) == [
        "feat: share.txt"
    ]
    assert base.fork.here("feat-9-too") == base.fork.here("feat-9-share")
    assert base.run("1") == 0
    assert "made from an earlier build" not in base.told


@pytest.mark.parametrize("case", ["moved alone", "both went on"])
def test_changes_that_share_commits_are_left_to_the_user(
    base: Stack, case: str
) -> None:
    root = base.fork.root
    base.pull(1)
    base.built("1")
    base.change("feat-7-trips", "stack/1")
    base.change("feat-8-list", "feat-7-trips", "list.txt")
    if case == "both went on":
        git.run(["switch", "--quiet", "feat-7-trips"], root)
        base.fork.commit(root, "on.txt")
        git.run(["switch", "--quiet", "main"], root)
    base.pull(1, "more.txt")
    base.built("1")
    if case == "moved alone":
        git.run(shlex.split(base.moves()[0])[1:], root)
        assert base.run("1") == 0

    assert base.moves() == []
    assert "feat-8-list: it shares commits with feat-7-trips" in base.told


@pytest.mark.parametrize("merged", ["upstream", "another change"])
def test_a_change_with_merges_of_its_own_is_left_to_the_user(
    base: Stack, merged: str
) -> None:
    root = base.fork.root
    base.pull(1)
    former = base.built("1")
    base.change("feat-7-trips", "stack/1")
    if merged == "upstream":
        base.fork.upstream(FILE, LINES)
        git.run(["fetch", "--quiet", "upstream"], root)
        name = "upstream/main"
    else:
        name = "other"
        base.change(name, "main", "other.txt")
    git.run(["switch", "--quiet", "feat-7-trips"], root)
    git.run(["merge", "--quiet", "--no-edit", name], root)
    git.run(["switch", "--quiet", "main"], root)
    base.change("feat-8-list", "feat-7-trips", "list.txt")
    base.pull(1, "more.txt")

    base.built("1")

    assert base.moves() == []
    assert f"feat-7-trips: merges made since its base, {former[:12]}," in base.told


def test_a_change_the_base_was_merged_into_is_up_to_date(base: Stack) -> None:
    root = base.fork.root
    base.pull(1)
    base.built("1")
    base.change("feat-7-trips", "stack/1")
    base.pull(1, "more.txt")
    base.built("1")
    git.run(["switch", "--quiet", "feat-7-trips"], root)
    git.run(["merge", "--quiet", "--no-edit", "stack/1"], root)
    git.run(["switch", "--quiet", "main"], root)

    assert base.run("1") == 0

    assert "feat-7-trips" not in base.told


@pytest.mark.parametrize("other", [("1", "3"), ("1", "2", "3"), ("2",)])
def test_what_is_made_from_another_base_is_not_named(
    base: Stack, other: tuple[str, ...]
) -> None:
    for number in (1, 2, 3):
        base.pull(number)
    base.built(*other)
    base.change("feat-7-trips", base.named)
    base.change("feat-8-alone", "main", "alone.txt")
    base.built("1", "2")
    base.pull(1, "more.txt")

    base.built("1", "2")

    assert base.moves() == []
    assert "git branch -D" not in base.told


def test_one_no_longer_needed_leaves_the_base_with_the_change(base: Stack) -> None:
    base.conflict()
    base.resolve(LINES.replace("five", "both"))
    former = base.built("--continue")
    base.change("feat-7-trips", "stack/1-2")
    base.fork.close(2)
    assert base.run("1", "2") == 1
    assert "give only those still needed" in base.told

    tip = base.built("1")

    assert base.named == "stack/1"
    assert base.moves() == [f"git rebase --onto stack/1 {former} feat-7-trips"]
    assert "git branch -D stack/1-2" in base.told
    git.run(shlex.split(base.moves()[0])[1:], base.fork.root)
    assert base.own("feat-7-trips", tip) == ["feat: own.txt"]


def test_a_base_of_one_no_host_knows_is_left(base: Stack) -> None:
    base.pull(1)
    base.built("1")
    git.run(["branch", "stack/1-99", "stack/1"], base.fork.root)
    base.fork.gh.on("pr", "view", "99", fails="no such pull request")
    base.pull(1, "more.txt")

    base.built("1")

    assert "stack/1-99" not in base.told


@pytest.mark.parametrize("rewritten", [False, True])
def test_a_base_branch_made_by_hand_is_taken_over(base: Stack, rewritten: bool) -> None:
    root = base.fork.root
    base.pull(1)
    base.pull(2)
    git.run(["fetch", "--quiet", "--all"], root)
    git.run(["switch", "-q", "--no-track", "-c", "stack/1-2", "upstream/main"], root)
    for number in (1, 2):
        git.run(["merge", "--quiet", "--no-ff", f"origin/b{number}"], root)
    former = git.head(root)
    git.run(["switch", "--quiet", "main"], root)
    if rewritten:
        git.run(["branch", "--quiet", "-f", "b2", "main"], base.fork.seed)
    else:
        base.change("feat-7-trips", "stack/1-2")
    base.pull(2, "more.txt")

    base.built("1", "2")

    assert f"it was at {former}" in base.told
    moved = [] if rewritten else ["feat-7-trips"]
    assert base.moves() == [
        f"git rebase --onto stack/1-2 {former} {name}" for name in moved
    ]


# Conflicts


def test_a_conflict_stops_it_and_leaves_all_as_it_was(base: Stack) -> None:
    root = base.fork.root
    head = git.head(root)
    base.conflict()

    assert base.fork.here("stack/1-2") == ""
    assert git.head(root) == head
    assert not git.holds_changes(root)
    assert base.run("1", "2") == 1
    assert "a build is under way" in base.told
    assert base.run("--continue") == 1
    assert "still to resolve" in base.told
    base.resolve(LINES.replace("five", "both"))

    tip = base.built("--continue")

    assert base.named == "stack/1-2"
    assert base.fork.show(FILE, tip) == LINES.replace("five", "both")
    assert not (root / stack.FOLDER).exists()


def test_a_conflict_resolved_once_is_not_asked_again(base: Stack) -> None:
    base.conflict()
    base.resolve(LINES.replace("five", "both"))
    base.built("--continue")
    base.pull(1, "more.txt")

    tip = base.built("1", "2")

    assert base.fork.show(FILE, tip) == LINES.replace("five", "both")


@pytest.mark.parametrize("style", ["merge", "diff3"])
@pytest.mark.parametrize("since", [False, True])
@pytest.mark.parametrize("first", [1, 2])
def test_a_conflict_resolved_in_the_base_it_replaces_is_not_asked_again(
    base: Stack, first: int, since: bool, style: str
) -> None:
    git.run(["config", "merge.conflictStyle", style], base.fork.root)
    base.conflict()
    both = LINES.replace("five", "both")
    base.resolve(both)
    former = base.built("--continue")
    base.change("feat-7-trips", "stack/1-2")
    base.merge(first)
    if since:
        now = git.run(["show", f"main:{FILE}"], base.fork.seed)
        base.fork.upstream(FILE, now.replace("one", "ONE"))
        both = both.replace("one", "ONE")

    tip = base.built("1", "2")

    assert base.named == f"stack/{3 - first}"
    assert base.fork.show(FILE, tip) == both
    assert base.moves() == [
        f"git rebase --onto stack/{3 - first} {former} feat-7-trips"
    ]


@pytest.mark.parametrize("first", [1, 2])
def test_a_file_deleted_on_one_side_is_not_asked_again(base: Stack, first: int) -> None:
    base.fork.upstream(FILE, LINES)
    base.pull(1, FILE, LINES.replace("five", "FIVE"))
    git.run(["switch", "--quiet", "--detach", "main"], base.fork.seed)
    git.run(["rm", "--quiet", FILE], base.fork.seed)
    git.run(["commit", "--quiet", "-m", "feat: no text"], base.fork.seed)
    git.run(["branch", "--quiet", "gone"], base.fork.seed)
    base.pull(2, on="gone")
    assert base.run("1", "2") == 1
    git.run(["rm", "--quiet", FILE], base.tree)
    base.built("--continue")
    base.merge(first)

    assert base.fork.show(FILE, base.built("1", "2")) is None


def test_abort_drops_the_build_alone(base: Stack) -> None:
    base.pull(1)
    base.pull(2)
    before = base.built("1", "2")
    base.fork.upstream(FILE, LINES)
    base.pull(1, FILE, LINES.replace("five", "FIVE"))
    base.pull(2, FILE, LINES.replace("five", "cinq"))
    assert base.run("1", "2") == 1

    assert base.run("--abort") == 0

    assert base.fork.here("stack/1-2") == before
    assert not (base.fork.root / stack.FOLDER).exists()
    assert len(git.worktrees(base.fork.root)) == 1


# What it may not lose


def _only_here(base: Stack) -> str:
    """A commit made on `stack/1-2` itself."""
    root = base.fork.root
    base.pull(1)
    base.pull(2)
    base.built("1", "2")
    git.run(["switch", "--quiet", "stack/1-2"], root)
    made = base.fork.commit(root, "only-here.txt")
    git.run(["switch", "--quiet", "main"], root)
    return made


@pytest.mark.parametrize("kept", ["here", "on origin"])
def test_a_commit_found_nowhere_else_is_not_lost(base: Stack, kept: str) -> None:
    root = base.fork.root
    made = _only_here(base)
    base.pull(1, "more.txt")

    assert base.run("1", "2") == 1

    assert "stack/1-2 holds commits found nowhere else" in base.told
    assert f"{made[:12]} feat: only-here.txt" in base.told
    assert base.fork.here("stack/1-2") == made
    assert not (root / stack.FOLDER).exists()

    if kept == "here":
        git.run(["branch", "--quiet", "kept", made], root)
    else:
        git.run(["push", "--quiet", "origin", f"{made}:refs/heads/kept"], root)
    base.built("1", "2")


@pytest.mark.parametrize("merged", [(1,), (1, 2)])
def test_a_base_no_longer_used_is_deleted_only_when_nothing_is_lost(
    base: Stack, merged: tuple[int, ...]
) -> None:
    made = _only_here(base)
    for number in merged:
        base.merge(number)

    for _ in range(2):
        assert base.run("1", "2") == 0
        assert base.named == ("stack/2" if merged == (1,) else "upstream/main")
        assert "git branch -D" not in base.told
        assert "stack/1-2: no longer used, but it holds commits found" in base.told
        assert f"  {made[:12]} feat: only-here.txt" in base.told

    git.run(["branch", "--quiet", "kept", made], base.fork.root)
    assert base.run("1", "2") == 0
    assert "git branch -D stack/1-2" in base.told


def test_checked_out_with_changes_pending_it_is_left(base: Stack) -> None:
    root = base.fork.root
    base.pull(1)
    before = base.built("1")
    git.run(["switch", "--quiet", "stack/1"], root)
    (root / "code.txt").write_text("pending\n", encoding="utf-8")
    base.pull(1, "more.txt")

    assert base.run("1") == 1

    assert "changes pending" in base.told
    assert base.fork.here("stack/1") == before
    assert base.run("1") == 1
    assert "stack/1: finished, not moved yet" in base.told
    assert "still running" not in base.told
    git.run(["restore", "code.txt"], root)
    assert base.built("--continue") != before
    assert (root / "more.txt").is_file()


def test_moved_since_the_build_started_it_is_left(base: Stack) -> None:
    base.conflict()
    git.run(["branch", "stack/1-2", "main"], base.fork.root)
    base.resolve(LINES)

    assert base.run("--continue") == 1

    assert "stack/1-2 moved since the build started" in base.told


@pytest.mark.parametrize("cut", ["move", "drop"])
def test_a_build_cut_short_goes_on(
    base: Stack, monkeypatch: pytest.MonkeyPatch, cut: str
) -> None:
    def interrupted(*_args: object, **_kwargs: object) -> str:
        raise KeyboardInterrupt

    base.conflict()
    base.resolve(LINES.replace("five", "both"))
    where = integration if cut == "move" else stack.BaseBuild
    with monkeypatch.context() as patch:
        patch.setattr(where, cut, interrupted)
        with pytest.raises(KeyboardInterrupt):
            base.run("--continue")
    assert bool(base.fork.here("stack/1-2")) == (cut == "drop")

    tip = base.built("--continue")

    assert base.named == "stack/1-2"
    assert base.fork.show(FILE, tip) == LINES.replace("five", "both")
    assert not (base.fork.root / stack.FOLDER).exists()


# Beside the integration branch


def test_neither_build_drops_the_other(base: Stack) -> None:
    base.conflict()
    assert base.fork.run() == 1
    ours, theirs = base.tree, base.fork.tree
    assert ours != theirs

    assert base.fork.run("--abort") == 0
    assert ours.is_dir()
    assert base.fork.run() == 1
    read = git.run(["for-each-ref", integration.PULLS], base.fork.root)
    assert base.run("--abort") == 0
    assert base.fork.tree.is_dir()
    assert read
    assert git.run(["for-each-ref", integration.PULLS], base.fork.root) == read
    base.fork.resolve(LINES.replace("five", "both"))
    assert base.fork.run("--continue") == 0


# Local pull requests


def test_a_local_one_is_taken_with_one_of_upstream(base: Stack, local: Local) -> None:
    kept, shown = local.pull(3), base.pull(12)

    tip = base.built("local-3", "12")

    assert base.named == "stack/12-local-3"
    assert _holds(base, tip, kept, shown)
    assert base.fork.merges(tip)[1] == "Merge k3 (local-3) into stack/12-local-3"


@pytest.mark.parametrize("taken_back", [False, True])
def test_one_numbered_again_keeps_its_base(
    base: Stack, local: Local, taken_back: bool
) -> None:
    base.fork.upstream(FILE, LINES)
    base.pull(12, FILE, LINES.replace("five", "FIVE"))
    local.pull(3, FILE, LINES.replace("five", "cinq"))
    both = LINES.replace("five", "both")
    shown = {**base.fork.pulls[12], "number": 15, "headRefName": "k3"}

    def proposed(state: str) -> None:
        base.fork.pulls[15] = {**shown, "state": state}
        if state == "OPEN":
            local.close(3)
        else:
            local.pulls[3]["state"] = "OPEN"
            local.list()

    if taken_back:
        proposed("OPEN")
    first, then = ("15", "local-3") if taken_back else ("local-3", "15")
    assert base.run("12", first) == 1
    base.resolve(both)
    former = base.built("--continue")
    assert base.named == f"stack/12-{first}"
    base.change("feat-7-trips", base.named)
    proposed("CLOSED" if taken_back else "OPEN")

    tip = base.built("12", then)

    assert base.named == f"stack/12-{then}"
    assert base.fork.show(FILE, tip) == both
    assert base.moves() == [f"git rebase --onto stack/12-{then} {former} feat-7-trips"]


@pytest.mark.parametrize("state", ["CLOSED", "MERGED"])
def test_a_local_one_over_is_refused(base: Stack, local: Local, state: str) -> None:
    local.pull(3)
    local.pulls[3]["state"] = state
    local.list()

    assert base.run("local-3") == 1

    assert f"local-3: {state.lower()} on the fork, upstream lacks its code" in base.told


@pytest.mark.parametrize("on", ["the base", "a change"])
def test_nothing_of_a_local_one_is_proposed_upstream(
    base: Stack, local: Local, on: str
) -> None:
    local.pull(3)
    base.pull(12)
    base.built("12", "local-3")
    name = "stack/12-local-3"
    if on == "a change":
        base.change("feat-7-trips", name)
        name = "feat-7-trips"
    git.run(["switch", "--quiet", name], base.fork.root)
    url = f"https://github.com/{UP}/issues/7"
    found = {"number": 7, "title": "Trips", "state": "OPEN", "url": url, "labels": []}
    base.fork.gh.on("issue", "view", "7", returns={**found, "body": "Why."})

    assert base.fork.run("7", command="pr") == 1

    why = "never proposed itself" if on == "the base" else "holds commits kept on"
    assert why in base.told
    assert base.fork.there(name) == ""


# Its name


@pytest.mark.parametrize(
    ("numbers", "name"),
    [
        ({13, 12}, "stack/12-13"),
        ({-3, 12}, "stack/12-local-3"),
        ({-10, -3}, "stack/local-3-local-10"),
        ({7}, "stack/7"),
    ],
)
def test_the_name_says_the_numbers(numbers: set[int], name: str) -> None:
    assert stack.named(numbers) == name
    assert stack.gathered(name) == numbers
    assert contribution.STACK.fullmatch(name)


@pytest.mark.parametrize(
    "name", ["stack/", "stack/x", "stack/12-", "stack/local", "s/1"]
)
def test_another_name_is_no_base_branch(name: str) -> None:
    assert not contribution.STACK.fullmatch(name)
