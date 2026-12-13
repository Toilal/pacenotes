from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pacenotes.host import Host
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
    if args.output:
        Path(args.output).write_text(body, encoding="utf-8")
    else:
        sys.stdout.write(body)
    sys.stderr.write(
        f"template: {source}\nlanguage: {said(body)}\n"
        + (f"labels: {','.join(labels)}\n" if labels else "")
    )
    return 0
