from __future__ import annotations

import argparse
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap

from pacenotes import config, contribution, files, git, hosts, label_map, store
from pacenotes.acceptance import ACCEPTANCE
from pacenotes.commands import adopt, labels, prototype
from pacenotes.decisions import (
    TOLD_LINE,
    TOLD_MARKER,
    instructions_file,
    turned_on,
    where_told,
)
from pacenotes.host import CHANGE_REQUESTS, Host
from pacenotes.sections import parse
from pacenotes.templates import (
    DEFAULT_LANG,
    KINDS,
    PR,
    Inherits,
    Layout,
    TemplateError,
    accepts,
    asked,
    foreign_pr_template,
    glance,
    inherited,
    inherited_language,
    issue_templates,
    lang_comment,
    language_name,
    locale,
    locale_for,
    marked,
    render,
    repo_language,
    repo_root,
    repo_template,
    told_in,
)

ADDED = "chore: add pacenotes' templates"
UPDATED = "chore: update pacenotes' templates"
IN_FILES = "chore: keep pacenotes' issues in files"
IGNORED = "chore: keep pacenotes' prototypes out of git"
LEFT = " (left as it is:"
OWN_IGNORED = [store.IGNORED, prototype.IGNORED]


def _decisions_line(root: Path, lang: str) -> tuple[Path, str] | None:
    """The instructions file to write and its text with the line on the
    decisions, or None when it has it: a line ending with its marker, even reworded."""
    path = instructions_file(root)
    try:
        text = path.read_bytes().decode("utf-8") if path.exists() else ""
    except UnicodeDecodeError:
        raise TemplateError(f"{path} is not UTF-8: convert it first") from None
    if TOLD_LINE.search(text):
        return None
    newline = "\r\n" if "\r\n" in text else "\n"
    line = f"{locale(locale_for(lang))['decisions']['claude_md']} {TOLD_MARKER}"
    before = text.rstrip("\r\n") + newline * 2 if text.strip() else ""
    return path, before + line + newline


def _show_decisions_line(root: Path, lang: str) -> tuple[Path, str] | None:
    """Shows what becomes of the line on the decisions in the instructions
    file; what `_decisions_line` has to write, None when there is nothing to."""
    if not turned_on(root):
        for path in where_told(root):
            print(
                f"= {path.relative_to(root)} (where the decisions are: of no use any "
                f"more, they are {config.TURNED_OFF}; left as it is, yours to delete: "
                f"an assistant still reads it)"
            )
        return None
    shown = instructions_file(root).relative_to(root)
    try:
        told = _decisions_line(root, lang)
    except TemplateError as error:
        print(f"~ {shown} (where the decisions are: {error}, left as it is)")
        return None
    print(f"{'+' if told else '='} {shown} (where the decisions are)")
    return told


def _checkout(repo: str | None) -> Path:
    """The root of the checkout, which must be one of `repo` when it is given."""
    root = repo_root(Path.cwd())
    if root is None:
        raise TemplateError("not in a git repository")
    if repo and not hosts.is_remote(repo, root):
        raise TemplateError(
            f"{root} has no remote {repo}: run setup from a checkout of it, "
            f"where the templates go"
        )
    return root


def _is_current(template: str, kind: str, layout: Layout) -> bool:
    """Whether a template is pacenotes' own, as this version renders it in its
    language, or lacking only its language comment."""
    lang = told_in(template) or DEFAULT_LANG
    current = render(kind, lang, layout)
    return template in (current, current.replace(lang_comment(lang) + "\n", "", 1))


