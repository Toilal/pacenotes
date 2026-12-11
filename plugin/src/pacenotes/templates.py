"""Issue templates: one structure per kind, its words from a locale file, its sections
anchored by comments GitHub does not show, so the skills find them in any language."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from pacenotes.sections import parse

LOCALES = Path(__file__).parent / "locales"
DEFAULT_LANG = "en"
TEMPLATE_DIR = Path(".github") / "ISSUE_TEMPLATE"
MARKER = re.compile(r"^<!-- pacenotes:template ([a-z]+) -->[ \t]*$", re.M)
FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n+", re.S)

EMOJIS = {
    "brief": "🗣️",
    "context": "🧩",
    "specs": "📄",
    "description": "📄",
    "screens": "🖥️",
    "links": "🔗",
    "diagnosis": "📸",
    "steps": "🔁",
    "expected": "✅",
    "actual": "❌",
    "acceptance": "✅",
    "files": "🗂️",
    "out_of_scope": "🚫",
    "questions": "❓",
    "technical": "🔧",
    "readiness": "🔧",
}


@dataclass(frozen=True)
class Kind:
    sections: tuple[str, ...]
    labels: tuple[str, ...]
    readiness: tuple[str, ...] = ()


KINDS = {
    "feature": Kind(
        sections=(
            "brief",
            "context",
            "specs",
            "screens",
            "links",
            "acceptance",
            "files",
            "out_of_scope",
            "questions",
            "readiness",
        ),
        labels=("type:feature", "status:refine"),
        readiness=("context", "specs", "acceptance", "out_of_scope", "questions"),
    ),
    "bug": Kind(
        sections=(
            "brief",
            "context",
            "diagnosis",
            "steps",
            "expected",
            "actual",
            "acceptance",
            "technical",
        ),
        labels=("type:bug", "status:refine"),
    ),
    "tech": Kind(
        sections=(
            "brief",
            "context",
            "description",
            "acceptance",
            "files",
            "out_of_scope",
            "questions",
            "readiness",
        ),
        labels=("type:tech", "status:refine"),
        readiness=("context", "description", "acceptance", "out_of_scope", "questions"),
    ),
}


class TemplateError(Exception):
    pass


def languages() -> list[str]:
    return sorted(path.stem for path in LOCALES.glob("*.json"))


@cache
def locale(lang: str) -> dict[str, Any]:
    path = LOCALES / f"{lang}.json"
    if not path.is_file():
        raise TemplateError(
            f"no templates in {lang!r}: pick one of {', '.join(languages())}"
        )
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def language_of(body: str) -> str:
    """The language whose titles most of an issue's sections have, else English."""
    sections = parse(body.replace("\r\n", "\n"))[1]

    def known(lang: str) -> int:
        titles = locale(lang)["sections"]
        return sum(
            s.heading.endswith(f" {titles[s.id]['title']}")
            for s in sections
            if s.id in titles
        )

    return max([DEFAULT_LANG, *languages()], key=known)


def _words(lang: str, section: str, kind: str) -> dict[str, Any]:
    sections = locale(lang)["sections"]
    words = dict(sections[section])
    words.update(sections.get(f"{section}.{kind}", {}))
    return words


def _hint(text: str) -> str:
    return f"<!-- {text} -->"


def _content(section: str, kind: str, words: dict[str, Any]) -> list[str]:
    if section == "readiness":
        items = words["items"]
        return [
            f"- [ ] <!-- pacenotes:check {item} --> {items[item]}"
            for item in KINDS[kind].readiness
        ]
    if section == "technical":
        return [
            f"- **{field['label']}** {_hint(field['hint'])}"
            for field in words["fields"]
        ]
    return []


def render(kind: str, lang: str = DEFAULT_LANG) -> str:
    """The template file, front matter included, as GitHub reads it."""
    spec = KINDS[kind]
    about = locale(lang)["kinds"][kind]
    lines = [
        "---",
        f"name: {json.dumps(about['name'], ensure_ascii=False)}",
        f"about: {json.dumps(about['about'], ensure_ascii=False)}",
        f"labels: {json.dumps(list(spec.labels))}",
        "---",
        "",
        f"<!-- pacenotes:template {kind} -->",
        "",
    ]
    for section in spec.sections:
        words = _words(lang, section, kind)
        lines += [
            f"<!-- pacenotes:section {section} -->",
            f"### {EMOJIS[section]} {words['title']}",
            "",
            _hint(words["hint"]),
        ]
        content = _content(section, kind, words)
        if content:
            lines += ["", *content]
        lines += ["", "---", ""]
    return "\n".join(lines)


def split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """The front matter's `labels`, `name` and `about`, and the body after it."""
    found = FRONTMATTER.match(text)
    if not found:
        return {}, text
    meta: dict[str, Any] = {}
    for line in found.group(1).splitlines():
        key, _, value = line.partition(":")
        value = value.strip()
        if not key or not value:
            continue
        try:
            meta[key.strip()] = json.loads(value)
        except ValueError:
            meta[key.strip()] = value
    return meta, text[found.end() :]


def body_for(kind: str, lang: str, start: Path) -> tuple[str, list[str], str]:
    """The body of a new issue of that kind, the labels its template sets, and where
    it came from: the repository's own template, else pacenotes' in `lang`."""
    locale(lang)
    root = repo_root(start)
    own = repo_template(root, kind) if root else None
    if own is not None and root is not None:
        meta, body = split_frontmatter(own.read_text(encoding="utf-8"))
        source = str(own.relative_to(root))
    else:
        meta, body = split_frontmatter(render(kind, lang))
        source = f"pacenotes ({lang})"
    labels = meta.get("labels", list(KINDS[kind].labels))
    if isinstance(labels, str):
        labels = [label.strip() for label in labels.split(",") if label.strip()]
    return body, [str(label) for label in labels], source


def repo_root(start: Path) -> Path | None:
    for folder in (start, *start.parents):
        if (folder / ".git").exists():
            return folder
    return None


def repo_template(root: Path, kind: str) -> Path | None:
    """The repository's own template of that kind: a file of its issue templates
    carrying pacenotes' marker for it."""
    folder = root / TEMPLATE_DIR
    if not folder.is_dir():
        return None
    for path in sorted(folder.glob("*.md")):
        found = MARKER.search(path.read_text(encoding="utf-8"))
        if found and found.group(1) == kind:
            return path
    return None
