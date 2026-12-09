"""An issue body cut at its `pacenotes:section` anchors: each section's heading and
content, read or replaced without touching the rest."""

from __future__ import annotations

import re
from dataclasses import dataclass

ANCHOR = re.compile(r"^<!-- pacenotes:section ([a-z_]+) -->[ \t]*\n?", re.M)
HINT = re.compile(r"<!--(?! pacenotes:).*?-->", re.S)
SEPARATOR = re.compile(r"\n*^---[ \t]*\s*\Z", re.M)
CHECKBOX = re.compile(r"^\s*[-*] \[([ xX])\]", re.M)


@dataclass
class Section:
    id: str
    heading: str
    content: str

    @property
    def empty(self) -> bool:
        return not HINT.sub("", self.content).strip()

    @property
    def checked(self) -> tuple[int, int]:
        boxes = CHECKBOX.findall(self.content)
        return sum(box != " " for box in boxes), len(boxes)

    def text(self) -> str:
        parts = [f"<!-- pacenotes:section {self.id} -->", self.heading, ""]
        if self.content:
            parts += [self.content, ""]
        return "\n".join([*parts, "---", "", ""])


class SectionError(Exception):
    pass


def parse(body: str) -> tuple[str, list[Section]]:
    """What comes before the first anchor, and the sections."""
    anchors = list(ANCHOR.finditer(body))
    if not anchors:
        return body, []
    sections = []
    for index, anchor in enumerate(anchors):
        end = anchors[index + 1].start() if index + 1 < len(anchors) else len(body)
        chunk = SEPARATOR.sub("", body[anchor.end() : end].rstrip())
        heading, _, content = chunk.partition("\n")
        if not heading.startswith("#"):
            heading, content = "", chunk
        sections.append(Section(anchor.group(1), heading, content.strip("\n")))
    return body[: anchors[0].start()], sections


def render(prefix: str, sections: list[Section]) -> str:
    return prefix + "".join(section.text() for section in sections).rstrip() + "\n"


def find(sections: list[Section], wanted: str) -> Section:
    for section in sections:
        if section.id == wanted:
            return section
    present = ", ".join(section.id for section in sections) or "none"
    raise SectionError(f"no section {wanted!r} in this issue (sections: {present})")


def replace(body: str, wanted: str, content: str) -> str:
    prefix, sections = parse(body)
    find(sections, wanted).content = content.strip("\n")
    return render(prefix, sections)
