from __future__ import annotations

import argparse
import importlib
import io
import sys
from collections.abc import Sequence
from pathlib import Path

from pacenotes import __version__

STATUS_CHOICES = ("refine", "ready", "doing", "blocked", "none")
TEMPLATE_KINDS = ("feature", "bug", "tech")
PRIORITY_CHOICES = ("high", "medium", "low")
SIZE_CHOICES = ("XS", "S", "M", "L", "XL")
CLOSE_CHOICES = ("done", "turned-down", "duplicate")
HOOK_EVENTS = ("session-start", "stop")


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


def _issue(text: str) -> int:
    """An issue's number, `local#3` for one that only the fork has."""
    from pacenotes import numbers

    found = numbers.issue_given(text)
    if found is None:
        raise argparse.ArgumentTypeError(numbers.no_issue(text))
    return found


def _told(args: argparse.Namespace) -> None:
    """Reads the numbers that are an issue's or, with --pr, a pull request's."""
    from pacenotes import numbers
    from pacenotes.host import HostError

    def read(text: str) -> int:
        request = args.change_request
        found = (numbers.given if request else numbers.issue_given)(text)
        if found is None:
            raise HostError(
                numbers.no_request(text) if request else numbers.no_issue(text)
            )
        return found

    if args.command == "branch":
        args.numbers = [read(text) for text in args.numbers]
    elif args.number is not None:
        args.number = read(args.number)


