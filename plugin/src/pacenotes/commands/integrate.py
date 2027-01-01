"""The fork's integration branch, rebuilt and then replaced: see `integration`."""

from __future__ import annotations

import argparse
import re
from collections.abc import Callable, Collection
from dataclasses import replace
from functools import partial
from pathlib import Path

from pacenotes import contribution, git, integration, local, numbers, store
from pacenotes.contribution import ORIGIN, UPSTREAM, Contribution
from pacenotes.host import OPEN, ChangeRequest, Host
from pacenotes.integration import (
    BUILT,
    STOPPED,
    Build,
    Fork,
    Item,
    Known,
    State,
)

FULL = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
SHOWN = 10


def _accepted(given: list[str]) -> dict[int, str]:
    found = {}
    for one in given:
        name, _, commit = one.partition("@")
        number = numbers.given(name)
        if number is None or not FULL.fullmatch(commit):
            raise git.GitError(
                f"--accept {one}: N@COMMIT or local-N@COMMIT, the commit by its full "
                f"sha, as shown"
            )
        found[number] = commit
    return found


def _check_names(mode: Contribution, defaults: set[str], cwd: Path) -> None:
    into, own = mode.integration, mode.branch
    for name in (into, own):
        if name == store.BRANCH:
            raise git.GitError(f"{name} keeps the fork's notes, name another branch")
        if name.startswith(f"{store.BRANCH}/"):
            raise git.GitError(
                f"{name} leaves no room for {store.BRANCH}, which keeps the fork's "
                f"notes, name another branch"
            )
        if name.startswith("-"):
            raise git.GitError(f"{name} is no branch name")
        git.run(["check-ref-format", "--branch", name], cwd)
    if into in {*defaults, own}:
        raise git.GitError(
            f"contribution.integration: {into} is a default branch or the fork's own "
            f"one, which a rebuild would overwrite; name another"
        )
    if own in defaults:
        raise git.GitError(
            f"contribution.branch: {own} is a default branch, which follows "
            f"{UPSTREAM}'s and keeps no commit of the fork; name another"
        )


Requests = dict[int, ChangeRequest]


def _named(number: int, host: Host) -> str:
    return numbers.written(number) if number < 0 else host.words.of(number)


def _requests(
    host: Host, mode: Contribution, main: Path
) -> tuple[Requests, Requests, Requests, list[str]]:
    """The user's own open change requests, the local ones and the excluded ones with
    them, those of others to include, those excluded, and what is said of those left
    out."""
    mine = {pull.number: pull for pull in host.my_change_requests()}
    mine |= local.of_fork(host, mode, main)
    others: Requests = {}
    said = []
    for number in dict.fromkeys(mode.include):
        if number in mine or number in mode.exclude:
            continue
        pull = host.change_request(number)
        if pull.state == OPEN:
            others[number] = pull
        else:
            said.append(f"{host.words.of(number)}: {pull.state}, left out")
    excluded = {
        n: mine.get(n) or host.change_request(n)
        for n in mode.exclude
        if n in mine or n > 0
    }
    excluded = {n: pull for n, pull in excluded.items() if pull.state == OPEN}
    return mine, others, excluded, said


def _shared(
    shares: dict[int, list[int]],
    kept: Collection[int],
    out: Collection[int],
    named: Callable[[int], str],
) -> list[str]:
    """What is said of those kept in with commits that one of `out` has too."""
    return [
        f"{named(n)}: goes in with commits {named(other)} has too, which is left out: "
        f"nothing tells which is based on the other"
        for n in kept
        for other in shares.get(n, [])
        if other in out
    ]


