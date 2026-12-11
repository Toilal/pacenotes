"""Acceptance criteria: the one format pacenotes writes and reads, the `ac` command,
and the gates that wait for them."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pacenotes.acceptance import (
    DEFERRED,
    PENDING,
    VERIFIED,
    AcceptanceError,
    Criterion,
    blocking,
    mark,
    normalize,
    of_issue,
    read,
    render,
    summary,
)
from pacenotes.cli import main
from pacenotes.sections import fill
from pacenotes.templates import render as render_template
from pacenotes.templates import split_frontmatter

from .conftest import FakeGh, FakeGit

FEATURE = split_frontmatter(render_template("feature"))[1]
CRITERIA = """\
- [x] <!-- pacenotes:ac AC-1 --> **AC-1** When the inbox is empty, then it says so.
  proof: tests/test_inbox.py::test_empty
- [ ] <!-- pacenotes:ac AC-2 deferred --> **AC-2** When it runs a day, then no error.
  after deployment: prod, a day after, the error rate under 1%
- [ ] <!-- pacenotes:ac AC-3 --> **AC-3** When offline, then it retries."""


def _body(criteria: str = CRITERIA) -> str:
    return fill(FEATURE, {"acceptance": criteria})


# the format


def test_criteria_read_with_their_status_and_note() -> None:
    criteria, malformed = read(CRITERIA)

    assert malformed == []
    assert [(c.id, c.status, c.note) for c in criteria] == [
        ("AC-1", VERIFIED, "tests/test_inbox.py::test_empty"),
        ("AC-2", DEFERRED, "prod, a day after, the error rate under 1%"),
        ("AC-3", PENDING, ""),
    ]
    assert criteria[0].text == "When the inbox is empty, then it says so."


def test_the_format_writes_back_what_it_reads() -> None:
    assert render(read(CRITERIA)[0]) == CRITERIA
    assert normalize(CRITERIA, []) == CRITERIA


@pytest.mark.parametrize(
    "line",
    [
        "AC-4 When written by hand, then it is not read.",
        "Some prose about the criteria.",
        "- [ ] <!-- pacenotes:ac AC-4 --> **AC-5** ids that disagree",
        "- [ ] <!-- pacenotes:ac AC-1 --> **AC-1** an id twice",
        "  proof: a note under a criterion that is not verified",
    ],
)
def test_a_line_out_of_format_is_reported_not_read(line: str) -> None:
    pending = "- [ ] <!-- pacenotes:ac AC-1 --> **AC-1** When x, then y."
    criteria, malformed = read(f"{pending}\n{line}")

    assert [c.id for c in criteria] == ["AC-1"]
    assert malformed == [line]


def test_criteria_written_one_a_line_are_numbered_in_format() -> None:
    written = "\n".join(
        [
            "- When the inbox is empty, then it says so.",
            "",
            "2. [ ] When offline, then it retries.",
            "**AC-7**: When given its id, then it keeps it.",
            "When nothing marks it, then it is a criterion too.",
        ]
    )

    criteria, malformed = read(normalize(written, []))

    assert malformed == []
    assert [(c.id, c.text) for c in criteria] == [
        ("AC-8", "When the inbox is empty, then it says so."),
        ("AC-9", "When offline, then it retries."),
        ("AC-7", "When given its id, then it keeps it."),
        ("AC-10", "When nothing marks it, then it is a criterion too."),
    ]


def _rewritten(*lines: str) -> list[tuple[str, str, str]]:
    """The fixture's criteria rewritten as these lines: id, status and note of each."""
    criteria, malformed = read(normalize("\n".join(lines), read(CRITERIA)[0]))
    assert malformed == []
    return [(c.id, c.status, c.note) for c in criteria]


def test_a_criterion_rewritten_unchanged_keeps_its_id_status_and_note() -> None:
    previous = read(CRITERIA)[0]

    assert _rewritten(*(c.text for c in previous)) == [
        (c.id, c.status, c.note) for c in previous
    ]


def test_a_criterion_new_or_reworded_takes_the_next_number() -> None:
    empty, _, pending = (c.text for c in read(CRITERIA)[0])

    assert _rewritten("When new, then pending.", pending, f"{empty} Reworded.") == [
        ("AC-4", PENDING, ""),
        ("AC-3", PENDING, ""),
        ("AC-5", PENDING, ""),
    ]


def test_an_id_given_is_kept_and_the_criterion_that_had_it_renumbered() -> None:
    empty = read(CRITERIA)[0][0]

    assert _rewritten(empty.text, "AC-1 When new, then first.") == [
        ("AC-4", VERIFIED, empty.note),
        ("AC-1", PENDING, ""),
    ]


def test_an_unchanged_criterion_given_another_id_keeps_its_status() -> None:
    empty = read(CRITERIA)[0][0]

    assert _rewritten(f"AC-9 {empty.text}") == [("AC-9", VERIFIED, empty.note)]


