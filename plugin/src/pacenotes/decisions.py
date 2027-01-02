"""The decisions taken on the issues, one short file each in `.pacenotes/decisions/`,
versioned with the code they are about."""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from pacenotes import git
from pacenotes.numbers import LOCAL, OWN, issue_given, slug, typed
from pacenotes.status_block import INSTRUCTIONS
from pacenotes.templates import glance, locale, locale_for, repo_root

FOLDER = Path(".pacenotes") / "decisions"
MOST_WORDS = 100
LONGEST_NAME = 64
FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
TOLD_MARKER = "<!-- pacenotes:decisions -->"
HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
TOLD_LINE = re.compile(rf"{re.escape(TOLD_MARKER)}[ \t]*\r?$", re.MULTILINE)


def instructions_file(root: Path) -> Path:
    """The file `setup` tells assistants in where the decisions are: the first of
    `INSTRUCTIONS` there is, the `AGENTS.md` it imports for a `CLAUDE.md` that does
    nothing else, else a new `CLAUDE.md` at the root."""
    there = [root / name for name in INSTRUCTIONS if (root / name).is_file()]
    if not there:
        return root / INSTRUCTIONS[0]
    agents = [path for path in there if path.name == "AGENTS.md"]
    return _only_import(there[0], agents) or there[0]


def _only_import(path: Path, agents: list[Path]) -> Path | None:
    """The one of `agents` the file imports, when it holds nothing else: blank lines
    and comments aside, but for the line on the decisions."""
    text = glance(path)
    if TOLD_LINE.search(text):
        return None
    left = HTML_COMMENT.sub("", text.removeprefix("\ufeff")).strip()
    if not left.startswith("@"):
        return None
    imported = os.path.normpath(f"{path.parent}/{left[1:]}")
    return next((other for other in agents if str(other) == imported), None)


def where_told(root: Path) -> list[Path]:
    """The repository's instructions files that have the line `setup` adds on where the
    decisions are: one ending with its marker, even reworded. A file linked to another
    of them counts once."""
    there = {
        (root / name).resolve(): root / name
        for name in reversed(INSTRUCTIONS)
        if (root / name).is_file()
    }
    return [p for p in reversed(there.values()) if TOLD_LINE.search(glance(p))]


def turned_on(root: Path | None) -> bool:
    """Whether the repository of the checkout at `root`, or none, keeps its decisions
    here."""
    return not why_off(root)


def why_off(root: Path | None) -> str:
    """Why it keeps none, '' when it does. In contribution mode, a branch goes to
    upstream, which has to keep some itself: the first would be a folder of
    pacenotes' proposed to a project that never asked for one."""
    from pacenotes import config, contribution

    if not config.at(root).get(config.DECISIONS):
        return config.TURNED_OFF
    if root is None or contribution.at(root) is None:
        return ""
    asked = ["ls-tree", "-d", "--name-only", "HEAD", "--", FOLDER.as_posix()]
    if git.run(asked, root).strip():
        return ""
    return "kept only where the branch already has some, in contribution mode"


def of_the_fork(start: str, cwd: Path) -> list[str]:
    """The files of the decisions on issues that only the fork has, which HEAD adds
    since it left `start`."""
    asked = ["diff", "--name-only", "--diff-filter=d", f"{start}...HEAD", "--"]
    found = git.run([*asked, f":/{FOLDER.as_posix()}/{LOCAL}*"], cwd)
    return found.splitlines()


class DecisionError(Exception):
    pass


@dataclass(frozen=True)
class Decision:
    name: str
    issue: int
    date: str
    title: str
    paths: tuple[str, ...]
    replaces: str
    text: str

    def covers(self, path: str) -> bool:
        """Whether it is about that file, itself or a folder holding it, the
        repository's top, stored as `.`, holding every one."""
        return any(
            own in (".", path) or path.startswith(f"{own}/") for own in self.paths
        )

    def says(self, wanted: list[str]) -> bool:
        """Whether each word is in its title or its text, ignoring case."""
        said = f"{self.title}\n{self.text}".casefold()
        return all(word.casefold() in said for word in wanted)

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "date": self.date,
            "issue": self.issue,
            "title": self.title,
            "paths": list(self.paths),
            "replaces": self.replaces or None,
            "text": self.text,
        }


def top(cwd: Path) -> Path:
    """The top of the repository the checkout is in."""
    root = repo_root(cwd.resolve())
    if root is None:
        raise DecisionError("not in a git repository")
    return root


