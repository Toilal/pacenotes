"""`pacenotes reply`: a text posted upstream as it is given, in contribution mode."""

from __future__ import annotations

import argparse

from pacenotes import inputs
from pacenotes.commands.follow import mode_of
from pacenotes.host import Host
from pacenotes.inputs import InputError


def run(args: argparse.Namespace, host: Host) -> int:
    mode_of(host, "`pacenotes reply`")
    body = inputs.read(args.body, "--body")
    if not body.strip():
        raise InputError(f"--body {args.body}: empty, nothing is posted")
    size = len(body.encode())
    if size > host.comment_limit:
        raise InputError(
            f"--body {args.body}: {size} bytes, {host.name} takes {host.comment_limit}"
        )
    print(
        host.reply(
            args.number,
            body,
            change_request=args.change_request,
            thread=args.thread,
        )
    )
    return 0
