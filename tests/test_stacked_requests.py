"""`branch N --pr` given a pull request built on another open one of the user's: which
to update first, and which commits are its own."""

from __future__ import annotations

from pathlib import Path

import pytest

from pacenotes import git, github, hosts, store
from pacenotes.cli import main

from . import files_repo
from .test_integrate import FORK, Fork, fork

__all__ = ["fork"]
DOUBT = (
    "PR #{} shares commits with PR #{}, and nothing tells which is built on the other, "
    "if any is; were it this one, it is on "
)
pytestmark = [pytest.mark.spawns, pytest.mark.real_host]


def _open(
    fork: Fork, number: int, name: str = "", *, on: str = "main", base: str = "main"
) -> str:
    """A pull request of the user's, of one more commit when it was, on the fork too."""
    made = fork.pull(number, name, on=on, base=base)
    _to_fork(fork, number)
    return made


def _to_fork(fork: Fork, number: int) -> None:
    ref = f"+b{number}:refs/heads/b{number}"
    git.run(["push", "--quiet", str(fork.me), ref], fork.seed)


def _told(fork: Fork, number: int) -> str:
    assert fork.run(str(number), "--pr", command="branch") == 0, fork.told
    return fork.told


def _rebase(fork: Fork, number: int, onto: str, after: str) -> str:
    """Moves the commits of the pull request that come after that one."""
    git.run(["switch", "--quiet", f"b{number}"], fork.seed)
    git.run(["rebase", "--quiet", "--onto", onto, after], fork.seed)
    _to_fork(fork, number)
    head = git.head(fork.seed)
    ref = f"+{head}:refs/pull/{number}/head"
    git.run(["push", "--quiet", str(fork.up), ref], fork.seed)
    git.run(["switch", "--quiet", "--detach"], fork.seed)
    return head


def _own(fork: Fork, start: str, head: str) -> list[str]:
    log = ["log", "--reverse", "--format=%s", f"{start}..{head}"]
    return git.run(log, fork.seed).splitlines()


def test_a_pull_request_built_on_another_names_it(fork: Fork) -> None:
    lower = _open(fork, 1)
    _open(fork, 2, on="b1")
    _open(fork, 3)

    assert (
        "PR #2 is built on PR #1, to update first: its own commits are those after "
        f"{lower}, to move onto origin/b1\n"
    ) in _told(fork, 2)
    assert fork.told.endswith('args "medium origin/b1...HEAD"\n')
    assert "is built on" not in _told(fork, 1)
    assert "is built on" not in _told(fork, 3)


def test_only_its_own_commits_move_once_the_lower_one_did(fork: Fork) -> None:
    lower = _open(fork, 1)
    _open(fork, 2, "a.txt", on="b1")
    _open(fork, 2, "b.txt")
    up = fork.upstream("later.txt")
    moved = _rebase(fork, 1, up, "main~1")

    assert f"those after {lower}, to move onto origin/b1\n" in _told(fork, 2)

    head = _rebase(fork, 2, moved, lower)
    assert _own(fork, up, head) == ["feat: 1.txt", "feat: a.txt", "feat: b.txt"]
    assert f"those after {moved}, to move onto origin/b1\n" in _told(fork, 2)


def test_several_built_on_one_another_are_named_in_order(fork: Fork) -> None:
    _open(fork, 5)
    middle = _open(fork, 3, on="b5")
    _open(fork, 1, on="b3")

    assert (
        f"PR #1 is built on PR #5, PR #3, to update first: its own commits are those "
        f"after {middle}, to move onto origin/b3\n"
    ) in _told(fork, 1)


def test_the_branch_it_targets_is_the_one_it_is_built_on(fork: Fork) -> None:
    lower = _open(fork, 1)
    git.run(["push", "--quiet", str(fork.up), "b1"], fork.seed)
    _open(fork, 2, on="b1", base="b1")

    told = _told(fork, 2)
    assert "PR #2 is built on PR #1, to update first: " in told
    assert f"those after {lower}, to move onto origin/b1\n" in told
    assert "nothing tells" not in told

    _rebase(fork, 1, fork.upstream("later.txt"), "main~1")
    _open(fork, 1, "since.txt")
    git.run(["push", "--quiet", "--force", str(fork.up), "b1"], fork.seed)

    told = _told(fork, 2)
    assert f"those after {lower}, to move onto origin/b1\n" in told
    assert "nothing tells" not in told


