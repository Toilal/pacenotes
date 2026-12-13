"""`setup --org`: pacenotes' labels in the organization when it shares them, else in
each repository chosen; its templates once, in the repository the organization shares
them from, else in each repository chosen."""

from __future__ import annotations

import argparse
import shlex
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from pacenotes.commands import labels
from pacenotes.host import (
    ORGANIZATIONS,
    Host,
    HostError,
    InheritedTemplate,
    Organization,
    need,
)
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
Proposer = Callable[[dict[str, str], str, str, str], str]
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


def _short(org: Organization, name: str) -> str:
    """The repository's name within the organization: its path below it."""
    prefix = f"{org.name}/".lower()
    return name[len(prefix) :] if name.lower().startswith(prefix) else name


def _chosen(org: Organization, args: argparse.Namespace) -> list[str]:
    """The repositories to take: all but the archived ones, the forks and the one the
    organization shares templates from, chosen by `--only` and `--except`."""
    left = [r for r in org.repositories if r.archived or r.fork]
    if left:
        shown = ", ".join(_short(org, r.name) for r in left)
        print(f"Left out, archived or forks: {shown}")
    taken = {
        _short(org, r.name).lower(): r.name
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


def _compare(
    there: tuple[InheritedTemplate, ...], lang: str, host: Host, force: bool
) -> dict[str, str]:
    """Shows pacenotes' templates against those `there`, and returns those to write,
    by their path."""
    layout = host.layout
    found = {t.name: t.text for t in there}
    change_requests = [t for t in there if t.change_request]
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
        current = found.get(path)
        if current is None:
            print(f"+ {path}")
            to_write[path] = text
        elif current == text:
            print(f"= {path}")
        elif current == text.replace(unsaid, "", 1):
            print(f"+ {path} (its language comment)")
            to_write[path] = text
        else:
            print(f"~ {path} (differs: customized, or another language)")
            if force:
                to_write[path] = text
    if foreign:
        print(
            f"{host.words.change_request.capitalize()} template kept: {foreign} "
            f"(not pacenotes')"
        )
    return to_write


def _templates(org: Organization, lang: str, host: Host, force: bool) -> dict[str, str]:
    """Shows the templates of the repository the organization shares them from, and
    returns those to write there, by their path."""
    shared = org.shared
    print(f"\nTemplates, in {language_name(lang)}, in {shared.name}")
    if shared.private:
        print(
            f"{shared.name} is private: {host.name} shares none of it, so its "
            f"templates reach no repository; its visibility is left as it is, and no "
            f"template is written there."
        )
        return {}
    if not shared.readable:
        print(
            f"{shared.name} is out of your reach: its templates are left as they are, "
            f"and none is written there."
        )
        return {}
    if not shared.exists:
        print(f"+ {shared.name}, public: only a public one shares its templates")
        if shared.maybe_hidden:
            print(
                f"  unless it exists, private and out of your reach: {host.name} "
                f"answers the same for both, and --apply then says so"
            )
    return _compare(shared.templates, lang, host, force)


def _each(
    org: Organization, names: list[str], lang: str, host: Host, force: bool
) -> tuple[dict[str, tuple[dict[str, str], bool]], dict[str, str]]:
    """Shows the templates of each repository, the organization sharing none, and
    returns those to write in each, with whether it had templates already, and why
    those of a repository cannot be read."""
    print(
        f"\nTemplates, in {language_name(lang)}, in each repository: the {org.kind} "
        f"shares none"
    )
    to_write = {}
    unread = {}
    for name in names:
        print(_short(org, name))
        try:
            there = host.sibling(name).templates()
        except HostError as error:
            print(f"? its templates cannot be read: {error}")
            unread[name] = f"its templates cannot be read: {error}"
            continue
        files = _compare(there, lang, host, force)
        if files:
            to_write[name] = (files, any(marked(t.text) for t in there))
    return to_write, unread


def _hidden(org: Organization, names: list[str], host: Host) -> list[str]:
    """Shows the repositories whose own templates hide the organization's."""
    hiding = []
    for name in names:
        try:
            issues, change_request = host.sibling(name).own_templates()
        except HostError as error:
            print(f"? {_short(org, name)}: its own templates cannot be read: {error}")
            continue
        families = [
            family
            for family, own in (
                ("issue templates", issues),
                (f"{host.words.change_request} template", change_request),
            )
            if own
        ]
        if families:
            hiding.append(f"{_short(org, name)} ({' and '.join(families)})")
    if hiding:
        print(f"Their own templates hide the {org.kind}'s in: {', '.join(hiding)}")
    return hiding


def _own_labels(org: Organization, names: list[str], host: Host) -> None:
    """Shows the labels of pacenotes' names that repositories have of their own, which
    they keep beside the organization's."""
    ours = {label.name.lower() for label in LABELS}
    pages = {r.name: r.labels_page for r in org.repositories}
    for name in names:
        try:
            own = [
                x.name
                for x in host.sibling(name).own_labels()
                if x.name.lower() in ours
            ]
        except HostError as error:
            print(f"? {_short(org, name)}: its labels cannot be read: {error}")
            continue
        if own:
            print(
                f"~ {_short(org, name)} keeps its own {', '.join(own)}: promote them "
                f"to the {org.kind}'s on {pages[name]}, their issues keep them"
            )


def _rights(
    org: Organization,
    labelled: list[str],
    writing: bool,
    each: list[str],
    group_labels: bool,
) -> list[str]:
    """The rights the user lacks for what is to do, one line each: `labelled` the
    repositories whose labels change, `writing` whether templates go where the
    organization shares them, `each` the repositories they go to instead, and
    `group_labels` whether the organization's labels change."""
    pushing = {r.name: r.can_push for r in org.repositories}
    lacking = [
        f"{name}: pushing to it, to create its labels"
        for name in labelled
        if not pushing[name]
    ]
    if group_labels and not org.can_label:
        lacking.append(f"{org.name}: managing its labels")
    if writing and org.shared.exists and not org.shared.can_push:
        lacking.append(
            f"{org.shared.name}: pushing to it, to propose the templates there"
        )
    if writing and not org.shared.exists and not org.can_create:
        lacking.append(
            f"{org.name}: creating a public repository in it, {org.shared.name}"
        )
    lacking += [
        f"{name}: pushing to it, to propose its templates"
        for name in each
        if not pushing[name]
    ]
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
    print(f"{org.kind.capitalize()} {org.name}")
    names = _chosen(org, args)
    asked_lang = asked(args.lang)
    if asked_lang:
        locale(asked_lang.split("-")[0])
    told = next((told_in(t.text) for t in org.shared.templates if marked(t.text)), "")
    lang = asked_lang or told or repo_language(root)
    shared = org.shared
    to_write: dict[str, str] = {}
    each: dict[str, tuple[dict[str, str], bool]] = {}
    unread: dict[str, str] = {}
    if shared.exists or shared.made_when_missing:
        to_write = _templates(org, lang, host, args.force)
        _hidden(org, names, host)
    else:
        each, unread = _each(org, names, lang, host, args.force)
    changing: dict[str, int] = {}
    group_changes = 0
    if org.labels is not None:
        print(f"\nLabels, in {org.name}, for all its repositories")
        try:
            group_changes = labels.step(org.labels, apply=False, brief=True)
        except HostError as error:
            print(f"? its labels cannot be read: {error}")
            group_changes = 1
        _own_labels(org, names, host)
    else:
        print("\nLabels")
        for name in names:
            print(name)
            try:
                changing[name] = labels.step(
                    host.sibling(name), apply=False, brief=True
                )
            except HostError as error:
                print(f"? its labels cannot be read: {error}")
                changing[name] = 1
    pending = (
        len(to_write) + len(each) + len(unread) + group_changes + sum(changing.values())
    )
    if org.defaults:
        _defaults(org, host)
    lacking = _rights(
        org,
        [n for n in names if changing.get(n)],
        bool(to_write),
        list(each),
        bool(group_changes),
    )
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
    plan = Plan(
        names,
        to_write,
        each,
        bool(group_changes),
        names if org.labels is None else [],
        unread,
    )
    return _apply(org, plan, host, told_again, chosen)


@dataclass(frozen=True)
class Plan:
    """What `--apply` does: the repositories chosen, the templates to propose where
    the organization shares them, those for each repository (with whether it had
    some), whether the organization's labels change, and the repositories whose labels
    are set up, and why the templates of a repository could not be read."""

    names: list[str]
    shared: dict[str, str]
    each: dict[str, tuple[dict[str, str], bool]]
    group_labels: bool
    labelled: list[str]
    unread: dict[str, str]


def _proposed(
    host: Host, files: dict[str, str], updated: bool, whom: str, propose: Proposer
) -> str:
    message = UPDATED if updated else ADDED
    title = message.split(": ", 1)[1].capitalize()
    body = (
        f"pacenotes' templates of the issues and of the "
        f"{host.words.change_request}s, {whom}."
    )
    return propose(files, message, title, body)


def _apply(
    org: Organization,
    plan: Plan,
    host: Host,
    told_again: list[str],
    chosen: list[str],
) -> int:
    """Proposes the templates and creates the labels, each repository on its own: one
    failing leaves the others done, and the command to run again keeps `told_again`,
    the options that chose the organization and the templates, and takes the
    repositories that failed, else those `chosen`."""
    failed: list[tuple[str, str]] = list(plan.unread.items())
    if plan.shared:
        whom = f"for every repository of the {org.kind} without templates of its own"
        try:
            url = _proposed(
                host,
                plan.shared,
                bool(org.shared.templates),
                whom,
                host.share_templates,
            )
            print(f"\nTemplates proposed: {url} (they apply once it is merged)")
        except HostError as error:
            failed.append((org.shared.name, str(error)))
    for name, (files, updated) in plan.each.items():
        try:
            sibling = host.sibling(name)
            url = _proposed(
                host, files, updated, "for this repository", sibling.propose_templates
            )
            print(f"\n{name}\nTemplates proposed: {url} (they apply once it is merged)")
        except HostError as error:
            failed.append((name, str(error)))
    if plan.group_labels and org.labels is not None:
        try:
            print(f"\n{org.name}")
            labels.step(org.labels, apply=True, brief=True)
        except HostError as error:
            failed.append((org.name, str(error)))
    for name in plan.labelled:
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
    again = sorted({_short(org, name) for name, _ in failed if name in plan.names})
    told = "".join(
        f" {shlex.quote(x)}"
        for x in [*told_again, *(["--only", *again] if again else chosen)]
    )
    print(
        f"Run again: pacenotes setup --org --apply{told}",
        file=sys.stderr,
    )
    return 1
