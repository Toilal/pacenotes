"""`--pr`: the commands of the `update` skill given a pull request that closes no issue,
its branch read, pushed and its checks told by its own number."""

from __future__ import annotations

import re
import shlex
import shutil
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest

from pacenotes import git, github, hosts
from pacenotes.cli import main
from pacenotes.commands import checks
from pacenotes.commands.pr import own_request
from pacenotes.host import Check, HostError

from .conftest import FakeGh, FakeGlab, issue
from .test_contribution import (
    FORK,
    PULL_URL,
    UP,
    _commit,
    _config,
    _integration,
    _pull,
    fork,
)
from .test_host import GitHubWorld, GitLabWorld, World

__all__ = ["fork"]
HEAD = "fix-typo"
REF = f"refs/remotes/origin/{HEAD}"
Shown = Callable[..., dict[str, Any]]


@pytest.fixture
def pull(fork: Path, fake_gh: FakeGh) -> Shown:
    """The user's open pull request 9, from the fork's branch, which closes no
    issue; called with fields, it takes them."""
    git.run(["switch", "--quiet", "-c", HEAD], fork)
    _commit(fork, "typo.txt")
    git.run(["push", "--quiet", "origin", HEAD], fork)

    def shown(*, mine: bool = True, **more: Any) -> dict[str, Any]:
        fields = {"headRefName": HEAD, "body": "By hand.", **more}
        source = fields.pop("source", FORK)
        item = _pull(9, source, **fields)
        fake_gh.on("pr", "view", "9", returns=item)
        fake_gh.on("pr", "list", returns=[item] if mine else [])
        return item

    shown()
    return shown


def _on_fork(root: Path) -> str:
    return git.run(["rev-parse", f"refs/heads/{HEAD}"], root.parent / "me/r").strip()


def _rebased(root: Path) -> str:
    git.run(["rebase", "--quiet", git.fetched_base("main", root)], root)
    return git.head(root)


def _moved(root: Path) -> str:
    """Someone else's commit on the branch, on origin."""
    other = root.parent / "other"
    source = str(root.parent / "me/r")
    git.run(["clone", "--quiet", "-b", HEAD, source, str(other)], root.parent)
    theirs = _commit(other, "theirs.txt")
    git.run(["push", "--quiet", "origin", HEAD], other)
    return theirs


def _single(root: Path) -> None:
    """Has the clone follow no other branch of origin than main."""
    only = "+refs/heads/main:refs/remotes/origin/main"
    git.run(["config", "remote.origin.fetch", only], root)


def _closing(pull: Shown, fake: FakeGh, state: str, closing: list[int]) -> None:
    """Issue 7, in that state, closed by these pull requests, the user's 9 included."""
    url = f"https://github.com/{UP}/issues/7"
    pull(closingIssuesReferences=[{"number": 7, "url": url}])
    fake.on("pr", "view", "12", returns=_pull(12, FORK))
    named = [{"number": n, "url": f"{PULL_URL}/{n}"} for n in closing]
    item = {**issue(7), "state": state, "url": url}
    fake.on(
        *("issue", "view", "7"),
        returns={**item, "closedByPullRequestsReferences": named},
    )


def _edits(fake: FakeGh) -> list[list[str]]:
    return [call for call in fake.calls if call[:2] == ["pr", "edit"]]


def _world(name: str, fake_gh: FakeGh, fake_glab: FakeGlab) -> World:
    return GitHubWorld(fake_gh) if name == "github" else GitLabWorld(fake_glab)


on_each = pytest.mark.parametrize("host", ["github", "gitlab"])


@on_each
def test_on_each_host_the_user_s_open_request_from_the_repository_is_theirs(
    fake_gh: FakeGh, fake_glab: FakeGlab, host: str
) -> None:
    world = _world(host, fake_gh, fake_glab)
    fake_gh.on("api", returns={"default_branch": "develop"})
    world.change_request(9, head=HEAD)
    assert own_request(9, world.host()).head == HEAD

    world.change_request(9, head=HEAD, from_fork=True)
    with pytest.raises(HostError, match="another repository"):
        own_request(9, world.host())

    world.change_request(9, head=HEAD, state="closed")
    with pytest.raises(HostError, match="it is closed"):
        own_request(9, world.host())


# The push


@pytest.mark.spawns
@pytest.mark.real_host
def test_a_pull_request_is_pushed_over_what_was_read(
    fork: Path, pull: Shown, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["branch", "9", "--pr"]) == 0
    here = _rebased(fork)

    assert main(["pr", "9", "--pr"]) == 0

    assert _on_fork(fork) == here
    assert f"PR #9 pushed: {PULL_URL}/9\n" in capsys.readouterr().out
    assert not _edits(fake_gh)
    assert not [call for call in fake_gh.calls if call[0] == "issue"]

    _commit(fork, "again.txt")
    git.run(["commit", "--quiet", "--amend", "-m", "fix: reworded"], fork)
    assert main(["pr", "9", "--pr"]) == 0
    assert _on_fork(fork) == git.head(fork)


