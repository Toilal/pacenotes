"""`setup --org`: pacenotes' labels in each repository of the organization chosen, its
templates once, in the repository the organization shares them from."""

from __future__ import annotations

import argparse
import shlex
import sys
from pathlib import Path, PurePosixPath

from pacenotes.commands import labels
from pacenotes.host import ORGANIZATIONS, Host, HostError, Organization, need
from pacenotes.schema import LABELS
from pacenotes.templates import (
    KINDS,
    PR,
    TemplateError,
    asked,
    lang_comment,
    language_name,
    locale,
    marked,
    render,
    repo_language,
    told_in,
)

ADDED = "chore: add pacenotes' templates"
UPDATED = "chore: update pacenotes' templates"
NOT_FOR_ORG = {
    "--adopt": "rewrites the open issues",
    "--map": "maps a repository's own labels",
    "--no-commit": "leaves the templates written in the checkout",
    "--files": "keeps a repository's issues in its files",
}


def _refuse_flags(args: argparse.Namespace) -> None:
    given = {
        "--adopt": args.adopt,
        "--map": bool(args.map),
        "--no-commit": not args.commit,
        "--files": args.files,
    }
    for flag, what in NOT_FOR_ORG.items():
        if given[flag]:
            raise TemplateError(
                f"{flag} {what}, one repository at a time: run `pacenotes setup "
                f"{flag}` in each repository's checkout, not with --org"
            )


def _short(name: str) -> str:
    return name.split("/", 1)[-1]


def _chosen(org: Organization, args: argparse.Namespace) -> list[str]:
    """The repositories to take: all but the archived ones, the forks and the one the
    organization shares templates from, chosen by `--only` and `--except`."""
    left = [r for r in org.repositories if r.archived or r.fork]
    if left:
        print(f"Left out, archived or forks: {', '.join(_short(r.name) for r in left)}")
    taken = {
        _short(r.name).lower(): r.name
        for r in org.repositories
        if r not in left and r.name.lower() != org.shared.name.lower()
    }
    only = [name.lower() for name in args.only or []]
    excluded = [name.lower() for name in args.excluding or []]
    unknown = [name for name in [*only, *excluded] if name not in taken]
    if unknown:
        raise HostError(
            f"{org.name} has no repository to take named {', '.join(unknown)}: "
            f"archived, a fork, or not there"
        )
    return [
        name
        for key, name in sorted(taken.items())
        if (not only or key in only) and key not in excluded
    ]


def _templates(org: Organization, lang: str, host: Host, force: bool) -> dict[str, str]:
    """Shows the templates of the repository the organization shares them from, and
    returns those to write there, by their path."""
    shared = org.shared
    layout = host.layout
    print(f"\nTemplates, in {language_name(lang)}, in {shared.name}")
    if shared.private:
        print(
            f"{shared.name} is private: {host.name} shares none of it, so its "
            f"templates reach no repository; its visibility is left as it is, and no "
            f"template is written there."
        )
        return {}
    if not shared.exists:
        print(f"+ {shared.name}, public: only a public one shares its templates")
        if shared.maybe_hidden:
            print(
                f"  unless it exists, private and out of your reach: {host.name} "
                f"answers the same for both, and --apply then says so"
            )
    there = {t.name: t.text for t in shared.templates}
    change_requests = [t for t in shared.templates if t.change_request]
    ours = next((t.name for t in change_requests if marked(t.text) == PR), None)
    foreign = None if ours else next((t.name for t in change_requests), None)
    wanted = {
        (PurePosixPath(layout.issues.as_posix()) / f"{kind}.md").as_posix(): kind
        for kind in KINDS
    }
    if not foreign:
        wanted[ours or layout.change_request.as_posix()] = PR
    unsaid = lang_comment(lang) + "\n"
    to_write = {}
    for path, kind in wanted.items():
        text = render(kind, lang, layout)
        found = there.get(path)
        if found is None:
            print(f"+ {path}")
            to_write[path] = text
        elif found == text:
            print(f"= {path}")
        elif found == text.replace(unsaid, "", 1):
            print(f"+ {path} (its language comment)")
            to_write[path] = text
        else:
            print(f"~ {path} (differs: customized, or another language)")
            if force:
                to_write[path] = text
    if foreign:
        print(f"Pull request template kept: {foreign} (not pacenotes')")
    return to_write


def _hidden(names: list[str], host: Host) -> list[str]:
    """Shows the repositories whose own templates hide the organization's."""
    hiding = []
    for name in names:
        try:
            issues, change_request = host.sibling(name).own_templates()
        except HostError as error:
            print(f"? {name}: its own templates cannot be read: {error}")
            continue
        families = [
            family
            for family, own in (
                ("issue templates", issues),
                ("pull request template", change_request),
            )
            if own
        ]
        if families:
            hiding.append(f"{_short(name)} ({' and '.join(families)})")
    if hiding:
        print(f"Their own templates hide the organization's in: {', '.join(hiding)}")
    return hiding