def _moved_on(fork: Fork, number: int) -> None:
    """The pull request rebased with one more commit, its branch on upstream too."""
    _rebase(fork, number, fork.upstream("later.txt"), "main~1")
    _open(fork, number, "since.txt")
    git.run(["push", "--quiet", "--force", str(fork.up), f"b{number}"], fork.seed)


def test_a_chain_of_targets_tells_which_is_below(fork: Fork) -> None:
    lower = _open(fork, 1)
    middle = _open(fork, 2, on="b1", base="b1")
    _open(fork, 3, on="b2", base="b2")
    _moved_on(fork, 1)
    _rebase(fork, 2, "b1", lower)
    git.run(["push", "--quiet", str(fork.up), "b2"], fork.seed)

    told = _told(fork, 3)
    assert "PR #3 is built on PR #1, PR #2, to update first: " in told
    assert f"those after {middle}, to move onto origin/b2\n" in told
    for number in (1, 2, 3):
        assert "nothing tells" not in _told(fork, number)


def test_two_that_target_one_branch_are_not_built_on_one_another(fork: Fork) -> None:
    lower = _open(fork, 9)
    _open(fork, 2, on="b9", base="b9")
    _open(fork, 3, on="b9", base="b9")
    _moved_on(fork, 9)

    told = _told(fork, 3)
    assert "PR #3 is built on PR #9, to update first: " in told
    assert f"those after {lower}, to move onto origin/b9\n" in told
    assert "nothing tells" not in told


def test_two_built_on_a_third_are_not_built_on_one_another(fork: Fork) -> None:
    _open(fork, 9)
    _open(fork, 2, on="b9")
    _open(fork, 3, on="b9")

    told = _told(fork, 3)
    assert "PR #3 is built on PR #9, to update first: " in told
    assert "nothing tells" not in told


def test_one_that_targets_a_branch_it_holds_nothing_of_can_follow_it(
    fork: Fork,
) -> None:
    left = git.head(fork.seed)
    _open(fork, 1)
    git.run(["push", "--quiet", str(fork.up), "b1"], fork.seed)
    fork.upstream("later.txt")
    _open(fork, 2, on=left, base="b1")

    assert (
        "PR #2 is built on PR #1, to update first: its own commits are those after "
        f"{left}, to move onto origin/b1\n"
    ) in _told(fork, 2)


def test_one_built_on_a_branch_of_another_repository_does_not_follow(
    fork: Fork,
) -> None:
    _open(fork, 1)
    _open(fork, 2, on="b1")
    fork.pulls[1]["headRepository"] = {"nameWithOwner": "other/r"}

    assert (
        "PR #2 is built on PR #1, not all of this repository: it cannot follow them\n"
    ) in _told(fork, 2)


def test_one_built_on_two_apart_follows_neither(fork: Fork) -> None:
    _open(fork, 1)
    _open(fork, 2)
    git.run(["switch", "--quiet", "--detach", "b1"], fork.seed)
    git.run(["merge", "--quiet", "--no-ff", "-m", "both", "b2"], fork.seed)
    git.run(["branch", "both"], fork.seed)
    _open(fork, 3, on="both")

    assert (
        "PR #3 is built on PR #1, PR #2, not built on one another: it cannot "
        "follow them\n"
    ) in _told(fork, 3)


def test_commits_mixed_with_those_of_the_lower_one_do_not_follow(fork: Fork) -> None:
    _open(fork, 1, "a.txt")
    _open(fork, 2, "own.txt", on="b1")
    git.run(["switch", "--quiet", "--detach", "b1"], fork.seed)
    later = _open(fork, 1, "b.txt")
    git.run(["switch", "--quiet", "b2"], fork.seed)
    git.run(["cherry-pick", later], fork.seed)
    git.run(["switch", "--quiet", "--detach"], fork.seed)
    _open(fork, 2, "last.txt")

    assert (
        "PR #2 is built on PR #1, its own commits mixed with theirs: it cannot follow "
        "them\n"
    ) in _told(fork, 2)


