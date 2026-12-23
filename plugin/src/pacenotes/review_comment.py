"""The review's comment: its words from the issue's language, its layout from
`review_comment.md`, its state in a last line GitHub does not show."""

from __future__ import annotations

import html
import json
import re
from collections.abc import Sequence
from pathlib import Path
from string import Template

from pacenotes.host import Addresses
from pacenotes.links import NONE, Links
from pacenotes.review import (
    AGAIN,
    CLEAN,
    CRITICAL,
    CRITICALITIES,
    DISMISSED,
    FIXED,
    OFF,
    OPEN,
    REVIEWING,
    SETTLE,
    SKIPPED,
    Finding,
    Pass,
    Review,
    ReviewError,
)
from pacenotes.templates import DEFAULT_LANG, locale, locale_for

REASONED = (DISMISSED, SKIPPED)
MARKER = "<!-- pacenotes:review -->"
STATE = re.compile(r"^<!-- pacenotes:review-state (.*) -->\s*$", re.M)
LAYOUT = Path(__file__).with_suffix(".md")
BLOCK = re.compile(r"^%% ([a-z_]+)\n", re.M)
VALUE = re.compile(r"\$(?:\{([a-z_]+)\}|([a-z_]+))")
CODE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")


def of_comment(body: str) -> Review:
    found = STATE.search(body)
    if not found:
        raise ReviewError("the review comment has lost its state")
    try:
        return Review.from_json(json.loads(found[1]))
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        raise ReviewError(
            f"the state of the review comment cannot be read, damaged or written by "
            f"another version of pacenotes: {error}"
        ) from None


def _markdown(text: str) -> str:
    """`text` with nothing left that HTML reads, but in its code spans."""
    parts, end = [], 0
    for span in CODE.finditer(text):
        parts += [html.escape(text[end : span.start()], quote=False), span[0]]
        end = span.end()
    return "".join([*parts, html.escape(text[end:], quote=False)])


def _gravity(finding: Finding) -> int:
    return CRITICALITIES.index(finding.criticality)


def _code_link(text: str, url: str) -> str:
    return f"[`{text}`]({url})" if url else f"`{text}`"


