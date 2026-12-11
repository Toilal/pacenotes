from __future__ import annotations

import argparse
from pathlib import Path

from pacenotes import git
from pacenotes.commands import adopt, labels
from pacenotes.templates import (
    KINDS,
    MARKER,
    TEMPLATE_DIR,
    TemplateError,
    asked,
    lang_comment,
    language_name,
    locale,
    render,
    repo_language,
    repo_root,
)

ADDED = "chore: add pacenotes' issue templates"
UPDATED = "chore: update pacenotes' issue templates"


def _checkout(repo: str | None) -> Path:
    """The root of the checkout, which must be one of `repo` when it is given."""
    root = repo_root(Path.cwd())
    if root is None:
        raise TemplateError("not in a git repository")
    if repo and not git.is_checkout_of(repo, root):
        raise TemplateError(
            f"{root} has no remote {repo}: run setup from a checkout of it, "
            f"where the templates go"
        )
    return root


def _templates(root: Path, lang: str, apply: bool, force: bool, commit: bool) -> int:
    """Shows the templates to write into `.github/ISSUE_TEMPLATE/` and, with `apply`,
    writes them (and commits them, with `commit`). Returns how many are to write."""
    folder = root / TEMPLATE_DIR
    unsaid = lang_comment(lang) + "\n"
    wanted = {f"{kind}.md": render(kind, lang) for kind in KINDS}
    to_write = []
    for name, text in wanted.items():
        path = folder / name
        if not path.exists():
            print(f"+ {TEMPLATE_DIR / name}")
            to_write.append(path)
        elif path.read_text(encoding="utf-8") == text:
            print(f"= {TEMPLATE_DIR / name}")
        elif path.read_text(encoding="utf-8") == text.replace(unsaid, "", 1):
            print(f"+ {TEMPLATE_DIR / name} (its language comment)")
            to_write.append(path)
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
    root = _checkout(args.repo)
    lang = asked(args.lang)
    if lang:
        locale(lang.split("-")[0])
    lang = lang or repo_language(root)
    print(f"Issue templates, in {language_name(lang)}")
    pending = _templates(root, lang, args.apply, args.force, args.commit)
    print("\nLabels")
    pending += labels.step(args.repo, args.apply)
    if not args.apply or args.adopt:
        print("\nOpen issues")
        pending += adopt.step(args.repo, args.lang, None, [], args.apply)
    if not args.apply and pending:
        print(
            "\nRun again with --apply to create the labels and write the templates, "
            "and --adopt to rewrite the open issues (+) on their template too."
        )
    return 0