def _rights(org: Organization, names: list[str], writing: bool) -> list[str]:
    """The rights the user lacks for what is to do, one line each: `names` the
    repositories whose labels change."""
    pushing = {r.name: r.can_push for r in org.repositories}
    lacking = [
        f"{name}: pushing to it, to create its labels"
        for name in names
        if not pushing[name]
    ]
    if writing and org.shared.exists and not org.shared.can_push:
        lacking.append(
            f"{org.shared.name}: pushing to it, to propose the templates there"
        )
    if writing and not org.shared.exists and not org.can_create:
        lacking.append(
            f"{org.name}: creating a public repository in it, {org.shared.name}"
        )
    return lacking


def _defaults(org: Organization, host: Host) -> None:
    print(
        f"\nRepositories to come\n{host.name} has no API for an organization's default "
        f"labels: enter these on {org.defaults}, or run `pacenotes setup --org` "
        f"again once a repository is created."
    )
    for label in LABELS:
        print(f"  {label.name} #{label.color}: {label.description}")


def run(args: argparse.Namespace, host: Host, root: Path) -> int:
    _refuse_flags(args)
    need(host, ORGANIZATIONS, "setup --org")
    org = host.organization()
    if org is None:
        raise HostError(
            "the repository belongs to a person, not an organization: "
            "`pacenotes setup` sets it up alone"
        )
    print(f"Organization {org.name}")
    names = _chosen(org, args)
    asked_lang = asked(args.lang)
    if asked_lang:
        locale(asked_lang.split("-")[0])
    told = next((told_in(t.text) for t in org.shared.templates if marked(t.text)), "")
    lang = asked_lang or told or repo_language(root)
    to_write = _templates(org, lang, host, args.force)
    _hidden(names, host)
    print("\nLabels")
    changing = {}
    for name in names:
        print(name)
        try:
            changing[name] = labels.step(host.sibling(name), apply=False, brief=True)
        except HostError as error:
            print(f"? its labels cannot be read: {error}")
            changing[name] = 1
    pending = len(to_write) + sum(changing.values())
    _defaults(org, host)
    lacking = _rights(org, [n for n in names if changing[n]], bool(to_write))
    if lacking:
        print("\nRights missing:")
        for line in lacking:
            print(f"  ! {line}")
    if not args.apply:
        if pending or lacking:
            print(
                "\nRun again with --apply to create the labels and propose the "
                "templates; --only and --except choose the repositories."
            )
        return 0
    if lacking:
        raise HostError(
            "rights missing, listed above: nothing changed; --except leaves those "
            "repositories out"
        )
    told_again = [*(["--repo", args.repo] if args.repo else [])]
    told_again += ["--lang", args.lang] if args.lang else []
    told_again += ["--force"] if args.force else []
    chosen = [*(["--only", *args.only] if args.only else [])]
    chosen += ["--except", *args.excluding] if args.excluding else []
    return _apply(org, names, to_write, host, told_again, chosen)


def _apply(
    org: Organization,
    names: list[str],
    to_write: dict[str, str],
    host: Host,
    told_again: list[str],
    chosen: list[str],
) -> int:
    """Proposes the templates and creates the labels, each repository on its own: one
    failing leaves the others done, and the command to run again keeps `told_again`,
    the options that chose the organization and the templates, and takes the
    repositories that failed, else those `chosen`."""
    failed: list[tuple[str, str]] = []
    if to_write:
        message = UPDATED if org.shared.templates else ADDED
        title = message.split(": ", 1)[1].capitalize()
        body = (
            "pacenotes' templates of the issues and of the pull requests, for every "
            "repository of the organization without templates of its own."
        )
        try:
            url = host.share_templates(to_write, message, title, body)
            print(f"\nTemplates proposed: {url} (they apply once it is merged)")
        except HostError as error:
            failed.append((org.shared.name, str(error)))
    for name in names:
        try:
            print(f"\n{name}")
            labels.step(host.sibling(name), apply=True, brief=True)
        except HostError as error:
            failed.append((name, str(error)))
    if not failed:
        return 0
    print("\nFailed:", file=sys.stderr)
    for name, why in failed:
        print(f"  {name}: {why}", file=sys.stderr)
    again = [_short(name) for name, _ in failed if name in names]
    told = "".join(
        f" {shlex.quote(x)}"
        for x in [*told_again, *(["--only", *again] if again else chosen)]
    )
    print(
        f"Run again: pacenotes setup --org --apply{told}",
        file=sys.stderr,
    )
    return 1
