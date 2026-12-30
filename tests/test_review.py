"""A branch's review kept in one pull request comment: its passes, its findings,
how each is settled, what comes next, and the merge it holds."""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
import tempfile
from pathlib import Path
from typing import Any

import pytest

from pacenotes import config, models, review_comment
from pacenotes.cli import main
from pacenotes.commands import review as review_command
from pacenotes.github import GitHub, GitHubAddresses
from pacenotes.gitlab import GitLab
from pacenotes.review import (
    AGAIN,
    CAP,
    CLEAN,
    MAX_PASSES,
    NATIVE,
    REVIEWING,
    SETTLE,
    Review,
    ReviewError,
    loads,
    parse_report,
    verdict,
)
from pacenotes.review_comment import MARKER, of_comment, render
from pacenotes.templates import KINDS, language_of, languages, locale
from pacenotes.templates import render as template

from .conftest import FakeGh, FakeGit, behind

HEAD = "a" * 40
BASE = "b" * 40
FIX = "c" * 40
NEXT = "d" * 40
REPO = "https://github.com/o/r"
ADDRESSES = GitHubAddresses(REPO)
AT = ["--commit", f"{BASE}...{HEAD}"]
TOLD = {"problem": "The last is skipped.", "scenario": "Three.", "consequence": "Two."}
BUG = {
    "criticality": "major",
    "file": "src/a.py",
    "line": 3,
    "title": "Off by one",
    **TOLD,
}
WORSE = {**BUG, "criticality": "critical", "title": "Data lost"}
OLD = {**BUG, "pre_existing": True, "file": "src/b.py", "line": None, "title": "Leak"}
NIT = {"criticality": "minor", "title": "Name", "problem": "It says the opposite."}


FOUND = [
    {
        "severity": "important",
        "file": "src/a.py",
        "line": n,
        "summary": f"Summary {n}.",
        "failure_scenario": f"Scenario {n}.",
    }
    for n in (1, 2, 3, 4)
]


def _opened(review: Review, native: Any, **more: Any) -> Review:
    start = review.passes[-1].head if review.passes else BASE
    review.open_pass(NEXT, BASE, start, native, branch="trips", **more)
    return review


def _told(review: Review, answer: Any = None) -> dict[str, Any]:
    """An answer to the brief of the pass under way."""
    assert review.opened
    parts = {"findings": [], "reopened": {}, **(answer or {})}
    return {**parts, "brief": review.opened.id}


def _reviewed(*reports: Any) -> Review:
    review = Review()
    for report in reports:
        review.record(HEAD, BASE, "2026-12-10 10:00", report)
    return review


# the report


@pytest.mark.parametrize(
    "report",
    [
        WORSE,
        {},
        {"finding": [WORSE]},
        {"findings": None},
        {"findings": WORSE},
        {"reopened": {"F1": "Still there."}},
    ],
)
def test_a_report_without_its_findings_records_nothing(report: Any) -> None:
    review = _reviewed([BUG])
    review.fix("F1", FIX, test="t::a")
    before = review.to_json()
    with pytest.raises(ReviewError, match="findings: missing, a list"):
        review.record(HEAD, BASE, "now", report)
    assert review.to_json() == before

    _opened(review, [])
    assert review.opened
    before = review.to_json()
    with pytest.raises(ReviewError, match="findings: missing, a list"):
        review.record("", "", "now", {**report, "brief": review.opened.id})
    assert review.to_json() == before


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        ({}, r"reopened: missing, \{\} when every fix"),
        ({"reopen": {"F1": "Still there."}}, r"reopened: missing, \{\} when every fix"),
        ({"reopened": None}, r"reopened: missing, \{\} when every fix"),
        ({"reopened": []}, "reopened: maps a finding"),
        ({"reopened": False}, "reopened: maps a finding"),
        ({"reopened": ""}, "reopened: maps a finding"),
    ],
)
def test_an_answer_without_what_it_reopens_records_nothing(
    answer: Any, error: str
) -> None:
    review = _fixed_once()
    _opened(review, [])
    assert review.opened
    before = review.to_json()

    told = {"findings": [], **answer, "brief": review.opened.id}
    with pytest.raises(ReviewError, match=error):
        review.record("", "", "now", told)
    assert review.to_json() == before


@pytest.mark.parametrize("report", [[], {"findings": []}])
def test_an_empty_list_of_findings_is_a_review_that_found_nothing(report: Any) -> None:
    review = _reviewed(report)
    assert (review.findings, review.next_step()) == ([], CLEAN)


def test_a_report_takes_the_native_reviews_own_fields() -> None:
    native = {
        "severity": "important",
        "file": "src/a.py",
        "line": 3,
        "short_summary": "Off by one",
        "summary": "The last item is skipped.",
        "failure_scenario": "Three items,\ntwo shown.",
    }
    findings, reopened = parse_report(
        [{**native, "criticality": "Major", "consequence": "An order is lost."}]
    )

    assert findings == [
        {
            "criticality": "major",
            "title": "Off by one",
            "file": "src/a.py",
            "line": 3,
            "problem": "The last item is skipped.",
            "scenario": "Three items, two shown.",
            "consequence": "An order is lost.",
            "pre_existing": False,
        }
    ]
    assert reopened == {}


@pytest.mark.parametrize(
    "item", [{**BUG, "severity": "pre_existing"}, {**BUG, "pre_existing": True}]
)
def test_a_finding_there_before_the_change_is_told_apart(item: Any) -> None:
    finding = _reviewed([item]).findings[0]

    assert (finding.criticality, finding.pre_existing) == ("major", True)
    assert not finding.blocks


def test_a_report_names_the_fixes_that_do_not_hold() -> None:
    findings, reopened = parse_report({"findings": [], "reopened": {"F1": "Still."}})

    assert (findings, reopened) == ([], {"F1": "Still."})


@pytest.mark.parametrize(
    ("report", "error"),
    [
        ("text", "a JSON list"),
        ([{**BUG, "severity": "major"}], r"findings\[1\]\.severity: 'major'"),
        ([{**BUG, "criticality": ""}], r"findings\[1\]\.criticality: ''"),
        ([NIT, {**BUG, "criticality": "high"}], r"findings\[2\]\.criticality: 'high'"),
        ([{**NIT, "severity": "important"}], "major at least, not minor"),
        (
            [{"criticality": "minor"}],
            r"findings\[1\]\.title: missing.*\nfindings\[1\]\.problem: missing",
        ),
        (
            [{**BUG, "scenario": " ", "consequence": None}],
            (
                r"findings\[1\]\.scenario: missing, a major finding has one\n"
                r"findings\[1\]\.consequence: missing"
            ),
        ),
        (["x"], r"findings\[1\]: not an object"),
        ({"findings": [], "reopened": ["F1"]}, "reopened: maps a finding"),
    ],
)
def test_a_report_out_of_shape_is_refused(report: Any, error: str) -> None:
    with pytest.raises(ReviewError, match=error):
        parse_report(report)


@pytest.mark.parametrize("line", ["12-15", [12, 15], 12.7, True, float("inf")])
def test_a_report_out_of_shape_is_refused_for_its_line(line: Any) -> None:
    with pytest.raises(ReviewError, match=r"findings\[2\]\.line: .+ is not a whole"):
        parse_report([BUG, {**BUG, "line": line}])


def test_a_malformed_report_is_refused() -> None:
    quoted = json.dumps(BUG).replace("The last is", 'The "last" is')

    for report in (f"[{json.dumps(BUG)}, {quoted}]", f'{{"findings": [{quoted}]}}'):
        with pytest.raises(ReviewError, match="no JSON"):
            loads(report)


@pytest.mark.parametrize("line", [12, 12.0, "12"])
def test_a_whole_line_is_read_however_it_is_written(line: Any) -> None:
    [finding], _ = parse_report([{**BUG, "line": line}])
    assert repr(finding["line"]) == "12"


def test_the_json_of_a_report_is_found_in_its_fence_or_its_prose() -> None:
    assert loads('Done.\n```json\n{"findings": []}\n```\n') == {"findings": []}
    assert loads('Here: [{"title": "x"}] that is all') == [{"title": "x"}]
    with pytest.raises(ReviewError, match="no JSON"):
        loads("Nothing found.")


# the loop


def test_a_pass_numbers_its_findings_after_the_known_ones() -> None:
    review = _reviewed([BUG, NIT])
    review.fix("F1", FIX, test="t::a")
    review.settle(["F2"], "skipped")
    review.record(HEAD, BASE, "now", [OLD])

    assert [f.id for f in review.findings] == ["F1", "F2", "F3"]
    assert review.passes[1].reported == ["F3"]
    assert review.findings[2].found == 2


def test_the_loop_starts_with_the_native_review_then_settles() -> None:
    assert Review().next_step() == NATIVE
    assert _reviewed([BUG]).next_step() == SETTLE


def test_an_important_finding_fixed_is_reviewed_again() -> None:
    review = _reviewed([BUG, NIT])
    review.fix("F1", FIX, test="t::a")
    review.fix("F2", NEXT)

    assert review.next_step() == AGAIN
    assert [f.id for f in review.to_verify()] == ["F1", "F2"]


@pytest.mark.parametrize("nit", ["skipped", "fixed"])
def test_no_important_fix_ends_the_loop(nit: str) -> None:
    review = _reviewed([BUG, NIT])
    review.settle(["F1"], "dismissed", note="Ruled out by tests/t.py")
    if nit == "fixed":
        review.fix("F2", FIX)
    else:
        review.settle(["F2"], nit)

    assert review.next_step() == CLEAN
    assert review.blocking() == ""


def _reopened_nit() -> Review:
    review = _reviewed([NIT])
    review.fix("F1", FIX)
    review.record(HEAD, BASE, "now", {"findings": [], "reopened": {"F1": "Empty."}})
    review.fix("F1", NEXT)
    return review


def test_a_reopened_minor_fix_fixed_again_is_reviewed_again() -> None:
    review = _reopened_nit()

    assert review.next_step() == AGAIN
    assert review.blocking() == "F1 fixed, not reviewed again"


def test_past_the_last_pass_a_reopened_minor_fix_is_the_users_call() -> None:
    review = _reopened_nit()
    review.max_passes = 2

    assert review.next_step() == CAP
    assert review.blocking() == "2 passes and fixes not reviewed again"


def test_a_reopened_minor_finding_skipped_needs_no_pass() -> None:
    review = _reviewed([NIT])
    review.fix("F1", FIX)
    review.record(HEAD, BASE, "now", {"findings": [], "reopened": {"F1": "Empty."}})
    review.settle(["F1"], "skipped")

    assert review.next_step() == CLEAN


def test_a_reopened_minor_fix_a_pass_saw_is_clean() -> None:
    review = _reopened_nit()
    review.record(NEXT, BASE, "now", [])

    assert review.next_step() == CLEAN


def test_a_fix_after_a_clean_review_s_last_pass_is_named_in_its_verdict() -> None:
    review = _reviewed([BUG, NIT, {**NIT, "title": "Other"}])
    review.fix("F1", FIX, test="t::a")
    review.record(NEXT, BASE, "now", [])
    review.fix("F2", "e" * 40)
    review.fix("F3", "f" * 40)

    assert review.next_step() == CLEAN
    assert verdict(review) == (
        "**Clean** at `ddddddd` after 2 passes, then F2 F3 fixed without a pass: "
        "nothing left to settle."
    )


def test_a_clean_review_without_a_fix_after_its_last_pass_says_its_head() -> None:
    review = _reviewed([BUG])
    review.fix("F1", FIX, test="t::a")
    review.record(NEXT, BASE, "now", [])

    assert verdict(review) == (
        "**Clean** at `ddddddd` after 2 passes: nothing left to settle."
    )


def test_a_fix_that_does_not_hold_opens_its_finding_again() -> None:
    review = _reviewed([BUG])
    review.fix("F1", FIX, test="t::a")
    review.record(
        HEAD, BASE, "now", {"findings": [], "reopened": {"F1": "Empty list."}}
    )

    finding = review.findings[0]
    assert (finding.status, finding.commit) == ("open", "")
    assert finding.note == "reopened by pass 2: Empty list."
    assert review.passes[1].reported == []
    assert review.passes[1].checked == {"F1": "Empty list."}
    assert review.blocking() == "F1 open"


