from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pacenotes.templates import (
    KINDS,
    render,
    repo_root,
    repo_template,
    split_frontmatter,
)


def run(args: argparse.Namespace) -> int:
    root = repo_root(Path.cwd())
    own = repo_template(root, args.kind) if root else None
    if own is not None and root is not None:
        meta, body = split_frontmatter(own.read_text(encoding="utf-8"))
        source = str(own.relative_to(root))
    else:
        meta, body = split_frontmatter(render(args.kind, args.lang))
        source = f"pacenotes ({args.lang})"
    labels = meta.get("labels", list(KINDS[args.kind].labels))
    if isinstance(labels, str):
        labels = [label.strip() for label in labels.split(",") if label.strip()]
    if args.output:
        Path(args.output).write_text(body, encoding="utf-8")
    else:
        sys.stdout.write(body)
    sys.stderr.write(f"template: {source}\nlabels: {','.join(labels)}\n")
    return 0
