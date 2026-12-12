"""Where a Markdown text holds code and comments, as GitHub reads it: what they show is
neither an anchor, a line of Markdown nor an issue to close."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

FENCE = re.compile(r"(?P<fence>`{3,}(?=[^`]*$)|~{3,})")
BULLET = re.compile(r"(?:[-*+]|\d{1,9}[.)])(?=[ \t]|$)")
RULE = re.compile(r"(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$")
HEADING = re.compile(r"#{1,6}(?:[ \t]|$)")
UNDERLINE = re.compile(r"(?:=+|-+)[ \t]*$")
NEW_BLOCK = r"\n[ \t]*(?:\n|<!--|#{1,6}[ \t]|[-*+][ \t]|\d+[.)][ \t]|>|```|~~~|---)"
INLINE = re.compile(
    rf"(?<![\\`])(?P<tick>`+)(?!`)(?:(?!{NEW_BLOCK}).)+?(?<!`)(?P=tick)(?!`)|"
    rf"<!--(?:-?>|-->|(?:(?!{NEW_BLOCK}).)*?[^-]-->)",
    re.S,
)
PARAGRAPH_END = re.compile(NEW_BLOCK)
QUOTE = 0


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    code: bool


@dataclass
class _Line:
    """A line being read, from the column its containers leave it at."""

    text: str
    at: int = 0
    column: int = 0
    indent: int = field(init=False)

    def __post_init__(self) -> None:
        self._measure()

    def _measure(self) -> None:
        column = self.column
        for char in self.text[self.at :]:
            if char not in " \t":
                break
            column += 4 - column % 4 if char == "\t" else 1
        self.indent = column - self.column

    @property
    def rest(self) -> str:
        return self.text[self.at :].lstrip(" \t")

    @property
    def start(self) -> int:
        return len(self.text) - len(self.rest)

    def skip(self, columns: int) -> None:
        """Past that many columns of blanks; a tab wider than that is left whole."""
        end = self.column + columns
        while self.column < end and self.text[self.at : self.at + 1] in (" ", "\t"):
            wide = 4 - self.column % 4 if self.text[self.at] == "\t" else 1
            if self.column + wide > end:
                break
            self.column += wide
            self.at += 1
        self.column = end
        self._measure()

    def take(self, length: int) -> None:
        """Past its blanks and a marker of that length."""
        self.column += self.indent + length
        self.at = self.start + length
        self._measure()

    def within(self, container: int) -> bool:
        """Whether it goes on in that container, then read from inside it."""
        if container == QUOTE:
            if self.indent > 3 or not self.rest.startswith(">"):
                return False
            self.take(1)
            if self.indent:
                self.skip(1)
            return True
        if self.rest and self.indent < container:
            return False
        self.skip(container)
        return True

    def opens(self, in_paragraph: bool) -> int | None:
        """The container it opens: `QUOTE`, or how far a list item's text is."""
        if self.indent > 3:
            return None
        if self.rest.startswith(">"):
            self.within(QUOTE)
            return QUOTE
        marker = BULLET.match(self.rest)
        if not marker or RULE.match(self.rest):
            return None
        text = self.rest[marker.end() :].strip()
        if in_paragraph and (not text or marker[0][:-1] not in ("", "1")):
            return None
        before = self.indent + marker.end()
        self.take(marker.end())
        gap = self.indent if text and self.indent <= 4 else 1
        self.skip(gap)
        return before + gap


@dataclass
class _Block:
    """Fenced code or a comment being read."""

    start: int
    fence: str = ""

    def ends(self, line: _Line) -> bool:
        if not self.fence:
            return "-->" in line.text
        rest = line.rest.rstrip()
        return (
            line.indent <= 3
            and len(rest) >= len(self.fence)
            and not rest.strip(self.fence[0])
        )


