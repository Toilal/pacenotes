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
    changed,
    fingerprint,
    mark,
    normalize,
    of_issue,
    read,
    render,
    seal_of,
    sealing,
    summary,
    with_seal,
)
from pacenotes.cli import main
from pacenotes.commands.merge import _accepted
from pacenotes.issues import Issue
from pacenotes.sections import fill, tick
from pacenotes.templates import render as render_template
from pacenotes.templates import split_meta

from .conftest import FakeGh, FakeGit, behind, clean_review, issue

FEATURE = split_meta(render_template("feature"))[1]
HEAD = "c" * 40
INBOX = f"https://github.com/o/r/blob/{'a' * 40}/tests/test_inbox.py#L12"
CRITERIA = f"""\
- [x] <!-- pacenotes:ac AC-1 --> **AC-1** When the inbox is empty, then it says so.
  🧪 [`test_empty`]({INBOX})
- [ ] <!-- pacenotes:ac AC-2 deferred --> **AC-2** When it runs a day, then no error.
  🚀 prod, a day after, the error rate under 1%
- [ ] <!-- pacenotes:ac AC-3 --> **AC-3** When offline, then it retries."""
LABELLED = """\
- [x] <!-- pacenotes:ac AC-1 --> **AC-1** When the inbox is empty, then it says so.
  proof: tests/test_inbox.py::test_empty
- [ ] <!-- pacenotes:ac AC-2 deferred --> **AC-2** When it runs a day, then no error.
  after deployment: prod, a day after, the error rate under 1%
- [ ] <!-- pacenotes:ac AC-3 --> **AC-3** When offline, then it retries."""


def _body(criteria: str = CRITERIA) -> str:
    return fill(FEATURE, {"acceptance": criteria})


# the format


@pytest.mark.parametrize("content", [CRITERIA, LABELLED])
def test_criteria_read_with_their_status_and_note(content: str) -> None:
    criteria, malformed = read(content)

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
        "  🧪 `tests/test_a.py::a_proof_under_a_criterion_not_verified`",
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


def test_a_criterion_written_with_an_emoji_first_is_not_a_note() -> None:
    written = "  When it opens, then x.\n  🚀 The app launches.\n  When closed, then y."

    criteria, _ = read(normalize(written, []))

    assert [c.text for c in criteria] == [
        "When it opens, then x.",
        "🚀 The app launches.",
        "When closed, then y.",
    ]


@pytest.mark.parametrize(
    ("box", "below", "note", "emoji"),
    [
        (" ", "", "", "🚀"),
        ("x", "\n  👁️ seen by hand", "seen by hand", "🚀"),
        ("x", "\n  👁️ seen by hand", "seen by hand", "👁️"),
        ("x", "\n  proof: by hand", "by hand", "🧪"),
    ],
)
def test_a_criterion_added_under_one_in_format_is_not_its_note(
    box: str, below: str, note: str, emoji: str
) -> None:
    above = f"- [{box}] <!-- pacenotes:ac AC-1 --> **AC-1** When a, then b.{below}"
    added = f"{emoji} The app launches when clicked."
    content = f"{above}\n  {added}"
    previous, malformed = read(content)

    criteria, left = read(normalize(content, previous))

    assert malformed == [f"  {added}"]
    assert left == []
    assert [(c.id, c.text, c.note) for c in criteria] == [
        ("AC-1", "When a, then b.", note),
        ("AC-2", added, ""),
    ]


@pytest.mark.parametrize(
    "line",
    [
        f"🧪 [`test_empty`]({INBOX})",
        "🧪 `tests/test_inbox.py::test_empty`",
        "🤖 green: https://github.com/o/r/actions/runs/1",
        "💻 `uv build` passes",
        "👁️ seen by hand",
    ],
)
def test_a_proof_left_under_a_criterion_unticked_by_hand_is_refused(line: str) -> None:
    content = f"- [ ] <!-- pacenotes:ac AC-1 --> **AC-1** When a, then b.\n  {line}"

    with pytest.raises(AcceptanceError, match=r"AC-1 is not ticked.*tick it.*delete"):
        normalize(content, read(content)[0])


