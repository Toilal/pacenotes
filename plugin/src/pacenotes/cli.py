from __future__ import annotations

import argparse
import importlib
import sys
from collections.abc import Sequence

from pacenotes import __version__

STATUS_CHOICES = ("refine", "ready", "doing", "blocked", "none")
TEMPLATE_KINDS = ("feature", "bug", "tech")


def _add_command(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
    name: str,
    help_text: str,
    repo: argparse.ArgumentParser | None = None,
) -> argparse.ArgumentParser:
    parents = [repo] if repo else []
    parser = sub.add_parser(
        name, help=help_text, description=help_text, parents=parents
    )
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
    templates = _add_command(
        sub,
        "templates",
        "Copy pacenotes' issue templates into this repository, to customize them.",
    )
    templates.add_argument(
        "--lang", default="en", help="the templates' language (default: en)"
    )
    templates.add_argument(
        "--apply", action="store_true", help="write the missing templates"
    )
    templates.add_argument(
        "--force",
        action="store_true",
        help="with --apply, overwrite the ones that differ too",
    )

    template = _add_command(
        sub,
        "template",
        "The body of a new issue: the repository's template, else pacenotes'.",
    )
    template.add_argument("kind", choices=TEMPLATE_KINDS, help="the issue's kind")
    template.add_argument(
        "--lang",
        default="en",
        help="the language of pacenotes' template (default: en)",
    )
    template.add_argument("--output", metavar="FILE", help="write it to FILE")

    section = _add_command(
        sub, "section", "Read or replace a section of an issue, by its anchor.", repo
    )
    section.add_argument("number", type=int, help="the issue's number")
    section.add_argument(
        "id", nargs="?", help="the section (without it: list the sections)"
    )
    section.add_argument(
        "--set", metavar="FILE", help="replace the section's content with FILE's"
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 2
    from pacenotes.gh import GhError
    from pacenotes.sections import SectionError
    from pacenotes.templates import TemplateError

    module = importlib.import_module(f"pacenotes.commands.{args.command}")
    try:
        return int(module.run(args))
    except (GhError, SectionError, TemplateError) as error:
        sys.stderr.write(f"pacenotes: {error}\n")
        return 1