def _plan(
    host: Host,
    pulls: Requests,
    mine: Collection[int],
    excluded: Collection[int],
    taken: dict[int, str],
    heads: dict[int, str],
    up: str,
    targets: dict[str, str],
    main: Path,
) -> tuple[State, list[str]]:
    """The build to make: the change requests to merge, in order, each `taken` at its
    commit; and what is said of those left out with one that is `excluded`. `up` is
    upstream's default branch, `targets` its others that change requests target."""

    def merged(commit: str) -> bool:
        return git.holds(up, commit, main)

    pulls = {n: pull for n, pull in pulls.items() if not merged(heads[n])}
    going = {n for n in pulls if n in taken and not merged(taken[n])}
    branches = integration.branches(pulls, mine, taken, heads, up, targets, main)
    owner = integration.owners(branches, git.addresses(main))
    under = integration.bases(branches, owner)
    shares = integration.sharing(branches, owner)
    out = integration.with_stacked(excluded, under)
    said = [
        f"{_named(n, host)}: left out with "
        f"{', '.join(_named(on, host) for on in under[n] if on in out)}: it targets "
        f"its branch, or has commits by the same author at the same second, its own or "
        f"made again. `git commit --amend --date=now` tells apart an unrelated one"
        for n in sorted((out & going) - {*excluded})
    ]
    kept = going - out
    named = partial(_named, host=host)
    said += _shared(shares, sorted(kept), pulls.keys() - kept, named)
    items = [branch.item for branch in branches if branch.item.number in kept]
    items = integration.ordered(items, under)
    return State(
        base=up, lease="", here="", items=items, under=under, shares=shares
    ), said


def _taken(
    host: Host,
    mine: Requests,
    others: Requests,
    heads: dict[int, str],
    before: dict[int, str],
    given: dict[int, str],
    up: str,
    cwd: Path,
) -> tuple[dict[int, str], list[str]]:
    """The commit each change request goes in at, and what is left to accept: the whole
    change to read, a merge's included, which `git log -p` hides. Someone else's goes in
    at the commit accepted, one of the user's as it is, when each of its commits that
    upstream's default branch lacks was written and committed by the user, or accepted,
    with it or with another."""
    accepted, taken, said = {}, {}, []
    for number in (*mine, *others):
        head, chosen = heads[number], given.get(number, "")
        if chosen and not (git.known(chosen, cwd) and git.holds(head, chosen, cwd)):
            raise git.GitError(
                f"--accept {numbers.written(number)}@{chosen}: no commit of "
                f"{_named(number, host)}, now at {head}"
            )
        kept = before.get(number, "")
        chosen = chosen or (kept if kept and git.known(kept, cwd) else "")
        if chosen:
            accepted[number] = chosen
    read = frozenset().union(
        *(integration.lacking(sha, [up], cwd) for sha in accepted.values())
    )
    own = git.addresses(cwd)
    for number, pull in (*mine.items(), *others.items()):
        head, chosen = heads[number], accepted.get(number, "")
        since = _left_at(up, head, cwd)
        if number in mine:
            new = git.written(integration.lacking(head, [up], cwd) - read, cwd)
            by_others = [sha for sha, (_, *by) in new.items() if not {*by} <= own]
            if not by_others:
                taken[number] = head
                continue
            what = (
                f"left out, {len(by_others)} of its commits neither accepted nor "
                f"written with your `user.email`, as {by_others[0][:12]}"
            )
        elif chosen:
            taken[number] = chosen
            if chosen == head:
                continue
            what = f"new commits since the one accepted, {chosen[:12]}, which is kept"
            since = chosen
        else:
            what = "someone else's, never accepted, left out"
        said.append(
            f"{_named(number, host)}: {what}: `git diff {since} {head}`; "
            f"once read, there or on {pull.url}, `pacenotes integrate --accept "
            f"{numbers.written(number)}@{head}`"
        )
    return taken, said


def _left_at(up: str, head: str, cwd: Path) -> str:
    """Where that branch left upstream's default one, whatever branch it targets."""
    return git.run(["merge-base", up, head], cwd, missing_ok=True).strip() or up