@pytest.mark.parametrize("flag", ["", " deferred"])
@pytest.mark.parametrize("how", ["", "\n  🚀 prod, the error rate"])
@pytest.mark.parametrize("proof", ["proof: 0.2% in prod", "👁️ 0.2% in prod"])
def test_a_proof_is_never_dropped_from_a_criterion_not_ticked(
    flag: str, how: str, proof: str
) -> None:
    if how and not flag:
        pytest.skip("only a deferred criterion says how to check it")
    content = f"- [ ] <!-- pacenotes:ac AC-1{flag} --> **AC-1** When a, then b.{how}"

    with pytest.raises(AcceptanceError, match="AC-1 is not ticked"):
        normalize(f"{content}\n  {proof}", read(content)[0])


def test_how_to_check_a_criterion_not_deferred_is_never_dropped() -> None:
    content = "- [ ] <!-- pacenotes:ac AC-1 --> **AC-1** When a, then b."

    with pytest.raises(AcceptanceError, match=r"AC-1 is not deferred.*--defer"):
        normalize(f"{content}\n  after deployment: in prod", read(content)[0])


def test_ac_format_changes_nothing_while_a_proof_is_under_an_unticked_criterion(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _view(fake_gh, _body(CRITERIA.replace("- [x]", "- [ ]")))

    assert main(["ac", "7", "--format"]) == 1
    assert "AC-1 is not ticked" in capsys.readouterr().err
    assert not fake_gh.body_files


HOW, SAW = "🚀 prod, the error rate", "👁️ looked in prod: 0.2%"


@pytest.mark.parametrize(
    ("below", "note"),
    [
        ([HOW, SAW], "looked in prod: 0.2%"),
        ([HOW, "proof: looked in prod: 0.2%"], "looked in prod: 0.2%"),
        (["after deployment: prod", SAW], "looked in prod: 0.2%"),
        ([SAW, "after deployment: prod"], "looked in prod: 0.2%"),
        (["proof: a.py::t1", "proof: b.py::t2"], "a.py::t1, b.py::t2"),
        ([HOW], "prod, the error rate"),
    ],
)
def test_the_proof_of_a_deferred_criterion_ticked_by_hand_is_its_note(
    below: list[str], note: str
) -> None:
    ticked = "- [x] <!-- pacenotes:ac AC-1 deferred --> **AC-1** When a, then b."
    content = "\n  ".join([ticked, *below])

    criteria, malformed = read(normalize(content, read(content)[0]))

    assert malformed == []
    assert [(c.id, c.status, c.note) for c in criteria] == [("AC-1", VERIFIED, note)]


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
    url = "https://github.com/o/r/issues/7"
    fake_gh.on("issue", "view", returns={"body": body, "url": url})
    fake_gh.on("issue", "edit")


@pytest.mark.parametrize(
    ("body", "said"),
    [
        (
            render_template("bug").replace("<!-- pacenotes:section acceptance -->", ""),
            "`pacenotes section 7 --fill acceptance=FILE` adds it",
        ),
        (
            "Plain text.",
            "`pacenotes adopt 7 --lang LANG --apply` puts it on a template",
        ),
    ],
)
def test_ac_on_an_issue_without_acceptance_section_names_what_gives_it_one(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str], body: str, said: str
) -> None:
    _view(fake_gh, split_meta(body)[1])

    assert main(["ac", "7"]) == 1

    assert capsys.readouterr().err == (
        f"pacenotes: #7 has no acceptance section: {said}\n"
    )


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
        "🧪 `tests/test_net.py::test_retry`",
    )
    assert "acceptance 2/3 verified, 1 after deployment\n" in capsys.readouterr().out