def test_only_a_fix_since_the_last_pass_can_be_reopened() -> None:
    review = _reviewed([BUG])
    review.settle(["F1"], "dismissed", note="x")

    with pytest.raises(ReviewError, match="F1 reopened but not fixed"):
        review.record(HEAD, BASE, "now", {"findings": [], "reopened": {"F1": "No."}})


def test_a_pass_opens_once_every_finding_is_settled() -> None:
    review = _reviewed([BUG])

    with pytest.raises(ReviewError, match="settle F1"):
        _opened(review, [])
    assert review.opened is None


def test_a_review_made_is_recorded_whatever_the_state_of_the_loop() -> None:
    review = _reviewed([BUG], [NIT])
    for _ in range(MAX_PASSES):
        review.record(HEAD, BASE, "now", [])

    assert len(review.passes) == MAX_PASSES + 2
    assert [f.id for f in review.open()] == ["F1", "F2"]


def test_the_merge_waits_for_the_pass_under_way() -> None:
    review = _opened(_reviewed([]), FOUND[:1])

    assert review.next_step() == REVIEWING
    assert review.blocking() == "pass 2 under way"
    answer = _told(review, {"dismissed": {"N1": {"reason": "No."}}})
    review.record("e" * 40, BASE, "now", answer)
    assert (review.next_step(), review.blocking()) == (CLEAN, "")


def test_a_pass_is_about_the_commit_it_was_opened_on() -> None:
    review = _opened(_reviewed([]), [])
    done = review.record("e" * 40, "e" * 40, "now", _told(review))

    assert (done.start, done.head, done.base) == (HEAD, NEXT, BASE)


@pytest.mark.parametrize("reopened", [{}, {"F1": "Not on a worktree."}])
def test_a_fix_made_during_a_pass_is_left_to_the_next(reopened: Any) -> None:
    review = _reviewed([BUG, WORSE])
    review.fix("F1", FIX, test="t::a")
    review.fix("F2", "e" * 40, test="t::b")
    _opened(review, [])
    review.fix("F1", "f" * 40, test="t::a")
    done = review.record(HEAD, BASE, "now", _told(review, {"reopened": reopened}))

    assert done.checked == {**reopened, "F2": None}
    assert review.findings[0].commit == "f" * 40
    assert [f.id for f in review.to_verify()] == ["F1"]
    assert review.next_step() == AGAIN


def test_each_native_finding_is_kept_merged_or_dismissed() -> None:
    review = _reviewed([NIT])
    review.settle(["F1"], "skipped")
    _opened(review, FOUND)
    answer = {
        "findings": [{**BUG, "native": ["n1", "N3"]}, OLD],
        "dismissed": {"N2": {"title": "A race", "reason": "One thread runs."}},
        "known": {"N4": "f1"},
    }
    done = review.record(HEAD, BASE, "now", _told(review, answer))

    assert done.reported == ["F2", "F3"]
    assert (done.native, done.merged) == (4, 2)
    assert done.ruled_out == [
        {"title": "A race", "where": "src/a.py:2", "reason": "One thread runs."}
    ]
    assert [f.id for f in review.open()] == ["F2", "F3"]


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        ({}, "^N1 is left out\nN2 is left out\n"),
        ({"findings": [{**BUG, "native": "N1"}]}, "^N2 is left out"),
        (
            {"findings": [{**BUG, "native": ["N1", "N2"]}], "known": {"N2": "F1"}},
            "^N2 has 2 places",
        ),
        ({"findings": [{**BUG, "native": ["N1", "N2", "N3"]}]}, "^there is no N3"),
        ({"known": {"N1": "F1", "N2": "F9"}}, "^N2 is known as F9, which is no find"),
        (
            {"dismissed": {"N1": "No.", "N2": {"title": "A race", "reason": " "}}},
            "^N2 is dismissed without a reason",
        ),
        ({"dismissed": ["N1", "N2"]}, "dismissed: maps the number"),
    ],
)
def test_an_answer_that_loses_a_native_finding_records_nothing(
    answer: Any, error: str
) -> None:
    review = _reviewed([NIT])
    review.settle(["F1"], "skipped")
    _opened(review, FOUND[:2])
    before = review.to_json()

    with pytest.raises(ReviewError, match=error):
        review.record(HEAD, BASE, "now", _told(review, answer))
    assert review.to_json() == before


@pytest.mark.parametrize("native", ["F1", {"findings": None}, [{"file": "a.py"}], [1]])
def test_native_findings_out_of_shape_open_no_pass(native: Any) -> None:
    review = Review()

    with pytest.raises(ReviewError, match="native"):
        _opened(review, native)
    assert review.opened is None


def test_the_loop_stops_after_its_last_pass() -> None:
    review = Review()
    for number in range(MAX_PASSES):
        review.record(HEAD, BASE, "now", [BUG])
        review.fix(review.findings[-1].id, str(number) * 40, test="t::a")

    assert review.next_step() == CAP
    assert review.blocking() == "5 passes and fixes not reviewed again"
    with pytest.raises(ReviewError, match="the user decides, and --extra allows one"):
        _opened(review, [])


def test_past_the_limit_each_pass_is_allowed_on_its_own() -> None:
    review = _reviewed(*([] for _ in range(MAX_PASSES)))

    _opened(review, [], extra=True)
    _opened(review, FOUND[:1])
    answer = _told(review, {"findings": [{**BUG, "native": ["N1"]}]})
    review.record(HEAD, BASE, "now", answer)
    review.fix("F1", FIX, test="t::a")
    assert review.next_step() == CAP
    with pytest.raises(ReviewError, match=r"^6 passes run already"):
        _opened(review, [])

    _opened(review, [], extra=True)
    review.record(HEAD, BASE, "now", _told(review))
    assert (review.next_step(), review.blocking()) == (CLEAN, "")


def test_how_a_finding_is_settled_depends_on_its_grade() -> None:
    review = _reviewed([BUG, OLD, NIT])

    with pytest.raises(ReviewError, match="F1 is major: fix it"):
        review.settle(["F1"], "filed", note="#8")
    with pytest.raises(ReviewError, match="F2 is major, pre-existing: only a minor"):
        review.settle(["F2"], "skipped")
    with pytest.raises(ReviewError, match="name the test"):
        review.fix("F1", FIX)
    with pytest.raises(ReviewError, match=r"no finding F9 \(known: F1, F2, F3\)"):
        review.settle(["F9"], "dismissed", note="x")
    review.settle(["F2"], "filed", note="#8")
    review.settle(["f3"], "skipped")

    assert [f.outcome for f in review.findings[1:]] == ["filed as #8", "skipped"]


def test_a_commit_fixes_one_finding_alone() -> None:
    review = _reviewed([BUG, WORSE])
    review.fix("F1", FIX, "fix: count the last", "t::a")

    with pytest.raises(ReviewError, match=r"fixes F1: .*--same-as F1"):
        review.fix("F2", FIX, test="t::b")
    review.fix("F1", FIX, "fix: count the last", "t::b")
    review.fix("F2", NEXT, test="t::b")

    assert [f.commit for f in review.findings] == [FIX, NEXT]


def test_one_change_that_fixes_two_findings_says_so() -> None:
    review = _reviewed([BUG, WORSE])

    with pytest.raises(ReviewError, match="F2 is not another finding already fixed"):
        review.fix_same("F1", "F2")
    review.fix("F1", FIX, "fix: count the last", "t::a")
    with pytest.raises(ReviewError, match="F1 is not another finding"):
        review.fix_same("F1", "F1")
    second = review.fix_same("F2", "f1")

    assert second.outcome == "fixed in ccccccc, with F1, test t::a"
    assert [f.id for f in review.to_verify()] == ["F1", "F2"]


def test_the_test_of_a_shared_fix_can_be_corrected() -> None:
    review = _reviewed([BUG, WORSE, NIT])
    review.fix("F1", FIX, test="t::a")
    review.fix_same("F2", "F1")
    review.fix_same("F3", "F2")

    review.fix("F1", FIX, test="t::b")

    assert review.findings[0].test == "t::b"
    assert [f.same_as for f in review.findings] == ["", "F1", "F1"]
    with pytest.raises(ReviewError, match="F2 is fixed with F1 already"):
        review.fix_same("F1", "F2")


@pytest.mark.parametrize("change", ["reopened", "dismissed", "fixed"])
def test_a_shared_fix_that_changes_is_shared_no_more(change: str) -> None:
    review = _reviewed([BUG, WORSE])
    review.fix("F1", FIX, test="t::a")
    review.fix_same("F2", "F1")

    if change == "reopened":
        review.record(HEAD, BASE, "now", {"findings": [], "reopened": {"F1": "Still."}})
    elif change == "dismissed":
        review.settle(["F1"], "dismissed", note="Ruled out")
    else:
        review.fix("F1", NEXT, test="t::b")

    assert review.findings[1].outcome == "fixed in ccccccc, test t::a"


# the comment


def _panels(body: str) -> list[str]:
    return re.findall(r"<details(?: open)?>.*?</details>", body, re.S)


def _finding(body: str, key: str) -> str:
    """The part of the comment about that finding."""
    [part] = re.findall(rf"^#### \S+ {key} .*?(?=^####|^</details>)", body, re.M | re.S)
    return str(part)


def test_the_comment_carries_its_state_and_reads_back() -> None:
    quoted = "a --> b `<!-- pacenotes:review-state {} -->`"
    review = _reviewed([{**BUG, "problem": quoted, "title": quoted}, NIT])
    review.fix("F1", FIX, quoted, "tests/t.py::test_a")
    body = render(review, ADDRESSES)

    assert body.startswith(f"{MARKER}\n## 🔍 Review\n")
    assert of_comment(body).to_json() == review.to_json()
    assert of_comment(body.replace("\n", "\r\n")).to_json() == review.to_json()


@pytest.mark.parametrize(
    ("criticality", "heading"),
    [
        ("critical", "#### 🔴 F1 · Critical · Off by one"),
        ("major", "#### 🟠 F1 · Major · Off by one"),
        ("minor", "#### 🟡 F1 · Minor · Off by one"),
    ],
)
def test_an_open_finding_shows_its_criticality(criticality: str, heading: str) -> None:
    body = render(_reviewed([{**BUG, "criticality": criticality}]), ADDRESSES)

    assert f"\n{heading}\n" in body


def test_a_finding_tells_its_parts_apart_and_its_whole_title() -> None:
    title = "`setup --repo` " + "writes into another repository " * 5 + "<b>"
    body = render(_reviewed([{**OLD, "title": title}]), ADDRESSES)

    assert f"F1 · Major · {title.replace('<b>', '&lt;b&gt;')}\n" in body
    assert "- 🕰️ Already there before this change\n" in body
    assert "- **Problem**: The last is skipped.\n" in body
    assert "- **Scenario**: Three.\n" in body
    assert "- **Consequence**: Two.\n" in body


@pytest.mark.parametrize(
    ("title", "shown"),
    [
        ("`` </details> `x`", "`` &lt;/details&gt; `x`"),
        ("`` a `</details>` b ``", "`` a `</details>` b ``"),
    ],
)
def test_a_findings_text_never_closes_the_panel(title: str, shown: str) -> None:
    body = render(_reviewed([{**BUG, "title": title}]), ADDRESSES)

    assert f"· Major · {shown}\n" in body


def test_a_fixed_finding_gets_a_check_and_the_link_to_its_commit() -> None:
    review = _reviewed([{**BUG, "title": "`a<b` is off"}, WORSE, OLD])
    review.fix("F1", FIX, "fix: count the last", "tests/t.py::test_a")
    review.fix_same("F2", "F1")
    review.fix("F3", NEXT, test="t::b")
    body = render(review, ADDRESSES)

    first = _finding(body, "F1")
    assert first.startswith("#### ✅ F1 · Major · `a<b` is off\n")
    link = f"[`ccccccc`]({REPO}/commit/{FIX})"
    assert (
        f"- **Fix**: {link} fix: count the last\n- 🧪 `tests/t.py::test_a`\n" in first
    )
    assert "- 🔗 Same fix as F1\n" in _finding(body, "F2")
    assert f"- **Fix**: [`{NEXT[:7]}`]({REPO}/commit/{NEXT})\n" in _finding(body, "F3")


