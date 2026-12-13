"""The GitLab CLI, the only way pacenotes reaches GitLab: its REST API through
`glab api`, with the user's login and host."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import Any

from pacenotes.host import HostError


class GlabError(HostError):
    pass


def run(args: Sequence[str], hostname: str) -> str:
    """`glab api ARGS` on the host, the endpoint first in `args`."""
    argv = ["glab", "api", *args, "--hostname", hostname]
    try:
        done = subprocess.run(argv, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        raise GlabError(
            "the GitLab CLI `glab` is not installed: https://gitlab.com/gitlab-org/cli"
        ) from None
    if done.returncode != 0:
        raise GlabError(done.stderr.strip() or f"`glab api {args[0]}` failed")
    return done.stdout


def get(path: str, hostname: str, *args: str) -> Any:
    return json.loads(run([path, *args], hostname) or "null")


def pages(path: str, hostname: str) -> list[Any]:
    """Every item of a list the API gives page by page."""
    return list(get(path, hostname, "--paginate") or [])


@contextmanager
def _payload(fields: Mapping[str, Any]) -> Iterator[str]:
    handle, path = tempfile.mkstemp(prefix="pacenotes-", suffix=".json")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(fields, out)
        yield path
    finally:
        os.unlink(path)


def send(
    method: str, path: str, hostname: str, fields: Mapping[str, Any] | None = None
) -> Any:
    """A change on the API, its fields sent as a JSON body: GitLab's answer."""
    with _payload(fields or {}) as body:
        answer = run([path, "-X", method, "--input", body], hostname)
    return json.loads(answer) if answer.strip() else None


def logged_in(hostname: str) -> bool:
    """Whether glab is logged in to that host."""
    try:
        done = subprocess.run(
            ["glab", "auth", "status", "--hostname", hostname],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return False
    return done.returncode == 0
