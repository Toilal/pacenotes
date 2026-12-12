from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from pacenotes.config import BY_NAME, KEYS, for_checkout
from pacenotes.host import Host


def _shown(value: Any) -> str:
    return json.dumps(value) if not isinstance(value, str) else value


def run(args: argparse.Namespace, host: Host) -> int:
    config = for_checkout(args.repo)
    names = [
        key.name
        for key in KEYS
        if not args.key or key.name == args.key or key.name.startswith(f"{args.key}.")
    ]
    if not names:
        sys.stderr.write(f"pacenotes: no key {args.key}\n")
        return 1
    if args.json:
        print(
            json.dumps(
                {
                    name: {
                        "value": config.get(name),
                        "source": config.source(name),
                        **(
                            {"ignored": config.ignored[name]}
                            if name in config.ignored
                            else {}
                        ),
                    }
                    for name in names
                },
                indent=2,
            )
        )
        return 0
    if args.key in BY_NAME:
        print(_shown(config.get(args.key)))
        return 0
    width = max(map(len, names))
    values = {name: _shown(config.get(name)) for name in names}
    value_width = max(map(len, values.values()))
    for name in names:
        line = f"{name.ljust(width)}  {values[name].ljust(value_width)}  "
        line += config.source(name)
        if name in config.ignored:
            line += (
                f" (not read from {config.ignored[name]}: only a personal file sets it)"
            )
        print(line)
    return 0
