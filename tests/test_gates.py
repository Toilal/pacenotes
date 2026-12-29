"""The gates a repository turns off in its configuration, `acceptance`,
`review.mode` and `merge.up_to_date`: what each command says and asks for then,
and where the merge reads them."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pacenotes import config
from pacenotes.cli import main
from pacenotes.commands import setup
from pacenotes.host import Inheritance
from pacenotes.review import AGAIN, CAP, CLEAN, OFF, SETTLE, Review, ReviewError
from pacenotes.review_comment import of_comment, render
from pacenotes.sections import parse
from pacenotes.templates import GITHUB_LAYOUT, Inherits, languages
from pacenotes.templates import render as template

from .conftest import FakeGh, FakeGit, behind, clean_review, on_base
from .test_flow import (
    _PR,
    ACCEPTED,
    NO_ACCEPTANCE,
    PENDING,
    _closing_both,
    _issue,
    _merge_world,
)
from .test_review import (
    ADDRESSES,
    BASE,
    BUG,
    FIX,
    HEAD,
    NEXT,
    NIT,
    _comment,
    _reviewed,
    _world,
)

NO_CRITERIA = "acceptance: false\n"
NO_REVIEW = "review: {mode: none}\n"
NATIVE_ALONE = "review: {mode: native}\n"
BEHIND_ALLOWED = "merge: {up_to_date: false}\n"
FOUND = [
    {"severity": "important", "file": "a.py", "line": 3, "summary": "Skips one."},
    {"severity": "pre_existing", "file": "b.py", "line": "4-6", "summary": "Leaks."},
    {"severity": "nit", "summary": "Odd name.", "short_summary": "Name"},
    {"summary": "No severity told.", "failure_scenario": "Empty list."},
]


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    (tmp_path / ".git").mkdir()
    return tmp_path


def _configured(root: Path, text: str) -> None:
    path = root / config.REPO_FILE
    path.parent.mkdir(exist_ok=True)
    path.write_text(text, encoding="utf-8")
    config._loaded.clear()


def _alone(*passes: Any, mode: str = "native", fixed: bool = False) -> Review:
    """A review of native passes, each finding of all but the last fixed."""
    review = Review(mode=mode)
    for at, found in enumerate(passes):
        review.record_native(HEAD, BASE, BASE, "2026-12-10 10:00", found)
        if at < len(passes) - 1 or fixed:
            for index, finding in enumerate(review.open()):
                review.fix(finding.id, f"{at}{index}" + "c" * 38, test="t::a")
    return review


def _merged(fake_gh: FakeGh) -> bool:
    return any(call[:2] == ["pr", "merge"] for call in fake_gh.calls)


def _issue_is(fake_gh: FakeGh, body: str, *comments: Any) -> None:
    returns = {"body": body, "state": "OPEN", "comments": list(comments)}
    fake_gh.on("issue", "view", returns=returns)
    fake_gh.on("pr", "merge", fails="reached the host")


# the templates


@pytest.mark.parametrize("kind", ["feature", "bug", "tech"])
@pytest.mark.parametrize("lang", languages())
def test_without_acceptance_a_template_has_neither_its_section_nor_its_box(
    kind: str, lang: str
) -> None:
    whole, without = template(kind, lang), template(kind, lang, accepting=False)

    assert "pacenotes:section acceptance" in whole
    assert "acceptance" not in without.replace("acceptance criteria", "")
    left = [s.id for s in parse(whole)[1] if s.id != "acceptance"]
    assert [s.id for s in parse(without)[1]] == left


def test_template_and_new_write_from_it(
    checkout: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _configured(checkout, NO_CRITERIA)
    fake_gh.on("label", "list", returns=[])
    fake_gh.on("issue", "create", returns="https://github.com/o/r/issues/7\n")

    assert main(["template", "feature"]) == 0
    body = capsys.readouterr().out
    assert main(["new", "feature", "--title", "Trips"]) == 0

    assert "pacenotes:check specs" in body
    assert "pacenotes:section acceptance" not in body
    assert "pacenotes:check acceptance" not in body
    assert fake_gh.body_files == [body]


def test_a_template_of_the_repositorys_own_keeps_its_section(
    checkout: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _configured(checkout, NO_CRITERIA)
    own = checkout / GITHUB_LAYOUT.issues / "feature.md"
    own.parent.mkdir(parents=True)
    own.write_text(template("feature").replace("### 🧩 Context", "### Why"))

    assert main(["template", "feature"]) == 0

    assert "pacenotes:check acceptance" in capsys.readouterr().out


def _set_up(root: Path, *, force: bool = False) -> None:
    setup._templates(
        root,
        "en",
        GITHUB_LAYOUT,
        apply=True,
        force=force,
        commit=False,
        inherits=Inherits(Inheritance),
        gitignore=False,
    )


@pytest.mark.parametrize("change", [("", ""), ("### 🧩 Context", "### Why")])
def test_setup_leaves_the_templates_installed_and_says_their_section_holds_nothing(
    checkout: Path,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    change: tuple[str, str],
) -> None:
    folder = checkout / GITHUB_LAYOUT.issues
    folder.mkdir(parents=True)
    installed = template("bug").replace(*change)
    (folder / "bug.md").write_text(installed, encoding="utf-8")
    fake_git.on("status")
    fake_git.on("ls-files")
    _configured(checkout, NO_CRITERIA)

    _set_up(checkout)

    out = capsys.readouterr().out
    assert (folder / "bug.md").read_text(encoding="utf-8") == installed
    written = (folder / "feature.md").read_text(encoding="utf-8")
    assert written == template("feature", accepting=False)
    assert (
        "Acceptance is turned off by the configuration: the acceptance section of "
        "bug.md holds nothing, left as it is\n"
    ) in out
    if not change[0]:
        assert "= .github/ISSUE_TEMPLATE/bug.md\n" in out


def test_setup_never_says_left_of_a_template_it_replaces(
    checkout: Path, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = checkout / GITHUB_LAYOUT.issues
    folder.mkdir(parents=True)
    custom = template("bug").replace("### 🧩 Context", "### Why")
    (folder / "bug.md").write_text(custom, encoding="utf-8")
    fake_git.on("status")
    fake_git.on("ls-files")
    _configured(checkout, NO_CRITERIA)

    _set_up(checkout, force=True)

    assert "left as it is" not in capsys.readouterr().out
    written = (folder / "bug.md").read_text(encoding="utf-8")
    assert written == template("bug", accepting=False)


# ready and what comes next


@pytest.mark.parametrize("body", [NO_ACCEPTANCE, PENDING, "On no template."])
def test_an_issue_goes_ready_without_criteria_and_unsealed(
    checkout: Path, fake_gh: FakeGh, body: str
) -> None:
    ready = body.replace("- [ ] <!-- pacenotes:check", "- [x] <!-- pacenotes:check")
    fake_gh.on("issue", "view", returns=_issue("status:refine", body=ready))
    fake_gh.on("issue", "edit")

    if body != PENDING:
        assert main(["set", "7", "--status", "ready"]) == 1
    _configured(checkout, NO_CRITERIA)
    assert main(["set", "7", "--status", "ready"]) == 0

    assert fake_gh.body_files == []


def test_a_box_of_the_issue_is_still_ticked(checkout: Path, fake_gh: FakeGh) -> None:
    _configured(checkout, NO_CRITERIA)
    fake_gh.on("issue", "view", returns=_issue("status:refine", body=PENDING))

    assert main(["set", "7", "--status", "ready"]) == 1


def _shown(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    body: str,
    *comments: Any,
    built: bool = True,
) -> tuple[str, dict[str, Any]]:
    _world(fake_gh, fake_git, *comments, body=body)
    view = fake_gh.answers["issue", "view"]
    view.update(number=7, title="Trips", state="OPEN")
    view["labels"] = [{"name": "status:doing"}]
    if not built:
        view["closedByPullRequestsReferences"] = []
        fake_gh.on("pr", "list", returns=[])
    capsys.readouterr()
    assert main(["show", "7"]) == 0
    text = capsys.readouterr().out
    assert main(["show", "7", "--json"]) == 0
    return text, json.loads(capsys.readouterr().out)["next"]


@pytest.mark.parametrize("body", [NO_ACCEPTANCE, PENDING])
def test_next_never_names_verify_without_acceptance(
    checkout: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    body: str,
) -> None:
    _configured(checkout, NO_CRITERIA)

    text, step = _shown(fake_gh, fake_git, capsys, body, _comment(_reviewed([])))

    assert step["skill"] == "merge"
    assert "\nacceptance turned off by the configuration" in text
    if body == PENDING:
        assert "(acceptance 0/1 verified, pending: AC-1)" in text
        assert "AC-1 [pending] When a, then b." in text
    assert "and accepted" not in text


@pytest.mark.parametrize(
    ("built", "body", "skill"),
    [
        (False, ACCEPTED, "implement"),
        (True, PENDING, "verify"),
        (True, ACCEPTED, "merge"),
    ],
)
def test_next_never_names_review_without_one(
    checkout: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    built: bool,
    body: str,
    skill: str,
) -> None:
    _configured(checkout, NO_REVIEW)
    comments = [_comment(_alone(FOUND))] if built else []

    text, step = _shown(fake_gh, fake_git, capsys, body, *comments, built=built)

    assert step["skill"] == skill
    assert "review: Turned off by the configuration" in text
    assert ("4 findings open: F1 F2 F3 F4" in text) == built
    assert "clean" not in text.lower()


def test_a_review_that_cannot_be_read_holds_nothing_once_turned_off(
    checkout: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    damaged = {**_comment(_alone([])), "body": "<!-- pacenotes:review -->\nlost"}
    _configured(checkout, NO_REVIEW)

    text, step = _shown(fake_gh, fake_git, capsys, ACCEPTED, damaged)
    assert step["skill"] == "merge"
    assert "review: Turned off by the configuration.\n" in text

    _merge_world(fake_gh, fake_git, reviewed=False)
    on_base(fake_gh, NO_REVIEW)
    _issue_is(fake_gh, ACCEPTED, damaged)
    assert main(["merge", "7"]) == 1
    assert _merged(fake_gh)
    on_base(fake_gh)
    fake_gh.calls.clear()
    assert main(["merge", "7"]) == 1
    assert not _merged(fake_gh)


def test_ac_shows_the_criteria_and_says_they_hold_nothing(
    checkout: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _configured(checkout, NO_CRITERIA)
    fake_gh.on("issue", "view", returns=_issue(body=PENDING))

    assert main(["ac", "7"]) == 0
    out = capsys.readouterr().out
    assert "acceptance is turned off by the configuration: they hold nothing" in out
    assert "AC-1  pending" in out
    assert main(["ac", "7", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["blocking"] == ""

    fake_gh.on("issue", "view", returns=_issue(body=NO_ACCEPTANCE))
    assert main(["ac", "7"]) == 0
    out = capsys.readouterr().out
    assert out == "#7: no criteria, acceptance is turned off by the configuration\n"
    assert main(["ac", "7", "--json"]) == 0
    found = json.loads(capsys.readouterr().out)
    assert (found["criteria"], found["blocking"]) == ([], "")
    assert main(["ac", "7", "AC-1", "--proof", "t::a"]) == 1
    assert "no acceptance section" in capsys.readouterr().err


# the merge


@pytest.mark.parametrize("body", [NO_ACCEPTANCE, PENDING])
def test_merge_waits_for_no_criteria_once_the_target_branch_turned_them_off(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str], body: str
) -> None:
    _merge_world(fake_gh, fake_git)
    _issue_is(fake_gh, body)
    assert main(["merge", "7"]) == 1
    assert "#7 is not accepted" in capsys.readouterr().err
    assert not _merged(fake_gh)

    on_base(fake_gh, NO_CRITERIA)
    assert main(["merge", "7"]) == 1

    said = capsys.readouterr()
    assert "reached the host" in said.err
    assert "#7 acceptance: turned off by the configuration" in said.out
    assert ("0/1 verified, pending: AC-1" in said.out) == (body == PENDING)


def test_merge_says_so_for_each_issue_the_pull_request_closes(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _closing_both(fake_gh, fake_git)
    _issue_is(fake_gh, PENDING)
    on_base(fake_gh, NO_CRITERIA)

    assert main(["merge", "7"]) == 1

    out = capsys.readouterr().out
    for number in (7, 8):
        assert f"#{number} acceptance: turned off by the configuration" in out
    assert _merged(fake_gh)


@pytest.mark.parametrize("found", [None, FOUND], ids=["no review", "findings open"])
def test_merge_waits_for_no_review_once_the_target_branch_turned_it_off(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str], found: Any
) -> None:
    _merge_world(fake_gh, fake_git, reviewed=False)
    comments = [] if found is None else [_comment(_alone(found))]
    _issue_is(fake_gh, ACCEPTED, *comments)
    on_base(fake_gh, NO_REVIEW)

    assert main(["merge", "7"]) == 1

    assert _merged(fake_gh)
    out = capsys.readouterr().out
    still = ", 4 findings open: F1 F2 F3 F4" if found else ""
    assert f"#7 review: Turned off by the configuration{still}.\n" in out
    assert "clean" not in out.lower()


def test_a_branch_never_turns_off_its_own_gates(
    checkout: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configured(checkout, NO_CRITERIA + NO_REVIEW)
    _merge_world(fake_gh, fake_git, reviewed=False)
    _issue_is(fake_gh, PENDING, clean_review())
    assert main(["merge", "7"]) == 1
    assert "#7 is not accepted: AC-1 pending" in capsys.readouterr().err

    _issue_is(fake_gh, ACCEPTED, _comment(_alone([BUG])))
    assert main(["merge", "7"]) == 1

    assert "#7 is not reviewed clean: F1 open" in capsys.readouterr().err
    assert not _merged(fake_gh)


def _on_head(fake_gh: FakeGh, text: str = "", fails: str | None = None) -> None:
    on_base(fake_gh, text, "a" * 40, fails)


@pytest.mark.parametrize(
    ("given", "why"),
    [
        ({"text": NO_REVIEW}, "trips turns off the review develop asks for"),
        ({"fails": "gh: Server Error (HTTP 500)"}, "cannot be read"),
        ({"text": "review: [\n"}, "is not valid YAML"),
    ],
)
def test_a_branch_that_turns_off_its_review_is_not_merged_without_one(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    given: dict[str, str],
    why: str,
) -> None:
    _merge_world(fake_gh, fake_git, reviewed=False)
    _on_head(fake_gh, **given)
    _issue_is(fake_gh, ACCEPTED)

    assert main(["merge", "7"]) == 1

    err = capsys.readouterr().err
    assert "#7 is not reviewed clean: no pass, " in err
    assert why in err
    assert "`pacenotes review 7 brief FILE --commit START...SHA`" in err
    assert not _merged(fake_gh)

    review = Review()
    review.record(HEAD, BASE, "now", [])
    _issue_is(fake_gh, ACCEPTED, _comment(review))
    assert main(["merge", "7"]) == 1
    assert _merged(fake_gh)


def _changed(fake_gh: FakeGh) -> list[list[str]]:
    """The calls that change something on the host."""
    kinds = ("merge", "ready", "edit", "comment", "close")
    return [call for call in fake_gh.calls if call[1] in kinds]


NEVER_REVIEWED = "#7 is not reviewed clean: no pass, on PR #9 ("
FIRST_PASS = (
    "the `pacenotes:review` skill or `pacenotes review 7`, run on its branch trips, "
    "makes the first pass; --force to merge anyway)"
)


REVIEWER = (
    "`pacenotes review 7 brief FILE --commit START...SHA` opens a pass with one, "
    "whatever review.mode says on trips; --force to merge anyway)"
)


@pytest.mark.parametrize(
    ("asked", "own", "way"),
    [
        ("", "", FIRST_PASS),
        ("", NATIVE_ALONE, REVIEWER),
        (NATIVE_ALONE, NATIVE_ALONE, FIRST_PASS),
        (NATIVE_ALONE, "", FIRST_PASS),
    ],
)
def test_a_pull_request_never_reviewed_is_not_merged(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    asked: str,
    own: str,
    way: str,
) -> None:
    _merge_world(fake_gh, fake_git, reviewed=False)
    on_base(fake_gh, asked)
    _on_head(fake_gh, own)

    assert main(["merge", "7"]) == 1

    assert f"{NEVER_REVIEWED}{way}" in capsys.readouterr().err
    assert _changed(fake_gh) == []
    assert not any(call[0] == "push" for call in fake_git.calls)


@pytest.mark.parametrize("own", ["", NO_REVIEW])
def test_a_pull_request_never_reviewed_is_merged_once_forced(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str], own: str
) -> None:
    _merge_world(fake_gh, fake_git, reviewed=False)
    _on_head(fake_gh, own)
    _issue_is(fake_gh, ACCEPTED)

    assert main(["merge", "7", "--force"]) == 1

    assert _merged(fake_gh)
    assert "#7 review: Not reviewed yet. (forced)\n" in capsys.readouterr().out


@pytest.mark.parametrize("args", [[], ["--force"]])
def test_a_pull_request_merged_without_a_review_is_cleaned_up(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    args: list[str],
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    _merge_world(fake_gh, fake_git, reviewed=False)
    done = {**_PR, "state": "MERGED", "comments": []}
    fake_gh.on("pr", "view", returns=done)
    fake_gh.on("issue", "view", returns={"body": ACCEPTED, "state": "CLOSED"})

    assert main(["merge", "7", *args]) == 0

    out = capsys.readouterr().out
    assert "#7 review: Not reviewed yet.\n" in out
    assert "PR #9 already merged" in out
    assert "#7 closed" in out
    assert not _merged(fake_gh)


@pytest.mark.parametrize("state", ["OPEN", "MERGED"])
@pytest.mark.parametrize("args", [[], ["--force"]])
def test_a_review_that_cannot_be_read_holds_only_what_is_neither_forced_nor_merged(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    state: str,
    args: list[str],
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    _merge_world(fake_gh, fake_git)
    damaged = {**clean_review(), "body": "<!-- pacenotes:review -->\nlost"}
    fake_gh.on("pr", "view", returns={**_PR, "state": state, "comments": [damaged]})
    fake_gh.on("pr", "merge", fails="reached the host")

    code = main(["merge", "7", *args])

    said = capsys.readouterr()
    lost = "the review comment has lost its state"
    if state == "OPEN" and not args:
        assert (code, _changed(fake_gh)) == (1, [])
        assert lost in said.err
        return
    forced = " (forced)" if state == "OPEN" else ""
    assert f"#7 review: cannot be read, {lost}{forced}\n" in said.out
    assert _merged(fake_gh) == (state == "OPEN")
    assert code == (1 if state == "OPEN" else 0)


@pytest.mark.parametrize("own", ["", NO_REVIEW], ids=["asked", "turned off"])
def test_the_review_of_someone_else_is_said_not_to_be_read(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str], own: str
) -> None:
    _merge_world(fake_gh, fake_git)
    theirs = {**_PR, "comments": [clean_review(mine=False)]}
    fake_gh.on("pr", "view", returns=theirs)
    _on_head(fake_gh, own)

    assert main(["merge", "7"]) == 1

    err = capsys.readouterr().err
    assert "and the review someone else left there is not read, on PR #9" in err
    assert "(its author can merge instead; " in err
    assert "--force to merge anyway)" in err
    assert ("trips turns off the review develop asks for" in err) == bool(own)
    assert _changed(fake_gh) == []

    both = [clean_review(mine=False), clean_review()]
    fake_gh.on("pr", "view", returns={**_PR, "comments": both})
    fake_gh.on("pr", "merge", fails="reached the host")
    assert main(["merge", "7"]) == 1
    assert _merged(fake_gh)


def test_both_branches_without_a_review_need_none(
    fake_gh: FakeGh, fake_git: FakeGit
) -> None:
    _merge_world(fake_gh, fake_git, reviewed=False)
    _on_head(fake_gh, NO_REVIEW)
    on_base(fake_gh, NO_REVIEW)
    _issue_is(fake_gh, ACCEPTED)

    assert main(["merge", "7"]) == 1

    assert _merged(fake_gh)


def test_a_branch_that_turned_its_review_off_can_still_have_one(
    checkout: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configured(checkout, NO_REVIEW)
    _world(fake_gh, fake_git)
    native = checkout / "native.json"
    native.write_text("[]", encoding="utf-8")
    brief = ["review", "7", "brief", str(native), "--commit"]

    assert main([*brief, f"{FIX}...{HEAD}"]) == 1
    assert f"on `{BASE}...{HEAD}`" in capsys.readouterr().err
    assert main([*brief, f"{BASE}...{HEAD}"]) == 0
    opened = of_comment(fake_gh.body_files[-1])
    assert opened.opened

    answer = checkout / "answer.json"
    answer.write_text(
        json.dumps(
            {
                "brief": opened.opened.id,
                "findings": [],
                "dismissed": {},
                "known": {},
                "reopened": {},
            }
        )
    )
    _world(fake_gh, fake_git, {**_comment(opened), "body": fake_gh.body_files[-1]})
    assert main(["review", "7", "pass", str(answer)]) == 0
    done = of_comment(fake_gh.body_files[-1])
    assert (len(done.passes), done.opened, done.blocking()) == (1, None, "")


def test_a_branch_never_does_without_the_reviewer_its_target_asks_for(
    checkout: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configured(checkout, NATIVE_ALONE)
    _merge_world(fake_gh, fake_git, reviewed=False)
    _issue_is(fake_gh, ACCEPTED, _comment(_alone([])))

    assert main(["merge", "7"]) == 1
    err = capsys.readouterr().err
    assert "pass 1 had no reviewer after the native review" in err
    assert "`pacenotes review 7 brief FILE --commit START...SHA`" in err
    assert not _merged(fake_gh)

    on_base(fake_gh, NATIVE_ALONE)
    assert main(["merge", "7"]) == 1
    assert _merged(fake_gh)


def test_merge_gives_the_reviewers_pass_as_an_extra_one_after_the_last(
    checkout: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configured(checkout, "review: {mode: native, passes: 1}\n")
    _merge_world(fake_gh, fake_git, reviewed=False)
    _issue_is(fake_gh, ACCEPTED, _comment(_alone([])))

    assert main(["merge", "7"]) == 1

    err = capsys.readouterr().err
    assert "brief FILE --commit START...SHA --extra` opens one more pass" in err


@pytest.mark.parametrize(
    ("given", "why"),
    [
        ({"fails": "gh: Server Error (HTTP 500)"}, "cannot be read: gh: Server Error"),
        ({"text": "acceptance: [false\n"}, "is not valid YAML"),
        ({"text": NO_CRITERIA + "review: {mode: off}\n"}, "'off' is not allowed"),
        ({"text": "- acceptance\n"}, "must be a mapping of keys"),
    ],
)
def test_merge_keeps_every_gate_when_the_targets_configuration_is_of_no_use(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    given: dict[str, str],
    why: str,
) -> None:
    _merge_world(fake_gh, fake_git, reviewed=False)
    on_base(fake_gh, **given)  # type: ignore[arg-type]
    _issue_is(fake_gh, PENDING, clean_review())

    assert main(["merge", "7"]) == 1

    said = capsys.readouterr()
    assert "every gate is kept: .pacenotes/config.yaml of develop" in said.out
    assert why in said.out
    assert "#7 is not accepted" in said.err
    _issue_is(fake_gh, ACCEPTED, _comment(_alone([BUG])))
    assert main(["merge", "7"]) == 1
    assert "F1 open" in capsys.readouterr().err
    _issue_is(fake_gh, ACCEPTED)
    assert main(["merge", "7"]) == 1
    assert "#7 is not reviewed clean: no pass, on PR #9" in capsys.readouterr().err
    assert not _merged(fake_gh)


def test_merge_says_nothing_of_a_target_branch_without_configuration(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _merge_world(fake_gh, fake_git)
    _issue_is(fake_gh, ACCEPTED)

    assert main(["merge", "7"]) == 1

    assert capsys.readouterr().out == (
        "#7 review: Clean at `aaaaaaa` after 1 pass: nothing left to settle.\n"
        "#7 acceptance 1/1 verified\n"
    )


@pytest.mark.parametrize(
    ("lacking", "said"), [(0, "no commit"), (1, "1 commit"), (3, "3 commits")]
)
@pytest.mark.parametrize("args", [[], ["--force"]])
def test_merge_takes_a_branch_behind_once_the_target_branch_allows_it(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    lacking: int,
    said: str,
    args: list[str],
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    _merge_world(fake_gh, fake_git)
    behind(fake_gh, lacking)
    fake_gh.on("pr", "view", "9", "--json", "state", returns={"state": "MERGED"})
    on_base(fake_gh, BEHIND_ALLOWED)

    assert main(["merge", "7", *args]) == 0

    out = capsys.readouterr().out
    assert (
        "PR #9 up-to-date check: turned off by the configuration "
        f"(it lacks {said} of develop)\n" in out
    )
    assert "PR #9 merged" in out


def test_merge_takes_a_branch_the_host_cannot_count_once_the_target_allows_it(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _merge_world(fake_gh, fake_git)
    _issue_is(fake_gh, ACCEPTED)
    compared = "repos/o/r/compare/develop..." + "e" * 40
    fake_gh.on("api", compared, "--jq", ".behind_by", fails="too long")
    on_base(fake_gh, BEHIND_ALLOWED)

    assert main(["merge", "7"]) == 1

    said = "turned off by the configuration (behind develop: unknown, too long)"
    assert f"PR #9 up-to-date check: {said}\n" in capsys.readouterr().out
    assert _merged(fake_gh)


def test_a_branch_never_allows_itself_to_be_behind(
    checkout: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configured(checkout, BEHIND_ALLOWED)
    _merge_world(fake_gh, fake_git)
    _on_head(fake_gh, BEHIND_ALLOWED)
    behind(fake_gh, 2)

    assert main(["merge", "7"]) == 1

    said = capsys.readouterr()
    assert "PR #9 lacks 2 commits of develop: the `pacenotes:update` skill" in said.err
    assert "turned off" not in said.out
    assert not _merged(fake_gh)


@pytest.mark.parametrize("draft", [False, True])
@pytest.mark.parametrize("outdated", [True, False])
def test_merge_names_the_update_skill_for_a_conflict_the_host_refuses(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    draft: bool,
    outdated: bool,
) -> None:
    _merge_world(fake_gh, fake_git)
    fake_gh.on("pr", "view", returns={**_PR, "isDraft": draft})
    behind(fake_gh, 2)
    fake_gh.on("pr", "merge", fails="PR #9 is not mergeable")
    fake_gh.on("api", "repos/o/r/pulls/9", returns={"mergeable": not outdated})
    on_base(fake_gh, BEHIND_ALLOWED)

    assert main(["merge", "7"]) == 1

    err = capsys.readouterr().err
    assert "PR #9 is not mergeable" in err
    named = "The `pacenotes:update` skill brings it up to date with develop"
    assert (named in err) == outdated


@pytest.mark.parametrize("text", [NO_REVIEW, BEHIND_ALLOWED])
def test_merge_with_a_personal_file_that_turns_a_gate_off_stops(
    tmp_path: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    text: str,
) -> None:
    _merge_world(fake_gh, fake_git)
    _issue_is(fake_gh, ACCEPTED)
    personal = tmp_path / "home" / ".pacenotes" / "config.yaml"
    personal.parent.mkdir(parents=True)
    personal.write_text(text, encoding="utf-8")

    assert main(["merge", "7"]) == 1

    assert "set it in its .pacenotes/config.yaml" in capsys.readouterr().err
    assert not _merged(fake_gh)


# the native review alone


def test_a_native_finding_is_graded_from_its_severity() -> None:
    graded = _alone(FOUND).findings

    assert [(f.criticality, f.pre_existing, f.title, f.line) for f in graded] == [
        ("major", False, "Skips one.", 3),
        ("major", True, "Leaks.", None),
        ("minor", False, "Name", None),
        ("major", False, "No severity told.", None),
    ]
    assert graded[3].scenario == "Empty list."
    assert [f.problem for f in graded] == ["", "", "Odd name.", ""]
    body = render(_alone([{"summary": "Skips one.", "severity": "nit"}]), ADDRESSES)
    assert body.split("<!-- pacenotes:review-state", 1)[0].count("Skips one.") == 1


@pytest.mark.parametrize("severity", ["blocker", "critical", "IMPORTANT", None])
def test_a_severity_not_known_passes_as_major(severity: Any) -> None:
    [found] = _alone([{"summary": "x", "severity": severity}]).findings

    assert (found.criticality, found.blocks) == ("major", True)


@pytest.mark.parametrize(
    ("finding", "criticality"),
    [
        *[({"severity": f"P{n}"}, "major") for n in range(3)],
        ({"severity": "P3"}, "minor"),
        ({"severity": "[p3]"}, "minor"),
        ({"title": "[P3] Odd name — a.py:3"}, "minor"),
        ({"title": "[P2] Skips one — a.py:3"}, "major"),
        ({"summary": "- [P3] Odd name."}, "minor"),
        ({"summary": "The [P3] tag is lost."}, "major"),
        ({"severity": "important", "title": "[P3] Told twice"}, "major"),
        ({"severity": "P1", "title": "[P3] Told twice"}, "major"),
        ({"severity": "nit", "title": "[P1] Told twice"}, "minor"),
    ],
)
def test_a_priority_of_codexs_grades_its_finding(
    finding: dict[str, str], criticality: str
) -> None:
    [found] = _alone([{"summary": "x", **finding}]).findings

    assert (found.criticality, found.pre_existing) == (criticality, False)


def test_native_findings_out_of_shape_record_no_pass() -> None:
    review = Review(mode="native")

    for wrong in ({}, [{"severity": "nit"}], ["x"]):
        with pytest.raises(ReviewError):
            review.record_native(HEAD, BASE, BASE, "now", wrong)
    assert review.passes == []


def test_the_loop_of_the_native_review_alone() -> None:
    review = _alone([BUG, {"severity": "nit", "summary": "Name."}])
    assert review.next_step() == SETTLE
    with pytest.raises(ReviewError, match="settle F1 F2"):
        review.record_native(NEXT, BASE, HEAD, "now", [])
    review.fix("F1", FIX, test="t::a")
    review.settle(["F2"], "skipped")
    assert review.next_step() == AGAIN
    assert review.blocking() == "F1 fixed, not reviewed again"

    again = review.record_native(NEXT, BASE, HEAD, "now", [{"summary": "Worse."}])

    assert again.checked == {"F1": None}
    assert again.reported == ["F3"]
    assert review.blocking() == "F3 open"
    review.settle(["F3"], "dismissed", note="ruled out")
    assert (review.next_step(), review.blocking()) == (CLEAN, "")


def test_the_native_review_alone_stops_at_the_last_pass() -> None:
    review = _alone([BUG], [BUG], fixed=True)
    review.max_passes = 2

    assert review.next_step() == CAP
    with pytest.raises(ReviewError, match="--extra"):
        review.record_native(NEXT, BASE, HEAD, "now", [])
    review.record_native(NEXT, BASE, HEAD, "now", [], extra=True)
    assert review.next_step() == CLEAN


def test_a_reviewer_is_asked_for_after_passes_without_one() -> None:
    review = _alone([], mode="full")

    assert review.next_step() == AGAIN
    review.max_passes = 1
    assert review.next_step() == CAP
    review.record(HEAD, BASE, "now", [])
    assert (review.next_step(), review.blocking()) == (CLEAN, "")


def test_a_pass_with_a_reviewer_is_kept_as_every_version_reads_it() -> None:
    review = _alone([])
    review.record(HEAD, BASE, "now", [])

    alone, reviewed = review.to_json()["passes"]

    assert alone["alone"] is True
    assert "alone" not in reviewed
    read = of_comment(render(review, ADDRESSES))
    assert [p.alone for p in read.passes] == [True, False]


@pytest.mark.parametrize("lang", languages())
def test_the_comment_says_which_review_a_repository_does_without(lang: str) -> None:
    from pacenotes.templates import locale

    words = locale(lang)["review"]
    review = _alone([BUG])
    [panel] = [x for x in render(review, ADDRESSES, lang).splitlines() if "🔁" in x]
    assert words["native"] in panel
    assert words["fresh"] not in panel

    review.mode = "none"
    body = render(review, ADDRESSES, lang)

    assert review.next_step() == OFF
    assert f"> [!NOTE]\n> **{words['off']}** ·" in body
    assert words["clean"] not in body.split("<details", 1)[0]


def test_review_asks_for_the_native_review_alone_and_records_it(
    checkout: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configured(checkout, NATIVE_ALONE)
    _world(fake_gh, fake_git)
    fake_git.on("show", fails="not there")
    native = checkout / "native.json"
    native.write_text(json.dumps(FOUND), encoding="utf-8")

    assert main(["review", "7"]) == 0
    out = capsys.readouterr().out
    record = f"review 7 native FILE --commit {BASE}...{HEAD}`"
    options = "--include-nits --include-pre-existing"
    assert f'args "high {options} {BASE}...{HEAD}"' in out
    assert record in out
    assert "fresh context" not in out
    assert "brief" not in out

    at = ["--commit", f"{BASE}...{HEAD}"]
    assert main(["review", "7", "native", str(native), *at]) == 0
    out = capsys.readouterr().out
    assert "next: F1 (major): fix F1 --test TEST" in out
    posted = of_comment(fake_gh.body_files[0])
    assert posted.passes[0].alone
    assert posted.passes[0].native == 4
    assert [f.id for f in posted.findings] == ["F1", "F2", "F3", "F4"]


@pytest.mark.parametrize("alone", [True, False])
def test_the_next_native_pass_reads_the_fixes_alone(
    checkout: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    alone: bool,
) -> None:
    _configured(checkout, NATIVE_ALONE if alone else "review: {mode: full}\n")
    review = _alone([BUG], fixed=True)
    review.passes[0].head = FIX
    _world(fake_gh, fake_git, _comment(review))

    assert main(["review", "7"]) == 0

    out = capsys.readouterr().out
    if alone:
        assert f'args "medium {FIX}...{HEAD}"' in out
        assert f"native FILE --commit {FIX}...{HEAD}" in out
    else:
        assert f"--include-nits --include-pre-existing {BASE}...{HEAD}" in out
        assert f"brief FILE --commit {BASE}...{HEAD}" in out


@pytest.mark.parametrize("text", ["", NO_REVIEW])
def test_a_native_pass_is_recorded_only_where_the_repository_says_so(
    checkout: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    text: str,
) -> None:
    _configured(checkout, text)
    _world(fake_gh, fake_git)
    native = checkout / "native.json"
    native.write_text("[]", encoding="utf-8")

    at = ["--commit", f"{BASE}...{HEAD}"]
    assert main(["review", "7", "native", str(native), *at]) == 1

    assert "review.mode is" in capsys.readouterr().err
    assert fake_gh.body_files == []


def test_a_pass_with_a_reviewer_reads_the_whole_branch_after_native_ones(
    checkout: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configured(checkout, NATIVE_ALONE)
    review = _alone([])
    review.passes[0].head = FIX
    _world(fake_gh, fake_git, _comment(review))
    native = checkout / "native.json"
    native.write_text("[]", encoding="utf-8")
    brief = ["review", "7", "brief", str(native), "--commit"]

    assert main([*brief, f"{FIX}...{HEAD}"]) == 1
    assert f"on `{BASE}...{HEAD}`" in capsys.readouterr().err
    assert main([*brief, f"{BASE}...{HEAD}"]) == 0

    task = capsys.readouterr().out
    assert f"To review now: `git diff {BASE}...{HEAD}`" in task
    assert "in what is to review now: correctness bugs it adds" in task


def test_review_says_none_comes_next_once_turned_off(
    checkout: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configured(checkout, NO_REVIEW)
    review = _alone([NIT])
    _world(fake_gh, fake_git, _comment(review))

    assert main(["review", "7"]) == 0
    out = capsys.readouterr().out
    assert "review: Turned off by the configuration, 1 finding open: F1." in out
    assert "next: none, the review is turned off by the configuration" in out
    assert main(["review", "7", "--json"]) == 0
    found = json.loads(capsys.readouterr().out)
    assert (found["next"], found["blocking"]) == ("off", "")