def follow_default(fork: Fork, up: str, others: list[str], cwd: Path) -> list[str]:
    """Fast-forwards the fork's default branch to upstream's, on origin and here; what
    was done, or why it was not."""
    name = fork.default
    if not name:
        return [f"{ORIGIN} names no default branch: none follows {UPSTREAM}'s"]
    on_origin, here = fork.tips[name], git.tip(f"refs/heads/{name}", cwd)
    said = []
    if not git.holds(up, on_origin, cwd):
        count = len(git.commits(up, on_origin, cwd))
        said.append(
            f"{name}: holds {count} commit(s) {UPSTREAM} lacks, left as it is. To have "
            f"it follow {UPSTREAM}'s, once approved: `pacenotes integrate "
            f"--move-default {on_origin}`"
        )
        alone = integration.beyond(on_origin, [up, *others], cwd)
        if alone:
            said.append(f"  {len(alone)} of them on no other branch of the fork:")
            said += [f"    {line}" for line in alone[:SHOWN]]
            said += ["    …"] * (len(alone) > SHOWN)
    elif on_origin != up:
        try:
            integration.push_over(name, up, on_origin, cwd)
            said.append(f"{name}: fast-forwarded to {UPSTREAM}'s on {ORIGIN}")
        except git.GitError as error:
            said.append(f"{name}: not fast-forwarded on {ORIGIN}: {error}")
    if here in ("", up):
        return said
    if git.holds(up, here, cwd):
        why = integration.move(name, up, cwd)
        said.append(
            f"{name}: not moved here, {why}"
            if why
            else f"{name}: fast-forwarded to {UPSTREAM}'s here"
        )
    elif here != on_origin:
        said.append(f"{name}: holds commits {UPSTREAM} lacks here, left as it is")
    return said


def _stopped(build: Build, sign: str) -> str:
    state = build.state
    if state is None:
        return "still running, or cut short: `pacenotes integrate --abort` drops it"
    if state.status != STOPPED:
        return (
            "still running, or cut short: once sure that it does not run, `pacenotes "
            "integrate --continue` goes on, `--abort` drops it"
        )
    item = state.current
    named = numbers.written(item.number, sign)
    name = f"{item.name} ({named})" if item.number else item.name
    lines = [f"stopped at {name}, {state.done} of {len(state.items)} merged"]
    if state.reason:
        lines.append(f"git refuses to merge it: {state.reason}")
    else:
        lines.append(f"to resolve in {build.tree}, then `git add` or `git rm`:")
        lines += [
            f"  {path}: {told}" if (told := state.earlier.get(path)) else f"  {path}"
            for path in state.files
        ]
    lines.append("then `pacenotes integrate --continue`")
    if item.number:
        skip = f"`pacenotes integrate --skip {numbers.written(item.number)}`"
        lines.append(f"or, to leave it out, {skip}")
    lines.append("or, to drop the build, `pacenotes integrate --abort`")
    return "\n".join(lines)


def _report(build: Build, mode: Contribution, sign: str) -> int:
    """Where the build stands: 1 when it waits on a conflict."""
    state = build.under_way()
    if state.status != BUILT:
        print(_stopped(build, sign))
        return 1
    print(f"built, {state.at[:12]}: {UPSTREAM} at {state.base[:12]}, then")
    for item in state.merged:
        named = numbers.written(item.number, sign)
        name = f"{named} {item.name}" if item.number else item.name
        print(f"  {name} at {item.commit[:12]}")
    for number in sorted(state.skipped):
        print(
            f"  {numbers.written(number, sign)} left out by --skip, or stacked on one "
            f"that is"
        )
    kept = [item.number for item in state.merged]
    for line in _shared(
        state.shares, kept, state.skipped, lambda n: numbers.written(n, sign)
    ):
        print(f"  {line}")
    print(
        f"{mode.integration} is as it was: test the build in {build.tree}, then "
        f"`pacenotes integrate --push`"
    )
    return 0


def _unchanged(tip: str, state: State, into: str, cwd: Path) -> bool:
    if not tip:
        return False
    built = integration.chain(tip, state.base, into, cwd)
    left = [
        item
        for item in state.items
        if not item.number or built.left_out.get(item.number) != item.commit
    ]
    return built.whole and (built.base, built.items) == (state.base, left)