@pytest.fixture
def checkout(tmp_path: Path, fake_gh: FakeGh, fake_git: FakeGit) -> FakeGit:
    """A checkout of o/r, its HEAD on GitHub, with a test file."""
    (tmp_path / ".git").mkdir()
    source = "import net\n\n\ndef test_retry():\n    pass\n\n\ndef test_give_up():\n"
    fake_git.on("rev-parse", "HEAD", returns=f"{HEAD}\n")
    fake_git.on("show", fails="fatal: path does not exist")
    fake_git.on("show", f"{HEAD}:tests/test_net.py", returns=source)
    fake_git.on("remote", "-v", returns="origin\tgit@github.com:o/r.git (fetch)\n")
    fake_gh.on("repo", "view", returns={"nameWithOwner": "o/r"})
    fake_gh.on("api", returns="")
    _view(fake_gh, _body())
    return fake_git


NET = f"https://github.com/o/r/blob/{HEAD}/tests/test_net.py"


@pytest.mark.parametrize(
    ("proof", "line"),
    [
        ("tests/test_net.py::test_retry", f"🧪 [`test_retry`]({NET}#L4)"),
        (
            "tests/test_net.py::test_retry, tests/test_net.py::test_give_up",
            f"🧪 [`test_retry`]({NET}#L4), [`test_give_up`]({NET}#L8)",
        ),
        ("tests/test_net.py::test_gone", f"🧪 [`test_gone`]({NET})"),
        ("tests/test_new.py::test_retry", "🧪 `tests/test_new.py::test_retry`"),
    ],
)
def test_ac_links_a_test_to_its_line_in_the_commit(
    checkout: FakeGit, fake_gh: FakeGh, proof: str, line: str
) -> None:
    assert main(["ac", "7", "AC-3", "--proof", proof]) == 0

    body = fake_gh.body_files[0]
    assert f"**AC-3** When offline, then it retries.\n  {line}\n" in body
    assert of_issue(body)[1][2].note == proof


RUN = "https://github.com/o/r/actions/runs/1"


def test_ac_shows_a_check_run_given_as_a_proof_as_one(
    checkout: FakeGit, fake_gh: FakeGh
) -> None:
    assert main(["ac", "7", "AC-3", "--proof", f"green: {RUN}"]) == 0

    assert (
        f"**AC-3** When offline, then it retries.\n  🤖 green: {RUN}\n"
        in (fake_gh.body_files[0])
    )


def test_format_shows_a_check_run_left_as_a_proof_as_one(
    checkout: FakeGit, fake_gh: FakeGh
) -> None:
    _view(fake_gh, _body(LABELLED.replace("tests/test_inbox.py::test_empty", RUN)))

    assert main(["ac", "7", "--format"]) == 0

    assert f"  🤖 {RUN}\n" in fake_gh.body_files[0]


def test_ac_keeps_the_links_of_the_proofs_already_there(
    checkout: FakeGit, fake_gh: FakeGh
) -> None:
    assert main(["ac", "7", "AC-3", "--proof", "seen on a phone"]) == 0

    assert f"  🧪 [`test_empty`]({INBOX})\n" in fake_gh.body_files[0]


