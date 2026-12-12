"""What a code block of an issue shows is text: an anchor, a criterion, a box or a hint
in it is none, and writing the issue leaves it as it is."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from pacenotes import markdown
from pacenotes.acceptance import (
    DEFERRED,
    VERIFIED,
    AcceptanceError,
    Criterion,
    blocking,
    mark,
    normalize,
    of_issue,
    read,
    render,
)
from pacenotes.cli import main
from pacenotes.sections import (
    ANCHOR,
    SectionError,
    checks,
    fill,
    find,
    parse,
    replace,
    tick,
    without_hints,
)
from pacenotes.templates import (
    KINDS,
    body_for,
    marked,
    repo_template,
    split_frontmatter,
)
from pacenotes.templates import render as template

from .conftest import FakeGh, FakeGit, issue

BODY = split_frontmatter(template("feature"))[1]
IDS = [section.id for section in parse(BODY)[1]]
ANCHOR_SHOWN = "<!-- pacenotes:section changes -->"
BLOCKS = {
    "backticks": ("```md\n", "\n```"),
    "tildes": ("~~~\n", "\n~~~"),
    "four backticks": ("````\n", "\n````"),
    "in a list item": ("- ```md\n  ", "\n  ```"),
}


def _block(lines: str, style: str = "backticks") -> str:
    opened, closed = BLOCKS[style]
    if style == "in a list item":
        lines = lines.replace("\n", "\n  ")
    return f"{opened}{lines}{closed}"


def _specs(style: str = "backticks") -> str:
    shown = _block(f"{ANCHOR_SHOWN}\n### Changes\n\nWhat changes.", style)
    return f"What it does.\n\n{shown}\n\nAnd after the example."


@pytest.mark.parametrize("style", BLOCKS)
def test_a_section_showing_an_anchor_is_one_section_printed_whole(style: str) -> None:
    body = replace(BODY, "specs", _specs(style))

    _, sections = parse(body)

    assert [section.id for section in sections] == IDS
    assert find(sections, "specs").content == _specs(style)


def test_section_lists_the_templates_sections_only(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on("issue", "view", returns={"body": replace(BODY, "specs", _specs())})

    assert main(["section", "12"]) == 0
    assert [line.split()[0] for line in capsys.readouterr().out.splitlines()] == IDS
    assert main(["section", "12", "specs"]) == 0
    assert capsys.readouterr().out == f"{_specs()}\n"


def test_filling_such_a_section_again_leaves_nothing_of_it() -> None:
    body = replace(replace(BODY, "specs", _specs()), "specs", "Something else.")

    assert "example" not in body
    assert "What changes." not in body
    assert find(parse(body)[1], "specs").content == "Something else."


@pytest.mark.parametrize("style", BLOCKS)
def test_filling_another_section_leaves_the_block_as_it_is(style: str) -> None:
    block = _block(f"{ANCHOR_SHOWN}\n### Changes\n\nWhat changes.\n\n---", style)
    body = replace(BODY, "specs", f"Before.\n\n{block}\n\nAfter.")

    for section in ("brief", "context", "acceptance"):
        body = replace(body, section, f"The {section}.")

    assert block in body
    assert find(parse(body)[1], "specs").content == f"Before.\n\n{block}\n\nAfter."


CRITERIA = "\n".join(
    [
        "- [x] <!-- pacenotes:ac AC-1 --> **AC-1** When shown, then counted.",
        "- [ ] <!-- pacenotes:ac AC-2 --> **AC-2** When shown too, then counted.",
    ]
)
REAL = "\n".join(
    [
        "- [ ] <!-- pacenotes:ac AC-1 --> **AC-1** When a, then b.",
        "- [ ] <!-- pacenotes:ac AC-2 --> **AC-2** When c, then d.",
    ]
)


def test_an_example_of_criteria_before_the_real_ones_is_not_read() -> None:
    example = _block(f"<!-- pacenotes:section acceptance -->\n{CRITERIA}")
    body = replace(replace(BODY, "specs", example), "acceptance", REAL)

    present, criteria, malformed = of_issue(body)

    assert present
    assert [c.text for c in criteria] == ["When a, then b.", "When c, then d."]
    assert malformed == []
    assert find(parse(replace(body, "specs", "Other."))[1], "specs").content == "Other."


def test_merge_waits_on_the_real_criteria() -> None:
    example = _block(f"<!-- pacenotes:section acceptance -->\n{CRITERIA}")
    body = replace(replace(BODY, "specs", example), "acceptance", REAL)

    assert blocking(*of_issue(body)) == "AC-1, AC-2 pending"


def test_a_criterion_shown_in_the_acceptance_section_is_no_criterion() -> None:
    shown = _block(
        "- [x] <!-- pacenotes:ac AC-9 --> **AC-9** When shown, then counted."
    )
    content = f"{REAL.splitlines()[0]}\n\n{shown}\n\n{REAL.splitlines()[1]}"
    body = replace(BODY, "acceptance", content)

    _, criteria, malformed = of_issue(body)
    assert [c.id for c in criteria] == ["AC-1", "AC-2"]
    assert malformed == []

    marked = mark(criteria, ["AC-2"], VERIFIED, "tests/test_a.py::test_b")
    written = replace(body, "acceptance", render(marked))
    assert shown in written
    assert written.index("AC-1") < written.index(shown) < written.index("AC-2 -->")
    _, again, _ = of_issue(written)
    assert [(c.id, c.status) for c in again] == [
        ("AC-1", "pending"),
        ("AC-2", VERIFIED),
    ]


def test_ac_format_keeps_a_block_of_the_acceptance_section(
    fake_gh: FakeGh, tmp_path: Path
) -> None:
    shown = _block("- [ ] AC-9 When shown, then counted.")
    criteria = tmp_path / "ac.md"
    criteria.write_text(f"When a, then b.\n\n{shown}\n\nWhen c, then d.\n")
    fake_gh.on("issue", "create", returns="https://github.com/o/r/issues/12\n")

    assert (
        main(["new", "feature", "--title", "T", "--fill", f"acceptance={criteria}"])
        == 0
    )

    written = fake_gh.body_files[0]
    assert shown in written
    assert [c.text for c in of_issue(written)[1]] == [
        "When a, then b.",
        "When c, then d.",
    ]


def test_criteria_written_again_keep_a_block_between_them() -> None:
    shown = _block("- [ ] AC-9 When shown, then counted.")
    previous = [
        Criterion("AC-1", "When a, then b."),
        Criterion("AC-2", "When c, then d."),
    ]

    written = normalize(f"When a, then b.\n\n{shown}\n\nWhen c, then d.", previous)

    assert written == f"{REAL.splitlines()[0]}\n\n{shown}\n\n{REAL.splitlines()[1]}"


def test_a_box_shown_in_the_readiness_checklist_is_no_box() -> None:
    _, sections = parse(BODY)
    readiness = find(sections, "readiness").content
    shown = _block("- [ ] <!-- pacenotes:check context --> A box shown.")
    body = replace(BODY, "readiness", f"{readiness}\n\n{shown}")

    assert [box for box, _ in checks(body)].count("context") == 1
    ticked = tick(body, None)
    assert shown in ticked
    assert all(done for _, done in checks(ticked))
    assert find(parse(ticked)[1], "readiness").checked == (5, 5)
    assert shown in tick(body, ["context"])


def test_adopt_puts_an_issue_showing_pacenotes_anchors_on_a_template(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    shown = _block("<!-- pacenotes:template bug -->\n<!-- pacenotes:section brief -->")
    fake_gh.on("label", "list", returns=[])
    fake_gh.on("issue", "view", returns={**issue(7, "type:bug"), "body": shown})
    fake_gh.on("issue", "edit")

    assert main(["adopt", "7", "--lang", "en"]) == 0
    assert "+ #7 on the bug template" in capsys.readouterr().out


def test_show_prints_a_comment_a_block_shows(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_git.on("branch", "--show-current", returns="develop\n")
    fake_gh.on("pr", "list", returns=[])
    shown = _block("<!-- a comment shown -->\nAnd text.")
    body = replace(BODY, "specs", f"<!-- a hint -->\n{shown}")

    assert without_hints(f"<!-- a hint -->\n{shown}") == shown
    fake_gh.on(
        "issue",
        "view",
        returns={**issue(12, "type:feature"), "body": body, "comments": []},
    )
    assert main(["show", "12", "--comments", "none"]) == 0
    out = capsys.readouterr().out
    assert "<!-- a comment shown -->" in out
    assert "<!-- a hint -->" not in out


def test_a_block_never_closed_hides_no_section() -> None:
    body = replace(BODY, "specs", f"Before.\n\n```\n{ANCHOR_SHOWN}")

    assert [section.id for section in parse(body)[1]] == [*IDS[:3], "changes", *IDS[3:]]
    body = replace(BODY, "specs", "Before.\n\n```\nNever closed.")
    assert [section.id for section in parse(body)[1]] == IDS


@pytest.mark.parametrize("command", ["section", "new"])
def test_a_text_whose_block_is_never_closed_is_refused(
    fake_gh: FakeGh,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    command: str,
) -> None:
    text = tmp_path / "specs.md"
    text.write_text("Before.\n\n```\nNever closed.\n", encoding="utf-8")
    fake_gh.on("issue", "view", returns={"body": BODY})
    args = {
        "section": ["section", "12", "--fill", f"specs={text}"],
        "new": ["new", "feature", "--title", "T", "--fill", f"specs={text}"],
    }

    assert main(args[command]) == 1

    assert f"{text}: a code block or a comment is never closed" in (
        capsys.readouterr().err
    )
    assert not [c for c in fake_gh.calls if c[1] in ("edit", "create")]


@pytest.mark.parametrize("kind", KINDS)
def test_an_issue_without_code_is_read_as_before(kind: str) -> None:
    body = split_frontmatter(template(kind))[1]
    for section in parse(body)[1]:
        body = fill(body, {section.id: f"The {section.id}, `inline` <!-- hint -->."})

    found = [m[1] for m in ANCHOR.finditer(body)]
    assert [s.id for s in parse(body)[1]] == found
    outside = [m.span() for m in markdown.outside_code(ANCHOR, body)]
    assert outside == [m.span() for m in ANCHOR.finditer(body)]
    assert re.sub(r"<!--(?! pacenotes:).*?-->", "", body).count("hint") == 0
    assert "hint" not in without_hints(body)


INDENTED_BOXES = "\n".join(
    [
        "Example:",
        "",
        "    - [x] a box shown",
        "    - [ ] <!-- pacenotes:check context --> a box shown",
        "",
        "- [ ] <!-- pacenotes:check context --> The context.",
    ]
)


def test_a_box_shown_in_indented_code_is_no_box() -> None:
    body = replace(BODY, "readiness", INDENTED_BOXES)

    assert find(parse(body)[1], "readiness").checked == (0, 1)
    assert checks(body) == [("context", False)]
    ticked = tick(body, ["context"])
    assert "    - [ ] <!-- pacenotes:check context --> a box shown" in ticked
    assert "- [x] <!-- pacenotes:check context --> The context." in ticked


@pytest.mark.parametrize(
    "shown", ["Use `<!--` to open one.", "```\n<!--\n```", "    <!--"]
)
def test_a_hint_after_an_opening_shown_in_code_is_still_a_hint(shown: str) -> None:
    text = f"{shown}\n\n<!-- a hint -->\nText."

    assert without_hints(text) == f"{shown}\n\nText."


@pytest.mark.parametrize("indent", ["      ", "\t  "])
@pytest.mark.parametrize("where", ["between", "after"])
def test_indented_code_kept_with_the_criteria_stays_code(
    indent: str, where: str
) -> None:
    first, second = REAL.splitlines()
    code = f"{indent}some code\n\n{indent}more code"
    lines = [first, second, code] if where == "after" else [first, code, second]
    body = replace(BODY, "acceptance", "\n\n".join(lines))

    criteria = of_issue(body)[1]
    marked = mark(criteria, ["AC-2"], DEFERRED, "on the next release")
    written = replace(body, "acceptance", render(marked))

    _, again, malformed = of_issue(written)
    assert malformed == []
    assert [(c.id, c.status) for c in again] == [
        ("AC-1", "pending"),
        ("AC-2", DEFERRED),
    ]
    assert code in written
    assert (
        normalize(find(parse(written)[1], "acceptance").content, again).count(
            f"\n\n{indent}some code\n\n{indent}more code"
        )
        == 1
    )


def test_a_proof_cut_from_its_criterion_by_code_is_refused() -> None:
    criterion = "- [x] <!-- pacenotes:ac AC-1 --> **AC-1** When a, then b."
    text = f"{criterion}\n\n{_block('code')}\n  proof: tests pass"

    with pytest.raises(
        AcceptanceError, match="a code block cuts it from its criterion"
    ):
        normalize(text, [])
    assert normalize(f"{criterion}\n  proof: tests pass", []).endswith("tests pass")


def test_a_section_hiding_the_next_ones_in_a_block_left_open_is_not_written(
    fake_gh: FakeGh,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    body = replace(BODY, "context", "See:\n\n```\nlog")
    body = replace(body, "specs", "```py\nx = 1\n```")
    assert "specs" not in [section.id for section in parse(body)[1]]
    fake_gh.on("issue", "view", returns={"body": body})
    text = tmp_path / "context.md"
    text.write_text("Fixed.", encoding="utf-8")

    assert main(["section", "12", "--fill", f"context={text}"]) == 1

    told = "context: it shows the sections"
    err = capsys.readouterr().err
    assert told in err
    assert "specs" in err
    assert not [c for c in fake_gh.calls if c[1] == "edit"]
    assert replace(body, "brief", "Short.").count("x = 1") == 1


QUOTED = "```md\n<!-- pacenotes:template bug -->\n<!-- pacenotes:lang fr -->\n```\n"


def test_a_marker_shown_in_a_repositorys_template_is_none(tmp_path: Path) -> None:
    folder = tmp_path / ".github" / "ISSUE_TEMPLATE"
    folder.mkdir(parents=True)
    (folder / "a_question.md").write_text(f"Ask.\n\n{QUOTED}", encoding="utf-8")
    (folder / "bug.md").write_text(
        "<!-- pacenotes:template bug -->\n\n<!-- pacenotes:section brief -->\n### B\n",
        encoding="utf-8",
    )

    assert marked(QUOTED) == ""
    assert marked(f"{QUOTED}<!-- pacenotes:template tech -->") == "tech"
    assert repo_template(tmp_path, "bug") == folder / "bug.md"


def test_a_language_shown_in_a_repositorys_template_is_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".git").mkdir()
    folder = tmp_path / ".github" / "ISSUE_TEMPLATE"
    folder.mkdir(parents=True)
    own = (
        f"{QUOTED}<!-- pacenotes:template bug -->\n\n"
        "<!-- pacenotes:section brief -->\n### B\n"
    )
    (folder / "bug.md").write_text(own, encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    body = body_for("bug", "en", tmp_path)[0]

    assert body.startswith(QUOTED)
    assert "<!-- pacenotes:template bug -->\n<!-- pacenotes:lang en -->\n" in body


def test_the_blank_lines_of_indented_code_are_kept() -> None:
    first, second = REAL.splitlines()
    code = "      one\n\n\n\n      two"
    body = replace(BODY, "acceptance", f"{first}\n\n{code}\n\n{second}")

    assert without_hints(code) == code
    marked_ = mark(of_issue(body)[1], ["AC-2"], DEFERRED, "on the next release")
    written = replace(body, "acceptance", render(marked_))
    assert code in written
    assert markdown.code_lines(code) == [True] * 5


FEATURE = KINDS["feature"].sections


def _filled(body: str, section: str = "context") -> str:
    return fill(body, {section: "Fixed."}, FEATURE)


@pytest.mark.parametrize(
    "quoted",
    [
        "<!-- pacenotes:section technical -->",
        "<!-- pacenotes:section technical -->\n### Technical\n\nText.",
        "<!-- pacenotes:section a -->\nA.\n<!-- pacenotes:section b -->\nB.",
        "<!-- pacenotes:section a -->\n```py\ny = 2\n```",
        "<!-- pacenotes:section links -->\n```\nx = 1",
    ],
)
def test_a_section_quoting_anchors_in_a_closed_block_is_filled(quoted: str) -> None:
    blocks = [_block(quoted, style) for style in ("four backticks", "tildes")]
    if "```" not in quoted:
        blocks.append(f"{_block(quoted)}\n\n```py\nx = 1\n```")
    for block in blocks:
        body = replace(BODY, "context", f"Example:\n\n{block}\n\nAfter.")

        assert find(parse(_filled(body))[1], "context").content == "Fixed."


@pytest.mark.parametrize(
    ("first", "code"),
    [
        ("", "```\ncode\n```"),
        ("", "~~~\n  code\n~~~"),
        (" ", "```\ncode\n```"),
        ("- ", "      code"),
        ("* ", "  ```\n  code\n  ```"),
        ("- ", "```\ncode\n```"),
        ("1. ", "```\ncode\n```"),
    ],
)
@pytest.mark.parametrize("where", ["between", "after"])
def test_code_that_shows_the_same_under_an_item_is_kept_as_it_is(
    first: str, code: str, where: str
) -> None:
    lines = [f"{first}When a, then b.", f"{first}When c, then d."]
    lines.insert(1 if where == "between" else 2, code)

    out = normalize("\n\n".join(lines), [])

    criteria, malformed = read(out)
    assert malformed == []
    assert [c.text for c in criteria] == ["When a, then b.", "When c, then d."]
    assert f"\n\n{code}" in out
    assert normalize(out, criteria) == out


@pytest.mark.parametrize(
    ("first", "code"),
    [
        ("", "    x = 1"),
        ("", "     x = 1"),
        ("", "      x = 1"),
        ("", "\tx = 1"),
        ("", "  ```\ncode\n  ```"),
        ("1. ", "       code"),
        ("10. ", "        code"),
        ("-   ", "        code"),
        ("- \t", "\t\tcode"),
    ],
)
@pytest.mark.parametrize("where", ["between", "after"])
def test_code_that_would_show_otherwise_under_an_item_is_refused(
    first: str, code: str, where: str
) -> None:
    lines = [f"{first}When a, then b.", f"{first}When c, then d."]
    lines.insert(1 if where == "between" else 2, code)

    with pytest.raises(AcceptanceError, match="indent it under the criterion above"):
        normalize("\n\n".join(lines), [])


def test_code_read_out_of_an_item_is_out_of_format() -> None:
    first, second = REAL.splitlines()
    text = f"{first}\n\nOut of the list.\n\n    code\n\n{second}"

    criteria, malformed = read(text)

    assert [c.id for c in criteria] == ["AC-1", "AC-2"]
    assert malformed == ["Out of the list.", "    code"]


def test_code_before_the_first_criterion_is_kept_as_it_is() -> None:
    out = normalize("    code\n\nWhen a, then b.", [])

    assert out.startswith("    code\n\n- [ ] <!-- pacenotes:ac AC-1 -->")
    assert read(out)[1] == []


def test_code_in_a_nested_item_is_refused() -> None:
    text = "- When a.\n\n    - nested\n\n          code\n\n- When c."

    with pytest.raises(AcceptanceError, match="indent it under the criterion above"):
        normalize(text, [])


HIDING = [
    ("```", "```py\nx = 1\n```"),
    ("```", "```\nx = 1\n```"),
    ("```", "````\nx = 1\n````"),
    ("~~~", "~~~\nx = 1\n~~~"),
    ("```", f"Example:\n\n{_block(ANCHOR_SHOWN, 'four backticks')}"),
]


@pytest.mark.parametrize(("opened", "closing"), HIDING)
@pytest.mark.parametrize("separated", [True, False])
def test_a_block_left_open_hiding_sections_of_the_template_is_not_filled(
    opened: str, closing: str, separated: bool
) -> None:
    body = replace(BODY, "context", f"See:\n\n{opened}\nlog")
    body = replace(body, "links", f"{closing}\n\nAnd more.")
    if not separated:
        body = body.replace("\n---\n", "\n")

    with pytest.raises(SectionError, match="sections specs, screens, links in code"):
        _filled(body)


def test_an_example_quoting_a_rule_and_an_anchor_of_the_issue_is_filled() -> None:
    block = _block("---\n\n<!-- pacenotes:section acceptance -->\n---\n")
    body = replace(BODY, "context", f"Example:\n\n{block}")
    body = replace(body, "acceptance", f"{block}\n\n{REAL}")

    assert find(parse(fill(body, {"context": "Fixed."}))[1], "context").content == (
        "Fixed."
    )
    marked_ = mark(of_issue(body)[1], ["AC-1"], DEFERRED, "on the next release")
    assert "AC-1 deferred" in replace(body, "acceptance", render(marked_), FEATURE)


def test_an_example_quoting_a_rule_and_an_anchor_the_issue_lacks_is_refused() -> None:
    block = _block("---\n\n<!-- pacenotes:section risks -->\n---\n")
    body = replace(BODY, "context", f"Example:\n\n{block}")

    with pytest.raises(SectionError, match="the sections risks in code"):
        fill(body, {"context": "Fixed."})


def _repository(root: Path, kind: str, sections: list[str]) -> str:
    """A checkout whose own template of that kind has those sections, without
    separators; the body of an issue opened from it."""
    (root / ".git").mkdir()
    folder = root / ".github" / "ISSUE_TEMPLATE"
    folder.mkdir(parents=True)
    body = f"<!-- pacenotes:template {kind} -->\n" + "".join(
        f"\n<!-- pacenotes:section {id_} -->\n### {id_}\n" for id_ in sections
    )
    (folder / f"{kind}.md").write_text(body, encoding="utf-8")
    return body


def _section_fill(
    fake_gh: FakeGh, root: Path, body: str, labels: list[str], content: str = "Fixed."
) -> int:
    fake_gh.on(
        "issue",
        "view",
        returns={"body": body, "labels": [{"name": name} for name in labels]},
    )
    fake_gh.on("issue", "edit")
    text = root / "context.md"
    text.write_text(content, encoding="utf-8")
    return main(["section", "12", "--fill", f"context={text}"])


def test_the_repositorys_own_sections_hidden_by_a_block_left_open_are_kept(
    fake_gh: FakeGh,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    body = _repository(tmp_path, "feature", ["brief", "context", "risks", "acceptance"])
    body = replace(body, "context", "```\nlog")
    body = replace(body, "acceptance", "```py\nx = 1\n```").replace("\n---\n", "\n")
    assert [s.id for s in parse(body)[1]] == ["brief", "context"]

    assert _section_fill(fake_gh, tmp_path, body, []) == 1

    assert "the sections risks, acceptance in code" in capsys.readouterr().err
    assert not [c for c in fake_gh.calls if c[1] == "edit"]


def test_a_section_the_repositorys_template_has_not_may_be_quoted(
    fake_gh: FakeGh, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    body = _repository(tmp_path, "bug", ["brief", "context", "acceptance"])
    quoted = _block("<!-- pacenotes:section technical -->", "four backticks")
    body = replace(body, "context", f"Example:\n\n{quoted}")

    assert _section_fill(fake_gh, tmp_path, body, []) == 0

    assert "Fixed." in fake_gh.body_files[0]


def test_an_issue_without_its_marker_is_known_by_its_label(
    fake_gh: FakeGh,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    body = BODY.replace("<!-- pacenotes:template feature -->\n", "")
    body = replace(body, "context", "```\nlog")
    body = replace(body, "links", "```\nx = 1\n```").replace("\n---\n", "\n")

    assert _section_fill(fake_gh, tmp_path, body, ["type:feature"]) == 1
    assert "specs, screens, links in code" in capsys.readouterr().err


@pytest.mark.parametrize("own", [False, True])
def test_sections_pacenotes_wrote_are_kept_whatever_the_template_says(
    fake_gh: FakeGh,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    own: bool,
) -> None:
    monkeypatch.chdir(tmp_path)
    if own:
        _repository(tmp_path, "feature", ["brief", "context", "acceptance"])
    body = BODY.replace("<!-- pacenotes:template feature -->\n", "")
    body = replace(body, "context", "```\nlog")
    body = replace(body, "links", "```\nx = 1\n```")

    assert _section_fill(fake_gh, tmp_path, body, ["type:feature"] * own) == 1
    assert "specs, screens, links in code" in capsys.readouterr().err


def test_ac_keeps_the_sections_a_block_left_open_in_the_criteria_hides(
    fake_gh: FakeGh,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    body = replace(BODY, "acceptance", f"{REAL}\n\n```\nlog")
    body = replace(body, "out_of_scope", "```\nx = 1\n```")
    fake_gh.on("issue", "view", returns={"body": body, "url": "u", "labels": []})

    assert main(["ac", "12", "--format"]) == 1

    assert "the sections files, out_of_scope in code" in capsys.readouterr().err
    assert not [c for c in fake_gh.calls if c[1] == "edit"]


def test_criteria_made_of_code_alone_are_kept_as_they_are() -> None:
    assert normalize("    code", []) == "    code"
    assert read("    code") == ([], [])


@pytest.mark.parametrize(
    "text",
    [
        "- When a.\n> q\n\n    code\n\n- When c.",
        "- When a.\n# Heading\n\n    code\n\n- When c.",
        "When a.\n\n* * *\n\n    code\n\nWhen c.",
        "- When a.\n\n- - -\n\n    code",
    ],
)
def test_code_after_what_closes_an_item_is_refused(text: str) -> None:
    with pytest.raises(AcceptanceError, match="indent it under the criterion above"):
        normalize(text, [])


@pytest.mark.parametrize("rule", ["----", "***", "___", "- - -", " * * *"])
def test_sections_after_any_rule_are_kept(rule: str) -> None:
    body = replace(BODY, "context", "```\nlog")
    body = replace(body, "links", "```\nx = 1\n```").replace("\n---\n", f"\n{rule}\n")

    with pytest.raises(SectionError, match="specs, screens, links in code"):
        fill(body, {"context": "Fixed."})
