"""A branch's review, kept in one comment of its issue: the passes run, the findings
each one reported and how each was settled, and what the loop does next.

The first pass is Claude Code's native review; each later one, a reviewer with a
fresh context checking the fixes and the changes since. The loop reviews again
while a pass reported an important finding that was then fixed, up to MAX_PASSES.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any

MARKER = "<!-- pacenotes:review -->"
STATE = re.compile(r"\n*<!-- pacenotes:review-state (.*?) -->", re.S)
MAX_PASSES = 5

IMPORTANT, PRE_EXISTING, NIT = "important", "pre_existing", "nit"
SEVERITIES = (IMPORTANT, PRE_EXISTING, NIT)
OPEN, FIXED, DISMISSED, FILED, SKIPPED = (
    "open",
    "fixed",
    "dismissed",
    "filed",
    "skipped",
)
REVIEWERS = ("native /code-review", "fresh reviewer agent")

NATIVE, SETTLE, AGAIN, CAP, CLEAN = "native", "settle", "again", "cap", "clean"


class ReviewError(Exception):
    pass


@dataclass
class Finding:
    id: str
    found: int
    severity: str
    title: str
    file: str = ""
    line: int | None = None
    detail: str = ""
    status: str = OPEN
    note: str = ""
    commit: str = ""
    test: str = ""
    settled_after: int = 0

    @property
    def where(self) -> str:
        if not self.file:
            return ""
        return f"{self.file}:{self.line}" if self.line else self.file

    @property
    def outcome(self) -> str:
        if self.status == FIXED:
            test = f", test {self.test}" if self.test else ""
            return f"fixed in {self.commit[:7]}{test}"
        if self.status == FILED:
            return f"filed as {self.note}"
        if self.status in (DISMISSED, SKIPPED):
            return f"{self.status}: {self.note}" if self.note else self.status
        return f"open{f' ({self.note})' if self.note else ''}"


@dataclass
class Pass:
    number: int
    head: str
    base: str
    at: str
    reported: list[str] = field(default_factory=list)

    @property
    def reviewer(self) -> str:
        return REVIEWERS[0] if self.number == 1 else REVIEWERS[1]


@dataclass
class Review:
    passes: list[Pass] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)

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

    def next_step(self) -> str:
        if not self.passes:
            return NATIVE
        if self.open():
            return SETTLE
        if not any(f.severity == IMPORTANT for f in self.to_verify()):
            return CLEAN
        return CAP if len(self.passes) >= MAX_PASSES else AGAIN

    def blocking(self) -> str:
        """Why a merge waits for this review, or ''."""
        important = [f.id for f in self.open() if f.severity == IMPORTANT]
        if important:
            return f"{', '.join(important)} open"
        if self.next_step() == AGAIN:
            ids = [f.id for f in self.to_verify() if f.severity == IMPORTANT]
            return f"{', '.join(ids)} fixed, not reviewed again"
        if self.next_step() == CAP:
            return f"{MAX_PASSES} passes and important fixes not reviewed again"
        return ""

    def record(self, head: str, base: str, at: str, data: Any) -> Pass:
        """A pass and what it reported: new findings, fixes that do not hold."""
        if len(self.passes) >= MAX_PASSES:
            raise ReviewError(f"{MAX_PASSES} passes run already: the user decides")
        if self.passes and self.open():
            ids = " ".join(f.id for f in self.open())
            raise ReviewError(f"settle {ids} before reviewing again")
        new, reopened = parse_report(data)
        verified = {f.id: f for f in self.to_verify()}
        unknown = [i for i in reopened if i.upper() not in verified]
        if unknown:
            raise ReviewError(
                f"{', '.join(unknown)} reopened but not fixed since the last pass "
                f"(fixed since: {', '.join(verified) or 'none'})"
            )
        done = Pass(number=len(self.passes) + 1, head=head, base=base, at=at)
        for key, why in reopened.items():
            finding = verified[key.upper()]
            finding.status, finding.note = (
                OPEN,
                f"reopened by pass {done.number}: {why}",
            )
            finding.commit = finding.test = ""
            done.reported.append(finding.id)
        count = max((int(f.id[1:]) for f in self.findings), default=0)
        for item in new:
            count += 1
            self.findings.append(Finding(id=f"F{count}", found=done.number, **item))
            done.reported.append(f"F{count}")
        self.passes.append(done)
        return done

    def settle(
        self,
        ids: list[str],
        status: str,
        *,
        note: str = "",
        commit: str = "",
        test: str = "",
    ) -> list[Finding]:
        findings = self.get(ids)
        for finding in findings:
            if status == FILED and finding.severity == IMPORTANT:
                raise ReviewError(
                    f"{finding.id} is important: fix it in this branch, or dismiss it "
                    f"with a proof"
                )
            if status == SKIPPED and finding.severity != NIT:
                raise ReviewError(
                    f"{finding.id} is {finding.severity}: only a nit is skipped"
                )
            if status == FIXED and finding.severity == IMPORTANT and not test:
                raise ReviewError(
                    f"{finding.id} is important: name the test that pins its fix"
                )
        for finding in findings:
            finding.status, finding.note = status, note
            finding.commit, finding.test = commit, test
            finding.settled_after = len(self.passes)
        return findings

    def to_json(self) -> dict[str, Any]:
        return {
            "passes": [asdict(p) for p in self.passes],
            "findings": [asdict(f) for f in self.findings],
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Review:
        return cls(
            passes=[Pass(**p) for p in data.get("passes", [])],
            findings=[Finding(**f) for f in data.get("findings", [])],
        )


def _text(item: dict[str, Any], *keys: str) -> str:
    return " ".join(str(item[k]).strip() for k in keys if item.get(k)).strip()


def parse_report(data: Any) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """A reviewer's report: a list of findings, or {"findings": […], "reopened":
    {id: why}}. A finding takes `title` or `short_summary`, `detail` or `summary`
    and `failure_scenario`: the native review's own fields."""
    if isinstance(data, list):
        data = {"findings": data}
    if not isinstance(data, dict):
        raise ReviewError("a report is a JSON list of findings, or an object")
    reopened = data.get("reopened") or {}
    if not isinstance(reopened, dict):
        raise ReviewError(
            '"reopened" maps a finding\'s id to why its fix does not hold'
        )
    findings = []
    for index, item in enumerate(data.get("findings") or [], 1):
        if not isinstance(item, dict):
            raise ReviewError(f"finding {index} is not an object")
        severity = str(item.get("severity") or IMPORTANT)
        if severity not in SEVERITIES:
            raise ReviewError(
                f"finding {index}: severity {severity!r}, not one of "
                f"{', '.join(SEVERITIES)}"
            )
        title = _text(item, "title") or _text(item, "short_summary")
        detail = _text(item, "detail") or _text(item, "summary", "failure_scenario")
        if not title and not detail:
            raise ReviewError(f"finding {index} has no title")
        line = item.get("line")
        findings.append(
            {
                "severity": severity,
                "title": title or detail.split(". ")[0][:80],
                "file": str(item.get("file") or ""),
                "line": int(line) if line not in (None, "") else None,
                "detail": detail if detail != title else "",
            }
        )
    return findings, {str(k): str(v) for k, v in reopened.items()}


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


