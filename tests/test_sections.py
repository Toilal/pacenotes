from __future__ import annotations

from pathlib import Path

import pytest

from pacenotes.cli import main
from pacenotes.sections import SectionError, parse, replace
from pacenotes.templates import render, split_frontmatter
from tests.conftest import FakeGh

BODY = split_frontmatter(render("feature"))[1]


def test_replacing_a_section_changes_it_alone() -> None:
    updated = replace(BODY, "context", "Riders lose track of their trips.\n")

    _, before = parse(BODY)
    _, after = parse(updated)
    assert [s.id for s in after] == [s.id for s in before]
    changed = [
        a.id for a, b in zip(after, before, strict=True) if a.content != b.content
    ]
    assert changed == ["context"]
    assert after[1].content == "Riders lose track of their trips."
    assert after[1].heading == before[1].heading
    assert updated.startswith("<!-- pacenotes:template feature -->\n")


def test_a_body_survives_a_round_trip_unchanged() -> None:
    once = replace(BODY, "links", "- https://example.com")

    assert replace(once, "links", "- https://example.com") == once


def test_text_before_the_anchors_is_kept() -> None:
    updated = replace("Written by hand.\n\n" + BODY, "brief", "Short.")

    assert updated.startswith("Written by hand.\n\n<!-- pacenotes:template")


def test_an_unknown_section_names_those_there_are() -> None:
    with pytest.raises(SectionError, match=r"'nope'.*brief, context"):
        replace(BODY, "nope", "x")


def test_a_filled_section_and_ticked_boxes_are_told_apart() -> None:
    body = replace(BODY, "brief", "Short. <!-- a note -->")
    _, prefix_boxes = parse(body)
    readiness = prefix_boxes[-1]
    readiness.content = readiness.content.replace("- [ ]", "- [x]", 2)

    assert not prefix_boxes[0].empty
    assert prefix_boxes[1].empty
    assert readiness.checked == (2, 5)


def _view(fake_gh: FakeGh, body: str) -> None:
    fake_gh.on("issue", "view", returns={"body": body.replace("\n", "\r\n")})


def test_section_lists_each_section_and_its_state(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _view(fake_gh, replace(BODY, "brief", "Short."))

    assert main(["section", "12"]) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split() == ["brief", "filled"]
    assert lines[1].split() == ["context", "empty"]
    assert lines[-1].split() == ["readiness", "0/5", "checked"]


def test_section_prints_one(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _view(fake_gh, replace(BODY, "brief", "Short."))

    assert main(["section", "12", "brief"]) == 0
    assert capsys.readouterr().out == "Short.\n"


def test_section_fill_edits_the_body_with_that_section_replaced(
    fake_gh: FakeGh, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _view(fake_gh, BODY)
    fake_gh.on("issue", "edit")
    content = tmp_path / "brief.md"
    content.write_text("Riders see their trips.\n")

    assert main(["section", "12", "--fill", f"brief={content}"]) == 0

    assert fake_gh.body_files == [replace(BODY, "brief", "Riders see their trips.")]
    assert capsys.readouterr().out == "#12: brief updated\n"


def test_section_fill_writes_the_criteria_in_pacenotes_format(
    fake_gh: FakeGh, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _view(fake_gh, BODY)
    fake_gh.on("issue", "edit")
    content = tmp_path / "ac.md"
    content.write_text("**AC-1** When it opens, then it shows.\n")

    assert main(["section", "12", "--fill", f"acceptance={content}"]) == 0

    assert fake_gh.body_files == [
        replace(
            BODY,
            "acceptance",
            "- [ ] <!-- pacenotes:ac AC-1 --> **AC-1** When it opens, then it shows.",
        )
    ]


def test_section_on_an_issue_without_anchors_says_to_edit_it_whole(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _view(fake_gh, "Plain text.")

    assert main(["section", "12"]) == 1
    assert "no pacenotes section anchors" in capsys.readouterr().err
