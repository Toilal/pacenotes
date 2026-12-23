"""An issue's branch in the checkout itself, for work done without a worktree: never
from a checkout that holds something else."""

from __future__ import annotations

import argparse
from pathlib import Path

from pacenotes import git
from pacenotes.host import Host


def _exists(ref: str, cwd: Path) -> bool:
    try:
        git.resolve(ref, cwd)
    except git.GitError:
        return False
    return True


def run(args: argparse.Namespace, host: Host) -> int:
    name = args.name
    if git.linked(Path.cwd()):
        raise git.GitError("this is a worktree, not the main checkout: left as it is")
    here = git.top(Path.cwd())
    on = git.branch(here)
    if args.resume and on == name:
        print(f"{here}: on {name} already")
        return 0
    default = host.settings().default_branch
    if on != default:
        raise git.GitError(f"{here} is on {on}, not on {default}: left as it is")
    if git.changed(here):
        raise git.GitError(f"{here} has changes pending: left as it is")
    local = _exists(f"refs/heads/{name}", here)
    published = _exists(f"refs/remotes/origin/{name}", here)
    switch = ["switch", "--quiet", "--no-overwrite-ignore"]
    if args.resume:
        if not local and not published:
            raise git.GitError(f"no branch is named {name}, here or on origin")
        made = [name] if local else ["--track", "-c", name, f"origin/{name}"]
        git.run([*switch, *made], here)
        print(f"{here}: on {name}")
        return 0
    if local or published:
        raise git.GitError(
            f"a branch is named {name} already: --resume goes on with it"
        )
    start = git.upstream(default, here)
    git.run([*switch, "--no-track", "-c", name, start], here)
    print(f"{here}: on {name}, created from the up-to-date {default}")
    return 0