def test_ac_marks_nothing_while_the_commit_is_not_on_github(
    checkout: FakeGit, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on("api", fails="gh: No commit found for SHA (HTTP 422)")

    assert main(["ac", "7", "AC-3", "--proof", "tests/test_net.py::test_retry"]) == 1

    assert "`pacenotes pr 7` pushes it" in capsys.readouterr().err
    assert not fake_gh.body_files


def test_ac_needs_no_commit_on_github_without_a_link(
    checkout: FakeGit, fake_gh: FakeGh
) -> None:
    fake_gh.on("api", fails="gh: No commit found for SHA (HTTP 422)")

    assert main(["ac", "7", "AC-3", "--proof", "seen on a phone"]) == 0


def test_ac_marks_no_criterion_of_another_repository(
    checkout: FakeGit, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    proof = "tests/test_net.py::test_retry"

    assert main(["ac", "7", "AC-3", "--proof", proof, "--repo", "o/other"]) == 1
    assert "--repo o/other is not this checkout's repository" in (
        capsys.readouterr().err
    )
    assert not fake_gh.calls

    assert main(["ac", "7", "AC-3", "--proof", proof, "--repo", "o/r"]) == 0
    assert f"  🧪 [`test_retry`]({NET}#L4)\n" in fake_gh.body_files[-1]


def test_ac_and_show_print_a_proof_as_it_was_given(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_git.on("branch", fails="not a git repository")
    shown = {**issue(7, "feature"), "body": _body(), "state": "OPEN", "comments": []}
    fake_gh.on("issue", "view", returns=shown)

    assert main(["ac", "7"]) == 0
    assert main(["show", "7"]) == 0

    out = capsys.readouterr().out
    assert "\n    tests/test_inbox.py::test_empty\n" in out
    assert "\n  proof: tests/test_inbox.py::test_empty\n" in out
    assert "\n  after deployment: prod, a day after" in out
    assert "🧪" not in out
    assert "blob" not in out


@pytest.mark.parametrize("way", ["--proof", "--defer"])
def test_ac_keeps_a_note_of_several_lines_on_one(fake_gh: FakeGh, way: str) -> None:
    _view(fake_gh, _body())

    assert main(["ac", "7", "AC-3", way, "`uv run pytest`:\n\n3 passed\n"]) == 0

    _, criteria, malformed = of_issue(fake_gh.body_files[0])
    assert malformed == []
    assert criteria[2].note == "`uv run pytest`: 3 passed"


def test_ac_defers_and_resets(fake_gh: FakeGh) -> None:
    _view(fake_gh, _body())

    assert main(["ac", "7", "AC-3", "--defer", "staging, after the deploy"]) == 0
    assert of_issue(fake_gh.body_files[-1])[1][2].status == DEFERRED
    assert "  🚀 staging, after the deploy\n" in fake_gh.body_files[-1]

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


@pytest.mark.parametrize("stand", [["--proof", "seen"], ["--reset"]])
def test_ac_marks_nothing_while_lines_are_out_of_format(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str], stand: list[str]
) -> None:
    _view(fake_gh, _body(f"{CRITERIA}\n- When by hand, then kept."))

    assert main(["ac", "7", "AC-1", *stand]) == 1

    assert "`pacenotes ac 7 --format` first" in capsys.readouterr().err
    assert not fake_gh.body_files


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


def test_ac_format_puts_the_labelled_proofs_in_format(
    checkout: FakeGit, fake_gh: FakeGh
) -> None:
    _view(fake_gh, _body(LABELLED))
    inbox = "def test_empty():\n"
    checkout.on("show", f"{HEAD}:tests/test_inbox.py", returns=inbox)

    assert main(["ac", "7", "--format"]) == 0

    body = fake_gh.body_files[0]
    url = f"https://github.com/o/r/blob/{HEAD}/tests/test_inbox.py#L1"
    assert f"  🧪 [`test_empty`]({url})\n" in body
    assert "  🚀 prod, a day after, the error rate under 1%\n" in body
    assert of_issue(body)[1][0].note == "tests/test_inbox.py::test_empty"


def test_ac_format_keeps_the_note_of_a_deferred_criterion_ticked_by_hand(
    fake_gh: FakeGh,
) -> None:
    ticked = CRITERIA.replace(
        "- [ ] <!-- pacenotes:ac AC-2", "- [x] <!-- pacenotes:ac AC-2"
    )
    _view(fake_gh, _body(f"{ticked}\nWhen by hand, then read."))

    assert main(["ac", "7", "--format"]) == 0

    _, criteria, malformed = of_issue(fake_gh.body_files[0])
    note = "prod, a day after, the error rate under 1%"
    assert malformed == []
    assert (criteria[1].status, criteria[1].note) == (VERIFIED, note)


def test_ac_format_waits_for_no_push_to_format_lines_written_by_hand(
    checkout: FakeGit, fake_gh: FakeGh
) -> None:
    checkout.on("show", f"{HEAD}:tests/test_inbox.py", returns="def test_empty():\n")
    fake_gh.on("api", fails="gh: No commit found for SHA (HTTP 422)")

    _view(fake_gh, _body(LABELLED))
    assert main(["ac", "7", "--format"]) == 1
    assert not fake_gh.body_files

    _view(fake_gh, _body(f"{LABELLED}\nWhen by hand, then read."))
    assert main(["ac", "7", "--format"]) == 0

    body = fake_gh.body_files[0]
    assert "  proof: tests/test_inbox.py::test_empty\n" in body
    assert "**AC-4** When by hand, then read." in body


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
    behind(fake_gh, 0)
    fake_git.on("branch", "--show-current", returns="trips\n")
    listed = {"number": 9, "state": "OPEN", "isCrossRepository": False}
    fake_gh.on("pr", "list", returns=[listed])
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
            "headRefOid": "a" * 40,
            "body": "Closes #7",
            "comments": [clean_review()],
        },
    )
    fake_gh.on("issue", "view", returns={"body": issue_body, "state": "OPEN"})
    fake_gh.on("repo", "view", returns={"nameWithOwner": "o/r"})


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
    fake_gh.on("repo", "view", returns={"nameWithOwner": "o/r"})
    fake_git.on("fetch")
    fake_git.on("log", returns="")
    fake_git.on("worktree", "list", returns="worktree /repo\0\0")

    assert main(["merge", "7", "--repo", "o/r", "--force"]) == 0

    out = capsys.readouterr().out
    assert (
        "#7 acceptance 1/3 verified, 1 after deployment, pending: AC-3 (forced)" in out
    )
    assert "PR #9 merged (squash)" in out


