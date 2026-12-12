"""`pacenotes branch` names an issue's branch and worktree after its kind, its number
and a few words, and changes nothing."""

from __future__ import annotations

import pytest

from pacenotes.cli import main

from .conftest import FakeGh, FakeGit

FIELDS = "number,title,labels,url,closedByPullRequestsReferences"


@pytest.fixture(autouse=True)
def checkout(fake_git: FakeGit) -> FakeGit:
    fake_git.on(
        "for-each-ref",
        returns="refs/heads/develop\nrefs/remotes/origin/HEAD\nrefs/remotes/origin/develop\n",
    )
    return fake_git


def _issue(
    fake_gh: FakeGh, title: str, *labels: str, pulls: tuple[int, ...] = ()
) -> None:
    fake_gh.on(
        "issue",
        "view",
        returns={
            "number": 23,
            "title": title,
            "labels": [{"name": label} for label in labels],
            "url": "https://github.com/o/r/issues/23",
            "closedByPullRequestsReferences": [
                {"number": n, "url": f"https://github.com/o/r/pull/{n}"} for n in pulls
            ],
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
    assert fake_gh.calls == [["issue", "view", "23", "--json", FIELDS]]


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


def _pull(fake_gh: FakeGh, state: str, head: str, fork: bool = False) -> None:
    fake_gh.on(
        "pr",
        "view",
        returns={
            "number": 9,
            "url": "https://github.com/o/r/pull/9",
            "state": state,
            "mergedAt": "2026-12-01T00:00:00Z" if state == "MERGED" else None,
            "headRefName": head,
            "isCrossRepository": fork,
            "baseRefName": "develop",
        },
    )


@pytest.mark.parametrize(
    ("numbers", "head"),
    [
        (["23"], "feat-23-review-two-steps"),
        (["23"], "feature/23-the-repositorys-own-rule"),
    ],
)
def test_an_issue_with_an_open_pull_request_goes_on_with_its_branch(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str], numbers: list[str], head: str
) -> None:
    _issue(fake_gh, "Other words", pulls=(9,))
    _pull(fake_gh, "OPEN", head)

    assert main(["branch", *numbers, "--desc", "other words"]) == 0

    out, err = capsys.readouterr()
    assert out == f"{head}\n"
    assert "open pull request #9: its work goes on there" in err


@pytest.mark.parametrize("state", ["MERGED", "CLOSED"])
def test_an_issue_whose_pull_request_is_done_gets_a_new_name(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str], state: str
) -> None:
    _issue(fake_gh, "Again", "type:bug", pulls=(9,))
    _pull(fake_gh, state, "bug-23-first-try")

    assert _named(capsys, "23") == "bug-23-again\n"


