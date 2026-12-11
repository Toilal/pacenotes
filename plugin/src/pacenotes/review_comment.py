"""The review's comment: its words from the issue's language, its layout from
`review_comment.md`, its state in a last line GitHub does not show."""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from string import Template

from pacenotes.review import (
    AGAIN,
    CLEAN,
    CRITICAL,
    CRITICALITIES,
    DISMISSED,
    FIXED,
    OPEN,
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
CODE = re.compile(r"(`+)(.+?)\1")


def of_comment(body: str) -> Review:
    found = STATE.search(body)
    if not found:
        raise ReviewError("the review comment has lost its state")
    return Review.from_json(json.loads(found[1]))


def without_state(body: str) -> str:
    return STATE.sub("", body.replace(MARKER, ""))


def _escaped(text: str, code: str) -> str:
    """`text` with nothing left that HTML reads, its code spans written as `code`."""
    parts, end = [], 0
    for span in CODE.finditer(text):
        parts += [html.escape(text[end : span.start()], quote=False)]
        parts += [code.format(span[0], html.escape(span[2].strip(), quote=False))]
        end = span.end()
    return "".join([*parts, html.escape(text[end:], quote=False)])


def _markdown(text: str) -> str:
    return _escaped(text, "{0}")


def _html(text: str) -> str:
    return _escaped(text, "<code>{1}</code>")


class _Comment:
    def __init__(self, review: Review, repo_url: str, lang: str) -> None:
        self.review, self.repo_url = review, repo_url
        self.words: dict[str, str] = locale(locale_for(lang))["review"]
        pieces = BLOCK.split(LAYOUT.read_text(encoding="utf-8"))[1:]
        self.blocks = dict(zip(pieces[::2], pieces[1::2]))
        marks = self._block("marks").split()
        self.marks = dict(zip(marks[::2], marks[1::2]))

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

    def _reopened(self, finding: Finding) -> str:
        for done in reversed(self.review.passes):
            why = done.checked.get(finding.id)
            if finding.status == OPEN and why:
                return self.fill("reopened_by", number=done.number, why=_markdown(why))
        return ""

    def _outcome(self, finding: Finding) -> str:
        if finding.status == OPEN:
            return ""
        return self.fill(
            finding.status,
            url=f"{self.repo_url}/commit/{finding.commit}",
            sha=finding.commit[:7],
            note=html.escape(finding.note, quote=False),
        )

    def finding(self, finding: Finding) -> str:
        fixed = finding.status == FIXED
        mark = finding.criticality if finding.status == OPEN else "settled"
        return self.fill(
            "open" if finding.status == OPEN else "settled",
            mark=self.marks["fixed" if fixed else mark],
            id=finding.id,
            criticality=self.words[finding.criticality],
            title=_markdown(finding.title),
            title_html=_html(finding.title),
            where=finding.where,
            number=finding.found,
            existing=self.words["existing"] if finding.pre_existing else "",
            problem=_markdown(finding.problem),
            scenario=_markdown(finding.scenario),
            consequence=_markdown(finding.consequence),
            reopened=self._reopened(finding),
            outcome=self._outcome(finding),
            fix=_markdown(finding.note) if fixed else "",
            same_as=finding.same_as,
            test=finding.test,
            reason=_markdown(finding.note) if finding.status in REASONED else "",
        )

    def _count(self, findings: list[Finding]) -> dict[str, int]:
        return {c: sum(f.criticality == c for f in findings) for c in CRITICALITIES}

    def panel(self, done: Pass) -> str:
        new = self.review.get(done.reported)
        reopened = [key for key, why in done.checked.items() if why]
        first = done.number == 1
        checked = [
            self.fill("reopened", id=key, why=_markdown(why))
            if why
            else self.fill("held", id=key)
            for key, why in done.checked.items()
        ]
        found = [
            self.fill(
                "found",
                mark=self.marks[f.criticality],
                id=f.id,
                title=_markdown(f.title),
            )
            for f in new
        ]
        return self.fill(
            "pass",
            number=done.number,
            reviewer=self.words["native" if first else "fresh"],
            scope=self.words["whole" if first else "fixes"],
            at=done.at,
            start=(done.base if first else self.review.passes[done.number - 2].head)[
                :7
            ],
            end=done.head[:7],
            held=len(done.checked) - len(reopened) if done.checked else "",
            reopened=len(reopened) if done.checked else "",
            if_checked=self.words["checked"] if checked else "",
            checked="\n".join(checked),
            if_found=self.words["found"] if found else "",
            found="\n".join(found),
            nothing="" if found else self.words["nothing"],
            **self._count(new),
        )

    def _verdict(self) -> str:
        step, words = self.review.next_step(), self.words
        if step == CLEAN:
            return words["clean"]
        if step == SETTLE:
            return f"{words['to_settle']}: {len(self.review.open())}"
        ids = " ".join(f.id for f in self.review.to_verify())
        return f"{words['again' if step == AGAIN else 'stopped']}: {ids}"

    def text(self) -> str:
        review = self.review
        open_ = sorted(review.open(), key=lambda f: CRITICALITIES.index(f.criticality))
        closed = [f for f in review.findings if f.status != OPEN]
        fixed = sum(f.status == FIXED for f in closed)
        box = "open"
        if review.next_step() == CLEAN:
            box = "clean"
        elif any(f.criticality == CRITICAL for f in open_):
            box = "danger"
        return self.fill(
            "comment",
            box=self.marks[box],
            verdict=self._verdict(),
            head=review.passes[-1].head[:7],
            passes=len(review.passes),
            fixed=fixed,
            others=len(closed) - fixed,
            open="\n\n".join(map(self.finding, open_)),
            settled="\n\n".join(map(self.finding, closed)),
            if_settled=self.words["settled"] if closed else "",
            panels="\n\n".join(map(self.panel, review.passes)),
            **self._count(open_),
        )


def render(review: Review, repo_url: str, lang: str = DEFAULT_LANG) -> str:
    state = json.dumps(review.to_json(), ensure_ascii=False, separators=(",", ":"))
    state = state.replace("<", "\\u003c").replace(">", "\\u003e")
    return (
        f"{MARKER}\n{_Comment(review, repo_url, lang).text()}\n\n"
        f"<!-- pacenotes:review-state {state} -->\n"
    )