class _Comment:
    def __init__(
        self,
        review: Review,
        addresses: Addresses,
        lang: str,
        links: Links,
        shortened: frozenset[str] = frozenset(),
    ) -> None:
        self.review, self.addresses, self.links = review, addresses, links
        self.shortened = shortened
        self.words: dict[str, str] = locale(locale_for(lang))["review"]
        pieces = BLOCK.split(LAYOUT.read_text(encoding="utf-8"))[1:]
        self.blocks = dict(zip(pieces[::2], pieces[1::2], strict=True))
        marks = self._block("marks").split()
        self.marks = dict(zip(marks[::2], marks[1::2], strict=True))

    def _block(self, name: str) -> str:
        try:
            return self.blocks[name]
        except KeyError:
            raise ReviewError(f"{LAYOUT.name} has no block {name!r}") from None

    def fill(self, name: str, **values: object) -> str:
        """A block of the layout, without the lines a value of which is empty."""
        known = {f"t_{key}": word for key, word in self.words.items()}
        known.update({key: str(value) for key, value in values.items()})
        lines = []
        for line in self._block(name).strip("\n").splitlines():
            used = [braced or bare for braced, bare in VALUE.findall(line)]
            unknown = [key for key in used if key not in known]
            if unknown:
                raise ReviewError(f"{LAYOUT.name}: no value ${unknown[0]} in {name!r}")
            if all(known[key] for key in used):
                lines.append(Template(line).substitute(known))
        return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip("\n")

    def _head(self, number: int) -> str:
        """The commit pass `number` reviewed, the last one for 0 or none yet."""
        passes = self.review.passes
        if 0 < number <= len(passes):
            return passes[number - 1].head
        return passes[-1].head if passes else ""

    def _text(self, text: str, number: int = 0) -> str:
        """A text to show, its references linked at the commit of that pass."""
        return _markdown(self.links.text(text, self._head(number)))

    def _place(self, file: str, line: int | None, number: int) -> tuple[str, str]:
        """Where a finding is, linked, and the preview of those lines."""
        where = file + (f":{line}" if line else "")
        commit = self._head(number)
        url = self.links.file(commit, file, line or 0) if file else ""
        preview = self.links.preview(commit, file, line or 0) if file else ""
        return (_code_link(where, url) if where else ""), preview

    def _reopened(self, finding: Finding) -> str:
        for done in reversed(self.review.passes):
            why = done.checked.get(finding.id)
            if finding.status == OPEN and why:
                return self.fill(
                    "reopened_by", number=done.number, why=self._text(why, done.number)
                )
        return ""

    def _fix(self, finding: Finding) -> str:
        return self.fill(
            "fixed",
            url=self.addresses.commit(finding.commit),
            sha=finding.commit[:7],
            subject=_markdown(finding.note) or " ",
        ).rstrip()

    def finding(self, finding: Finding) -> str:
        status = finding.status
        fixed = status == FIXED
        mark = finding.criticality if status == OPEN else "settled"
        note = html.escape(finding.note, quote=False)
        told = finding.id not in self.shortened
        where, preview = self._place(finding.file, finding.line, finding.found)
        return self.fill(
            "finding",
            mark=self.marks["fixed" if fixed else mark],
            id=finding.id,
            criticality=self.words[finding.criticality],
            title=self._text(finding.title, finding.found),
            where=where if told else "",
            preview=preview if told else "",
            existing=self.words["existing"] if told and finding.pre_existing else "",
            problem=self._text(finding.problem, finding.found) if told else "",
            scenario=self._text(finding.scenario, finding.found) if told else "",
            consequence=self._text(finding.consequence, finding.found) if told else "",
            reopened=self._reopened(finding) if told else "",
            fix=self._fix(finding) if fixed else "",
            same_as=finding.same_as,
            test=_markdown(finding.test_links)
            or (f"`{finding.test}`" if finding.test else ""),
            closed="" if status in (OPEN, FIXED) else self.fill(status, note=note),
            reason=(
                self._text(finding.note, finding.settled_after)
                if status in REASONED
                else ""
            ),
        )

    def _count(self, findings: list[Finding]) -> dict[str, int]:
        return {c: sum(f.criticality == c for f in findings) for c in CRITICALITIES}

    def panel(self, done: Pass) -> str:
        new = self.review.get(done.reported)
        reopened = [key for key, why in done.checked.items() if why]
        first = done.number == 1
        before = done.base if first else self.review.passes[done.number - 2].head
        start = done.start or before
        native, fresh = self.words["native"], self.words["fresh"]
        reviewer = native if first else fresh
        if done.native is not None:
            reviewer = native if done.alone else f"{native} + {fresh}"
        checked = [
            self.fill("reopened", id=key, why=self._text(why, done.number))
            if why
            else self.fill("held", id=key)
            for key, why in done.checked.items()
        ]
        left = sorted((f for f in new if f.status == OPEN), key=_gravity)
        settled = [f for f in new if f.status != OPEN]
        fixed = sum(f.status == FIXED for f in settled)
        return self.fill(
            "pass",
            details=self.fill("unfolded" if left else "folded"),
            number=done.number,
            reviewer=reviewer,
            scope=self.words["whole" if start == done.base else "fixes"],
            at=done.at,
            range=self._range(start, done.head),
            native="" if done.native is None else done.native,
            kept=(done.native or 0) - done.merged - len(done.ruled_out),
            merged=done.merged,
            ruled_out=len(done.ruled_out),
            if_ruled_out=self.words["ruled_out"] if done.ruled_out else "",
            ruled_out_list="\n".join(
                self.fill(
                    "ruled_out",
                    what=" · ".join(
                        [
                            *([f"`{found['where']}`"] if found["where"] else []),
                            self._text(found["title"], done.number),
                        ]
                    ),
                    reason=self._text(found["reason"], done.number),
                )
                for found in done.ruled_out
            ),
            held=len(done.checked) - len(reopened) if done.checked else "",
            reopened=len(reopened) if done.checked else "",
            if_checked=self.words["checked"] if checked else "",
            checked="\n".join(checked),
            findings="\n\n".join(map(self.finding, [*left, *settled])),
            nothing="" if new else self.words["nothing"],
            fixed=fixed if new else "",
            others=len(settled) - fixed if new else "",
            **self._count(new),
        )

    def _range(self, start: str, end: str) -> str:
        shown = f"`{start[:7]}` → `{end[:7]}`"
        url = self.links.compare(start, end)
        return f"[{shown}]({url})" if url else shown

    def _verdict(self) -> str:
        step, words = self.review.next_step(), self.words
        if step == OFF:
            return words["off"]
        if step == REVIEWING:
            return f"{words['reviewing']}: {len(self.review.passes) + 1}"
        if step == CLEAN:
            return words["clean"]
        if step == SETTLE:
            ids = " ".join(f.id for f in sorted(self.review.open(), key=_gravity))
            return f"{words['to_settle']}: {ids}"
        if step == AGAIN:
            ids = " ".join(f.id for f in self.review.to_verify())
            return f"{words['again']}: {ids or words['fresh']}"
        ids = " ".join(f.id for f in self.review.unreviewed())
        return f"{words['stopped']}: {ids or words['fresh']}"

    def text(self) -> str:
        review = self.review
        open_ = review.open()
        closed = [f for f in review.findings if f.status != OPEN]
        fixed = sum(f.status == FIXED for f in closed)
        head = (review.opened or review.passes[-1]).head
        box = "open"
        if review.next_step() == CLEAN:
            box = "clean"
        elif review.next_step() == OFF:
            box = "off"
        elif any(f.criticality == CRITICAL for f in open_):
            box = "danger"
        return self.fill(
            "comment",
            box=self.marks[box],
            verdict=self._verdict(),
            head=_code_link(head[:7], self.links.commit(head)),
            passes=len(review.passes),
            fixed=fixed,
            others=len(closed) - fixed,
            panels="\n\n".join(map(self.panel, review.passes)),
            **self._count(open_),
        )


