"""Which host a command goes through, chosen the first time it reaches the host: the
issues in files when the configuration's `host` key says so, else the name of the
checkout's remote, else that key, else the CLI logged in to it."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, cast

from pacenotes import config, contribution, git, templates
from pacenotes.host import Host, HostError

GITHUB, GITLAB, FILES = "github", "gitlab", "files"
ADDRESS = re.compile(
    r"^(?:[a-z][a-z0-9+.-]*://)?(?:[^@/\s]+@)?([^/:\s]+)(?::\d+)?[:/](.+?)(?:\.git)?/?$",
    re.I,
)

SSH_ONLY = {"ssh.github.com": "github.com", "altssh.gitlab.com": "gitlab.com"}
"""The names that take only SSH, over the HTTPS port, and the host each one is of."""


def where(address: str) -> tuple[str, str] | None:
    """The host's name and the repository's path in a remote's address."""
    found = ADDRESS.match(address.strip())
    if not found or "/" not in found[2]:
        return None
    name = found[1].lower()
    return SSH_ONLY.get(name, name), found[2]


def ssh_host(alias: str) -> str:
    """The host an SSH alias stands for, as `ssh -G` reads `~/.ssh/config`, else the
    alias."""
    name = git.ssh_config(alias).get("hostname", alias).lower()
    return SSH_ONLY.get(name, name)


def reached(address: str) -> tuple[tuple[str, ...], str] | None:
    """The names the host may go by at that address, the remote's own first, then, over
    SSH, the HostName `ssh -G` gives it; and the repository's path."""
    found = where(address)
    if found is None:
        return None
    name, path = found
    ssh = address.startswith("ssh://") or "://" not in address
    return tuple(dict.fromkeys((name, ssh_host(name)) if ssh else (name,))), path


def _remote(root: Path | None) -> str:
    """The address of `upstream` in contribution mode, else of `origin`, else of the
    only remote, else ''."""
    if root is None:
        return ""
    mode = contribution.at(root)
    if mode:
        return mode.address
    try:
        names = git.run(["remote"], root).split()
        name = "origin" if "origin" in names else names[0] if len(names) == 1 else ""
        return git.run(["remote", "get-url", name], root).strip() if name else ""
    except git.GitError:
        return ""


def _remotes(cwd: Path) -> list[tuple[tuple[str, ...], str] | None]:
    """Each remote of the checkout: the names of its host and its repository's path,
    None for an unreadable address or one that names no host."""
    try:
        names = git.run(["remote"], cwd).split()
    except git.GitError:
        return []
    found: list[tuple[tuple[str, ...], str] | None] = []
    for name in names:
        try:
            address = git.run(["remote", "get-url", name], cwd).strip()
        except git.GitError:
            # Still count this remote when a write requires exactly one.
            found.append(None)
        else:
            found.append(reached(address))
    return found


def _names(repo: str, remote: tuple[tuple[str, ...], str] | None) -> bool:
    """Whether `repo` names that remote: by its whole path, or by its address."""
    if remote is None:
        return False
    names, path = remote[0], remote[1].lower()
    given = where(repo) if "://" in repo else None
    if given is not None:
        return given[0] in names and given[1].lower() == path
    return repo.strip("/").removesuffix(".git").lower() == path


def matches_remote(repo: str, address: str) -> bool:
    """Whether this particular remote points at the named repository."""
    web = re.compile(r"(https?://)(?:[^/@?#\s]*@)?([a-z0-9.-]+)(:[0-9]+)?/(.+)", re.I)
    ssh = re.compile(r"(?:git@([^/:]+):|ssh://git@([^/:]+)(?::([0-9]+))?/)(.+)")
    address = address.removesuffix("/")
    target = web.fullmatch(repo)
    url = web.fullmatch(address)
    if url:
        if not target:
            return False
        scheme, server, port, path = target.groups()
        default = ":443" if scheme.lower() == "https://" else ":80"
        if url[1].lower() != scheme.lower() or (url[3] or default) != (port or default):
            return False
        name, project = url[2], url[4]
    else:
        clone = ssh.fullmatch(address)
        if not clone:
            return False
        advertised = ssh.fullmatch(repo)
        if advertised:
            server = advertised[1] or advertised[2]
            expected = advertised[3] or "22"
            path = advertised[4].removesuffix(".git")
        elif target:
            server, expected, path = target[2], "22", target[4]
        else:
            return False
        alias = clone[1] or clone[2]
        effective = git.review_ssh_endpoint(Path.cwd(), alias, clone[3])
        if effective.get("user") != "git" or effective.get("port") != expected.lstrip(
            "0"
        ):
            return False
        name, project = effective.get("hostname", ""), clone[4]
    return name.lower() == server.lower() and project.lower() in (
        path.lower(),
        path.lower() + ".git",
    )


