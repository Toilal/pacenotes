"""An issue's acceptance criteria, in the one format pacenotes writes and reads in its
acceptance section, one line each:

    - [ ] <!-- pacenotes:ac AC-1 --> **AC-1** When …, then ….
    - [x] <!-- pacenotes:ac AC-2 --> **AC-2** When …, then ….
      proof: tests/test_inbox.py::test_empty
    - [ ] <!-- pacenotes:ac AC-3 deferred --> **AC-3** When …, then ….
      after deployment: prod, a day after, the error rate under 1%

Each one pending, verified (ticked, with its proof) or deferred to after deployment
(with how to check it then)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, replace

from pacenotes.sections import find, parse, without_hints

ACCEPTANCE = "acceptance"
PENDING, VERIFIED, DEFERRED = "pending", "verified", "deferred"
NOTES = {VERIFIED: "proof", DEFERRED: "after deployment"}
ITEM = re.compile(
    r"^- \[([ xX])\] <!-- pacenotes:ac (AC-\d+)( deferred)? --> "
    r"\*\*(AC-\d+)\*\*[ \t]*(.*)$"
)
NOTE = re.compile(r"^[ \t]+(proof|after deployment): (.*)$")
LOOSE = re.compile(
    r"^(?:[-*][ \t]+|\d+[.)][ \t]+)?(?:\[[ xX]\][ \t]+)?"
    r"(?:\**(AC-\d+)\**[ \t]*[:.)\-\u2013\u2014]?[ \t]*)?(.*)$"
)


class AcceptanceError(Exception):
    pass


@dataclass(frozen=True)
class Criterion:
    id: str
    text: str
    status: str = PENDING
    note: str = ""

    def line(self) -> str:
        box = "x" if self.status == VERIFIED else " "
        flag = " deferred" if self.status == DEFERRED else ""
        text = f"**{self.id}** {self.text}".rstrip()
        out = f"- [{box}] <!-- pacenotes:ac {self.id}{flag} --> {text}"
        if self.note and self.status in NOTES:
            out += f"\n  {NOTES[self.status]}: {self.note}"
        return out

    def as_json(self) -> dict[str, str]:
        return {
            "id": self.id,
            "text": self.text,
            "status": self.status,
            "note": self.note,
        }


def _number(criterion_id: str) -> int:
    return int(criterion_id.split("-", 1)[1])


def read(content: str) -> tuple[list[Criterion], list[str]]:
    """The criteria of an acceptance section in pacenotes' format, and its lines that
    are not."""
    criteria: list[Criterion] = []
    malformed: list[str] = []
    for line in without_hints(content).splitlines():
        if not line.strip():
            continue
        item = ITEM.match(line)
        note = NOTE.match(line)
        if item and item.group(2) == item.group(4):
            status = VERIFIED if item.group(1) != " " else PENDING
            if item.group(3):
                status = DEFERRED
            if any(c.id == item.group(2) for c in criteria):
                malformed.append(line)
                continue
            criteria.append(Criterion(item.group(2), item.group(5).strip(), status))
        elif note and criteria and NOTES.get(criteria[-1].status) == note.group(1):
            criteria[-1] = replace(criteria[-1], note=note.group(2).strip())
        else:
            malformed.append(line)
    return criteria, malformed


def of_issue(body: str) -> tuple[bool, list[Criterion], list[str]]:
    """Whether the issue has an acceptance section, its criteria, its lines out of
    format."""
    _, sections = parse(body.replace("\r\n", "\n"))
    if not any(section.id == ACCEPTANCE for section in sections):
        return False, [], []
    return (True, *read(find(sections, ACCEPTANCE).content))


def render(criteria: list[Criterion]) -> str:
    return "\n".join(criterion.line() for criterion in criteria)


def _unchanged(
    written: list[Criterion], previous: list[Criterion]
) -> dict[int, Criterion]:
    """By index, the previous criterion each one written has the words of, taken once:
    the one whose id it gives, else in order. When more criteria than lines have the
    same words, those kept are the ones whose id is free, then those settled."""
    given = {c.id for c in written if c.id}
    kept: dict[int, Criterion] = {}
    for text in {c.text for c in written}:
        left = [c for c in previous if c.text == text]
        lines = [i for i, c in enumerate(written) if c.text == text]
        for index in lines:
            for was in left:
                if was.id == written[index].id:
                    kept[index] = was
        left = [c for c in left if c not in kept.values()]
        lines = [i for i in lines if i not in kept]
        best = sorted(left, key=lambda c: (c.id in given, c.status == PENDING))
        kept.update(zip(lines, [c for c in left if c in best[: len(lines)]]))
    return kept


def normalize(text: str, previous: list[Criterion]) -> str:
    """Criteria written one a line, `AC-n` prefixes, list marks and boxes optional,
    in pacenotes' format: a criterion whose words did not change keeps its id, unless
    another line gives it, its status and its note; the others are numbered after the
    highest id known."""
    written: list[Criterion] = []
    for line in text.replace("\r\n", "\n").splitlines():
        if not line.strip():
            continue
        item = ITEM.match(line)
        note = NOTE.match(line)
        if item and item.group(2) == item.group(4):
            status = DEFERRED if item.group(3) else PENDING
            if item.group(1) != " ":
                status = VERIFIED
            written.append(Criterion(item.group(2), item.group(5).strip(), status))
        elif note and written:
            written[-1] = replace(written[-1], note=note.group(2).strip())
        else:
            match = LOOSE.match(line.strip())
            text_part = match.group(2).strip() if match else line.strip()
            given = match.group(1) if match else None
            written.append(Criterion(given or "", text_part))
    ids = [c.id for c in written if c.id]
    duplicates = sorted({i for i in ids if ids.count(i) > 1}, key=_number)
    if duplicates:
        raise AcceptanceError(f"criteria numbered twice: {', '.join(duplicates)}")
    kept = _unchanged(written, previous)
    highest = max((_number(i) for i in [*ids, *(c.id for c in previous)]), default=0)
    out = []
    for index, criterion in enumerate(written):
        was = kept.get(index)
        if not criterion.id and was and was.id not in ids:
            criterion = replace(criterion, id=was.id)
        elif not criterion.id:
            highest += 1
            criterion = replace(criterion, id=f"AC-{highest}")
        if was and criterion.status == PENDING:
            criterion = replace(criterion, status=was.status, note=was.note)
        out.append(criterion)
    return render(out)


def prepared(body: str, contents: Mapping[str, str]) -> dict[str, str]:
    """Section contents about to be filled, the acceptance criteria normalized."""
    out = dict(contents)
    if ACCEPTANCE in out:
        _, previous, _ = of_issue(body)
        out[ACCEPTANCE] = normalize(out[ACCEPTANCE], previous)
    return out


def mark(
    criteria: list[Criterion], ids: list[str], status: str, note: str = ""
) -> list[Criterion]:
    present = [c.id for c in criteria]
    unknown = [i for i in ids if i not in present]
    if unknown:
        raise AcceptanceError(
            f"no criterion {', '.join(unknown)} in the issue "
            f"(criteria: {', '.join(present) or 'none'})"
        )
    if status != PENDING and not note:
        raise AcceptanceError(
            f"a {status} criterion says how: give its {NOTES[status]}"
        )
    return [
        replace(c, status=status, note=note if status != PENDING else "")
        if c.id in ids
        else c
        for c in criteria
    ]


def blocking(present: bool, criteria: list[Criterion], malformed: list[str]) -> str:
    """Why the criteria keep the issue from being merged, empty when nothing does."""
    if not present:
        return "no acceptance section"
    if malformed:
        return f"{len(malformed)} line(s) out of pacenotes' format"
    if not criteria:
        return "no acceptance criteria"
    pending = [c.id for c in criteria if c.status == PENDING]
    return f"{', '.join(pending)} pending" if pending else ""


def summary(criteria: list[Criterion]) -> str:
    counts = {s: sum(c.status == s for c in criteria) for s in (VERIFIED, DEFERRED)}
    pending = [c.id for c in criteria if c.status == PENDING]
    line = f"acceptance {counts[VERIFIED]}/{len(criteria)} verified"
    if counts[DEFERRED]:
        line += f", {counts[DEFERRED]} after deployment"
    return line + (f", pending: {', '.join(pending)}" if pending else "")
