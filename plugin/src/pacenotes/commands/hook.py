from __future__ import annotations

import argparse
import json
import os
import sys
from typing import TYPE_CHECKING

from pacenotes import status_block

if TYPE_CHECKING:
    from pacenotes.host import Host


def run(args: argparse.Namespace, host: Host) -> int:
    return answer(args.event)


def answer(name: str) -> int:
    """A hook never breaks the session it runs in: any error prints nothing. Its JSON
    is ASCII, whatever the encoding of stdout."""
    try:
        event = json.loads(sys.stdin.read())
        if not isinstance(event, dict):
            return 0
        told = getattr(status_block, name.replace("-", "_"))(event, os.environ)
        if told:
            sys.stdout.write(json.dumps(told))
    except Exception:
        return 0
    return 0
