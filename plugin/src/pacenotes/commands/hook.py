from __future__ import annotations

import argparse
import json
import os
import sys

from pacenotes import status_block
from pacenotes.host import Host


def run(args: argparse.Namespace, host: Host) -> int:
    """A hook never breaks the session it runs in: any error prints nothing. Its JSON
    is ASCII, whatever the encoding of stdout."""
    try:
        event = json.loads(sys.stdin.read())
        if not isinstance(event, dict):
            return 0
        answer = getattr(status_block, args.event.replace("-", "_"))(event, os.environ)
        if answer:
            sys.stdout.write(json.dumps(answer))
    except Exception:
        return 0
    return 0