def test_a_finding_settled_without_a_fix_gets_no_check() -> None:
    review = _reviewed([BUG, OLD, NIT])
    review.settle(["F1"], "dismissed", note="Ruled out by t.py")
    review.settle(["F2"], "filed", note="#8")
    review.settle(["F3"], "skipped")
    body = render(review, ADDRESSES)

    for key, outcome in (("F1", "dismissed"), ("F2", "filed as #8"), ("F3", "skipped")):
        part = _finding(body, key)
        assert part.startswith(f"#### ⚪ {key} · ")
        assert f"- ⚪ {outcome}\n" in part
        assert "✅" not in part
    assert "- **Reason**: Ruled out by t.py\n" in _finding(body, "F1")
    assert "Reason" not in _finding(body, "F2")


def test_the_open_findings_come_first_the_most_serious_first() -> None:
    review = _reviewed([OLD, NIT, BUG, WORSE])
    review.settle(["F1"], "filed", note="#8")
    body = render(review, ADDRESSES)

    assert re.findall(r"^#+ .*", body, re.M) == [
        "## 🔍 Review",
        "#### 🔴 F4 · Critical · Data lost",
        "#### 🟠 F3 · Major · Off by one",
        "#### 🟡 F2 · Minor · Name",
        "#### ⚪ F1 · Major · Leak",
    ]


def test_a_pass_is_unfolded_while_a_finding_of_its_own_is_open() -> None:
    review = _reviewed([BUG])
    review.fix("F1", FIX, test="t::a")
    review.record("e" * 40, BASE, "later", [NIT])

    first, second = _panels(render(review, ADDRESSES))
    assert (first[:10], second[:15]) == ("<details>\n", "<details open>\n")

    review.settle(["F2"], "skipped")
    assert "<details open>" not in render(review, ADDRESSES)


def test_the_box_at_the_top_says_where_the_review_stands() -> None:
    def box(review: Review) -> list[str]:
        return [x for x in render(review, ADDRESSES).splitlines() if x.startswith(">")]

    assert box(_reviewed([])) == [
        "> [!TIP]",
        "> **Clean** · `aaaaaaa` · Passes: 1 · 🔴 0 · 🟠 0 · 🟡 0 · ✅ 0 · ⚪ 0",
    ]
    review = _reviewed([BUG, WORSE, NIT])
    assert box(review)[0] == "> [!CAUTION]"
    assert "**To settle: F2 F1 F3** · " in box(review)[1]
    assert "🔴 1 · 🟠 1 · 🟡 1 · ✅ 0 · ⚪ 0" in box(review)[1]
    review.fix("F2", FIX, test="t::a")
    review.settle(["F3"], "skipped")
    assert box(review)[0] == "> [!WARNING]"
    assert "🔴 0 · 🟠 1 · 🟡 0 · ✅ 1 · ⚪ 1" in box(review)[1]
    review.fix("F1", NEXT, test="t::a")
    assert box(review)[0] == "> [!WARNING]"
    assert "**Fixes to review again: F1 F2**" in box(review)[1]


def test_the_comment_has_one_panel_a_pass_with_all_it_found() -> None:
    review = _reviewed([BUG, WORSE])
    review.fix("F1", FIX, test="t::a")
    review.fix("F2", NEXT, test="t::b")
    review.record(
        "e" * 40,
        BASE,
        "2026-12-10 11:00",
        {"reopened": {"f2": "Lost on a worktree."}, "findings": [NIT]},
    )
    review.fix("F2", "f" * 40, test="t::c")
    review.settle(["F3"], "skipped")
    review.record(HEAD, BASE, "later", [])
    body = render(review, ADDRESSES)
    first, second, third = _panels(body)

    assert body.count("<details") == 3
    found = "· 🔴 1 · 🟠 1 · 🟡 0\n→ ✅ 2 · ⚪ 0\n</summary>"
    assert f"<b>Pass 1</b> · native review\n{found}" in first
    assert (
        "🕐 2026-12-10 10:00 UTC · the whole branch, `bbbbbbb` → `aaaaaaa`\n" in first
    )
    assert "Checked" not in first
    assert "#### ✅ F1 · Major · Off by one\n" in first
    assert "#### ✅ F2 · Critical · Data lost\n" in first
    assert "· fresh reviewer\n· ✅ 1 · ↩️ 1\n· 🔴 0 · 🟠 0 · 🟡 1\n" in second
    assert "\n→ ✅ 0 · ⚪ 1\n</summary>" in second
    assert "→ ✅" not in third
    assert "UTC · the fixes, `aaaaaaa` → `eeeeeee`\n" in second
    assert "- ✅ F1: the fix holds\n- ↩️ F2: Lost on a worktree.\n" in second
    assert "#### ⚪ F3 · Minor · Name\n" in second
    assert "Nothing new found." in third
    assert body.count("Nothing new found.") == 1
    for title in ("Off by one", "Data lost", "Name"):
        assert len(re.findall(rf"^#### .* {title}$", body, re.M)) == 1


def test_a_panel_says_what_became_of_the_native_findings() -> None:
    review = _opened(Review(), FOUND)
    answer = {
        "findings": [{**BUG, "native": ["N1", "N3"]}],
        "dismissed": {
            "N2": {"title": "A race </details>", "reason": "One `<thread>` runs."},
            "N4": "Ruled out by tests/t.py",
        },
    }
    review.record(HEAD, BASE, "now", _told(review, answer))
    [panel] = _panels(render(review, ADDRESSES))

    assert "<b>Pass 1</b> · native review + fresh reviewer\n" in panel
    assert (
        "🔎 native review: 4 · kept: 1 · merged with another: 1 · dismissed: 2\n"
        in panel
    )
    assert panel.index("#### 🟠 F1") < panel.index("**Dismissed by the reviewer**")
    assert (
        "**Dismissed by the reviewer**\n"
        "- ⚪ `src/a.py:2` · A race &lt;/details&gt;: One `<thread>` runs.\n"
        "- ⚪ `src/a.py:4` · Summary 4.: Ruled out by tests/t.py\n"
    ) in panel


def test_a_panel_shows_where_its_pass_read_from() -> None:
    review = _reviewed([])
    _opened(review, [])
    review.record(HEAD, BASE, "now", _told(review))
    review.open_pass("e" * 40, "f" * 40, "f" * 40, [])
    review.record(HEAD, BASE, "now", _told(review))
    _, second, rebased = _panels(render(review, ADDRESSES))

    assert "UTC · the fixes, `aaaaaaa` → `ddddddd`\n" in second
    assert "UTC · the whole branch, `fffffff` → `eeeeeee`\n" in rebased


def test_the_comment_says_a_pass_is_under_way_and_keeps_its_native_findings() -> None:
    review = _opened(Review(), FOUND)
    body = render(review, ADDRESSES)

    assert "> [!WARNING]\n> **Pass under way: 1** · `ddddddd` · Passes: 0 ·" in body
    assert _panels(body) == []
    assert of_comment(body).to_json() == review.to_json()


def test_a_reopened_finding_says_which_pass_reopened_it() -> None:
    review = _reviewed([BUG])
    review.fix("F1", FIX, test="t::a")
    report = {"reopened": {"F1": "Lost on a worktree."}, "findings": []}
    review.record("e" * 40, BASE, "later", report)

    part = _finding(render(review, ADDRESSES), "F1")
    assert "- ↩️ **Pass 2**: Lost on a worktree.\n" in part


@pytest.mark.parametrize("lang", languages())
def test_the_comment_is_in_the_language_of_the_issue(lang: str) -> None:
    for kind in KINDS:
        assert language_of(template(kind, lang)) == lang
    words = locale(lang)["review"]
    review = _reviewed([BUG, NIT])
    review.settle(["F2"], "skipped")
    body = render(review, ADDRESSES, lang)

    assert f"## 🔍 {words['title']}\n" in body
    assert f"F1 · {words['major']} · Off by one" in body
    assert f"- **{words['consequence']}**: Two.\n" in body
    assert f"- ⚪ {words['skipped']}\n" in body


def test_the_language_is_known_after_an_edit_in_the_browser() -> None:
    assert language_of(template("feature", "fr").replace("\n", "\r\n")) == "fr"


def test_a_comment_in_a_language_without_words_borrows_them() -> None:
    assert "- **Problème**:" in render(_reviewed([BUG]), ADDRESSES, "fr-CA")
    assert "- **Problem**:" in render(_reviewed([BUG]), ADDRESSES, "sv")


def test_an_issue_on_no_template_gets_a_comment_in_english() -> None:
    assert language_of("It crashes.") == "en"


LONG = dict.fromkeys(("problem", "scenario", "consequence"), "x" * 800)


def _long_review() -> Review:
    """Pass 1: F1 fixed, F2 dismissed; pass 2: F3 fixed, F4 open."""
    review = _reviewed([{**BUG, **LONG}, {**BUG, **LONG}])
    review.fix("F1", FIX, test="tests/t.py::test_a")
    review.settle(["F2"], "dismissed", note="Ruled out.")
    review.record(
        HEAD,
        BASE,
        "2026-12-11 10:00",
        {"findings": [{**BUG, **LONG}] * 2, "reopened": {}},
    )
    review.fix("F3", NEXT, test="tests/t.py::test_c")
    return review


def _shortened(body: str) -> list[str]:
    keys = re.findall(r"^#### \S+ (F\d+) ", body, re.M)
    return [key for key in keys if "x" * 800 not in _finding(body, key)]


def _bytes(text: str) -> int:
    return len(text.encode("utf-8"))


def test_a_comment_over_its_limit_shortens_settled_findings_oldest_first() -> None:
    review = _long_review()
    whole = render(review, ADDRESSES)
    bodies = [whole]
    for _ in range(3):
        bodies.append(render(review, ADDRESSES, limit=_bytes(bodies[-1]) - 1))

    assert [_shortened(body) for body in bodies] == [
        [],
        ["F1"],
        ["F1", "F2"],
        ["F1", "F2", "F3"],
    ]
    shortest = bodies[-1]
    assert "**Fix**: [`ccccccc`]" in _finding(shortest, "F1")
    assert "🧪 `tests/t.py::test_a`" in _finding(shortest, "F1")
    assert "Ruled out." in _finding(shortest, "F2")
    assert "#### 🟠 F4 · Major · Off by one" in shortest
    assert all(of_comment(body).to_json() == review.to_json() for body in bodies)
    with pytest.raises(ReviewError, match="even with every settled finding shortened"):
        render(review, ADDRESSES, limit=_bytes(shortest) - 1)


def test_a_comment_within_its_limit_is_left_whole() -> None:
    review = _long_review()
    whole = render(review, ADDRESSES)

    assert render(review, ADDRESSES, limit=_bytes(whole)) == whole


def test_each_host_keeps_comments_of_its_own_size() -> None:
    review = _reviewed([{**BUG, **LONG}] * 60)
    for finding in review.findings:
        review.settle([finding.id], "dismissed", note="Ruled out.")
    whole = render(review, ADDRESSES)
    assert GitHub.comment_limit < _bytes(whole) < GitLab.comment_limit

    assert _shortened(render(review, ADDRESSES, limit=GitHub.comment_limit))
    assert render(review, ADDRESSES, limit=GitLab.comment_limit) == whole


