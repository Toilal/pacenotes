"""The templates of the issues, one structure per kind, and of the pull requests: their
words from a locale file, their sections anchored by comments the host does not show,
so the skills find them in any language; where each host reads them."""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import cache
from pathlib import Path, PurePosixPath
from typing import Any

from pacenotes import git, locales, markdown
from pacenotes.description import CLOSES
from pacenotes.host import HostError, Inheritance, InheritedTemplate
from pacenotes.locales import DEFAULT_LANG as DEFAULT_LANG
from pacenotes.locales import LOCALES as LOCALES
from pacenotes.locales import languages as languages
from pacenotes.schema import kind_of
from pacenotes.sections import Section, insert, parse

PR = "pr"
ACCEPTANCE = "acceptance"
PR_FOLDERS = (".github", "", "docs")
MR_FOLDER = Path(".gitlab") / "merge_request_templates"
MARKER = re.compile(r"^<!-- pacenotes:template ([a-z]+) -->[ \t]*$", re.M)
LANG = re.compile(
    r"^<!-- pacenotes:lang ([A-Za-z]+(?:[-_][A-Za-z0-9]+)*) -->[ \t]*$", re.M
)
LANG_CODE = re.compile(r"[a-z]{2,3}(?:-[A-Za-z0-9]+)*")
FRONTMATTER = re.compile(r"\A---\n(?:(.*?)\n)??---\n+", re.S)
QUICK_LABELS = re.compile(
    r"^/label((?:[ \t]+~(?:\"[^\"\n]+\"|[^\s\"]+))+)[ \t]*\n?", re.M
)
QUICK_LABEL = re.compile(r'~(?:"([^"\n]+)"|([^\s"]+))')


@dataclass(frozen=True)
class Layout:
    """Where a host reads a repository's templates: its issue templates' folder, its
    pull request template, whether a template sets its labels by a quick action
    rather than in its front matter, and whether any template of the repository's own
    hides every one it inherits of that family, issues' or pull requests'; the
    folders where the host takes a file named as `change_request` to fill new pull
    requests with."""

    issues: Path
    change_request: Path
    quick_labels: bool = False
    own_hides_inherited: bool = False
    default_folders: tuple[str, ...] = ()

    def filling(
        self, templates: Iterable[InheritedTemplate]
    ) -> InheritedTemplate | None:
        """The pull request template the host fills new pull requests with, among
        those given: named as `change_request`, its case aside, in the first of the
        default folders that holds one."""
        folders = [PurePosixPath(x).as_posix().lower() for x in self.default_folders]
        named = [
            (folders.index(path.parent.as_posix().lower()), template.name, template)
            for template in templates
            if template.change_request
            for path in [PurePosixPath(template.name)]
            if path.stem.lower() == self.change_request.stem.lower()
            and path.parent.as_posix().lower() in folders
        ]
        return min(named)[2] if named else None


GITHUB_LAYOUT = Layout(
    Path(".github") / "ISSUE_TEMPLATE",
    Path(".github") / "pull_request_template.md",
    own_hides_inherited=True,
    default_folders=PR_FOLDERS,
)
GITLAB_LAYOUT = Layout(
    Path(".gitlab") / "issue_templates",
    MR_FOLDER / "Default.md",
    quick_labels=True,
    default_folders=(MR_FOLDER.as_posix(),),
)
FILES_LAYOUT = Layout(
    Path(".pacenotes") / "templates",
    Path(".pacenotes") / "templates" / "change_request.md",
)
LAYOUTS = (GITHUB_LAYOUT, GITLAB_LAYOUT, FILES_LAYOUT)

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
    "cause": "🔍",
    "changes": "🔧",
    "decisions": "🧭",
    "to_know": "⚠️",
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

PULL_REQUEST = Kind(
    sections=("brief", "cause", "changes", "decisions", "to_know"), labels=()
)


class TemplateError(Exception):
    pass


