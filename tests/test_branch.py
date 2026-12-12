"""`pacenotes branch` names an issue's branch and worktree after its kind, its number
and a few words, and changes nothing."""

from __future__ import annotations

import pytest

from pacenotes.cli import main

from .conftest import FakeGh


def _issue(fake_gh: FakeGh, title: str, *labels: str) -> None:
    fake_gh.on(
        "issue",
        "view",
        returns={
            "number": 23,
            "title": title,
            "labels": [{"name": label} for label in labels],
            "url": "https://github.com/o/r/issues/23",
        },
    )


def _named(capsys: pytest.CaptureFixture[str], *args: str) -> str:
    assert main(["branch", *args]) == 0
    return capsys.readouterr().out


@pytest.mark.parametrize(
    ("kind", "prefix"), [("feature", "feat"), ("bug", "bug"), ("tech", "tech")]
)
def test_the_name_starts_with_the_kind_and_the_number(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str], kind: str, prefix: str
) -> None:
    _issue(fake_gh, "Review in two steps", f"type:{kind}", "priority:high")

    assert _named(capsys, "23") == f"{prefix}-23-review-in-two-steps\n"
    assert [call[:2] for call in fake_gh.calls] == [["issue", "view"]]


def test_several_issues_take_the_first_one_then_batch(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _issue(fake_gh, "Review loop", "type:feature")

    assert _named(capsys, "23", "24", "25") == "feat-23-batch-review-loop\n"
    assert fake_gh.calls == [
        ["issue", "view", "23", "--json", "number,title,labels,url"]
    ]


def test_the_words_given_end_the_name_without_accents_nor_symbols(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _issue(fake_gh, "Anything", "type:feature")

    named = _named(capsys, "23", "--desc", "Écrire l'état_du  Ticket (v2)")
    assert named == "feat-23-ecrire-l-etat-du-ticket-v2\n"


def test_a_long_name_is_cut_between_two_words(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _issue(fake_gh, "word " * 20 + "end", "type:feature")

    named = _named(capsys, "23").strip()
    assert len(named) <= 64
    assert named == "feat-23" + "-word" * 11
    assert len(named + "-word") > 64


@pytest.mark.parametrize(
    ("numbers", "desc", "expected"),
    [
        (["23"], "", "feat-23"),
        (["23"], "!!! ???", "feat-23"),
        (["23", "24"], "", "feat-23-batch"),
        (["23"], "a" * 60, "feat-23"),
    ],
)
def test_with_no_word_left_the_name_is_the_prefix_and_the_number(
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    numbers: list[str],
    desc: str,
    expected: str,
) -> None:
    _issue(fake_gh, "Some title", "type:feature")

    assert _named(capsys, *numbers, "--desc", desc) == f"{expected}\n"


def test_an_issue_with_no_kind_is_refused_with_how_to_give_it_one(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _issue(fake_gh, "Review", "priority:high")

    assert main(["branch", "23"]) == 1

    out, err = capsys.readouterr()
    assert out == ""
    assert "#23 has no kind label: pacenotes set 23 --kind feature|bug|tech" in err


@pytest.mark.parametrize(
    ("desc", "expected"),
    [
        ("a" * 56, "feat-23-" + "a" * 56),
        ("a" * 57, "feat-23"),
        ("a" * 57 + " b", "feat-23"),
    ],
)
def test_the_name_stops_at_the_word_that_would_take_it_past_64_characters(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str], desc: str, expected: str
) -> None:
    _issue(fake_gh, "Some title", "type:feature")

    assert _named(capsys, "23", "--desc", desc) == f"{expected}\n"


@pytest.mark.parametrize(
    ("desc", "expected"),
    [
        ("l\u2019\u00e9tat", "feat-23-l-etat"),
        ("review\u2013loop", "feat-23-review-loop"),
        ("Cœur ÆSIR Straße", "feat-23-coeur-aesir-strasse"),
        ("Привет мир", "feat-23"),
        ("crème brûlée", "feat-23-creme-brulee"),
    ],
)
def test_a_character_that_is_not_an_accent_separates_the_words(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str], desc: str, expected: str
) -> None:
    _issue(fake_gh, "Some title", "type:feature")

    assert _named(capsys, "23", "--desc", desc) == f"{expected}\n"