def _start(args: argparse.Namespace, host: Host, mode: Contribution, main: Path) -> int:
    sign, into = host.words.sign, mode.integration
    build = Build(main, into, mode.branch, sign)
    ready = build.state
    if build.started and (ready is None or ready.status != BUILT):
        raise git.GitError(f"a build is under way\n{_stopped(build, sign)}")
    given = _accepted(args.accept or [])
    default = host.settings().default_branch
    _check_names(mode, {default}, main)
    fork = integration.read_fork([into, mode.branch], main)
    _check_names(mode, {default, fork.default}, main)
    mine, others, excluded, said = _requests(host, mode, main)
    for number in given:
        if number in excluded or number not in {**mine, **others}:
            raise git.GitError(
                f"--accept {numbers.written(number)}: {_named(number, host)} is none "
                f"of the open ones that go in, yours or named by contribution.include"
            )
    up = git.upstream(default, main)
    pulls = {
        number: pull if number < 0 or pull.base != default else replace(pull, base="")
        for number, pull in {**mine, **others, **excluded}.items()
    }
    refs = {number: host.head_ref(number) for number in pulls if number > 0}
    heads = integration.fetch_heads(refs, main) | integration.fetch_local(
        {number: pull.head for number, pull in pulls.items() if number < 0}, main
    )
    lease, here = fork.tips.get(into, ""), git.tip(f"refs/heads/{into}", main)
    before, merged = {}, list(ready.items) if ready else []
    if lease or here:
        kept = integration.chain(lease or here, up, into, main)
        before = {item.number: item.commit for item in kept.items} | kept.left_out
        merged += kept.items
    if ready:
        before |= {item.number: item.commit for item in ready.items} | ready.skipped
    moved = integration.renumbered(merged, pulls, mine)
    before |= {now: before[was] for was, now in moved.items() if now not in before}
    names = {pull.base for pull in pulls.values() if pull.base}
    targets = integration.fetch_targets(names, main)
    going = {n: pull for n, pull in mine.items() if n not in excluded}
    taken, asked = _taken(host, going, others, heads, before, given, up, main)
    own = integration.own_tip(mode.branch, fork.tips.get(mode.branch, ""), main)
    found = [tip for tip in (lease, here, own) if tip]
    said = [*follow_default(fork, up, found, main), *said, *asked]
    state, told = _plan(host, pulls, mine, excluded, taken, heads, up, targets, main)
    said += told
    if own and not git.holds(up, own, main):
        state.items.append(Item(mode.branch, 0, own))
        if own != fork.tips.get(mode.branch):
            said.append(f"{mode.branch}: {ORIGIN} lacks some of its commits, push it")
    for line in said:
        print(line)
    state.lease, state.here, state.moved = lease, here, moved
    known = Known(
        heads=[sha for sha in (up, own, *heads.values()) if sha],
        before=integration.were_at(mode.branch, default, main),
    )
    if _unchanged(lease, state, into, main) and not (
        here not in ("", lease) and build.survey(state, known)[1]
    ):
        if ready and ready.settled and not git.holds(lease, ready.at, main):
            raise git.GitError(
                f"a build is finished in {build.tree} and not pushed, which nothing "
                f"asks for any more: `pacenotes integrate --abort` drops it, with what "
                f"was resolved in it: {', '.join(dict.fromkeys(ready.settled))}"
            )
        build.untouched()
        build.drop()
        why = integration.move(into, lease, main) if here else ""
        print(f"{into}: nothing changed, nothing to build")
        if why:
            print(f"{into}: not moved here to {ORIGIN}'s, {why}")
        return 0
    if ready and _same(ready, state):
        print("nothing changed since that build")
    elif ready and not given and not _fixed(ready, state):
        raise git.GitError(
            f"a build is finished in {build.tree} and not pushed, maybe one being "
            f"tested; what it would hold has changed since. `pacenotes integrate "
            f"--push` puts it in place, `--abort` drops it: build again after"
        )
    else:
        build.start(state, known)
    return _report(build, mode, sign)