class Inherits:
    """What the repository inherits, read from the host once, when first needed: when
    it cannot be read, nothing, and one line on stderr says why. `whole` is it with
    none of its templates left out."""

    def __init__(
        self,
        read: Callable[[], Inheritance],
        left_out: frozenset[str] = frozenset(),
        whole: Inherits | None = None,
    ) -> None:
        self._read = read
        self._found: Inheritance | None = None
        self._left_out = left_out
        self.whole = whole or self

    def leaving_out(self, kinds: Iterable[str]) -> Inherits:
        """The same inheritance, without the templates of these kinds."""
        return Inherits(
            lambda: self.found, self._left_out | frozenset(kinds), self.whole
        )

    @property
    def found(self) -> Inheritance:
        if self._found is None:
            try:
                self._found = self._read()
            except HostError as error:
                sys.stderr.write(
                    f"pacenotes' own templates are used, what the repository "
                    f"inherits cannot be read: {error}\n"
                )
                self._found = Inheritance()
        return self._found

    def template(self, kind: str) -> InheritedTemplate | None:
        """The first template inherited that carries pacenotes' marker for that
        kind."""
        if kind in self._left_out:
            return None
        for template in self.found.templates:
            if (
                template.change_request == (kind == PR)
                and marked(template.text) == kind
            ):
                return template
        return None

    def source(self, template: InheritedTemplate) -> str:
        return f"{template.name} (from {self.found.where})"


@cache
def locale(lang: str) -> dict[str, Any]:
    if not (LOCALES / f"{lang}.json").is_file():
        raise TemplateError(
            f"no templates in {lang!r}: pick one of {', '.join(languages())}, or "
            f"say it with {lang_comment('LANG')} in a template of your own"
        )
    return locales.read(lang)


def lang_code(lang: str) -> str:
    """`fr` for `FR`, `pt-BR` for `pt_BR`."""
    base, *rest = lang.replace("_", "-").split("-")
    return "-".join([base.lower(), *rest])


def lang_comment(lang: str) -> str:
    return f"<!-- pacenotes:lang {lang} -->"


def _told(body: str) -> str:
    """The language an issue says it is in, above its first section, else the only
    one whose titles most of its sections have, else ''."""
    header, sections = parse(body.replace("\r\n", "\n"))
    header = markdown.without_code(header)
    told = LANG.search(header)
    if told and (sections or MARKER.search(header)):
        return lang_code(told[1])

    def known(lang: str) -> int:
        titles = locale(lang)["sections"]
        return sum(
            s.heading.endswith(f" {titles[s.id]['title']}")
            for s in sections
            if s.id in titles
        )

    counts = {lang: known(lang) for lang in languages()}
    best = [lang for lang, count in counts.items() if count == max(counts.values())]
    return best[0] if len(best) == 1 else ""


def language_of(body: str) -> str:
    """The language an issue is written in, which may have no locale."""
    return _told(body) or DEFAULT_LANG


def said(body: str, otherwise: str = "not said") -> str:
    """The name of the language an issue is in, `otherwise` when nothing tells it."""
    told = _told(body)
    return language_name(told) if told else otherwise


def locale_for(lang: str) -> str:
    """The locale with the words of a language: its own, that of `pt` for `pt-BR`,
    else English."""
    return _base(lang) if _base(lang) in languages() else DEFAULT_LANG


def asked(lang: str | None) -> str | None:
    """The code of the language given, which may have no locale."""
    if not lang:
        return None
    code = lang_code(lang)
    if not LANG_CODE.fullmatch(code):
        raise TemplateError(
            f"{lang!r} is not a language's code, such as `fr` or `pt-BR`"
        )
    return code


def language_name(lang: str) -> str:
    """`Français (fr)`, or the code alone of a language without a locale and of a
    region, which the locale's name may not cover: `简体中文` is not `zh-TW`."""
    return f"{locale(lang)['language']} ({lang})" if lang in languages() else lang


def _base(lang: str) -> str:
    return lang.split("-")[0]


def glance(path: Path) -> str:
    """A file's text to look something up in: in another encoding than UTF-8, it is
    read all the same, its other characters replaced."""
    return path.read_text(encoding="utf-8", errors="replace")


def content(path: Path) -> str:
    """A template's text to write from, which must be UTF-8."""
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise TemplateError(f"{path} is not UTF-8: convert it first") from None


def repo_language(root: Path | None, inherited: str = "") -> str:
    """The language of the repository's own templates, else of those it inherits,
    else the configured one, else English."""
    from pacenotes.config import at

    return _repo_told(root) or inherited or at(root).get("language") or DEFAULT_LANG


def accepts(root: Path | None) -> bool:
    """Whether the checkout at `root` has issues hold acceptance criteria."""
    from pacenotes import config

    return bool(config.at(root).get(config.ACCEPTANCE))


