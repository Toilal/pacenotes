"""An issue built in the checkout, without a worktree: `start` puts its branch there,
`merge` takes the checkout back, and neither loses what the checkout holds."""

from __future__ import annotations

import json
import re
import shlex
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import pacenotes.gh
from pacenotes import config, files, git, integration, store
from pacenotes.cli import main
from pacenotes.commands.review import _source
from pacenotes.github import GitHub

from . import files_repo
from .conftest import FakeGh, behind, clean_review
from .test_files import _code, _reviewed_and_accepted
from .test_flow import ACCEPTED, REPO, VIEW

pytestmark = pytest.mark.spawns

BRANCH = "feat-7-trips"


def _commit(root: Path, name: str, text: str = "x\n") -> str:
    (root / name).write_text(text, encoding="utf-8")
    git.run(["add", "--force", name], root)
    git.run(["commit", "--quiet", "-m", f"feat: {name}"], root)
    return git.head(root)


def _tip(ref: str, root: Path) -> str | None:
    try:
        return git.resolve(ref, root)
    except git.GitError:
        return None


def _state(root: Path) -> tuple[str, str, str, str]:
    """All that a refused command leaves as it was."""
    return (
        git.run(["symbolic-ref", "--quiet", "HEAD"], root),
        git.run(["for-each-ref", "refs/heads"], root),
        git.run(["status", "--porcelain", "--untracked-files=all"], root),
        git.run(["worktree", "list"], root),
    )


