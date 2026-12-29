"""A branch's review, kept in one comment of its pull request: the passes run, the
findings each one reported and how each was settled, and what the loop does next.

A pass is the assistant's native review, then a reviewer with a fresh context who says
what each native finding is worth, checks the fixes and looks for more. It is opened
with the native findings and recorded with the reviewer's answer. The loop reviews again
while a finding that blocks the merge, or one a pass reopened, was fixed since the last
pass, up to its `max_passes`, MAX_PASSES unless configured; past it, each pass is the
user's call.

A repository may do without that reviewer (`mode`, `review.mode` of its configuration):
a pass is then the native review alone, its findings graded from their severity, and a
fix holds unless the next pass reports a finding. Or without any review: nothing found
holds the merge.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Any

from pacenotes import config
from pacenotes.config import TURNED_OFF

MAX_PASSES = 5

IMPORTANT, PRE_EXISTING, NIT = "important", "pre_existing", "nit"
SEVERITIES = (IMPORTANT, PRE_EXISTING, NIT)
CRITICAL, MAJOR, MINOR = "critical", "major", "minor"
CRITICALITIES = (CRITICAL, MAJOR, MINOR)
UNGRADED = {IMPORTANT: MAJOR, PRE_EXISTING: MAJOR, NIT: MINOR}
PRIORITIES = {"p0": MAJOR, "p1": MAJOR, "p2": MAJOR, "p3": MINOR}
OPEN, FIXED, DISMISSED, FILED, SKIPPED = (
    "open",
    "fixed",
    "dismissed",
    "filed",
    "skipped",
)

NATIVE, SETTLE, AGAIN, CAP, CLEAN = "native", "settle", "again", "cap", "clean"
REVIEWING, OFF = "reviewing", "off"


class ReviewError(Exception):
    pass


@dataclass
class Finding:
    id: str
    found: int
    criticality: str
    title: str
    file: str = ""
    line: int | None = None
    problem: str = ""
    scenario: str = ""
    consequence: str = ""
    pre_existing: bool = False
    status: str = OPEN
    note: str = ""
    commit: str = ""
    test: str = ""
    test_links: str = ""
    same_as: str = ""
    settled_after: int = 0

    @property
    def blocks(self) -> bool:
        """Whether a merge waits for it to be fixed or dismissed."""
        return self.criticality != MINOR and not self.pre_existing

    @property
    def grade(self) -> str:
        return f"{self.criticality}{', pre-existing' if self.pre_existing else ''}"

    @property
    def where(self) -> str:
        if not self.file:
            return ""
        return f"{self.file}:{self.line}" if self.line else self.file

    @property
    def outcome(self) -> str:
        if self.status == FIXED:
            same = f", with {self.same_as}" if self.same_as else ""
            test = f", test {self.test}" if self.test else ""
            return f"fixed in {self.commit[:7]}{same}{test}"
        if self.status == FILED:
            return f"filed as {self.note}"
        if self.status in (DISMISSED, SKIPPED):
            return f"{self.status}: {self.note}" if self.note else self.status
        return f"open{f' ({self.note})' if self.note else ''}"


@dataclass
class Pass:
    """`reported`: the findings new to it. `checked`: the fixes it looked at, and why
    each one does not hold, None when it does. `start`: the commit it read from.
    `native`: how many findings the native review gave, None without one; of these,
    `merged` are another one's defect, and `ruled_out` do not hold. `alone`: whether it
    was that review alone, with no reviewer after it."""

    number: int
    head: str
    base: str
    at: str
    reported: list[str] = field(default_factory=list)
    checked: dict[str, str | None] = field(default_factory=dict)
    start: str = ""
    native: int | None = None
    merged: int = 0
    ruled_out: list[dict[str, str]] = field(default_factory=list)
    alone: bool = False

    def to_json(self) -> dict[str, Any]:
        """`alone` only when it was: a version without that mode reads the others."""
        kept = asdict(self)
        if not self.alone:
            del kept["alone"]
        return kept


@dataclass
class Native:
    """A finding of the native review, as it gave it."""

    id: str
    severity: str
    where: str
    problem: str
    scenario: str


@dataclass
class Opened:
    """The pass under way. `id`: what its brief and the answer to it are known by.
    `verify`: the fixes to check, each with its commit. `fixed`: every finding its brief
    gives as fixed."""

    id: str
    head: str
    base: str
    start: str
    native: list[Native] = field(default_factory=list)
    verify: dict[str, str] = field(default_factory=dict)
    fixed: list[str] = field(default_factory=list)
    branch: str = ""


@dataclass
class Review:
    passes: list[Pass] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    opened: Opened | None = None
    max_passes: int = MAX_PASSES
    mode: str = config.FULL

    def counting(self, *, alone: bool) -> list[Pass]:
        """The passes the next one goes on from: with a reviewer after the native
        review, only those that had one."""
        return [p for p in self.passes if alone or not p.alone]

    def never_run(self) -> bool:
        """Whether a review is asked for and has no pass, none under way either."""
        return self.mode != config.NONE and not (self.passes or self.opened)

    def lacks_reviewer(self) -> bool:
        """Whether the last pass was the native review alone, where a reviewer is
        asked for after it."""
        return self.mode == config.FULL and bool(self.passes) and self.passes[-1].alone

    def get(self, ids: list[str]) -> list[Finding]:
        known = {f.id: f for f in self.findings}
        unknown = [i for i in ids if i.upper() not in known]
        if unknown:
            names = ", ".join(known) or "none yet"
            raise ReviewError(f"no finding {', '.join(unknown)} (known: {names})")
        return [known[i.upper()] for i in ids]

    def open(self) -> list[Finding]:
        return [f for f in self.findings if f.status == OPEN]

    def to_verify(self) -> list[Finding]:
        """The findings fixed since the last pass."""
        last = len(self.passes)
        return [
            f for f in self.findings if f.status == FIXED and f.settled_after == last
        ]

    def unreviewed(self) -> list[Finding]:
        """The fixes since the last pass that another pass must see: those of a finding
        that blocks, and those a pass showed wrong once."""
        reopened = {key for p in self.passes for key, why in p.checked.items() if why}
        return [f for f in self.to_verify() if f.blocks or f.id in reopened]

    def next_step(self) -> str:
        if self.mode == config.NONE:
            return OFF
        if self.opened:
            return REVIEWING
        if not self.passes:
            return NATIVE
        if self.open():
            return SETTLE
        if not (self.unreviewed() or self.lacks_reviewer()):
            return CLEAN
        return CAP if len(self.passes) >= self.max_passes else AGAIN

    def blocking(self) -> str:
        """Why a merge waits for this review, or ''."""
        if self.mode == config.NONE:
            return ""
        blocking = [f.id for f in self.open() if f.blocks]
        if blocking:
            return f"{', '.join(blocking)} open"
        if self.opened:
            return f"pass {len(self.passes) + 1} under way"
        # Settling a nonblocking finding takes priority in the workflow,
        # but cannot waive a required pass on a different finding.
        ids = [f.id for f in self.unreviewed()]
        if not ids:
            return (
                f"pass {len(self.passes)} had no reviewer after the native review"
                if self.lacks_reviewer()
                else ""
            )
        if len(self.passes) >= self.max_passes:
            return f"{len(self.passes)} passes and fixes not reviewed again"
        return f"{', '.join(ids)} fixed, not reviewed again"

    def open_pass(
        self,
        head: str,
        base: str,
        start: str,
        data: Any,
        *,
        branch: str = "",
        extra: bool = False,
    ) -> Opened:
        """Opens a pass on the findings of its native review."""
        self._refuse_pass(extra)
        native = parse_native(data)
        verify = {f.id: f.commit for f in self.to_verify()}
        about = json.dumps([head, start, [asdict(n) for n in native], verify])
        digest = hashlib.sha256(about.encode()).hexdigest()[:6]
        self.opened = Opened(
            id=f"{len(self.passes) + 1}-{head[:7]}-{digest}",
            head=head,
            base=base,
            start=start,
            native=native,
            verify=verify,
            fixed=[f.id for f in self.findings if f.status == FIXED],
            branch=branch,
        )
        return self.opened

    def _refuse_pass(self, extra: bool) -> None:
        if self.open():
            ids = " ".join(f.id for f in self.open())
            raise ReviewError(f"settle {ids} before reviewing again")
        if len(self.passes) >= self.max_passes and not (extra or self.opened):
            raise ReviewError(
                f"{len(self.passes)} passes run already: the user decides, "
                f"and --extra allows one more"
            )

    def record_native(
        self,
        head: str,
        base: str,
        start: str,
        at: str,
        data: Any,
        *,
        extra: bool = False,
    ) -> Pass:
        """A pass made by the native review alone: each finding is a new one, and the
        fixes made since the last pass hold. It takes the place of one under way."""
        self._refuse_pass(extra)
        found = graded_native(data)
        done = Pass(
            len(self.passes) + 1,
            head,
            base,
            at,
            checked={f.id: None for f in self.to_verify()},
            start=start,
            native=len(found),
            alone=True,
        )
        self._add(done, found)
        return done

    def _add(self, done: Pass, found: list[dict[str, Any]]) -> None:
        """Ends a pass, its new findings numbered after those known."""
        count = max((int(f.id[1:]) for f in self.findings), default=0)
        for item in found:
            count += 1
            self.findings.append(Finding(id=f"F{count}", found=done.number, **item))
            done.reported.append(f"F{count}")
        self.passes.append(done)
        self.opened = None

    def record(self, head: str, base: str, at: str, data: Any) -> Pass:
        """A pass and what it reported: new findings, fixes that do not hold. It is the
        one under way if any, on the commit that one is about."""
        opened = self.opened
        given = data.get("brief") if isinstance(data, dict) else None
        if opened and given and given != opened.id:
            raise ReviewError(
                f"this is the answer to the brief {given!r}, and the pass was started "
                f"over since: nothing is recorded, and this task is no longer its "
                f"reviewer's; it now goes to a fresh reviewer"
            )
        wrong: list[str] = []
        new, reopened = _report(data, wrong)
        verify = {f.id: f.commit for f in self.to_verify()}
        done = Pass(len(self.passes) + 1, head, base, at)
        if opened:
            if not given:
                wrong.insert(0, "brief: missing, the one the task gives")
            if isinstance(data, dict) and data.get("reopened") is None:
                wrong.append("reopened: missing, {} when every fix holds")
            verify = opened.verify
            fixed = {f.id for f in self.findings if f.status == FIXED}
            done.head, done.base, done.start = opened.head, opened.base, opened.start
            done.native = len(opened.native)
            done.merged, done.ruled_out = _sorted_out(
                data,
                opened.native,
                {f.id for f in self.findings},
                fixed.intersection(opened.fixed) - {key.upper() for key in reopened},
                wrong,
            )
        elif _answers_a_brief(data):
            raise ReviewError(
                "this is the answer to a brief, and no pass is under way: it is "
                "recorded already. A review made elsewhere is a JSON list of findings"
            )
        verified = {f.id: f for f in self.findings if f.id in verify}
        wrong += [
            f"reopened.{i}: {i} reopened but not fixed since the last pass "
            f"(fixed since: {', '.join(verified) or 'none'})"
            for i in reopened
            if i.upper() not in verified
        ]
        if wrong:
            raise ReviewError(refusal(wrong))
        done.checked = {
            key: None for key, f in verified.items() if f.commit == verify[key]
        }
        for finding in self.to_verify():
            if finding.commit != verify.get(finding.id):
                finding.settled_after = done.number
        for key, why in reopened.items():
            finding = verified[key.upper()]
            done.checked[finding.id] = why
            if finding.status != FIXED or finding.commit != verify[finding.id]:
                continue
            finding.status, finding.note = (
                OPEN,
                f"reopened by pass {done.number}: {why}",
            )
            self._set_fix(finding)
        self._add(done, new)
        return done

    def settle(
        self,
        ids: list[str],
        status: str,
        *,
        note: str = "",
    ) -> list[Finding]:
        findings = self.get(ids)
        for finding in findings:
            if status == FILED and finding.blocks:
                raise ReviewError(
                    f"{finding.id} is {finding.grade}: fix it in this branch, or "
                    f"dismiss it with a proof"
                )
            if status == SKIPPED and finding.criticality != MINOR:
                raise ReviewError(
                    f"{finding.id} is {finding.grade}: only a minor one is skipped"
                )
        for finding in findings:
            finding.status, finding.note = status, note
            self._set_fix(finding)
            finding.settled_after = len(self.passes)
        return findings

    def fix(self, key: str, commit: str, subject: str = "", test: str = "") -> Finding:
        """Settles a finding by the commit that fixes it, and no other."""
        finding = self.get([key])[0]
        for other in self.findings:
            shared = other is finding or other.same_as == finding.id
            if other.commit == commit and not shared:
                raise ReviewError(
                    f"{commit[:7]} already fixes {other.id}: commit each fix on its "
                    f"own, or `--same-as {other.id}` when one change fixes both"
                )
        return self._fixed(finding, commit, subject, test)

    def fix_same(self, key: str, as_key: str, test: str = "") -> Finding:
        """Settles a finding by the commit that fixes another."""
        finding, other = self.get([key, as_key])
        if other is finding or other.status != FIXED:
            raise ReviewError(f"{other.id} is not another finding already fixed")
        if other.same_as:
            first = self.get([other.same_as])[0]
            if first is finding:
                raise ReviewError(f"{other.id} is fixed with {finding.id} already")
            other = first
        self._fixed(finding, other.commit, other.note, test or other.test)
        finding.same_as = other.id
        return finding

    def _fixed(self, finding: Finding, commit: str, note: str, test: str) -> Finding:
        if finding.blocks and not test:
            raise ReviewError(
                f"{finding.id} is {finding.grade}: name the test that pins its fix"
            )
        finding.status, finding.note = FIXED, note
        self._set_fix(finding, commit, test)
        finding.settled_after = len(self.passes)
        return finding

    def _set_fix(self, finding: Finding, commit: str = "", test: str = "") -> None:
        """Another commit, or none: those fixed with this one keep theirs alone."""
        if commit != finding.commit:
            for other in self.findings:
                if other.same_as == finding.id:
                    other.same_as = ""
        finding.commit, finding.test, finding.same_as = commit, test, ""
        finding.test_links = ""

    def to_json(self) -> dict[str, Any]:
        return {
            "passes": [p.to_json() for p in self.passes],
            "findings": [asdict(f) for f in self.findings],
            "opened": asdict(self.opened) if self.opened else None,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Review:
        findings = [Finding(**_graded(f)) for f in data.get("findings", [])]
        opened = data.get("opened")
        if opened:
            native = [Native(**found) for found in opened["native"]]
            opened = Opened(**{**opened, "native": native})
        return cls(
            passes=[Pass(**_checked(p, findings)) for p in data.get("passes", [])],
            findings=findings,
            opened=opened or None,
        )


def _graded(stored: dict[str, Any]) -> dict[str, Any]:
    """A finding stored with a severity and one text, given a criticality."""
    if "severity" not in stored:
        return stored
    kept = {k: v for k, v in stored.items() if k not in ("severity", "detail")}
    return {
        **kept,
        "criticality": UNGRADED[stored["severity"]],
        "pre_existing": stored["severity"] == PRE_EXISTING,
        "problem": stored.get("detail", ""),
    }


def _checked(stored: dict[str, Any], findings: list[Finding]) -> dict[str, Any]:
    """A pass stored with the fixes it reopened among its findings, told apart."""
    if "checked" in stored:
        return stored
    number, reported = stored["number"], stored.get("reported", [])
    new = [f.id for f in findings if f.id in reported and f.found == number]
    checked: dict[str, str | None] = {}
    for f in findings:
        if f.id in reported and f.id not in new:
            why = f.note.partition(f"reopened by pass {number}: ")[2]
            checked[f.id] = why or "…"
        elif f.status == FIXED and f.found < number and f.settled_after == number - 1:
            checked[f.id] = None
    return {**stored, "reported": new, "checked": checked}


def _text(item: dict[str, Any], *keys: str) -> str:
    """The first of these fields that says something, on one line."""
    for key in keys:
        text = " ".join(str(item.get(key) or "").split())
        if text:
            return text
    return ""


def refusal(wrong: list[str]) -> str:
    """Why an answer is refused, each entry at fault on its line."""
    return (
        "\n".join(wrong)
        + "\nnothing is recorded: correct the file and run the same command again"
    )


def _line(where: str, line: Any, wrong: list[str]) -> int | None:
    if line in (None, ""):
        return None
    if isinstance(line, int) and not isinstance(line, bool):
        return line
    if isinstance(line, float) and line.is_integer():
        return int(line)
    if isinstance(line, str) and line.strip().isdecimal():
        return int(line)
    wrong.append(f"{where}.line: {line!r} is not a whole number")
    return None


def _finding(where: str, item: dict[str, Any], wrong: list[str]) -> dict[str, Any]:
    """A finding of a report; what is wrong with it goes to `wrong`."""
    severity = str(item.get("severity") or "")
    if severity and severity not in SEVERITIES:
        wrong.append(
            f"{where}.severity: {severity!r}, not one of {', '.join(SEVERITIES)}"
        )
    criticality = str(item.get("criticality") or "").lower()
    if criticality not in CRITICALITIES:
        wrong.append(
            f"{where}.criticality: {criticality!r}, not one of "
            f"{', '.join(CRITICALITIES)}"
        )
    if severity == IMPORTANT and criticality == MINOR:
        wrong.append(f"{where}.criticality: important, so major at least, not minor")
    finding = {
        "criticality": criticality,
        "title": _text(item, "title", "short_summary"),
        "file": str(item.get("file") or ""),
        "line": _line(where, item.get("line"), wrong),
        "problem": _text(item, "problem", "summary"),
        "scenario": _text(item, "scenario", "failure_scenario"),
        "consequence": _text(item, "consequence"),
        "pre_existing": severity == PRE_EXISTING or item.get("pre_existing") is True,
    }
    needed = ["title", "problem"]
    if criticality in CRITICALITIES and criticality != MINOR:
        needed += ["scenario", "consequence"]
    wrong += [
        f"{where}.{name}: missing, every finding has one"
        if name in ("title", "problem")
        else f"{where}.{name}: missing, a {criticality} finding has one"
        for name in needed
        if not finding[name]
    ]
    return finding


def parse_native(data: Any) -> list[Native]:
    """The native review's findings, numbered, in the fields it gives them."""
    found = data.get("findings") if isinstance(data, dict) else data
    if not isinstance(found, list):
        raise ReviewError("the native review's findings are a JSON list, [] for none")
    native = []
    for index, item in enumerate(found, 1):
        problem = (
            _text(item, "summary", "problem", "short_summary")
            if isinstance(item, dict)
            else ""
        )
        if not problem:
            raise ReviewError(f"native finding {index} has no summary")
        file, line = str(item.get("file") or ""), item.get("line")
        native.append(
            Native(
                id=f"N{index}",
                severity=_text(item, "severity", "criticality"),
                where=f"{file}:{line}" if file and line else file,
                problem=problem,
                scenario=_text(item, "failure_scenario", "scenario"),
            )
        )
    return native


