from __future__ import annotations

from pathlib import Path

import pytest

from pacenotes import sections
from pacenotes.cli import main
from pacenotes.sections import Section, SectionError, insert, parse, replace
from pacenotes.templates import render, split_meta
from tests.conftest import FakeGh

BODY = split_meta(render("feature"))[1]


def _without(body: str, *ids: str) -> str:
    prefix, found = parse(body)
    return sections.render(prefix, [s for s in found if s.id not in ids])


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


def test_a_section_inserted_goes_after_the_last_one_before_it_in_the_order() -> None:
    order = ("brief", "context", "specs", "acceptance", "files")
    body = _without(BODY, "acceptance", "specs")

    inserted = insert(body, Section("acceptance", "### Acceptance", ""), order)

    ids = [s.id for s in parse(inserted)[1]]
    assert ids[ids.index("acceptance") - 1] == "context"


def test_a_section_with_none_before_it_in_the_order_goes_at_the_end() -> None:
    body = _without(BODY, "brief")

    inserted = insert(body, Section("brief", "### Brief", ""), ("brief", "context"))

    assert [s.id for s in parse(inserted)[1]][-1] == "brief"


@pytest.mark.parametrize(
    ("labels", "kind", "lang", "after", "heading"),
    [
        ([], "bug", "fr", "actual", "### ✅ Critères d'acceptation"),
        (["type:feature"], None, "en", "links", "### ✅ Acceptance criteria"),
    ],
)
def test_section_fill_adds_the_acceptance_section_an_issue_lacks(
    fake_gh: FakeGh,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    labels: list[str],
    kind: str | None,
    lang: str,
    after: str,
    heading: str,
) -> None:
    template = split_meta(render(kind or "feature", lang))[1]
    if kind is None:
        template = template.replace("<!-- pacenotes:template feature -->\n", "")
    body = _without(template, "acceptance")
    fake_gh.on(
        "issue",
        "view",
        returns={
            "body": body.replace("\n", "\r\n"),
            "labels": [{"name": label} for label in labels],
        },
    )
    fake_gh.on("issue", "edit")
    content = tmp_path / "ac.md"
    content.write_text("**AC-1** When it opens, then it shows.\n")

    assert main(["section", "12", "--fill", f"acceptance={content}"]) == 0

    [written] = fake_gh.body_files
    found = parse(written)[1]
    ids = [s.id for s in found]
    assert ids[ids.index("acceptance") - 1] == after
    added = found[ids.index("acceptance")]
    assert added.heading == heading
    assert added.content == (
        "- [ ] <!-- pacenotes:ac AC-1 --> **AC-1** When it opens, then it shows."
    )
    assert _without(written, "acceptance") == _without(body, "acceptance")
    assert capsys.readouterr().out == "#12: acceptance added\n"


@pytest.mark.parametrize("wanted", ["specs", "nope"])
def test_section_fill_refuses_a_section_the_template_of_its_kind_lacks(
    fake_gh: FakeGh, tmp_path: Path, capsys: pytest.CaptureFixture[str], wanted: str
) -> None:
    _view(fake_gh, _without(split_meta(render("bug"))[1], "acceptance"))
    fake_gh.on("issue", "edit")
    content = tmp_path / "x.md"
    content.write_text("Text.\n")
    acceptance = tmp_path / "ac.md"
    acceptance.write_text("**AC-1** When x, then y.\n")

    fills = [f"acceptance={acceptance}", f"{wanted}={content}"]
    assert (
        main(["section", "12", *[f for pair in fills for f in ("--fill", pair)]]) == 1
    )

    assert f"no section {wanted!r} in this issue" in capsys.readouterr().err
    assert fake_gh.body_files == []


def test_section_fill_adds_nothing_to_an_issue_whose_kind_nothing_tells(
    fake_gh: FakeGh, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    body = BODY.replace("<!-- pacenotes:template feature -->\n", "")
    _view(fake_gh, _without(body, "acceptance"))
    content = tmp_path / "ac.md"
    content.write_text("**AC-1** When x, then y.\n")

    assert main(["section", "12", "--fill", f"acceptance={content}"]) == 1
    assert "no section 'acceptance' in this issue" in capsys.readouterr().err
