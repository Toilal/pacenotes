"""An issue body cut at its `pacenotes:section` anchors: each section's heading and
content, read or replaced without touching the rest; and the readiness checklist's
boxes, ticked by their `pacenotes:check` anchors. What a code block shows is text: an
anchor, a box or a hint in it is none."""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from pacenotes import markdown

ANCHOR = re.compile(r"^<!-- pacenotes:section ([a-z_]+) -->[ \t]*\n?", re.M)
HINT = re.compile(r"<!--(?! pacenotes:).*?-->", re.S)
WRITTEN_ANCHOR = re.compile(
    r"^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*\n(?:[ \t]*\n)*"
    r"<!-- pacenotes:section ([a-z_]+) -->",
    re.M,
)
SEPARATOR = re.compile(r"\n*^---[ \t]*\s*\Z", re.M)
CHECKBOX = re.compile(r"^\s*[-*] \[([ xX])\]", re.M)
CHECK = re.compile(r"^(\s*[-*] \[)([ xX])(\] <!-- pacenotes:check ([a-z_]+) -->)", re.M)
READINESS = "readiness"


@dataclass
class Section:
    id: str
    heading: str
    content: str

    @property
    def empty(self) -> bool:
        return not without_hints(self.content).strip()

    @property
    def checked(self) -> tuple[int, int]:
        boxes = markdown.outside_code(CHECKBOX, self.content)
        return sum(box[1] != " " for box in boxes), len(boxes)

    def text(self) -> str:
        parts = [f"<!-- pacenotes:section {self.id} -->", self.heading, ""]
        if self.content:
            parts += [self.content, ""]
        return "\n".join([*parts, "---", "", ""])


def without_hints(text: str) -> str:
    """The text without its hint comments, pacenotes' anchors kept."""
    bare = markdown.sub_outside_code(HINT, "", text)
    return markdown.sub_outside_code(re.compile(r"\n{3,}"), "\n\n", bare).strip("\n")


class SectionError(Exception):
    pass


def read(section: str, text: str) -> Section:
    """A section from what follows its anchor."""
    chunk = SEPARATOR.sub("", text.rstrip())
    heading, _, content = chunk.partition("\n")
    if not heading.startswith("#"):
        heading, content = "", chunk
    return Section(section, heading, content.strip("\n"))


def parse(body: str) -> tuple[str, list[Section]]:
    """What comes before the first anchor, and the sections."""
    anchors = markdown.outside_code(ANCHOR, body)
    if not anchors:
        return body, []
    sections = []
    for index, anchor in enumerate(anchors):
        end = anchors[index + 1].start() if index + 1 < len(anchors) else len(body)
        sections.append(read(anchor.group(1), body[anchor.end() : end]))
    return body[: anchors[0].start()], sections


def render(prefix: str, sections: list[Section]) -> str:
    return prefix + "".join(section.text() for section in sections).rstrip() + "\n"


def find(sections: list[Section], wanted: str) -> Section:
    for section in sections:
        if section.id == wanted:
            return section
    present = ", ".join(section.id for section in sections) or "none"
    raise SectionError(f"no section {wanted!r} in this issue (sections: {present})")


def insert(body: str, section: Section, order: Sequence[str]) -> str:
    """The body with a section it lacks, after the last one it has of those `order`
    puts before it, else at the end."""
    prefix, sections = parse(body)
    before = set(order[: order.index(section.id)])
    at = max(
        (index + 1 for index, s in enumerate(sections) if s.id in before),
        default=len(sections),
    )
    sections.insert(at, section)
    return render(prefix, sections)


def fill(body: str, contents: Mapping[str, str], template: Collection[str] = ()) -> str:
    """The body with each named section's content replaced, its hint with it; refused
    for a section where a block left open hides others, which it would erase."""
    prefix, sections = parse(body)
    present = {section.id for section in sections}
    for wanted, content in contents.items():
        section = find(sections, wanted)
        hidden = _hidden(section.content, template, present)
        if hidden:
            raise SectionError(
                f"{wanted}: it shows the sections {', '.join(hidden)} in code, so "
                f"filling it would erase them if a block left open in it hides them: "
                f"close that block on the issue first, or, for an example quoting "
                f"them, edit the section there"
            )
        section.content = content.strip("\n")
    return render(prefix, sections)


def _hidden(content: str, template: Collection[str], present: set[str]) -> list[str]:
    """The sections a block left open in a section's content hides, as far as anything
    tells them from an example quoting them: the anchors it shows in code of sections
    the issue has nowhere else, of its template or right after the
    line written before each section, `---` or any other rule."""
    written = {found[2] for found in WRITTEN_ANCHOR.finditer(content)}
    shown = [found[1] for found in ANCHOR.finditer(content)]
    return [
        id_
        for id_ in dict.fromkeys(shown)
        if id_ not in present and (id_ in written or id_ in template)
    ]


def replace(
    body: str, wanted: str, content: str, template: Collection[str] = ()
) -> str:
    return fill(body, {wanted: content}, template)


def read_fills(pairs: Iterable[str], whole: bool = True) -> dict[str, str]:
    """`ID=FILE` pairs read into each section's new content; with `whole`, a text
    whose code block or comment is never closed is refused."""
    contents = {}
    for pair in pairs:
        wanted, sep, path = pair.partition("=")
        if not sep or not wanted or not path:
            raise SectionError(f"--fill takes ID=FILE, not {pair!r}")
        content = Path(path).read_text(encoding="utf-8")
        if whole and markdown.left_open(content.replace("\r\n", "\n")):
            raise SectionError(
                f"{path}: a code block or a comment is never closed: GitHub would "
                f"show all that follows it as code"
            )
        contents[wanted] = content
    return contents


def checks(body: str) -> list[tuple[str, bool]]:
    """The readiness boxes: each one's id and whether it is ticked."""
    _, sections = parse(body)
    content = next((s.content for s in sections if s.id == READINESS), "")
    return [
        (found.group(4), found.group(2) != " ")
        for found in markdown.outside_code(CHECK, content)
    ]


def tick(body: str, items: Iterable[str] | None, ticked: bool = True) -> str:
    """The body with the readiness boxes named (all of them for None) ticked or not.
    All of none is no change: the bug template has no readiness checklist."""
    prefix, sections = parse(body)
    if items is None and sections and all(s.id != READINESS for s in sections):
        return body
    readiness = find(sections, READINESS)
    present = [
        found.group(4) for found in markdown.outside_code(CHECK, readiness.content)
    ]
    wanted = set(present) if items is None else set(items)
    unknown = sorted(wanted - set(present))
    if unknown:
        raise SectionError(
            f"no box {', '.join(unknown)} in the readiness checklist "
            f"(boxes: {', '.join(present) or 'none'})"
        )
    mark = "x" if ticked else " "
    readiness.content = markdown.sub_outside_code(
        CHECK,
        lambda m: (
            m.group(1) + (mark if m.group(4) in wanted else m.group(2)) + m.group(3)
        ),
        readiness.content,
    )
    return render(prefix, sections)
