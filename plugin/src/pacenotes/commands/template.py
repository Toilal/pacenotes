from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pacenotes.templates import body_for


def run(args: argparse.Namespace) -> int:
    body, labels, source = body_for(args.kind, args.lang, Path.cwd())
    if args.output:
        Path(args.output).write_text(body, encoding="utf-8")
    else:
        sys.stdout.write(body)
    sys.stderr.write(f"template: {source}\nlabels: {','.join(labels)}\n")
    return 0
