"""`branch N --pr` given a pull request tied to another open one of the user's: refused,
with nothing changed."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from pacenotes import git, github, hosts, store
from pacenotes.cli import main

from . import files_repo
from .test_integrate import FORK, Fork, fork
from .test_local import Local

__all__ = ["fork"]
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


def _to_upstream(fork: Fork, name: str) -> None:
    git.run(["push", "--quiet", "--force", str(fork.up), name], fork.seed)


def _rebase(fork: Fork, number: int) -> None:
    """The pull request rebased onto upstream's default branch, which moved."""
    fork.upstream("later.txt")
    git.run(["switch", "--quiet", f"b{number}"], fork.seed)
    git.run(["rebase", "--quiet", "main"], fork.seed)
    git.run(["switch", "--quiet", "--detach"], fork.seed)
    _to_fork(fork, number)
    _to_upstream(fork, f"b{number}:refs/pull/{number}/head")


def _refs(*roots: Path) -> list[str]:
    return [git.run(["for-each-ref", "refs/heads"], root) for root in roots]


def _refused(fork: Fork, number: int, *ties: str) -> None:
    before = _refs(fork.root, fork.me, fork.up)

    assert fork.run(str(number), "--pr", command="branch") == 1

    assert fork.told == (
        f"pacenotes: PR #{number} is left as it is, yours to update: "
        f"{', '.join(ties)}\n"
    )
    assert _refs(fork.root, fork.me, fork.up) == before


def _given(fork: Fork, number: int, start: str) -> None:
    assert fork.run(str(number), "--pr", command="branch") == 0, fork.told
    assert fork.told.startswith(f"b{number}\n")
    assert f"its base: {fork.pulls[number]['baseRefName']}, {start}\n" in fork.told
    assert fork.told.endswith(f'args "medium {start}...HEAD"\n')


def test_two_that_share_commits_are_both_refused(fork: Fork) -> None:
    _open(fork, 1)
    _open(fork, 2, on="b1")
    _open(fork, 3)

    _refused(fork, 1, "it shares commits with PR #2")
    _refused(fork, 2, "it shares commits with PR #1")
    _given(fork, 3, "upstream/main")

    _rebase(fork, 1)
    _open(fork, 1, "since.txt")

    _refused(fork, 1, "it shares commits with PR #2")
    _refused(fork, 2, "it shares commits with PR #1")


def test_each_one_it_is_tied_to_is_named(fork: Fork) -> None:
    _open(fork, 5)
    _to_upstream(fork, "b5")
    _open(fork, 3, on="b5", base="b5")
    _open(fork, 1, on="b3")

    _refused(fork, 3, "it shares commits with PR #1", "it targets the branch of PR #5")


def test_two_whose_one_targets_the_other_are_both_refused(fork: Fork) -> None:
    left = git.head(fork.seed)
    _open(fork, 1)
    _to_upstream(fork, "b1")
    _open(fork, 2, on=left, base="b1")

    _refused(fork, 1, "PR #2 targets its branch")
    _refused(fork, 2, "it targets the branch of PR #1")

    _open(fork, 1, "since.txt")

    _refused(fork, 1, "PR #2 targets its branch")
    _refused(fork, 2, "it targets the branch of PR #1")


def test_an_own_commit_dated_as_one_of_the_other_refuses(fork: Fork) -> None:
    lower = _open(fork, 1)
    _open(fork, 2, "split.txt")
    git.run(["switch", "--quiet", "b2"], fork.seed)
    git.run(["commit", "--quiet", "--amend", "-C", lower], fork.seed)
    git.run(["switch", "--quiet", "--detach"], fork.seed)
    _open(fork, 2, "own.txt")

    _refused(fork, 2, "it shares commits with PR #1")
    _refused(fork, 1, "it shares commits with PR #2")


def test_one_that_brings_commits_of_the_branch_another_targets_is_tied(
    fork: Fork,
) -> None:
    fork.pull(9)
    _to_upstream(fork, "b9:refs/heads/next")
    fork.close(9)
    _open(fork, 1, on="b9")
    _open(fork, 2, on="b9", base="next")

    _refused(fork, 1, "it shares commits with PR #2")
    _refused(fork, 2, "it shares commits with PR #1")


def test_one_whose_branch_is_gone_from_origin_refuses(fork: Fork) -> None:
    _open(fork, 1)
    _open(fork, 2, on="b1")
    git.run(["push", "--quiet", str(fork.me), "--delete", "b1"], fork.seed)

    _refused(fork, 1, "nothing tells if it shares commits with PR #2")
    _refused(fork, 2, "nothing tells if it shares commits with PR #1")


