from __future__ import annotations

from pacenotes.github import issue_of
from pacenotes.issues import Issue, ranked, with_status
from tests.conftest import issue


def _numbers(issues: list[Issue]) -> list[int]:
    return [i.number for i in issues]


def _issues(*items: dict[str, object]) -> list[Issue]:
    return [issue_of(item) for item in items]


def test_an_issue_reads_its_status_priority_kind_and_size_from_its_labels() -> None:
    found = issue_of(
        issue(3, "area:ui", "size:M", "bug", "priority:medium", "status:ready")
    )

    assert (found.status, found.priority, found.kind, found.size) == (
        "ready",
        "medium",
        "bug",
        "M",
    )


def test_an_issue_without_labels_has_none_of_them() -> None:
    found = issue_of(issue(3))

    assert (found.status, found.priority, found.kind, found.size) == (
        None,
        None,
        None,
        None,
    )


def test_ready_issues_come_before_those_to_refine_whatever_their_priority() -> None:
    issues = _issues(
        issue(1, "priority:high", "status:refine"),
        issue(2, "priority:low", "status:ready"),
    )

    assert _numbers(ranked(issues)) == [2, 1]


def test_an_issue_without_status_ranks_as_one_to_refine() -> None:
    issues = _issues(
        issue(1, "priority:medium"), issue(2, "priority:high", "status:refine")
    )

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
    assert issue_of(issue(1, "enhancement")).kind == "feature"
    assert issue_of(issue(2, "type:tech", "bug")).kind == "tech"
    assert issue_of(issue(3, "question")).kind is None


def test_then_priority_then_bugs_then_size_then_age() -> None:
    issues = _issues(
        issue(1, "priority:medium", "type:feature", "size:S"),
        issue(2, "priority:high", "type:feature", "size:L"),
        issue(3, "priority:medium", "type:bug", "size:L"),
        issue(4, "priority:medium", "type:feature", "size:M"),
        issue(5, "priority:medium", "type:feature", "size:S"),
        issue(6),
    )

    assert _numbers(ranked(issues)) == [2, 3, 1, 5, 4, 6]


def test_issues_being_built_or_blocked_are_not_to_take() -> None:
    issues = _issues(
        issue(1, "status:doing", "priority:high"),
        issue(2, "status:blocked", "priority:high"),
        issue(3, "priority:low"),
    )

    assert _numbers(ranked(issues)) == [3]
    assert _numbers(with_status(issues, "doing")) == [1]
    assert _numbers(with_status(issues, "blocked")) == [2]


def _with_old(description: str, *labels: str) -> Issue:
    item = issue(1, *labels)
    item["labels"].append({"name": "P1", "description": description})
    return issue_of(item)


def test_a_priority_under_its_old_name_is_read() -> None:
    found = _with_old("Priority: now", "status:ready")

    assert found.priority == "high"
    assert found.labels == ("status:ready", "priority:high")


def test_a_priority_under_its_current_name_wins_over_an_old_one() -> None:
    found = _with_old("Priority: now", "priority:low")

    assert found.priority == "low"
    assert found.labels == ("priority:low",)


def test_a_label_of_the_repository_named_as_an_old_one_is_no_priority() -> None:
    found = _with_old("Phase 1")

    assert found.priority is None
    assert found.labels == ("P1",)