def render(
    review: Review,
    addresses: Addresses,
    lang: str = DEFAULT_LANG,
    links: Links = NONE,
    limit: int | None = None,
) -> str:
    """The comment, within `limit` bytes when given: settled findings are shortened to
    their heading and outcome, the oldest pass first, until it fits; the state keeps
    them whole."""
    state = json.dumps(review.to_json(), ensure_ascii=False, separators=(",", ":"))
    state = state.replace("<", "\\u003c").replace(">", "\\u003e")

    def body(shortened: Sequence[str] = ()) -> str:
        text = _Comment(review, addresses, lang, links, frozenset(shortened)).text()
        return f"{MARKER}\n{text}\n\n<!-- pacenotes:review-state {state} -->\n"

    whole = body()
    if limit is None or _size(whole) <= limit:
        return whole
    settled = _settled_oldest_first(review)
    if _size(shortest := body(settled)) > limit:
        raise ReviewError(
            f"the review's comment would be {_size(shortest):,} bytes, over the "
            f"{limit:,} its host keeps, even with every settled finding shortened: "
            f"nothing is written"
        )
    low, high = 1, len(settled)
    while low < high:
        middle = (low + high) // 2
        if _size(body(settled[:middle])) <= limit:
            high = middle
        else:
            low = middle + 1
    return body(settled[:low])


def _size(text: str) -> int:
    return len(text.encode("utf-8"))


def _settled_oldest_first(review: Review) -> list[str]:
    """The settled findings, by pass and, within one, as the comment shows them."""
    ids = (
        finding.id
        for done in review.passes
        for finding in review.get(done.reported)
        if finding.status != OPEN
    )
    return list(dict.fromkeys(ids))