def _keep_inherited(
    root: Path,
    kinds: dict[Path, str],
    asked_lang: str | None,
    layout: Layout,
    inherits: Inherits,
) -> tuple[set[Path], set[Path]]:
    """Shows the templates the repository inherits, which it keeps rather than write
    its own that would hide them, unless another language is asked, or, where any of
    its own hides those inherited, one of their family is not inherited: those kept,
    and those written all the same. A pull request template inherited counts only when
    the host fills new pull requests with it."""
    found = {
        path: inherited(root, kind, layout, inherits) for path, kind in kinds.items()
    }
    for path, template in found.items():
        if template and kinds[path] == PR:
            filling = layout.filling(inherits.found.templates)
            found[path] = filling if filling and marked(filling.text) == PR else None
    hiding = set()
    for path, template in found.items():
        told = told_in(template.text) or DEFAULT_LANG if template else ""
        if template and asked_lang and asked_lang != told:
            hiding.add(path)
    if layout.own_hides_inherited:
        for family in (
            [p for p in kinds if kinds[p] != PR],
            [p for p in kinds if kinds[p] == PR],
        ):
            if any(found[p] is None or p in hiding for p in family):
                hiding |= {p for p in family if found[p]}
    hiding = {path for path in hiding if not path.exists()}
    kept, outdated = set(), False
    for path, template in found.items():
        if template is None or path in hiding:
            continue
        kept.add(path)
        print(f"= {inherits.source(template)}")
        outdated = outdated or not _is_current(template.text, kinds[path], layout)
    if outdated:
        print(
            f"The templates from {inherits.found.where} are not the current version "
            f"of pacenotes': a copy here would hide them from then on, none is "
            f"written; `pacenotes setup --org` updates them."
        )
    return kept, hiding


def _wanted(root: Path, path: Path, kind: str, lang: str, layout: Layout) -> str:
    """pacenotes' template to have at `path`: with acceptance turned off, one without
    its section, unless the one installed has it already."""
    whole = render(kind, lang, layout)
    if kind == PR or accepts(root):
        return whole
    unsaid = whole.replace(lang_comment(lang) + "\n", "", 1)
    if path.exists() and glance(path) in (whole, unsaid):
        return whole
    return render(kind, lang, layout, accepting=False)


def _say_unused(root: Path, layout: Layout, replaced: list[Path]) -> None:
    """Names the issue templates left as they are whose acceptance section holds
    nothing."""
    if accepts(root):
        return
    unused = [
        path.name
        for path in issue_templates(root, layout)
        if path not in replaced
        and marked(glance(path))
        and any(section.id == ACCEPTANCE for section in parse(glance(path))[1])
    ]
    if unused:
        print(
            f"Acceptance is {config.TURNED_OFF}: the acceptance section of "
            f"{', '.join(unused)} holds nothing, left as it is"
        )


def _templates(
    root: Path,
    lang: str,
    layout: Layout,
    apply: bool,
    force: bool,
    commit: bool,
    inherits: Inherits,
    asked_lang: str | None = None,
    change_requests: bool = True,
    gitignore: bool = True,
) -> tuple[int, set[str]]:
    """Shows the templates to write where the host reads them and, with `apply`,
    writes them (and commits them, with `commit`), but those the repository inherits.
    With `gitignore`, the same for the prototypes' line of `.gitignore`.
    Returns how many are to write, and the kinds of those that hide inherited ones."""
    folder = root / layout.issues
    foreign = foreign_pr_template(root, layout)
    unsaid = lang_comment(lang) + "\n"
    kinds = {folder / f"{kind}.md": kind for kind in KINDS}
    if not foreign and change_requests:
        kinds[repo_template(root, PR, layout) or root / layout.change_request] = PR
    kept, hiding = _keep_inherited(root, kinds, asked_lang, layout, inherits)
    wanted = {
        path: _wanted(root, path, kind, lang, layout)
        for path, kind in kinds.items()
        if path not in kept
    }
    to_write = []
    current = [p for p, text in wanted.items() if p.exists() and glance(p) == text]
    left = git.uncommitted(root, current)
    for path, text in wanted.items():
        name = path.relative_to(root)
        if not path.exists():
            hides = f" (hides {inherits.found.where}'s)" if path in hiding else ""
            print(f"+ {name}{hides}")
            to_write.append(path)
        elif path in left:
            print(f"= {name} (not committed)")
        elif glance(path) == text:
            print(f"= {name}")
        elif glance(path) == text.replace(unsaid, "", 1):
            print(f"+ {name} (its language comment)")
            to_write.append(path)
        else:
            print(f"~ {name} (differs: customized, or another language)")
            if force:
                to_write.append(path)
    _say_unused(root, layout, to_write)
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
    told = _show_decisions_line(root, lang)
    to_commit = [path for path in wanted if path in to_write or path in left]
    committed = [p for p in to_commit if (left[p] if p in left else p.exists())]
    message = UPDATED if committed else ADDED
    ignore_file = root / ".gitignore"
    ignore_commits = gitignore and _show_ignore(root, ignore_file, [prototype.IGNORED])
    if not to_commit:
        message = IGNORED
    if ignore_commits:
        to_commit.append(ignore_file)
    if to_write and apply:
        for path in to_write:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(wanted[path], encoding="utf-8")
        print(f"Wrote {len(to_write)} template(s) in {lang}.")
    if ignore_commits and apply:
        _write_ignore(ignore_file, [prototype.IGNORED])
    if to_commit and apply and commit:
        if git.commit(root, to_commit, message):
            print(f"Committed: {message}")
    if told and apply:
        told[0].parent.mkdir(parents=True, exist_ok=True)
        told[0].write_text(told[1], encoding="utf-8", newline="")
        shown = told[0].relative_to(root)
        print(f"Wrote where the decisions are in {shown}, not committed.")
    hidden = {kinds[path] for path in hiding}
    return len(to_write) + len(left) + (1 if told else 0) + ignore_commits, hidden


