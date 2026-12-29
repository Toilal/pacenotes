"""The GitHub CLI, the only way pacenotes reaches GitHub: its login, its host and
its repository resolution are the user's."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from collections.abc import Collection, Iterator, Sequence
from contextlib import contextmanager
from typing import Any

from pacenotes.host import HostError

MIN_GH = "2.94"
hostname = ""
"""The host of every repository named without one, for the whole command; '' leaves it
to gh, which takes its own default host, not the one of the checkout's remotes."""


class GhError(HostError):
    pass


def run(
    args: Sequence[str], repo: str | None = None, accept: Collection[int] = ()
) -> str:
    """gh's output; `accept` the exit codes that still give one."""
    argv = ["gh", *args, *(["--repo", repo] if repo else [])]
    try:
        done = subprocess.run(
            argv,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            env={**os.environ, "GH_HOST": hostname} if hostname else None,
        )
    except FileNotFoundError:
        raise GhError(
            "the GitHub CLI `gh` is not installed: https://cli.github.com"
        ) from None
    if done.returncode in accept and done.stdout.strip():
        return done.stdout
    if done.returncode != 0:
        message = done.stderr.strip() or f"`gh {' '.join(args)}` failed"
        too_old = "Unknown JSON field" in message or (
            "unknown flag" in message and "blocked-by" in message
        )
        if too_old:
            message = f"pacenotes needs gh {MIN_GH} or newer, upgrade it: {message}"
        raise GhError(message)
    return done.stdout


def run_json(args: Sequence[str], repo: str | None = None) -> Any:
    return json.loads(run(args, repo))


@contextmanager
def body_file(text: str) -> Iterator[str]:
    handle, path = tempfile.mkstemp(prefix="pacenotes-", suffix=".md")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
        yield path
    finally:
        os.unlink(path)


def edit_body(number: int, body: str, repo: str | None) -> None:
    with body_file(body) as path:
        run(["issue", "edit", str(number), "--body-file", path], repo)


def repo_name(repo: str | None) -> str:
    """OWNER/NAME: the one given, else the one gh finds from the current directory."""
    if repo:
        return repo
    return str(run_json(["repo", "view", "--json", "nameWithOwner"])["nameWithOwner"])


def repo_url(repo: str | None) -> str:
    """The repository's address on GitHub: the one given, else the current
    directory's."""
    return str(
        run_json(["repo", "view", *([repo] if repo else []), "--json", "url"])["url"]
    )


def api(path: str, repo: str | None, *args: str) -> str:
    """A REST call on the repository, `path` relative to `repos/OWNER/NAME`, '' for
    the repository itself: GitHub answers 404 to a trailing slash."""
    return run(["api", f"repos/{repo_name(repo)}/{path}".rstrip("/"), *args])


def has_commit(sha: str, repo: str | None) -> bool:
    try:
        api(f"commits/{sha}", repo, "--silent")
    except GhError as error:
        if "HTTP 404" in str(error) or "HTTP 422" in str(error):
            return False
        raise
    return True


def missing_label_hint(error: GhError) -> GhError:
    if re.search(r"'[^']+' not found", str(error)):
        return GhError(
            f"{error}\nThe repository lacks pacenotes' labels: "
            "`pacenotes setup --apply` creates them."
        )
    return error


def server(name: str) -> str:
    """The host gh knows a remote's by: GitHub takes SSH over the HTTPS port at
    `ssh.github.com`, which answers nothing else."""
    return "github.com" if name.lower() == "ssh.github.com" else name


def logged_in(hostname: str) -> bool:
    """Whether gh is logged in to that host."""
    try:
        done = subprocess.run(
            ["gh", "auth", "status", "--hostname", server(hostname)],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError:
        return False
    return done.returncode == 0