def _ranked(item: dict[str, Any]) -> str:
    """The criticality of a native finding, from its severity or, as Codex ranks its
    own, its priority: in that field, or in brackets before its text. The severity
    counts first, and one that says neither is major."""
    severity = _text(item, "severity").lower().strip("[]")
    if severity in UNGRADED:
        return UNGRADED[severity]
    texts = (_text(item, name) for name in ("title", "short_summary", "summary"))
    tags = [re.match(r"\W*\[(p[0-3])\]", text, re.IGNORECASE) for text in texts]
    tagged = [tag[1].lower() for tag in tags if tag]
    return PRIORITIES.get(severity) or PRIORITIES.get(next(iter(tagged), ""), MAJOR)


def graded_native(data: Any) -> list[dict[str, Any]]:
    """The native review's findings, each graded from its severity or its priority
    alone; what one lacks is left out, so that none is refused."""
    parse_native(data)
    listed = data["findings"] if isinstance(data, dict) else data
    graded = []
    for item in listed:
        severity = _text(item, "severity").lower()
        title = _text(item, "title", "short_summary", "summary", "problem")
        problem = _text(item, "summary", "problem", "short_summary")
        graded.append(
            {
                "criticality": _ranked(item),
                "pre_existing": severity == PRE_EXISTING,
                "title": title,
                "file": str(item.get("file") or ""),
                "line": _line("", item.get("line"), []),
                "problem": problem if problem != title else "",
                "scenario": _text(item, "failure_scenario", "scenario"),
                "consequence": _text(item, "consequence"),
            }
        )
    return graded


