"""The local git checkout: the templates `setup` writes are committed through it."""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path


class GitError(Exception):
    pass


def run(args: Sequence[str], cwd: Path) -> str:
    done = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise GitError(done.stderr.strip() or f"`git {' '.join(args)}` failed")
    return done.stdout


def commit(root: Path, paths: Sequence[Path], message: str) -> bool:
    """Commits these paths alone; False when they hold nothing new."""
    names = [str(path.relative_to(root)) for path in paths]
    run(["add", "--", *names], root)
    if not run(["diff", "--cached", "--name-only", "--", *names], root).strip():
        return False
    run(["commit", "--only", "-m", message, "--", *names], root)
    return True
