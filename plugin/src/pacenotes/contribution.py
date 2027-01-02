"""Contribution mode: a checkout whose `upstream` remote is the project it proposes
changes to, and `origin` the fork its branches are pushed to."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from pacenotes import config, git, numbers

if TYPE_CHECKING:
    from pacenotes.host import Host

ORIGIN, UPSTREAM = "origin", "upstream"
# A base branch of change requests, named by the numbers of those still open.
STACK = re.compile(r"stack/(?:local-)?\d+(?:-(?:local-)?\d+)*")


@dataclass(frozen=True)
class Contribution:
    """The upstream repository and the fork, by their paths on their host, the fork's
    branch that gathers every open change request, the one of its own commits, and the
    numbers of the change requests that go in the first beside the user's, or not, a
    local one's as `numbers` holds it."""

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
        exclude=tuple(numbers.given(str(one)) or 0 for one in keys.get(config.EXCLUDE)),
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


def refuse_gathering(mode: Contribution, branch: str, instead: str) -> None:
    """Refuses a branch made of several change requests."""
    if branch == mode.integration:
        raise git.GitError(
            f"{branch} gathers every open change request: it is never proposed itself, "
            f"{instead}"
        )
    if STACK.fullmatch(branch):
        raise git.GitError(
            f"{branch} gathers the change requests others are built on: it is never "
            f"proposed itself, propose a branch made from it"
        )


def refuse(
    mode: Contribution,
    branch: str,
    base: str,
    host: Host,
    cwd: Path,
    *,
    publishing: bool = False,
) -> None:
    """Refuses a branch that would propose more than its own work: what the integration
    branch gathers, a base branch of several change requests, a commit of the fork's own
    branch or of a local change request, its own aside when `publishing` it, a decision
    on an issue that only the fork has."""
    # local imports integration, which imports this module.
    from pacenotes import decisions, local

    from_base = f"propose a branch made from {UPSTREAM}/{base}"
    refuse_gathering(mode, branch, from_base)
    if branch == mode.branch:
        raise git.GitError(
            f"{branch} keeps the fork's own commits: it is never proposed itself, "
            f"{from_base}, with `git cherry-pick` for the commits to propose after all"
        )
    start = git.upstream(base, cwd)
    elsewhere = (
        f"Take its own commits to a branch made from {UPSTREAM}/{base}: `git rebase "
        f"--onto {UPSTREAM}/{base} LAST {branch}`, LAST the last commit that is not "
        f"its own"
    )
    refuse_integration(mode, branch, start, elsewhere, cwd)
    local.refuse(mode, branch, start, host, cwd, publishing=publishing)
    if named := decisions.of_the_fork(start, cwd):
        raise git.GitError(
            f"{branch} adds {', '.join(named)}, on an issue that only the fork has, "
            f"which upstream would be shown: take it out, or give it, in its name "
            f"and its `issue:`, the number of the issue of upstream it is about"
        )
    kept = _kept_on_the_fork(mode, start, host, cwd)
    if not kept:
        return
    shown = git.run(
        ["log", "--no-walk=unsorted", "--no-show-signature", "--format=%h %s", *kept],
        cwd,
    )
    listed = "\n".join(f"  {line}" for line in shown.splitlines())
    raise git.GitError(
        f"{branch} holds commits of {mode.branch}, which keeps what is not proposed:\n"
        f"{listed}\n{elsewhere}"
    )


def _kept_on_the_fork(
    mode: Contribution, start: str, host: Host, cwd: Path
) -> list[str]:
    """The commits of HEAD, the newest first, that the fork's own branch has too, here
    or on origin as last read, by their sha: one cherry-picked is proposed on purpose.
    Those of the user's open change requests are not counted, upstream sees them."""
    refs = (f"refs/heads/{mode.branch}", git.tracking(mode.branch, cwd))
    own = _without(start, [ref for ref in refs if git.known(ref, cwd)], cwd)
    if not own:
        return []
    shared = [sha for sha in _without(start, ["HEAD"], cwd) if sha in {*own}]
    if not shared:
        return []
    heads = [
        git.tracking(pull.head, cwd)
        for pull in host.my_change_requests()
        if not pull.from_fork
    ]
    seen = {*_without(start, [ref for ref in heads if git.known(ref, cwd)], cwd)}
    return [sha for sha in shared if sha not in seen]


def _without(start: str, tips: list[str], cwd: Path) -> list[str]:
    """The commits those tips hold and `start` does not, merges aside, the newest
    first."""
    if not tips:
        return []
    return git.run(["rev-list", "--no-merges", *tips, f"^{start}"], cwd).split()


def refuse_integration(
    mode: Contribution, branch: str, start: str, elsewhere: str, cwd: Path
) -> None:
    """Refuses a branch made from the integration branch. Its merges are told by its
    own history, and those of an earlier build, which it no longer holds, by their
    titles."""
    name = mode.integration
    log = ["log", "--no-show-signature", "--merges", "--format=%H%x09%s"]
    held = git.run([*log, "HEAD", f"^{start}"], cwd).splitlines()
    if not held:
        return
    built: set[str] = set()
    for ref in (f"refs/heads/{name}", f"refs/remotes/{ORIGIN}/{name}"):
        if git.known(ref, cwd):
            chain = ["rev-list", "--first-parent", "--merges", ref, f"^{start}"]
            built.update(git.run(chain, cwd).split())
    title = re.compile(rf"Merge .+ \({numbers.TITLED}\) into {re.escape(name)}")
    for line in held:
        sha, _, subject = line.partition("\t")
        if sha in built or title.fullmatch(subject):
            raise git.GitError(
                f"{branch} holds a merge of {name}, {sha[:7]} ({subject}): it would "
                f"propose other change requests with its own. {elsewhere}"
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