def test_the_same_words_twice_take_the_criterion_over_once() -> None:
    empty = read(CRITERIA)[0][0]

    assert _rewritten(empty.text, empty.text) == [
        ("AC-1", VERIFIED, empty.note),
        ("AC-4", PENDING, ""),
    ]
    assert _rewritten(empty.text, f"AC-1 {empty.text}") == [
        ("AC-4", PENDING, ""),
        ("AC-1", VERIFIED, empty.note),
    ]


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        (["X", "AC-1 Z"], [("AC-2", "p"), ("AC-1", "")]),
        (["AC-9 X"], [("AC-9", "p")]),
        (["X"], [("AC-2", "p")]),
        (["X", "X"], [("AC-1", ""), ("AC-2", "p")]),
        (["X", "AC-2 X"], [("AC-1", ""), ("AC-2", "p")]),
        (["X", "X", "AC-1 Z"], [("AC-3", ""), ("AC-2", "p"), ("AC-1", "")]),
    ],
)
def test_of_two_criteria_with_the_same_words_the_free_then_settled_one_is_kept(
    lines: list[str], expected: list[tuple[str, str]]
) -> None:
    previous = [Criterion("AC-1", "X"), Criterion("AC-2", "X", VERIFIED, "p")]

    criteria, _ = read(normalize("\n".join(lines), previous))

    assert [(c.id, c.note) for c in criteria] == expected


def test_criteria_numbered_twice_are_refused() -> None:
    with pytest.raises(AcceptanceError, match="numbered twice: AC-2"):
        normalize("AC-2 When a.\nAC-2: When b.", [])


def test_mark_needs_a_known_criterion_and_a_note() -> None:
    criteria = read(CRITERIA)[0]

    with pytest.raises(AcceptanceError, match=r"no criterion AC-9.*AC-1, AC-2, AC-3"):
        mark(criteria, ["AC-9"], VERIFIED, "x")
    with pytest.raises(AcceptanceError, match="give its proof"):
        mark(criteria, ["AC-3"], VERIFIED)
    reset = mark(criteria, ["AC-1"], PENDING)
    assert (reset[0].status, reset[0].note) == (PENDING, "")


def test_blocking_says_why_the_criteria_hold_the_merge() -> None:
    criteria = read(CRITERIA)[0]

    assert blocking(False, [], []) == "no acceptance section"
    assert blocking(True, [], []) == "no acceptance criteria"
    assert blocking(True, criteria, ["x"]) == "1 line(s) out of pacenotes' format"
    assert blocking(True, criteria, []) == "AC-3 pending"
    assert blocking(True, mark(criteria, ["AC-3"], VERIFIED, "t"), []) == ""
    assert summary(criteria) == (
        "acceptance 1/3 verified, 1 after deployment, pending: AC-3"
    )


def test_an_issue_without_its_acceptance_section_has_none() -> None:
    assert of_issue("Plain text.") == (False, [], [])


# the ac command


def _view(fake_gh: FakeGh, body: str) -> None:
    fake_gh.on("issue", "view", returns={"body": body})
    fake_gh.on("issue", "edit")


