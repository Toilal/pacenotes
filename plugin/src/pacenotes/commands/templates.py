from __future__ import annotations

import argparse
from pathlib import Path

from pacenotes.templates import (
    KINDS,
    MARKER,
    TEMPLATE_DIR,
    TemplateError,
    render,
    repo_root,
)


def run(args: argparse.Namespace) -> int:
    root = repo_root(Path.cwd())
    if root is None:
        raise TemplateError("not in a git repository")
    folder = root / TEMPLATE_DIR
    wanted = {f"{kind}.md": render(kind, args.lang) for kind in KINDS}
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
            if args.force:
                to_write.append(path)
    others = sorted(
        path.name
        for path in folder.glob("*.md")
        if path.name not in wanted
        and not MARKER.search(path.read_text(encoding="utf-8"))
    )
    if others:
        print(f"Other templates kept: {', '.join(others)}")
    if not args.apply:
        if to_write or any(not (folder / name).exists() for name in wanted):
            print("Run again with --apply to write the missing templates (+).")
        return 0
    folder.mkdir(parents=True, exist_ok=True)
    for path in to_write:
        path.write_text(wanted[path.name], encoding="utf-8")
    print(
        f"Wrote {len(to_write)} template(s) in {args.lang}. Commit them: "
        "pacenotes uses the repository's templates before its own."
    )
    return 0
