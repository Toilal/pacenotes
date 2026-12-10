from __future__ import annotations

import argparse
import importlib
import sys
from collections.abc import Sequence

from pacenotes import __version__

STATUS_CHOICES = ("refine", "ready", "doing", "blocked", "none")
TEMPLATE_KINDS = ("feature", "bug", "tech")
PRIORITY_CHOICES = ("P1", "P2", "P3")
SIZE_CHOICES = ("XS", "S", "M", "L", "XL")


def _add_command(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
    name: str,
    help_text: str,
    *parents: argparse.ArgumentParser,
) -> argparse.ArgumentParser:
    parser = sub.add_parser(
        name, help=help_text, description=help_text, parents=list(parents)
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
    lang = argparse.ArgumentParser(add_help=False)
    lang.add_argument(
        "--lang",
        default="en",
        help="the language of pacenotes' templates (default: en)",
    )
    apply = argparse.ArgumentParser(add_help=False)
    apply.add_argument(
        "--apply",
        action="store_true",
        help="make the changes shown (default: show them)",
    )
    fills = argparse.ArgumentParser(add_help=False)
    fills.add_argument(
        "--fill",
        action="append",
        metavar="ID=FILE",
        help="a section's content, from FILE (repeatable)",
    )
    sub = parser.add_subparsers(metavar="COMMAND")

    setup = _add_command(
        sub,
        "setup",
        "Set the repository up: labels, issue templates, and with --adopt the open "
        "issues rewritten on them.",
        repo,
        lang,
        apply,
    )
    setup.add_argument(
        "--adopt",
        action="store_true",
        help="with --apply, rewrite the open issues on their template",
    )
    setup.add_argument(
        "--force", action="store_true", help="overwrite templates that differ"
    )
    setup.add_argument(
        "--no-commit",
        dest="commit",
        action="store_false",
        help="write the templates without committing them",
    )

    labels = _add_command(
        sub, "labels", "Create or update pacenotes' labels in the repository.", repo
    )
    labels.add_argument("--apply", action="store_true", help="make the changes shown")

    templates = _add_command(
        sub,
        "templates",
        "Write pacenotes' issue templates into .github/ISSUE_TEMPLATE/.",
        lang,
        apply,
    )
    templates.add_argument(
        "--force", action="store_true", help="overwrite templates that differ"
    )
    templates.add_argument(
        "--commit", action="store_true", help="commit the templates written"
    )

    adopt = _add_command(
        sub,
        "adopt",
        "Rewrite issues on the template of their kind, their text kept in context.",
        repo,
        lang,
        apply,
    )
    adopt.add_argument("numbers", nargs="*", type=int, help="the issues")
    adopt.add_argument("--all", action="store_true", help="every open issue")
    adopt.add_argument(
        "--kind", choices=TEMPLATE_KINDS, help="the template (default: from the labels)"
    )

    next_ = _add_command(sub, "next", "The open issues to take next, best first.", repo)
    next_.add_argument(
        "--limit", type=int, default=5, help="how many to list (default: 5)"
    )
    next_.add_argument("--json", action="store_true", help="print JSON")

    template = _add_command(
        sub,
        "template",
        "The body of a new issue: the repository's template, else pacenotes'.",
        lang,
    )
    template.add_argument("kind", choices=TEMPLATE_KINDS, help="the issue's kind")
    template.add_argument("--output", metavar="FILE", help="write it to FILE")

    new = _add_command(
        sub, "new", "Open an issue from its template.", repo, lang, fills
    )
    new.add_argument("kind", choices=TEMPLATE_KINDS, help="the template")
    new.add_argument("--title", required=True, help="the issue's title")
    new.add_argument("--priority", choices=PRIORITY_CHOICES)
    new.add_argument("--size", choices=SIZE_CHOICES)
    new.add_argument(
        "--label", action="append", help="another label, an area… (repeatable)"
    )
    new.add_argument("--json", action="store_true", help="print JSON")

    set_ = _add_command(
        sub, "set", "Set an issue's kind, priority, size or status.", repo
    )
    set_.add_argument("number", type=int, help="the issue's number")
    set_.add_argument("--kind", choices=TEMPLATE_KINDS)
    set_.add_argument("--priority", choices=PRIORITY_CHOICES)
    set_.add_argument("--size", choices=SIZE_CHOICES)
    set_.add_argument("--status", choices=STATUS_CHOICES)
    set_.add_argument(
        "--force",
        action="store_true",
        help="set ready even with readiness boxes unticked",
    )

    check = _add_command(sub, "check", "Tick an issue's readiness boxes.", repo)
    check.add_argument("number", type=int, help="the issue's number")
    check.add_argument("items", nargs="*", help="the boxes: context, acceptance…")
    check.add_argument("--all", action="store_true", help="every box")
    check.add_argument("--uncheck", action="store_true", help="untick them instead")
    check.add_argument(
        "--ready",
        action="store_true",
        help="then set status:ready, refused while a box is unticked",
    )

    section = _add_command(
        sub,
        "section",
        "List, print or fill an issue's template sections.",
        repo,
        fills,
    )
    section.add_argument("number", type=int, help="the issue's number")
    section.add_argument("id", nargs="?", help="the section to print")

    show = _add_command(
        sub,
        "show",
        "An issue in one read: its labels decoded, its sections without their "
        "hints, its readiness, its comments.",
        repo,
    )
    show.add_argument("number", type=int, help="the issue's number")
    show.add_argument(
        "--comments",
        choices=("all", "refinement", "none"),
        default="all",
        help="which comments to print (default: all)",
    )
    show.add_argument("--json", action="store_true", help="print JSON")

    refinement = _add_command(
        sub,
        "refinement",
        "Post an issue's refinement comment, or update the one you posted.",
        repo,
    )
    refinement.add_argument("number", type=int, help="the issue's number")
    refinement.add_argument("file", metavar="FILE", help="the comment, in markdown")

    search = _add_command(
        sub, "search", "Issues open or closed matching words: one line each.", repo
    )
    search.add_argument("words", nargs="+", help="what to look for")
    search.add_argument(
        "--limit", type=int, default=10, help="how many to list (default: 10)"
    )
    search.add_argument("--json", action="store_true", help="print JSON")

    pr = _add_command(
        sub,
        "pr",
        "Push the current branch and open its draft pull request closing the "
        "issue, or update it.",
        repo,
    )
    pr.add_argument("number", type=int, help="the issue it closes")
    pr.add_argument("--title", help="the title (default: the issue's)")
    pr.add_argument(
        "--body",
        metavar="FILE",
        help="the description; `Closes #N` is added when missing",
    )

    ac = _add_command(
        sub,
        "ac",
        "An issue's acceptance criteria and where each stands; with criteria named, "
        "mark them verified (--proof), deferred to after deployment (--defer) or "
        "pending again (--reset).",
        repo,
    )
    ac.add_argument("number", type=int, help="the issue")
    ac.add_argument("ids", nargs="*", metavar="AC", help="the criteria: AC-1…")
    ac.add_argument("--proof", help="what proves them: a test, a check, a run")
    ac.add_argument(
        "--defer",
        metavar="HOW",
        help="checkable only once deployed: where, when and how to check them",
    )
    ac.add_argument("--reset", action="store_true", help="pending again")
    ac.add_argument(
        "--format",
        action="store_true",
        help="put the section's lines written by hand in pacenotes' format",
    )
    ac.add_argument("--json", action="store_true", help="print JSON")

    review = _add_command(
        sub,
        "review",
        "A branch's review, kept in one comment of its issue: the passes, their "
        "findings and how each was settled; without an action, where it stands and "
        "what comes next.",
        repo,
    )
    review.add_argument("number", type=int, help="the issue")
    review.add_argument("--json", action="store_true", help="print JSON")
    actions = review.add_subparsers(dest="action", metavar="ACTION")
    # An action's own --repo, suppressed when absent so the review's stays.
    late_repo = argparse.ArgumentParser(add_help=False)
    late_repo.add_argument(
        "--repo", metavar="OWNER/NAME", default=argparse.SUPPRESS, help="as above"
    )
    passed = actions.add_parser(
        "pass",
        parents=[late_repo],
        help="record a pass: the reviewer's findings, as JSON, from FILE",
    )
    passed.add_argument("file", metavar="FILE")
    actions.add_parser(
        "brief",
        parents=[late_repo],
        help="the task of the reviewer of the next pass, fresh context",
    )
    fix = actions.add_parser(
        "fix", parents=[late_repo], help="findings fixed, by a commit"
    )
    fix.add_argument("ids", nargs="+", metavar="ID", help="F1…")
    fix.add_argument("--commit", default="HEAD", help="the fix (default: HEAD)")
    fix.add_argument(
        "--test", help="the test that pins it, required for an important finding"
    )
    dismiss = actions.add_parser(
        "dismiss", parents=[late_repo], help="findings that do not hold"
    )
    dismiss.add_argument("ids", nargs="+", metavar="ID")
    dismiss.add_argument(
        "--reason",
        required=True,
        help="the proof: a test run, the code that rules it out",
    )
    filed = actions.add_parser(
        "file",
        parents=[late_repo],
        help="findings left to another issue (not an important one)",
    )
    filed.add_argument("ids", nargs="+", metavar="ID")
    filed.add_argument("--issue", type=int, required=True, help="that issue")
    skip = actions.add_parser("skip", parents=[late_repo], help="nits not taken")
    skip.add_argument("ids", nargs="+", metavar="ID")
    skip.add_argument("--reason", help="why, if not obvious")

    merge = _add_command(
        sub,
        "merge",
        "Merge the issue's pull request, check the issue closed, remove its status, "
        "delete the branch on origin and pull the main checkout.",
        repo,
    )
    merge.add_argument("number", type=int, help="the issue it closes")
    merge.add_argument(
        "--pr", type=int, help="the pull request (default: the current branch's)"
    )
    merge.add_argument(
        "--force",
        action="store_true",
        help="merge even with acceptance criteria pending or out of format, or "
        "the review not clean",
    )
    merge.add_argument(
        "--method",
        choices=("squash", "rebase", "merge"),
        help="default: the allowed one the base branch's history uses most",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 2
    from pacenotes.acceptance import AcceptanceError
    from pacenotes.gh import GhError
    from pacenotes.git import GitError
    from pacenotes.review import ReviewError
    from pacenotes.sections import SectionError
    from pacenotes.templates import TemplateError

    module = importlib.import_module(f"pacenotes.commands.{args.command}")
    try:
        return int(module.run(args))
    except (
        AcceptanceError,
        GhError,
        GitError,
        ReviewError,
        SectionError,
        TemplateError,
    ) as error:
        sys.stderr.write(f"pacenotes: {error}\n")
        return 1
