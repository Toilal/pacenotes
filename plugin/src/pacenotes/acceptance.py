"""An issue's acceptance criteria, in the one format pacenotes writes and reads in its
acceptance section, one line each:

    - [ ] <!-- pacenotes:ac AC-1 --> **AC-1** When …, then ….
    - [x] <!-- pacenotes:ac AC-2 --> **AC-2** When …, then ….
      🧪 [`test_empty`](the link to tests/test_inbox.py at its line)
    - [ ] <!-- pacenotes:ac AC-3 deferred --> **AC-3** When …, then ….
      🚀 prod, a day after, the error rate under 1%

Each one pending, verified (ticked, with its proof, as `proof.py` shows it) or deferred
to after deployment (with how to check it then). `proof: …` and `after deployment: …`
are read too. A code block in the section is text, kept where it is: what it shows is no
criterion.

Once the issue is ready, the section also holds the seal of its criteria, one
fingerprint of each one's text, so that a criterion changed since shows:

    <!-- pacenotes:ac-sealed AC-1=3f2a1b9c AC-2=9c0d4e7a -->"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace

from pacenotes import markdown, proof
from pacenotes.numbers import typed
from pacenotes.sections import find, parse, without_hints
from pacenotes.templates import ACCEPTANCE as ACCEPTANCE
from pacenotes.templates import with_section

PENDING, VERIFIED, DEFERRED = "pending", "verified", "deferred"
NOTES = {VERIFIED: "proof", DEFERRED: "after deployment"}
ITEM = re.compile(
    r"^- \[([ xX])\] <!-- pacenotes:ac (AC-\d+)( deferred)? --> "
    r"\*\*(AC-\d+)\*\*[ \t]*(.*)$"
)
NOTE = re.compile(r"^[ \t]+(proof|after deployment): (.*)$")
LABELS = {label: status for status, label in NOTES.items()}
LOOSE = re.compile(
    r"^(?:[-*][ \t]+|\d+[.)][ \t]+)?(?:\[[ xX]\][ \t]+)?"
    r"(?:\**(AC-\d+)\**[ \t]*[:.)\-\u2013\u2014]?[ \t]*)?(.*)$"
)


SEAL = re.compile(
    r"^<!-- pacenotes:ac-sealed((?: AC-\d+=[0-9a-f]{8})*) -->[ \t]*\n?", re.M
)
Seal = dict[str, str]


class AcceptanceError(Exception):
    pass


@dataclass(frozen=True)
class Criterion:
    id: str
    text: str
    status: str = PENDING
    note: str = ""
    shown: str = ""
    before: str = field(default="", compare=False)
    after: str = field(default="", compare=False)

    def line(self) -> str:
        box = "x" if self.status == VERIFIED else " "
        flag = " deferred" if self.status == DEFERRED else ""
        text = f"**{self.id}** {self.text}".rstrip()
        out = f"- [{box}] <!-- pacenotes:ac {self.id}{flag} --> {text}"
        if self.note and self.status in NOTES:
            out += f"\n  {self.shown or f'{NOTES[self.status]}: {self.note}'}"
        return out

    def as_json(self) -> dict[str, str]:
        return {
            "id": self.id,
            "text": self.text,
            "status": self.status,
            "note": self.note,
        }


@dataclass(frozen=True)
class _Note:
    """The line under a criterion, and the status it goes with."""

    status: str
    text: str
    shown: str = ""

    @classmethod
    def of(cls, line: str) -> _Note | None:
        labelled = NOTE.match(line)
        if labelled:
            return cls(LABELS[labelled[1]], labelled[2].strip())
        given = proof.given(line.strip()) if line[:1] in (" ", "\t") else None
        if not given:
            return None
        status = DEFERRED if given[0] == proof.LATER else VERIFIED
        return cls(status, given[1], line.strip())

    def under(self, criterion: Criterion) -> Criterion:
        shown = self.shown if self.status == criterion.status else ""
        return replace(criterion, note=self.text, shown=shown)

    def added_to(
        self, criterion: Criterion, noted: str, in_format: bool
    ) -> Criterion | None:
        """That criterion with this line as its note, whose first one goes with the
        status `noted`; None for a criterion of its own that starts with an emoji."""
        pending = criterion.status == PENDING
        if in_format and criterion.status != VERIFIED and self.status == VERIFIED:
            raise AcceptanceError(
                f"{criterion.id} is not ticked, but has a proof under it, "
                f"{self.text!r}: tick it if it holds, else delete that line"
            )
        if in_format and pending and not self.shown:
            raise AcceptanceError(
                f"{criterion.id} is not deferred, but says how to check it after "
                f"deployment, {self.text!r}: delete that line, then give it to --defer"
            )
        if self.shown and pending:
            return None
        if not criterion.note or noted != criterion.status == self.status:
            return self.under(criterion)
        if self.shown:
            return None
        if self.status != noted:
            return criterion
        return replace(criterion, note=f"{criterion.note}, {self.text}", shown="")


def _number(criterion_id: str) -> int:
    return int(criterion_id.split("-", 1)[1])


def _lines(text: str) -> Iterator[tuple[str, str, bool]]:
    """Its lines out of code that say something, each with the code blocks just
    before it and whether, written under a criterion's item, they show the same; then
    ('', the code after the last one, the same) when there is some."""
    held: list[str] = []
    bases = markdown.code_bases(text)
    first = True
    for at, line in enumerate(text.splitlines()):
        if bases[at]:
            held.append(line)
        elif line.strip():
            yield line, _joined(held), first or _fits(held, bases[at - len(held) : at])
            held, first = [], False
        elif held:
            held.append(line)
    if held:
        end = len(bases)
        yield "", _joined(held), first or _fits(held, bases[end - len(held) :])


def _joined(lines: list[str]) -> str:
    return "\n".join(lines).strip("\n")


def _fits(lines: list[str], read: list[tuple[int, int] | None]) -> bool:
    """Whether code lines, read where their containers left them at `read`, are left
    at the same place under a criterion's item, so showing the same there."""
    while lines and not lines[-1].strip():
        lines, read = lines[:-1], read[:-1]
    return markdown.code_bases("\n".join(["- item", "", *lines]))[2:] == read