def test_a_lower_one_with_commits_since_is_said_not_to_be_sure(fork: Fork) -> None:
    shared = _open(fork, 1)
    _open(fork, 2, on="b1")
    _open(fork, 1, "since.txt")

    told = _told(fork, 2)
    assert "PR #2 is built on" not in told
    assert f"those after {shared}, to move onto origin/b1\n" in told
    assert DOUBT.format(2, 1) in told
    assert DOUBT.format(1, 2) in _told(fork, 1)


def test_one_opened_before_the_one_below_is_said_not_to_be_sure(fork: Fork) -> None:
    _open(fork, 5)
    _open(fork, 2, on="b5")
    assert DOUBT.format(2, 5) not in _told(fork, 2)
    _open(fork, 5, "since.txt")

    assert DOUBT.format(2, 5) in _told(fork, 2)


def test_the_one_it_targets_is_below_whichever_was_opened_first(fork: Fork) -> None:
    lower = _open(fork, 5)
    _open(fork, 2, on="b5", base="b5")
    _rebase(fork, 5, fork.upstream("later.txt"), "main~1")
    _open(fork, 5, "since.txt")
    git.run(["push", "--quiet", str(fork.up), "b5"], fork.seed)

    told = _told(fork, 2)
    assert "PR #2 is built on PR #5, to update first: " in told
    assert f"those after {lower}, to move onto origin/b5\n" in told
    assert "nothing tells" not in told
    assert "nothing tells" not in _told(fork, 5)


def test_no_branch_of_the_repository_moves_when_its_requests_are_read(
    fork: Fork,
) -> None:
    lower = _open(fork, 1)
    git.run(["fetch", "--quiet", "origin"], fork.root)
    _open(fork, 2, on="b1")
    git.run(["remote", "remove", "upstream"], fork.root)
    fork.monkeypatch.setattr(hosts, "find", lambda repo: github.GitHub(FORK))
    fork.gh.on("api", f"repos/{FORK}", returns={"default_branch": "main"})
    for pull in fork.pulls.values():
        pull["isCrossRepository"] = False
    later = _open(fork, 1, "since.txt")
    fork.pulls[1]["isCrossRepository"] = False

    assert DOUBT.format(2, 1) in _told(fork, 2)

    assert git.tip("refs/remotes/origin/b1", fork.root) == lower
    assert git.known(later, fork.root)
    assert not git.run(["for-each-ref", "refs/pacenotes"], fork.root)


def test_a_branch_rewritten_while_it_is_read_is_read_again(fork: Fork) -> None:
    _open(fork, 1)
    _open(fork, 2)
    fetch, left = git.fetch, [1]

    def raced(base: str, cwd: Path, remote: str = "origin", *more: str) -> None:
        if "--refmap=" in more and left:
            left.pop()
            _rebase(fork, 1, fork.upstream("later.txt"), "main~1")
        fetch(base, cwd, remote, *more)

    fork.monkeypatch.setattr(git, "fetch", raced)

    _told(fork, 2)
    assert not left


def test_issues_in_files_with_no_remote_tell_it_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "alone"
    host = files_repo.made(root, monkeypatch)
    folder = root / store.PLACE
    monkeypatch.chdir(root)
    monkeypatch.setattr(hosts, "find", lambda repo: host)
    heads = []
    for number, day in ((1, 1), (2, 2)):
        git.run(["switch", "--quiet", "-c", f"b{number}"], root)
        date = f"--date=2026-01-0{day}T00:00:00Z"
        made = ["commit", "--quiet", "--allow-empty", date, "-m", f"feat: {number}"]
        git.run(made, root)
        heads.append(git.head(root))
        files_repo.change(folder, number, head=f"b{number}", base="main")

    git.run(["switch", "--quiet", "main"], root)

    assert main(["branch", "2", "--pr"]) == 0

    err = capsys.readouterr().err
    assert "is built on" in err
    assert f"those after {heads[0]}, to move onto b1\n" in err
