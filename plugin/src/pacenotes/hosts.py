"""Which host a command goes through, chosen the first time it reaches the host: the
issues in files when the configuration's `host` key says so, else the name of the
checkout's remote, else that key, else the CLI logged in to it."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any, cast

from pacenotes import config, git, templates
from pacenotes.host import Host, HostError

GITHUB, GITLAB, FILES = "github", "gitlab", "files"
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
            ["ssh", "-G", alias],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return alias
    found = re.search(r"^hostname\s+(\S+)\s*$", shown, re.M)
    return found[1].lower() if found else alias


def _reached(address: str) -> tuple[tuple[str, ...], str] | None:
    """The names the host may go by at that address, the remote's own first, then, over
    SSH, the HostName `ssh -G` gives it; and the repository's path."""
    found = where(address)
    if found is None:
        return None
    name, path = found
    ssh = address.startswith("ssh://") or "://" not in address
    return tuple(dict.fromkeys((name, ssh_host(name)) if ssh else (name,))), path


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


def _remotes(cwd: Path) -> tuple[list[tuple[tuple[str, ...], str]], int | None]:
    """Each remote's host names and repository path, lowercase, and which one `find`
    takes a host from: `origin`, else the only remote."""
    try:
        listed = git.run(["remote", "-v"], cwd).splitlines()
    except git.GitError:
        listed = []
    found, named = [], []
    for line in listed:
        fields = line.split()
        reached = _reached(fields[1]) if len(fields) > 1 else None
        if reached is not None:
            found.append((reached[0], reached[1].lower()))
            named.append(fields[0])
    taken = named.index("origin") if "origin" in named else None
    if taken is None and len(set(named)) == 1:
        taken = 0
    return found, taken


def _reached_by_path(names: tuple[str, ...]) -> bool:
    """Whether a `--repo` given by its path alone reaches the host of that remote:
    GitLab's adapter goes to it, GitHub's CLI to github.com whatever the remote."""
    kind = next(filter(None, map(_named, names)), "") or config.for_checkout(None).get(
        "host"
    )
    return kind == GITLAB or (kind == GITHUB and "github.com" in names)


def refuse_other(repo: str | None, cwd: Path) -> None:
    """Refuses a `repo` whose repository, as the adapter `find` gives reaches it, is
    not one of the checkout's remotes: an address by its host and whole path, a path
    alone on the host `find` takes from the checkout. A command that writes reaches
    no other repository than the checkout's."""
    if not repo:
        return
    remotes, taken = _remotes(cwd)
    if "://" in repo:
        found = where(repo)
        if found and any(
            found[1].lower() == path and found[0] in names for names, path in remotes
        ):
            return
    elif taken is not None and _reached_by_path(remotes[taken][0]):
        path = repo.strip("/").removesuffix(".git").lower()
        on = set(remotes[taken][0])
        if any(path == own and on & set(names) for names, own in remotes):
            return
    raise git.GitError(
        f"--repo {repo} is not a remote of this checkout: a command that writes goes "
        f"only to the checkout's own repository, run it from a checkout of {repo}"
    )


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
    the key says GitLab for `repo`. The key saying `files`, the issues in files of
    the checkout, whatever its remote."""
    root = templates.repo_root(Path.cwd())
    in_files = root is not None and (root / config.REPO_FILE).is_file()
    if in_files and config.for_checkout(repo).get("host") == FILES:
        from pacenotes.files import Files

        return Files.at(root or Path.cwd())
    given = _reached(repo) if repo and "://" in repo else None
    remote = given or _reached(_remote(root))
    if remote is None:
        if repo and config.for_checkout(repo).get("host") == GITLAB:
            return _gitlab(repo, "gitlab.com")
        return _github(repo)
    names, path = remote
    kind = next(filter(None, map(_named, names)), "") or config.for_checkout(repo).get(
        "host"
    )
    for name in names:
        kind = kind or _logged_in(name)
    if not kind:
        raise HostError(
            f"pacenotes cannot tell which host {names[0]} is: set `host: gitlab` or "
            f"`host: github` in {config.REPO_FILE}"
        )
    if kind == GITHUB:
        return _github(repo)
    return _gitlab(path if given or not repo else repo, _logged_name(names))


def _logged_name(names: tuple[str, ...]) -> str:
    """The first of the host's names its CLI is logged in to, the remote's own first:
    an SSH alias stands for its HostName, while a host's own name, sent elsewhere by
    `~/.ssh/config`, stays its. Logged in to none, the remote's when it is a host's
    name, else its HostName: a name without a dot is an alias."""
    if len(names) == 1:
        return names[0]
    from pacenotes.gitlab import GitLab

    unlogged = names[0] if "." in names[0] else names[-1]
    return next((name for name in names if GitLab.logged_in(name)), unlogged)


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
