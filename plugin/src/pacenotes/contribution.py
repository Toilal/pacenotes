"""Contribution mode: a checkout whose `upstream` remote is the project it proposes
changes to, and `origin` the fork its branches are pushed to."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from pacenotes import config, git

ORIGIN, UPSTREAM = "origin", "upstream"


@dataclass(frozen=True)
class Contribution:
    """The upstream repository and the fork, by their paths on their host, the fork's
    branch that gathers every open change request, the one of its own commits, and the
    numbers of the change requests that go in the first beside the user's, or not."""

    address: str
    upstream: str
    fork: str
    integration: str
    branch: str = "fork"
    include: tuple[int, ...] = ()
    exclude: tuple[int, ...] = ()


def forked(root: Path) -> tuple[str, str, str] | None:
    """The address of `upstream`, then its path and origin's, when the two are
    repositories of one host."""
    from pacenotes import hosts

    if not _may_name_upstream(root):
        return None
    try:
        if not {ORIGIN, UPSTREAM} <= set(git.run(["remote"], root).split()):
            return None
        address, own = (
            git.run(["remote", "get-url", name], root).strip()
            for name in (UPSTREAM, ORIGIN)
        )
    except git.GitError:
        return None
    theirs, ours = hosts.reached(address), hosts.reached(own)
    if theirs is None or ours is None or not set(theirs[0]) & set(ours[0]):
        return None
    if theirs[1].lower() == ours[1].lower():
        return None
    return address, theirs[1], ours[1]


def _may_name_upstream(root: Path) -> bool:
    """Whether git is worth asking: every command and hook reads the configuration,
    which must start no program in a checkout that is no fork's."""
    if not (root / ".git").is_dir():
        return True
    try:
        text = (root / ".git" / "config").read_text("utf-8", errors="replace")
    except OSError:
        return False
    return f'[remote "{UPSTREAM}"]' in text


def at(cwd: Path) -> Contribution | None:
    """What the checkout contributes to, None out of contribution mode. Its keys are
    the fork's, whatever the branch checked out."""
    # templates imports configuration, which asks for the mode.
    from pacenotes.templates import repo_root

    root = repo_root(cwd)
    found = forked(root) if root is not None else None
    if found is None:
        return None
    keys = config.of_contribution(root)
    if not keys.get(config.CONTRIBUTING):
        return None
    if config.of_repository(root).get("host") == "files":
        return None
    return Contribution(
        *found,
        integration=str(keys.get(config.INTEGRATION)),
        branch=str(keys.get(config.FORK_BRANCH)),
        include=tuple(keys.get(config.INCLUDE)),
        exclude=tuple(keys.get(config.EXCLUDE)),
    )


def needed(cwd: Path) -> Contribution:
    """What the checkout contributes to, refused out of contribution mode."""
    mode = at(cwd)
    if mode is None:
        raise git.GitError(
            f"not in contribution mode: {_why_not(cwd)}; nothing was changed"
        )
    return mode


def _why_not(cwd: Path) -> str:
    from pacenotes.templates import repo_root

    root = repo_root(cwd)
    if root is None or forked(root) is None:
        return f"this checkout has no `{UPSTREAM}` remote its `{ORIGIN}` is a fork of"
    keys = config.of_contribution(root)
    if not keys.get(config.CONTRIBUTING):
        return f"`contribution.enabled` is false in {keys.source(config.CONTRIBUTING)}"
    return f"`host` is `files` in {config.of_repository(root).source('host')}"


def base_remote(cwd: Path) -> str:
    """The remote that has the branches change requests are merged into."""
    return UPSTREAM if at(cwd) else ORIGIN


def refuse_integration(mode: Contribution, branch: str, base: str, cwd: Path) -> None:
    """Refuses a branch that would propose what the integration branch gathers: that
    branch, or one made from it. Its merges are told by its own history, and those of
    an earlier build, which it no longer holds, by their titles."""
    name = mode.integration
    if branch == name:
        raise git.GitError(
            f"{branch} gathers every open change request: it is never proposed itself, "
            f"propose a branch made from {UPSTREAM}/{base}"
        )
    start = git.upstream(base, cwd)
    log = ["log", "--no-show-signature", "--merges", "--format=%H%x09%s"]
    held = git.run([*log, "HEAD", f"^{start}"], cwd).splitlines()
    if not held:
        return
    built: set[str] = set()
    for ref in (f"refs/heads/{name}", f"refs/remotes/{ORIGIN}/{name}"):
        if git.known(ref, cwd):
            chain = ["rev-list", "--first-parent", "--merges", ref, f"^{start}"]
            built.update(git.run(chain, cwd).split())
    title = re.compile(rf"Merge .+ \([#!]\d+\) into {re.escape(name)}")
    for line in held:
        sha, _, subject = line.partition("\t")
        if sha in built or title.fullmatch(subject):
            raise git.GitError(
                f"{branch} holds a merge of {name}, {sha[:7]} ({subject}): it would "
                f"propose other change requests with its own. Take its own commits to "
                f"a branch made from {UPSTREAM}/{base}: `git rebase --onto "
                f"{UPSTREAM}/{base} LAST {branch}`, LAST the last commit that is not "
                f"its own"
            )


def left_behind(mode: Contribution, number: int, cwd: Path) -> str:
    """What to do about the integration branch, when there is one, once the change
    request has commits it lacks; '' when it has them."""
    name = mode.integration
    refs = (f"refs/heads/{name}", f"refs/remotes/{ORIGIN}/{name}")
    held = [ref for ref in refs if git.known(ref, cwd)]
    if number in mode.exclude or not held:
        return ""
    if any(git.is_ancestor("HEAD", cwd, ref) for ref in held):
        return ""
    return f"{name}: behind this push, `pacenotes integrate` rebuilds it"