def parse(name: str, text: str) -> Decision:
    """A decision's file; ValueError says what is wrong with it."""
    from ruamel.yaml import YAML

    found = FRONTMATTER.match(text.replace("\r\n", "\n"))
    if not found:
        raise ValueError("no front matter between two `---` lines")
    try:
        meta = YAML(typ="safe", pure=True).load(found.group(1))
    except Exception as error:
        raise ValueError(f"its front matter is not valid YAML: {error}") from None
    if not isinstance(meta, dict):
        raise ValueError("its front matter is not a mapping")
    issue = meta.get("issue")
    if isinstance(issue, str) and issue.startswith(OWN):
        issue = issue_given(issue)
    if not isinstance(issue, int) or isinstance(issue, bool):
        raise ValueError("`issue` is not an issue's number")
    paths = meta.get("paths") or []
    if not isinstance(paths, list) or not all(isinstance(p, str) for p in paths):
        raise ValueError("`paths` is not a list of paths")
    body = text.replace("\r\n", "\n")[found.end() :].strip()
    head, _, rest = body.partition("\n")
    if not head.startswith("# "):
        raise ValueError("its first line after the front matter is not `# title`")
    return Decision(
        name=name,
        issue=issue,
        date=str(meta.get("date") or ""),
        title=head[2:].strip(),
        paths=tuple(p.strip("/") for p in paths),
        replaces=str(meta.get("replaces") or "").removesuffix(".md"),
        text=rest.strip(),
    )


def read(root: Path) -> tuple[list[Decision], list[str]]:
    """Every decision of the repository, by date then name, and what could not be
    read, one line each."""
    folder = root / FOLDER
    found, wrong = [], []
    for path in sorted(folder.glob("*.md")) if folder.is_dir() else []:
        try:
            found.append(parse(path.stem, path.read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError, ValueError) as error:
            wrong.append(f"{FOLDER / path.name}: {error}")
    return sorted(found, key=lambda d: (d.date, d.name)), wrong


def in_force(decisions: list[Decision]) -> list[Decision]:
    """Those no other one replaces."""
    replaced = {d.replaces for d in decisions}
    return [d for d in decisions if d.name not in replaced]


def file_name(issue: int, title: str) -> str:
    """`<issue>-`, `local-3-` for `local#3`, then the title's words, cut between two
    words to fit; a title with no word in ASCII letters or digits, as in Russian or
    Japanese, by a hash of it."""
    from pacenotes.commands.branch import words

    found = words(title)
    if not found:
        return f"{slug(issue)}-{hashlib.sha1(title.encode()).hexdigest()[:8]}"
    name = slug(issue)
    for word in found:
        if len(name) + 1 + len(word) > LONGEST_NAME:
            break
        name += f"-{word}"
    return name


def stored(given: str, cwd: Path, root: Path, *, existing: bool = True) -> str:
    """A path given from the current folder, as it is stored: from the top, with `/`;
    with `existing`, one that is in the checkout."""
    path = (cwd / given).resolve()
    try:
        relative = path.relative_to(root.resolve())
    except ValueError:
        raise DecisionError(f"{given} is outside the repository") from None
    if existing and not path.exists():
        raise DecisionError(f"{given} is not in the checkout")
    return relative.as_posix()


def render(
    issue: int,
    day: date,
    title: str,
    why: str,
    ruled_out: str,
    paths: list[str],
    replaces: str,
    lang: str,
) -> str:
    said = locale(locale_for(lang))["decisions"]
    meta = [f"issue: {typed(issue)}", f"date: {day.isoformat()}"]
    meta.append(f"paths: {json.dumps(paths, ensure_ascii=False)}")
    if replaces:
        meta.append(f"replaces: {replaces}")
    lines = ["---", *meta, "---", f"# {title}", "", f"**{said['why']}**: {why}"]
    if ruled_out:
        lines += ["", f"**{said['ruled_out']}**: {ruled_out}"]
    return "\n".join(lines) + "\n"


def add(
    cwd: Path,
    issue: int,
    title: str,
    why: str,
    ruled_out: str,
    paths: list[str],
    replaces: str,
    lang: str,
    day: date,
) -> Path:
    """Writes a decision's file and returns it; commits nothing."""
    root = top(cwd)
    title, why, ruled_out = (
        title.strip(),
        " ".join(why.split()),
        " ".join(ruled_out.split()),
    )
    if not title or "\n" in title:
        raise DecisionError("the title is the decision itself, as one sentence")
    if not why:
        raise DecisionError("the why is empty: it is what the decision is for")
    count = len(why.split()) + len(ruled_out.split())
    if count > MOST_WORDS:
        raise DecisionError(
            f"{count} words under the title, at most {MOST_WORDS}: keep only what the "
            f"code does not say"
        )
    kept = [stored(given, cwd, root) for given in paths]
    replaces = replaces.removesuffix(".md")
    if replaces and replaces not in {d.name for d in in_force(read(root)[0])}:
        raise DecisionError(
            f"{replaces} is no decision in force: `pacenotes decisions` lists them"
        )
    name = file_name(issue, title)
    path = root / FOLDER / f"{name}.md"
    text = render(issue, day, title, why, ruled_out, kept, replaces, lang)
    try:
        git.check_local_folder(root, path.parent)
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise DecisionError(f"{path.parent}: {error}") from None
    try:
        with path.open("x", encoding="utf-8") as decision:
            decision.write(text)
    except FileExistsError:
        raise DecisionError(
            f"{FOLDER / path.name} exists already: reword the title"
        ) from None
    except OSError as error:
        raise DecisionError(f"{path}: {error}") from None
    return path