# the seal

URL = "https://github.com/o/r/issues/7"


def _sealed(criteria: str = CRITERIA, seal: str = "") -> str:
    found, _ = read(criteria)
    return _body(with_seal(criteria, json.loads(seal) if seal else sealing(found)))


def test_a_seal_holds_one_fingerprint_a_criterion_and_is_read_as_no_criterion() -> None:
    body = _sealed()
    _, criteria, malformed = of_issue(body)

    assert seal_of(body) == {c.id: fingerprint(c.text) for c in criteria}
    assert [c.id for c in criteria] == ["AC-1", "AC-2", "AC-3"]
    assert malformed == []
    assert seal_of(_body()) is None


@pytest.mark.parametrize(
    ("edit", "said"),
    [
        (lambda t: t, ""),
        (lambda t: t.replace("it says so.", "it  says\tso."), ""),
        (
            lambda t: t.replace(
                "- [ ] <!-- pacenotes:ac AC-3 -->", "- [x] <!-- pacenotes:ac AC-3 -->"
            ).replace("it retries.", "it retries.\n  👁️ seen"),
            "",
        ),
        (lambda t: t.replace("it says so.", "it hides."), "AC-1 reworded"),
        (
            lambda t: t + "\n- [ ] <!-- pacenotes:ac AC-4 --> **AC-4** When x, then y.",
            "AC-4 added",
        ),
        (lambda t: t.rsplit("\n", 1)[0], "AC-3 removed"),
        (
            lambda t: (
                t.replace("it says so.", "it hides.").rsplit("\n", 1)[0]
                + "\n- [ ] <!-- pacenotes:ac AC-4 --> **AC-4** When x, then y."
            ),
            "AC-1 reworded, AC-4 added, AC-3 removed",
        ),
    ],
)
def test_the_criteria_changed_since_their_seal_are_named(edit: Any, said: str) -> None:
    seal = seal_of(_sealed())
    criteria, malformed = read(edit(CRITERIA))

    assert malformed == []
    assert changed(seal, criteria) == said
    held = blocking(True, criteria, [], seal)
    assert ("changed since their seal: " + said in held) == bool(said)


def test_criteria_with_no_seal_are_held_by_nothing_but_their_status() -> None:
    criteria, _ = read(
        CRITERIA.replace(
            "- [ ] <!-- pacenotes:ac AC-3 -->", "- [x] <!-- pacenotes:ac AC-3 -->"
        )
        + "\n  👁️ seen"
    )

    assert changed(None, criteria) == ""
    assert blocking(True, criteria, [], None) == ""


def test_marking_a_sealed_criterion_keeps_its_seal(
    fake_gh: FakeGh, fake_git: FakeGit
) -> None:
    body = _sealed()
    fake_gh.on("issue", "view", returns={"body": body, "labels": [], "url": URL})
    fake_gh.on("issue", "edit")

    assert main(["ac", "7", "AC-2", "--defer", "prod, a week after"]) == 0

    [written] = fake_gh.body_files
    assert seal_of(written) == seal_of(body)
    assert "AC-2" in written


