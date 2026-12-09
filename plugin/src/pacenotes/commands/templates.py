from __future__ import annotations

import argparse
from pathlib import Path

from pacenotes import git
from pacenotes.templates import (
    KINDS,
    MARKER,
    TEMPLATE_DIR,
    TemplateError,
    render,
    repo_root,
)

ADDED = "chore: add pacenotes' issue templates"
UPDATED = "chore: update pacenotes' issue templates"


def step(lang: str, apply: bool, force: bool, commit: bool) -> int:
    """Shows the templates to write into `.github/ISSUE_TEMPLATE/` and, with `apply`,
    writes them (and commits them, with `commit`). Returns how many are to write."""
    root = repo_root(Path.cwd())
    if root is None:
        raise TemplateError("not in a git repository")
    folder = root / TEMPLATE_DIR
    wanted = {f"{kind}.md": render(kind, lang) for kind in KINDS}
    to_write = []
    for name, text in wanted.items():
        path = folder / name
        if not path.exists():
            print(f"+ {TEMPLATE_DIR / name}")
            to_write.append(path)
        elif path.read_text(encoding="utf-8") == text:
            print(f"= {TEMPLATE_DIR / name}")
        else:
            print(f"~ {TEMPLATE_DIR / name} (differs: customized, or another language)")
            if force:
                to_write.append(path)
    others = sorted(
        path.name
        for path in folder.glob("*.md")
        if path.name not in wanted
        and not MARKER.search(path.read_text(encoding="utf-8"))
    )
    if others:
        print(f"Other templates kept: {', '.join(others)}")
    if apply and to_write:
        message = UPDATED if any(path.exists() for path in to_write) else ADDED
        folder.mkdir(parents=True, exist_ok=True)
        for path in to_write:
            path.write_text(wanted[path.name], encoding="utf-8")
        print(f"Wrote {len(to_write)} template(s) in {lang}.")
        if commit and git.commit(root, to_write, message):
            print(f"Committed: {message}")
    return len(to_write)


def run(args: argparse.Namespace) -> int:
    if step(args.lang, args.apply, args.force, args.commit) and not args.apply:
        print("Run again with --apply to write the missing templates (+).")
    return 0
