from __future__ import annotations

import argparse
import json
import os
import sys

from pacenotes import status_block


def run(args: argparse.Namespace) -> int:
    """A hook never breaks the session it runs in: any error prints nothing."""
    try:
        event = json.loads(sys.stdin.read())
        if not isinstance(event, dict):
            return 0
        answer = getattr(status_block, args.event.replace("-", "_"))(event, os.environ)
    except Exception:
        return 0
    if answer:
        sys.stdout.write(json.dumps(answer, ensure_ascii=False))
    return 0
