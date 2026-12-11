"""The local git checkout: the templates `setup` writes are committed through it, a
pull request's branch pushed from it."""

from __future__ import annotations

import re
import subprocess
from collections.abc import Sequence
from pathlib import Path


class GitError(Exception):
    pass


REMOTE = re.compile(r"[:/]([^/:\s]+/[^/\s]+?)(?:\.git)?/?\s")


def run(args: Sequence[str], cwd: Path) -> str:
    done = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise GitError(done.stderr.strip() or f"`git {' '.join(args)}` failed")
    return done.stdout


def branch(cwd: Path) -> str:
    name = run(["branch", "--show-current"], cwd).strip()
    if not name:
        raise GitError("HEAD is detached: check a branch out first")
    return name


def main_checkout(cwd: Path) -> Path:
    """The repository's main working tree, whichever worktree `cwd` is in."""
    first = run(["worktree", "list", "--porcelain"], cwd).splitlines()[0]
    return Path(first.removeprefix("worktree "))


def remotes(cwd: Path) -> set[str]:
    """The `owner/name` of the checkout's remotes, lowercase."""
    return {name.lower() for name in REMOTE.findall(run(["remote", "-v"], cwd))}


def commit(root: Path, paths: Sequence[Path], message: str) -> bool:
    """Commits these paths alone; False when they hold nothing new."""
    names = [str(path.relative_to(root)) for path in paths]
    run(["add", "--", *names], root)
    if not run(["diff", "--cached", "--name-only", "--", *names], root).strip():
        return False
    run(["commit", "--only", "-m", message, "--", *names], root)
    return True


def head(cwd: Path) -> str:
    return run(["rev-parse", "HEAD"], cwd).strip()


def resolve(ref: str, cwd: Path) -> str:
    """The full sha of the commit `ref` names."""
    try:
        return run(
            ["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], cwd
        ).strip()
    except GitError:
        raise GitError(f"{ref} is no commit of this checkout") from None


def pushed(sha: str, cwd: Path) -> bool:
    """Whether a remote's branch holds this commit, as last fetched or pushed."""
    return bool(run(["branch", "--remotes", "--contains", sha], cwd).strip())


def subject(sha: str, cwd: Path) -> str:
    return run(["log", "-1", "--format=%s", sha], cwd).strip()


def dirty(cwd: Path) -> bool:
    """Tracked files changed and not committed."""
    return bool(run(["status", "--porcelain", "--untracked-files=no"], cwd).strip())


def merge_base(base: str, cwd: Path) -> str:
    """Where HEAD left `origin/<base>`, freshly fetched."""
    run(["fetch", "--quiet", "origin", base], cwd)
    return run(["merge-base", "HEAD", f"origin/{base}"], cwd).strip()
