"""What waits on the user upstream, in contribution mode, read from the host each time:
see `following`."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path

from pacenotes import config, contribution, following
from pacenotes.contribution import Contribution
from pacenotes.following import Request, moment, plain
from pacenotes.host import DISCUSSIONS, OPEN, TOPICS, Discussion, Host, HostError, need
from pacenotes.inputs import InputError
from pacenotes.store import now

AT_ONCE = 8
MARGIN = timedelta(minutes=10)
"""How far this machine's clock may be ahead of the host's, or the host's search behind
what it holds, without a pass missing what came between two."""


@dataclass
class Found:
    """What a pass found: the requests, the discussions that ended, those that could
    not be read, each with why, and whether who maintains upstream is known."""

    requests: list[Request] = field(default_factory=list)
    ended: list[Discussion] = field(default_factory=list)
    unread: list[tuple[str, str]] = field(default_factory=list)
    maintainers_known: bool = True


def mode_of(host: Host, why: str) -> Contribution:
    """What the checkout contributes to; refused by name for issues in files."""
    cwd = Path.cwd()
    if config.of_repository(config.checkout(None)).get("host") == "files":
        need(host, DISCUSSIONS, why)
    return contribution.needed(cwd)


def _since(given: str | None) -> str:
    if not given:
        return ""
    try:
        return _written(datetime.fromisoformat(given))
    except (ValueError, OverflowError):
        raise InputError(
            f"--since {given}: a time as 2026-01-31T09:00:00Z is needed"
        ) from None


def _written(when: datetime) -> str:
    return when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _name(host: Host, number: int, change_request: bool, topic: bool = False) -> str:
    if topic:
        return f"discussion #{number}"
    return host.words.of(number) if change_request else f"#{number}"


def _look(host: Host, mode: Contribution, since: str) -> Found:
    asked = dict.fromkeys(host.followed(since))
    asked |= dict.fromkeys((number, True) for number in mode.include)
    reads = [(_name(host, *one), partial(host.discussion, *one)) for one in asked]
    found = Found()
    if TOPICS not in host.lacks:
        try:
            reads += [
                (_name(host, number, False, True), partial(host.topic, number))
                for number in host.topics(since)
            ]
        except HostError as error:
            found.unread.append((TOPICS, str(error)))

    def read(
        one: tuple[str, Callable[[], Discussion]],
    ) -> tuple[Discussion | None, list[Request], list[tuple[str, str]]]:
        """The discussion, the failing checks and the conflict, what is unread."""
        named, asked_for = one
        try:
            there = asked_for()
        except HostError as error:
            return None, [], [(named, str(error))]
        states, unread = following.conflicting(there), []
        if there.conflicts is None:
            unread.append((named, f"{host.name} does not say yet if it conflicts"))
        if there.own and there.change_request and there.state == OPEN:
            try:
                states += following.failing(there, host.checks(there.number) or [])
            except HostError as error:
                unread.append((named, f"its checks: {error}"))
        return there, states, unread

    with ThreadPoolExecutor(AT_ONCE) as pool:
        done = list(pool.map(read, reads))
    followed = []
    for there, states, unread in done:
        found.unread += unread
        if there is None:
            continue
        if there.state != OPEN:
            if not (since and following.is_newer(there.ended, since)):
                continue
            found.ended.append(there)
        followed.append(there)
        found.requests += states
    maintain = following.maintainers(followed)
    for there in followed:
        try:
            found.requests += following.waiting(there, host.has_reacted, maintain)
        except HostError as error:
            named = _name(host, there.number, there.change_request, there.topic)
            found.unread.append((named, str(error)))
    found.requests = following.ordered(
        r for r in found.requests if following.is_newer(r.at, since)
    )
    found.maintainers_known = all(
        remark.maintainer is not None
        for there in followed
        for remarks in (there.remarks, *(thread.remarks for thread in there.threads))
        for remark in remarks
    )
    return found


def _line(text: str) -> str:
    return " ".join(plain(text).split())


def _age(at: str, today: datetime) -> str:
    minutes = max(0, int((today - moment(at)).total_seconds() // 60))
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h" if minutes < 48 * 60 else f"{minutes // 1440} d"


def _request(host: Host, r: Request, today: datetime) -> str:
    who = f"@{r.author}" + (" (maintainer)" if r.maintainer else "")
    facts = [
        _name(host, r.number, r.change_request, r.discussion),
        f"{r.kind}: {r.detail}" if r.detail else r.kind,
        who if r.author else "",
        _age(r.at, today) if r.at else "",
        r.title,
        r.url,
    ]
    return " · ".join(_line(fact) for fact in facts if fact)


def _ended(host: Host, d: Discussion) -> str:
    named = _name(host, d.number, d.change_request, d.topic)
    return " · ".join([named, d.state, _line(d.title), _line(d.url)])


def _as_json(host: Host, found: Found, following_since: str) -> str:
    def clean(fields: dict[str, object]) -> dict[str, object]:
        return {k: plain(v) if isinstance(v, str) else v for k, v in fields.items()}

    return json.dumps(
        {
            "requests": [clean(asdict(r)) for r in found.requests],
            "ended": [
                clean(
                    {
                        "number": d.number,
                        "change_request": d.change_request,
                        "discussion": d.topic,
                        "title": d.title,
                        "url": d.url,
                        "state": d.state,
                        "at": d.ended,
                    }
                )
                for d in found.ended
            ],
            "unread": [clean({"name": name, "why": why}) for name, why in found.unread],
            "next_since": following_since,
            "change_request": host.words.change_request,
        },
        ensure_ascii=False,
    )


def run(args: argparse.Namespace, host: Host) -> int:
    mode = mode_of(host, "`pacenotes follow`")
    since, started = _since(args.since), now()
    sys.stderr.write(
        f"contribution mode: upstream is {mode.upstream}, the fork is {mode.fork}\n"
    )
    found = _look(host, mode, since)
    # What was not read is still to report: the next pass starts where this one did.
    after = since if found.unread else _written(moment(started) - MARGIN)
    if args.json:
        print(_as_json(host, found, after))
    else:
        for request in found.requests:
            print(_request(host, request, moment(started)))
        for ended in found.ended:
            print(_ended(host, ended))
        told = f"next pass: --since {after}" if after else "next pass: the whole again"
        if found.unread:
            print(f"not everything could be read; {told}")
        elif found.requests:
            print(told)
        else:
            print(f"nothing waits on you; {told}")
    for name, why in found.unread:
        sys.stderr.write(f"pacenotes: {name} not read whole, {_line(why)}\n")
    if not found.maintainers_known:
        sys.stderr.write(
            f"pacenotes: {host.name} does not say who maintains upstream: the oldest "
            f"first\n"
        )
    return 1 if found.unread else 0
