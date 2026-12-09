#!/usr/bin/env python3
"""The commits whose messages `commitizen` checks, as a `git` revision range.

A pull request: its own commits. A branch: every commit since it left `develop`, at
each push (its first push has no "before", and a push that supersedes another takes
that one's range with it). `develop` and `main`: the commits pushed.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Mapping

NO_COMMIT = "0" * 40
TRUNKS = ("develop", "main")


def _git(*args: str) -> str | None:
    done = subprocess.run(["git", *args], capture_output=True, text=True, check=False)
    return done.stdout.strip() if done.returncode == 0 else None


def _last_commit() -> str:
    """The last commit alone, as a range: the root commit has no parent."""
    has_parent = _git("rev-parse", "--verify", "--quiet", "HEAD~1") is not None
    return "HEAD~1..HEAD" if has_parent else "HEAD"


def commit_range(env: Mapping[str, str]) -> str:
    if env["EVENT_NAME"] == "pull_request":
        return f"{env['PR_BASE_SHA']}..{env['PR_HEAD_SHA']}"
    if env["REF_NAME"] not in TRUNKS:
        base = _git("merge-base", "origin/develop", "HEAD")
        if base and base != _git("rev-parse", "HEAD"):
            return f"{base}..HEAD"
    before = env.get("BEFORE") or NO_COMMIT
    # A force-push leaves a "before" this clone may not hold.
    if before == NO_COMMIT or _git("cat-file", "-e", f"{before}^{{commit}}") is None:
        return _last_commit()
    return f"{before}..{env['AFTER']}"


if __name__ == "__main__":
    print(commit_range(os.environ))