def _of_the_fork(args: argparse.Namespace) -> list[int]:
    """The issues given that only a fork has, to a command that reads them there."""
    if args.command in ("prototype", "decisions", "reply"):
        return []
    asked = vars(args)
    given = [*(asked.get("blocked_by") or []), *(asked.get("not_blocked_by") or [])]
    if not asked.get("change_request"):
        given += [asked.get("number"), *(asked.get("numbers") or [])]
    return [n for n in [*given, asked.get("issue")] if isinstance(n, int) and n < 0]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pacenotes",
        description="A repository's issues as the database of its development.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "--assistant",
        choices=("claude", "codex"),
        default="claude",
        help="the assistant running the command, whose models it names (default: "
        "claude)",
    )
    repo = argparse.ArgumentParser(add_help=False)
    repo.add_argument(
        "--repo",
        metavar="OWNER/NAME",
        help="the repository, a GitLab project by its full path (default: the "
        "checkout's)",
    )
    lang = argparse.ArgumentParser(add_help=False)
    lang.add_argument(
        "--lang",
        help="the language of pacenotes' templates (default: that of the "
        "repository's own, else en)",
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
        "Set the repository up: labels, templates, and with --adopt the open "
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
        "--map",
        action="append",
        metavar="OLD=NEW",
        help="give pacenotes' label NEW to the open issues carrying the repository's "
        "OLD, which they keep (repeatable)",
    )
    setup.add_argument(
        "--force", action="store_true", help="overwrite templates that differ"
    )
    setup.add_argument(
        "--files",
        action="store_true",
        help="keep the issues as Markdown files in .pacenotes/store, with no "
        "issue tracker, whatever the remote",
    )
    setup.add_argument(
        "--org",
        action="store_true",
        help="set up the organization that owns the repository: the labels in each "
        "repository, the templates once where it shares them from",
    )
    setup.add_argument(
        "--only",
        nargs="+",
        metavar="NAME",
        help="with --org, these repositories alone, by name",
    )
    setup.add_argument(
        "--except",
        dest="excluding",
        nargs="+",
        metavar="NAME",
        help="with --org, all the repositories but these, by name",
    )
    setup.add_argument(
        "--no-commit",
        dest="commit",
        action="store_false",
        help="write the templates without committing them",
    )

    _add_command(
        sub,
        "labels",
        "pacenotes' labels and what each means, against the repository's.",
        repo,
    )

    adopt = _add_command(
        sub,
        "adopt",
        "Rewrite issues on the template of their kind, their text kept in context.",
        repo,
        lang,
        apply,
    )
    adopt.add_argument("numbers", nargs="*", type=_issue, help="the issues")
    adopt.add_argument("--all", action="store_true", help="every open issue")
    adopt.add_argument(
        "--kind", choices=TEMPLATE_KINDS, help="the template (default: from the labels)"
    )

    next_ = _add_command(
        sub,
        "next",
        "The open issues to take next, best first; or when each issue of a series "
        "starts.",
        repo,
    )
    next_.add_argument(
        "numbers",
        nargs="*",
        type=_issue,
        metavar="N",
        help="the issues of a series, in their order: when each starts",
    )
    next_.add_argument(
        "--limit", type=int, help="how many to list (default: next.limit, 5)"
    )
    next_.add_argument("--json", action="store_true", help="print JSON")

    template = _add_command(
        sub,
        "template",
        "The body of a new issue or pull request: the repository's template, else "
        "pacenotes'.",
        lang,
    )
    template.add_argument(
        "kind",
        choices=(*TEMPLATE_KINDS, "pr"),
        help="the issue's kind, or pr for a pull request",
    )

    new = _add_command(
        sub, "new", "Open an issue from its template.", repo, lang, fills
    )
    new.add_argument("kind", choices=TEMPLATE_KINDS, help="the template")
    new.add_argument("--title", required=True, help="the issue's title")
    new.add_argument(
        "--body",
        metavar="FILE",
        help="the whole text, for an upstream that does not use pacenotes",
    )
    new.add_argument("--priority", choices=PRIORITY_CHOICES)
    new.add_argument("--size", choices=SIZE_CHOICES)
    new.add_argument(
        "--label", action="append", help="another label, an area… (repeatable)"
    )
    new.add_argument(
        "--local",
        action="store_true",
        help="in contribution mode, open it on the fork alone, as local#N, nothing "
        "written upstream",
    )
    new.add_argument(
        "--blocked-by",
        type=_issue,
        nargs="+",
        metavar="NUMBER",
        help="the issues it waits on",
    )
    new.add_argument("--json", action="store_true", help="print JSON")

    of_request = argparse.ArgumentParser(add_help=False)
    of_request.add_argument(
        "--pr",
        dest="change_request",
        action="store_true",
        help="the number is that of a pull request, which may close no issue",
    )

    set_ = _add_command(
        sub,
        "set",
        "Set an issue's kind, priority, size, status or the issues it waits on.",
        repo,
    )
    set_.add_argument("number", type=_issue, help="the issue's number")
    set_.add_argument("--kind", choices=TEMPLATE_KINDS)
    set_.add_argument("--priority", choices=PRIORITY_CHOICES)
    set_.add_argument("--size", choices=SIZE_CHOICES)
    set_.add_argument("--status", choices=STATUS_CHOICES)
    set_.add_argument(
        "--force",
        action="store_true",
        help="set ready even with readiness boxes unticked",
    )
    set_.add_argument("--title", help="the title of an issue of the fork alone")
    ends = set_.add_mutually_exclusive_group()
    ends.add_argument(
        "--close",
        choices=CLOSE_CHOICES,
        help="close an issue of the fork alone, and say why",
    )
    ends.add_argument(
        "--reopen", action="store_true", help="open an issue of the fork alone again"
    )
    set_.add_argument(
        "--blocked-by",
        type=_issue,
        nargs="+",
        metavar="NUMBER",
        help="issues it waits on, linked on GitHub",
    )
    set_.add_argument(
        "--not-blocked-by",
        type=_issue,
        nargs="+",
        metavar="NUMBER",
        help="issues it no longer waits on",
    )
    set_.add_argument(
        "--local",
        action=argparse.BooleanOptionalAction,
        help="in contribution mode, keep its work on the fork, nothing of it shown "
        "upstream, or no longer",
    )

    link = _add_command(
        sub,
        "link",
        "Put the links to the code in what an issue and its review already say.",
        repo,
    )
    link.add_argument("number", type=_issue, help="the issue's number")

    check = _add_command(sub, "check", "Tick an issue's readiness boxes.", repo)
    check.add_argument("number", type=_issue, help="the issue's number")
    check.add_argument("items", nargs="*", help="the boxes: context, acceptance…")
    check.add_argument("--all", action="store_true", help="every box")
    check.add_argument("--uncheck", action="store_true", help="untick them instead")
    check.add_argument(
        "--ready",
        action="store_true",
        help="then set status:ready, refused while a box is unticked",
    )

    seal = _add_command(
        sub,
        "seal",
        "Seal an issue's acceptance criteria as they are: those changed since keep "
        "it from being merged until sealed again.",
        repo,
    )
    seal.add_argument("number", type=_issue, help="the issue's number")

    section = _add_command(
        sub,
        "section",
        "List, print or fill an issue's template sections.",
        repo,
        fills,
    )
    section.add_argument("number", type=_issue, help="the issue's number")
    section.add_argument("id", nargs="?", help="the section to print")

    show = _add_command(
        sub,
        "show",
        "An issue in one read: its labels decoded, its sections without their "
        "hints, its readiness, its pull request and where its review stands, its "
        "comments.",
        repo,
    )
    show.add_argument("number", type=_issue, help="the issue's number")
    show.add_argument(
        "--comments",
        choices=("all", "none"),
        default="all",
        help="which comments to print (default: all)",
    )
    show.add_argument("--json", action="store_true", help="print JSON")

    issues = _add_command(
        sub,
        "issues",
        "Every issue, open then closed, with where it stands and its In short text.",
        repo,
    )
    issues.add_argument(
        "--limit", type=int, default=500, help="how many to read (default: 500)"
    )
    issues.add_argument("--json", action="store_true", help="print JSON")

    search = _add_command(
        sub, "search", "Issues open or closed matching words: one line each.", repo
    )
    search.add_argument("words", nargs="+", help="what to look for")
    search.add_argument(
        "--limit", type=int, default=10, help="how many to list (default: 10)"
    )
    search.add_argument("--json", action="store_true", help="print JSON")

    decided = _add_command(
        sub,
        "decisions",
        "The decisions in force, kept in .pacenotes/decisions/: one line each. "
        "`decisions add` writes one, and commits nothing.",
    )
    decided.add_argument(
        "words",
        nargs="*",
        metavar="WORDS",
        help="only those holding each word; `add` to write one",
    )
    decided.add_argument(
        "--path",
        action="append",
        metavar="PATH",
        help="only those about this file, a folder of it included; with add, a file "
        "or folder it is about (repeatable)",
    )
    decided.add_argument("--all", action="store_true", help="those replaced since too")
    decided.add_argument("--json", action="store_true", help="print JSON")
    adding = decided.add_argument_group("add")
    adding.add_argument("--issue", type=_issue, help="the issue it was taken on")
    adding.add_argument("--title", help="the decision itself, as one sentence")
    adding.add_argument("--why", metavar="FILE", help="why, from FILE")
    adding.add_argument(
        "--ruled-out", metavar="FILE", help="what was ruled out, from FILE"
    )
    adding.add_argument(
        "--replaces", metavar="NAME", help="the decision in force it goes back on"
    )

    prototype = _add_command(
        sub,
        "prototype",
        "The folder of an issue's throwaway prototype, .pacenotes/prototype/N/ of "
        "the main checkout: made, kept out of git, its path printed.",
    )
    prototype.add_argument("number", type=_issue, metavar="NUMBER", help="the issue")
    prototype.add_argument(
        "--remove", action="store_true", help="delete that folder, and nothing else"
    )

    branch = _add_command(
        sub,
        "branch",
        "The name of the branch and the worktree of issues: changes nothing. With "
        "--pr, the branch of your pull request, fetched, and where it is.",
        repo,
        of_request,
    )
    branch.add_argument("numbers", nargs="+", metavar="NUMBER", help="the issues")
    branch.add_argument(
        "--desc",
        metavar="WORDS",
        help="the words that end the name (default: the first issue's title)",
    )
    branch.add_argument(
        "--new",
        action="store_true",
        help="a new name although branches are named for the issue, their work over",
    )

    branch.add_argument(
        "--kind", choices=TEMPLATE_KINDS, help="the kind, when no label tells it"
    )

    _add_command(
        sub,
        "base",
        "The ref a new branch starts from, fetched: the default branch of origin, or "
        "of upstream in contribution mode.",
    )
    _add_command(
        sub,
        "main-checkout",
        "The folder of the repository's main checkout, from any of its worktrees, "
        "read-only and without the host; refused when git cannot tell it.",
    )

    integrate = _add_command(
        sub,
        "integrate",
        "In contribution mode, rebuild the fork's integration branch, in a worktree "
        "of its own: upstream's default branch, the open pull requests, the fork's "
        "own branch; --push replaces it.",
    )
    step = integrate.add_mutually_exclusive_group()
    step.add_argument(
        "--accept",
        action="append",
        metavar="N@COMMIT",
        help="build with someone else's pull request N at that commit, read before, "
        "or local-N when it holds their commits (repeatable)",
    )
    step.add_argument(
        "--continue",
        dest="resume",
        action="store_true",
        help="go on once the conflict is resolved and staged",
    )
    step.add_argument(
        "--skip",
        metavar="N",
        help="leave pull request N, or local-N, out of the build",
    )
    step.add_argument("--abort", action="store_true", help="drop the build")
    step.add_argument(
        "--push",
        action="store_true",
        help="replace the integration branch by what was built, on origin and here",
    )
    step.add_argument(
        "--move-default",
        metavar="COMMIT",
        help="reset the fork's default branch, now at that commit, to upstream's; the "
        "integration branch is created from it when there is none",
    )

    stack = _add_command(
        sub,
        "stack",
        "In contribution mode, build the local branch a change that needs the code of "
        "several of your pull requests starts from, `stack/12-13`: upstream's default "
        "branch and each of those still open. Prints its name.",
    )
    stack.add_argument(
        "numbers",
        nargs="*",
        metavar="NUMBER",
        help="the pull requests the change needs, N or local-N, always the same ones, "
        "merged since or not",
    )
    step = stack.add_mutually_exclusive_group()
    step.add_argument(
        "--continue",
        dest="resume",
        action="store_true",
        help="go on once the conflict is resolved and staged",
    )
    step.add_argument("--abort", action="store_true", help="drop the build")

    follow = _add_command(
        sub,
        "follow",
        "In contribution mode, what waits on you upstream, read-only: comments, "
        "reviews and review threads without your answer, failing checks and conflicts "
        "of your pull requests; maintainers first, then the oldest. On GitHub, the "
        "Discussions you took part in too.",
    )
    follow.add_argument(
        "--since",
        metavar="TIME",
        help="only what is from that time on (ISO 8601), and what was merged or closed "
        "since",
    )
    follow.add_argument("--json", action="store_true", help="print JSON, the texts too")

    reply = _add_command(
        sub,
        "reply",
        "In contribution mode, post a comment upstream, on an issue, a pull request "
        "or a Discussion, or in one of its threads.",
    )
    reply.add_argument(
        "number", type=int, help="the issue, the pull request or the Discussion"
    )
    reply.add_argument("--body", metavar="FILE", required=True, help="the text")
    reply.add_argument(
        "--thread",
        metavar="ID",
        default="",
        help="the review thread to answer in, or the comment of a Discussion",
    )
    which = reply.add_mutually_exclusive_group()
    which.add_argument(
        "--pr",
        dest="change_request",
        action="store_true",
        default=None,
        help="the number is a pull request's: where issues have numbers of their own",
    )
    which.add_argument(
        "--issue",
        dest="change_request",
        action="store_false",
        default=None,
        help="the number is an issue's",
    )
    which.add_argument(
        "--discussion", action="store_true", help="the number is a GitHub Discussion's"
    )

    start = _add_command(
        sub,
        "start",
        "Put the checkout on an issue's branch, created from the up-to-date default "
        "branch, for work without a worktree; refused, nothing changed, when it is "
        "not on the default branch with nothing pending.",
        repo,
    )
    start.add_argument("name", metavar="NAME", help="the branch, as `branch` names it")
    start.add_argument(
        "--resume",
        action="store_true",
        help="go on with the branch of that name, here or on origin",
    )

    config = _add_command(
        sub,
        "config",
        "The configuration in force here: each key, its value and the file it comes "
        "from.",
        repo,
    )
    config.add_argument("key", nargs="?", help="one key, or a group of keys")
    config.add_argument("--json", action="store_true", help="print JSON")

    fork = _add_command(
        sub,
        "fork",
        "In contribution mode, change the fork's configuration, kept with its notes, "
        "off the project's code; `config` shows it.",
    )
    changes = fork.add_subparsers(dest="action", required=True, metavar="ACTION")
    given = changes.add_parser("set", help="give a key its value")
    given.add_argument("key", help="the key, or `review.native.first` for every size")
    given.add_argument(
        "value", nargs="+", help="the value, as YAML; several for a key that is a list"
    )
    removed = changes.add_parser("unset", help="take a key out, or a group of keys")
    removed.add_argument("key")

    pr = _add_command(
        sub,
        "pr",
        "Push the current branch and open its draft pull request closing the "
        "issue, or update it; say where its description stands. With --pr, push your "
        "pull request of that number alone.",
        repo,
        fills,
        of_request,
    )
    pr.add_argument(
        "number",
        nargs="?",
        help="the issue it closes; needed but with --local and --publish",
    )
    pr.add_argument("--title", help="the title (default: the issue's)")
    pr.add_argument(
        "--body",
        metavar="FILE",
        help="the whole description; `Closes #N` is added when missing",
    )
    pr.add_argument(
        "--ready",
        action="store_true",
        help="mark it ready, once the gates `merge` checks are passed: the review and "
        "the criteria; pushes nothing",
    )
    held = pr.add_mutually_exclusive_group()
    held.add_argument(
        "--local",
        action="store_true",
        help="in contribution mode, open it on the fork alone, or update it there: "
        "`integrate` takes it in, upstream sees nothing of it",
    )
    held.add_argument(
        "--publish",
        action="store_true",
        help="propose upstream the branch of a local one, which is then closed",
    )

    ac = _add_command(
        sub,
        "ac",
        "An issue's acceptance criteria and where each stands; with criteria named, "
        "mark them verified (--proof), deferred to after deployment (--defer) or "
        "pending again (--reset).",
        repo,
    )
    ac.add_argument("number", type=_issue, help="the issue")
    ac.add_argument("ids", nargs="*", metavar="AC", help="the criteria: AC-1…")
    ac.add_argument(
        "--proof",
        help="what proves them: tests (`path::name`, separated by commas), the link to "
        "a CI run, a `command`, what was seen",
    )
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
        "A branch's review, kept in one comment of the pull request that closes "
        "the issue: the passes, their "
        "findings and how each was settled; without an action, where it stands and "
        "what comes next.",
        repo,
    )
    review.add_argument("number", type=_issue, help="the issue")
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
        help="record a pass: the reviewer's answer to its brief, as JSON, from FILE",
    )
    passed.add_argument("file", metavar="FILE")
    brief = actions.add_parser(
        "brief",
        parents=[late_repo],
        help="open a pass on the native review's findings and print the task of its "
        "reviewer, fresh context",
    )
    brief.add_argument(
        "file",
        metavar="FILE",
        nargs="?",
        help="the native review's findings, a JSON list; without it, the task of the "
        "pass under way again",
    )
    brief.add_argument(
        "--commit",
        metavar="START...SHA",
        help="the range the native review read, with FILE",
    )
    brief.add_argument(
        "--extra",
        action="store_true",
        help="one more pass than the loop allows: the user's call",
    )
    native = actions.add_parser(
        "native",
        parents=[late_repo],
        help="record a pass of the native review alone, with review.mode native, "
        "each finding graded from its severity",
    )
    native.add_argument(
        "file", metavar="FILE", help="the native review's findings, a JSON list"
    )
    native.add_argument(
        "--commit",
        metavar="START...SHA",
        required=True,
        help="the range the native review read",
    )
    native.add_argument(
        "--extra",
        action="store_true",
        help="one more pass than the loop allows: the user's call",
    )
    fix = actions.add_parser(
        "fix", parents=[late_repo], help="a finding fixed, by a commit of its own"
    )
    fix.add_argument("id", metavar="ID", help="F1…")
    by = fix.add_mutually_exclusive_group()
    by.add_argument(
        "--commit", default="HEAD", help="the fix, pushed already (default: HEAD)"
    )
    by.add_argument(
        "--same-as", metavar="ID", help="the finding whose commit fixes this one too"
    )
    fix.add_argument(
        "--test",
        help="the test that pins it, required for a critical or major finding the "
        "change adds",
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
        help="findings left to another issue: minor, or there before the change",
    )
    filed.add_argument("ids", nargs="+", metavar="ID")
    filed.add_argument("--issue", type=_issue, required=True, help="that issue")
    skip = actions.add_parser(
        "skip", parents=[late_repo], help="minor findings left as they are"
    )
    skip.add_argument("ids", nargs="+", metavar="ID")
    skip.add_argument("--reason", help="why, if not obvious")
    checked = actions.add_parser(
        "check",
        parents=[late_repo],
        help="print the task of whoever checks a reopened finding's new fix, not "
        "committed yet; writes nothing",
    )
    checked.add_argument("id", metavar="ID", help="F1…")
    checked.add_argument(
        "--rule",
        metavar="FILE",
        required=True,
        help="the rule in one sentence, then each case with its test",
    )
    actions.add_parser(
        "move",
        parents=[late_repo],
        help="take a review still on the issue to its pull request",
    )

    hook = _add_command(
        sub,
        "hook",
        "What one of Claude Code's hooks answers, from its JSON input on stdin: the "
        "status block that ends a working turn in a pacenotes repository.",
    )
    hook.add_argument("event", choices=HOOK_EVENTS, help="the hook")

    prerelease = _add_command(
        sub,
        "prerelease",
        "What the next release ships, read-only: the commits of the default branch "
        "since the last release tag, the pull requests merged, the issues they close "
        "and their acceptance criteria, and the native review to run on them.",
    )
    prerelease.add_argument(
        "--since",
        metavar="REF",
        help="where the range starts (default: the highest release tag the default "
        "branch holds, else its first commit)",
    )
    prerelease.add_argument(
        "--json", action="store_true", help="print it as JSON, for the skill"
    )
    checks = _add_command(
        sub,
        "checks",
        "The checks of the issue's pull request and the state of each; exits 1 while "
        "one failed or is pending.",
        repo,
        of_request,
    )
    checks.add_argument("number", help="the issue it closes")
    checks.add_argument(
        "--watch", action="store_true", help="wait until none is pending"
    )
    merge = _add_command(
        sub,
        "merge",
        "Merge the issue's pull request, check the issue closed, remove its status, "
        "delete the branch on origin and pull the main checkout.",
        repo,
    )
    merge.add_argument("number", type=_issue, help="the issue it closes")
    merge.add_argument(
        "--pr", type=int, help="the pull request (default: the current branch's)"
    )
    merge.add_argument(
        "--force",
        action="store_true",
        help="merge even with acceptance criteria pending or out of format, the "
        "review not clean, or the branch behind its base",
    )
    merge.add_argument(
        "--method",
        choices=("squash", "rebase", "merge"),
        help="default: merge.method, else the allowed one the base branch's history "
        "uses most",
    )
    return parser