CODE_MOVED = (
    "{line!r}: a code block there would show something else under a criterion: "
    "indent it under the criterion above, as under `- `, or fence it at the margin"
)


def read(content: str) -> tuple[list[Criterion], list[str]]:
    """The criteria of an acceptance section in pacenotes' format, and its lines that
    are not."""
    criteria: list[Criterion] = []
    malformed: list[str] = []
    code = ""
    for line, before, fits in _lines(without_seal(without_hints(content))):
        if not fits:
            malformed += before.split("\n")
            before = ""
        code = "\n".join(filter(None, [code, before]))
        if not line:
            break
        item = ITEM.match(line)
        note = _Note.of(line)
        if item and item.group(2) == item.group(4):
            status = VERIFIED if item.group(1) != " " else PENDING
            if item.group(3):
                status = DEFERRED
            if any(c.id == item.group(2) for c in criteria):
                malformed.append(line)
                continue
            text = item.group(5).strip()
            criteria.append(Criterion(item.group(2), text, status, before=code))
            code = ""
        elif (
            note
            and not code
            and criteria
            and criteria[-1].status == note.status
            and not criteria[-1].note
        ):
            criteria[-1] = note.under(criteria[-1])
        else:
            malformed.append(line)
    if code and criteria:
        criteria[-1] = replace(criteria[-1], after=code)
    return criteria, malformed


def of_issue(body: str) -> tuple[bool, list[Criterion], list[str]]:
    """Whether the issue has an acceptance section, its criteria, its lines out of
    format."""
    _, sections = parse(body.replace("\r\n", "\n"))
    if not any(section.id == ACCEPTANCE for section in sections):
        return False, [], []
    return (True, *read(find(sections, ACCEPTANCE).content))