def _show_ignore(root: Path, ignore_file: Path, wanted: list[str]) -> bool:
    """Shows what becomes of these lines of `.gitignore`; True when it is to write
    and commit."""
    missing = [line for line in wanted if not git.ignores(ignore_file, line)]
    commits, note = _ignore_to_commit(root, ignore_file, wanted, missing)
    sign = "~" if note.startswith(LEFT) else "+" if missing else "="
    print(f"{sign} .gitignore ({' '.join(wanted)}){note}")
    return commits


def _write_ignore(ignore_file: Path, wanted: list[str]) -> None:
    for line in wanted:
        git.ignore(ignore_file, line)


def _ignore_to_commit(
    root: Path, ignore_file: Path, wanted: list[str], missing: list[str]
) -> tuple[bool, str]:
    """Whether `.gitignore` is to write and commit for these lines, and what to say
    of it: only when what `git add` would make of it is the index with nothing but
    pacenotes' own lines added, so that no change of the user's goes in nor is lost."""
    status = git.status(".gitignore", root)
    adding = f"; {' '.join(missing)} yours to add" if missing else ""
    if status[:1] not in " ?":
        return False, f"{LEFT} .gitignore has staged changes, yours to commit{adding})"
    if status == " D":
        return False, f"{LEFT} .gitignore deleted, yours to commit{adding})"
    index = git.indexed(".gitignore", root)
    if not missing and set(wanted) <= _lines(index):
        return False, ""
    if not ignore_file.exists():
        return True, ""
    held = git.entry(".gitignore", root)
    mode = held[0] if held else "100644"
    own = git.blob_id(_with_own(index, ignore_file.read_bytes()), root)
    if git.staged_as(".gitignore", root) != (mode, own):
        return False, f"{LEFT} .gitignore has other changes, yours to commit{adding})"
    return True, " (not committed)" if status else ""


def _lines(data: bytes) -> set[str]:
    return set(data.decode("utf-8", errors="replace").splitlines())


def _with_own(index: bytes, tree: bytes) -> bytes:
    """`index` with the lines of pacenotes' own that `tree` adds, as `git.ignore`
    writes them: after a final newline, one each."""
    held = _lines(index)
    added = [
        text
        for text in tree.decode("utf-8", errors="replace").splitlines()
        if text in OWN_IGNORED and text not in held
    ]
    if not added:
        return index
    newline = b"\r\n" if b"\r\n" in index else b"\n"
    base = index if not index or index.endswith(b"\n") else index + newline
    return base + b"".join(line.encode() + newline for line in added)


def _checked_out(root: Path) -> str | None:
    """The branch the checkout plays as the default one, none when it cannot tell."""
    try:
        return git.default_branch(root)
    except git.GitError:
        return None


