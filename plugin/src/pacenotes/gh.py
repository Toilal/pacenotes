"""The GitHub CLI, the only way pacenotes reaches GitHub: its login, its host and
its repository resolution are the user's."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Sequence
from typing import Any


class GhError(Exception):
    pass


def run(args: Sequence[str], repo: str | None = None) -> str:
    argv = ["gh", *args, *(["--repo", repo] if repo else [])]
    try:
        done = subprocess.run(argv, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        raise GhError(
            "the GitHub CLI `gh` is not installed: https://cli.github.com"
        ) from None
    if done.returncode != 0:
        message = done.stderr.strip() or f"`gh {' '.join(args)}` failed"
        raise GhError(message)
    return done.stdout


def run_json(args: Sequence[str], repo: str | None = None) -> Any:
    return json.loads(run(args, repo))
