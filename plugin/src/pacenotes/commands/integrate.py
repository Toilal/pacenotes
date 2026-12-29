"""The fork's integration branch, rebuilt and then replaced: see `integration`."""

from __future__ import annotations

import argparse
import re
from dataclasses import replace
from pathlib import Path

from pacenotes import contribution, git, integration
from pacenotes.contribution import ORIGIN, UPSTREAM, Contribution
from pacenotes.host import OPEN, ChangeRequest, Host
from pacenotes.integration import (
    BUILT,
    STOPPED,
    Branch,
    Build,
    Fork,
    Item,
    Known,
    State,
)

FULL = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
ACCEPT = re.compile(rf"#?(\d+)@({FULL.pattern})")
SHOWN = 10


def _accepted(given: list[str]) -> dict[int, str]:
    found = {}
    for one in given:
        told = ACCEPT.fullmatch(one)
        if not told:
            raise git.GitError(
                f"--accept {one}: N@COMMIT, the commit by its full sha, as shown"
            )
        found[int(told[1])] = told[2]
    return found


def _check_names(mode: Contribution, defaults: set[str], cwd: Path) -> None:
    into, own = mode.integration, mode.branch
    for name in (into, own):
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


def _requests(
    host: Host, mode: Contribution
) -> tuple[Requests, Requests, Requests, list[str]]:
    """The user's own open change requests, those of others to include, those excluded,
    and what is said of those left out."""
    mine = {pull.number: pull for pull in host.my_change_requests()}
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
    excluded = {n: mine.get(n) or host.change_request(n) for n in mode.exclude}
    excluded = {n: pull for n, pull in excluded.items() if pull.state == OPEN}
    kept = {n: pull for n, pull in mine.items() if n not in mode.exclude}
    return kept, others, excluded, said


def _plan(
    host: Host,
    mine: Requests,
    others: Requests,
    excluded: Requests,
    taken: dict[int, str],
    heads: dict[int, str],
    starts: list[str],
    main: Path,
) -> tuple[list[Item], dict[int, list[int]], list[str]]:
    """The change requests to merge, in order, each `taken` at its commit, what each is
    stacked on, and what is said of those left out for what they bring: changes of one
    that is, or of someone else's not accepted. `starts` is upstream's default branch,
    then its others that change requests target."""

    def lacking(commit: str) -> frozenset[str]:
        return integration.lacking(commit, starts, main)

    def merged(commit: str) -> bool:
        return git.holds(starts[0], commit, main)

    pulls = {
        n: pull
        for n, pull in {**mine, **others, **excluded}.items()
        if not merged(heads[n])
    }
    going = {n for n in pulls if n in taken and not merged(taken[n])}
    at = {n: lacking(taken.get(n, heads[n])) for n in pulls}
    whole = {n: at[n] | lacking(heads[n]) for n in pulls}
    change = git.changes(frozenset().union(*whole.values()), main)
    branches = {
        n: Branch(
            Item(pull.head, n, taken.get(n, heads[n])),
            pull.base,
            frozenset(change[sha] for sha in at[n]),
            frozenset(change[sha] for sha in whole[n]),
        )
        for n, pull in pulls.items()
    }
    owner = integration.owners([*branches.values()])
    under = integration.bases([*branches.values()], owner)
    read = {c for n in others if n in taken and n in pulls for c in branches[n].brings}
    waiting = {pulls[n].head for n in others if n in pulls and n not in taken}
    unsafe = {
        n
        for n in mine
        if n in pulls
        and (
            pulls[n].base in waiting
            or any(owner[c] in others for c in branches[n].brings - read)
        )
    }
    out = integration.with_stacked(unsafe, {n: under[n] for n in mine if n in pulls})
    out |= integration.with_stacked(excluded, under)
    said = [
        f"{host.words.of(n)}: left out, it is stacked on one that is, or on commits "
        f"not accepted"
        for n in sorted(out & going)
    ]
    kept = [n for n in pulls if n in going - out]
    said += [
        f"{host.words.of(n)}: goes in with commits {host.words.of(other)} has too, "
        f"which is left out: they are taken as those of the first opened"
        for n in kept
        for other in sorted(pulls.keys() - {*kept})
        if not branches[n].has <= branches[other].has
        and any(owner[c] == n for c in branches[n].brings & branches[other].has)
    ]
    items = [branches[n].item for n in kept]
    return integration.ordered(items, under), under, said


def _taken(
    host: Host,
    others: Requests,
    heads: dict[int, str],
    before: dict[int, str],
    given: dict[int, str],
    up: str,
    cwd: Path,
) -> tuple[dict[int, str], list[str]]:
    """The commit each change request of someone else goes in at, and what is left to
    accept: the whole change to read, a merge's included, which `git log -p` hides."""
    taken, said = {}, []
    for number, pull in others.items():
        name, head = host.words.of(number), heads[number]
        chosen = given.get(number, "")
        if chosen and not (git.known(chosen, cwd) and git.holds(head, chosen, cwd)):
            raise git.GitError(
                f"--accept {number}@{chosen}: no commit of {name}, now at {head}"
            )
        kept = before.get(number, "")
        chosen = chosen or (kept if kept and git.known(kept, cwd) else "")
        if chosen:
            taken[number] = chosen
        if chosen == head:
            continue
        what = (
            f"new commits since the one accepted, {chosen[:12]}, which is kept: "
            f"`git diff {chosen} {head}`"
            if chosen
            else "someone else's, never accepted, left out: `git diff "
            f"{_left_at(up, head, cwd)} {head}`"
        )
        said.append(
            f"{name} ({pull.url}): {what}; once read, "
            f"`pacenotes integrate --accept {number}@{head}`"
        )
    return taken, said