def test_an_open_pull_request_from_a_fork_is_refused(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _issue(fake_gh, "Fork", "type:feature", pulls=(9,))
    _pull(fake_gh, "OPEN", "patch-1", fork=True)

    assert main(["branch", "23"]) == 1

    out, err = capsys.readouterr()
    assert out == ""
    assert "pull request #9 is on a fork's branch" in err


def test_only_an_open_pull_request_linked_to_the_issue_is_read(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _issue(fake_gh, "Fresh", "type:feature", pulls=(9,))
    _pull(fake_gh, "OPEN", "feat-23-review")

    assert main(["branch", "23"]) == 0

    assert [call[:3] for call in fake_gh.calls] == [
        ["issue", "view", "23"],
        ["pr", "view", "9"],
    ]


def test_a_pull_request_of_another_repository_is_not_the_issues(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _issue(fake_gh, "Fresh", "type:feature")
    item = fake_gh.answers[("issue", "view")]
    item["closedByPullRequestsReferences"] = [
        {"number": 9, "url": "https://github.com/other/r/pull/9"}
    ]
    _pull(fake_gh, "OPEN", "their-branch")

    assert _named(capsys, "23") == "feat-23-fresh\n"


def test_of_two_open_pull_requests_the_newest_is_the_issues(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _issue(fake_gh, "Fresh", "type:feature", pulls=(12, 9))
    for number, head in ((9, "feat-23-old"), (12, "feat-23-new")):
        fake_gh.on(
            "pr",
            "view",
            str(number),
            returns={"number": number, "state": "OPEN", "headRefName": head},
        )

    assert main(["branch", "23"]) == 0
    assert capsys.readouterr().out == "feat-23-new\n"


def test_the_pull_requests_are_read_in_the_repository_given(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _issue(fake_gh, "Fresh", "type:feature", pulls=(9,))
    _pull(fake_gh, "OPEN", "feat-23-review")

    assert main(["branch", "23", "--repo", "o/r"]) == 0

    assert all(call[-2:] == ["--repo", "o/r"] for call in fake_gh.calls)


def test_no_branch_is_taken_for_the_issues_without_an_open_pull_request(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _issue(fake_gh, "Fresh", "type:feature")

    assert main(["branch", "23"]) == 0

    out, err = capsys.readouterr()
    assert (out, err) == ("feat-23-fresh\n", "")
    assert fake_git.calls == [
        [
            "for-each-ref",
            "--format=%(refname)",
            "refs/heads",
            "refs/remotes/origin",
        ]
    ]


@pytest.mark.parametrize(
    "listed",
    [
        "refs/heads/feat-23-review-loop",
        "refs/remotes/origin/feat-23-review-loop",
        "refs/heads/worktree-feat-23-review-loop",
        "refs/heads/feat-23",
        "refs/heads/bug-23-relabelled-since",
    ],
)
def test_branches_named_for_the_issue_without_a_pull_request_are_left_to_the_user(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str], listed: str
) -> None:
    _issue(fake_gh, "Fresh", "type:feature")
    fake_git.on("for-each-ref", returns=f"refs/heads/develop\n{listed}\n")

    assert main(["branch", "23", "--desc", "other words"]) == 1

    out, err = capsys.readouterr()
    assert out == ""
    assert (
        f"#23 has no open pull request, but branches named for it: "
        f"{listed.split('/')[-1]}; whether their work goes on is yours to tell"
    ) in err


def test_the_branches_of_other_issues_are_not_the_issues(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _issue(fake_gh, "Fresh", "type:feature")
    others = ["feat-123-x", "feat-230", "bug-40-support-23", "old-feat-23", "docs-23"]
    listed = [f"refs/heads/{n}" for n in others] + ["refs/tags/feat-23-tagged"]
    fake_git.on("for-each-ref", returns="\n".join(listed) + "\n")

    assert _named(capsys, "23") == "feat-23-fresh\n"


def test_outside_a_checkout_the_new_name_is_given(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _issue(fake_gh, "Fresh", "type:feature")
    fake_git.on("for-each-ref", fails="not a git repository")

    assert _named(capsys, "23") == "feat-23-fresh\n"


def test_branches_whose_work_is_over_give_way_to_a_new_name(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _issue(fake_gh, "Again", "type:bug", pulls=(9,))
    _pull(fake_gh, "CLOSED", "bug-23-first-try")
    fake_git.on("for-each-ref", returns="refs/remotes/origin/bug-23-first-try\n")

    assert main(["branch", "23"]) == 1
    assert "(over: --new)" in capsys.readouterr().err

    assert _named(capsys, "23", "--new") == "bug-23-again\n"


@pytest.mark.parametrize("listed", ["bug-23-again", "worktree-bug-23-again"])
def test_a_new_name_a_branch_has_already_is_refused(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str], listed: str
) -> None:
    _issue(fake_gh, "Again", "type:bug")
    fake_git.on("for-each-ref", returns=f"refs/heads/{listed}\n")

    assert main(["branch", "23", "--new"]) == 1

    out, err = capsys.readouterr()
    assert out == ""
    assert "a branch is named bug-23-again already: other words" in err