def of_comment(body: str) -> Review:
    found = STATE.search(body)
    if not found:
        raise ReviewError("the review comment has lost its state")
    return Review.from_json(json.loads(found[1]))


def counts(review: Review, done: Pass) -> dict[str, int]:
    reported = review.get(done.reported)
    return {s: sum(f.severity == s for f in reported) for s in SEVERITIES}


def verdict(review: Review) -> str:
    step = review.next_step()
    passes = len(review.passes)
    if step == NATIVE:
        return "Not reviewed yet."
    if step == CLEAN:
        head = review.passes[-1].head[:7]
        plural = "es" if passes > 1 else ""
        return (
            f"**Clean** at `{head}` after {passes} pass{plural}: "
            f"no important finding left."
        )
    if step == SETTLE:
        ids = " ".join(f.id for f in review.open())
        return f"**In progress**, pass {passes}: {ids} to settle."
    if step == AGAIN:
        return f"**In progress**: the fixes of pass {passes} to review again."
    return (
        f"**Stopped** after {MAX_PASSES} passes: "
        f"{' '.join(f.id for f in review.to_verify())} fixed but not reviewed again; "
        f"the user decides."
    )


def render(review: Review) -> str:
    lines = [MARKER, "## Review", "", verdict(review)]
    if review.passes:
        lines += [
            "",
            "| Pass | Head | Base | Reviewer | Important | Pre-existing | Nit | At |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for done in review.passes:
            c = counts(review, done)
            lines.append(
                f"| {done.number} | `{done.head[:7]}` | `{done.base[:7]}` | "
                f"{done.reviewer} | {c[IMPORTANT]} | {c[PRE_EXISTING]} | {c[NIT]} | "
                f"{done.at} |"
            )
    if review.findings:
        lines += ["", "### Findings", ""]
        for f in review.findings:
            box = "x" if f.status != OPEN else " "
            where = f" · `{f.where}`" if f.where else ""
            lines.append(f"- [{box}] **{f.id}** · {f.severity}{where} · {f.title}")
            if f.detail:
                lines.append(f"  {' '.join(f.detail.split())}")
            lines.append(f"  → {f.outcome}")
    state = json.dumps(review.to_json(), ensure_ascii=False, separators=(",", ":"))
    state = state.replace(">", "\\u003e")
    lines += ["", f"<!-- pacenotes:review-state {state} -->"]
    return "\n".join(lines) + "\n"