class _Reader:
    def __init__(self, text: str) -> None:
        self.text = text
        self.spans: list[Span] = []
        self.containers: list[int] = []
        self.in_paragraph = False
        self.empty_item = 0
        self.never_closed: list[str] = []
        self.indented: Span | None = None
        self.bases: dict[int, tuple[int, int]] = {}

    def read(self) -> None:
        lines = re.findall(r"[^\n]*\n|[^\n]+", self.text)
        starts = [0]
        for line in lines:
            starts.append(starts[-1] + len(line))
        at = 0
        while at < len(lines):
            at = self._line(lines, starts, at)

    def _line(self, lines: list[str], starts: list[int], at: int) -> int:
        """Reads the line, with the block it opens; returns the next one to read."""
        line = _Line(lines[at].rstrip("\r\n"))
        depth = 0
        while depth < len(self.containers):
            container = self.containers[depth]
            blank = not line.rest and line.indent < container
            if (blank and depth + 1 == self.empty_item) or not line.within(container):
                break
            depth += 1
        continued = self.in_paragraph and depth < len(self.containers)
        opened: list[int] = []
        while True:
            new = line.opens(self.in_paragraph and not continued and not opened)
            if new is None:
                break
            opened.append(new)
        rest = line.rest
        if not rest:
            del self.containers[depth:]
            self.containers += opened
            if opened:
                self.empty_item = len(self.containers) if opened[-1] else 0
            self.in_paragraph = False
            return at + 1
        self.empty_item = 0
        if line.indent > 3 and (not self.in_paragraph or opened):
            del self.containers[depth:]
            self.containers += opened
            self.in_paragraph = False
            self._indented(starts[at] + line.start, starts[at] + len(line.text))
            self.bases[at] = (line.column, line.at)
            return at + 1
        new_block = line.indent <= 3 and (
            FENCE.match(rest)
            or rest.startswith("<!--")
            or HEADING.match(rest)
            or RULE.match(rest)
        )
        if continued and not opened and not new_block:
            return at + 1
        del self.containers[depth:]
        self.containers += opened
        if not new_block:
            underlined = (
                self.in_paragraph
                and not opened
                and line.indent <= 3
                and UNDERLINE.match(rest)
            )
            self.in_paragraph = not underlined
            return at + 1
        self.in_paragraph = False
        return self._block(lines, starts, at, line)

    def _indented(self, start: int, end: int) -> None:
        """An indented line of code, in the block of the one before when only blank
        lines part them: those are the block's."""
        last = self.indented
        if last and self.spans[-1] is last and not self.text[last.end : start].strip():
            self.spans[-1] = Span(last.start, end, True)
        else:
            self.spans.append(Span(start, end, True))
        self.indented = self.spans[-1]

    def _block(self, lines: list[str], starts: list[int], at: int, line: _Line) -> int:
        fenced = FENCE.match(line.rest)
        if not fenced and not line.rest.startswith("<!--"):
            return at + 1
        block = _Block(starts[at] + line.start, fenced["fence"] if fenced else "")
        if self._known_never_closed(block):
            return at + 1
        bases = {at: (line.column, line.at)}
        if not fenced and "-->" in line.rest[2:]:
            end = block.start + line.rest.index("-->", 2) + 3
            self.spans.append(Span(block.start, end, False))
            return at + 1
        for after in range(at + 1, len(lines)):
            inner = _Line(lines[after].rstrip("\r\n"))
            if not all(inner.within(container) for container in self.containers):
                if fenced:
                    end = starts[after - 1] + len(lines[after - 1].rstrip("\r\n"))
                    self.spans.append(Span(block.start, end, True))
                    self.bases.update(bases)
                return after
            bases[after] = (inner.column, inner.at)
            if block.ends(inner):
                end = starts[after] + len(inner.text)
                if not fenced:
                    end = starts[after] + inner.text.index("-->") + 3
                self.spans.append(Span(block.start, end, bool(fenced)))
                if fenced:
                    self.bases.update(bases)
                return after + 1
        if self.containers:
            if fenced:
                end = len(self.text.rstrip("\r\n"))
                self.spans.append(Span(block.start, end, True))
                self.bases.update(bases)
            return len(lines)
        self.never_closed.append(block.fence)
        return at + 1

    def _known_never_closed(self, block: _Block) -> bool:
        """Whether one before it, which any line closing it would close, is not."""
        return any(
            block.fence.startswith(fence) if fence else not block.fence
            for fence in self.never_closed
        )