def told_in(template: str) -> str:
    """The language a template tells, '' for none."""
    return _told(body_of(template))


def _repo_told(root: Path | None) -> str:
    """What the first of the repository's own templates to tell one tells, else ''."""
    found = [repo_template(root, kind) for kind in (*KINDS, PR)] if root else []
    for own in filter(None, found):
        told = _told(body_of(glance(own)))
        if told:
            return told
    return ""


def _words(lang: str, section: str, kind: str) -> dict[str, Any]:
    sections = locale(lang)["sections"]
    words = dict(sections[section])
    words.update(sections.get(f"{section}.{kind}", {}))
    return words


def _hint(text: str) -> str:
    return f"<!-- {text} -->"


def _content(
    section: str, kind: str, words: dict[str, Any], left_out: tuple[str, ...]
) -> list[str]:
    if section == "readiness":
        items = words["items"]
        return [
            f"- [ ] <!-- pacenotes:check {item} --> {items[item]}"
            for item in KINDS[kind].readiness
            if item not in left_out
        ]
    if section == "technical":
        return [
            f"- **{field['label']}** {_hint(field['hint'])}"
            for field in words["fields"]
        ]
    return []


def render(
    kind: str,
    lang: str = DEFAULT_LANG,
    layout: Layout = GITHUB_LAYOUT,
    *,
    accepting: bool = True,
) -> str:
    """The template file as the host of `layout` reads it, an issue's setting its
    labels. It says `lang`, in the words of its locale. Not `accepting`, it has no
    acceptance section nor its readiness box."""
    left_out = () if accepting else (ACCEPTANCE,)
    spec = KINDS.get(kind, PULL_REQUEST)
    words_in = locale_for(lang)
    front = kind != PR and not layout.quick_labels
    lines = [
        *(_frontmatter(kind, words_in) if front else []),
        f"<!-- pacenotes:template {kind} -->",
        lang_comment(lang),
        "",
    ]
    for section in (x for x in spec.sections if x not in left_out):
        words = _words(words_in, section, kind)
        lines += [
            f"<!-- pacenotes:section {section} -->",
            f"### {EMOJIS[section]} {words['title']}",
            "",
            _hint(words["hint"]),
        ]
        content = _content(section, kind, words, left_out)
        if content:
            lines += ["", *content]
        lines += ["", "---", ""]
    if kind == PR:
        lines += [CLOSES, "Closes #", ""]
    elif layout.quick_labels:
        lines += [" ".join(["/label", *(f'~"{x}"' for x in KINDS[kind].labels)]), ""]
    return "\n".join(lines)


def _frontmatter(kind: str, words_in: str) -> list[str]:
    about = locale(words_in)["kinds"][kind]
    return [
        "---",
        f"name: {json.dumps(about['name'], ensure_ascii=False)}",
        f"about: {json.dumps(about['about'], ensure_ascii=False)}",
        f"labels: {json.dumps(list(KINDS[kind].labels))}",
        "---",
        "",
    ]


def split_meta(text: str, source: str = "the template") -> tuple[dict[str, Any], str]:
    """The front matter, read as YAML, and the body after it; without one, the labels
    the body's `/label` lines set, and the body without them. A front matter that is
    not a YAML mapping is refused, naming `source`."""
    front, quick, body = _cut(text)
    if front is None:
        return ({"labels": quick} if quick else {}), body
    from ruamel.yaml import YAML

    try:
        meta = YAML(typ="safe", pure=True).load(front)
    except Exception as error:
        raise TemplateError(
            f"{source}: its front matter is not valid YAML: {_yaml_problem(error)}"
        ) from None
    if meta is None:
        return {}, body
    if not isinstance(meta, dict):
        raise TemplateError(f"{source}: its front matter is not a YAML mapping")
    return meta, body


def _yaml_problem(error: Exception) -> str:
    """ruamel's error on one line, at its line of the template's file, which the
    front matter starts on the second of."""
    problem = getattr(error, "problem", None) or str(error).strip().splitlines()[0]
    mark = getattr(error, "problem_mark", None)
    return f"{problem} (line {mark.line + 2})" if mark is not None else problem


def body_of(text: str) -> str:
    """A template's body, its front matter or its `/label` lines cut, not read."""
    return _cut(text)[2]


