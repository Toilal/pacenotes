"""A pull request's description: the sections of its template, the lines that close
issues, and the commit it was written at. It is cut into parts that joined again give
the same text, so that writing one changes no other."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from pacenotes.sections import SEPARATOR, Section, SectionError, read

CAUSE = "cause"
CLOSES = "<!-- pacenotes:closes -->"
WRITTEN = re.compile(r"\A<!-- pacenotes:written ([0-9a-f]{40}) -->[ \t]*\n?")
KEYWORD = r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)"
ISSUE = r"(?:(?:[\w.-]+/[\w.-]+)?#\d*|https?://[^\s,]+/issues/\d+)"
CLOSING_LINE = re.compile(
    rf"^[ \t]*(?:[-*][ \t]+)?{KEYWORD}:?[ \t]+{ISSUE}"
    rf"(?:[ \t,.;&]+(?:(?:and[ \t]+)?{KEYWORD}:?[ \t]+)?{ISSUE})*[ \t,.;]*$",
    re.I | re.M,
)
STARTS_CLOSING = re.compile(
    rf"^[ \t]*(?:[-*][ \t]+)?{KEYWORD}:?[ \t]+{ISSUE}", re.I | re.M
)
UNNUMBERED = re.compile(rf"^([ \t]*{KEYWORD}:?[ \t]+#)[ \t]*$", re.I | re.M)
RULE = re.compile(r"(?:\A|(?<=\n))[ \t]*\n---[ \t]*(?:\n|\Z)")
NEW_BLOCK = r"\n[ \t]*(?:\n|<!--|#{1,6}[ \t]|[-*+][ \t]|\d+[.)][ \t]|>|```|~~~|---)"
CODE_OR_COMMENT = re.compile(
    r"(?P<code>^[ \t]*(?:(?P<back>```+)[^`\n]*|(?P<tilde>~~~+)(?!~)[^\n]*)$"
    r".*?^[ \t]*(?:(?P=back)`*|(?P=tilde)~*)[ \t]*$|"
    rf"(?<![\\`])(?P<tick>`+)(?!`)(?:(?!{NEW_BLOCK}).)+?(?<!`)(?P=tick)(?!`))|"
    rf"^ {{0,3}}<!--.*?-->|<!--(?:(?!{NEW_BLOCK}).)*?-->",
    re.M | re.S,
)
LEFT_OPEN = re.compile(r"^ {0,3}(?:```+[^`\n]*$|~~~|<!--)", re.M)
ANCHOR = re.compile(r"<!-- pacenotes:(?:section ([a-z_]+)|closes) -->")


@dataclass
class Part:
    """A section as it is written, or what closes issues (`CLOSES`), or, with no id,
    what comes before them."""

    id: str
    text: str

    def section(self) -> Section:
        return read(self.id, self.text.partition("\n")[2])

    def fill(self, content: str) -> None:
        anchor, _, rest = self.text.rstrip().partition("\n")
        heading = self.section().heading
        lines = [anchor, *([heading] if heading else []), "", content.strip("\n")]
        if SEPARATOR.search(rest):
            lines += ["", "---"]
        self.text = "\n".join([*lines, "", ""])


def _plain(text: str) -> str:
    """The text with dots for its code and blanks for its comments, where GitHub reads
    neither an issue to close nor a line of Markdown. Each character keeps its place."""

    def hide(found: re.Match[str]) -> str:
        return re.sub(r"[^\n]", "." if found["code"] else " ", found[0])

    return CODE_OR_COMMENT.sub(hide, text)


def whole(text: str, where: str) -> str:
    """The text, unless GitHub would take all that follows it for code or a comment."""
    if LEFT_OPEN.search(_plain(text.replace("\r\n", "\n"))):
        raise SectionError(f"{where}: a code block or a comment is never closed")
    return text


def closes(body: str, number: int) -> bool:
    plain = _plain(body.replace("\r\n", "\n"))
    return re.search(rf"\b{KEYWORD}:?\s+#{number}\b", plain, re.I) is not None


def with_closes(body: str, number: int) -> str:
    """The description closing that issue: its `Closes #` completed, else one added."""
    blanks = list(UNNUMBERED.finditer(_plain(body)))
    if blanks:
        end = blanks[-1].end(1)
        return f"{body[:end]}{number}{body[end:].lstrip(' ')}"
    if closes(body, number):
        return body
    body = body.strip("\n")
    return (f"{body}\n\n" if body else "") + f"Closes #{number}\n"


def signed(body: str, commit: str) -> str:
    """The description, saying the commit it was written at."""
    return f"<!-- pacenotes:written {commit} -->\n{WRITTEN.sub('', body)}"


def written_at(body: str) -> str:
    """The commit it was written at, '' when it names none."""
    found = WRITTEN.match(body)
    return found[1] if found else ""


def _anchors(body: str) -> list[tuple[int, str]]:
    """Where each part starts, with its id: an anchor shown in code is not one."""
    found = []
    for token in CODE_OR_COMMENT.finditer(body):
        anchor = ANCHOR.fullmatch(token[0])
        if not anchor:
            continue
        line = body[body.rfind("\n", 0, token.start()) + 1 :].partition("\n")[0]
        if line.rstrip() == token[0]:
            found.append((token.start(), anchor[1] or CLOSES))
    return found


def _closing_at(text: str) -> int:
    """Where the lines that close issues start in a last part they have no anchor in:
    after the line drawn above the first of them, which ends a section, else at it."""
    plain = _plain(text)
    first = STARTS_CLOSING.search(plain)
    at = first.start() if first else len(text)
    drawn = [line.end() for line in RULE.finditer(plain) if line.start() < at]
    return drawn[-1] if drawn else at


def _parts(body: str) -> list[Part]:
    anchors = _anchors(body)
    ends = [start for start, _ in anchors[1:]] + [len(body)]
    parts = [Part("", body[: anchors[0][0] if anchors else len(body)])]
    parts += [Part(name, body[at:end]) for (at, name), end in zip(anchors, ends)]
    if all(part.id != CLOSES for part in parts):
        last = parts[-1]
        at = _closing_at(last.text)
        parts.append(Part(CLOSES, last.text[at:]))
        last.text = last.text[:at]
    return parts


def _of_sections(parts: list[Part]) -> list[Part]:
    return [part for part in parts if part.id not in ("", CLOSES)]


def _visible(text: str) -> str:
    """What GitHub shows of it: its comments left out, but for those in code."""
    return CODE_OR_COMMENT.sub(lambda found: found["code"] or "", text).strip()


def sections(body: str) -> list[Section]:
    return [part.section() for part in _of_sections(_parts(body))]


def _written(part: Part) -> str:
    """What a part shows, but for the issues it closes."""
    if part.id in ("", CLOSES):
        return _visible(CLOSING_LINE.sub("", part.text))
    return _visible(part.section().content)


def _own(body: str, template: str) -> list[Part]:
    """The parts that show something, other than what the template has there."""
    blank = {part.id: _written(part) for part in _parts(template)}
    return [p for p in _parts(body) if _written(p) not in ("", blank.get(p.id))]


def empty(body: str, template: str) -> list[str]:
    """The sections left as the template has them, or with nothing in them."""
    own = [part.id for part in _own(body, template)]
    return [section.id for section in sections(body) if section.id not in own]


def says(body: str, template: str) -> bool:
    """Whether it holds more than the template to fill and the issues it closes."""
    return bool(_own(body, template))


def laid_on(template: str, body: str) -> str:
    """The template, closing the issues that a description saying nothing else does."""
    closing = _visible(body)
    if not closing:
        return template
    blanks = list(UNNUMBERED.finditer(_plain(template)))
    if blanks:
        return template[: blanks[-1].start()] + closing + template[blanks[-1].end() :]
    return f"{template.rstrip()}\n\n{closing}\n"


def fill(
    body: str, contents: Mapping[str, str], template: str, with_cause: bool
) -> str:
    """The description with these sections' content replaced, one it lacks added where
    the template has it, and its closing lines under their anchor. A root cause left
    empty goes unless `with_cause`."""
    parts = _parts(body)
    models = _of_sections(_parts(template))
    for wanted, content in contents.items():
        if all(part.id != wanted for part in parts):
            _insert(parts, wanted, models)
        next(part for part in parts if part.id == wanted).fill(content)
    closing = parts[-1]
    if closing.id == CLOSES and not closing.text.startswith(CLOSES):
        _end_with_a_blank_line(parts[-2])
        closing.text = f"{CLOSES}\n{closing.text.lstrip()}"
    if not with_cause:
        cause = [part for part in _own(body, template) if part.id == CAUSE]
        if not cause and CAUSE not in contents:
            parts = [part for part in parts if part.id != CAUSE]
    return "".join(part.text for part in parts).rstrip() + "\n"


def _insert(parts: list[Part], wanted: str, models: list[Part]) -> None:
    order = [model.id for model in models]
    if wanted not in order:
        present = [part.id for part in _of_sections(parts)]
        known = ", ".join(dict.fromkeys([*order, *present]))
        raise SectionError(
            f"no section {wanted!r} in a pull request (sections: {known}): "
            f"`--body FILE` gives the whole description"
        )
    model = models[order.index(wanted)]
    earlier = order[: order.index(wanted)]
    after = [at + 1 for at, part in enumerate(parts) if part.id in earlier]
    own = [at for at, part in enumerate(parts) if part.id not in ("", CLOSES)]
    at = max(after, default=own[0] if own else 1)
    _end_with_a_blank_line(parts[at - 1])
    parts.insert(at, Part(wanted, model.text.rstrip() + "\n\n"))


def _end_with_a_blank_line(part: Part) -> None:
    if part.text.strip():
        part.text = part.text.rstrip() + "\n\n"


def commit_message(body: str, template: str) -> str:
    """The description as a commit's message: without its comments, what is left as the
    template has it nor the lines between sections."""
    own = [part.id for part in _own(body, template)]
    texts = []
    for part in _parts(body):
        section = part.section()
        if part.id == CLOSES or (not part.id and "" in own):
            texts.append(_visible(part.text))
        elif part.id in own:
            texts.append(_visible(f"{section.heading}\n\n{section.content}"))
    return "\n\n".join(text for text in texts if text) + "\n"
