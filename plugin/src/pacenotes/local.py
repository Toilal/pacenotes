"""Local change requests, in contribution mode: the user's open ones in the fork's own
repository, kept from upstream. The fork numbers them apart: one is written `local-3`
wherever pacenotes reads or writes it, which no host makes a link of, and is -3 where
the change requests of both are held by their numbers. An issue that only the fork's
notes have is written `local#3`, and is -3 among the issues."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, cast

from pacenotes import contribution, git, integration
from pacenotes.contribution import ORIGIN, STACK, Contribution
from pacenotes.host import OPEN, Addresses, ChangeRequest, Host, HostError
from pacenotes.issues import Issue
from pacenotes.numbers import named_issue, typed, written

if TYPE_CHECKING:
    from pacenotes.upstream import Upstream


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


def noted(host: Host) -> Upstream:
    """The host as contribution mode gives it, which alone keeps the marks."""
    return cast("Upstream", host)


def is_kept(host: Host, number: int) -> bool:
    """Whether the issue's work is kept on the fork."""
    return bool(host.fork) and noted(host).is_kept(number)


def keep(host: Host, number: int, cwd: Path) -> None:
    """Marks the issue as kept on the fork, from where nothing of its work is shown
    upstream."""
    contribution.needed(cwd)
    words = host.words
    if host.own_fork() is None:
        raise HostError(
            f"{named_issue(number)} cannot be kept on the fork: it takes no "
            f"{words.change_request} of its own"
        )
    found = [host.change_request(n) for n in host.issue(number).closed_by if n > 0]
    for pull in found:
        if pull.state == OPEN and not pull.from_fork:
            raise HostError(
                f"{named_issue(number)} is shown upstream already, by your open "
                f"{words.named(pull.number)}: {pull.url}"
            )
    noted(host).keep(number)


def show_again(host: Host, number: int, cwd: Path) -> None:
    """Takes that mark off, once the issue has no open local change request."""
    contribution.needed(cwd)
    if number < 0:
        raise HostError(
            f"{named_issue(number)} is an issue of the fork alone, always kept there: "
            f"`pacenotes pr {typed(number)} --publish` proposes its change upstream, "
            f"once the user agreed"
        )
    note = host.issue(number).note
    if note and note.request and host.state(-note.request) == OPEN:
        raise HostError(
            f"{named_issue(number)} has an open {host.words.named(-note.request)}: "
            "`pacenotes pr "
            f"{number} --publish` proposes it upstream, once the user agreed, or close "
            f"it first"
        )
    noted(host).show_again(number)


def own_fork(host: Host, cwd: Path) -> Host:
    """The fork an issue of its own can be opened on."""
    contribution.needed(cwd)
    fork = host.own_fork()
    if fork is None:
        raise HostError(
            f"no issue can be opened on the fork alone: it takes no "
            f"{host.words.change_request} of its own"
        )
    return fork


def one_line(title: str) -> str:
    """The title of an issue that no host checks."""
    if not title.strip() or "\n" in title.strip():
        raise HostError("the title is one line")
    return title.strip()


def change_own(
    host: Host,
    number: int,
    *,
    title: str | None = None,
    closed_as: str | None = None,
    reopen: bool = False,
) -> list[str]:
    """Changes what an issue of the fork alone has no host for: what was changed."""
    if number > 0:
        raise HostError(
            f"{named_issue(number)} is an issue of the host, where its title is "
            "changed "
            f"and it is closed: only one of the fork alone, `local#N`, is changed here"
        )
    done = []
    if title is not None:
        if not title.strip() or "\n" in title:
            raise HostError("the title is one line")
        noted(host).retitle(number, title.strip())
        done.append("title")
    if closed_as:
        noted(host).close_own(number, closed_as)
        done.append(f"closed, {closed_as}")
    if reopen:
        noted(host).reopen(number)
        done.append("open again")
    return done


def text_host(host: Host, issue: Issue) -> Host:
    """The host of the commits the issue's text links to."""
    return (host.own_fork() or host) if issue.number < 0 else host


def code_host(host: Host, issue: Issue) -> Host:
    """The host of the commits of the issue's branch."""
    return (host.own_fork() or host) if issue.local else host


def addresses(host: Host, issue: Issue) -> Addresses:
    """The links into the repository that has those commits."""
    return code_host(host, issue).links(None if issue.local else issue.url)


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