def test_a_review_too_long_for_its_host_writes_nothing(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _world(fake_gh, fake_git)
    monkeypatch.setattr(GitHub, "comment_limit", 1_000)
    report = tmp_path / "native.json"
    report.write_text(json.dumps([BUG, NIT]))

    assert main(["review", "7", "pass", str(report)]) == 1

    assert fake_gh.body_files == []
    assert "over the 1,000 its host keeps" in capsys.readouterr().err


def test_the_layout_is_read_from_its_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = tmp_path / "layout.md"
    text = review_comment.LAYOUT.read_text(encoding="utf-8")
    monkeypatch.setattr(review_comment, "LAYOUT", layout)

    layout.write_text(
        text.replace("major 🟠", "major 🚨").replace("## 🔍 $t_title", "# $$ $t_title")
    )
    body = render(_reviewed([BUG]), ADDRESSES)
    assert "\n# $ Review\n" in body
    assert "### 🚨 F1 · Major" in body

    layout.write_text(text.replace("$t_title", "$nope"))
    with pytest.raises(ReviewError, match=r"layout.md: no value \$nope in 'comment'"):
        render(_reviewed([BUG]), ADDRESSES)
    layout.write_text(text.replace("%% pass\n", "%% other\n"))
    with pytest.raises(ReviewError, match=r"layout.md has no block 'pass'"):
        render(_reviewed([BUG]), ADDRESSES)


def test_a_comment_with_severities_keeps_its_passes_and_findings() -> None:
    def stored(key: str, found: int, severity: str, **more: Any) -> dict[str, Any]:
        return {
            "id": key,
            "found": found,
            "severity": severity,
            "title": f"{key} title",
            "file": "src/a.py",
            "line": 3,
            "detail": f"{key} in one text.",
            "status": "fixed",
            "note": "",
            "commit": FIX,
            "test": "t::a",
            "settled_after": 1,
            **more,
        }

    still = {"status": "open", "note": "reopened by pass 2: Still.", "commit": ""}
    state = {
        "passes": [
            {"number": n, "head": HEAD, "base": BASE, "at": "now", "reported": ids}
            for n, ids in ((1, ["F1", "F2", "F3"]), (2, ["F2", "F4"]))
        ],
        "findings": [
            stored("F1", 1, "important"),
            stored("F2", 1, "important", **still),
            stored("F3", 1, "pre_existing", status="filed", note="#8", commit=""),
            stored("F4", 2, "nit", status="open", commit="", settled_after=0),
        ],
    }
    body = (
        f"{MARKER}\n## Review\n\n<!-- pacenotes:review-state {json.dumps(state)} -->\n"
    )

    review = of_comment(body)

    assert [(f.criticality, f.pre_existing) for f in review.findings] == [
        ("major", False),
        ("major", False),
        ("major", True),
        ("minor", False),
    ]
    assert review.findings[0].problem == "F1 in one text."
    assert [p.reported for p in review.passes] == [["F1", "F2", "F3"], ["F4"]]
    assert [p.checked for p in review.passes] == [{}, {"F1": None, "F2": "Still."}]
    assert review.blocking() == "F2 open"
    assert of_comment(render(review, ADDRESSES)).to_json() == review.to_json()
    first, second = _panels(render(review, ADDRESSES))
    assert "<b>Pass 1</b> · native review\n" in first
    assert "<b>Pass 2</b> · fresh reviewer\n" in second
    assert "🔎" not in first + second


def test_a_comment_without_its_state_is_refused() -> None:
    with pytest.raises(ReviewError, match="lost its state"):
        of_comment(f"{MARKER}\n## 🔍 Review\n")


# the command


def _comment(review: Review, mine: bool = True) -> dict[str, Any]:
    return {
        "body": render(review, ADDRESSES),
        "url": "https://github.com/o/r/pull/9#issuecomment-42",
        "viewerDidAuthor": mine,
    }


def _world(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    *comments: Any,
    size: str = "size:M",
    body: str = "",
    target: str = "develop",
    tip: str = HEAD,
    state: str = "OPEN",
) -> None:
    behind(fake_gh, 0)
    fake_gh.on(
        "issue",
        "view",
        returns={
            "labels": [{"name": size}],
            "comments": [],
            "url": f"{REPO}/issues/7",
            "body": body or template("bug", "fr"),
            "closedByPullRequestsReferences": [{"number": 9, "url": f"{REPO}/pull/9"}],
        },
    )
    fake_gh.on(
        "pr",
        "view",
        returns={
            "number": 9,
            "baseRefName": target,
            "url": f"{REPO}/pull/9",
            "state": state,
            "mergedAt": "2026-12-10T10:00:00Z" if state == "MERGED" else None,
            "headRefName": "trips",
            "headRefOid": tip,
            "comments": list(comments),
        },
    )
    listed = {"number": 9, "state": state, "isCrossRepository": False}
    fake_gh.on("pr", "list", returns=[listed])
    fake_gh.on("pr", "comment", returns=f"{REPO}/pull/9#issuecomment-1\n")
    fake_gh.on("api", returns={"default_branch": "develop"})
    fake_gh.on("repo", "view", returns={"nameWithOwner": "o/r"})
    fake_git.on("fetch")
    fake_git.on("merge-base", returns=f"{BASE}\n")
    fake_git.on("rev-parse", "HEAD", returns=f"{HEAD}\n")
    fake_git.on("rev-parse", "--verify", returns=f"{FIX}\n")
    fake_git.on("status", returns="")
    fake_git.on("branch", "--show-current", returns="trips\n")
    fake_git.on("log", returns="Good signature for me@example.org\nfix: x\n")
    fake_git.on("log", "--no-show-signature", returns="fix: count the last\n")


@pytest.mark.parametrize("action", ["brief", "pass"])
def test_review_uses_the_request_target(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    action: str,
) -> None:
    _world(fake_gh, fake_git, target="release")
    fake_git.on(
        "rev-parse",
        "--verify",
        "--quiet",
        "refs/remotes/origin/release^{commit}",
        returns=NEXT,
    )
    fake_git.on("merge-base", "HEAD", NEXT, returns=NEXT)
    assert main(["--assistant", "codex", "review", "7"]) == 0
    assert f"codex review --base {NEXT} " in capsys.readouterr().out

    report = tmp_path / "report.json"
    report.write_text("[]")
    args = ["--commit", f"{NEXT}...{HEAD}"] if action == "brief" else []
    assert main(["review", "7", action, str(report), *args]) == 0
    saved = of_comment(fake_gh.body_files[0])
    entry = saved.opened if action == "brief" else saved.passes[0]
    assert entry is not None
    assert entry.base == NEXT


def test_retargeting_cannot_extend_the_native_review(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _world(fake_gh, fake_git)
    assert main(["review", "7"]) == 0
    assert f"--commit {BASE}...{HEAD}" in capsys.readouterr().out
    _world(fake_gh, fake_git, target="release")
    fake_git.on("merge-base", returns=NEXT)
    report = tmp_path / "report.json"
    report.write_text("[]")
    cmd = ["review", "7", "brief", str(report), "--commit"]
    assert main([*cmd, HEAD[:12]]) == 1
    assert "START...SHA" in capsys.readouterr().err
    assert main([*cmd, f"{BASE}...{HEAD}"]) == 1
    assert "review range changed" in capsys.readouterr().err
    assert fake_gh.body_files == []
    fake_git.on("merge-base", returns=BASE)
    assert main([*cmd, f"{BASE}...{HEAD}"]) == 0


def test_a_sha256_brief_requires_both_full_commit_ids(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    start, head = "b" * 64, "a" * 64
    _world(fake_gh, fake_git, tip=head)
    fake_git.on("merge-base", returns=start)
    fake_git.on("rev-parse", "HEAD", returns=head)
    assert main(["review", "7"]) == 0
    assert f"--commit {start}...{head}" in capsys.readouterr().out
    report = tmp_path / "report.json"
    report.write_text("[]")
    cmd = ["review", "7", "brief", str(report), "--commit"]
    for span in (f"{BASE}...{HEAD}", f"{start}...{start}", f"{head}...{head}"):
        assert main([*cmd, span]) == 1
        assert fake_gh.body_files == []
    assert main([*cmd, f"{start}...{head}"]) == 0
    opened = of_comment(fake_gh.body_files[0]).opened
    assert opened is not None
    assert (opened.start, opened.head) == (start, head)


def test_review_without_a_request_uses_the_default_branch(
    fake_gh: FakeGh, fake_git: FakeGit
) -> None:
    _world(fake_gh, fake_git)
    assert review_command._range(GitHub("o/r"), Path.cwd(), None) == (BASE, HEAD)
    refspec = "+refs/heads/develop:refs/remotes/origin/develop"
    assert ["fetch", "--quiet", "origin", refspec] in fake_git.calls


@pytest.mark.parametrize(("size", "level"), [("size:S", "medium"), ("size:L", "high")])
def test_review_starts_with_the_native_review_of_the_branch(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    size: str,
    level: str,
) -> None:
    _world(fake_gh, fake_git, size=size)

    assert main(["review", "7"]) == 0

    out = capsys.readouterr().out
    assert "#7 review: Not reviewed yet." in out
    options = "--include-nits --include-pre-existing"
    assert f'`code-review` skill, args "{level} {options} {BASE}...{HEAD}"\n' in out
    brief = f"`pacenotes review 7 brief FILE --commit {BASE}...{HEAD}`"
    assert out.index("code-review") < out.index(brief)
    assert out.index("brief FILE") < out.index("that reviewer records its answer")
    refspec = "+refs/heads/develop:refs/remotes/origin/develop"
    assert ["fetch", "--quiet", "origin", refspec] in fake_git.calls


def _fixed_once() -> Review:
    review = _reviewed([BUG])
    review.fix("F1", FIX, test="t::a")
    return review


@pytest.mark.parametrize(
    ("last", "base", "in_branch", "start"),
    [
        (FIX, BASE, True, FIX),
        (FIX, BASE, False, BASE),
        (HEAD, BASE, True, BASE),
        (FIX, "e" * 40, True, BASE),
    ],
)
def test_the_native_review_reads_what_the_last_pass_has_not(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    last: str,
    base: str,
    in_branch: bool,
    start: str,
) -> None:
    review = _fixed_once()
    review.passes[0].head, review.passes[0].base = last, base
    _world(fake_gh, fake_git, _comment(review), size="size:L")
    ancestor = ("merge-base", "--is-ancestor", last, "HEAD")
    fake_git.on(*ancestor, fails=None if in_branch else "not an ancestor")

    assert main(["review", "7"]) == 0

    out = capsys.readouterr().out
    assert "next: pass 2 of 5 at most:\n" in out
    assert f'args "medium {start}...{HEAD}"\n' in out
    assert f"--commit {start}...{HEAD}" in out


def test_the_next_pass_waits_for_the_changes_to_be_committed(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _world(fake_gh, fake_git)
    fake_git.on("status", returns=" M src/a.py\n")
    native = tmp_path / "native.json"
    native.write_text("[]")

    assert main(["review", "7"]) == 0
    out = capsys.readouterr().out
    assert "next: pass 1 of 5 at most: commit the changes of the checkout first" in out
    assert main(["review", "7", "brief", str(native)]) == 1
    assert fake_gh.body_files == []


def test_at_the_limit_the_user_is_given_the_ways_on(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    review = _reviewed(*([] for _ in range(MAX_PASSES - 1)), [BUG, NIT])
    review.fix("F1", FIX, test="t::a")
    review.fix("F2", NEXT)
    _world(fake_gh, fake_git, _comment(review))
    native = tmp_path / "native.json"
    native.write_text("[]")

    assert main(["review", "7"]) == 0
    out = capsys.readouterr().out
    assert "Stopped after 5 passes: F1 fixed but not reviewed again" in out
    assert "the user decides on the fixes not reviewed again, F1:" in out
    assert "**Stopped, the user decides: F1** ·" in render(review, ADDRESSES)
    assert "`pacenotes review 7 dismiss ID --reason WHY`" in out
    assert "`pacenotes merge 7 --force`" in out
    brief = f"`pacenotes review 7 brief FILE --commit {BASE}...{HEAD} --extra`"
    assert brief in out
    fake_git.on("status", returns=" M src/a.py\n")
    assert main(["review", "7"]) == 0
    out = capsys.readouterr().out
    assert "`pacenotes merge 7 --force`, or one more pass: commit the changes" in out
    fake_git.on("status", returns="")

    assert main(["review", "7", "brief", str(native), *AT]) == 1
    assert fake_gh.body_files == []
    assert main(["review", "7", "brief", str(native), *AT, "--extra"]) == 0
    assert of_comment(fake_gh.body_files[0]).opened


def test_a_pass_posts_the_review_comment(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _world(fake_gh, fake_git)
    report = tmp_path / "native.json"
    report.write_text(json.dumps([BUG, NIT]))

    assert main(["review", "7", "pass", str(report)]) == 0

    posted = of_comment(fake_gh.body_files[0])
    assert [f.id for f in posted.findings] == ["F1", "F2"]
    assert posted.passes[0].head == HEAD
    assert posted.passes[0].base == BASE
    out = capsys.readouterr().out
    assert "review comment https://github.com/o/r/pull/9#issuecomment-1" in out
    assert "next: F1 (major): fix F1 --test TEST" in out
    assert "\nlanguage: Français (fr)\n" in out


def test_the_answer_is_recorded_for_the_commit_of_the_brief(
    fake_gh: FakeGh, fake_git: FakeGit, tmp_path: Path
) -> None:
    review = _opened(Review(), FOUND[:1])
    _world(fake_gh, fake_git, _comment(review))
    fake_git.on("status", returns=" M src/a.py\n")
    answer = tmp_path / "answer.json"
    answer.write_text("[]")
    assert main(["review", "7", "pass", str(answer)]) == 1
    assert fake_gh.body_files == []

    found = {"findings": [{**BUG, "native": ["N1"]}]}
    answer.write_text(json.dumps(_told(review, found)))
    assert main(["review", "7", "pass", str(answer)]) == 0

    recorded = of_comment(fake_gh.body_files[0])
    assert (recorded.passes[0].head, recorded.opened) == (NEXT, None)


def test_a_fix_updates_the_comment_you_posted(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _world(fake_gh, fake_git, _comment(_reviewed([BUG])))

    assert main(["review", "7", "fix", "F1", "--test", "t::a", "--repo", "o/r"]) == 0

    api = [call for call in fake_gh.calls if call[1].endswith("comments/42")]
    assert api[0][1:4] == ["repos/o/r/issues/comments/42", "-X", "PATCH"]
    fixed = of_comment(fake_gh.body_files[0]).findings[0]
    assert (fixed.status, fixed.commit, fixed.test) == ("fixed", FIX, "t::a")
    link = f"[`ccccccc`]({REPO}/commit/{FIX})"
    assert f"- **Correction**: {link} fix: count the last\n" in fake_gh.body_files[0]
    assert "next: pass 2 of 5 at most:" in capsys.readouterr().out


def test_a_fix_links_to_its_test_in_its_commit(
    fake_gh: FakeGh, fake_git: FakeGit
) -> None:
    _world(fake_gh, fake_git, _comment(_reviewed([BUG])))
    fake_git.on("show", f"{FIX}:tests/t.py", returns="\ndef test_a():\n")
    proof = "tests/t.py::test_a"

    assert main(["review", "7", "fix", "F1", "--test", proof]) == 0

    body = fake_gh.body_files[0]
    assert f"\n- 🧪 [`test_a`]({REPO}/blob/{FIX}/tests/t.py#L2)\n" in body
    assert of_comment(body).findings[0].test == proof


def test_what_goes_with_the_test_of_a_fix_never_closes_the_panel(
    fake_gh: FakeGh, fake_git: FakeGit
) -> None:
    _world(fake_gh, fake_git, _comment(_reviewed([BUG])))
    fake_git.on("show", f"{FIX}:tests/t.py", returns="def test_a():\n")
    proof = "tests/t.py::test_a, then </details> by hand"

    assert main(["review", "7", "fix", "F1", "--test", proof]) == 0

    test = f"[`test_a`]({REPO}/blob/{FIX}/tests/t.py#L1)"
    assert f"- 🧪 {test}, then &lt;/details&gt; by hand\n" in fake_gh.body_files[0]


def test_a_fix_github_has_not_is_refused(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _world(fake_gh, fake_git, _comment(_reviewed([BUG])))
    commit = ("api", f"repos/o/r/commits/{FIX}")
    fake_gh.on(*commit, fails=f"gh: No commit found for SHA: {FIX} (HTTP 422)")

    assert main(["review", "7", "fix", "F1", "--test", "t::a"]) == 1
    assert fake_gh.body_files == []
    error = capsys.readouterr().err
    assert "ccccccc is not on GitHub yet" in error
    assert "`pacenotes pr 7` pushes it" in error

    fake_gh.on(*commit, fails="error connecting to api.github.com")
    assert main(["review", "7", "fix", "F1", "--test", "t::a"]) == 1
    assert "error connecting" in capsys.readouterr().err


def test_a_fix_shared_by_two_findings_is_named(
    fake_gh: FakeGh, fake_git: FakeGit
) -> None:
    review = _reviewed([BUG, WORSE])
    review.fix("F1", FIX, "fix: count the last", "t::a")
    _world(fake_gh, fake_git, _comment(review))

    assert main(["review", "7", "fix", "F2", "--test", "t::b"]) == 1
    assert main(["review", "7", "fix", "F2", "--same-as", "F1"]) == 0

    second = of_comment(fake_gh.body_files[0]).findings[1]
    assert (second.commit, second.same_as, second.test) == (FIX, "F1", "t::a")


def test_someone_elses_review_comment_is_left_alone(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _world(fake_gh, fake_git, _comment(_reviewed([BUG]), mine=False))

    assert main(["review", "7"]) == 0
    assert "Not reviewed yet." in capsys.readouterr().out


def test_a_comment_in_another_layout_takes_this_one_when_updated(
    fake_gh: FakeGh, fake_git: FakeGit
) -> None:
    posted = _comment(_reviewed([BUG, NIT]))
    state = posted["body"][posted["body"].index("<!-- pacenotes:review-state") :]
    posted["body"] = f"{MARKER}\n### Settled\n\nAnother layout.\n\n{state}"
    _world(fake_gh, fake_git, posted)

    assert main(["review", "7", "skip", "F2"]) == 0

    [body] = fake_gh.body_files
    assert "Another layout" not in body
    assert len(_panels(body)) == 1
    assert "Passe 1" in body
    assert _finding(body, "F1")
    assert _finding(body, "F2").startswith("#### ⚪ F2 · Mineur · ")


def test_the_brief_opens_the_pass_and_says_all_its_reviewer_needs(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    review = _fixed_once()
    review.passes[0].head = "e" * 40
    _world(fake_gh, fake_git, _comment(review))
    native = tmp_path / "native.json"
    native.write_text(json.dumps(FOUND[:2]))

    span = f"{review.passes[0].head}...{HEAD}"
    assert main(["review", "7", "brief", str(native), "--commit", span]) == 0

    out, err = capsys.readouterr()
    assert "#7: review comment " in err
    assert out.startswith("You review, read-only, the branch `trips` of issue #7")
    assert f"The whole change: `git diff {BASE}...{HEAD}`" in out
    assert f"To review now: `git diff {'e' * 40}...{HEAD}`" in out
    assert "- N1 important `src/a.py:1`: Summary 1. Scenario 1.\n" in out
    assert "- N2 important `src/a.py:2`: Summary 2. Scenario 2.\n" in out
    assert (
        "- F1 major `src/a.py:3`: Off by one. The last is skipped. Three. Two. "
        "Fixed in ccccccc, test `t::a`." in out
    )
    assert "- F1 major `src/a.py:3`: Off by one → fixed in ccccccc, test t::a" in out
    assert '"known": {"N4": "F3"}' in out
    assert "Each finding says, in Français (fr):" in out
    assert "its texts in Français (fr)" in out

    posted = of_comment(fake_gh.body_files[0])
    assert posted.opened
    assert [n.id for n in posted.opened.native] == ["N1", "N2"]
    assert posted.opened.verify == {"F1": FIX}
    assert out.count(f'{{"brief": "{posted.opened.id}",') == 2

    _world(fake_gh, fake_git, _comment(posted))
    fake_git.on("rev-parse", "HEAD", returns=f"{NEXT}\n")
    assert main(["review", "7"]) == 0
    assert (
        "pass 2 is under way until its reviewer records an answer: `pacenotes "
        "review 7 brief` is its task" in capsys.readouterr().out
    )
    assert main(["review", "7", "brief"]) == 0
    again = capsys.readouterr().out
    answered = r"pacenotes-review-7-\S+?\.json"
    assert re.sub(answered, "FILE", again) == re.sub(answered, "FILE", out)
    assert len(fake_gh.body_files) == 1


def test_the_brief_of_an_issue_that_says_no_language_names_none(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    opened = _comment(_opened(Review(), []))
    _world(fake_gh, fake_git, opened, body="Ça plante.")

    assert main(["review", "7", "brief"]) == 0
    out = capsys.readouterr().out
    assert "Each finding says, in the language the issue is in:" in out


def test_there_is_no_brief_without_a_pass_under_way(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _world(fake_gh, fake_git)

    assert main(["review", "7", "brief"]) == 1
    assert "no pass is under way" in capsys.readouterr().err


def test_review_prints_json(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _world(fake_gh, fake_git, _comment(_reviewed([BUG])))

    assert main(["review", "7", "--json"]) == 0

    out = json.loads(capsys.readouterr().out)
    assert (out["next"], out["blocking"]) == ("settle", "F1 open")


def test_dismiss_file_and_skip_settle_from_the_command_line(
    fake_gh: FakeGh, fake_git: FakeGit
) -> None:
    _world(fake_gh, fake_git, _comment(_reviewed([BUG, OLD, NIT])))

    assert main(["review", "7", "dismiss", "F1", "--reason", "Ruled out"]) == 0
    assert main(["review", "7", "file", "F2", "--issue", "8"]) == 0
    assert main(["review", "7", "skip", "F3"]) == 0
    assert main(["review", "7", "file", "F1", "--issue", "8"]) == 1

    outcomes = [of_comment(body).findings for body in fake_gh.body_files]
    assert outcomes[0][0].outcome == "dismissed: Ruled out"
    assert outcomes[1][1].outcome == "filed as #8"
    assert outcomes[2][2].outcome == "skipped"


def test_the_checkout_s_repository_given_before_the_action_is_checked_too(
    fake_gh: FakeGh, fake_git: FakeGit
) -> None:
    _world(fake_gh, fake_git, _comment(_reviewed([BUG])))

    assert (
        main(["review", "7", "--repo", "O/R", "dismiss", "F1", "--reason", "No"]) == 0
    )

    assert not [call for call in fake_gh.calls if "--repo" in call]
    assert any(call[1] == "repos/o/r/issues/comments/42" for call in fake_gh.calls)


@pytest.mark.parametrize(
    "answer",
    [
        {"findings": [{**BUG, "native": ["N1"]}]},
        {"findings": [], "dismissed": {}, "known": {}, "reopened": {}},
        {"findings": [BUG], "reopened": {}},
    ],
)
def test_an_answer_is_recorded_once(answer: Any) -> None:
    review = _opened(Review(), FOUND[:1] if "native" in str(answer) else [])
    answer = _told(review, answer)
    review.record(HEAD, BASE, "now", answer)
    before = review.to_json()

    with pytest.raises(ReviewError, match="no pass is under way"):
        review.record(HEAD, BASE, "now", answer)
    assert review.to_json() == before


def test_what_comes_next_never_fails_an_action_already_saved(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _world(fake_gh, fake_git, _comment(_reviewed([BUG])))
    fake_git.on("fetch", fails="Permission denied (publickey).")

    assert main(["review", "7", "fix", "F1", "--test", "t::a"]) == 0

    out = capsys.readouterr().out
    assert of_comment(fake_gh.body_files[0]).findings[0].status == "fixed"
    assert "next: `pacenotes review 7`, once this is solved: Permission denied" in out


def test_a_native_finding_known_as_a_fixed_one_reopens_it() -> None:
    review = _opened(_fixed_once(), FOUND[:1])
    answer = _told(review, {"known": {"N1": "F1"}})

    with pytest.raises(
        ReviewError, match=r"^N1 is known as F1, which is fixed: reopen"
    ):
        review.record(HEAD, BASE, "now", answer)
    review.record(HEAD, BASE, "now", {**answer, "reopened": {"f1": "Still there."}})
    assert review.blocking() == "F1 open"

    review.fix("F1", NEXT, test="t::a")
    review.record(HEAD, BASE, "now", [])
    _opened(review, FOUND[:1])
    answer = _told(review, {"known": {"N1": "F1"}})
    with pytest.raises(
        ReviewError, match=r"^N1 is known as F1, which is fixed: reopen"
    ):
        review.record(HEAD, BASE, "now", answer)


def test_a_clean_review_is_told_without_git(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _world(fake_gh, fake_git, _comment(_reviewed([])))
    fake_git.answers.clear()
    fake_git.on("branch", fails="not a git repository")

    assert main(["review", "7"]) == 0
    assert "next: none, the review is clean\n" in capsys.readouterr().out


def _clean_at(commit: str, base: str = BASE, passes: int = 1) -> Review:
    review = _reviewed(*([] for _ in range(passes)))
    review.passes[-1].head, review.passes[-1].base = commit, base
    return review


def _ahead_of(fake_git: FakeGit, commit: str) -> None:
    fake_git.on("merge-base", "--is-ancestor", commit, "HEAD")
    fake_git.on("merge-base", "--is-ancestor", "HEAD", commit, fails="ahead")


@pytest.mark.parametrize(
    ("base", "start"), [(BASE, FIX), ("e" * 40, BASE)], ids=["same-base", "rebased"]
)
def test_the_commits_made_since_a_clean_review_are_given_their_pass(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    base: str,
    start: str,
) -> None:
    _world(fake_gh, fake_git, _comment(_clean_at(FIX, base)))
    _ahead_of(fake_git, FIX)
    native = tmp_path / "native.json"
    native.write_text("[]")

    assert main(["review", "7"]) == 0
    out = capsys.readouterr().out
    assert (
        "next: none, the review is clean at `ccccccc`. Commits were made since" in out
    )
    assert f'`code-review` skill, args "medium {start}...{HEAD}"\n' in out
    assert f"`pacenotes review 7 brief FILE --commit {start}...{HEAD}`" in out
    assert "the user's call" not in out

    span = f"{start}...{HEAD}"
    assert main(["review", "7", "brief", str(native), "--commit", span]) == 0
    opened = of_comment(fake_gh.body_files[0]).opened
    assert opened is not None
    assert (opened.start, opened.head) == (start, HEAD)


def test_past_the_last_pass_the_commits_since_a_clean_review_are_the_users_call(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _world(fake_gh, fake_git, _comment(_clean_at(FIX, passes=MAX_PASSES)))
    _ahead_of(fake_git, FIX)
    native = tmp_path / "native.json"
    native.write_text("[]")

    assert main(["review", "7"]) == 0
    out = capsys.readouterr().out
    assert "one more pass, the user's call after 5 passes:\n" in out
    span = f"{FIX}...{HEAD}"
    assert f"`pacenotes review 7 brief FILE --commit {span} --extra`" in out

    cmd = ["review", "7", "brief", str(native), "--commit", span]
    assert main(cmd) == 1
    assert main([*cmd, "--extra"]) == 0


@pytest.mark.parametrize("case", ["reviewed", "elsewhere", "fork", "stale", "merged"])
def test_a_clean_review_with_no_commit_to_review_here_gives_no_pass(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    case: str,
) -> None:
    last = HEAD if case == "reviewed" else FIX
    tip = NEXT if case == "fork" else HEAD
    state = "MERGED" if case == "merged" else "OPEN"
    _world(fake_gh, fake_git, _comment(_clean_at(last)), tip=tip, state=state)
    _ahead_of(fake_git, FIX)
    if case == "elsewhere":
        fake_git.on("branch", "--show-current", returns="develop\n")
    if case == "fork":
        fake_git.on("merge-base", "--is-ancestor", NEXT, "HEAD", fails="unrelated")
    if case == "stale":
        fake_git.on("merge-base", "--is-ancestor", "HEAD", FIX)

    assert main(["review", "7"]) == 0
    assert capsys.readouterr().out.endswith("next: none, the review is clean\n")


@pytest.mark.parametrize("updated", [False, True])
def test_a_commit_reviewed_that_is_not_here_tells_a_checkout_left_behind(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    updated: bool,
) -> None:
    tip = HEAD if updated else NEXT
    _world(fake_gh, fake_git, _comment(_clean_at(FIX)), tip=tip)
    config = ("config", "--default", "", "--get")
    fake_git.on(*config, "branch.trips.remote", returns="origin")
    fake_git.on("remote", "get-url", "origin", returns=f"{REPO}.git\n")
    fake_git.on(
        *("config", "--null", "--get-all", "branch.trips.merge"),
        returns="refs/heads/trips\0",
    )
    fake_git.on("rev-parse", "--verify", "--quiet", f"{FIX}^{{commit}}", fails="none")
    fake_git.on("merge-base", "--is-ancestor", fails="not a valid commit name")
    fake_git.on("merge-base", "--is-ancestor", HEAD, "HEAD")

    assert main(["review", "7"]) == 0
    out = capsys.readouterr().out
    assert ("Commits were made since" in out) == updated
    assert out.endswith("next: none, the review is clean\n") != updated


def test_the_pass_after_a_clean_review_waits_for_the_changes_to_be_committed(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _world(fake_gh, fake_git, _comment(_clean_at(FIX)))
    _ahead_of(fake_git, FIX)
    fake_git.on("status", returns=" M src/a.py\n")

    assert main(["review", "7"]) == 0
    out = capsys.readouterr().out
    assert "the review is clean at `ccccccc`" in out
    assert "one more pass: commit the changes of the checkout first" in out


def test_the_pass_after_a_clean_review_says_what_keeps_it_from_being_told(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _world(fake_gh, fake_git, _comment(_clean_at(FIX)))
    _ahead_of(fake_git, FIX)
    fake_git.on("fetch", fails="Permission denied (publickey).")

    assert main(["review", "7"]) == 0
    out = capsys.readouterr().out
    assert "one more pass: `pacenotes review 7` gives it once this is solved" in out


def test_a_pass_starts_over_with_a_native_review_of_the_new_commit(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _world(fake_gh, fake_git, _comment(_opened(Review(), FOUND[:1])))
    native = tmp_path / "native.json"
    native.write_text("[]")

    assert main(["review", "7"]) == 0
    out = capsys.readouterr().out
    assert "To start it over on `aaaaaaa`, where the branch is now:" in out
    assert f"--include-pre-existing {BASE}...{HEAD}" in out

    assert main(["review", "7", "brief", str(native)]) == 1
    assert "give --commit, the one the native review read" in capsys.readouterr().err
    assert (
        main(["review", "7", "brief", str(native), "--commit", f"{BASE}...{FIX}"]) == 1
    )
    error = "read `ccccccc`, and the branch is at `aaaaaaa`: run it again"
    assert error in capsys.readouterr().err
    assert fake_gh.body_files == []

    assert main(["review", "7", "brief", str(native), *AT]) == 0
    reopened = of_comment(fake_gh.body_files[0]).opened
    assert reopened
    assert reopened.head == HEAD


def test_extra_needs_the_findings_of_the_native_review(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _world(fake_gh, fake_git, _comment(_opened(Review(), [])))

    assert main(["review", "7", "brief", "--extra"]) == 1
    assert "--extra opens a pass" in capsys.readouterr().err


def test_the_brief_gives_the_proofs_of_the_earlier_dismissals(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    review = _opened(Review(), FOUND[:1])
    proof = {"N1": {"title": "A race", "reason": "One thread runs."}}
    review.record(HEAD, BASE, "now", _told(review, {"dismissed": proof}))
    _world(fake_gh, fake_git, _comment(_opened(review, [])))

    assert main(["review", "7", "brief"]) == 0
    told = "- dismissed in pass 1 `src/a.py:1`: A race → One thread runs.\n"
    assert told in capsys.readouterr().out


def test_an_answer_is_to_the_brief_of_the_pass_under_way() -> None:
    review = _opened(Review(), FOUND[:1])
    first = _told(review, {"dismissed": {"N1": "Ruled out."}})
    review.open_pass(FIX, BASE, BASE, FOUND[1:2])
    moved = _told(review, {"dismissed": {"N1": "Ruled out."}})
    review.open_pass(FIX, BASE, BASE, FOUND[2:3])
    before = review.to_json()

    for answer, error in (
        (first, "started over since: .* a fresh reviewer"),
        (moved, "started over since: .* a fresh reviewer"),
        ({"findings": [], "dismissed": {"N1": "Ruled out."}}, "^brief: missing"),
        ([], "^brief: missing"),
    ):
        with pytest.raises(ReviewError, match=error) as refused:
            review.record(HEAD, BASE, "now", answer)
        assert review.opened
        assert review.opened.id not in str(refused.value)
    assert review.to_json() == before


def test_a_finding_fixed_during_a_pass_is_still_known_as_the_brief_gave_it() -> None:
    review = _reviewed([OLD])
    review.settle(["F1"], "filed", note="#9")
    _opened(review, FOUND[:1])
    review.fix("F1", FIX, test="t::a")
    done = review.record(HEAD, BASE, "now", _told(review, {"known": {"N1": "F1"}}))

    assert (done.native, done.merged) == (1, 1)
    assert review.findings[0].status == "fixed"


def test_a_pass_under_way_is_told_without_git(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _world(fake_gh, fake_git, _comment(_opened(Review(), [])))
    fake_git.on("fetch", fails="Permission denied (publickey).")
    assert main(["review", "7"]) == 0
    told = "where the branch is now: `pacenotes review 7` gives it once this is solved"
    assert told in capsys.readouterr().out

    fake_git.on("branch", "--show-current", fails="not a git repository")
    assert main(["review", "7"]) == 0
    assert "who has none recorded yet\n" in capsys.readouterr().out


@pytest.mark.parametrize(
    "answer",
    [
        {"findings": [], "dismissed": {"N1": "No."}},
        {"findings": [], "known": {}},
        {"findings": [{**BUG, "native": ["N1"]}]},
        [{**BUG, "native": ["N1"]}],
    ],
)
def test_an_answer_without_its_brief_is_no_review_made_elsewhere(answer: Any) -> None:
    review = _fixed_once()
    before = review.to_json()

    with pytest.raises(ReviewError, match="the answer to a brief, and no pass is"):
        review.record(HEAD, BASE, "now", answer)
    assert review.to_json() == before


def test_the_brief_is_given_on_the_branch_of_its_pass(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _world(fake_gh, fake_git, _comment(_opened(Review(), FOUND[:1])))
    fake_git.on("branch", "--show-current", returns="develop\n")

    assert main(["review", "7", "brief"]) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert "the pass under way is on `trips`, and this checkout on `develop`" in err


def test_a_checkout_without_the_change_has_nothing_to_review(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _world(fake_gh, fake_git)
    fake_git.on("merge-base", returns=f"{HEAD}\n")
    report = tmp_path / "report.json"
    report.write_text("[]")

    assert main(["review", "7"]) == 0
    out = capsys.readouterr().out
    assert "at most: run it in the checkout on the issue's branch" in out
    assert "code-review" not in out
    for action in (["brief", str(report), *AT], ["pass", str(report)]):
        assert main(["review", "7", *action]) == 1
        assert "this checkout has no commit to review" in capsys.readouterr().err
    assert fake_gh.body_files == []


def test_a_review_made_elsewhere_needs_no_branch(
    fake_gh: FakeGh, fake_git: FakeGit, tmp_path: Path
) -> None:
    _world(fake_gh, fake_git)
    fake_git.on("branch", "--show-current", returns="\n")
    report = tmp_path / "report.json"
    report.write_text("[]")

    assert main(["review", "7", "pass", str(report)]) == 0
    [done] = of_comment(fake_gh.body_files[0]).passes
    assert done.head == HEAD


def test_a_fixed_finding_dismissed_during_a_pass_is_known_as_such() -> None:
    review = _opened(_fixed_once(), FOUND[:1])
    review.settle(["F1"], "dismissed", note="Ruled out by tests/t.py")
    done = review.record(HEAD, BASE, "now", _told(review, {"known": {"N1": "F1"}}))

    assert (done.native, done.merged) == (1, 1)
    assert review.findings[0].status == "dismissed"


def test_at_the_limit_the_ways_on_need_no_git(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    review = _reviewed(*([] for _ in range(MAX_PASSES - 1)), [BUG])
    review.fix("F1", FIX, test="t::a")
    _world(fake_gh, fake_git, _comment(review))
    fake_git.on("fetch", fails="Permission denied (publickey).")

    assert main(["review", "7"]) == 0
    out = capsys.readouterr().out
    assert "`pacenotes merge 7 --force`, or one more pass: `pacenotes review 7`" in out
    assert "once this is solved: Permission denied" in out


@pytest.mark.parametrize(
    "name",
    [
        "HEAD",
        "trips",
        "@",
        "HEAD~0",
        f"{BASE}..{HEAD}",
        f"{BASE[:12]}...{HEAD}",
        f"{BASE}...HEAD",
        f"main...{HEAD}",
        f"{BASE}...{HEAD[:12]}",
    ],
)
def test_the_commit_the_native_review_read_is_given_by_its_sha(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    name: str,
) -> None:
    _world(fake_gh, fake_git)
    fake_git.on("rev-parse", "--verify", returns=f"{HEAD}\n")
    native = tmp_path / "native.json"
    native.write_text("[]")

    assert main(["review", "7", "brief", str(native), "--commit", name]) == 1
    assert f"{name!r} is no review range" in capsys.readouterr().err
    assert fake_gh.body_files == []


def test_a_later_pass_only_checks_the_fixes_and_what_they_break(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    def brief(review: Review) -> str:
        _world(fake_gh, fake_git, _comment(review))
        assert main(["review", "7", "brief"]) == 0
        return " ".join(capsys.readouterr().out.split())

    kept = "- it holds, and is critical or major and added by this branch: in the"
    rest = "- it holds, but is minor or was there before the branch: in `dismissed`"
    look = "for a critical or major defect it adds"

    first = brief(_opened(Review(), FOUND[:1]))
    assert "- it holds: in the `native` of one of your `findings`" in first
    assert "Look yourself for defects in what is to review now" in first
    assert not any(text in first for text in (kept, rest, look))

    later = brief(_opened(_fixed_once(), FOUND[:1]))
    assert all(text in later for text in (kept, rest, look))
    assert "- it holds: in the" not in later


def test_the_brief_names_the_rules_of_every_assistant(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _world(fake_gh, fake_git, _comment(_opened(Review(), [])))

    assert main(["review", "7", "brief"]) == 0
    out = " ".join(capsys.readouterr().out.split())
    assert (
        "The rules: the repository's `CLAUDE.md` and `AGENTS.md` files, those of the "
        "folders the change touches included."
    ) in out


def test_the_brief_says_that_a_misuse_is_minor_and_the_scope_is_the_issues(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _world(fake_gh, fake_git, _comment(_opened(Review(), [])))

    assert main(["review", "7", "brief"]) == 0
    out = " ".join(capsys.readouterr().out.split())
    assert "`major` (a wrong result or a failure when the documented use is" in out
    assert "or one that takes a misuse, such as a wrong file, branch or option" in out
    assert "- it asks for what the issue leaves out of its scope: in `dismissed`" in out


# what it holds


@pytest.mark.parametrize("other", [NIT, OLD], ids=["minor", "pre-existing"])
@pytest.mark.parametrize("fixed", [True, False], ids=["awaiting-pass", "no-fix"])
def test_merge_with_an_open_nonblocking_finding(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    other: dict[str, Any],
    fixed: bool,
) -> None:
    from .test_flow import ACCEPTED, _merge_world

    _merge_world(fake_gh, fake_git, reviewed=False)
    review = _reviewed([BUG, other] if fixed else [other])
    if fixed:
        review.fix("F1", FIX, test="t::a")
    assert review.next_step() == SETTLE
    fake_gh.on(
        "issue", "view", returns={"body": ACCEPTED, "comments": [_comment(review)]}
    )
    fake_gh.on("pr", "merge", fails="reached the host")

    assert main(["merge", "7"]) == 1
    err = capsys.readouterr().err
    if fixed:
        assert "F1 fixed, not reviewed again" in err
        assert not any(
            c[:2] in (["pr", "ready"], ["pr", "merge"]) for c in fake_gh.calls
        )
    else:
        assert "reached the host" in err


@pytest.mark.parametrize("limit", [2, 5])
def test_open_minor_cannot_hide_a_reopened_fix(limit: int) -> None:
    review = _reviewed([NIT])
    review.fix("F1", FIX)
    review.record(HEAD, BASE, "now", {"findings": [NIT], "reopened": {"F1": "Empty."}})
    review.fix("F1", NEXT)
    review.max_passes = limit

    assert review.next_step() == SETTLE
    assert review.blocking() == (
        "2 passes and fixes not reviewed again"
        if limit == 2
        else "F1 fixed, not reviewed again"
    )


def test_merge_waits_for_a_clean_review(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    from .test_flow import ACCEPTED, _merge_world

    _merge_world(fake_gh, fake_git, reviewed=False)
    review = _reviewed([BUG])
    fake_gh.on(
        "issue", "view", returns={"body": ACCEPTED, "comments": [_comment(review)]}
    )

    assert main(["merge", "7"]) == 1
    assert "#7 is not reviewed clean: F1 open" in capsys.readouterr().err
    assert not any(call[:2] == ["pr", "merge"] for call in fake_gh.calls)

    fake_gh.on("pr", "merge", fails="stop here")
    assert main(["merge", "7", "--force", "--repo", "o/r"]) == 1
    said = "#7 review: In progress, pass 1: F1 to settle. (forced)\n"
    assert said in capsys.readouterr().out
    assert any(call[:2] == ["pr", "merge"] for call in fake_gh.calls)


def test_merge_waits_for_a_pass_on_a_reopened_minor_fix(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    from .test_flow import ACCEPTED, _merge_world

    _merge_world(fake_gh, fake_git, reviewed=False)
    fake_gh.on(
        "issue",
        "view",
        returns={"body": ACCEPTED, "comments": [_comment(_reopened_nit())]},
    )

    assert main(["merge", "7"]) == 1
    err = capsys.readouterr().err
    assert "#7 is not reviewed clean: F1 fixed, not reviewed again" in err
    assert not any(call[:2] == ["pr", "merge"] for call in fake_gh.calls)


def test_merge_says_how_the_review_ended(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    from .test_flow import ACCEPTED, _merge_world

    _merge_world(fake_gh, fake_git, reviewed=False)
    fake_gh.on(
        "issue",
        "view",
        returns={"body": ACCEPTED, "comments": [_comment(_reviewed([]))]},
    )
    fake_gh.on("pr", "merge", fails="stop here")

    assert main(["merge", "7", "--repo", "o/r"]) == 1
    assert "#7 review: Clean at `aaaaaaa` after 1 pass" in capsys.readouterr().out


def test_merge_takes_a_review_clean_at_an_older_commit(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    from .test_flow import ACCEPTED, _merge_world

    _merge_world(fake_gh, fake_git, reviewed=False)
    fake_git.on("rev-parse", "HEAD", returns=f"{HEAD}\n")
    _ahead_of(fake_git, FIX)
    comments = [_comment(_clean_at(FIX))]
    fake_gh.on("issue", "view", returns={"body": ACCEPTED, "comments": comments})
    fake_gh.on("pr", "merge", fails="stop here")

    assert main(["merge", "7", "--repo", "o/r"]) == 1
    assert "#7 review: Clean at `ccccccc` after 1 pass" in capsys.readouterr().out
    assert any(call[:2] == ["pr", "merge"] for call in fake_gh.calls)


# the configuration


def _configured(tmp_path: Path, text: str) -> None:
    path = tmp_path / "home" / ".pacenotes" / "config.yaml"
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")


@pytest.mark.parametrize(("size", "level"), [("size:S", "low"), ("size:L", "max")])
def test_the_first_pass_takes_the_configured_level_of_its_size(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    size: str,
    level: str,
) -> None:
    _configured(tmp_path, "review: {native: {first: {S: low, L: max}, next: xhigh}}\n")
    _world(fake_gh, fake_git, size=size)

    assert main(["review", "7"]) == 0
    assert f'skill, args "{level} --include-nits' in capsys.readouterr().out


def test_the_later_passes_take_the_configured_next_level(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configured(tmp_path, "review: {native: {first: low, next: {M: xhigh}}}\n")
    _world(fake_gh, fake_git, _comment(_fixed_once()))
    fake_git.on("merge-base", "--is-ancestor", FIX, "HEAD")

    assert main(["review", "7"]) == 0
    assert f'...{HEAD}"\n' in (out := capsys.readouterr().out)
    assert 'args "xhigh ' in out


def test_a_size_not_configured_keeps_its_default_level(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configured(tmp_path, "review: {native: {first: {XS: low}}}\n")
    _world(fake_gh, fake_git, size="size:M")

    assert main(["review", "7"]) == 0
    assert 'skill, args "high --include-nits' in capsys.readouterr().out


def test_next_names_the_configured_agent_of_the_pass(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configured(
        tmp_path,
        "review:\n  analysis:\n    first: {model: opus, effort: high}\n"
        "    next: {model: haiku}\n",
    )
    _world(fake_gh, fake_git)

    assert main(["review", "7"]) == 0
    out = capsys.readouterr().out
    assert "with a fresh context, to an agent with model opus and effort high\n" in out

    _world(fake_gh, fake_git, _comment(_fixed_once()))
    fake_git.on("merge-base", "--is-ancestor", FIX, "HEAD")
    assert main(["review", "7"]) == 0
    assert "with a fresh context, to an agent with model haiku\n" in (
        capsys.readouterr().out
    )


def test_next_names_no_agent_when_none_is_configured(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _world(fake_gh, fake_git)

    assert main(["review", "7"]) == 0
    assert "with a fresh context\n" in capsys.readouterr().out


def test_the_loop_stops_at_the_configured_number_of_passes(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configured(tmp_path, "review: {passes: 3}\n")
    _world(fake_gh, fake_git)
    assert main(["review", "7"]) == 0
    assert "next: pass 1 of 3 at most:\n" in capsys.readouterr().out

    review = _reviewed([BUG], [], [])
    review.fix("F1", FIX, test="t::a")
    _world(fake_gh, fake_git, _comment(review))
    assert main(["review", "7"]) == 0
    assert "next: the user decides on the fixes not reviewed again, F1" in (
        capsys.readouterr().out
    )


def test_no_pass_past_the_configured_number_is_opened() -> None:
    review = _reviewed([BUG], [], [])
    review.max_passes = 3
    review.fix("F1", FIX, test="t::a")

    with pytest.raises(ReviewError, match="3 passes run already"):
        _opened(review, [])


# the reviewer records its answer


@pytest.fixture
def temporary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "tmp"
    folder.mkdir()
    monkeypatch.setenv("TMPDIR", str(folder))
    monkeypatch.setattr(tempfile, "tempdir", None)
    return folder


def _briefed(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    *more: str,
    assistant: tuple[str, ...] = (),
) -> tuple[str, Review]:
    _world(fake_gh, fake_git, _comment(_fixed_once()))
    native = tmp_path / "native.json"
    native.write_text(json.dumps(FOUND[:1]))
    assert main([*assistant, "review", "7", "brief", str(native), *AT, *more]) == 0
    posted = of_comment(fake_gh.body_files[-1])
    return capsys.readouterr().out, posted


def test_the_brief_ends_with_the_file_and_the_command_that_records_the_answer(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    temporary: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "argv", ["/opt/bin/pacenotes"])

    out, posted = _briefed(fake_gh, fake_git, capsys, tmp_path)

    assert posted.opened
    [file] = [Path(m) for m in re.findall(r"`(\S+\.json)`", out)]
    assert file.parent == temporary
    assert file.name.startswith(f"pacenotes-review-7-{posted.opened.id}-")
    assert out.rstrip().endswith(
        f"Write it to `{file}`, then run:\n"
        f"/opt/bin/pacenotes review 7 pass {file}\n"
        "When the command refuses it, it says each entry at fault: correct the file "
        "and run the\nsame command again, until it is recorded. Your last message is "
        "one line: the pass\nrecorded, or why it is not."
    )
    assert "the one thing you run that writes is the command that records" in out


def test_the_command_leaves_out_the_checkout_s_repository_the_brief_was_given(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    temporary: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "argv", ["/opt/my tools/pacenotes"])

    out, posted = _briefed(fake_gh, fake_git, capsys, tmp_path, "--repo", "o/r")

    assert posted.opened
    [file] = re.findall(r"`(\S+\.json)`", out)
    assert f"\n'/opt/my tools/pacenotes' review 7 pass {file}\n" in out


def test_the_cli_names_itself_as_it_was_started(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    script = (
        Path(review_command.__file__).resolve().parents[3] / "scripts" / "pacenotes"
    )

    monkeypatch.setattr(sys, "argv", [str(script)])
    assert review_command.program() == f"uv run -q --script {script}"
    monkeypatch.chdir(script.parent)
    monkeypatch.setattr(sys, "argv", ["./pacenotes"])
    assert review_command.program() == f"uv run -q --script {script}"
    monkeypatch.setattr(sys, "argv", [str(tmp_path / "bin" / "pacenotes")])
    assert review_command.program() == str(tmp_path / "bin" / "pacenotes")
    monkeypatch.setattr(sys, "argv", ["/x/site-packages/pacenotes/__main__.py"])
    assert review_command.program() == f"{sys.executable} -m pacenotes"


def test_an_answer_is_refused_with_every_entry_at_fault_then_recorded_corrected(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    temporary: Path,
) -> None:
    out, posted = _briefed(fake_gh, fake_git, capsys, tmp_path)
    assert posted.opened
    record = out.rstrip().splitlines()[-4]
    args = shlex.split(record)[shlex.split(record).index("review") :]
    file = Path(args[-1])
    wrong = {
        "brief": posted.opened.id,
        "findings": [{**BUG, "criticality": "high"}, "x"],
        "dismissed": {},
        "known": {},
        "reopened": {"F2": "Still there."},
    }
    file.write_text(json.dumps(wrong))
    _world(fake_gh, fake_git, _comment(posted))

    assert main(args) == 1

    err = capsys.readouterr().err
    assert (
        "findings[1].criticality: 'high', not one of critical, major, minor\n"
        "findings[2]: not an object\n"
        "N1 is left out\n"
        "reopened.F2: F2 reopened but not fixed since the last pass (fixed since: F1)\n"
        "nothing is recorded: correct the file and run the same command again"
    ) in err
    assert len(fake_gh.body_files) == 1

    file.write_text(json.dumps(_told(posted, {"dismissed": {"N1": "Ruled out."}})))
    assert main(args) == 0
    recorded = of_comment(fake_gh.body_files[-1])
    assert recorded.opened is None
    assert [done.number for done in recorded.passes] == [1, 2]
    assert recorded.passes[-1].head == posted.opened.head


@pytest.mark.parametrize(
    ("report", "error"),
    [
        ([1], r"findings\[1\]: not an object"),
        ([None], r"findings\[1\]: not an object"),
        ({"findings": 3}, "findings: missing, a list"),
        ({"findings": True}, "findings: missing, a list"),
        ({"findings": {"native": 1}}, "findings: missing, a list"),
    ],
)
def test_a_review_made_elsewhere_out_of_shape_is_refused_with_its_faults(
    report: Any, error: str
) -> None:
    review = _reviewed([BUG])

    with pytest.raises(ReviewError, match=error):
        review.record(HEAD, BASE, "now", report)


def test_a_fresh_reviewer_gets_a_file_of_its_own(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    temporary: Path,
) -> None:
    out, posted = _briefed(fake_gh, fake_git, capsys, tmp_path)
    _world(fake_gh, fake_git, _comment(posted))
    assert main(["review", "7", "brief"]) == 0
    again = capsys.readouterr().out

    files = [re.findall(r"`(\S+\.json)`", told)[0] for told in (out, again)]
    assert files[0] != files[1]
    assert all(Path(file).parent == temporary for file in files)


def test_a_finding_of_no_known_criticality_is_asked_only_for_that_and_its_title() -> (
    None
):
    with pytest.raises(ReviewError) as refused:
        parse_report([{"title": "t", "problem": "p", "criticality": "high"}])

    assert str(refused.value).splitlines()[:-1] == [
        "findings[1].criticality: 'high', not one of critical, major, minor"
    ]
    with pytest.raises(ReviewError) as refused:
        parse_report([{**BUG, "title": "", "consequence": ""}])
    assert str(refused.value).splitlines()[:-1] == [
        "findings[1].title: missing, every finding has one",
        "findings[1].consequence: missing, a major finding has one",
    ]


def test_the_reviewers_task_is_the_same_with_and_without_the_advisor(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    review = _fixed_once()
    review.passes[0].head = "e" * 40
    _world(fake_gh, fake_git, _comment(review))
    native = tmp_path / "native.json"
    native.write_text(json.dumps(FOUND[:2]))
    span = f"{review.passes[0].head}...{HEAD}"
    assert main(["review", "7", "brief", str(native), "--commit", span]) == 0
    with_it = capsys.readouterr().out

    _world(fake_gh, fake_git, _comment(of_comment(fake_gh.body_files[0])))
    home = Path(os.environ["HOME"], ".pacenotes")
    home.mkdir(parents=True)
    (home / "config.yaml").write_text("advisor: false\n")
    monkeypatch.setattr(config, "_loaded", {})
    assert main(["review", "7", "brief"]) == 0

    answered = r"pacenotes-review-7-\S+?\.json"
    without = capsys.readouterr().out
    assert re.sub(answered, "FILE", without) == re.sub(answered, "FILE", with_it)


def _decided(root: Path) -> None:
    (root / ".git").mkdir()
    folder = root / ".pacenotes" / "decisions"
    folder.mkdir(parents=True)
    (folder / "3-labels-by-name.md").write_text(
        '---\nissue: 3\ndate: 2026-01-02\npaths: ["src/labels"]\n---\n'
        "# A label is found by its name\n\n**Why**: a repository renames none.\n"
    )
    (folder / "4-old.md").write_text(
        '---\nissue: 4\ndate: 2026-01-01\npaths: ["src"]\n---\n# Old\n\n**Why**: w.\n'
    )
    (folder / "5-new.md").write_text(
        '---\nissue: 5\ndate: 2026-01-03\npaths: ["docs"]\nreplaces: 4-old\n---\n'
        "# New\n\n**Why**: w.\n"
    )


@pytest.mark.parametrize(
    ("changed", "named"),
    [
        ("src/labels/find.py\0README.md\0", ["3-labels-by-name.md"]),
        ("docs/cli.md\0", ["5-new.md"]),
        ("src/other.py\0", []),
    ],
)
def test_the_brief_names_the_decisions_in_force_on_the_files_changed(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    changed: str,
    named: list[str],
) -> None:
    _decided(tmp_path)
    fake_git.on("diff", "--name-only", "--no-renames", "-z", returns=changed)
    fake_git.on("show", fails="fatal: path does not exist")

    out, _ = _briefed(fake_gh, fake_git, capsys, tmp_path)

    shown = re.findall(r"`\.pacenotes/decisions/(\S+)`", out)
    assert shown == named
    said = "The decisions in force on the files the change touches"
    assert (said in out) is bool(named)
    if named == ["3-labels-by-name.md"]:
        assert (
            "  - `.pacenotes/decisions/3-labels-by-name.md` (#3): A label is found by "
            "its name. **Why**: a repository renames none." in out
        )
        assert "with no decision of the branch that replaces it, is a finding" in out


def test_the_brief_names_no_decision_once_they_are_turned_off(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    _decided(tmp_path)
    (tmp_path / ".pacenotes" / "config.yaml").write_text("decisions: false\n")
    changed = "src/labels/find.py\0docs/cli.md\0"
    fake_git.on("diff", "--name-only", "--no-renames", "-z", returns=changed)
    fake_git.on("show", fails="fatal: path does not exist")

    out, _ = _briefed(fake_gh, fake_git, capsys, tmp_path)

    assert "decision" not in out.lower()


def test_the_review_names_the_native_review_after_no_assistant() -> None:
    root = Path(__file__).parent.parent / "plugin" / "src" / "pacenotes"
    texts = [
        (root / "commands" / "review.py").read_text(),
        *(p.read_text() for p in (root / "locales").glob("*.json")),
    ]
    assert not [t for t in texts if "Claude" in t]


CODEX_LISTED = ("gpt-6.3-astra", "gpt-6.2-astra", "gpt-6.2-sol", "gpt-6-luna")


def test_the_native_review_runs_on_the_model_configured_by_an_agent_on_it(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configured(tmp_path, "review: {native: {model: haiku}}\n")
    _world(fake_gh, fake_git, size="size:S")

    assert main(["review", "7"]) == 0

    options = "--include-nits --include-pre-existing"
    assert (
        f'`code-review` skill, args "medium {options} {BASE}...{HEAD}", run by a '
        f"fresh agent with model haiku, which waits for its result and answers with "
        f"all its findings\n"
    ) in capsys.readouterr().out


@pytest.mark.parametrize(
    ("written", "model"),
    [
        ("review: {native: {model: {codex: sol}}}\n", ' -c review_model="gpt-6.2-sol"'),
        ("review: {native: {model: opus}}\n", ' -c review_model="gpt-6.3-astra"'),
        ("review: {native: {model: {claude: haiku}}}\n", ""),
        ("", ""),
    ],
)
def test_under_codex_the_native_review_is_codex_review_its_effort_and_model(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    written: str,
    model: str,
) -> None:
    monkeypatch.setattr(models, "catalog", lambda: CODEX_LISTED)
    if written:
        _configured(tmp_path, written)
    _world(fake_gh, fake_git, size="size:L")

    assert main(["--assistant", "codex", "review", "7"]) == 0

    out = capsys.readouterr().out
    command = f'codex review --base {BASE} -c model_reasoning_effort="high"{model}'
    assert f"1. the native review: `{command}`\n" in out
    assert "code-review" not in out


def test_under_codex_the_agent_of_the_pass_gets_its_equivalent(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(models, "catalog", lambda: CODEX_LISTED)
    _configured(tmp_path, "review: {analysis: {first: {model: opus, effort: low}}}\n")
    _world(fake_gh, fake_git)

    assert main(["--assistant", "codex", "review", "7"]) == 0
    assert "to an agent with model gpt-6.3-astra and effort low\n" in (
        capsys.readouterr().out
    )
    assert main(["review", "7"]) == 0
    assert "to an agent with model opus and effort low\n" in capsys.readouterr().out


def test_a_model_codex_cannot_be_found_is_said_with_the_session_s_running(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def unread() -> tuple[str, ...]:
        raise models.CatalogError("`codex debug models` failed: offline")

    monkeypatch.setattr(models, "catalog", unread)
    _configured(tmp_path, "review: {native: {model: sonnet}}\n")
    _world(fake_gh, fake_git)

    assert main(["--assistant", "codex", "review", "7"]) == 0
    assert (
        "` (no model: Codex's models cannot be read: `codex debug models` failed: "
        "offline, the session's runs)\n"
    ) in capsys.readouterr().out


def test_a_model_claude_code_does_not_run_stops_its_review_with_the_key_named(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configured(tmp_path, "review: {native: {model: gpt-6.3-astra}}\n")
    _world(fake_gh, fake_git)

    assert main(["review", "7"]) == 1
    assert (
        "review.native.model: 'gpt-6.3-astra' is no model Claude Code runs"
        in capsys.readouterr().err
    )


@pytest.mark.parametrize(
    ("assistant", "told"), [((), ""), (("--assistant", "codex"), " --assistant codex")]
)
def test_the_brief_runs_the_cli_for_the_assistant_it_was_given_for(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    temporary: Path,
    monkeypatch: pytest.MonkeyPatch,
    assistant: tuple[str, ...],
    told: str,
) -> None:
    monkeypatch.setattr(sys, "argv", ["/opt/bin/pacenotes"])

    out, _ = _briefed(fake_gh, fake_git, capsys, tmp_path, assistant=assistant)

    [file] = re.findall(r"`(\S+\.json)`", out)
    assert f"\n/opt/bin/pacenotes{told} review 7 pass {file}\n" in out
    assert f"`/opt/bin/pacenotes{told} show 7 --comments none`" in out


def test_a_model_claude_code_does_not_run_is_refused_before_the_review_writes(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    _configured(tmp_path, "review: {analysis: {next: {model: sol}}}\n")
    _world(fake_gh, fake_git, _comment(_fixed_once()))
    native = tmp_path / "native.json"
    native.write_text(json.dumps(FOUND[:1]))

    assert main(["review", "7", "brief", str(native), *AT]) == 1

    assert fake_gh.body_files == []
    assert "review.analysis.next.model: 'sol' is no model" in capsys.readouterr().err
