"""A pull request's description: the sections of its template, the lines that close
issues after them, and the commit it was written at."""

from __future__ import annotations

import re
from collections.abc import Mapping

from pacenotes.sections import Section, SectionError, parse, render

CAUSE = "cause"
CLOSES = "<!-- pacenotes:closes -->"
WRITTEN = re.compile(r"\A<!-- pacenotes:written ([0-9a-f]{40}) -->[ \t]*\n?")
KEYWORD = r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)"
CLOSING_LINE = re.compile(
    rf"(?:[-*]\s+)?(?:{KEYWORD}:?\s+(?:[\w.-]+/[\w.-]+)?#\d*[\s,.]*)+", re.I
)
UNNUMBERED = re.compile(rf"^([ \t]*{KEYWORD}:?[ \t]+#)[ \t]*$", re.I | re.M)
CODE_OR_COMMENT = re.compile(
    r"(?P<code>^(?P<fence>```+|~~~+).*?^(?P=fence)[ \t]*$|"
    r"(?P<tick>`+)(?!`).+?(?<!`)(?P=tick)(?!`))|<!--.*?-->",
    re.M | re.S,
)


def closes(body: str, number: int) -> bool:
    return re.search(rf"\b{KEYWORD}:?\s+#{number}\b", body, re.I) is not None


def with_closes(body: str, number: int) -> str:
    """The description closing that issue: its `Closes #` completed, else one added."""
    body = body.strip("\n")
    if closes(body, number):
        return body + "\n"
    if UNNUMBERED.search(_cut(body)[1]):
        end = list(UNNUMBERED.finditer(body))[-1].end(1)
        return f"{body[:end]}{number}{body[end:].lstrip(' ')}\n"
    return (f"{body}\n\n" if body else "") + f"Closes #{number}\n"


def signed(body: str, commit: str) -> str:
    """The description, saying the commit it was written at."""
    return f"<!-- pacenotes:written {commit} -->\n{WRITTEN.sub('', body)}"


def written_at(body: str) -> str:
    """The commit it was written at, '' when it names none."""
    found = WRITTEN.match(body)
    return found[1] if found else ""


def _cut(body: str) -> tuple[str, str]:
    """The text, and the lines that close issues: all that follows their anchor, else
    the last ones."""
    text, anchor, closing = body.rpartition(f"\n{CLOSES}\n")
    if anchor:
        return text, f"{CLOSES}\n{closing.strip()}"
    lines = body.rstrip().split("\n")
    end = len(lines)
    while end and (
        not lines[end - 1].strip() or CLOSING_LINE.fullmatch(lines[end - 1].strip())
    ):
        end -= 1
    return "\n".join(lines[:end]), "\n".join(lines[end:]).strip()


def _visible(text: str) -> str:
    """What GitHub shows of it: its comments left out, but for those in code."""
    return CODE_OR_COMMENT.sub(lambda found: found["code"] or "", text).strip()


def sections(body: str) -> list[Section]:
    return parse(_cut(body)[0])[1]


def empty(body: str) -> list[str]:
    return [section.id for section in sections(body) if section.empty]


def says(body: str) -> bool:
    """Whether it holds more than a template to fill and the issues it closes."""
    before, found = parse(_cut(body)[0])
    return bool(_visible(before)) or any(not section.empty for section in found)


def laid_on(template: str, body: str) -> str:
    """The template, closing the issues that a description saying nothing else does."""
    closing = _cut(body)[1].replace(CLOSES, "").strip()
    if not closing:
        return template
    return f"{_cut(template)[0].rstrip()}\n\n{CLOSES}\n{closing}\n"


def fill(
    body: str, contents: Mapping[str, str], template: str, with_cause: bool
) -> str:
    """The description with these sections' content replaced, one it lacks added where
    the template has it. A root cause left empty goes unless `with_cause`."""
    text, closing = _cut(body)
    before, found = parse(text)
    order = [section.id for section in sections(template)]
    for wanted, content in contents.items():
        if all(section.id != wanted for section in found):
            _insert(found, wanted, template, order)
        section = next(section for section in found if section.id == wanted)
        section.content = content.strip("\n")
    kept = [s for s in found if with_cause or s.id != CAUSE or not s.empty]
    return f"{render(before, kept)}\n{closing}\n"


def _insert(found: list[Section], wanted: str, template: str, order: list[str]) -> None:
    if wanted not in order:
        known = ", ".join(dict.fromkeys([*order, *(s.id for s in found)]))
        raise SectionError(
            f"no section {wanted!r} in a pull request (sections: {known}): "
            f"`--body FILE` gives the whole description"
        )
    earlier = order[: order.index(wanted)]
    at = max((i + 1 for i, s in enumerate(found) if s.id in earlier), default=0)
    found.insert(at, next(s for s in sections(template) if s.id == wanted))


def commit_message(body: str) -> str:
    """The description as a commit's message: without its comments, the sections left
    empty nor the lines between sections."""
    text, closing = _cut(body)
    before, found = parse(text)
    filled = [f"{s.heading}\n\n{s.content}" for s in found if not s.empty]
    parts = [_visible(part) for part in (before, *filled, closing)]
    return "\n\n".join(part for part in parts if part) + "\n"
