"""A branch's review kept in one issue comment: its passes, its findings, how each
is settled, what comes next, and the merge it holds."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from pacenotes import review_comment
from pacenotes.cli import main
from pacenotes.review import (
    AGAIN,
    CAP,
    CLEAN,
    MAX_PASSES,
    NATIVE,
    SETTLE,
    Review,
    ReviewError,
    loads,
    parse_report,
)
from pacenotes.review_comment import MARKER, of_comment, render, without_state
from pacenotes.templates import KINDS, language_of, languages, locale
from pacenotes.templates import render as template

from .conftest import FakeGh, FakeGit

HEAD = "a" * 40
BASE = "b" * 40
FIX = "c" * 40
NEXT = "d" * 40
REPO = "https://github.com/o/r"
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


def _reviewed(*reports: Any) -> Review:
    review = Review()
    for report in reports:
        review.record(HEAD, BASE, "2026-12-10 10:00", report)
    return review


# the report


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
        ([{**BUG, "severity": "major"}], "severity 'major'"),
        ([{**BUG, "criticality": ""}], "finding 1: criticality ''"),
        ([NIT, {**BUG, "criticality": "high"}], "finding 2: criticality 'high'"),
        ([{**NIT, "severity": "important"}], "major at least, not minor"),
        ([{"criticality": "minor"}], "has no title, no problem"),
        (
            [{**BUG, "scenario": " ", "consequence": None}],
            r"finding 1 \(major\) has no scenario, no consequence",
        ),
        (["x"], "not an object"),
        ({"reopened": ["F1"]}, "maps a finding"),
    ],
)
def test_a_report_out_of_shape_is_refused(report: Any, error: str) -> None:
    with pytest.raises(ReviewError, match=error):
        parse_report(report)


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


def test_a_fix_that_does_not_hold_opens_its_finding_again() -> None:
    review = _reviewed([BUG])
    review.fix("F1", FIX, test="t::a")
    review.record(HEAD, BASE, "now", {"reopened": {"F1": "Empty list."}})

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
        review.record(HEAD, BASE, "now", {"reopened": {"F1": "No."}})


def test_a_pass_waits_for_every_finding_to_be_settled() -> None:
    review = _reviewed([BUG])

    with pytest.raises(ReviewError, match="settle F1"):
        review.record(HEAD, BASE, "now", [])


def test_the_loop_stops_after_its_last_pass() -> None:
    review = Review()
    for number in range(MAX_PASSES):
        review.record(HEAD, BASE, "now", [BUG])
        review.fix(review.findings[-1].id, str(number) * 40, test="t::a")

    assert review.next_step() == CAP
    assert "not reviewed again" in review.blocking()
    with pytest.raises(ReviewError, match="the user decides"):
        review.record(HEAD, BASE, "now", [])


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
        review.record(HEAD, BASE, "now", {"reopened": {"F1": "Still."}})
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
    body = render(review, REPO)

    assert body.startswith(f"{MARKER}\n## 🔍 Review\n")
    assert of_comment(body).to_json() == review.to_json()
    assert of_comment(body.replace("\n", "\r\n")).to_json() == review.to_json()
    assert '"passes":' in body
    assert '"passes":' not in without_state(body)


@pytest.mark.parametrize(
    ("criticality", "heading"),
    [
        ("critical", "#### 🔴 F1 · Critical · Off by one"),
        ("major", "#### 🟠 F1 · Major · Off by one"),
        ("minor", "#### 🟡 F1 · Minor · Off by one"),
    ],
)
def test_an_open_finding_shows_its_criticality(criticality: str, heading: str) -> None:
    body = render(_reviewed([{**BUG, "criticality": criticality}]), REPO)

    assert f"\n{heading}\n" in body


def test_a_finding_tells_its_parts_apart_and_its_whole_title() -> None:
    title = "`setup --repo` " + "writes into another repository " * 5 + "<b>"
    body = render(_reviewed([{**OLD, "title": title}]), REPO)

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
    body = render(_reviewed([{**BUG, "title": title}]), REPO)

    assert f"· Major · {shown}\n" in body


def test_a_fixed_finding_gets_a_check_and_the_link_to_its_commit() -> None:
    review = _reviewed([{**BUG, "title": "`a<b` is off"}, WORSE, OLD])
    review.fix("F1", FIX, "fix: count the last", "tests/t.py::test_a")
    review.fix_same("F2", "F1")
    review.fix("F3", NEXT, test="t::b")
    body = render(review, REPO)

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
    body = render(review, REPO)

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
    body = render(review, REPO)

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

    first, second = _panels(render(review, REPO))
    assert (first[:10], second[:15]) == ("<details>\n", "<details open>\n")

    review.settle(["F2"], "skipped")
    assert "<details open>" not in render(review, REPO)


def test_the_box_at_the_top_says_where_the_review_stands() -> None:
    def box(review: Review) -> list[str]:
        return [x for x in render(review, REPO).splitlines() if x.startswith(">")]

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
    body = render(review, REPO)
    first, second, third = _panels(body)

    assert body.count("<details") == 3
    found = "· 🔴 1 · 🟠 1 · 🟡 0\n→ ✅ 2 · ⚪ 0\n</summary>"
    assert f"<b>Pass 1</b> · Claude Code's review\n{found}" in first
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


def test_a_reopened_finding_says_which_pass_reopened_it() -> None:
    review = _reviewed([BUG])
    review.fix("F1", FIX, test="t::a")
    report = {"reopened": {"F1": "Lost on a worktree."}, "findings": []}
    review.record("e" * 40, BASE, "later", report)

    part = _finding(render(review, REPO), "F1")
    assert "- ↩️ **Pass 2**: Lost on a worktree.\n" in part


@pytest.mark.parametrize("lang", languages())
def test_the_comment_is_in_the_language_of_the_issue(lang: str) -> None:
    for kind in KINDS:
        assert language_of(template(kind, lang)) == lang
    words = locale(lang)["review"]
    review = _reviewed([BUG, NIT])
    review.settle(["F2"], "skipped")
    body = render(review, REPO, lang)

    assert f"## 🔍 {words['title']}\n" in body
    assert f"F1 · {words['major']} · Off by one" in body
    assert f"- **{words['consequence']}**: Two.\n" in body
    assert f"- ⚪ {words['skipped']}\n" in body


def test_the_language_is_known_after_an_edit_in_the_browser() -> None:
    assert language_of(template("feature", "fr").replace("\n", "\r\n")) == "fr"


def test_a_comment_in_a_language_without_words_borrows_them() -> None:
    assert "- **Problème**:" in render(_reviewed([BUG]), REPO, "fr-CA")
    assert "- **Problem**:" in render(_reviewed([BUG]), REPO, "sv")


def test_an_issue_on_no_template_gets_a_comment_in_english() -> None:
    assert language_of("It crashes.") == "en"


def test_the_layout_is_read_from_its_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = tmp_path / "layout.md"
    text = review_comment.LAYOUT.read_text(encoding="utf-8")
    monkeypatch.setattr(review_comment, "LAYOUT", layout)

    layout.write_text(
        text.replace("major 🟠", "major 🚨").replace("## 🔍 $t_title", "# $$ $t_title")
    )
    body = render(_reviewed([BUG]), REPO)
    assert "\n# $ Review\n" in body
    assert "### 🚨 F1 · Major" in body

    layout.write_text(text.replace("$t_title", "$nope"))
    with pytest.raises(ReviewError, match=r"layout.md: no value \$nope in 'comment'"):
        render(_reviewed([BUG]), REPO)
    layout.write_text(text.replace("%% pass\n", "%% other\n"))
    with pytest.raises(ReviewError, match=r"layout.md has no block 'pass'"):
        render(_reviewed([BUG]), REPO)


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
    assert of_comment(render(review, REPO)).to_json() == review.to_json()


def test_a_comment_without_its_state_is_refused() -> None:
    with pytest.raises(ReviewError, match="lost its state"):
        of_comment(f"{MARKER}\n## 🔍 Review\n")


# the command


def _comment(review: Review, mine: bool = True) -> dict[str, Any]:
    return {
        "body": render(review, REPO),
        "url": "https://github.com/o/r/issues/7#issuecomment-42",
        "viewerDidAuthor": mine,
    }


def _world(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    *comments: Any,
    size: str = "size:M",
    body: str = "",
) -> None:
    fake_gh.on(
        "issue",
        "view",
        returns={
            "labels": [{"name": size}],
            "comments": list(comments),
            "url": f"{REPO}/issues/7",
            "body": body or template("bug", "fr"),
        },
    )
    fake_gh.on("issue", "comment", returns="https://github.com/o/r/issues/7#c-1\n")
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
    assert f'args "{level} {BASE}...{HEAD}"' in out
    assert "the findings it reports, in Français (fr), as JSON" in out
    assert ["fetch", "--quiet", "origin", "develop"] in fake_git.calls


def test_a_review_of_an_issue_that_says_no_language_names_none(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _world(fake_gh, fake_git, body="Ça plante.")

    assert main(["review", "7"]) == 0
    assert "it reports, in the language the issue is in, as" in capsys.readouterr().out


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
    assert "review comment https://github.com/o/r/issues/7#c-1" in out
    assert "next: F1 (major): fix F1 --test TEST" in out
    assert "\nlanguage: Français (fr)\n" in out


def test_a_pass_refuses_a_checkout_with_changes(
    fake_gh: FakeGh, fake_git: FakeGit, tmp_path: Path
) -> None:
    _world(fake_gh, fake_git)
    fake_git.on("status", returns=" M src/a.py\n")
    report = tmp_path / "native.json"
    report.write_text("[]")

    assert main(["review", "7", "pass", str(report)]) == 1
    assert fake_gh.body_files == []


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
    assert "brief` is the task of a reviewer" in capsys.readouterr().out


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


def test_the_brief_lists_the_fixes_to_check_and_the_answer_expected(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    review = _reviewed([BUG])
    review.fix("F1", FIX, test="t::a")
    _world(fake_gh, fake_git, _comment(review))

    assert main(["review", "7", "brief"]) == 0

    out = capsys.readouterr().out
    assert "the branch `trips` of issue #7" in out
    assert f"`git diff {BASE}...{HEAD}`" in out
    assert (
        "- F1 major `src/a.py:3`: Off by one. The last is skipped. Three. Two. "
        "Fixed in ccccccc, test `t::a`." in out
    )
    assert '{"reopened": {}, "findings": []}' in out
    assert "Each finding says, in Français (fr):" in out
    assert "its texts in Français (fr)" in out
    assert fake_gh.body_files == []


def test_the_brief_waits_for_the_native_review(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _world(fake_gh, fake_git)

    assert main(["review", "7", "brief"]) == 1
    assert "the native review comes first" in capsys.readouterr().err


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


def test_the_repository_given_before_the_action_is_kept(
    fake_gh: FakeGh, fake_git: FakeGit
) -> None:
    _world(fake_gh, fake_git, _comment(_reviewed([BUG])))

    assert (
        main(["review", "7", "--repo", "x/y", "dismiss", "F1", "--reason", "No"]) == 0
    )

    assert fake_gh.calls[0][-2:] == ["--repo", "x/y"]
    assert any(call[1] == "repos/x/y/issues/comments/42" for call in fake_gh.calls)


# what it holds


def test_merge_waits_for_a_clean_review(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    from .test_flow import ACCEPTED, _merge_world

    _merge_world(fake_gh, fake_git)
    review = _reviewed([BUG])
    fake_gh.on(
        "issue", "view", returns={"body": ACCEPTED, "comments": [_comment(review)]}
    )

    assert main(["merge", "7"]) == 1
    assert "#7 is not reviewed clean: F1 open" in capsys.readouterr().err
    assert not any(call[:2] == ["pr", "merge"] for call in fake_gh.calls)

    fake_gh.on("pr", "merge", fails="stop here")
    assert main(["merge", "7", "--force", "--repo", "o/r"]) == 1
    assert any(call[:2] == ["pr", "merge"] for call in fake_gh.calls)


def test_merge_says_how_the_review_ended(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    from .test_flow import ACCEPTED, _merge_world

    _merge_world(fake_gh, fake_git)
    fake_gh.on(
        "issue",
        "view",
        returns={"body": ACCEPTED, "comments": [_comment(_reviewed([]))]},
    )
    fake_gh.on("pr", "merge", fails="stop here")

    assert main(["merge", "7", "--repo", "o/r"]) == 1
    assert "#7 review: Clean at `aaaaaaa` after 1 pass" in capsys.readouterr().out


def test_show_prints_the_review_comment_without_its_state(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    from .test_flow import _issue

    fake_gh.on(
        "issue",
        "view",
        returns=_issue(comments=[{**_comment(_reviewed([BUG])), "author": {}}]),
    )

    assert main(["show", "7"]) == 0

    out = capsys.readouterr().out
    assert "## 🔍 Review" in out
    assert "review-state" not in out
    assert MARKER not in out
