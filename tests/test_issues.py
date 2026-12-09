from __future__ import annotations

from pacenotes.issues import Issue, ranked, with_status
from tests.conftest import issue


def _numbers(issues: list[Issue]) -> list[int]:
    return [i.number for i in issues]


def _issues(*items: dict[str, object]) -> list[Issue]:
    return [Issue.from_gh(item) for item in items]


def test_an_issue_reads_its_status_priority_kind_and_size_from_its_labels() -> None:
    found = Issue.from_gh(issue(3, "area:ui", "size:M", "bug", "P2", "status:ready"))

    assert (found.status, found.priority, found.kind, found.size) == (
        "ready",
        "P2",
        "bug",
        "M",
    )


def test_an_issue_without_labels_has_none_of_them() -> None:
    found = Issue.from_gh(issue(3))

    assert (found.status, found.priority, found.kind, found.size) == (
        None,
        None,
        None,
        None,
    )


def test_ready_issues_come_before_those_to_refine_whatever_their_priority() -> None:
    issues = _issues(issue(1, "P1", "status:refine"), issue(2, "P3", "status:ready"))

    assert _numbers(ranked(issues)) == [2, 1]


def test_an_issue_without_status_ranks_as_one_to_refine() -> None:
    issues = _issues(issue(1, "P2"), issue(2, "P1", "status:refine"))

    assert _numbers(ranked(issues)) == [2, 1]


def test_sizes_rank_from_the_smallest_to_the_largest_then_unsized() -> None:
    issues = _issues(
        issue(1, "size:XL"),
        issue(2),
        issue(3, "size:M"),
        issue(4, "size:XS"),
        issue(5, "size:L"),
        issue(6, "size:S"),
    )

    assert _numbers(ranked(issues)) == [4, 6, 3, 5, 1, 2]


def test_an_issue_without_a_type_reads_its_kind_from_github_defaults() -> None:
    assert Issue.from_gh(issue(1, "enhancement")).kind == "feature"
    assert Issue.from_gh(issue(2, "type:tech", "bug")).kind == "tech"
    assert Issue.from_gh(issue(3, "question")).kind is None


def test_then_priority_then_bugs_then_size_then_age() -> None:
    issues = _issues(
        issue(1, "P2", "type:feature", "size:S"),
        issue(2, "P1", "type:feature", "size:L"),
        issue(3, "P2", "type:bug", "size:L"),
        issue(4, "P2", "type:feature", "size:M"),
        issue(5, "P2", "type:feature", "size:S"),
        issue(6),
    )

    assert _numbers(ranked(issues)) == [2, 3, 1, 5, 4, 6]


def test_issues_being_built_or_blocked_are_not_to_take() -> None:
    issues = _issues(
        issue(1, "status:doing", "P1"),
        issue(2, "status:blocked", "P1"),
        issue(3, "P3"),
    )

    assert _numbers(ranked(issues)) == [3]
    assert _numbers(with_status(issues, "doing")) == [1]
    assert _numbers(with_status(issues, "blocked")) == [2]
