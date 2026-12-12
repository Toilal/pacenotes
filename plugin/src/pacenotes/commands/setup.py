from __future__ import annotations

import argparse
import re
from pathlib import Path

from pacenotes import git, label_map
from pacenotes.commands import adopt, labels
from pacenotes.templates import (
    KINDS,
    PR,
    PR_TEMPLATE,
    TEMPLATE_DIR,
    TemplateError,
    asked,
    foreign_pr_template,
    glance,
    lang_comment,
    language_name,
    locale,
    locale_for,
    marked,
    render,
    repo_language,
    repo_root,
    repo_template,
)

ADDED = "chore: add pacenotes' templates"
UPDATED = "chore: update pacenotes' templates"
TOLD = "docs: say where pacenotes' decisions are"
DECISIONS_MARKER = "<!-- pacenotes:decisions -->"


def _claude_md(root: Path) -> Path:
    """The repository's `CLAUDE.md`: the root's, else `.claude/`'s, else a new one at
    the root."""
    for path in (root / "CLAUDE.md", root / ".claude" / "CLAUDE.md"):
        if path.is_file():
            return path
    return root / "CLAUDE.md"


def _ours_to_commit(root: Path, path: Path) -> Path | None:
    """The file to commit for `path`, its target through a link, when the commit would
    hold only the line written: in the repository, with no change not committed, not
    ignored by git. None otherwise."""
    target = path.resolve()
    try:
        name = target.relative_to(root.resolve()).as_posix()
    except ValueError:
        return None
    if git.run(["status", "--porcelain", "--ignored", "--", name], root).strip():
        return None
    return target


def _decisions_line(root: Path, lang: str) -> tuple[Path, str] | None:
    """The `CLAUDE.md` to write and its text with the line on the decisions, or None
    when it has it: a line ending with its marker, even reworded."""
    path = _claude_md(root)
    try:
        text = path.read_bytes().decode("utf-8") if path.exists() else ""
    except UnicodeDecodeError:
        raise TemplateError(f"{path} is not UTF-8: convert it first") from None
    if re.search(rf"{re.escape(DECISIONS_MARKER)}[ \t]*\r?$", text, re.MULTILINE):
        return None
    newline = "\r\n" if "\r\n" in text else "\n"
    line = f"{locale(locale_for(lang))['decisions']['claude_md']} {DECISIONS_MARKER}"
    before = text.rstrip("\r\n") + newline * 2 if text.strip() else ""
    return path, before + line + newline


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
    """Shows the templates to write into `.github/` and, with `apply`, writes them (and
    commits them, with `commit`). Returns how many are to write."""
    folder = root / TEMPLATE_DIR
    foreign = foreign_pr_template(root)
    unsaid = lang_comment(lang) + "\n"
    wanted = {folder / f"{kind}.md": render(kind, lang) for kind in KINDS}
    if not foreign:
        wanted[repo_template(root, PR) or root / PR_TEMPLATE] = render(PR, lang)
    to_write = []
    for path, text in wanted.items():
        name = path.relative_to(root)
        if not path.exists():
            print(f"+ {name}")
            to_write.append(path)
        elif glance(path) == text:
            print(f"= {name}")
        elif glance(path) == text.replace(unsaid, "", 1):
            print(f"+ {name} (its language comment)")
            to_write.append(path)
        else:
            print(f"~ {name} (differs: customized, or another language)")
            if force:
                to_write.append(path)
    others = sorted(
        path.name
        for path in folder.glob("*.md")
        if path not in wanted and not marked(glance(path))
    )
    if others:
        print(f"Other templates kept: {', '.join(others)}")
    if foreign:
        print(
            f"Pull request template kept: {foreign.relative_to(root)} (not pacenotes')"
        )
    shown = _claude_md(root).relative_to(root)
    try:
        told = _decisions_line(root, lang)
        print(f"{'+' if told else '='} {shown} (where the decisions are)")
    except TemplateError as error:
        told = None
        print(f"~ {shown} (where the decisions are: {error}, left as it is)")
    written = list(to_write)
    message = TOLD
    if to_write:
        message = UPDATED if any(path.exists() for path in to_write) else ADDED
    if apply and to_write:
        for path in to_write:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(wanted[path], encoding="utf-8")
        print(f"Wrote {len(to_write)} template(s) in {lang}.")
    if apply and told:
        ours = _ours_to_commit(root, told[0]) if commit else None
        told[0].parent.mkdir(parents=True, exist_ok=True)
        told[0].write_text(told[1], encoding="utf-8", newline="")
        if ours is not None or not commit:
            print(f"Wrote where the decisions are in {shown}.")
            written += [ours] if ours else []
        else:
            print(
                f"Wrote where the decisions are in {shown}, left for you to commit: "
                f"it holds changes of yours, or git does not track it."
            )
    if apply and commit and written and git.commit(root, written, message):
        print(f"Committed: {message}")
    return len(to_write) + (1 if told else 0)


def run(args: argparse.Namespace) -> int:
    root = _checkout(args.repo)
    mappings: list[label_map.LabelMap] = []
    renamed: dict[str, str] = {}
    if args.map:
        existing = label_map.every_label(args.repo)
        found = labels.plan(existing)
        renamed = {old.lower(): x.name for old, x in [*found.rename, *found.merge]}
        mappings = label_map.read(args.map, existing, renamed)
    lang = asked(args.lang)
    if lang:
        locale(lang.split("-")[0])
    lang = lang or repo_language(root)
    print(f"Templates, in {language_name(lang)}")
    pending = _templates(root, lang, args.apply, args.force, args.commit)
    print("\nLabels")
    pending += labels.step(args.repo, args.apply)
    given: dict[int, list[str]] = {}
    if mappings:
        print("\nThe repository's labels mapped")
        given = label_map.step(mappings, args.repo, args.apply, renamed)
        pending += len(given)
    if not args.apply or args.adopt:
        print("\nOpen issues")
        pending += adopt.step(args.repo, args.lang, None, [], args.apply, given)
    if not args.apply and pending:
        mapped = ", give the issues the labels mapped" if mappings else ""
        print(
            f"\nRun again with --apply to create the labels and write the templates"
            f"{mapped}, and --adopt to rewrite the open issues (+) on their template "
            f"too."
        )
    return 0