def test_one_from_another_repository_is_tied_as_any_other(fork: Fork) -> None:
    fork.pull(1)
    fork.pulls[1]["headRepository"] = {"nameWithOwner": "other/r"}
    _open(fork, 2, on="b1")

    _refused(fork, 2, "it shares commits with PR #1")


def test_two_that_target_one_branch_are_not_tied(fork: Fork) -> None:
    fork.pull(9)
    _to_upstream(fork, "b9:refs/heads/next")
    fork.close(9)
    _open(fork, 1, on="b9", base="next")
    _open(fork, 2, on="b9", base="next")

    _given(fork, 1, git.tip("refs/heads/next", fork.up))


def test_the_fork_s_default_branch_is_not_the_one_the_others_target(
    fork: Fork,
) -> None:
    _open(fork, 1)
    _open(fork, 7)
    fork.pulls[7]["headRefName"] = "main"

    _given(fork, 1, "upstream/main")


def _alone(fork: Fork) -> None:
    """The repository with no upstream, its default branch main."""
    git.run(["remote", "remove", "upstream"], fork.root)
    fork.monkeypatch.setattr(hosts, "find", lambda repo: github.GitHub(FORK))
    fork.gh.on("api", f"repos/{FORK}", returns={"default_branch": "main"})
    for pull in fork.pulls.values():
        pull["isCrossRepository"] = False
    fork.gh.on("pr", "list", returns=[*fork.pulls.values()], repo=FORK)


def test_one_from_the_default_branch_ties_none(fork: Fork) -> None:
    _open(fork, 1)
    git.run(["fetch", "--quiet", "origin"], fork.root)
    lower = git.tip("refs/remotes/origin/b1", fork.root)
    _open(fork, 2, on="b1")
    _open(fork, 3)
    _open(fork, 7)
    fork.pulls[7] |= {"headRefName": "main", "baseRefName": "release"}
    _alone(fork)

    _refused(fork, 2, "it shares commits with PR #1")
    _given(fork, 3, "origin/main")

    assert git.tip("refs/remotes/origin/b1", fork.root) == lower
    assert not git.run(["for-each-ref", "refs/pacenotes"], fork.root)


def test_one_from_the_fork_s_default_branch_ties_none_by_its_commits(
    fork: Fork,
) -> None:
    _open(fork, 1)
    _open(fork, 2, on="b1")
    _refused(fork, 2, "it shares commits with PR #1")
    git.run(["symbolic-ref", "HEAD", "refs/heads/b1"], fork.me)

    _given(fork, 2, "upstream/main")


def test_a_branch_rewritten_while_it_is_read_is_read_again(fork: Fork) -> None:
    _open(fork, 1)
    _open(fork, 2)
    fetch, left = git.fetch, [1]

    def raced(base: str, cwd: Path, remote: str, *more: str, **options: Any) -> None:
        if "--refmap=" in more and left:
            left.pop()
            _rebase(fork, 1)
        fetch(base, cwd, remote, *more, **options)

    fork.monkeypatch.setattr(git, "fetch", raced)

    _given(fork, 2, "upstream/main")
    assert not left


def test_issues_in_files_with_no_remote_are_refused_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "alone"
    host = files_repo.made(root, monkeypatch)
    monkeypatch.chdir(root)
    monkeypatch.setattr(hosts, "find", lambda repo: host)
    for number in (1, 2):
        git.run(["switch", "--quiet", "-c", f"b{number}"], root)
        date = f"--date=2026-01-0{number}T00:00:00Z"
        made = ["commit", "--quiet", "--allow-empty", date, "-m", f"feat: {number}"]
        git.run(made, root)
        files_repo.change(root / store.PLACE, number, head=f"b{number}", base="main")
    git.run(["switch", "--quiet", "main"], root)

    assert main(["branch", "2", "--pr"]) == 1

    out, err = capsys.readouterr()
    assert out == ""
    assert "yours to update: it shares commits with " in err


@pytest.mark.parametrize("base", ["main", "b12"])
def test_one_a_local_one_is_built_on_is_refused(fork: Fork, base: str) -> None:
    for number in (12, 13):
        fork.pull(number)
        _to_fork(fork, number)
    local = Local(fork)
    local.pull(3, on="b12", base=base)

    _refused(
        fork,
        12,
        "local-3 targets its branch"
        if base == "b12"
        else "it shares commits with local-3",
    )
    assert fork.run("13", "--pr", command="branch") == 0, fork.told