def test_ac_lists_the_criteria_and_where_each_stands(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _view(fake_gh, _body())

    assert main(["ac", "7"]) == 0

    out = capsys.readouterr().out.splitlines()
    assert out[0] == "#7 acceptance 1/3 verified, 1 after deployment, pending: AC-3"
    assert out[1] == "language: English (en)"
    assert out[2].split()[:2] == ["AC-1", "verified"]
    assert out[3] == "    tests/test_inbox.py::test_empty"
    assert out[-1].split()[:2] == ["AC-3", "pending"]
    assert not fake_gh.body_files


def test_ac_json_gives_the_criteria_and_what_blocks(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _view(fake_gh, _body(CRITERIA + "\nWritten by hand."))

    assert main(["ac", "7", "--json"]) == 0

    found = json.loads(capsys.readouterr().out)
    assert [c["status"] for c in found["criteria"]] == [VERIFIED, DEFERRED, PENDING]
    assert found["malformed"] == ["Written by hand."]
    assert found["blocking"] == "1 line(s) out of pacenotes' format"


def test_ac_marks_criteria_verified_with_their_proof(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _view(fake_gh, _body())

    assert main(["ac", "7", "AC-3", "--proof", "tests/test_net.py::test_retry"]) == 0

    criteria = of_issue(fake_gh.body_files[0])[1]
    assert criteria[2] == Criterion(
        "AC-3",
        "When offline, then it retries.",
        VERIFIED,
        "tests/test_net.py::test_retry",
    )
    assert "acceptance 2/3 verified, 1 after deployment\n" in capsys.readouterr().out


def test_ac_defers_and_resets(fake_gh: FakeGh) -> None:
    _view(fake_gh, _body())

    assert main(["ac", "7", "AC-3", "--defer", "staging, after the deploy"]) == 0
    assert of_issue(fake_gh.body_files[-1])[1][2].status == DEFERRED

    assert main(["ac", "7", "AC-1", "--reset"]) == 0
    assert of_issue(fake_gh.body_files[-1])[1][0].status == PENDING


@pytest.mark.parametrize(
    ("argv", "error"),
    [
        (["ac", "7", "AC-1"], "--proof TEXT, --defer HOW or --reset"),
        (["ac", "7", "AC-1", "--proof", "t", "--reset"], "--proof TEXT"),
        (["ac", "7", "--proof", "t"], "name the criteria"),
    ],
)
def test_ac_wants_criteria_and_one_way_they_stand(
    argv: list[str], error: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(argv) == 1
    assert error in capsys.readouterr().err


def test_ac_points_out_lines_out_of_format(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _view(fake_gh, _body("AC-1 When written by hand, then it is not read."))

    assert main(["ac", "7"]) == 0

    out = capsys.readouterr().out
    assert "out of format: AC-1 When written by hand" in out
    assert "pacenotes ac 7 --format" in out


def test_ac_format_puts_criteria_written_by_hand_in_format(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    by_hand = "AC-1 When written by hand, then it is read.\n- When b, then c."
    _view(fake_gh, _body(by_hand))

    assert main(["ac", "7", "--format"]) == 0

    _, criteria, malformed = of_issue(fake_gh.body_files[0])
    assert malformed == []
    assert [c.id for c in criteria] == ["AC-1", "AC-2"]
    assert capsys.readouterr().out.startswith("#7 acceptance 0/2 verified")


def test_ac_format_leaves_a_section_already_in_format(fake_gh: FakeGh) -> None:
    _view(fake_gh, _body())

    assert main(["ac", "7", "--format"]) == 0

    assert not fake_gh.body_files


def test_ac_on_an_issue_on_no_template_says_so(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _view(fake_gh, "Plain text.")

    assert main(["ac", "7"]) == 1
    assert "pacenotes adopt 7 --lang LANG --apply" in capsys.readouterr().err


def test_new_writes_its_criteria_in_format(fake_gh: FakeGh, tmp_path: Path) -> None:
    fake_gh.on("issue", "create", returns="https://github.com/o/r/issues/12\n")
    criteria = tmp_path / "ac.md"
    criteria.write_text("When a, then b.\nWhen c, then d.\n")

    assert (
        main(["new", "feature", "--title", "T", "--fill", f"acceptance={criteria}"])
        == 0
    )

    found = of_issue(fake_gh.body_files[0])[1]
    assert [(c.id, c.text) for c in found] == [
        ("AC-1", "When a, then b."),
        ("AC-2", "When c, then d."),
    ]


# the merge gate


def _merge(fake_gh: FakeGh, fake_git: FakeGit, issue_body: str) -> None:
    fake_git.on("branch", "--show-current", returns="trips\n")
    fake_gh.on(
        "pr",
        "view",
        returns={
            "number": 9,
            "url": "u",
            "state": "OPEN",
            "isDraft": False,
            "baseRefName": "develop",
            "headRefName": "trips",
            "body": "Closes #7",
        },
    )
    fake_gh.on("issue", "view", returns={"body": issue_body, "state": "OPEN"})


@pytest.mark.parametrize(
    ("criteria", "why"),
    [
        (CRITERIA, "AC-3 pending"),
        ("", "no acceptance criteria"),
        ("AC-1 When by hand, then held.", "1 line(s) out of pacenotes' format"),
    ],
)
def test_merge_waits_for_the_acceptance_criteria(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    criteria: str,
    why: str,
) -> None:
    _merge(fake_gh, fake_git, _body(criteria))

    assert main(["merge", "7", "--repo", "o/r"]) == 1

    err = capsys.readouterr().err
    assert f"#7 is not accepted: {why}" in err
    assert "pacenotes ac 7" in err
    assert not any(call[:2] == ["pr", "merge"] for call in fake_gh.calls)


def test_merge_force_goes_past_the_criteria_and_says_so(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    _merge(fake_gh, fake_git, _body())
    fake_gh.on(
        "api", returns={"allow_squash_merge": True, "delete_branch_on_merge": True}
    )
    original = fake_gh.run

    def run(args: Any, repo: Any = None) -> str:
        if list(args[:2]) == ["pr", "merge"]:
            fake_gh.on("pr", "view", returns={"state": "MERGED"})
        return original(args, repo)

    import pacenotes.gh

    monkeypatch.setattr(pacenotes.gh, "run", run)
    fake_gh.on("pr", "merge")
    fake_git.on("fetch")
    fake_git.on("log", returns="")
    fake_git.on("worktree", "list", returns="worktree /repo\n")

    assert main(["merge", "7", "--repo", "o/r", "--force"]) == 0

    out = capsys.readouterr().out
    assert (
        "#7 acceptance 1/3 verified, 1 after deployment, pending: AC-3 (forced)" in out
    )
    assert "PR #9 merged (squash)" in out