def _left_at(up: str, head: str, cwd: Path) -> str:
    """Where that branch left upstream's default one, whatever branch it targets."""
    return git.run(["merge-base", up, head], cwd, missing_ok=True).strip() or up


def _follow_default(fork: Fork, up: str, others: list[str], cwd: Path) -> list[str]:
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
    if state is None or state.status != STOPPED:
        return "still running, or cut short: `pacenotes integrate --abort` drops it"
    item = state.current
    name = f"{item.name} ({sign}{item.number})" if item.number else item.name
    lines = [f"stopped at {name}, {state.done} of {len(state.items)} merged"]
    if state.reason:
        lines.append(f"git refuses to merge it: {state.reason}")
    else:
        lines.append(f"to resolve in {build.tree}, then `git add` or `git rm`:")
        lines += [f"  {path}" for path in state.files]
    lines.append("then `pacenotes integrate --continue`")
    if item.number:
        lines.append(f"or, to leave it out, `pacenotes integrate --skip {item.number}`")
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
        name = f"{sign}{item.number} {item.name}" if item.number else item.name
        print(f"  {name} at {item.commit[:12]}")
    for number in sorted(state.skipped):
        print(f"  {sign}{number} left out by --skip, or stacked on one that is")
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
    mine, others, excluded, said = _requests(host, mode)
    for number in given:
        if number not in others:
            raise git.GitError(
                f"--accept {number}: {host.words.of(number)} is none of the open ones "
                f"of someone else that contribution.include names"
            )
    up = git.upstream(default, main)
    fork = integration.read_fork([into, mode.branch], main)
    _check_names(mode, {default, fork.default}, main)
    pulls = {
        number: pull if pull.base != default else replace(pull, base="")
        for number, pull in {**mine, **others, **excluded}.items()
    }
    refs = {number: host.head_ref(number) for number in pulls}
    heads = integration.fetch_heads(refs, main)
    lease, here = fork.tips.get(into, ""), git.tip(f"refs/heads/{into}", main)
    before = {}
    if lease or here:
        kept = integration.chain(lease or here, up, into, main)
        before = {item.number: item.commit for item in kept.items} | kept.left_out
    if ready:
        before |= {item.number: item.commit for item in ready.items} | ready.skipped
    taken, asked = _taken(host, others, heads, before, given, up, main)
    own = integration.own_tip(mode.branch, fork.tips.get(mode.branch, ""), main)
    found = [tip for tip in (lease, here, own) if tip]
    said = [*_follow_default(fork, up, found, main), *said, *asked]
    taken |= {number: heads[number] for number in mine}
    names = {pull.head for pull in pulls.values()}
    targets = {pull.base for pull in pulls.values() if pull.base} - names
    starts = [up, *integration.fetch_targets(targets, main)]
    items, under, told = _plan(
        host,
        {n: pulls[n] for n in mine},
        {n: pulls[n] for n in others},
        {n: pulls[n] for n in excluded},
        taken,
        heads,
        starts,
        main,
    )
    said += told
    if own and not git.holds(up, own, main):
        items.append(Item(mode.branch, 0, own))
        if own != fork.tips.get(mode.branch):
            said.append(f"{mode.branch}: {ORIGIN} lacks some of its commits, push it")
    for line in said:
        print(line)
    state = State(base=up, lease=lease, here=here, items=items, under=under)
    known = Known(
        heads=[sha for sha in (up, own, *heads.values()) if sha],
        before=integration.were_at(mode.branch, default, main),
    )
    if _unchanged(lease, state, into, main) and not (
        here not in ("", lease) and build.survey(state, known)[1]
    ):
        build.untouched()
        build.drop()
        why = integration.move(into, lease, main) if here else ""
        print(f"{into}: nothing changed, nothing to build")
        if why:
            print(f"{into}: not moved here to {ORIGIN}'s, {why}")
        return 0
    if ready and _same(ready, state):
        print("nothing changed since that build")
    elif ready and not given and (ready.lease, ready.here) == (lease, here):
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
            f"them or take them to {mode.branch}"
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
    mode = contribution.at(Path.cwd())
    if mode is None:
        raise git.GitError(
            f"not in contribution mode: this checkout has no `{UPSTREAM}` remote its "
            f"`{ORIGIN}` is a fork of, or `contribution.enabled` is false; nothing was "
            f"changed"
        )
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
        why = build.replace()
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
        build.skip(args.skip)
    return _report(build, mode, sign)