def _streams_in_utf8() -> None:
    """The skills, the hooks and the host CLIs speak UTF-8; Python's standard streams
    take the locale's encoding, cp1252 on Windows."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")


def _writes(args: argparse.Namespace) -> bool:
    """Whether the command, with these arguments, writes to the host or the checkout:
    `new` aside, it meets the permission rules."""
    return (
        args.command
        in (
            *("set", "check", "seal", "start", "pr", "merge", "link", "integrate"),
            *("reply", "fork", "stack"),
        )
        or (args.command == "section" and bool(args.fill))
        or (args.command == "ac" and bool(args.ids or args.format))
        or (args.command == "review" and args.action is not None)
        or (args.command == "adopt" and args.apply)
        or (args.command == "branch" and args.change_request)
    )


def main(argv: Sequence[str] | None = None) -> int:
    _streams_in_utf8()
    given = sys.argv[1:] if argv is None else list(argv)
    if len(given) == 2 and given[0] == "hook" and given[1] in HOOK_EVENTS:
        # A session waits for its hooks: building the parser would double their time.
        from pacenotes.commands import hook

        return hook.answer(given[1])
    parser = build_parser()
    args = parser.parse_args(given)
    if not getattr(args, "command", None):
        parser.print_help()
        return 2
    from pacenotes import numbers
    from pacenotes.acceptance import AcceptanceError
    from pacenotes.config import ConfigError
    from pacenotes.decisions import DecisionError
    from pacenotes.git import GitError
    from pacenotes.host import HostError
    from pacenotes.hosts import refuse_other, when_needed
    from pacenotes.inputs import InputError
    from pacenotes.label_map import MappingError
    from pacenotes.review import ReviewError
    from pacenotes.sections import SectionError
    from pacenotes.templates import TemplateError

    name = args.command.replace("-", "_")
    module = importlib.import_module(f"pacenotes.commands.{name}")
    try:
        if getattr(args, "repo", None) and _writes(args):
            refuse_other(args.repo, Path.cwd())
            args.repo = None
        if "change_request" in args and args.command in ("branch", "checks", "pr"):
            _told(args)
        host = when_needed(getattr(args, "repo", None))
        own = _of_the_fork(args)
        if own and not host.fork:
            raise HostError(
                f"{numbers.named_issue(own[0])} is an issue of a fork alone, and this "
                f"is not contribution mode"
            )
        return int(module.run(args, host))
    except (
        AcceptanceError,
        ConfigError,
        DecisionError,
        GitError,
        HostError,
        InputError,
        MappingError,
        ReviewError,
        SectionError,
        TemplateError,
    ) as error:
        sys.stderr.write(f"pacenotes: {error}\n")
        return 1
