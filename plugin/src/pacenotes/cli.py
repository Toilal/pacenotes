from __future__ import annotations

import argparse
import importlib
import sys
from collections.abc import Sequence

from pacenotes import __version__

STATUS_CHOICES = ("refine", "ready", "doing", "blocked", "none")


def _add_command(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
    name: str,
    help_text: str,
    repo: argparse.ArgumentParser,
) -> argparse.ArgumentParser:
    parser = sub.add_parser(name, help=help_text, description=help_text, parents=[repo])
    parser.set_defaults(command=name)
    return parser


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pacenotes",
        description="A repository's GitHub issues as the database of its development.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    repo = argparse.ArgumentParser(add_help=False)
    repo.add_argument(
        "--repo",
        metavar="OWNER/NAME",
        help="the repository (default: the one gh finds from the current directory)",
    )
    sub = parser.add_subparsers(metavar="COMMAND")

    labels = _add_command(
        sub, "labels", "Compare the repository's labels with pacenotes' own.", repo
    )
    labels.add_argument(
        "--apply",
        action="store_true",
        help="create the missing labels and update the ones that differ",
    )

    next_ = _add_command(sub, "next", "The open issues to take next, best first.", repo)
    next_.add_argument(
        "--limit", type=int, default=5, help="how many to list (default: 5)"
    )
    next_.add_argument("--json", action="store_true", help="print JSON")

    status = _add_command(sub, "status", "Set where an issue stands.", repo)
    status.add_argument("number", type=int, help="the issue's number")
    status.add_argument(
        "status",
        choices=STATUS_CHOICES,
        help="refine, ready, doing, blocked, or none to remove it",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 2
    from pacenotes.gh import GhError

    module = importlib.import_module(f"pacenotes.commands.{args.command}")
    try:
        return int(module.run(args))
    except GhError as error:
        sys.stderr.write(f"pacenotes: {error}\n")
        return 1