@pytest.mark.spawns
@pytest.mark.real_host
def test_a_git_older_than_2_30_pushes_too(
    fork: Path, pull: Shown, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = git.run

    def older(args: Sequence[str], cwd: Path, **more: Any) -> str:
        if "--force-if-includes" in args:
            raise git.GitError("error: unknown option `force-if-includes'")
        return run(args, cwd, **more)

    monkeypatch.setattr(git, "run", older)
    here = _rebased(fork)

    assert main(["pr", "9", "--pr"]) == 0

    assert _on_fork(fork) == here


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("single", [False, True])
@pytest.mark.parametrize("fetched", [False, True])
def test_a_branch_that_moved_since_is_not_pushed_over(
    fork: Path,
    pull: Shown,
    capsys: pytest.CaptureFixture[str],
    fetched: bool,
    single: bool,
) -> None:
    if single:
        _single(fork)
    assert main(["branch", "9", "--pr"]) == 0
    _rebased(fork)
    theirs = _moved(fork)
    if fetched:
        git.run(["fetch", "--quiet", "origin", f"+refs/heads/{HEAD}:{REF}"], fork)

    assert main(["pr", "9", "--pr"]) == 1

    assert _on_fork(fork) == theirs
    assert "that this one never held" in capsys.readouterr().err


@pytest.mark.spawns
@pytest.mark.real_host
def test_commits_taken_in_since_let_the_push_through(
    fork: Path, pull: Shown, capsys: pytest.CaptureFixture[str]
) -> None:
    _moved(fork)
    assert main(["branch", "9", "--pr"]) == 0
    at = re.search(rf"origin/{HEAD}: at (\w+)\n", capsys.readouterr().err)
    assert at
    git.run(["merge", "--quiet", "--ff-only", at[1]], fork)
    here = _rebased(fork)

    assert main(["pr", "9", "--pr"]) == 0

    assert _on_fork(fork) == here


@pytest.mark.spawns
@pytest.mark.real_host
def test_a_branch_never_read_is_read_by_the_push(fork: Path, pull: Shown) -> None:
    _single(fork)
    git.run(["update-ref", "-d", REF], fork)
    here = _rebased(fork)

    assert main(["pr", "9", "--pr"]) == 0

    assert _on_fork(fork) == here


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("command", ["pr", "branch"])
@pytest.mark.parametrize(
    ("fields", "why"),
    [
        ({"mine": False}, "someone else's"),
        ({"state": "CLOSED"}, "it is closed"),
        ({"state": "MERGED"}, "it is merged"),
        ({"source": "someone/r"}, "in another repository"),
        ({"source": ""}, "in another repository"),
        ({"headRefName": "main"}, "a default branch"),
    ],
)
def test_a_pull_request_that_is_not_the_user_s_to_push_is_refused(
    fork: Path,
    pull: Shown,
    capsys: pytest.CaptureFixture[str],
    command: str,
    fields: dict[str, Any],
    why: str,
) -> None:
    pull(**fields)
    before = _on_fork(fork)
    _commit(fork, "more.txt")

    assert main([command, "9", "--pr"]) == 1

    assert _on_fork(fork) == before
    assert why in capsys.readouterr().err


@pytest.mark.spawns
@pytest.mark.real_host
def test_only_the_branch_of_the_pull_request_is_pushed(
    fork: Path, pull: Shown, capsys: pytest.CaptureFixture[str]
) -> None:
    before = _on_fork(fork)
    git.run(["switch", "--quiet", "-c", "another"], fork)

    assert main(["pr", "9", "--pr"]) == 1

    assert _on_fork(fork) == before
    assert f"on another, not on {HEAD}" in capsys.readouterr().err


@pytest.mark.spawns
@pytest.mark.real_host
def test_what_integration_gathers_is_not_pushed(
    fork: Path, pull: Shown, capsys: pytest.CaptureFixture[str]
) -> None:
    before = _on_fork(fork)
    _integration(fork)
    git.run(["branch", "--quiet", "--force", HEAD, "integration"], fork)
    git.run(["switch", "--quiet", HEAD], fork)

    assert main(["pr", "9", "--pr"]) == 1

    assert _on_fork(fork) == before
    assert "holds a merge of integration" in capsys.readouterr().err


@pytest.mark.spawns
@pytest.mark.real_host
def test_what_the_fork_keeps_is_not_pushed(
    fork: Path, pull: Shown, capsys: pytest.CaptureFixture[str]
) -> None:
    before = _on_fork(fork)
    git.run(["switch", "--quiet", "-c", "fork"], fork)
    _commit(fork, "kept.txt")
    git.run(["switch", "--quiet", HEAD], fork)
    git.run(["merge", "--quiet", "--no-ff", "-m", "Merge fork", "fork"], fork)

    assert main(["pr", "9", "--pr"]) == 1

    assert _on_fork(fork) == before
    err = capsys.readouterr().err
    assert "feat: kept.txt" in err
    assert "typo.txt" not in err


@pytest.mark.parametrize(
    "more", [["--title", "T"], ["--body", "f"], ["--fill", "a=f"], ["--ready"]]
)
def test_the_push_of_a_pull_request_takes_nothing_else(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str], more: list[str]
) -> None:
    assert main(["pr", "9", "--pr", *more]) == 1

    assert "no other option" in capsys.readouterr().err
    assert not fake_gh.calls


# The branch


@pytest.mark.spawns
@pytest.mark.real_host
def test_the_branch_of_a_pull_request_is_named_and_read(
    fork: Path, pull: Shown, capsys: pytest.CaptureFixture[str]
) -> None:
    theirs = _moved(fork)

    assert main(["branch", "9", "--pr"]) == 0

    out, err = capsys.readouterr()
    assert out == f"{HEAD}\n"
    behind = (
        f"origin/{HEAD}: 1 commit(s) there that {HEAD} never held here, to take in "
        f"before anything else:"
    )
    assert err.splitlines()[-7:] == [
        f"{HEAD}: checked out in {fork}",
        f"origin/{HEAD}: at {theirs}",
        behind,
        f"  {git.run(['rev-parse', '--short', theirs], fork).strip()} feat: theirs.txt",
        "its base: main, upstream/main",
        "PR #9 closes no open issue of its own: its work goes on by --pr",
        'native review: the `code-review` skill, args "medium upstream/main...HEAD"',
    ]


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("kept", [False, True])
def test_a_branch_checked_out_nowhere_is_said(
    fork: Path, pull: Shown, capsys: pytest.CaptureFixture[str], kept: bool
) -> None:
    git.run(["switch", "--quiet", "main"], fork)
    if not kept:
        git.run(["branch", "--quiet", "-D", HEAD], fork)

    assert main(["branch", "9", "--pr"]) == 0

    told = f"{HEAD}: {'here' if kept else 'not here yet'}, checked out nowhere"
    assert told in capsys.readouterr().err


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize(
    ("state", "closing", "by_issue"),
    [("OPEN", [9], True), ("OPEN", [9, 12], False), ("CLOSED", [9], False)],
)
def test_a_pull_request_that_closes_an_open_issue_goes_by_it(
    fork: Path,
    pull: Shown,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    state: str,
    closing: list[int],
    by_issue: bool,
) -> None:
    _closing(pull, fake_gh, state, closing)

    assert main(["branch", "9", "--pr"]) == 0

    err = capsys.readouterr().err
    assert ("closes #7: its work goes on by that issue" in err) is by_issue
    assert ("goes on by --pr\nnative review:" in err) is not by_issue