def adding_it(number: int, body: str, labels: Iterable[str]) -> str:
    """What gives an issue without acceptance section one: `section --fill` on a
    template, which adds it once the issue's kind is told, else `adopt`, which puts the
    issue on one."""
    fill = f"`pacenotes section {typed(number)} --fill {ACCEPTANCE}=FILE`"
    if not parse(body.replace("\r\n", "\n"))[1]:
        return (
            f"`pacenotes adopt {typed(number)} --lang LANG --apply` puts it on a "
            "template"
        )
    if with_section(body, labels, ACCEPTANCE) is None:
        return f"`pacenotes set {typed(number)} --kind KIND`, then {fill}, add it"
    return f"{fill} adds it"


def fingerprint(text: str) -> str:
    return hashlib.sha256(" ".join(text.split()).encode()).hexdigest()[:8]


def sealing(criteria: list[Criterion]) -> Seal:
    return {c.id: fingerprint(c.text) for c in criteria}


def without_seal(content: str) -> str:
    return markdown.sub_outside_code(SEAL, "", content).strip("\n")


def seal_in(content: str) -> Seal | None:
    """The seal an acceptance section holds, None when it holds none."""
    found = markdown.outside_code(SEAL, content)
    if not found:
        return None
    return dict(pair.split("=", 1) for pair in found[-1][1].split())


def seal_of(body: str) -> Seal | None:
    _, sections = parse(body.replace("\r\n", "\n"))
    if not any(section.id == ACCEPTANCE for section in sections):
        return None
    return seal_in(find(sections, ACCEPTANCE).content)


def with_seal(content: str, seal: Seal | None) -> str:
    """An acceptance section's content with that seal as its own, at its end."""
    bare = without_seal(content)
    if seal is None:
        return bare
    pairs = "".join(f" {id_}={print_}" for id_, print_ in seal.items())
    return "\n\n".join(filter(None, [bare, f"<!-- pacenotes:ac-sealed{pairs} -->"]))


def changed(seal: Seal | None, criteria: list[Criterion]) -> str:
    """The criteria reworded, added and removed since the seal, empty when they match
    it or there is none."""
    if seal is None:
        return ""
    now = sealing(criteria)
    reworded = [i for i in now if i in seal and seal[i] != now[i]]
    added = [i for i in now if i not in seal]
    removed = [i for i in seal if i not in now]
    return ", ".join(
        f"{', '.join(ids)} {what}"
        for ids, what in (
            (reworded, "reworded"),
            (added, "added"),
            (removed, "removed"),
        )
        if ids
    )


def sealed_state(number: int, seal: Seal, criteria: list[Criterion]) -> str:
    since = changed(seal, criteria)
    if not since:
        return "the criteria match it"
    return f"changed since, {since}: `pacenotes seal {typed(number)}` once approved"


def render(criteria: list[Criterion]) -> str:
    """The criteria one a line, a blank line around the code kept with them: without
    it, indented code would be read as part of the line above."""
    lines: list[str] = []
    for criterion in criteria:
        if criterion.before:
            lines += [""] * bool(lines) + [criterion.before, ""]
        lines.append(criterion.line())
        if criterion.after:
            lines += ["", criterion.after]
    return "\n".join(lines)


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
        kept.update(
            zip(lines, [c for c in left if c in best[: len(lines)]], strict=False)
        )
    return kept