def _cut(text: str) -> tuple[str | None, list[str], str]:
    """A template's front matter, None for none; the labels its `/label` lines set
    when it has none; and its body without either."""
    found = FRONTMATTER.match(text)
    if found:
        return found.group(1) or "", [], text[found.end() :]
    actions = markdown.outside_code(QUICK_LABELS, text)
    if not actions:
        return None, [], text
    quick = [a or b for action in actions for a, b in QUICK_LABEL.findall(action[1])]
    body = text
    for action in reversed(actions):
        body = body[: action.start()] + body[action.end() :]
    return None, quick, body.rstrip("\n") + "\n"


def _template(
    root: Path | None, kind: str, layout: Layout | None, inherits: Inherits | None
) -> tuple[str, str] | None:
    """The text of the template of that kind and where it came from: the repository's
    own, where `layout` puts it, else the one it inherits; None for neither."""
    own = repo_template(root, kind, layout) if root else None
    if own is not None and root is not None:
        return content(own), str(own.relative_to(root))
    found = inherited(root, kind, layout, inherits)
    if found is not None and inherits is not None:
        return found.text, inherits.source(found)
    return None


def inherited(
    root: Path | None, kind: str, layout: Layout | None, inherits: Inherits | None
) -> InheritedTemplate | None:
    """The template of that kind the repository inherits, when it has none of its own:
    on a host where any of its own hides those inherited, none when it has one."""
    if inherits is None or (root and repo_template(root, kind, layout)):
        return None
    if root and layout and layout.own_hides_inherited and _has_own(root, kind, layout):
        return None
    return inherits.template(kind)


def inherited_language(
    root: Path | None, layout: Layout | None, inherits: Inherits | None
) -> str:
    """The language the first template the repository inherits to tell one tells,
    those left out included."""
    whole = inherits.whole if inherits else None
    for kind in (*KINDS, PR):
        found = inherited(root, kind, layout, whole)
        if found and told_in(found.text):
            return told_in(found.text)
    return ""


def _has_own(root: Path, kind: str, layout: Layout) -> bool:
    """Whether the repository has a template of its own of that family, issues' (an
    issue form or the folder's configuration included) or pull requests'."""
    if kind == PR:
        return bool(pr_templates(root, layout))
    folder = root / layout.issues
    return folder.is_dir() and any(path.is_file() for path in folder.iterdir())


def body_for(
    kind: str,
    lang: str | None,
    start: Path,
    repo: str | None = None,
    layout: Layout | None = None,
    inherits: Inherits | None = None,
) -> tuple[str, list[str], str]:
    """The body of a new issue of that kind, or of a pull request, the labels its
    template sets, and where it came from: the repository's own template, where
    `layout` puts it, else the one it inherits, else pacenotes' in `lang`, by default
    the language of the repository's other templates. The body says its language.
    A checkout of another repository than `repo` has no say."""
    root = repo_root(start)
    if root and repo and not git.is_checkout_of(repo, root):
        root = None
    lang = asked(lang)
    found = _template(root, kind, layout, inherits)
    if found is not None:
        source = found[1]
        meta, body = split_meta(found[0], source)
        told = lang or _told(body) or _repo_told(root)
        header = parse(body)[0]
        if told and not markdown.outside_code(LANG, header):
            line = lang_comment(told)
            marker = markdown.outside_code(MARKER, header)
            at = marker[0].end() if marker else 0
            body = f"{body[:at]}\n{line}{body[at:]}" if marker else f"{line}\n{body}"
    else:
        lang = lang or repo_language(root, inherited_language(root, layout, inherits))
        source = f"pacenotes ({lang})"
        meta, body = split_meta(render(kind, lang, accepting=accepts(root)), source)
    labels = meta.get("labels")
    if labels is None:
        labels = list(KINDS.get(kind, PULL_REQUEST).labels)
    elif isinstance(labels, str):
        labels = [label.strip() for label in labels.split(",") if label.strip()]
    elif not isinstance(labels, list) or not all(
        isinstance(label, str) for label in labels
    ):
        raise TemplateError(
            f"{source}: its labels are neither a list of names nor a comma-separated "
            f"string (quote a name YAML would read otherwise)"
        )
    return body, labels, source