@pytest.mark.spawns
@pytest.mark.real_host
def test_naming_the_branch_of_an_issue_lets_no_push_over_others_commits_through(
    fork: Path, pull: Shown, fake_gh: FakeGh
) -> None:
    _closing(pull, fake_gh, "OPEN", [9])
    _rebased(fork)
    theirs = _moved(fork)
    assert main(["pr", "7"]) == 1

    assert main(["branch", "9", "--pr"]) == 0

    assert main(["pr", "7"]) == 1
    assert _on_fork(fork) == theirs


@pytest.mark.spawns
@pytest.mark.real_host
def test_the_base_of_a_pull_request_is_fetched_whichever_it_is(
    fork: Path, pull: Shown, capsys: pytest.CaptureFixture[str]
) -> None:
    up = fork.parent / "up/r"
    pull(baseRefName="release-2")
    git.run(["branch", "release-2", "main~1"], up)
    assert main(["branch", "9", "--pr"]) == 0
    git.run(["branch", "--force", "release-2", "main"], up)

    assert main(["branch", "9", "--pr"]) == 0

    now = git.run(["rev-parse", "main"], up).strip()
    err = capsys.readouterr().err
    assert f"its base: release-2, {now}\n" in err
    assert f'args "medium {now}...HEAD"' in err
    assert git.known(now, fork)