def _ids(value: Any) -> list[str]:
    ids = value if isinstance(value, list) else [value] if value else []
    return [str(i).upper() for i in ids]


def _by_id(data: dict[str, Any], key: str, wrong: list[str]) -> dict[str, Any]:
    value = data.get(key) or {}
    if not isinstance(value, dict):
        wrong.append(f"{key}: maps the number of a native finding, N1…")
        return {}
    return {str(k).upper(): v for k, v in value.items()}


def _answers_a_brief(data: Any) -> bool:
    """Whether it holds a part that only such an answer has."""
    answer = data if isinstance(data, dict) else {"findings": data}
    found = answer.get("findings")
    listed = found if isinstance(found, list) else []
    return any(part in answer for part in ("brief", "known", "dismissed")) or any(
        isinstance(item, dict) and "native" in item for item in listed
    )


def _sorted_out(
    data: Any,
    native: list[Native],
    known: set[str],
    holding: set[str],
    wrong: list[str],
) -> tuple[int, list[dict[str, str]]]:
    """What the reviewer says became of each native finding: how many are the defect of
    another, and those that do not hold. Each has one place in the answer; what is
    wrong goes to `wrong`."""
    answer = data if isinstance(data, dict) else {"findings": data}
    found = answer.get("findings")
    listed = found if isinstance(found, list) else []
    kept = [_ids(item.get("native")) for item in listed if isinstance(item, dict)]
    same = _by_id(answer, "known", wrong)
    dismissed = _by_id(answer, "dismissed", wrong)
    given = Counter([*(i for ids in kept for i in ids), *same, *dismissed])
    wrong += [f"{n.id} is left out" for n in native if not given[n.id]]
    wrong += [f"{i} has {count} places" for i, count in given.items() if count > 1]
    wrong += [f"there is no {i}" for i in given if i not in {n.id for n in native}]
    wrong += [
        f"{i} is known as {found}, which is no finding"
        for i, found in same.items()
        if str(found).upper() not in known
    ]
    wrong += [
        f"{i} is known as {found}, which is fixed: reopen {found} if its fix was to "
        f"check and does not hold, give {i} a finding of its own if it was not, or "
        f"dismiss {i}"
        for i, found in same.items()
        if str(found).upper() in holding
    ]
    ruled_out = []
    for found in native:
        if found.id not in dismissed:
            continue
        told = dismissed[found.id]
        told = told if isinstance(told, dict) else {"reason": told}
        reason = _text(told, "reason")
        if not reason:
            wrong.append(f"{found.id} is dismissed without a reason")
        title = _text(told, "title") or found.problem
        ruled_out.append({"title": title, "where": found.where, "reason": reason})
    return sum(len(ids) - 1 for ids in kept if ids) + len(same), ruled_out


