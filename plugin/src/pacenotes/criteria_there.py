"""The acceptance criteria as they are in the text of an issue on no template of
pacenotes, upstream's own: a block between two invisible anchors, in the section that
text has for them, else at its end under a plain heading the block then holds.

    <!-- pacenotes:criteria -->
    ## Acceptance criteria

    - [ ] <!-- pacenotes:ac AC-1 --> **AC-1** When …, then ….
    <!-- pacenotes:criteria-end -->

The rest of the text is never changed, not even its line ends. `laid` gives the text as
the commands read one, the block as its acceptance section; `split` cuts it back."""

from __future__ import annotations

import re
from dataclasses import dataclass

from pacenotes import markdown
from pacenotes.acceptance import ACCEPTANCE
from pacenotes.sections import Section, parse, render, without_hints
from pacenotes.templates import languages, locale

START = re.compile(r"^<!-- pacenotes:criteria -->[ \t]*(?:\r?\n|\Z)", re.M)
END = re.compile(r"^<!-- pacenotes:criteria-end -->[ \t]*(?:\r?\n|\Z)", re.M)
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*\r?$", re.M)
OTHER_NAMES = ("acceptance", "definition of done", "success criteria")


class TornError(Exception):
    """A block whose anchors are not one start then one end."""


@dataclass(frozen=True)
class Block:
    """Where the criteria are in a text, their heading when the block holds one, and
    themselves."""

    start: int
    end: int
    heading: str
    content: str


def find(text: str) -> Block | None:
    starts = markdown.outside_code(START, text)
    ends = markdown.outside_code(END, text)
    if not starts and not ends:
        return None
    if len(starts) != 1 or len(ends) != 1 or ends[0].start() < starts[0].end():
        raise TornError(
            "the anchors around its acceptance criteria, `<!-- pacenotes:criteria -->` "
            "before and `<!-- pacenotes:criteria-end -->` after, are not both there "
            "once: put them back, or take both out"
        )
    held = text[starts[0].end() : ends[0].start()].replace("\r\n", "\n").strip("\n")
    first, _, rest = held.partition("\n")
    heading = first if HEADING.match(first) else ""
    content = rest if heading else held
    return Block(starts[0].start(), ends[0].end(), heading, content.strip("\n"))


def without(text: str) -> str:
    """The text without the block."""
    block = find(text)
    return text[: block.start] + text[block.end :] if block else text


def bare(content: str) -> str:
    """The criteria of an acceptance section, '' for its hint alone."""
    return without_hints(content).strip("\n")


def laid(text: str, block: Block) -> str:
    """The text with the block as its acceptance section, for the commands to read."""
    above = [found[0] for found in markdown.outside_code(HEADING, text[: block.start])]
    heading = block.heading or (above[-1].strip() if above else "")
    section = Section(ACCEPTANCE, heading, block.content)
    before = text[: block.start].rstrip() + "\n\n" + text[block.end :].lstrip()
    return render(before.rstrip() + "\n\n", [section])


def content_of(body: str) -> str:
    """The criteria of a body's acceptance section, '' when it has none."""
    _, sections = parse(body)
    return next((bare(s.content) for s in sections if s.id == ACCEPTANCE), "")


def filled(body: str, content: str) -> str:
    """The body with that content as its acceptance section's, which it is given when
    it lacks one."""
    before, sections = parse(body)
    section = next((s for s in sections if s.id == ACCEPTANCE), None)
    if section is None:
        section = Section(ACCEPTANCE, "### Acceptance criteria", "")
        sections.append(section)
    section.content = content
    return render(before, sections)


def split(body: str) -> tuple[str, Section | None]:
    """A body cut into the text before its sections and its acceptance section, when
    that is its only one."""
    before, sections = parse(body)
    if [section.id for section in sections] != [ACCEPTANCE]:
        return body, None
    return before, sections[0]


def put(text: str, content: str, title: str) -> str:
    """The text with these criteria: in its block, else in a new one, in the section
    it has for them, else at its end under the heading `title`."""
    line_end = "\r\n" if "\r\n" in text else "\n"
    block = find(text)
    if block:
        return _joined(text, block.start, block.end, block.heading, content, line_end)
    at = _place(text, title)
    if at is not None:
        return _joined(text, at, at, "", content, line_end)
    levels = [len(found[1]) for found in markdown.outside_code(HEADING, text)]
    heading = f"{'#' * min(levels, default=2)} {title}"
    return _joined(text, len(text), len(text), heading, content, line_end)


def _joined(
    text: str, start: int, end: int, heading: str, content: str, line_end: str
) -> str:
    parts = ["<!-- pacenotes:criteria -->"]
    parts += [heading, ""] if heading else []
    parts += [content, "", "<!-- pacenotes:criteria-end -->"]
    block = line_end.join("\n".join(parts).split("\n")) + line_end
    before, after = text[:start], text[end:]
    if start == end:
        if before and not before.endswith("\n"):
            block = line_end + block
        if before.strip() and not re.search(r"\n[ \t]*\r?\n\Z", before):
            block = line_end + block
        if after:
            block += line_end
    return before + block + after


def _place(text: str, title: str) -> int | None:
    """The end of the section the text has for the acceptance criteria."""
    names = _names() | {_plain(title)}
    headings = markdown.outside_code(HEADING, text)
    for index, found in enumerate(headings):
        if _plain(found[2]) in names:
            level = len(found[1])
            rest = (h.start() for h in headings[index + 1 :] if len(h[1]) <= level)
            return next(rest, len(text))
    return None


def _names() -> set[str]:
    titles = [locale(lang)["sections"][ACCEPTANCE]["title"] for lang in languages()]
    return {_plain(name) for name in (*titles, *OTHER_NAMES)}


def _plain(heading: str) -> str:
    return " ".join(re.sub(r"[\W_]+", " ", heading).split()).casefold()


def title_of(section: Section) -> str:
    """The words of a section's heading, without its mark nor its emoji."""
    return re.sub(r"^[\W_]+", "", section.heading) or "Acceptance criteria"