@pytest.mark.spawns
def test_a_base_that_is_an_issue_s_branch_is_read_without_moving_its_ref(
    fork: Path,
    pull: Shown,
    fake_gh: FakeGh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    git.run(["remote", "remove", "upstream"], fork)
    monkeypatch.setattr(hosts, "find", lambda repo: github.GitHub(FORK))
    fake_gh.on("api", f"repos/{FORK}", returns={"default_branch": "main"})
    pull(baseRefName="feat-1", isCrossRepository=False)
    git.run(["push", "--quiet", "origin", "main:feat-1"], fork)
    before = git.resolve("refs/remotes/origin/feat-1", fork)
    origin = fork.parent / "me/r"
    git.run(["branch", "--force", "feat-1", HEAD], origin)

    assert main(["branch", "9", "--pr"]) == 0

    assert f"its base: feat-1, {_on_fork(fork)}\n" in capsys.readouterr().err
    assert git.resolve("refs/remotes/origin/feat-1", fork) == before


@pytest.mark.spawns
@pytest.mark.real_host
def test_an_issue_that_cannot_be_read_is_not_taken_for_none(
    fork: Path, pull: Shown, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    url = f"https://github.com/{UP}/issues/7"
    pull(closingIssuesReferences=[{"number": 7, "url": url}])
    fake_gh.on("issue", "view", "7", fails="HTTP 502")

    assert main(["branch", "9", "--pr"]) == 1

    out, err = capsys.readouterr()
    assert not out
    assert "HTTP 502" in err


@pytest.mark.spawns
@pytest.mark.real_host
def test_a_review_turned_off_is_not_asked_for(
    fork: Path, pull: Shown, capsys: pytest.CaptureFixture[str]
) -> None:
    _config(fork, "review: {mode: none}\n")

    assert main(["branch", "9", "--pr"]) == 0

    err = capsys.readouterr().err
    assert err.endswith("native review: turned off by the configuration\n")


@pytest.mark.parametrize(
    "more", [["10"], ["--desc", "x"], ["--kind", "bug"], ["--new"]]
)
def test_the_branch_of_a_pull_request_takes_nothing_else(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str], more: list[str]
) -> None:
    assert main(["branch", "9", *more, "--pr"]) == 1

    assert "no other option" in capsys.readouterr().err
    assert not fake_gh.calls


# The checks


@on_each
def test_the_checks_of_a_pull_request_need_no_issue(
    fake_gh: FakeGh,
    fake_glab: FakeGlab,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    host: str,
) -> None:
    world = _world(host, fake_gh, fake_glab)
    monkeypatch.setattr(hosts, "find", lambda repo: world.host())
    world.change_request(9, head=HEAD)
    world.checks(9, Check("tests", "pending"))
    monkeypatch.setattr(
        checks.time, "sleep", lambda _: world.checks(9, Check("tests", "passed"))
    )

    assert main(["checks", "9", "--pr"]) == 1
    assert main(["checks", "9", "--pr", "--watch"]) == 0

    out = capsys.readouterr().out
    assert "check(s), pending left\n" in out
    assert out.endswith("check(s), none failed nor pending\n")
    assert not [call for call in fake_gh.calls if call[0] == "issue"]


# The commits here that origin lacks


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("by_issue", [False, True])
def test_commits_never_pushed_are_listed(
    fork: Path,
    pull: Shown,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    by_issue: bool,
) -> None:
    if by_issue:
        _closing(pull, fake_gh, "OPEN", [9])
    assert main(["branch", "9", "--pr"]) == 0
    assert "lacks" not in capsys.readouterr().err
    _commit(fork, "kept.txt")
    git.run(["merge", "--quiet", "--no-ff", "-m", "Merge main", "upstream/main"], fork)

    assert main(["branch", "9", "--pr"]) == 0

    err = capsys.readouterr().err
    assert (
        f"{HEAD}: 2 commit(s) here that origin/{HEAD} lacks, which a push would publish"
    ) in err
    assert " feat: kept.txt\n" in err
    assert " Merge main\n" in err
    assert "feat: later.txt" not in err


@pytest.mark.spawns
@pytest.mark.real_host
def test_the_branch_of_an_issue_that_origin_lacks_is_named_all_the_same(
    fork: Path, pull: Shown, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _closing(pull, fake_gh, "OPEN", [9])
    git.run(["push", "--quiet", "origin", "--delete", HEAD], fork)

    assert main(["branch", "9", "--pr"]) == 0

    out, err = capsys.readouterr()
    assert out == f"{HEAD}\n"
    assert f"{HEAD}: 1 commit(s) here that origin/{HEAD} lacks, which a push" in err
    assert "its work goes on by that issue" in err


@pytest.mark.spawns
@pytest.mark.real_host
def test_a_branch_rebased_elsewhere_is_told_from_one_only_ahead(
    fork: Path, pull: Shown, capsys: pytest.CaptureFixture[str]
) -> None:
    old = git.head(fork)
    _rebased(fork)
    assert main(["pr", "9", "--pr"]) == 0
    git.run(["reset", "--quiet", "--hard", old], fork)
    capsys.readouterr()

    assert main(["branch", "9", "--pr"]) == 0

    err = capsys.readouterr().err
    assert "the two have diverged:\n" in err
    assert "a push would publish" not in err


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("by_issue", [False, True])
def test_the_commits_of_origin_that_the_branch_lacks_are_listed(
    fork: Path,
    pull: Shown,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    by_issue: bool,
) -> None:
    if by_issue:
        _closing(pull, fake_gh, "OPEN", [9])
    _moved(fork)

    assert main(["branch", "9", "--pr"]) == 0

    err = capsys.readouterr().err
    assert (
        f"origin/{HEAD}: 1 commit(s) there that {HEAD} never held here, to take" in err
    )
    assert " feat: theirs.txt\n" in err
    assert "a push would publish" not in err


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("by_issue", [False, True])
def test_a_commit_dropped_here_is_named_before_the_push_takes_it_off(
    fork: Path,
    pull: Shown,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    by_issue: bool,
) -> None:
    if by_issue:
        _closing(pull, fake_gh, "OPEN", [9])
    dropped = _commit(fork, "dropped.txt")
    git.run(["push", "--quiet", "origin", HEAD], fork)
    git.run(["reset", "--quiet", "--hard", "HEAD~1"], fork)
    short = git.run(["rev-parse", "--short", dropped], fork).strip()

    assert main(["branch", "9", "--pr"]) == 0
    err = capsys.readouterr().err
    assert (
        f"origin/{HEAD}: 1 commit(s) there that {HEAD} held and dropped here, which a "
        f"push would take off:\n  {short} feat: dropped.txt\n"
    ) in err
    assert "to take in" not in err

    if not by_issue:
        assert main(["pr", "9", "--pr"]) == 0
        assert _on_fork(fork) == git.head(fork)


@pytest.mark.spawns
@pytest.mark.real_host
def test_a_commit_dropped_here_is_told_from_one_never_held(
    fork: Path, pull: Shown, capsys: pytest.CaptureFixture[str]
) -> None:
    _commit(fork, "dropped.txt")
    git.run(["push", "--quiet", "origin", HEAD], fork)
    git.run(["reset", "--quiet", "--hard", "HEAD~1"], fork)
    _moved(fork)

    assert main(["branch", "9", "--pr"]) == 0

    err = capsys.readouterr().err
    never, _, dropped = err.partition("held and dropped here")
    assert "feat: theirs.txt" in never
    assert "feat: dropped.txt" not in never
    assert "feat: dropped.txt" in dropped
    assert "feat: theirs.txt" not in dropped


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("how", ["rebased", "amended"])
def test_what_a_rewrite_replaced_is_not_said_to_be_dropped(
    fork: Path, pull: Shown, capsys: pytest.CaptureFixture[str], how: str
) -> None:
    if how == "amended":
        git.run(["commit", "--quiet", "--amend", "-m", "fix: reworded"], fork)
    else:
        _rebased(fork)

    assert main(["branch", "9", "--pr"]) == 0

    err = capsys.readouterr().err
    assert "dropped here" not in err
    assert "feat: typo.txt\n" not in err.partition("diverged:")[0]


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("theirs", [False, True])
def test_a_branch_reset_onto_a_newer_base_is_said_to_drop_its_commits(
    fork: Path, pull: Shown, capsys: pytest.CaptureFixture[str], theirs: bool
) -> None:
    pushed = _on_fork(fork)
    base = git.fetched_base("main", fork)
    assert not git.holds(pushed, base, fork)
    if theirs:
        _moved(fork)
    git.run(["reset", "--quiet", "--hard", base], fork)

    assert main(["branch", "9", "--pr"]) == 0

    never, _, dropped = capsys.readouterr().err.partition("held and dropped here")
    assert "feat: typo.txt\n" in dropped
    assert dropped.count("feat: ") == 1
    assert ("feat: theirs.txt\n" in never) is theirs
    assert "feat: typo.txt" not in never


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("moved", [False, True])
def test_commits_dropped_here_are_taken_back_by_the_skill_s_command(
    fork: Path, pull: Shown, moved: bool
) -> None:
    pushed = _on_fork(fork)
    onto = git.fetched_base("main", fork) if moved else "HEAD~1"
    git.run(["reset", "--quiet", "--hard", onto], fork)

    git.run(["reset", "--quiet", "--keep", pushed], fork)

    assert git.head(fork) == pushed
    assert git.run(["status", "--porcelain"], fork) == ""


# A worktree that is gone


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("locked", [False, True])
def test_a_branch_held_by_a_worktree_that_is_gone_is_said_with_what_frees_it(
    fork: Path, pull: Shown, capsys: pytest.CaptureFixture[str], locked: bool
) -> None:
    git.run(["switch", "--quiet", "main"], fork)
    tree = fork.parent / "a tree"
    git.run(["worktree", "add", "--quiet", str(tree), HEAD], fork)
    if locked:
        git.run(["worktree", "lock", "--reason", "away", str(tree)], fork)
    shutil.rmtree(tree)
    with pytest.raises(git.GitError):
        git.run(["switch", "--quiet", HEAD], fork)

    assert main(["branch", "9", "--pr"]) == 0

    err = capsys.readouterr().err
    [told] = [line for line in err.splitlines() if "held by the worktree" in line]
    assert str(tree) in told
    assert "checked out nowhere" not in err
    ways = re.findall(r"`git ([^`]+)`", told)
    assert len(ways) == 1 + locked
    for way in ways:
        git.run(shlex.split(way), fork)
    git.run(["switch", "--quiet", HEAD], fork)


# The fork's default branch


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("command", ["pr", "branch"])
def test_the_fork_s_default_branch_is_refused_whatever_its_name(
    fork: Path, pull: Shown, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    origin = fork.parent / "me/r"
    git.run(["symbolic-ref", "HEAD", f"refs/heads/{HEAD}"], origin)
    before, here = _on_fork(fork), _commit(fork, "more.txt")

    assert main([command, "9", "--pr"]) == 1

    assert f"it comes from {HEAD}, the fork's default branch" in capsys.readouterr().err
    assert _on_fork(fork) == before
    assert git.head(fork) == here


# Without a reflog


def _forgotten(root: Path, how: str) -> None:
    """Has git keep no reflog of the branch, or drop what it had."""
    if how == "off":
        git.run(["config", "core.logAllRefUpdates", "false"], root)
        git.run(["switch", "--quiet", "main"], root)
        git.run(["branch", "--quiet", "-D", HEAD], root)
        git.run(["switch", "--quiet", "--no-track", "-c", HEAD, REF], root)
    else:
        _expired(root)


def _expired(root: Path) -> None:
    now = ["--expire=now", "--expire-unreachable=now"]
    git.run(["reflog", "expire", *now, f"refs/heads/{HEAD}"], root)


def _advised(err: str) -> list[list[str]]:
    told = re.findall(r"`git ([^`]+)`", err)
    assert told, err
    return [shlex.split(way) for way in told]


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("how", ["off", "expired"])
@pytest.mark.parametrize("theirs", [False, True])
def test_without_a_reflog_the_refusal_gives_a_way_out(
    fork: Path, pull: Shown, capsys: pytest.CaptureFixture[str], how: str, theirs: bool
) -> None:
    _forgotten(fork, how)
    _rebased(fork)
    if theirs:
        _moved(fork)
        git.run(["fetch", "--quiet", "origin", f"+refs/heads/{HEAD}:{REF}"], fork)
    if how == "expired":
        _expired(fork)
    before = _on_fork(fork)

    assert main(["pr", "9", "--pr"]) == 1

    err = capsys.readouterr().err
    assert f"git keeps no reflog of {HEAD}" in err
    assert _on_fork(fork) == before
    for way in _advised(err):
        git.run(way, fork)
    assert main(["branch", "9", "--pr"]) == 0
    here = _rebased(fork)
    assert (fork / "theirs.txt").exists() is theirs
    assert main(["pr", "9", "--pr"]) == 0
    assert _on_fork(fork) == here


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("moved", [False, True])
def test_a_reflog_expired_before_the_update_still_tells_where_it_started(
    fork: Path, pull: Shown, capsys: pytest.CaptureFixture[str], moved: bool
) -> None:
    _expired(fork)
    _rebased(fork)
    theirs = _moved(fork) if moved else ""
    git.run(["fetch", "--quiet", "origin", f"+refs/heads/{HEAD}:{REF}"], fork)

    assert main(["pr", "9", "--pr"]) == int(moved)

    assert _on_fork(fork) == (theirs or git.head(fork))
    assert "no reflog" not in capsys.readouterr().err


# A commit removed from origin


def _removed(root: Path) -> tuple[str, str]:
    """The branch pushed with a commit someone else then removed from origin: that
    commit, and the one origin is back at."""
    kept = git.head(root)
    secret = _commit(root, "secret.txt")
    git.run(["push", "--quiet", "origin", HEAD], root)
    bare = root.parent / "me/r"
    git.run(["update-ref", f"refs/heads/{HEAD}", kept], bare)
    return secret, kept


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("here", [False, True])
@pytest.mark.parametrize("by_issue", [False, True])
def test_a_commit_removed_from_origin_is_named_and_never_put_back(
    fork: Path,
    pull: Shown,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    by_issue: bool,
    here: bool,
) -> None:
    if by_issue:
        _closing(pull, fake_gh, "OPEN", [9])
    secret, kept = _removed(fork)
    if not here:
        git.run(["switch", "--quiet", "--detach"], fork)
        git.run(["branch", "--quiet", "-D", HEAD], fork)
    refs = git.run(["for-each-ref"], fork)

    assert main(["branch", "9", "--pr"]) == 0

    err = capsys.readouterr().err
    short = git.run(["rev-parse", "--short", secret], fork).strip()
    assert (
        f"origin/{HEAD}: at {kept}\n"
        f"origin/{HEAD}: 1 commit(s) it had when last read here and no longer has, "
        f"removed there, not to be put back:\n"
        f"  {short} feat: secret.txt\n"
    ) in err
    assert "a push would publish" not in err
    assert git.run(["for-each-ref", REF], fork) in refs

    if not here:
        git.run(["switch", "--quiet", "-c", HEAD], fork)
    for way in (["pr", "9", "--pr"], *([["pr", "7"]] if by_issue else [])):
        assert main(way) == 1
        assert "no longer has on origin commits it had" in capsys.readouterr().err
        assert _on_fork(fork) == kept

    git.run(["reset", "--quiet", "--hard", kept], fork)
    for way in _advised(err):
        git.run(way, fork)
    assert main(["branch", "9", "--pr"]) == 0
    assert "removed there" not in capsys.readouterr().err
    made = _commit(fork, "more.txt")
    assert main(["pr", "9", "--pr"]) == 0
    assert _on_fork(fork) == made


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("base", ["main", "release-2"])
def test_the_base_is_given_when_the_pull_request_closes_an_issue(
    fork: Path,
    pull: Shown,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    base: str,
) -> None:
    url = f"https://github.com/{UP}/issues/7"
    _closing(pull, fake_gh, "OPEN", [9])
    pull(closingIssuesReferences=[{"number": 7, "url": url}], baseRefName=base)
    up = fork.parent / "up/r"
    git.run(["branch", "release-2", "main~1"], up)

    assert main(["branch", "9", "--pr"]) == 0

    at = "upstream/main" if base == "main" else git.resolve("release-2", up)
    assert (
        f"its base: {base}, {at}\nPR #9 closes #7: its work goes on by that issue\n"
    ) in capsys.readouterr().err


# A push address of its own


@pytest.fixture(params=["pushurl", "rewritten", "rewritten twice"])
def mirrored(request: pytest.FixtureRequest, fork: Path) -> Path:
    """The fork's checkout, which reads origin from a mirror that no longer follows and
    pushes to `me/r`, by a push URL of its own or by git's rewriting of addresses."""
    pushed, mirror = str(fork.parent / "me/r"), str(fork.parent / "mirror/me/r")
    git.run(["clone", "--quiet", "--bare", pushed, mirror], fork.parent)
    if request.param == "pushurl":
        git.run(["remote", "set-url", "origin", mirror], fork)
        git.run(["remote", "set-url", "--push", "origin", pushed], fork)
    else:
        git.run(["remote", "set-url", "origin", mirror], fork)
        git.run(["config", f"url.{pushed}.pushInsteadOf", mirror], fork)
    if request.param == "rewritten twice":
        git.run(["config", f"url.{mirror}.insteadOf", pushed], fork)
    return fork


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("by_issue", [False, True])
def test_a_branch_rebased_is_pushed_again_whatever_the_mirror_has(
    mirrored: Path, pull: Shown, fake_gh: FakeGh, by_issue: bool
) -> None:
    if by_issue:
        _closing(pull, fake_gh, "OPEN", [9])
        fake_gh.on("pr", "edit", "9")
    way = ["pr", "7"] if by_issue else ["pr", "9", "--pr"]
    _commit(mirrored, "more.txt")
    assert main(way) == 0
    here = _rebased(mirrored)

    assert main(["branch", "9", "--pr"]) == 0
    assert main(way) == 0

    assert _on_fork(mirrored) == here
    assert git.resolve(REF, mirrored) == here


def _synced(root: Path) -> None:
    """The mirror brought up to date with the repository it copies."""
    pushed, mirror = root.parent / "me/r", root.parent / "mirror/me/r"
    every = "+refs/heads/*:refs/heads/*"
    git.run(["fetch", "--quiet", "--prune", str(pushed), every], mirror)


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("by_issue", [False, True])
@pytest.mark.parametrize("rewritten", [False, True])
def test_a_branch_that_moved_where_the_push_goes_is_left_as_it_is(
    mirrored: Path,
    pull: Shown,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    by_issue: bool,
    rewritten: bool,
) -> None:
    if by_issue:
        _closing(pull, fake_gh, "OPEN", [9])
        fake_gh.on("pr", "edit", "9")
    way = ["pr", "7"] if by_issue else ["pr", "9", "--pr"]
    theirs = _moved(mirrored)
    _rebased(mirrored) if rewritten else _commit(mirrored, "mine.txt")

    assert main(way) == 1

    assert _on_fork(mirrored) == theirs
    err = capsys.readouterr().err
    assert f"{HEAD} moved on origin since this clone last knew it there" in err
    assert str(mirrored.parent / "me/r") not in err.partition("left as it is")[2]


@pytest.mark.spawns
@pytest.mark.real_host
def test_a_push_elsewhere_forces_nothing_when_this_clone_knows_nothing_there(
    mirrored: Path, pull: Shown, capsys: pytest.CaptureFixture[str]
) -> None:
    git.run(["update-ref", "-d", REF], mirrored)
    made = _commit(mirrored, "more.txt")
    assert main(["pr", "9", "--pr"]) == 0
    assert _on_fork(mirrored) == made

    git.run(["update-ref", "-d", REF], mirrored)
    git.run(["commit", "--quiet", "--amend", "-m", "fix: reworded"], mirrored)
    assert main(["pr", "9", "--pr"]) == 1
    assert _on_fork(mirrored) == made
    assert "left as it is" in capsys.readouterr().err


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("gone", [False, True])
def test_what_moved_where_the_push_goes_is_read_as_the_refusal_says(
    fork: Path, pull: Shown, capsys: pytest.CaptureFixture[str], gone: bool
) -> None:
    pushed = str(fork.parent / "me/r")
    mirror = str(fork.parent / "mirror/me/r")
    git.run(["clone", "--quiet", "--bare", pushed, mirror], fork.parent)
    git.run(["remote", "set-url", "origin", mirror], fork)
    git.run(["remote", "set-url", "--push", "origin", pushed], fork)
    _moved(fork)
    if gone:
        ref = f"refs/heads/{HEAD}"
        git.run(["update-ref", "-d", ref], fork.parent / "me/r")
    assert main(["pr", "9", "--pr"]) == 1
    fetch, lost, drop = re.findall(r"`git ([^`]+)`", capsys.readouterr().err)
    subprocess.run(f"git {drop if gone else fetch}", shell=True, cwd=fork, check=True)
    if not gone:
        assert git.run(shlex.split(lost), fork) == ""

    if not gone:
        assert main(["pr", "9", "--pr"]) == 1
        err = capsys.readouterr().err
        assert "feat: theirs.txt\n" in err
        for way in _advised(err):
            git.run(way, fork)
        assert (fork / "theirs.txt").exists()
    here = _commit(fork, "more.txt")
    assert main(["pr", "9", "--pr"]) == 0
    assert _on_fork(fork) == here


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("user", ["", "someone@"])
@pytest.mark.parametrize("proxy", ["", "http://127.0.0.1:1"])
def test_a_push_elsewhere_runs_nothing_a_git_older_than_2_31_lacks(
    fork: Path, pull: Shown, monkeypatch: pytest.MonkeyPatch, user: str, proxy: str
) -> None:
    pushed = f"http://{user}127.0.0.1:1/me/r"
    git.run(["remote", "set-url", "--push", "origin", pushed], fork)
    if proxy:
        git.run(["config", "remote.origin.proxy", proxy], fork)
    ran: list[str] = []
    run = git.run

    def recorded(args: Sequence[str], cwd: Path, **more: Any) -> str:
        ran.extend([*args, *(more.get("env") or {})])
        return run(args, cwd, **more)

    monkeypatch.setattr(git, "run", recorded)
    _rebased(fork)

    assert main(["pr", "9", "--pr"]) == 1

    assert "push" in ran
    assert not [arg for arg in ran if "config-env" in arg or "GIT_CONFIG_" in arg]


@pytest.mark.spawns
@pytest.mark.real_host
def test_a_commit_taken_in_by_hand_is_pushed_over_in_a_single_branch_clone(
    fork: Path, pull: Shown
) -> None:
    _single(fork)
    pushed = f"file://{fork.parent / 'me/r'}"
    git.run(["remote", "set-url", "--push", "origin", pushed], fork)
    theirs = _moved(fork)
    git.run(["pull", "--quiet", "--ff-only", "origin", HEAD], fork)
    assert git.resolve(REF, fork) != theirs
    here = _commit(fork, "more.txt")

    assert main(["pr", "9", "--pr"]) == 0

    assert _on_fork(fork) == here
    assert git.resolve(REF, fork) == here


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("single", [False, True])
def test_a_commit_made_while_the_push_runs_is_not_taken_for_pushed(
    fork: Path, pull: Shown, single: bool
) -> None:
    if single:
        _single(fork)
    hook = fork / ".git/hooks/pre-push"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\ngit commit --quiet --allow-empty -m late\n")
    hook.chmod(0o755)
    made = _commit(fork, "more.txt")

    assert main(["pr", "9", "--pr"]) == 0
    assert _on_fork(fork) == git.resolve(REF, fork) == made

    hook.unlink()
    assert main(["pr", "9", "--pr"]) == 0
    assert _on_fork(fork) == git.head(fork) != made


@pytest.mark.spawns
@pytest.mark.real_host
def test_what_refuses_the_push_of_a_commit_taken_in_by_hand_is_said(
    fork: Path, pull: Shown, capsys: pytest.CaptureFixture[str]
) -> None:
    _single(fork)
    pushed = f"file://{fork.parent / 'me/r'}"
    git.run(["remote", "set-url", "--push", "origin", pushed], fork)
    theirs = _moved(fork)
    git.run(["pull", "--quiet", "--ff-only", "origin", HEAD], fork)
    hook = fork.parent / "me/r/hooks/pre-receive"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\necho not today >&2\nexit 1\n")
    hook.chmod(0o755)
    _commit(fork, "more.txt")

    assert main(["pr", "9", "--pr"]) == 1

    err = capsys.readouterr().err
    assert "not today" in err
    assert "moved on origin" not in err
    assert _on_fork(fork) == theirs


@pytest.mark.spawns
@pytest.mark.real_host
def test_a_branch_this_clone_does_not_know_where_the_push_goes_is_said_to_be(
    fork: Path, pull: Shown, capsys: pytest.CaptureFixture[str]
) -> None:
    pushed = f"file://{fork.parent / 'me/r'}"
    git.run(["remote", "set-url", "--push", "origin", pushed], fork)
    git.run(["update-ref", "-d", REF], fork)

    assert main(["branch", "9", "--pr"]) == 0

    err = capsys.readouterr().err
    assert "no such branch there" not in err
    assert "a push would publish" not in err
    way = re.search(rf"origin/{HEAD}: not known here .*, `(git fetch .+)` reads", err)
    assert way
    subprocess.run(way[1], shell=True, cwd=fork, check=True)
    assert main(["branch", "9", "--pr"]) == 0
    assert f"origin/{HEAD}: at {_on_fork(fork)}\n" in capsys.readouterr().err


@pytest.mark.spawns
@pytest.mark.real_host
def test_what_was_removed_where_the_push_goes_is_named_as_the_refusal_says(
    fork: Path, pull: Shown, capsys: pytest.CaptureFixture[str]
) -> None:
    pushed = f"file://{fork.parent / 'me/r'}"
    git.run(["remote", "set-url", "--push", "origin", pushed], fork)
    _, kept = _removed(fork)
    _commit(fork, "more.txt")

    assert main(["pr", "9", "--pr"]) == 1

    assert _on_fork(fork) == kept
    err = capsys.readouterr().err
    fetch, lost, _ = re.findall(r"`git ([^`]+)`", err)
    assert "names what it lost, not to be put back" in err
    subprocess.run(f"git {fetch}", shell=True, cwd=fork, check=True)
    assert "feat: secret.txt" in git.run(shlex.split(lost), fork)
    assert "feat: more.txt" not in git.run(shlex.split(lost), fork)


# A clone whose refspec maps origin's branches onto its own


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("refspec", ["+refs/heads/*:refs/heads/*", "+refs/*:refs/*"])
@pytest.mark.parametrize("by_issue", [False, True])
@pytest.mark.parametrize("again", [False, True])
def test_a_push_never_moves_a_branch_the_clone_maps_origin_s_onto(
    fork: Path,
    pull: Shown,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    refspec: str,
    by_issue: bool,
    again: bool,
) -> None:
    if by_issue:
        _closing(pull, fake_gh, "OPEN", [9])
        fake_gh.on("pr", "edit", "9")
    way = ["pr", "7"] if by_issue else ["pr", "9", "--pr"]
    git.run(["config", "remote.origin.fetch", refspec], fork)
    git.run(["update-ref", "-d", REF], fork)
    kept = git.head(fork)

    for name in ("one.txt", "two.txt")[: 1 + again]:
        made = _commit(fork, name)
        assert main(way) == 0
        assert _on_fork(fork) == git.head(fork) == made
    assert "`git" not in capsys.readouterr().err

    git.run(["reset", "--quiet", "--hard", kept], fork)
    assert main(way) == 0
    assert _on_fork(fork) == git.head(fork) == kept

    theirs = _moved(fork)
    assert main(way) == 1
    err = capsys.readouterr().err
    assert _on_fork(fork) == theirs
    assert not [w for w in _advised(err) if "update-ref" in w and REF not in w]


@pytest.fixture(params=["reflog", "no reflog"])
def logged(request: pytest.FixtureRequest, fork: Path) -> Path:
    """The fork's checkout, with a reflog of its refs or not."""
    if request.param == "no reflog":
        git.run(["config", "core.logAllRefUpdates", "false"], fork)
    return fork


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("pushed_from", ["here", "elsewhere"])
def test_what_was_removed_is_known_whoever_pushed_it(
    logged: Path,
    pull: Shown,
    capsys: pytest.CaptureFixture[str],
    pushed_from: str,
) -> None:
    kept = git.head(logged)
    if pushed_from == "here":
        _commit(logged, "theirs.txt")
        git.run(["push", "--quiet", "origin", HEAD], logged)
    else:
        _moved(logged)
        git.run(["fetch", "--quiet", "origin"], logged)
        git.run(["merge", "--quiet", "--ff-only", REF], logged)
    bare = logged.parent / "me/r"
    git.run(["update-ref", f"refs/heads/{HEAD}", kept], bare)

    assert main(["branch", "9", "--pr"]) == 0
    assert "removed there, not to be put back:\n" in capsys.readouterr().err
    assert main(["pr", "9", "--pr"]) == 1
    assert _on_fork(logged) == kept

    git.run(["update-ref", "-d", f"refs/heads/{HEAD}"], bare)
    assert main(["pr", "9", "--pr"]) == 1
    assert "is gone from origin" in capsys.readouterr().err


@pytest.mark.spawns
@pytest.mark.real_host
def test_a_branch_rebased_elsewhere_names_its_old_commits_as_removed(
    logged: Path, pull: Shown, capsys: pytest.CaptureFixture[str]
) -> None:
    other = logged.parent / "elsewhere"
    source = str(logged.parent / "me/r")
    git.run(["clone", "--quiet", "-b", HEAD, source, str(other)], logged.parent)
    git.run(["commit", "--quiet", "--amend", "-m", "feat: other words"], other)
    git.run(["push", "--quiet", "--force", "origin", HEAD], other)

    assert main(["branch", "9", "--pr"]) == 0

    err = capsys.readouterr().err
    assert "removed there, not to be put back:\n" in err
    assert " feat: typo.txt\n" in err


@pytest.mark.spawns
def test_a_lagging_mirror_ties_no_independent_pull_requests(
    mirrored: Path,
    pull: Shown,
    fake_gh: FakeGh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    pull(isCrossRepository=False)
    # Commits of one second count as copies of each other.
    monkeypatch.setenv("GIT_AUTHOR_DATE", "2026-01-02T00:00:00Z")
    git.run(["switch", "--quiet", "-c", "other-work", "main"], mirrored)
    _commit(mirrored, "other.txt")
    git.run(["push", "--quiet", "origin", "other-work"], mirrored)
    _synced(mirrored)
    git.run(["remote", "remove", "upstream"], mirrored)
    monkeypatch.setattr(hosts, "find", lambda repo: github.GitHub(FORK))
    fake_gh.on("api", f"repos/{FORK}", returns={"default_branch": "main"})
    both = [
        _pull(n, FORK, headRefName=head, isCrossRepository=False)
        for n, head in ((9, HEAD), (10, "other-work"))
    ]
    fake_gh.on("pr", "list", returns=both)
    monkeypatch.setenv("GIT_AUTHOR_DATE", "2026-01-03T00:00:00Z")
    git.run(["switch", "--quiet", "main"], mirrored)
    _commit(mirrored, "ahead.txt")
    git.run(["push", "--quiet", "origin", "main"], mirrored)
    for name in ("other-work", HEAD):
        git.run(["switch", "--quiet", name], mirrored)
        git.run(["rebase", "--quiet", "main"], mirrored)
        git.run(["push", "--quiet", "--force", "origin", name], mirrored)

    assert main(["branch", "9", "--pr"]) == 0, capsys.readouterr().err


@pytest.mark.spawns
@pytest.mark.real_host
def test_no_credentials_of_an_address_are_printed(
    fork: Path, pull: Shown, capfd: pytest.CaptureFixture[str]
) -> None:
    address = "https://someone:s3cret@127.0.0.1:1/me/r?a=b"
    git.run(["remote", "set-url", "--push", "origin", address], fork)

    assert main(["pr", "9", "--pr"]) == 1

    out, err = capfd.readouterr()
    assert "127.0.0.1" in err
    assert "s3cret" not in out + err
    assert "someone" not in out + err


@pytest.mark.parametrize(
    ("told", "shown"),
    [
        ("fatal: 'https://me:p@ss@h/r' failed", "fatal: 'https://h/r' failed"),
        ("fatal: 'https://token@h/r' failed", "fatal: 'https://h/r' failed"),
        ("fatal: https://h/r@v1 failed", "fatal: https://h/r@v1 failed"),
        ("git@h:o/r.git: denied", "git@h:o/r.git: denied"),
    ],
)
def test_git_s_words_are_given_without_what_logs_in(told: str, shown: str) -> None:
    assert git.anonymous(told) == shown
