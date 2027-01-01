from __future__ import annotations

import argparse
import time

from pacenotes import numbers, review_place
from pacenotes.host import (
    BLOCKED,
    CHANGE_REQUESTS,
    CHECKS,
    FAILED,
    PENDING,
    Check,
    Host,
    HostError,
    need,
)

WAIT = 15
FIRST_TRIES = 20


def _shown(checks: list[Check]) -> str:
    width = max((len(check.state) for check in checks), default=0)
    return "\n".join(
        f"{check.state:<{width}}  {check.name}  {check.url}".rstrip()
        for check in checks
    )


def run(args: argparse.Namespace, host: Host) -> int:
    need(host, CHANGE_REQUESTS, "checks")
    if args.number < 0 and not args.change_request:
        raise HostError(
            f"{numbers.written(args.number)} is a {host.words.change_request}: "
            f"give it with --pr"
        )
    pull = (
        host.change_request(args.number)
        if args.change_request
        else review_place.pull_request(args.number, host.issue(args.number), host)
    )
    if pull is None:
        raise HostError(f"#{args.number} has no {host.words.change_request}")
    if CHECKS in host.lacks:
        print(
            f"{host.words.of(pull.number)}: {host.name} runs no {CHECKS}: run the "
            f"tests where the change is built"
        )
        return 0
    checks = host.checks(pull.number)
    tries = 1
    while args.watch and (
        any(check.state == PENDING for check in checks or [])
        or (not checks and tries < FIRST_TRIES)
    ):
        time.sleep(WAIT)
        checks = host.checks(pull.number)
        tries += 1
    if checks == [] and args.watch:
        print(
            f"{host.words.of(pull.number)}: no check on its last commit after "
            f"{FIRST_TRIES * WAIT // 60} minutes: the repository runs none"
        )
        return 0
    if not checks:
        print(f"{host.words.of(pull.number)}: no check on its last commit yet")
        return 1
    print(_shown(checks))
    states = {check.state for check in checks}
    held = sorted(states & {BLOCKED, FAILED, PENDING})
    print(
        f"{host.words.of(pull.number)}: "
        + (
            f"{len(checks)} check(s), {', '.join(held)} left"
            if held
            else f"{len(checks)} check(s), none failed nor pending"
        )
    )
    return 1 if held else 0