def spans(text: str) -> list[Span]:
    """Its code and its comments, in order. A block nothing closes is neither: the
    sections after it would be lost."""
    reader = _Reader(text)
    reader.read()
    found = []
    at = 0
    for block in [*reader.spans, Span(len(text), len(text), False)]:
        found += _inline(text, at, block.start)
        found.append(block)
        at = block.end
    return found[:-1]


def _inline(text: str, start: int, end: int) -> list[Span]:
    """The code and comments of the paragraphs between these two places. A comment
    hides up to its first `-->`; after one GitHub finds no end to, it takes no other
    in its paragraph."""
    found = []
    at = no_comment_before = start
    for inline in INLINE.finditer(text, start, end):
        failed = text.rfind("<!--", at, inline.start())
        if failed >= 0:
            paragraph_end = PARAGRAPH_END.search(text, failed, end)
            no_comment_before = paragraph_end.start() if paragraph_end else end
        at = inline.end()
        if inline["tick"]:
            found.append(Span(inline.start(), at, True))
        elif inline.start() >= no_comment_before:
            found += _comments(text, inline.start(), at)
    return found


def _comments(text: str, start: int, end: int) -> list[Span]:
    """The comments a browser reads in that HTML: each hides up to its first `-->`."""
    found = []
    while start >= 0:
        hidden = text.index("-->", start + 2) + 3
        found.append(Span(start, hidden, False))
        start = text.find("<!--", hidden, end)
    return found


def inline_code(text: str) -> list[Span]:
    """Its code spans, outside its code blocks."""
    reader = _Reader(text)
    reader.read()
    blocks = {(span.start, span.end) for span in reader.spans}
    return [
        span
        for span in spans(text)
        if span.code and (span.start, span.end) not in blocks
    ]


def left_open(text: str) -> bool:
    """Whether GitHub would take all that follows it for code or a comment."""
    reader = _Reader(text)
    reader.read()
    return bool(reader.never_closed)


def _code(text: str) -> list[Span]:
    return [span for span in spans(text) if span.code]


def _holding(at: int, code: list[Span]) -> Span | None:
    return next((span for span in code if span.start <= at < span.end), None)


def outside_code(pattern: re.Pattern[str], text: str) -> list[re.Match[str]]:
    """The pattern's matches outside code: one whose first character that is not blank
    is in code is text, and the search goes on after that code."""
    code = _code(text)
    found: list[re.Match[str]] = []
    at = 0
    while at <= len(text) and (match := pattern.search(text, at)):
        shown = match[0]
        first = match.start()
        if shown.strip():
            first += len(shown) - len(shown.lstrip())
        holder = _holding(first, code)
        if holder:
            at = holder.end
            continue
        found.append(match)
        at = max(match.end(), match.start() + 1)
    return found


def sub_outside_code(
    pattern: re.Pattern[str],
    put: str | Callable[[re.Match[str]], str],
    text: str,
) -> str:
    """The text with the pattern's matches outside code replaced, `put` taken as it
    is."""
    out, at = [], 0
    for found in outside_code(pattern, text):
        out += [text[at : found.start()], put if isinstance(put, str) else put(found)]
        at = found.end()
    return "".join([*out, text[at:]])


def without_code(text: str) -> str:
    """The text without what its code shows."""
    out, at = "", 0
    for span in _code(text):
        out += text[at : span.start]
        at = span.end
    return out + text[at:]


def code_lines(text: str) -> list[bool]:
    """For each of its lines, whether a code block holds part of it."""
    reader = _Reader(text)
    reader.read()
    blocks = [span for span in reader.spans if span.code]
    found, at = [], 0
    for line in text.splitlines(keepends=True):
        end = at + len(line)
        found.append(any(b.start < end and at < b.end for b in blocks))
        at = end
    return found


def code_bases(text: str) -> list[tuple[int, int] | None]:
    """For each of its lines a code block holds, the column its containers leave it
    at and the index there: what the code shows on it follows from them alone."""
    reader = _Reader(text)
    reader.read()
    return [reader.bases.get(at) for at in range(len(text.splitlines()))]