def parse_report(data: Any) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """A reviewer's report: a list of findings, or {"findings": […], "reopened":
    {id: why}}. A finding may keep the native review's own fields: `severity`,
    `short_summary` for its title, `summary` for its problem and `failure_scenario`
    for its scenario. Refused with every entry at fault."""
    wrong: list[str] = []
    report = _report(data, wrong)
    if wrong:
        raise ReviewError(refusal(wrong))
    return report


def _report(data: Any, wrong: list[str]) -> tuple[list[dict[str, Any]], dict[str, str]]:
    if isinstance(data, list):
        data = {"findings": data}
    if not isinstance(data, dict):
        raise ReviewError("a report is a JSON list of findings, or an object")
    listed = data.get("findings")
    if not isinstance(listed, list):
        wrong.append("findings: missing, a list, [] when there is none")
        listed = []
    reopened = data.get("reopened")
    if reopened is None:
        reopened = {}
    elif not isinstance(reopened, dict):
        wrong.append("reopened: maps a finding's id to why its fix does not hold")
        reopened = {}
    findings = []
    for index, item in enumerate(listed, 1):
        where = f"findings[{index}]"
        if isinstance(item, dict):
            findings.append(_finding(where, item, wrong))
        else:
            wrong.append(f"{where}: not an object")
    return findings, {
        str(k): " ".join(str(v).split()) or "…" for k, v in reopened.items()
    }


