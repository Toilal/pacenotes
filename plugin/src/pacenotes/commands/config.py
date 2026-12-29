from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from pacenotes.config import (
    BY_NAME,
    KEYS,
    MODEL_ALLOWED,
    Config,
    ConfigError,
    at,
    checkout,
    of_contribution,
    of_repository,
)
from pacenotes.host import Host
from pacenotes.models import model


def _shown(value: Any) -> str:
    return json.dumps(value) if not isinstance(value, str) else value


REPOSITORY_KEYS = ("host", "base_branch")


def run(args: argparse.Namespace, host: Host) -> int:
    root = checkout(args.repo)
    in_force = at(root)
    repository = of_repository(root)
    contributing = of_contribution(root)

    def of(name: str) -> Config:
        if name.startswith("contribution."):
            return contributing
        return repository if name in REPOSITORY_KEYS else in_force

    refused: list[str] = []

    def value(name: str) -> Any:
        """A model for the assistant running the command, as the steps name it; one
        it does not run is said, the other keys still shown."""
        if BY_NAME[name].allowed != MODEL_ALLOWED:
            return of(name).get(name)
        try:
            chosen = model(of(name), name, args.assistant)
        except ConfigError as error:
            refused.append(name)
            sys.stderr.write(f"pacenotes: {error}\n")
            return None
        if chosen.why:
            sys.stderr.write(f"pacenotes: {name}: {chosen.why}\n")
        return chosen.name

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
                        "value": value(name),
                        "source": of(name).source(name),
                        **(
                            {"ignored": of(name).ignored[name]}
                            if name in of(name).ignored
                            else {}
                        ),
                    }
                    for name in names
                },
                indent=2,
            )
        )
        return 1 if refused else 0
    if args.key in BY_NAME:
        print(_shown(value(args.key)))
        return 1 if refused else 0
    width = max(map(len, names))
    values = {name: _shown(value(name)) for name in names}
    value_width = max(map(len, values.values()))
    for name in names:
        line = f"{name.ljust(width)}  {values[name].ljust(value_width)}  "
        shown = of(name)
        line += shown.source(name)
        if name in shown.ignored:
            line += (
                f" (not read from {shown.ignored[name]}: only a personal file sets it)"
            )
        print(line)
    return 1 if refused else 0
