"""The base branch a change that needs several change requests starts from: see
`stack`. Its name alone goes to stdout."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from functools import cache
from pathlib import Path

from pacenotes import contribution, git, integration, local, numbers
from pacenotes.contribution import ORIGIN, UPSTREAM, Contribution
from pacenotes.host import MERGED, OPEN, ChangeRequest, Host, HostError
from pacenotes.integration import BUILT, STOPPED, Item, State
from pacenotes.stack import (
    COMMAND,
    Asked,
    BaseBuild,
    alone,
    gathered,
    heads,
    known,
    listed,
    made_from,
    to_move,
    up_to_date,
)


def _say(line: str) -> None:
    sys.stderr.write(f"{line}\n")


def _named(number: int, host: Host) -> str:
    return numbers.written(number) if number < 0 else host.words.of(number)


def _numbers(given: list[str]) -> list[int]:
    found = []
    for text in given:
        number = numbers.given(text)
        if number is None:
            raise git.GitError(numbers.no_request(text))
        found.append(number)
    return [*dict.fromkeys(found)]


def _opened(
    given: list[int], default: str, host: Host, mode: Contribution, main: Path
) -> dict[int, ChangeRequest]:
    """Those still open, each one the user's; what upstream's default branch has the
    code of is said and left out."""
    mine = {pull.number: pull for pull in host.my_change_requests()}
    if any(number < 0 for number in given):
        mine |= local.of_fork(host, mode, main)
    found, wrong = {}, []
    for number in given:
        name = _named(number, host)
        if number in mine:
            if mine[number].from_fork:
                wrong.append(f"{name}: its branch is not on {ORIGIN}")
            found[number] = mine[number]
            continue
        pull = host.change_request(number)
        if pull.state == OPEN:
            wrong.append(
                f"{name}: not one kept on the fork alone by you; proposed upstream "
                f"since, it has a number there"
                if number < 0
                else f"{name}: someone else's, a change that needs it waits until "
                f"{UPSTREAM} merges it"
            )
        elif number < 0:
            wrong.append(f"{name}: {pull.state} on the fork, {UPSTREAM} lacks its code")
        elif pull.state != MERGED:
            wrong.append(f"{name}: {pull.state} without being merged")
        elif pull.base != default:
            wrong.append(f"{name}: merged into {pull.base}, not into {default}")
        else:
            _say(f"{name}: merged, {UPSTREAM}/{default} has its code")
    if wrong:
        raise git.GitError(
            "\n".join([*wrong, "nothing was changed: give only those still needed"])
        )
    return found


def _now(host: Host, mode: Contribution, main: Path) -> Callable[[int], int | None]:
    """What tells the number a change request has now, None once it is over. One the
    host does not know is left as it is."""

    @cache
    def mine() -> dict[int, ChangeRequest]:
        shown = {pull.number: pull for pull in host.my_change_requests()}
        return shown | local.of_fork(host, mode, main)

    @cache
    def now(number: int) -> int | None:
        if number in mine():
            return number
        try:
            pull = host.change_request(number)
        except HostError:
            return number
        again = (
            other.number
            for other in mine().values()
            if other.number * number < 0 and other.head == pull.head
        )
        if pull.state != MERGED and (found := next(again, None)):
            return found
        return number if pull.state == OPEN else None

    return now


def _items(pulls: dict[int, ChangeRequest], host: Host, main: Path) -> list[Item]:
    """Each at the last commit of its branch on origin."""
    refs = {number: f"refs/heads/{pull.head}" for number, pull in pulls.items()}
    tips = integration.read({*refs.values()}, ORIGIN, main)
    gone = [_named(number, host) for number, ref in refs.items() if ref not in tips]
    if gone:
        raise git.GitError(f"{', '.join(gone)}: no such branch on {ORIGIN}")
    return [
        Item(pulls[number].head, number, tips[refs[number]])
        for number in sorted(pulls, key=numbers.place)
    ]


def _stopped(build: BaseBuild, sign: str) -> str:
    state = build.state
    drop = f"`{COMMAND} --abort` drops the build"
    if state is None:
        return f"still running, or cut short: {drop}"
    if state.status == BUILT:
        return (
            f"{build.into}: finished, not moved yet: `{COMMAND} --continue` moves it, "
            f"or says what holds it; {drop}"
        )
    if state.status != STOPPED:
        return f"still running, or cut short: once sure, `{COMMAND} --continue`; {drop}"
    item = state.current
    named = f"{item.name} ({numbers.written(item.number, sign)})"
    at = f"{state.done} of {len(state.items)} merged"
    lines = [f"{build.into}: stopped at {named}, {at}"]
    if state.reason:
        lines.append(f"git refuses to merge it: {state.reason}")
    else:
        lines.append(f"to resolve in {build.tree}, then `git add` or `git rm`:")
        lines += [
            f"  {path}: {told}" if (told := state.earlier.get(path)) else f"  {path}"
            for path in state.files
        ]
    return "\n".join([*lines, f"then `{COMMAND} --continue`; {drop}"])


def _finished(
    build: BaseBuild,
    asked: Asked,
    host: Host,
    mode: Contribution,
    up: str,
    default: str,
) -> int:
    """Puts a finished build in place, or says what it is stopped at."""
    sign, main = host.words.sign, build.main
    state = build.under_way()
    if state.status != BUILT:
        _say(_stopped(build, sign))
        return 1
    if why := build.put():
        _say(f"{build.into}: built, but not moved, {why}")
        _say(
            f"once settled, `{COMMAND} --continue` moves it, `--abort` drops the build"
        )
        return 1
    was = f", it was at {state.here}" if state.here else ""
    _say(f"{build.into}: built, at {state.at}{was}")
    _say(f"  {UPSTREAM}/{default} at {state.base[:12]}")
    for item in state.items:
        named = numbers.written(item.number, sign)
        _say(f"  {named} {item.name} at {item.commit[:12]}")
    return _told(asked, state.items, build.into, mode, up, default, main)


def _told(
    asked: Asked,
    items: list[Item],
    base: str,
    mode: Contribution,
    up: str,
    default: str,
    main: Path,
) -> int:
    """Prints the base, and what to run for the changes made from an earlier one."""
    here = heads(main)
    apart = {mode.integration, mode.branch}
    changes = made_from(asked, here.get(base, up), apart, up, main)
    moves, by_hand = to_move(changes, base, apart, up, Path.cwd())
    found = known(items, up, default, main)
    only = {name: alone(name, found, up, main) for name in asked.former(main)}
    drops = [f"git branch -D {name}" for name, held in only.items() if not held]
    if moves:
        _say("made from an earlier build, yours to move, in this order:")
    for line in moves:
        _say(f"  {line}")
    if by_hand:
        _say(f"made from an earlier build too, to take onto {base} by hand:")
    for line in by_hand:
        _say(f"  {line}")
    if drops:
        _say(f"no longer used{', once these are moved' if changes else ''}:")
    for line in drops:
        _say(f"  {line}")
    for name, held in only.items():
        if held:
            _say(f"{name}: no longer used, but it holds commits found nowhere else:")
            for line in listed(held, main):
                _say(f"  {line}")
    print(base)
    return 0


def _start(given: list[int], host: Host, mode: Contribution, main: Path) -> int:
    sign, default = host.words.sign, host.settings().default_branch
    under_way = BaseBuild(main, sign)
    if under_way.started:
        raise git.GitError(f"a build is under way\n{_stopped(under_way, sign)}")
    pulls = _opened(given, default, host, mode, main)
    up = git.upstream(default, main)
    now = _now(host, mode, main)
    asked = Asked(frozenset(given), frozenset(pulls), now)
    if not pulls:
        return _told(asked, [], f"{UPSTREAM}/{default}", mode, up, default, main)
    items = _items(pulls, host, main)
    here = git.tip(f"refs/heads/{asked.base}", main)
    state = State(base=up, lease="", here=here, items=items, given=given)
    if up_to_date(here, asked.base, state, main):
        _say(f"{asked.base}: up to date, at {here}")
        return _told(asked, items, asked.base, mode, up, default, main)
    former = asked.former(main)
    parents = {number for name in former for number in gathered(name)}
    state.moved = {n: to for n in parents if (to := now(n)) not in (None, n)}
    build = BaseBuild(main, sign, asked.base, former)
    build.start(state, known(items, up, default, main))
    return _finished(build, asked, host, mode, up, default)


def run(args: argparse.Namespace, host: Host) -> int:
    mode = contribution.needed(Path.cwd())
    main = git.main_checkout(Path.cwd())
    given = _numbers(args.numbers)
    if bool(given) == (args.resume or args.abort):
        raise git.GitError(
            f"{COMMAND} takes the numbers of pull requests, or --continue or --abort "
            f"alone"
        )
    if given:
        return _start(given, host, mode, main)
    build = BaseBuild(main, host.words.sign)
    if args.abort:
        build.drop()
        _say("no build is kept, the base branch is as it was")
        return 0
    state = build.under_way()
    if state.status != BUILT:
        build.resume()
    default = host.settings().default_branch
    opened = frozenset(item.number for item in state.items)
    asked = Asked(frozenset(state.given), opened, _now(host, mode, main))
    return _finished(build, asked, host, mode, state.base, default)