def loads(text: str) -> Any:
    """The JSON of a report, out of the fence or the prose around it if any."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    fenced = re.search(r"```(?:json)?\s*\n(.*?)\n```", text, re.S)
    if fenced:
        text = fenced[1]
    starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
    if starts:
        start = min(starts)
        end = max(text.rfind("}"), text.rfind("]"))
        try:
            return json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            pass
    raise ReviewError("the report holds no JSON a reviewer's report is written in")


def verdict(review: Review) -> str:
    step = review.next_step()
    passes = len(review.passes)
    if step == OFF:
        left = [f.id for f in review.open()]
        plural = "s" if len(left) > 1 else ""
        still = f", {len(left)} finding{plural} open: {' '.join(left)}" if left else ""
        return f"**{TURNED_OFF.capitalize()}**{still}."
    if step == NATIVE:
        return "Not reviewed yet."
    if review.opened:
        head = review.opened.head[:7]
        return f"**In progress**: pass {passes + 1} under way on `{head}`."
    if step == CLEAN:
        head = review.passes[-1].head[:7]
        plural = "es" if passes > 1 else ""
        after = " ".join(f.id for f in review.to_verify())
        then = f", then {after} fixed without a pass" if after else ""
        by = ", by the native review alone" if review.passes[-1].alone else ""
        return (
            f"**Clean** at `{head}` after {passes} pass{plural}{by}{then}: "
            f"nothing left to settle."
        )
    if step == SETTLE:
        ids = " ".join(f.id for f in review.open())
        return f"**In progress**, pass {passes}: {ids} to settle."
    left = [f.id for f in review.unreviewed()]
    if step == AGAIN:
        if not left:
            return f"**In progress**: {review.blocking()}."
        return f"**In progress**: the fixes of pass {passes} to review again."
    why = f"{' '.join(left)} fixed but not reviewed again" if left else ""
    return (
        f"**Stopped** after {passes} passes: {why or review.blocking()}; "
        f"the user decides."
    )