def is_remote(repo: str, cwd: Path) -> bool:
    return any(_names(repo, remote) for remote in _remotes(cwd))


def refuse_other(repo: str, cwd: Path) -> None:
    """Refuses a `repo` that is not the checkout's only remote: with several, which
    one a command reaches without `repo` is its host CLI's choice (`gh` prefers
    `upstream`), and a command that writes goes nowhere else."""
    remotes = _remotes(cwd)
    if len(remotes) > 1:
        raise git.GitError(
            f"--repo {repo}: this checkout has several remotes, and a command that "
            f"writes goes only where it goes without --repo: run it without"
        )
    if not remotes or not _names(repo, remotes[0]):
        raise git.GitError(
            f"--repo {repo} is not this checkout's repository: a command that writes "
            f"goes only to it, run it from a checkout of {repo}"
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
    else the one whose CLI alone is logged in to it. With no remote, GitHub for `repo`,
    unless the key says GitLab; in a checkout, GitHub when the key says so. The key
    saying `files`, the issues in files of the checkout, whatever its remote. The key
    is the repository's as `config.of_repository` reads it, whatever the branch."""
    root = templates.repo_root(Path.cwd())

    def told() -> Any:
        return config.of_repository(config.checkout(repo)).get("host")

    if root is not None and config.has_repository_file(root) and told() == FILES:
        from pacenotes.files import Files

        return Files.at(root)
    given = reached(repo) if repo and "://" in repo else None
    remote = given or reached(_remote(root))
    if remote is None:
        if repo and told() == GITLAB:
            return _gitlab(repo, "gitlab.com")
        if repo or root is None or told() == GITHUB:
            return _github(repo)
        raise HostError(
            "this checkout has no remote to tell its host by: add one, or keep its "
            "issues in files, with no issue tracker: `pacenotes setup --files`"
        )
    names, path = remote
    repo, fork = _forked(repo, root)
    kind = next(filter(None, map(_named, names)), "") or told()
    for name in names:
        kind = kind or _logged_in(name)
    if not kind:
        raise HostError(
            f"pacenotes cannot tell which host {names[0]} is: set `host: gitlab` or "
            f"`host: github` in {config.REPO_FILE.as_posix()}, or keep the issues in "
            f"files, with no issue tracker: `pacenotes setup --files`"
        )
    if kind == GITHUB:
        host = _github(repo, fork, names)
    else:
        project = path if given or not repo else repo
        host = _gitlab(project, _logged_name(names), fork)
    if not fork or root is None:
        return host
    from pacenotes.upstream import Upstream

    return cast("Host", Upstream(host, root))


def _forked(repo: str | None, root: Path | None) -> tuple[str | None, str]:
    """The repository to name to the host's CLI, which would choose one of the remotes
    by itself, and the fork the branches are pushed to: '' out of contribution mode,
    or for a `repo` other than upstream."""
    mode = contribution.at(root) if root is not None else None
    if mode is None or (repo and not _names(repo, reached(mode.address))):
        return repo, ""
    return repo or mode.upstream, mode.fork


def _logged_name(names: tuple[str, ...], adapter: Any = None) -> str:
    """The first of the host's names its CLI, GitLab's by default, is logged in to, the
    remote's own first:
    an SSH alias stands for its HostName, while a host's own name, sent elsewhere by
    `~/.ssh/config`, stays its. Logged in to none, the remote's when it is a host's
    name, else its HostName: a name without a dot is an alias."""
    if len(names) == 1:
        return names[0]
    if adapter is None:
        from pacenotes.gitlab import GitLab as adapter

    unlogged = names[0] if "." in names[0] else names[-1]
    return next((name for name in names if adapter.logged_in(name)), unlogged)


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


def _github(repo: str | None, fork: str = "", names: tuple[str, ...] = ()) -> Host:
    from pacenotes.github import GitHub

    return GitHub(repo, fork, _logged_name(names, GitHub) if fork else "")


def _gitlab(project: str, hostname: str, fork: str = "") -> Host:
    from pacenotes.gitlab import GitLab

    return GitLab(project, hostname, fork)