def normalize(text: str, previous: list[Criterion]) -> str:
    """Criteria written one a line, `AC-n` prefixes, list marks and boxes optional,
    in pacenotes' format: a criterion whose words did not change keeps its id, unless
    another line gives it, its status and its note; the others are numbered after the
    highest id known."""
    written: list[Criterion] = []
    in_format, noted = False, ""
    code = ""
    for line, before, fits in _lines(without_seal(text.replace("\r\n", "\n"))):
        if not fits:
            raise AcceptanceError(CODE_MOVED.format(line=before.split("\n")[0]))
        code = "\n".join(filter(None, [code, before]))
        if not line:
            break
        item = ITEM.match(line)
        note = _Note.of(line)
        with_note = None
        if note and written:
            with_note = note.added_to(written[-1], noted, in_format)
        if with_note and code:
            raise AcceptanceError(
                f"{line.strip()!r}: a code block cuts it from its criterion, "
                f"{written[-1].id or written[-1].text!r}: write it right under it"
            )
        if item and item.group(2) == item.group(4):
            status = DEFERRED if item.group(3) else PENDING
            if item.group(1) != " ":
                status = VERIFIED
            text_part = item.group(5).strip()
            written.append(Criterion(item.group(2), text_part, status, before=code))
            in_format, noted = True, ""
        elif note and with_note:
            written[-1], noted = with_note, note.status
            continue
        else:
            match = LOOSE.match(line.strip())
            text_part = match.group(2).strip() if match else line.strip()
            given = match.group(1) if match else None
            written.append(Criterion(given or "", text_part, before=code))
            in_format, noted = False, ""
        code = ""
    if code and not written:
        return code
    if code:
        written[-1] = replace(written[-1], after=code)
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
            criterion = replace(
                was, id=criterion.id, before=criterion.before, after=criterion.after
            )
        out.append(criterion)
    return render(out)


def prepared(body: str, contents: Mapping[str, str]) -> dict[str, str]:
    """Section contents about to be filled, the acceptance criteria normalized."""
    out = dict(contents)
    if ACCEPTANCE in out:
        _, previous, _ = of_issue(body)
        written = normalize(out[ACCEPTANCE], previous)
        out[ACCEPTANCE] = with_seal(written, seal_of(body))
    return out


def mark(
    criteria: list[Criterion],
    ids: list[str],
    status: str,
    note: str = "",
    locate: proof.Locate = proof.nowhere,
    is_run: Callable[[str], bool] = proof.never,
) -> list[Criterion]:
    present = [c.id for c in criteria]
    unknown = [i for i in ids if i not in present]
    if unknown:
        raise AcceptanceError(
            f"no criterion {', '.join(unknown)} in the issue "
            f"(criteria: {', '.join(present) or 'none'})"
        )
    note = " ".join(note.split())
    if status != PENDING and not note:
        raise AcceptanceError(
            f"a {status} criterion says how: give its {NOTES[status]}"
        )
    if status == PENDING:
        note = ""
    marked = [replace(c, status=status, note=note, shown="") for c in criteria]
    return [
        new if new.id in ids else c
        for c, new in zip(
            criteria, shown(marked, locate, is_run) if note else marked, strict=True
        )
    ]


def shown(
    criteria: list[Criterion],
    locate: proof.Locate = proof.nowhere,
    is_run: Callable[[str], bool] = proof.never,
) -> list[Criterion]:
    """The criteria with their notes as the host shows them; those that are stay
    so."""

    def line(criterion: Criterion) -> str:
        if criterion.shown or not criterion.note:
            return criterion.shown
        if criterion.status == DEFERRED:
            return proof.shown_later(criterion.note)
        return proof.shown(criterion.note, locate, is_run)

    return [replace(c, shown=line(c)) for c in criteria]


def blocking(
    present: bool,
    criteria: list[Criterion],
    malformed: list[str],
    seal: Seal | None = None,
) -> str:
    """Why the criteria keep the issue from being merged, empty when nothing does."""
    if not present:
        return "no acceptance section"
    if malformed:
        return f"{len(malformed)} line(s) out of pacenotes' format"
    if not criteria:
        return "no acceptance criteria"
    pending = [c.id for c in criteria if c.status == PENDING]
    since = changed(seal, criteria)
    return "; ".join(
        filter(
            None,
            [
                f"{', '.join(pending)} pending" if pending else "",
                f"changed since their seal: {since}" if since else "",
            ],
        )
    )


def summary(criteria: list[Criterion]) -> str:
    counts = {s: sum(c.status == s for c in criteria) for s in (VERIFIED, DEFERRED)}
    pending = [c.id for c in criteria if c.status == PENDING]
    line = f"acceptance {counts[VERIFIED]}/{len(criteria)} verified"
    if counts[DEFERRED]:
        line += f", {counts[DEFERRED]} after deployment"
    return line + (f", pending: {', '.join(pending)}" if pending else "")