@pytest.mark.parametrize(
    "how", [["check", "7", "--all", "--ready"], ["set", "7", "--status", "ready"]]
)
def test_an_issue_made_ready_gets_the_seal_of_its_criteria(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str], how: list[str]
) -> None:
    body = tick(_body(), None, True)
    fake_gh.on("issue", "view", returns={"body": body, "labels": [], "url": URL})
    fake_gh.on("issue", "edit")

    assert main(how) == 0

    [written] = fake_gh.body_files
    assert seal_of(written) == sealing(of_issue(body)[1])
    assert "+ac-sealed:AC-1,AC-2,AC-3" in capsys.readouterr().out


@pytest.mark.parametrize(
    "how", [["check", "7", "--all", "--ready"], ["set", "7", "--status", "ready"]]
)
def test_an_issue_sealed_made_ready_again_keeps_its_seal_and_says_what_changed(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str], how: list[str]
) -> None:
    body = tick(_sealed(), None, True).replace("it says so.", "it hides.")
    fake_gh.on("issue", "view", returns={"body": body, "labels": [], "url": URL})
    fake_gh.on("issue", "edit")

    assert main(how) == 0

    assert all(seal_of(w) == seal_of(body) for w in fake_gh.body_files)
    assert not any("pacenotes:ac-sealed" in w and w != body for w in fake_gh.body_files)
    out = capsys.readouterr().out
    assert "#7: seal kept, changed since: AC-1 reworded (`pacenotes seal 7`)" in out
    assert "nothing to change" in out or "+status:ready" in out
    assert not any(
        "seal kept" in line and "status" in line for line in out.splitlines()
    )


def test_an_issue_whose_status_cannot_change_is_not_sealed(fake_gh: FakeGh) -> None:
    body = tick(_body(), None, True)
    fake_gh.on("issue", "view", returns={"body": body, "labels": [], "url": URL})
    fake_gh.on("issue", "edit", "7", "--add-label", fails="label not found")
    fake_gh.on("issue", "edit")

    assert main(["set", "7", "--status", "ready"]) == 1

    assert fake_gh.body_files == []


@pytest.mark.parametrize(
    ("criteria", "said", "unsaid"),
    [
        (
            CRITERIA,
            "pacenotes ac 7; AC-… --proof TEXT",
            "pacenotes seal 7",
        ),
        (
            CRITERIA.replace(
                "[ ] <!-- pacenotes:ac AC-3 -->", "[x] <!-- pacenotes:ac AC-3 -->"
            ).replace("it says so.", "it hides.")
            + "\n  👁️ seen",
            "`pacenotes seal 7` once the criteria changed are approved",
            "--proof TEXT",
        ),
        (
            CRITERIA.replace("it says so.", "it hides.") + "\nA line by hand.",
            "pacenotes ac 7 --format",
            "pacenotes seal 7",
        ),
    ],
)
def test_the_merge_refused_says_only_what_lets_it_through(
    criteria: str, said: str, unsaid: str
) -> None:
    seal = seal_of(_sealed())
    content = with_seal(criteria, seal)
    held = Issue(7, "t", (), "", URL, body=_body(content))

    with pytest.raises(AcceptanceError) as refused:
        _accepted([held], forced=False)

    assert said in str(refused.value)
    assert unsaid not in str(refused.value)


def test_an_issue_forced_ready_whose_criteria_cannot_be_sealed_says_so(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    body = _body(CRITERIA + "\nA line by hand.")
    fake_gh.on("issue", "view", returns={"body": body, "labels": [], "url": URL})
    fake_gh.on("issue", "edit")

    assert main(["set", "7", "--status", "ready", "--force"]) == 0

    assert fake_gh.body_files == []
    said = "#7: not sealed, 1 acceptance line(s) out of format: `pacenotes seal 7`"
    assert said in capsys.readouterr().out
