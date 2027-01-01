from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pacenotes.description import without_anchors
from pacenotes.host import Host, HostError, Inheritance
from pacenotes.templates import (
    PR,
    Inherits,
    body_for,
    content,
    foreign_pr_template,
    repo_root,
    said,
)


def run(args: argparse.Namespace, host: Host) -> int:
    root = repo_root(Path.cwd())
    foreign = foreign_pr_template(root, host.layout) if args.kind == PR else None
    plain = not (foreign or host.uses_pacenotes())
    if args.kind == PR and plain:
        return _inherited(host)
    if foreign and root:
        body = content(foreign)
        labels: list[str] = []
        source = (
            f"{foreign.relative_to(root)}, not pacenotes': "
            f"`pacenotes pr NUMBER --body FILE` fills it"
        )
    else:
        body, labels, source = body_for(
            args.kind,
            args.lang,
            Path.cwd(),
            layout=host.layout,
            inherits=Inherits(host.inherited),
        )
    sys.stdout.write(body)
    sys.stderr.write(
        f"template: {source}\nlanguage: {said(body)}\n"
        + (f"labels: {','.join(labels)}\n" if labels else "")
    )
    if args.kind != PR and plain:
        sys.stderr.write(
            f"upstream does not use pacenotes: this template is the notes' own, and "
            f"`pacenotes new {args.kind} --body FILE` gives the whole text of an "
            f"issue, {_theirs(host, root)}; with --local, --fill gives its sections\n"
        )
    return 0


def _inheritance(host: Host) -> tuple[Inheritance, str]:
    """What upstream inherits of its owner, or why it cannot be read."""
    try:
        return host.inherited(), ""
    except HostError as error:
        return Inheritance(), f" ({error})"


def _inherited(host: Host) -> int:
    """The pull request template upstream has of its owner, which it uses as its own."""
    found, why = _inheritance(host)
    template = next((t for t in found.templates if t.change_request), None)
    if template is None:
        sys.stderr.write(
            f"template: none, upstream has none{why} and does not use pacenotes: "
            f"`pacenotes pr NUMBER --body FILE` gives the whole description\n"
        )
        return 0
    body = without_anchors(template.text)
    sys.stdout.write(body)
    sys.stderr.write(
        f"template: {template.name} of {found.where}, which upstream inherits: "
        f"`pacenotes pr NUMBER --body FILE` fills it\nlanguage: {said(body)}\n"
    )
    return 0


def _theirs(host: Host, root: Path | None) -> str:
    """Where upstream's own issue templates are."""
    folder = host.layout.issues
    if root and (root / folder).is_dir():
        return f"written on one of upstream's own templates, in {folder}"
    found, why = _inheritance(host)
    names = [t.name for t in found.templates if not t.change_request]
    if names:
        listed = ", ".join(names)
        return f"written on one of those upstream inherits of {found.where}: {listed}"
    return f"upstream having no template of its own{why}"