def sections_of(
    body: str,
    labels: Iterable[str],
    start: Path,
    repo: str | None = None,
    layout: Layout | None = None,
    inherits: Inherits | None = None,
) -> tuple[str, ...]:
    """The sections of the issue's template: its kind told by its marker, else by its
    label; the repository's own template of it, where `layout` puts it, else the one
    it inherits, else pacenotes'. None when nothing tells its kind. A checkout of
    another repository than `repo` has no say."""
    told = marked(parse(body)[0])
    kind = told or kind_of(list(labels)) or ""
    if kind not in KINDS:
        return ()
    root = repo_root(start)
    if root and repo and not git.is_checkout_of(repo, root):
        root = None
    found = _template(root, kind, layout, inherits)
    if found is None:
        return KINDS[kind].sections
    return tuple(section.id for section in parse(body_of(found[0]))[1])


def with_section(body: str, labels: Iterable[str], section: str) -> str | None:
    """The body with a section it lacks of pacenotes' template of its kind, empty,
    titled in its language, where that template puts it; None when that template
    has no such section or nothing tells the kind."""
    kind = marked(parse(body)[0]) or kind_of(list(labels)) or ""
    if kind not in KINDS or section not in KINDS[kind].sections:
        return None
    words = _words(locale_for(language_of(body)), section, kind)
    heading = f"### {EMOJIS[section]} {words['title']}"
    return insert(body, Section(section, heading, ""), KINDS[kind].sections)


def repo_root(start: Path) -> Path | None:
    for folder in (start, *start.parents):
        if (folder / ".git").exists():
            return folder
    return None


def repo_template(root: Path, kind: str, layout: Layout | None = None) -> Path | None:
    """The repository's own template of that kind: a file of its issue templates, or
    of its pull request ones, where `layout` puts them (every host's, for none),
    carrying pacenotes' marker for it."""
    files = pr_templates(root, layout) if kind == PR else issue_templates(root, layout)
    for path in files:
        if marked(glance(path)) == kind:
            return path
    return None


def marked(text: str) -> str:
    """The kind pacenotes' marker gives the template, '' for none: one shown in code is
    text."""
    found = markdown.outside_code(MARKER, text)
    return found[0][1] if found else ""


def issue_templates(root: Path, layout: Layout | None = None) -> list[Path]:
    """The files the host of `layout` reads as issue templates, each host's for none."""
    layouts = LAYOUTS if layout is None else (layout,)
    return [
        path
        for x in layouts
        for path in sorted((root / x.issues).glob("*.md"))
        if path != root / x.change_request
    ]


def pr_templates(root: Path, layout: Layout | None = None) -> list[Path]:
    """The files the host of `layout` reads as pull request templates, each host's
    for none: GitHub's in any case, then GitLab's, its default first."""
    found = []
    github = layout in (None, GITHUB_LAYOUT)
    for folder in (root / name for name in PR_FOLDERS if github):
        for path in sorted(folder.iterdir()) if folder.is_dir() else []:
            if path.name.lower() == "pull_request_template" and path.is_dir():
                found += sorted(path.iterdir())
            elif path.stem.lower() == "pull_request_template":
                found.append(path)
    if layout in (None, GITLAB_LAYOUT):
        found += sorted(
            (root / MR_FOLDER).glob("*.md"),
            key=lambda path: (path.stem != "Default", path),
        )
    if layout in (None, FILES_LAYOUT):
        found.append(root / FILES_LAYOUT.change_request)
    return [p for p in found if p.suffix.lower() in (".md", ".txt") and p.is_file()]


def blank_description(
    start: Path, layout: Layout | None = None, inherits: Inherits | None = None
) -> str:
    """What a pull request's description holds before anyone writes it: the
    repository's template where `layout` puts it, pacenotes' or not, else the one it
    inherits, else pacenotes' own."""
    root = repo_root(start)
    own = root and (
        repo_template(root, PR, layout) or foreign_pr_template(root, layout)
    )
    if own:
        return glance(own)
    found = inherited(root, PR, layout, inherits)
    return found.text if found else render(PR)


def foreign_pr_template(root: Path | None, layout: Layout | None = None) -> Path | None:
    """The pull request template of a repository that has one where `layout` puts it,
    and not pacenotes'."""
    if root is None or repo_template(root, PR, layout):
        return None
    return next(iter(pr_templates(root, layout)), None)