@pytest.fixture
def other(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Someone else's clone, which moves origin."""
    files_repo.identity(monkeypatch)
    bare = tmp_path / "origin.git"
    git.run(["init", "--quiet", "--bare", "-b", "develop", str(bare)], tmp_path)
    clone = tmp_path / "other"
    git.run(["clone", "--quiet", str(bare), str(clone)], tmp_path)
    git.run(["switch", "--quiet", "-C", "develop"], clone)
    _commit(clone, "code.txt")
    git.run(["push", "--quiet", "-u", "origin", "develop"], clone)
    return clone


@pytest.fixture
def checkout(
    tmp_path: Path, other: Path, fake_gh: FakeGh, monkeypatch: pytest.MonkeyPatch
) -> Path:
    root = tmp_path / "repo"
    git.run(["clone", "--quiet", str(tmp_path / "origin.git"), str(root)], tmp_path)
    fake_gh.on("api", returns={**REPO, "delete_branch_on_merge": True})
    fake_gh.on("repo", "view", returns=VIEW)
    monkeypatch.chdir(root)
    return root


def test_start_puts_the_branch_in_a_clean_checkout_from_the_up_to_date_default(
    checkout: Path, other: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    latest = _commit(other, "later.txt")
    git.run(["push", "--quiet"], other)

    assert main(["start", BRANCH]) == 0

    assert git.branch(checkout) == BRANCH
    assert git.head(checkout) == latest
    assert len(git.worktrees(checkout)) == 1
    assert f"on {BRANCH}, created from the up-to-date develop" in (
        capsys.readouterr().out
    )
    assert not git.run(["config", "--get-regexp", "^branch"], checkout).count(BRANCH)


def test_start_keeps_the_default_branch_s_own_commits_on_it(
    checkout: Path, other: Path
) -> None:
    mine = _commit(checkout, "mine.txt")

    assert main(["start", BRANCH]) == 0

    assert git.head(checkout) == git.head(other)
    assert _tip("develop", checkout) == mine


def _tracked(root: Path) -> None:
    (root / "code.txt").write_text("edited\n", encoding="utf-8")


def _staged(root: Path) -> None:
    _tracked(root)
    git.run(["add", "code.txt"], root)


def _untracked(root: Path) -> None:
    (root / "notes.txt").write_text("mine\n", encoding="utf-8")


def _another_branch(root: Path) -> None:
    git.run(["switch", "--quiet", "-c", "feat-8-other"], root)


def _detached(root: Path) -> None:
    git.run(["switch", "--quiet", "--detach"], root)


@pytest.mark.parametrize("resume", [False, True])
@pytest.mark.parametrize(
    ("holding", "said"),
    [
        (_tracked, "has changes pending: left as it is"),
        (_staged, "has changes pending: left as it is"),
        (_untracked, "has changes pending: left as it is"),
        (_another_branch, "is on feat-8-other, not on develop: left as it is"),
    ],
)
def test_start_leaves_a_checkout_that_holds_something_as_it_is(
    checkout: Path,
    capsys: pytest.CaptureFixture[str],
    holding: Callable[[Path], None],
    said: str,
    resume: bool,
) -> None:
    if resume:
        git.run(["branch", BRANCH], checkout)
    holding(checkout)
    before = _state(checkout)

    assert main(["start", BRANCH, *(["--resume"] if resume else [])]) == 1

    assert said in capsys.readouterr().err
    assert _state(checkout) == before


def test_start_leaves_a_detached_checkout_as_it_is(
    checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _detached(checkout)

    assert main(["start", BRANCH]) == 1

    assert "HEAD is detached" in capsys.readouterr().err
    assert _tip(BRANCH, checkout) is None


def test_start_leaves_a_worktree_to_its_own_issue(
    checkout: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    tree = tmp_path / "tree"
    git.run(["worktree", "add", "--quiet", "--detach", str(tree)], checkout)
    monkeypatch.chdir(tree)

    assert main(["start", BRANCH]) == 1

    assert "this is a worktree, not the main checkout" in capsys.readouterr().err
    assert _tip(BRANCH, checkout) is None


def test_start_never_writes_over_an_ignored_file(
    checkout: Path, other: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    git.exclude_file(checkout).write_text(".env\n", encoding="utf-8")
    (checkout / ".env").write_text("mine\n", encoding="utf-8")
    _commit(other, ".env", "theirs\n")
    git.run(["push", "--quiet"], other)

    assert main(["start", BRANCH]) == 1

    assert ".env" in capsys.readouterr().err
    assert (checkout / ".env").read_text(encoding="utf-8") == "mine\n"
    assert git.branch(checkout) == "develop"


@pytest.mark.parametrize("where", ["here", "origin"])
def test_start_goes_on_with_a_branch_only_when_told_to(
    checkout: Path, other: Path, capsys: pytest.CaptureFixture[str], where: str
) -> None:
    place = checkout if where == "here" else other
    git.run(["switch", "--quiet", "-c", BRANCH], place)
    built = _commit(place, "trips.txt")
    if where == "here":
        git.run(["switch", "--quiet", "develop"], checkout)
    else:
        git.run(["push", "--quiet", "origin", BRANCH], other)
        git.run(["fetch", "--quiet"], checkout)

    assert main(["start", BRANCH]) == 1
    assert f"a branch is named {BRANCH} already" in capsys.readouterr().err
    assert git.branch(checkout) == "develop"

    assert main(["start", BRANCH, "--resume"]) == 0
    assert (git.branch(checkout), git.head(checkout)) == (BRANCH, built)

    _untracked(checkout)
    capsys.readouterr()
    assert main(["start", BRANCH, "--resume"]) == 0
    assert f"on {BRANCH} already" in capsys.readouterr().out
    assert (checkout / "notes.txt").exists()


@pytest.mark.parametrize("where", ["here", "origin"])
@pytest.mark.parametrize("narrow", [False, True])
def test_start_resumes_a_branch_in_a_clone_of_a_single_one(
    checkout: Path, other: Path, narrow: bool, where: str
) -> None:
    built = _published(checkout, other)
    git.run(["switch", "--quiet", "develop"], checkout)
    if where == "origin":
        git.run(["branch", "-D", BRANCH], checkout)
    if narrow:
        refspec = "+refs/heads/develop:refs/remotes/origin/develop"
        git.run(["config", "remote.origin.fetch", refspec], checkout)
        git.run(["update-ref", "-d", f"refs/remotes/origin/{BRANCH}"], checkout)

    assert main(["start", BRANCH, "--resume"]) == 0

    assert (git.branch(checkout), git.head(checkout)) == (BRANCH, built)


@pytest.mark.parametrize("where", ["here", "origin"])
@pytest.mark.parametrize("narrow", [False, True])
def test_a_branch_resumed_then_rewritten_is_still_the_pull_request_s(
    checkout: Path, other: Path, fake_gh: FakeGh, narrow: bool, where: str
) -> None:
    built = _published(checkout, other)
    git.run(["push", "--quiet", "-u", "origin", BRANCH], checkout)
    git.run(["switch", "--quiet", "develop"], checkout)
    if where == "origin":
        git.run(["branch", "-D", BRANCH], checkout)
    if narrow:
        refspec = "+refs/heads/develop:refs/remotes/origin/develop"
        git.run(["config", "remote.origin.fetch", refspec], checkout)
        git.run(["update-ref", "-d", f"refs/remotes/origin/{BRANCH}"], checkout)
    assert main(["start", BRANCH, "--resume"]) == 0
    git.run(["commit", "--quiet", "--amend", "-m", "feat: rebased"], checkout)
    git.run(["remote", "set-url", "origin", "git@github.com:o/r.git"], checkout)
    pr = {
        "number": 9,
        "url": "https://github.com/o/r/pull/9",
        "state": "OPEN",
        "isCrossRepository": False,
        "baseRefName": "develop",
        "headRefName": BRANCH,
        "headRefOid": built,
        "headRepository": {"name": "r"},
        "headRepositoryOwner": {"login": "o"},
        "body": "Closes #7",
    }
    fake_gh.on("pr", "view", returns=pr)
    host = GitHub(None)

    found = _source(host, host.change_request(9), checkout, git.head(checkout))

    assert found == BRANCH


def _pushing(checkout: Path, fake_gh: FakeGh, *, narrow: bool) -> list[str]:
    """The checkout on the issue's branch, its pull request open, in a clone of
    `develop` alone or in a full one: the refspecs it was given."""
    if narrow:
        refspec = "+refs/heads/develop:refs/remotes/origin/develop"
        git.run(["config", "remote.origin.fetch", refspec], checkout)
    git.run(["switch", "--quiet", "-c", BRANCH], checkout)
    pull = {"number": 9, "url": "u", "baseRefName": "develop", "body": "Closes #7"}
    fake_gh.on("pr", "list", returns=[pull])
    fake_gh.on("pr", "view", returns=pull)
    return _refspecs(checkout)


def _refspecs(root: Path) -> list[str]:
    return git.run(["config", "--get-all", "remote.origin.fetch"], root).splitlines()


def _on_origin(checkout: Path) -> str:
    return git.resolve(BRANCH, checkout.parent / "origin.git")


def _moved_by_someone_else(other: Path) -> str:
    git.run(["fetch", "--quiet"], other)
    git.run(["switch", "--quiet", BRANCH], other)
    theirs = _commit(other, "theirs.txt")
    git.run(["push", "--quiet", "origin", BRANCH], other)
    return theirs


@pytest.mark.parametrize("narrow", [False, True])
def test_pr_pushes_again_then_after_a_rewrite(
    checkout: Path, fake_gh: FakeGh, narrow: bool
) -> None:
    refspecs = _pushing(checkout, fake_gh, narrow=narrow)

    for name in ("one.txt", "two.txt", "three.txt"):
        made = _commit(checkout, name)
        assert main(["pr", "7"]) == 0
        assert _on_origin(checkout) == made

    git.run(["commit", "--quiet", "--amend", "-m", "feat: rewritten"], checkout)
    assert main(["pr", "7"]) == 0
    assert _on_origin(checkout) == git.head(checkout)
    assert _refspecs(checkout) == refspecs


FORCED = "+refs/heads/*:refs/heads/*"


@pytest.mark.parametrize("pushes", [None, FORCED])
@pytest.mark.parametrize("rewritten", [False, True])
@pytest.mark.parametrize(
    ("narrow", "known"),
    [(False, True), (False, False), (True, True), (True, False)],
)
def test_pr_never_pushes_over_a_commit_the_clone_lacks(
    checkout: Path,
    other: Path,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    narrow: bool,
    known: bool,
    rewritten: bool,
    pushes: str | None,
) -> None:
    if pushes:
        git.run(["config", "remote.origin.push", pushes], checkout)
    _pushing(checkout, fake_gh, narrow=narrow)
    _commit(checkout, "one.txt")
    assert main(["pr", "7"]) == 0
    theirs = _moved_by_someone_else(other)
    if not known:
        git.run(["update-ref", "-d", f"refs/remotes/origin/{BRANCH}"], checkout)
    if rewritten:
        git.run(["commit", "--quiet", "--amend", "-m", "feat: rewritten"], checkout)
    else:
        _commit(checkout, "two.txt")

    assert main(["pr", "7"]) == 1

    assert "that this one never held" in capsys.readouterr().err
    assert _on_origin(checkout) == theirs


def test_pr_never_pushes_over_a_commit_that_lands_meanwhile(
    checkout: Path,
    other: Path,
    fake_gh: FakeGh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("LC_ALL", "C")
    git.run(["config", "remote.origin.push", FORCED], checkout)
    _pushing(checkout, fake_gh, narrow=True)
    _commit(checkout, "one.txt")
    assert main(["pr", "7"]) == 0
    _moved_by_someone_else(other)
    _taking_origin_s(checkout)
    _commit(checkout, "two.txt")
    landed: list[str] = []
    run = git.run

    def meanwhile(args: Any, *rest: Any, **options: Any) -> str:
        done = run(args, *rest, **options)
        if args[0] == "ls-remote" and not landed:
            landed.append(_commit(other, "again.txt"))
            run(["push", "--quiet", "origin", BRANCH], other)
        return done

    monkeypatch.setattr(git, "run", meanwhile)

    assert main(["pr", "7"]) == 1

    assert "stale info" in capsys.readouterr().err
    assert [_on_origin(checkout)] == landed


@pytest.mark.parametrize("narrow", [False, True])
def test_pr_pushes_to_the_branch_of_the_same_name_whatever_the_clone_maps_it_to(
    checkout: Path, fake_gh: FakeGh, narrow: bool
) -> None:
    git.run(["config", "remote.origin.push", "refs/heads/*:refs/for/*"], checkout)
    _pushing(checkout, fake_gh, narrow=narrow)
    made = _commit(checkout, "one.txt")

    assert main(["pr", "7"]) == 0

    assert _on_origin(checkout) == made
    refs = ["for-each-ref", "--format=%(refname)", "refs/for"]
    assert git.run(refs, checkout.parent / "origin.git") == ""
    followed = git.run(["config", f"branch.{BRANCH}.merge"], checkout)
    assert followed.strip() == f"refs/heads/{BRANCH}"


def _taking_origin_s(checkout: Path) -> None:
    git.run(["fetch", "--quiet", "origin", BRANCH], checkout)
    git.run(["reset", "--quiet", "--hard", "FETCH_HEAD"], checkout)


@pytest.mark.parametrize("narrow", [False, True])
def test_pr_goes_on_once_someone_else_s_commit_is_taken(
    checkout: Path, other: Path, fake_gh: FakeGh, narrow: bool
) -> None:
    _pushing(checkout, fake_gh, narrow=narrow)
    _commit(checkout, "one.txt")
    assert main(["pr", "7"]) == 0
    _moved_by_someone_else(other)
    _taking_origin_s(checkout)
    made = _commit(checkout, "two.txt")

    assert main(["pr", "7"]) == 0
    assert _on_origin(checkout) == made

    git.run(["commit", "--quiet", "--amend", "-m", "feat: rewritten"], checkout)
    assert main(["pr", "7"]) == 0
    assert _on_origin(checkout) == git.head(checkout)


def _fetched(checkout: Path) -> None:
    refspec = f"+refs/heads/{BRANCH}:refs/remotes/origin/{BRANCH}"
    git.run(["fetch", "--quiet", "origin", refspec], checkout)


def _go_on(root: Path, err: str) -> None:
    """Runs each command a refusal gives, in their order."""
    ways = re.findall(r"`git ([^`]+)`", err)
    assert ways, err
    for way in ways:
        git.run(shlex.split(way), root)


@pytest.fixture(params=["checkout", "worktree", "mapped", "narrow"])
def pushed(
    request: pytest.FixtureRequest,
    checkout: Path,
    fake_gh: FakeGh,
    monkeypatch: pytest.MonkeyPatch,
) -> Path:
    """Where the issue's branch is, pushed once: the main checkout or a worktree, of a
    clone that keeps origin's branches where git does by default, elsewhere, or not."""
    if request.param == "mapped":
        refspec = "+refs/heads/*:refs/remotes/up/*"
        git.run(["config", "remote.origin.fetch", refspec], checkout)
    _pushing(checkout, fake_gh, narrow=request.param == "narrow")
    root = checkout
    if request.param == "worktree":
        git.run(["switch", "--quiet", "develop"], checkout)
        root = checkout / ".claude/worktrees/trips"
        git.run(["worktree", "add", "--quiet", str(root), BRANCH], checkout)
        monkeypatch.chdir(root)
    _commit(root, "one.txt")
    assert main(["pr", "7"]) == 0
    return root


def _rewrite(root: Path, how: str) -> None:
    if how == "amended":
        git.run(["commit", "--quiet", "--amend", "-m", "feat: rewritten"], root)
    elif how == "recreated":
        git.run(["switch", "--quiet", "--detach", "origin/develop"], root)
        git.run(["branch", "--quiet", "-D", BRANCH], root)
        git.run(["switch", "--quiet", "--no-track", "-c", BRANCH], root)
        _commit(root, "again.txt")
    else:
        git.run(["switch", "--quiet", "--detach", "origin/develop"], root)
        base = _commit(root, "base.txt")
        git.run(["switch", "--quiet", BRANCH], root)
        git.run(["rebase", "--quiet", base], root)


@pytest.mark.parametrize("how", ["amended", "rebased", "recreated"])
def test_pr_never_drops_a_commit_fetched_but_never_held(
    pushed: Path, other: Path, capsys: pytest.CaptureFixture[str], how: str
) -> None:
    origin = other.parent / "origin.git"
    theirs = _moved_by_someone_else(other)
    _fetched(pushed)
    _rewrite(pushed, how)
    here = git.head(pushed)
    capsys.readouterr()

    assert main(["pr", "7"]) == 1

    err = capsys.readouterr().err
    assert f"{BRANCH} has commits on origin that this one never held" in err
    assert "feat: theirs.txt\n" in err
    assert ("feat: one.txt\n" in err) is (how == "recreated")
    assert here in err
    assert git.resolve(BRANCH, origin) == theirs

    _go_on(pushed, err)
    _commit(pushed, "two.txt")
    _rewrite(pushed, "rebased")
    assert main(["pr", "7"]) == 0
    assert git.resolve(BRANCH, origin) == git.head(pushed)
    assert (pushed / "theirs.txt").exists()


@pytest.mark.parametrize("how", ["amended", "rebased"])
def test_pr_pushes_over_all_that_the_branch_held(
    pushed: Path, other: Path, how: str
) -> None:
    _moved_by_someone_else(other)
    _fetched(pushed)
    git.run(["merge", "--quiet", "--ff-only", _on_origin(other)], pushed)
    _commit(pushed, "two.txt")
    _rewrite(pushed, how)

    assert main(["pr", "7"]) == 0

    assert _on_origin(other) == git.head(pushed)


def test_pr_pushes_over_the_commit_the_branch_was_created_from(
    pushed: Path, other: Path
) -> None:
    git.run(["switch", "--quiet", "--detach"], pushed)
    git.run(["branch", "--quiet", "-D", BRANCH], pushed)
    git.run(["switch", "--quiet", "--no-track", "-c", BRANCH, "HEAD"], pushed)
    _rewrite(pushed, "amended")

    assert main(["pr", "7"]) == 0

    assert _on_origin(other) == git.head(pushed)


@pytest.mark.parametrize("kept", ["none", "expired"])
@pytest.mark.parametrize("moved", [False, True])
def test_pr_without_a_reflog_drops_nothing_and_says_how_to_go_on(
    pushed: Path,
    other: Path,
    capsys: pytest.CaptureFixture[str],
    kept: str,
    moved: bool,
) -> None:
    def forget() -> None:
        if kept == "none":
            (git.common(pushed) / "logs/refs/heads" / BRANCH).unlink(missing_ok=True)
        else:
            now = ["--expire=now", "--expire-unreachable=now"]
            git.run(["reflog", "expire", *now, f"refs/heads/{BRANCH}"], pushed)

    git.run(["config", "core.logAllRefUpdates", "false"], pushed)
    forget()
    _commit(pushed, "two.txt")
    assert main(["pr", "7"]) == 0
    if moved:
        _moved_by_someone_else(other)
        _fetched(pushed)
    _rewrite(pushed, "amended")
    forget()
    before = _on_origin(other)
    capsys.readouterr()

    assert main(["pr", "7"]) == 1

    err = capsys.readouterr().err
    assert f"git keeps no reflog of {BRANCH}" in err
    assert _on_origin(other) == before
    _go_on(pushed, err)
    _rewrite(pushed, "amended")
    assert main(["pr", "7"]) == 0
    assert _on_origin(other) == git.head(pushed)
    assert (pushed / "theirs.txt").exists() is moved


def test_pr_is_leased_to_the_commit_that_was_checked(
    checkout: Path,
    other: Path,
    fake_gh: FakeGh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("LC_ALL", "C")
    _pushing(checkout, fake_gh, narrow=False)
    _commit(checkout, "one.txt")
    assert main(["pr", "7"]) == 0
    _rewrite(checkout, "amended")
    landed: list[str] = []
    run = git.run

    def meanwhile(args: Any, *rest: Any, **options: Any) -> str:
        if args[0] == "push" and not landed:
            landed.append("")
            landed[0] = _moved_by_someone_else(other)
            _fetched(checkout)
        return run(args, *rest, **options)

    monkeypatch.setattr(git, "run", meanwhile)

    assert main(["pr", "7"]) == 1

    assert "stale info" in capsys.readouterr().err
    assert [_on_origin(checkout)] == landed


@pytest.mark.parametrize("narrow", [False, True])
def test_pr_never_puts_back_a_commit_someone_else_removed(
    checkout: Path,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    narrow: bool,
) -> None:
    _pushing(checkout, fake_gh, narrow=narrow)
    kept = _commit(checkout, "one.txt")
    assert main(["pr", "7"]) == 0
    _commit(checkout, "secret.txt")
    assert main(["pr", "7"]) == 0
    bare = checkout.parent / "origin.git"
    git.run(["update-ref", f"refs/heads/{BRANCH}", kept], bare)
    _commit(checkout, "two.txt")

    for rewrite in ([], ["commit", "--quiet", "--amend", "-m", "feat: rewritten"]):
        if rewrite:
            git.run(rewrite, checkout)
        assert main(["pr", "7"]) == 1
        assert "no longer has on origin commits it had" in capsys.readouterr().err
        assert _on_origin(checkout) == kept

    git.run(["reset", "--quiet", "--hard", kept], checkout)
    made = _commit(checkout, "two.txt")
    assert main(["pr", "7"]) == 1
    way = re.search(r"`git (update-ref [^`]+)`", capsys.readouterr().err)
    assert way
    git.run(way[1].split(), checkout)
    assert main(["pr", "7"]) == 0
    assert _on_origin(checkout) == made


@pytest.mark.parametrize("own", ["nothing", "new", "amended", "rebased"])
def test_pr_goes_on_from_a_branch_someone_else_rewrote_without_what_they_removed(
    pushed: Path, other: Path, capsys: pytest.CaptureFixture[str], own: str
) -> None:
    kept = git.head(pushed)
    _commit(pushed, "secret.txt")
    assert main(["pr", "7"]) == 0
    git.run(["fetch", "--quiet"], other)
    git.run(["switch", "--quiet", "--detach", f"{kept}~1"], other)
    _commit(other, "base.txt")
    git.run(["cherry-pick", kept], other)
    theirs = _commit(other, "theirs.txt")
    git.run(["push", "--quiet", "--force", "origin", f"HEAD:{BRANCH}"], other)
    if own in ("amended", "rebased"):
        _rewrite(pushed, own)
    if own != "nothing":
        _commit(pushed, "mine.txt")
    here = git.head(pushed)
    capsys.readouterr()

    assert main(["pr", "7"]) == 1

    err = capsys.readouterr().err
    assert "that this one never held" in err
    assert _on_origin(other) == theirs
    gone, _, left = err.partition("rebased or amended here:\n")[2].partition(
        "origin is left"
    )
    assert "feat: secret.txt\n" in gone
    assert "only its commits never pushed" in left
    assert here in left
    _go_on(pushed, err)
    if own != "nothing":
        git.run(["cherry-pick", here], pushed)
    assert main(["pr", "7"]) == 0
    assert _on_origin(other) == git.head(pushed)
    assert git.is_ancestor(theirs, pushed)
    assert not (pushed / "secret.txt").exists()
    assert (pushed / "mine.txt").exists() is (own != "nothing")


def test_pr_drops_from_origin_what_was_dropped_here(pushed: Path, other: Path) -> None:
    kept = git.head(pushed)
    _commit(pushed, "dropped.txt")
    assert main(["pr", "7"]) == 0
    git.run(["reset", "--quiet", "--hard", kept], pushed)

    assert main(["pr", "7"]) == 0

    assert _on_origin(other) == kept


@pytest.mark.parametrize("known", [False, True])
def test_pr_pushes_over_what_was_taken_without_its_ref(
    checkout: Path, other: Path, fake_gh: FakeGh, known: bool
) -> None:
    _pushing(checkout, fake_gh, narrow=True)
    _commit(checkout, "one.txt")
    assert main(["pr", "7"]) == 0
    _moved_by_someone_else(other)
    if not known:
        ref = f"refs/remotes/origin/{BRANCH}"
        git.run(["update-ref", "-d", ref], checkout)
    _taking_origin_s(checkout)
    git.run(["commit", "--quiet", "--amend", "-m", "feat: rewritten"], checkout)

    assert main(["pr", "7"]) == 0

    assert _on_origin(checkout) == git.head(checkout)


@pytest.mark.parametrize("narrow", [False, True])
def test_pr_refused_for_a_branch_deleted_on_origin_says_how_to_go_on(
    checkout: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str], narrow: bool
) -> None:
    _pushing(checkout, fake_gh, narrow=narrow)
    _commit(checkout, "one.txt")
    assert main(["pr", "7"]) == 0
    ref = f"refs/heads/{BRANCH}"
    git.run(["update-ref", "-d", ref], checkout.parent / "origin.git")
    _commit(checkout, "two.txt")
    capsys.readouterr()

    assert main(["pr", "7"]) == 1

    way = f"update-ref -d refs/remotes/origin/{BRANCH}"
    assert f"`git {way}`" in capsys.readouterr().err
    git.run(way.split(), checkout)
    assert main(["pr", "7"]) == 0
    assert _on_origin(checkout) == git.head(checkout)


def test_pr_pushes_nothing_when_origin_cannot_be_reached(
    checkout: Path, fake_gh: FakeGh, monkeypatch: pytest.MonkeyPatch
) -> None:
    _pushing(checkout, fake_gh, narrow=True)
    _commit(checkout, "one.txt")
    assert main(["pr", "7"]) == 0
    (checkout.parent / "origin.git").rename(checkout.parent / "gone.git")
    pushes = []
    run = git.run

    def recorded(args: Any, *rest: Any, **options: Any) -> str:
        pushes.extend(["push"] if "push" in args else [])
        return run(args, *rest, **options)

    monkeypatch.setattr(git, "run", recorded)

    assert main(["pr", "7"]) == 1
    assert not pushes


@pytest.mark.parametrize(
    "refspec",
    ["+refs/heads/develop:refs/remotes/origin/develop", f"refs/heads/{BRANCH}", None],
)
def test_pr_updates_a_branch_the_clone_has_no_ref_for(
    checkout: Path, fake_gh: FakeGh, refspec: str | None
) -> None:
    _pushing(checkout, fake_gh, narrow=False)
    git.run(["config", "--unset-all", "remote.origin.fetch"], checkout)
    if refspec:
        git.run(["config", "remote.origin.fetch", refspec], checkout)
    _commit(checkout, "one.txt")
    git.run(["push", "--quiet", "origin", BRANCH], checkout)
    assert _tip(f"refs/remotes/origin/{BRANCH}", checkout) is None

    for name in ("two.txt", "three.txt"):
        made = _commit(checkout, name)
        assert main(["pr", "7"]) == 0
        assert _on_origin(checkout) == made


def test_pr_reads_the_lease_where_the_clone_keeps_origin_s_branches(
    checkout: Path, fake_gh: FakeGh
) -> None:
    refspec = "+refs/heads/*:refs/remotes/up/*"
    git.run(["config", "remote.origin.fetch", refspec], checkout)
    _pushing(checkout, fake_gh, narrow=False)
    made = _commit(checkout, "one.txt")
    assert main(["pr", "7"]) == 0
    assert _tip(f"refs/remotes/up/{BRANCH}", checkout) == made
    git.run(["commit", "--quiet", "--amend", "-m", "feat: rewritten"], checkout)

    assert main(["pr", "7"]) == 0

    assert _on_origin(checkout) == git.head(checkout)
    assert _tip(f"refs/remotes/origin/{BRANCH}", checkout) is None


def test_start_resumes_no_branch_that_is_nowhere(
    checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["start", BRANCH, "--resume"]) == 1

    assert f"no branch is named {BRANCH}, here or on origin" in capsys.readouterr().err
    assert git.branch(checkout) == "develop"


def _failing_hook(root: Path) -> None:
    """A post-checkout hook git runs once the branch is switched, then fails with."""
    hook = root / ".git" / "hooks" / "post-checkout"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)


@pytest.mark.parametrize("where", ["nowhere", "here", "origin"])
def test_start_says_where_the_checkout_is_although_a_hook_fails_after_the_switch(
    checkout: Path, other: Path, capsys: pytest.CaptureFixture[str], where: str
) -> None:
    if where == "here":
        git.run(["branch", BRANCH], checkout)
    if where == "origin":
        git.run(["push", "--quiet", "origin", f"develop:{BRANCH}"], other)
    _failing_hook(checkout)

    assert main(["start", BRANCH, *([] if where == "nowhere" else ["--resume"])]) == 0

    assert git.branch(checkout) == BRANCH
    assert f"on {BRANCH}" in capsys.readouterr().out


def _published(checkout: Path, other: Path) -> str:
    """The branch here and on origin, both on the commit given back."""
    git.run(["switch", "--quiet", "-c", BRANCH], checkout)
    built = _commit(checkout, "trips.txt")
    git.run(["push", "--quiet", "origin", BRANCH], checkout)
    git.run(["fetch", "--quiet"], other)
    git.run(["switch", "--quiet", BRANCH], other)
    return built


@pytest.mark.parametrize("on_it", [False, True])
@pytest.mark.parametrize("moved", ["neither", "here", "origin", "both"])
def test_start_resumes_a_branch_with_all_that_origin_has(
    checkout: Path,
    other: Path,
    capsys: pytest.CaptureFixture[str],
    moved: str,
    on_it: bool,
) -> None:
    here = theirs = _published(checkout, other)
    if moved in ("here", "both"):
        here = _commit(checkout, "here.txt")
    if moved in ("origin", "both"):
        theirs = _commit(other, "theirs.txt")
        git.run(["push", "--quiet", "origin", BRANCH], other)
    if not on_it:
        git.run(["switch", "--quiet", "develop"], checkout)
    before = _state(checkout)

    done = main(["start", BRANCH, "--resume"])

    if moved == "both":
        assert done == 1
        assert f"{BRANCH} and origin's have diverged" in capsys.readouterr().err
        assert _state(checkout) == before
        return
    assert done == 0
    assert git.branch(checkout) == BRANCH
    assert git.head(checkout) == (theirs if moved == "origin" else here)


def test_start_brings_in_origin_s_commits_beside_changes_pending_or_not_at_all(
    checkout: Path, other: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    built = _published(checkout, other)
    _commit(other, "trips.txt", "theirs\n")
    git.run(["push", "--quiet", "origin", BRANCH], other)
    (checkout / "trips.txt").write_text("mine\n", encoding="utf-8")

    assert main(["start", BRANCH, "--resume"]) == 1

    assert "trips.txt" in capsys.readouterr().err
    assert (checkout / "trips.txt").read_text(encoding="utf-8") == "mine\n"
    assert git.head(checkout) == built

    (checkout / "trips.txt").write_text("x\n", encoding="utf-8")
    _untracked(checkout)
    assert main(["start", BRANCH, "--resume"]) == 0
    assert git.head(checkout) == git.head(other)
    assert (checkout / "notes.txt").exists()


@pytest.fixture
def merging(
    checkout: Path,
    other: Path,
    fake_gh: FakeGh,
    monkeypatch: pytest.MonkeyPatch,
) -> Path:
    """The checkout on the issue's branch, its pull request ready: the host squashes it
    into develop when asked to merge."""
    monkeypatch.setattr("time.sleep", lambda _: None)
    assert main(["start", BRANCH]) == 0
    head = _commit(checkout, "trips.txt")
    git.run(["push", "--quiet", "origin", BRANCH], checkout)
    behind(fake_gh, 0)
    pr: dict[str, Any] = {
        "number": 9,
        "url": "https://github.com/o/r/pull/9",
        "state": "OPEN",
        "isDraft": False,
        "isCrossRepository": False,
        "baseRefName": "develop",
        "headRefName": BRANCH,
        "headRefOid": head,
        "body": "Closes #7",
        "comments": [clean_review()],
    }
    fake_gh.on("pr", "list", returns=[pr])
    fake_gh.on("pr", "view", returns=pr)
    fake_gh.on("issue", "view", returns={"body": ACCEPTED, "state": "OPEN"})
    asked = fake_gh.run

    def run(args: Any, repo: Any = None, accept: Any = ()) -> str:
        if list(args[:2]) == ["pr", "merge"]:
            git.run(["fetch", "--quiet"], other)
            git.run(["merge", "--quiet", "--squash", head], other)
            git.run(["commit", "--quiet", "-m", "feat: trips (#9)"], other)
            git.run(["push", "--quiet"], other)
            fake_gh.on("pr", "view", returns={**pr, "state": "MERGED"})
            fake_gh.on("issue", "view", returns={"state": "CLOSED", "body": ""})
            return ""
        return asked(args, repo, accept)

    monkeypatch.setattr(pacenotes.gh, "run", run)
    return checkout


MERGE = ["merge", "7", "--pr", "9", "--method", "squash"]


def _merged_by(fake_gh: FakeGh, monkeypatch: pytest.MonkeyPatch, who: str) -> None:
    """Who deletes the merged branch on origin: the host itself, or the command."""
    settings = {**REPO, "delete_branch_on_merge": who == "the host"}
    fake_gh.on("api", returns=settings)
    monkeypatch.setattr(GitHub, "merged_to", lambda *_: True)


def _kept_for_the_branch(root: Path, *, narrow: bool) -> str:
    """The ref the clone keeps for the branch, as `pacenotes pr` writes it."""
    ref = f"refs/remotes/origin/{BRANCH}"
    if narrow:
        refspec = "+refs/heads/develop:refs/remotes/origin/develop"
        git.run(["config", "remote.origin.fetch", refspec], root)
    git.push(BRANCH, integration.may_go_over(BRANCH, root), root)
    assert _tip(ref, root) == git.head(root)
    return ref


@pytest.mark.parametrize("who", ["the host", "the command"])
def test_merge_leaves_no_ref_of_the_branch_in_a_single_branch_clone(
    merging: Path,
    other: Path,
    fake_gh: FakeGh,
    monkeypatch: pytest.MonkeyPatch,
    who: str,
) -> None:
    ref = _kept_for_the_branch(merging, narrow=True)
    _merged_by(fake_gh, monkeypatch, who)

    assert main(MERGE) == 0

    assert _tip(ref, merging) is None
    if who == "the host":
        git.run(["push", "--quiet", "origin", "--delete", BRANCH], other)
    assert main(["start", BRANCH]) == 0
    _commit(merging, "again.txt")
    git.push(BRANCH, integration.may_go_over(BRANCH, merging), merging)


def test_merge_leaves_the_ref_a_full_clone_prunes_to_git(
    merging: Path, fake_gh: FakeGh, monkeypatch: pytest.MonkeyPatch
) -> None:
    ref = _kept_for_the_branch(merging, narrow=False)
    built = _tip(ref, merging)
    _merged_by(fake_gh, monkeypatch, "the host")

    assert main(MERGE) == 0

    assert _tip(ref, merging) == built


def test_merge_keeps_the_ref_of_a_branch_left_on_origin(
    merging: Path, fake_gh: FakeGh, monkeypatch: pytest.MonkeyPatch
) -> None:
    ref = _kept_for_the_branch(merging, narrow=True)
    built = _tip(ref, merging)
    _merged_by(fake_gh, monkeypatch, "the command")
    monkeypatch.setattr(GitHub, "merged_to", lambda *_: False)

    assert main(MERGE) == 0

    assert _tip(ref, merging) == built


def test_a_merge_takes_the_checkout_back_to_the_up_to_date_default_branch(
    merging: Path, other: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(MERGE) == 0

    assert git.branch(merging) == "develop"
    assert git.head(merging) == git.head(other)
    assert (merging / "trips.txt").exists()
    assert _tip(f"refs/heads/{BRANCH}", merging) is None
    out = capsys.readouterr().out
    assert f"{merging}: back on develop" in out
    assert f"{merging}: develop pulled" in out
    assert f"{BRANCH} deleted here" in out


@pytest.mark.parametrize("holding", [_tracked, _staged, _untracked])
def test_a_merge_leaves_a_checkout_with_changes_pending_and_says_what_to_run(
    merging: Path,
    capsys: pytest.CaptureFixture[str],
    holding: Callable[[Path], None],
) -> None:
    holding(merging)
    before = _state(merging)

    assert main(MERGE) == 0

    assert _state(merging) == before
    out = capsys.readouterr().out
    assert f"{merging}: left on {BRANCH}, changes are pending" in out
    assert (
        "`git switch develop`, then `git pull --ff-only`, then `git branch -D "
        f"{BRANCH}` once nothing on it is left to keep"
    ) in out


def test_a_merge_keeps_a_branch_with_a_commit_it_did_not_merge(
    merging: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    unmerged = _commit(merging, "more.txt")

    assert main(MERGE) == 0

    assert git.branch(merging) == "develop"
    assert _tip(f"refs/heads/{BRANCH}", merging) == unmerged
    out = capsys.readouterr().out
    assert f"{BRANCH} kept here: its last commit is not the one merged" in out
    assert f"`git branch -D {BRANCH}`" in out


def test_a_merge_leaves_a_default_branch_that_cannot_be_fast_forwarded(
    merging: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    git.run(["switch", "--quiet", "develop"], merging)
    mine = _commit(merging, "mine.txt")
    git.run(["switch", "--quiet", BRANCH], merging)

    assert main(MERGE) == 0

    assert (git.branch(merging), git.head(merging)) == ("develop", mine)
    out = capsys.readouterr().out
    assert f"{merging}: back on develop" in out
    assert f"{merging}: not pulled (" in out


@pytest.mark.parametrize("from_worktree", [False, True])
@pytest.mark.parametrize("tracked", [False, True])
def test_the_pull_after_a_merge_never_writes_over_an_ignored_file(
    merging: Path,
    other: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tracked: bool,
    from_worktree: bool,
) -> None:
    git.exclude_file(merging).write_text(".env\n", encoding="utf-8")
    if from_worktree:
        git.run(["switch", "--quiet", "develop"], merging)
        tree = tmp_path / "tree"
        git.run(["worktree", "add", "--quiet", str(tree), BRANCH], merging)
        monkeypatch.chdir(tree)
    (merging / ".env").write_text("mine\n", encoding="utf-8")
    behind_origin = _tip("refs/heads/develop", merging)
    _commit(other, ".env" if tracked else "later.txt", "theirs\n")
    git.run(["push", "--quiet"], other)

    assert main(MERGE) == 0

    assert (merging / ".env").read_text(encoding="utf-8") == "mine\n"
    assert git.branch(merging) == "develop"
    out = capsys.readouterr().out
    if tracked:
        assert git.head(merging) == behind_origin
        assert f"{merging}: not pulled (" in out
        assert ".env" in out
    else:
        assert git.head(merging) == git.head(other)
        assert f"{merging}: develop pulled" in out


@pytest.mark.parametrize("following", ["origin's", "nothing", "one gone"])
@pytest.mark.parametrize("moved", [False, True])
def test_a_merge_says_pulled_only_of_a_branch_that_follows_one(
    merging: Path,
    other: Path,
    capsys: pytest.CaptureFixture[str],
    moved: bool,
    following: str,
) -> None:
    if moved:
        _commit(other, "later.txt")
        git.run(["push", "--quiet"], other)
    if following == "nothing":
        git.run(["branch", "--unset-upstream", "develop"], merging)
    if following == "one gone":
        git.run(["config", "branch.develop.merge", "refs/heads/gone"], merging)
    before = _tip("refs/heads/develop", merging)

    assert main(MERGE) == 0

    assert git.branch(merging) == "develop"
    out = capsys.readouterr().out
    if following == "origin's":
        assert git.head(merging) == git.head(other)
        assert f"{merging}: develop pulled" in out
    else:
        assert git.head(merging) == before
        assert "develop pulled" not in out
        assert f"{merging}: not pulled (develop follows no branch origin has)" in out


def test_a_merge_pulls_a_branch_a_narrow_clone_does_not_fetch_by_itself(
    merging: Path, other: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    narrow = "+refs/heads/main:refs/remotes/origin/main"
    git.run(["push", "--quiet", "origin", "develop:main"], other)
    git.run(["config", "remote.origin.fetch", narrow], merging)

    assert main(MERGE) == 0

    assert git.head(merging) == git.head(other)
    assert f"{merging}: develop pulled" in capsys.readouterr().out


def test_a_merge_leaves_the_checkout_when_the_default_branch_is_elsewhere(
    merging: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tree = str(tmp_path / "tree")
    git.run(["worktree", "add", "--quiet", tree, "develop"], merging)
    before = _state(merging)

    assert main(MERGE) == 0

    assert _state(merging) == before
    out = capsys.readouterr().out
    assert f"{merging}: left on {BRANCH} (" in out
    assert f"`git branch -D {BRANCH}` once nothing on it is left to keep" in out


def test_a_merge_run_again_keeps_the_branch_it_cannot_tell_merged(
    merging: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _untracked(merging)
    assert main(MERGE) == 0
    (merging / "notes.txt").unlink()
    capsys.readouterr()

    assert main(MERGE) == 0

    assert git.branch(merging) == "develop"
    assert _tip(f"refs/heads/{BRANCH}", merging) is not None
    assert "kept here: the commit merged is unknown" in capsys.readouterr().out


def test_a_merge_goes_back_although_a_hook_fails_after_the_switch(
    merging: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _failing_hook(merging)

    assert main(MERGE) == 0

    assert git.branch(merging) == "develop"
    assert f"{BRANCH} deleted here" in capsys.readouterr().out


@pytest.mark.parametrize("main_on", ["develop", "feat-8-other"])
def test_a_merge_from_a_worktree_leaves_it_on_its_branch(
    merging: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    main_on: str,
) -> None:
    git.run(["switch", "--quiet", "-C", main_on, "origin/develop"], merging)
    tree = tmp_path / "tree"
    git.run(["worktree", "add", "--quiet", str(tree), BRANCH], merging)
    monkeypatch.chdir(tree)

    assert main(MERGE) == 0

    assert git.branch(tree) == BRANCH
    assert _tip(f"refs/heads/{BRANCH}", merging) == git.head(tree)
    assert git.branch(merging) == main_on
    out = capsys.readouterr().out
    assert (f"{merging}: develop pulled" in out) == (main_on == "develop")
    assert "back on" not in out


def test_a_merge_from_a_worktree_that_cannot_tell_the_main_checkout_says_what_it_left(
    merging: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    git.run(["switch", "--quiet", "-C", "develop", "origin/develop"], merging)
    before = git.head(merging)
    apart = tmp_path / "apart.git"
    git.run(["init", "--quiet", f"--separate-git-dir={apart}"], merging)
    tree = tmp_path / "tree"
    git.run(["worktree", "add", "--quiet", str(tree), BRANCH], merging)
    followed = "+refs/heads/develop:refs/remotes/origin/develop"
    git.run(["config", "remote.origin.fetch", followed], merging)
    assert main(["prototype", "7"]) == 0
    monkeypatch.chdir(tree)
    capsys.readouterr()

    assert main(MERGE) == 0

    out = capsys.readouterr().out
    assert "PR #9 merged (squash)" in out
    assert "#7 closed" in out
    assert "prototype of #7: not looked for nor removed" in out
    assert "develop: not pulled in the main checkout" in out
    assert _tip(f"refs/remotes/origin/{BRANCH}", tree) is None
    assert (merging / ".pacenotes" / "prototype" / "7").is_dir()
    assert git.head(merging) == before
    assert not (apart / ".pacenotes").exists()


@pytest.mark.real_host
def test_an_issue_in_files_is_built_and_merged_in_the_checkout_with_no_remote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=False)
    _commit(root, "code.txt")
    git.run(["add", "--all"], root)
    git.run(["commit", "--quiet", "-m", "chore: set up"], root)
    acceptance = tmp_path / "acceptance.md"
    acceptance.write_text("When x, then y.\n", encoding="utf-8")
    assert main(["new", "feature", "--title", "Trips", "--size", "S"]) == 0
    assert main(["section", "1", "--fill", f"acceptance={acceptance}"]) == 0
    assert main(["check", "1", "--all", "--ready"]) == 0
    assert main(["start", "feat-1-trips"]) == 0
    _commit(root, "trips.txt")
    assert main(["pr", "1"]) == 0
    _reviewed_and_accepted(root, tmp_path, capsys)

    assert main(["merge", "1", "--method", "squash"]) == 0

    assert git.branch(root) == "main"
    assert (root / "trips.txt").exists()
    assert _tip("refs/heads/feat-1-trips", root) is None
    assert files.Files(root / store.PLACE).issue(1).state == "closed"
    assert f"{root}: back on main" in capsys.readouterr().out


def _another_worktree(root: Path) -> Path:
    tree = root / ".claude" / "worktrees" / "feat-8"
    git.run(["worktree", "add", "--quiet", "-b", "feat-8", str(tree)], root)
    (tree / "notes.txt").write_text("another issue's\n", encoding="utf-8")
    return tree


def _beside_it(root: Path) -> None:
    (root / ".claude" / "worktrees" / "notes.txt").write_text("x", encoding="utf-8")


def _its_folder_alone(root: Path) -> None:
    """A repository of its own, which git no longer has as a worktree."""
    folder = root / ".claude" / "clone"
    git.run(["init", "--quiet", str(folder)], root)
    (folder / "notes.txt").write_text("x", encoding="utf-8")


@pytest.mark.parametrize("holding", [None, _untracked, _beside_it, _its_folder_alone])
def test_another_issue_s_worktree_in_the_checkout_is_no_change_pending(
    checkout: Path, holding: Callable[[Path], None] | None
) -> None:
    tree = _another_worktree(checkout)
    if holding:
        holding(checkout)

    assert main(["start", BRANCH]) == (1 if holding else 0)

    assert git.branch(checkout) == ("develop" if holding else BRANCH)
    assert (tree / "notes.txt").exists()


def test_a_merge_goes_back_beside_another_issue_s_worktree(merging: Path) -> None:
    tree = _another_worktree(merging)

    assert main(MERGE) == 0

    assert git.branch(merging) == "develop"
    assert (git.branch(tree), (tree / "notes.txt").exists()) == ("feat-8", True)


@pytest.mark.real_host
@pytest.mark.parametrize("resume", [False, True])
@pytest.mark.parametrize("on", ["main", "feat-8-other"])
@pytest.mark.parametrize("told", ["by nothing", "by base_branch", "by origin"])
def test_start_takes_the_default_branch_only_from_what_tells_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    told: str,
    on: str,
    resume: bool,
) -> None:
    root = _code(tmp_path / "repo", monkeypatch, origin=told == "by origin")
    if told != "by base_branch":
        file = root / config.REPO_FILE
        text = file.read_text(encoding="utf-8")
        file.write_text(text.replace("base_branch: main\n", ""), encoding="utf-8")
        assert "base_branch" not in file.read_text(encoding="utf-8")
    git.run(["add", "--all"], root)
    git.run(["commit", "--quiet", "--allow-empty", "-m", "chore: set up"], root)
    if resume:
        git.run(["branch", BRANCH], root)
    if on != "main":
        git.run(["switch", "--quiet", "-c", on], root)
    config._loaded.clear()
    before = _state(root)
    capsys.readouterr()

    done = main(["start", BRANCH, *(["--resume"] if resume else [])])

    if told != "by nothing" and on == "main":
        assert (done, git.branch(root)) == (0, BRANCH)
        return
    assert done == 1
    assert _state(root) == before
    said = "set `base_branch`" if told == "by nothing" else f"is on {on}, not on main"
    assert said in capsys.readouterr().err


def test_config_gives_a_worktree_unless_a_file_says_otherwise(
    checkout: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def said() -> Any:
        config._loaded.clear()
        capsys.readouterr()
        assert main(["config", "implement.worktree", "--json"]) == 0
        return json.loads(capsys.readouterr().out)["implement.worktree"]

    default = said()
    personal = tmp_path / "home" / ".pacenotes" / "config.yaml"
    personal.parent.mkdir(parents=True)
    personal.write_text("implement: {worktree: false}\n", encoding="utf-8")

    assert default == {"value": True, "source": "default"}
    assert said() == {"value": False, "source": "~/.pacenotes/config.yaml"}