def _same(ready: State, state: State) -> bool:
    return (ready.base, ready.lease, ready.here) == (
        state.base,
        state.lease,
        state.here,
    ) and ready.items == [
        i for i in state.items if ready.skipped.get(i.number) != i.commit
    ]


def _fixed(ready: State, state: State) -> bool:
    """Whether that finished build may be replaced: what is kept on the fork, its own
    branch or the local change requests, has other commits, as one that fixes what its
    tests found, or it can no longer be pushed."""
    if (ready.lease, ready.here) != (state.lease, state.here):
        return True
    own, now = [
        [
            i
            for i in s.items
            if i.number <= 0 and ready.skipped.get(i.number) != i.commit
        ]
        for s in (ready, state)
    ]
    return own != now


def _move_default(commit: str, host: Host, mode: Contribution, main: Path) -> int:
    into = mode.integration
    if Build(main, into, mode.branch, host.words.sign).started:
        raise git.GitError("a build is under way: `pacenotes integrate --abort` first")
    if not FULL.fullmatch(commit):
        raise git.GitError(f"--move-default {commit}: the commit by its full sha")
    default = host.settings().default_branch
    up = git.upstream(default, main)
    fork = integration.read_fork([into], main)
    _check_names(mode, {default, fork.default}, main)
    name = fork.default
    if not name:
        raise git.GitError(f"{ORIGIN} names no default branch")
    on_origin, here = fork.tips[name], git.tip(f"refs/heads/{name}", main)
    if git.holds(up, on_origin, main):
        print(f"{name}: holds nothing {UPSTREAM} lacks, `pacenotes integrate` moves it")
        return 0
    if commit != on_origin:
        raise git.GitError(
            f"{name} is at {on_origin} on {ORIGIN}, not at the commit approved: left "
            f"as it is"
        )
    if here and not (git.holds(on_origin, here, main) or git.holds(up, here, main)):
        raise git.GitError(
            f"{name} holds commits here that {ORIGIN}'s lacks: left as it is, push "
            f"them or take them to a branch of their own"
        )
    if not (fork.tips.get(into) or git.tip(f"refs/heads/{into}", main)):
        integration.push_over(into, commit, "", main)
        integration.move(into, commit, main)
        print(f"{into}: created from {name}, at {commit[:12]}")
    integration.push_over(name, up, on_origin, main)
    print(f"{name}: reset to {UPSTREAM}'s on {ORIGIN}, it was at {commit}")
    if here:
        why = integration.move(name, up, main)
        print(f"{name}: {f'not moved here, {why}' if why else 'reset here too'}")
    return 0


def run(args: argparse.Namespace, host: Host) -> int:
    mode = contribution.needed(Path.cwd())
    main = git.main_checkout(Path.cwd())
    if args.move_default is not None:
        return _move_default(args.move_default, host, mode, main)
    acts = args.resume or args.skip is not None or args.abort or args.push
    if not acts:
        return _start(args, host, mode, main)
    sign = host.words.sign
    build = Build(main, mode.integration, mode.branch, sign)
    if args.abort:
        build.drop()
        print(f"no build is kept, {mode.integration} is as it was")
        return 0
    if args.push:
        state = build.under_way()
        why = build.push()
        print(f"{mode.integration}: replaced on {ORIGIN}, now at {state.at[:12]}")
        if why:
            print(
                f"{mode.integration}: not moved here, {why}; once settled, "
                f"`pacenotes integrate` moves it"
            )
        return 0
    if args.resume:
        build.resume()
    else:
        number = numbers.given(args.skip)
        if number is None:
            raise git.GitError(f"--skip {args.skip}: N, or local-N")
        build.skip(number)
    return _report(build, mode, sign)
