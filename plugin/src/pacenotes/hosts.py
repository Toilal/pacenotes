"""Which host a command goes through, chosen the first time it reaches the host: the
name of the checkout's remote, else the configuration's `host` key, else the CLI logged
in to it."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any, cast

from pacenotes import config, git, templates
from pacenotes.host import Host, HostError

GITHUB, GITLAB = "github", "gitlab"
ADDRESS = re.compile(
    r"^(?:[a-z][a-z0-9+.-]*://)?(?:[^@/\s]+@)?([^/:\s]+)(?::\d+)?[:/](.+?)(?:\.git)?/?$",
    re.I,
)


def where(address: str) -> tuple[str, str] | None:
    """The host's name and the repository's path in a remote's address."""
    found = ADDRESS.match(address.strip())
    if not found or "/" not in found[2]:
        return None
    return found[1].lower(), found[2]


def ssh_host(alias: str) -> str:
    """The host an SSH alias stands for, as `ssh -G` reads `~/.ssh/config`, else the
    alias."""
    try:
        shown = subprocess.run(
            ["ssh", "-G", alias], capture_output=True, text=True, timeout=10, check=True
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return alias
    found = re.search(r"^hostname\s+(\S+)\s*$", shown, re.M)
    return found[1].lower() if found else alias


def _reached(address: str) -> tuple[str, str] | None:
    """The host's name and the repository's path git reaches at that address: an SSH
    alias, a name without a dot, read as the host it stands for; a host's own name
    kept, whatever HostName `~/.ssh/config` gives it."""
    found = where(address)
    if found is None:
        return None
    ssh = address.startswith("ssh://") or "://" not in address
    alias = ssh and "." not in found[0]
    return (ssh_host(found[0]), found[1]) if alias else found


def _remote(root: Path | None) -> str:
    """The address of `origin`, else of the only remote, else ''."""
    if root is None:
        return ""
    try:
        names = git.run(["remote"], root).split()
        name = "origin" if "origin" in names else names[0] if len(names) == 1 else ""
        return git.run(["remote", "get-url", name], root).strip() if name else ""
    except git.GitError:
        return ""


def _logged_in(hostname: str) -> str:
    from pacenotes.github import GitHub
    from pacenotes.gitlab import GitLab

    found = [
        kind
        for kind, adapter in ((GITHUB, GitHub), (GITLAB, GitLab))
        if adapter.logged_in(hostname)
    ]
    return found[0] if len(found) == 1 else ""


def _named(hostname: str) -> str:
    return next((kind for kind in (GITHUB, GITLAB) if kind in hostname), "")


def find(repo: str | None) -> Host:
    """The adapter of the host the command goes through, `repo` naming the repository
    by its path or its address: the one its remote's name says, else the `host` key,
    else the one whose CLI alone is logged in to it. With no remote, GitHub, unless
    the key says GitLab for `repo`."""
    given = _reached(repo) if repo and "://" in repo else None
    remote = given or _reached(_remote(templates.repo_root(Path.cwd())))
    if remote is None:
        if repo and config.for_checkout(repo).get("host") == GITLAB:
            return _gitlab(repo, "gitlab.com")
        return _github(repo)
    hostname, path = remote
    kind = (
        _named(hostname)
        or config.for_checkout(repo).get("host")
        or _logged_in(hostname)
    )
    if not kind:
        raise HostError(
            f"pacenotes cannot tell which host {hostname} is: set `host: gitlab` or "
            f"`host: github` in {config.REPO_FILE}"
        )
    if kind == GITHUB:
        return _github(repo)
    return _gitlab(path if given or not repo else repo, hostname)


class _Unfound:
    """The host, found when the command first asks it anything: a command that never
    reaches it never runs `find`."""

    def __init__(self, repo: str | None) -> None:
        self._repo = repo
        self._host: Host | None = None

    def __getattr__(self, name: str) -> Any:
        if self._host is None:
            self._host = find(self._repo)
        return getattr(self._host, name)


def when_needed(repo: str | None) -> Host:
    """The host `find` gives, looked for only once the command reaches it."""
    return cast("Host", _Unfound(repo))


def _github(repo: str | None) -> Host:
    from pacenotes.github import GitHub

    return GitHub(repo)


def _gitlab(project: str, hostname: str) -> Host:
    from pacenotes.gitlab import GitLab

    return GitLab(project, hostname)
