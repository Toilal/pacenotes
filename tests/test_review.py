"""A branch's review kept in one issue comment: its passes, its findings, how each
is settled, what comes next, and the merge it holds."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pacenotes.cli import main
from pacenotes.review import (
    AGAIN,
    CAP,
    CLEAN,
    MARKER,
    MAX_PASSES,
    NATIVE,
    SETTLE,
    Review,
    ReviewError,
    loads,
    of_comment,
    parse_report,
    render,
)

from .conftest import FakeGh, FakeGit

HEAD = "a" * 40
BASE = "b" * 40
FIX = "c" * 40
BUG = {"severity": "important", "file": "src/a.py", "line": 3, "title": "Off by one"}
OLD = {"severity": "pre_existing", "file": "src/b.py", "title": "Leak"}
NIT = {"severity": "nit", "title": "Name"}


def _reviewed(*reports: Any) -> Review:
    review = Review()
    for report in reports:
        review.record(HEAD, BASE, "2026-12-10 10:00", report)
    return review


# the report


def test_a_report_takes_the_native_reviews_own_fields() -> None:
    findings, reopened = parse_report(
        [
            {
                "file": "src/a.py",
                "line": 3,
                "short_summary": "Off by one",
                "summary": "The last item is skipped.",
                "failure_scenario": "Three items, two shown.",
            }
        ]
    )

    assert findings == [
        {
            "severity": "important",
            "title": "Off by one",
            "file": "src/a.py",
            "line": 3,
            "detail": "The last item is skipped. Three items, two shown.",
        }
    ]
    assert reopened == {}


def test_a_report_names_the_fixes_that_do_not_hold() -> None:
    findings, reopened = parse_report({"findings": [], "reopened": {"F1": "Still."}})

    assert (findings, reopened) == ([], {"F1": "Still."})


@pytest.mark.parametrize(
    ("report", "error"),
    [
        ("text", "a JSON list"),
        ([{"severity": "major", "title": "x"}], "severity 'major'"),
        ([{"severity": "nit"}], "no title"),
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
    review.settle(["F1"], "fixed", commit=FIX, test="t::a")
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
    review.settle(["F1"], "fixed", commit=FIX, test="t::a")
    review.settle(["F2"], "fixed", commit=FIX)

    assert review.next_step() == AGAIN
    assert [f.id for f in review.to_verify()] == ["F1", "F2"]


@pytest.mark.parametrize("nit", ["skipped", "fixed"])
def test_no_important_fix_ends_the_loop(nit: str) -> None:
    review = _reviewed([BUG, NIT])
    review.settle(["F1"], "dismissed", note="Ruled out by tests/t.py")
    review.settle(["F2"], nit, commit=FIX if nit == "fixed" else "")

    assert review.next_step() == CLEAN
    assert review.blocking() == ""


def test_a_fix_that_does_not_hold_opens_its_finding_again() -> None:
    review = _reviewed([BUG])
    review.settle(["F1"], "fixed", commit=FIX, test="t::a")
    review.record(HEAD, BASE, "now", {"reopened": {"F1": "Empty list."}})

    finding = review.findings[0]
    assert (finding.status, finding.commit) == ("open", "")
    assert finding.note == "reopened by pass 2: Empty list."
    assert review.passes[1].reported == ["F1"]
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
    for _ in range(MAX_PASSES):
        review.record(HEAD, BASE, "now", [BUG])
        review.settle([review.findings[-1].id], "fixed", commit=FIX, test="t::a")

    assert review.next_step() == CAP
    assert "not reviewed again" in review.blocking()
    with pytest.raises(ReviewError, match="the user decides"):
        review.record(HEAD, BASE, "now", [])


def test_how_a_finding_is_settled_depends_on_its_severity() -> None:
    review = _reviewed([BUG, OLD, NIT])

    with pytest.raises(ReviewError, match="F1 is important: fix it"):
        review.settle(["F1"], "filed", note="#8")
    with pytest.raises(ReviewError, match="only a nit is skipped"):
        review.settle(["F2"], "skipped")
    with pytest.raises(ReviewError, match="name the test"):
        review.settle(["F1"], "fixed", commit=FIX)
    with pytest.raises(ReviewError, match=r"no finding F9 \(known: F1, F2, F3\)"):
        review.settle(["F9"], "dismissed", note="x")
    review.settle(["F2"], "filed", note="#8")
    review.settle(["f3"], "skipped")

    assert [f.outcome for f in review.findings[1:]] == ["filed as #8", "skipped"]


# the comment


def test_the_comment_carries_its_state_and_reads_back() -> None:
    review = _reviewed([{**BUG, "detail": "a --> b"}, NIT])
    review.settle(["F1"], "fixed", commit=FIX, test="tests/t.py::test_a")
    body = render(review)

    assert body.startswith(f"{MARKER}\n## Review\n")
    assert "| 1 | `aaaaaaa` | `bbbbbbb` | native /code-review | 1 | 0 | 1 |" in body
    assert "- [x] **F1** · important · `src/a.py:3` · Off by one" in body
    assert "  → fixed in ccccccc, test tests/t.py::test_a" in body
    assert "- [ ] **F2** · nit · Name" in body
    state = body.split("<!-- pacenotes:review-state ", 1)[1]
    assert state.count("-->") == 1
    assert of_comment(body).to_json() == review.to_json()


def test_a_comment_without_its_state_is_refused() -> None:
    with pytest.raises(ReviewError, match="lost its state"):
        of_comment(f"{MARKER}\n## Review\n")


# the command


def _comment(review: Review, mine: bool = True) -> dict[str, Any]:
    return {
        "body": render(review),
        "url": "https://github.com/o/r/issues/7#issuecomment-42",
        "viewerDidAuthor": mine,
    }


def _world(
    fake_gh: FakeGh, fake_git: FakeGit, *comments: Any, size: str = "size:M"
) -> None:
    fake_gh.on(
        "issue",
        "view",
        returns={"labels": [{"name": size}], "comments": list(comments)},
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
    assert ["fetch", "--quiet", "origin", "develop"] in fake_git.calls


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
    assert "next: F1 (important): fix F1 --test TEST" in out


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
    assert "brief` is the task of a reviewer" in capsys.readouterr().out


def test_someone_elses_review_comment_is_left_alone(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _world(fake_gh, fake_git, _comment(_reviewed([BUG]), mine=False))

    assert main(["review", "7"]) == 0
    assert "Not reviewed yet." in capsys.readouterr().out


def test_the_brief_lists_the_fixes_to_check_and_the_answer_expected(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    review = _reviewed([BUG])
    review.settle(["F1"], "fixed", commit=FIX, test="t::a")
    _world(fake_gh, fake_git, _comment(review))

    assert main(["review", "7", "brief"]) == 0

    out = capsys.readouterr().out
    assert "the branch `trips` of issue #7" in out
    assert f"`git diff {BASE}...{HEAD}`" in out
    assert (
        "- F1 important `src/a.py:3`: Off by one; fixed in ccccccc, test `t::a`" in out
    )
    assert '{"reopened": {}, "findings": []}' in out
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
    assert "## Review" in out
    assert "review-state" not in out
    assert MARKER not in out
