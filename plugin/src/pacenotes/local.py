"""Local change requests, in contribution mode: the user's open ones in the fork's own
repository, kept from upstream. The fork numbers them apart: one is written `local-3`
wherever pacenotes reads or writes it, which no host makes a link of, and is -3 where
the change requests of both are held by their numbers."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import replace
from pathlib import Path

from pacenotes import git, integration
from pacenotes.contribution import ORIGIN, STACK, Contribution
from pacenotes.host import OPEN, ChangeRequest, Host
from pacenotes.numbers import written


def of_fork(host: Host, mode: Contribution, cwd: Path) -> dict[int, ChangeRequest]:
    """The user's open change requests in the fork's repository, from its branches, by
    their numbers here; the base '' for the fork's default branch. A branch upstream has
    an open one of already is not held back any more, and neither a default branch nor
    one made of others is a change of its own."""
    fork = host.own_fork()
    if fork is None:
        return {}
    opened = [pull for pull in fork.my_change_requests() if not pull.from_fork]
    if not opened:
        return {}
    default = integration.default_and_held([], cwd)[0]
    gathers = {mode.integration, mode.branch, default}
    shown = {pull.head for pull in host.my_change_requests() if not pull.from_fork}
    return {
        -pull.number: replace(
            pull, number=-pull.number, base="" if pull.base == default else pull.base
        )
        for pull in opened
        if not (pull.head in gathers | shown or STACK.fullmatch(pull.head))
    }


def of_branch(fork: Host, branch: str) -> ChangeRequest | None:
    """The open change request of that branch in the fork's repository."""
    found = [p for p in fork.change_requests(branch) if not p.from_fork]
    return next((pull for pull in found if pull.state == OPEN), None)


def refuse(
    mode: Contribution,
    branch: str,
    start: str,
    host: Host,
    cwd: Path,
    *,
    publishing: bool,
) -> None:
    """Refuses to propose upstream, from `start` on, a branch that holds what is kept on
    the fork, but for its own change request when `publishing` it."""
    found = of_fork(host, mode, cwd).values()
    own = next((pull for pull in found if pull.head == branch), None)
    if own and not publishing:
        raise git.GitError(
            f"{branch} is kept on the fork, {written(own.number)} ({own.url}): "
            f"`pacenotes pr --publish` proposes it upstream, once the user agreed"
        )
    others = [pull for pull in found if pull is not own]
    held = _held(own, branch, others, start, host, cwd)
    if held:
        named = ", ".join(f"{written(pull.number)} ({pull.head})" for pull in held)
        raise git.GitError(
            f"{branch} holds commits kept on the fork, those of {named}: publish that "
            f"first, `pacenotes pr --publish` on its branch, once the user agreed, or "
            f"take the commits of {branch} to a branch made without them"
        )


def _held(
    own: ChangeRequest | None,
    branch: str,
    others: Collection[ChangeRequest],
    start: str,
    host: Host,
    cwd: Path,
) -> list[ChangeRequest]:
    """Those of `others` that HEAD, on `branch`, has commits of. A commit in an open
    change request of upstream's, this branch's included, is shown there already. One
    built on this branch, which has a change request of its own, has its commits without
    being under it: told by what each targets, by their commits, else, the one under
    having moved since, by the first opened."""
    if not others:
        return []
    refs = {f"refs/heads/{pull.head}": pull for pull in others}
    mine = [p.head for p in host.my_change_requests() if not p.from_fork]
    asked = {*refs, *(f"refs/heads/{name}" for name in mine)}
    tips = integration.read(asked, ORIGIN, cwd)
    shown = [start, *(sha for ref, sha in tips.items() if ref not in refs)]
    here = _commits("HEAD", shown, cwd)

    def under(pull: ChangeRequest, tip: str) -> bool:
        if own and own.base == pull.head:
            return True
        if pull.base == branch or not (tip and here & _commits(tip, shown, cwd)):
            return False
        if git.holds("HEAD", tip, cwd) or not (own or branch in mine):
            return True
        if git.holds(tip, "HEAD", cwd):
            return False
        return own is None or -pull.number < -own.number

    return [pull for ref, pull in refs.items() if under(pull, tips.get(ref, ""))]


def _commits(tip: str, shown: list[str], cwd: Path) -> set[str]:
    """Merges aside: those of a base branch are in all that is built on it."""
    asked = ["rev-list", "--no-merges", tip, "--not", *shown]
    return {*git.run(asked, cwd).split()}
