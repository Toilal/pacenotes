"""An issue's branch in the checkout itself, for work done without a worktree: never
from a checkout that holds something else."""

from __future__ import annotations

import argparse
from pathlib import Path

from pacenotes import contribution, git
from pacenotes.config import REPO_FILE
from pacenotes.host import Host


def _exists(ref: str, cwd: Path) -> bool:
    try:
        git.resolve(ref, cwd)
    except git.GitError:
        return False
    return True


def _free(here: Path, on: str, default: str) -> None:
    """Refuses a checkout that holds something else than the default branch, or, in
    contribution mode, the integration branch, where the fork is used from."""
    mode = contribution.at(here)
    if on != default and not (mode and on == mode.integration):
        raise git.GitError(f"{here} is on {on}, not on {default}: left as it is")
    if git.holds_changes(here):
        raise git.GitError(f"{here} has changes pending: left as it is")


def _resume(name: str, here: Path, on: str, default: str) -> str:
    """Goes on with the branch, holding all that origin's has: a push from an older
    one would drop the commits it lacks."""
    if on != name:
        _free(here, on, default)
    if git.has_remote(here):
        git.fetch("+refs/heads/*:refs/remotes/origin/*", here)
    own, theirs = f"refs/heads/{name}", f"refs/remotes/origin/{name}"
    published = _exists(theirs, here)
    if not _exists(own, here):
        if not published:
            raise git.GitError(f"no branch is named {name}, here or on origin")
        git.switch(name, here, "--no-track", "-c", name, theirs)
        # `--track` refuses a branch a single-branch clone does not fetch by itself.
        git.run(["config", f"branch.{name}.remote", "origin"], here)
        git.run(["config", f"branch.{name}.merge", own], here)
        return f"on {name}"
    if published and not git.holds(own, theirs, here):
        if not git.holds(theirs, own, here):
            raise git.GitError(
                f"{name} and origin's have diverged: left as it is, settle them first"
            )
        if on == name:
            git.run(["merge", "--ff-only", "--no-overwrite-ignore", theirs], here)
        else:
            git.run(["fetch", "--quiet", ".", f"{theirs}:{own}"], here)
    if on == name:
        return f"on {name} already"
    git.switch(name, here, name)
    return f"on {name}"


def _create(name: str, here: Path, on: str, default: str) -> str:
    _free(here, on, default)
    if any(_exists(f"refs/{at}/{name}", here) for at in ("heads", "remotes/origin")):
        raise git.GitError(
            f"a branch is named {name} already: --resume goes on with it"
        )
    start = git.upstream(default, here)
    git.switch(name, here, "--no-track", "-c", name, start)
    return f"on {name}, created from the up-to-date {default}"


def run(args: argparse.Namespace, host: Host) -> int:
    if git.linked(Path.cwd()):
        raise git.GitError("this is a worktree, not the main checkout: left as it is")
    here = git.top(Path.cwd())
    settings = host.settings()
    if settings.guessed:
        raise git.GitError(
            f"nothing tells the default branch but the one {here} is on: set "
            f"`base_branch` in its {REPO_FILE.as_posix()}; left as it is"
        )
    put = _resume if args.resume else _create
    done = put(args.name, here, git.branch(here), settings.default_branch)
    print(f"{here}: {done}")
    return 0
