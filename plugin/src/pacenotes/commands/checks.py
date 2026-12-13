from __future__ import annotations

import argparse
import time

from pacenotes import review_place
from pacenotes.host import (
    CHANGE_REQUESTS,
    FAILED,
    PENDING,
    Check,
    Host,
    HostError,
    need,
)

WAIT = 15


def _shown(checks: list[Check]) -> str:
    width = max((len(check.state) for check in checks), default=0)
    return "\n".join(
        f"{check.state:<{width}}  {check.name}  {check.url}".rstrip()
        for check in checks
    )


def run(args: argparse.Namespace, host: Host) -> int:
    need(host, CHANGE_REQUESTS, "checks")
    item = host.issue(args.number)
    pull = review_place.pull_request(args.number, item, host)
    if pull is None:
        raise HostError(f"#{args.number} has no {host.words.change_request}")
    checks = host.checks(pull.number)
    while args.watch and any(check.state == PENDING for check in checks):
        time.sleep(WAIT)
        checks = host.checks(pull.number)
    if checks:
        print(_shown(checks))
    states = {check.state for check in checks}
    held = sorted(states & {FAILED, PENDING})
    print(
        f"{host.words.of(pull.number)}: "
        + (
            f"{len(checks)} check(s), {', '.join(held)} left"
            if held
            else f"{len(checks)} check(s), none failed nor pending"
        )
    )
    return 1 if held else 0