def _in_files(root: Path, apply: bool, commit: bool) -> Host:
    """Shows what keeping the issues in files takes and, with `apply`, does it: the
    issues' worktree, `.gitignore`, the configuration's `host` key and its
    `base_branch`, the main checkout's branch. Returns the files' adapter."""
    main = config.deciding_checkout(root)
    if main is not None and config.at(main).get("host") != files.Files.name.lower():
        said = config.at(main)
        raise config.ConfigError(
            f"the main checkout {main}: host: {said.get('host')}, set in "
            f"{said.source('host')}, decides for every worktree: run `pacenotes setup "
            f"--files` in {main}"
        )
    path = root / config.REPO_FILE
    yaml = YAML()
    data = yaml.load(path.read_text(encoding="utf-8")) if path.exists() else None
    data = data if data is not None else CommentedMap()
    if not isinstance(data, dict):
        shown = config.REPO_FILE.as_posix()
        raise config.ConfigError(f"{shown}: the file must be a mapping of keys")
    folder = files.folder_of(root)
    files.check(folder.parent.parent)
    made = "=" if folder.is_dir() else "+"
    print(f"{made} {store.PLACE.as_posix()}/: a worktree of {store.BRANCH}")
    told = data.get("host") == files.Files.name.lower()
    print(f"{'=' if told else '+'} {config.REPO_FILE.as_posix()}: host: files")
    named = bool(data.get("base_branch"))
    default = data.get("base_branch") or _checked_out(root)
    if default:
        shown = config.REPO_FILE.as_posix()
        print(f"{'=' if named else '+'} {shown}: base_branch: {default}")
    ignore_file = root / ".gitignore"
    ignore_commits = _show_ignore(root, ignore_file, OWN_IGNORED)
    if apply:
        worktree = files.make(root)
        if ignore_commits:
            _write_ignore(ignore_file, OWN_IGNORED)
        for done in worktree + files.keep_out(root):
            print(f"Made {done}")
        if not told or (default and not named):
            data["host"] = "files"
            if default:
                data["base_branch"] = default
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("w", encoding="utf-8") as out:
                yaml.dump(data, out)
        committed = [path, ignore_file] if ignore_commits else [path]
        if commit and git.commit(root, committed, IN_FILES):
            print(f"Committed: {IN_FILES}")
    return files.Files(folder)


def _no_setup(mode: contribution.Contribution) -> str:
    return (
        f"This checkout contributes to {mode.upstream} from its fork {mode.fork}: it "
        f"needs no setup, and nothing is written.\n"
        f"- Issues and pull requests are upstream's; branches are pushed to the fork.\n"
        f"- What upstream does not take of pacenotes, labels, refined text, criteria "
        f"and reviews, is kept in the fork's notes: its {store.BRANCH} branch, checked "
        f"out at {store.PLACE.as_posix()}/ and made with the first one.\n"
        f"- `{config.CONTRIBUTING}: false` in the configuration turns this off, to set "
        f"the fork up as a repository of its own."
    )


def run(args: argparse.Namespace, host: Host) -> int:
    root = _checkout(args.repo)
    mode = contribution.at(root)
    if mode:
        print(_no_setup(mode))
        return 0
    if args.org:
        from pacenotes.commands import organization

        return organization.run(args, host, root)
    if args.only or args.excluding:
        raise TemplateError("--only and --except choose repositories with --org")
    if args.files:
        print("Issues in files")
        host = _in_files(root, args.apply, args.commit)
        print()
    mappings: list[label_map.LabelMap] = []
    renamed: dict[str, str] = {}
    if args.map:
        existing = host.labels()
        found = labels.plan(existing)
        renamed = {old.lower(): x.name for old, x in [*found.rename, *found.merge]}
        mappings = label_map.read(args.map, existing, renamed)
    asked_lang = asked(args.lang)
    if asked_lang:
        locale(asked_lang.split("-")[0])
    inherits = Inherits(host.inherited)
    lang = asked_lang or repo_language(
        root, inherited_language(root, host.layout, inherits)
    )
    print(f"Templates, in {language_name(lang)}")
    pending, hidden = _templates(
        root,
        lang,
        host.layout,
        args.apply,
        args.force,
        args.commit,
        inherits,
        asked_lang,
        CHANGE_REQUESTS not in host.lacks,
        not args.files,
    )
    print("\nLabels")
    pending += labels.step(host, args.apply)
    given: dict[int, list[str]] = {}
    if mappings:
        print("\nThe repository's labels mapped")
        given = label_map.step(mappings, host, args.apply, renamed)
        pending += len(given)
    unmade = args.files and not files.folder_of(root).is_dir()
    if (not args.apply or args.adopt) and not unmade:
        print("\nOpen issues")
        pending += adopt.step(
            host,
            args.repo,
            args.lang,
            None,
            [],
            args.apply,
            given,
            inherits.leaving_out(hidden),
        )
    if not args.apply and pending:
        mapped = ", give the issues the labels mapped" if mappings else ""
        print(
            f"\nRun again with --apply to create the labels and write the templates"
            f"{mapped}, and --adopt to rewrite the open issues (+) on their template "
            f"too."
        )
    return 0
