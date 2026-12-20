"""`prerelease`: what the next release ships, read from the checkout and the host."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pacenotes import git
from pacenotes.acceptance import DEFERRED, PENDING, VERIFIED, Criterion, render
from pacenotes.cli import main
from tests.conftest import FakeGh

REPO = "https://github.com/o/r"
AUTHOR = ["-c", "user.name=t", "-c", "user.email=t@t"]

pytestmark = pytest.mark.spawns


def _commit(root: Path, told: str) -> str:
    (root / "f.txt").write_text(told, encoding="utf-8")
    git.run(["add", "f.txt"], root)
    git.run([*AUTHOR, "commit", "--quiet", "--no-verify", "-m", told], root)
    return git.head(root)


def _repository(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_gh: FakeGh
) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    git.run(["init", "--quiet", "--initial-branch", "develop"], root)
    monkeypatch.chdir(root)
    fake_gh.on("repo", "view", returns={"nameWithOwner": "o/r", "url": REPO})
    fake_gh.on("api", returns={"default_branch": "develop"})
    fake_gh.on("pr", "list", returns=[])
    return root


def _tag(root: Path, name: str) -> None:
    git.run(["tag", name], root)


def _shipped(capsys: pytest.CaptureFixture[str], *args: str) -> dict[str, object]:
    assert main(["prerelease", "--json", *args]) == 0
    found: dict[str, object] = json.loads(capsys.readouterr().out)
    return found


def _subjects(found: dict[str, object]) -> list[str]:
    commits = found["commits"]
    assert isinstance(commits, list)
    return [c["subject"] for c in commits]


def test_the_range_starts_at_the_highest_release_by_version(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _repository(tmp_path, monkeypatch, fake_gh)
    _commit(root, "one")
    _tag(root, "v1.9.0")
    ten = _commit(root, "two")
    _tag(root, "v1.10.0")
    _commit(root, "three")
    _tag(root, "v2.0.0-rc.1")
    end = _commit(root, "four")

    found = _shipped(capsys)

    assert (found["start"], found["end"]) == (ten, end)
    assert found["since"] == "the release v1.10.0"
    assert _subjects(found) == ["four", "three"]
    assert found["native_review"] == (
        f'the `code-review` skill, args "medium {ten}...{end}"'
    )
    assert found["at_head"] is True


def test_the_range_starts_where_since_says(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _repository(tmp_path, monkeypatch, fake_gh)
    first = _commit(root, "one")
    _tag(root, "v1.0.0")
    _commit(root, "two")
    git.run(["branch", "main", first], root)
    _commit(root, "three")

    found = _shipped(capsys, "--since", "main")

    assert found["start"] == first
    assert f"{first}...{git.head(root)}" in str(found["native_review"])
    assert _subjects(found) == ["three", "two"]


def test_with_no_release_the_whole_history_is_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _repository(tmp_path, monkeypatch, fake_gh)
    first = _commit(root, "one")
    _tag(root, "v1.0.0-beta.1")
    end = _commit(root, "two")

    assert main(["prerelease"]) == 0

    out = capsys.readouterr().out
    assert "since the first commit: no release tag, the whole history" in out
    assert f"`{end}`" in out
    assert "  " + first[:12] + " one" in out


def test_nothing_merged_since_the_release_is_nothing_to_review(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _repository(tmp_path, monkeypatch, fake_gh)
    _commit(root, "one")
    _tag(root, "v1.0.0")

    assert main(["prerelease"]) == 0

    out = capsys.readouterr().out
    assert out == "Nothing to review: develop has no commit since the release v1.0.0.\n"
    assert not any(call[:2] == ["pr", "list"] for call in fake_gh.calls)


def _pull(number: int, commit: str, closes: list[int], merged_at: str) -> object:
    return {
        "number": number,
        "url": f"{REPO}/pull/{number}",
        "state": "MERGED",
        "mergedAt": merged_at,
        "baseRefName": "develop",
        "headRefName": f"branch-{number}",
        "body": "",
        "closingIssuesReferences": [
            {"number": n, "url": f"{REPO}/issues/{n}"} for n in closes
        ],
        "mergeCommit": {"oid": commit} if commit else None,
    }


def _issue(fake_gh: FakeGh, number: int, *criteria: Criterion) -> None:
    written = render(list(criteria))
    body = f"<!-- pacenotes:section acceptance -->\n### Acceptance\n\n{written}\n"
    fake_gh.on(
        "issue",
        "view",
        str(number),
        returns={
            "number": number,
            "title": f"Issue {number}",
            "url": f"{REPO}/issues/{number}",
            "state": "CLOSED",
            "body": body,
            "labels": [],
            "comments": [],
        },
    )


def test_the_change_requests_merged_in_the_range_and_their_issues(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _repository(tmp_path, monkeypatch, fake_gh)
    before = _commit(root, "one")
    _tag(root, "v1.0.0")
    inside = _commit(root, "two")
    git.run(["branch", "aside", before], root)
    git.run(["switch", "--quiet", "aside"], root)
    elsewhere = _commit(root, "elsewhere")
    git.run(["switch", "--quiet", "develop"], root)
    fake_gh.on(
        "pr",
        "list",
        "--base",
        "develop",
        returns=[
            _pull(9, inside, [7], "2999-01-01T00:00:00Z"),
            _pull(8, before, [6], "2999-01-01T00:00:00Z"),
            _pull(10, elsewhere, [5], "2999-01-01T00:00:00Z"),
            _pull(11, "", [4], "2000-01-01T00:00:00Z"),
            _pull(12, "f" * 40, [3], "2999-01-01T00:00:00Z"),
        ],
    )
    _issue(
        fake_gh,
        7,
        Criterion("AC-1", "When a, then b.", VERIFIED, "tests/t.py::test_a"),
        Criterion("AC-2", "When c, then d.", DEFERRED, "in production, a day after"),
        Criterion("AC-3", "When e, then f.", PENDING),
    )
    _issue(fake_gh, 3)

    found = _shipped(capsys)

    requests = found["change_requests"]
    assert isinstance(requests, list)
    assert [r["number"] for r in requests] == [9, 12]
    issues = found["issues"]
    assert isinstance(issues, list)
    assert [i["number"] for i in issues] == [3, 7]
    statuses = [(c["id"], c["status"], c["note"]) for c in issues[1]["criteria"]]
    assert statuses == [
        ("AC-1", VERIFIED, "tests/t.py::test_a"),
        ("AC-2", DEFERRED, "in production, a day after"),
        ("AC-3", PENDING, ""),
    ]
    assert fake_gh.calls[-3][:6] == [
        "pr",
        "list",
        "--base",
        "develop",
        "--state",
        "merged",
    ]


def test_the_report_lists_the_criteria_left_to_check(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _repository(tmp_path, monkeypatch, fake_gh)
    _commit(root, "one")
    _tag(root, "v1.0.0")
    inside = _commit(root, "two")
    fake_gh.on(
        "pr", "list", "--base", returns=[_pull(9, inside, [7], "2999-01-01T00:00:00Z")]
    )
    _issue(
        fake_gh,
        7,
        Criterion("AC-1", "When a, then b.", VERIFIED, "tests/t.py::test_a"),
        Criterion("AC-2", "When c, then d.", DEFERRED, "in production, a day after"),
        Criterion("AC-3", "When e, then f.", PENDING),
    )

    assert main(["prerelease"]) == 0

    out = capsys.readouterr().out
    assert "  PR #9 branch-9, closes #7\n" in out
    assert "#7 Issue 7 (closed): 1 verified, 1 deferred, 1 pending\n" in out
    assert "  AC-2 deferred: When c, then d. (in production, a day after)\n" in out
    assert "  AC-3 pending: When e, then f.\n" in out
    assert "AC-1" not in out


@pytest.mark.parametrize(
    ("configured", "named"),
    [
        ("", 'the `code-review` skill, args "medium '),
        (
            "prerelease: {native: {level: high, model: haiku}}\n",
            'the `code-review` skill, args "high ',
        ),
    ],
    ids=["unset", "set"],
)
def test_the_native_review_takes_the_level_and_model_configured(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    configured: str,
    named: str,
) -> None:
    root = _repository(tmp_path, monkeypatch, fake_gh)
    if configured:
        path = tmp_path / "home" / ".pacenotes" / "config.yaml"
        path.parent.mkdir(parents=True)
        path.write_text(configured, encoding="utf-8")
    _commit(root, "one")
    _tag(root, "v1.0.0")
    _commit(root, "two")

    native = str(_shipped(capsys)["native_review"])

    assert native.startswith(named)
    assert ("with model haiku" in native) == bool(configured)


def test_under_codex_the_native_review_reads_the_range_from_its_start(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _repository(tmp_path, monkeypatch, fake_gh)
    start = _commit(root, "one")
    _tag(root, "v1.0.0")
    _commit(root, "two")

    assert main(["--assistant", "codex", "prerelease", "--json"]) == 0

    native = json.loads(capsys.readouterr().out)["native_review"]
    assert native == (
        f'`codex review --base {start} -c model_reasoning_effort="medium"`'
    )


def test_a_checkout_off_the_head_is_said(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _repository(tmp_path, monkeypatch, fake_gh)
    _commit(root, "one")
    _tag(root, "v1.0.0")
    _commit(root, "two")
    git.run(["switch", "--quiet", "--detach", "v1.0.0"], root)

    assert main(["prerelease"]) == 0

    assert "this checkout is not at develop's head" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("released", "asked", "merged"),
    [
        ("2026-02-01T00:30:00+01:00", "2026-01-31", "2026-01-31T23:45:00Z"),
        ("2026-01-31T23:30:00-05:00", "2026-02-01", "2026-02-01T05:00:00Z"),
        ("2026-02-01T12:00:00Z", "2026-02-01", "2026-02-01T12:30:00Z"),
    ],
)
def test_the_host_is_asked_from_the_day_the_range_starts_in_utc(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    released: str,
    asked: str,
    merged: str,
) -> None:
    root = _repository(tmp_path, monkeypatch, fake_gh)
    monkeypatch.setenv("GIT_COMMITTER_DATE", released)
    _commit(root, "one")
    _tag(root, "v1.0.0")
    monkeypatch.delenv("GIT_COMMITTER_DATE")
    _commit(root, "two")
    fake_gh.on("pr", "list", "--base", returns=[_pull(9, "", [], merged)])

    found = _shipped(capsys)

    listed = next(
        call for call in fake_gh.calls if call[:3] == ["pr", "list", "--base"]
    )
    assert f"merged:>={asked}" in listed
    requests = found["change_requests"]
    assert isinstance(requests, list)
    assert [r["number"] for r in requests] == [9]


def test_with_no_release_the_review_starts_at_the_root_whatever_the_dates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _repository(tmp_path, monkeypatch, fake_gh)
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-02-01T12:00:00Z")
    _commit(root, "one")
    git.run(["switch", "--quiet", "-c", "aside"], root)
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2020-01-01T12:00:00Z")
    (root / "g.txt").write_text("older", encoding="utf-8")
    git.run(["add", "g.txt"], root)
    git.run([*AUTHOR, "commit", "--quiet", "--no-verify", "-m", "older"], root)
    git.run(["switch", "--quiet", "develop"], root)
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-02-02T12:00:00Z")
    _commit(root, "two")
    git.run([*AUTHOR, "merge", "--quiet", "--no-edit", "--no-verify", "aside"], root)

    found = _shipped(capsys)

    span = str(found["native_review"]).split('"')[1].split()[-1]
    assert git.run(["diff", "--name-only", span], root).split() == ["f.txt", "g.txt"]


def test_a_local_tag_origin_moved_leaves_the_local_tags_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _repository(tmp_path, monkeypatch, fake_gh)
    first = _commit(root, "one")
    _tag(root, "v1.0.0")
    _commit(root, "two")
    origin = tmp_path / "origin.git"
    git.run(["clone", "--quiet", "--bare", str(root), str(origin)], tmp_path)
    git.run(["remote", "add", "origin", str(origin)], root)
    git.run(["fetch", "--quiet", "origin"], root)
    git.run(["tag", "--force", "v1.0.0", "develop"], origin)

    assert main(["prerelease", "--json"]) == 0

    out, err = capsys.readouterr()
    assert json.loads(out)["start"] == first
    assert "origin's tags were not fetched" in err


def test_tags_with_and_without_v_are_ordered_as_versions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _repository(tmp_path, monkeypatch, fake_gh)
    _commit(root, "one")
    _tag(root, "v1.9.0")
    two = _commit(root, "two")
    _tag(root, "2.0.0")
    _commit(root, "three")
    _tag(root, "v1.10.0-rc.1")
    _commit(root, "four")

    found = _shipped(capsys)

    assert (found["start"], found["since"]) == (two, "the release 2.0.0")


def test_reading_the_range_changes_nothing_on_the_host_nor_in_the_checkout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _repository(tmp_path, monkeypatch, fake_gh)
    _commit(root, "one")
    _tag(root, "v1.0.0")
    inside = _commit(root, "two")
    fake_gh.on(
        "pr", "list", "--base", returns=[_pull(9, inside, [7], "2999-01-01T00:00:00Z")]
    )
    _issue(fake_gh, 7, Criterion("AC-1", "When a, then b.", PENDING))
    refs = git.run(["show-ref"], root)

    assert main(["prerelease"]) == 0

    asked = {tuple(call[:2]) for call in fake_gh.calls}
    assert asked <= {
        ("repo", "view"),
        ("api", "repos/o/r"),
        ("pr", "list"),
        ("issue", "view"),
    }
    assert git.run(["status", "--porcelain"], root) == ""
    assert git.run(["show-ref"], root) == refs


@pytest.mark.parametrize("assistant", ["codex", "claude"])
@pytest.mark.parametrize("more", [False, True])
def test_first_review_includes_the_initial_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    assistant: str,
    more: bool,
) -> None:
    root = _repository(tmp_path, monkeypatch, fake_gh)
    (root / "initial").write_text("kept")
    git.run(["add", "initial"], root)
    _commit(root, "first")
    if more:
        _commit(root, "second")
    refs = git.run(["show-ref"], root)
    (root / "initial").write_text("pending")
    git.run(["add", "initial"], root)
    staged = git.run(["write-tree"], root)
    objects = git.run(["count-objects"], root)

    assert main(["--assistant", assistant, "prerelease", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert git.run(["count-objects"], root) == objects
    native = report["native_review"]
    if assistant == "codex":
        assert "--base" not in native
        span = native.split("git diff ")[1].split("'")[0]
    else:
        span = native.split('"')[1].split()[-1]
    assert git.run(["diff", "--name-only", span], root).split() == ["f.txt", "initial"]
    assert span.endswith(".." + git.head(root))
    assert report["end"] == git.head(root)
    assert report["start"] is None
    assert git.run(["show-ref"], root) == refs
    assert git.run(["write-tree"], root) == staged
    assert (root / "initial").read_text() == "pending"


@pytest.mark.parametrize("count", [999, 1000])
def test_github_search_limit_prevents_a_partial_report(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    count: int,
) -> None:
    root = _repository(tmp_path, monkeypatch, fake_gh)
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-02-01T12:00:00Z")
    _commit(root, "first")
    numbers = range(1, count + 1)
    pulls = [_pull(n, "", [], "2026-02-01T12:01:00Z") for n in numbers]
    fake_gh.on("pr", "list", "--base", returns=pulls)

    status = main(["prerelease", "--json"])
    out, err = capsys.readouterr()
    if count == 1000:
        assert status != 0
        assert not out
        assert "incomplete" in err
        assert "1000" in err
        assert "--since" in err
    else:
        assert status == 0
        assert [p["number"] for p in json.loads(out)["change_requests"]] == list(
            numbers
        )


@pytest.mark.parametrize("topology", ["divergent", "merge", "fast-forward"])
def test_a_release_only_commit_does_not_hide_earlier_merges_on_develop(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    topology: str,
) -> None:
    root = _repository(tmp_path, monkeypatch, fake_gh)
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-01-01T12:00:00Z")
    shared = _commit(root, "shared")
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-01-02T12:00:00Z")
    inside = _commit(root, "on develop")
    git.run(["switch", "-c", "main", shared], root)
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-01-03T12:00:00Z")
    released = _commit(root, "release only")
    merged_back = topology != "divergent"
    if merged_back:
        git.run(
            ["switch", "-c", "integrate", "develop" if topology == "merge" else "main"],
            root,
        )
        monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-01-04T12:00:00Z")
        other = "main" if topology == "merge" else "develop"
        git.run([*AUTHOR, "merge", "-s", "ours", "-m", "back", other], root)
        git.run(["switch", "develop"], root)
        git.run(["merge", "--ff-only", "integrate"], root)
    fake_gh.on(
        "pr",
        "list",
        "--base",
        "develop",
        "--state",
        "merged",
        "--search",
        "merged:2026-01-02..2026-01-02" if merged_back else "merged:>=2026-01-01",
        returns=[
            _pull(8, shared, [6], "2026-01-01T12:01:00Z"),
            _pull(9, inside, [7], "2026-01-02T12:00:00Z"),
            _pull(11, released, [], "2026-01-03T12:00:00Z"),
            _pull(12, "", [], "2026-01-02T18:00:00Z"),
        ],
    )
    _issue(fake_gh, 7, Criterion("AC-1", "When a, then b.", DEFERRED, "after release"))

    found = _shipped(capsys, "--since", "main")

    assert found["start"] == released
    end = git.head(root) if merged_back else inside
    assert f"{released}...{end}" in str(found["native_review"])
    assert _subjects(found) == (
        ["back", "on develop"] if merged_back else ["on develop"]
    )
    requests, issues = found["change_requests"], found["issues"]
    assert isinstance(requests, list)
    assert isinstance(issues, list)
    assert [r["number"] for r in requests] == [9]
    assert [i["number"] for i in issues] == [7]
    assert issues[0]["criteria"][0]["status"] == DEFERRED


def _shared_hotfix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_gh: FakeGh, release_day: str
) -> tuple[str, str]:
    root = _repository(tmp_path, monkeypatch, fake_gh)
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-01-01T12:00:00Z")
    shared = _commit(root, "shared")
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-01-02T12:00:00Z")
    inside = _commit(root, "on develop")
    git.run(["switch", "-c", "main", shared], root)
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-01-03T12:00:00Z")
    hotfix = _commit(root, "hotfix")
    monkeypatch.setenv("GIT_COMMITTER_DATE", f"2026-01-{release_day}T13:00:00Z")
    _commit(root, "release only")
    git.run(["switch", "develop"], root)
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-01-04T12:00:00Z")
    git.run([*AUTHOR, "merge", "-s", "ours", "--no-edit", hotfix], root)
    return inside, hotfix


@pytest.mark.parametrize("release_day", ["01", "05"])
def test_a_shared_hotfix_can_be_newer_than_an_unreleased_merge(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    release_day: str,
) -> None:
    inside, hotfix = _shared_hotfix(tmp_path, monkeypatch, fake_gh, release_day)
    fake_gh.on(
        "pr",
        "list",
        "--base",
        "develop",
        "--state",
        "merged",
        "--search",
        "merged:>=2026-01-01",
        returns=[
            _pull(8, hotfix, [6], "2026-01-03T12:00:00Z"),
            _pull(9, inside, [7], "2026-01-02T12:00:00Z"),
        ],
    )
    _issue(fake_gh, 7)

    found = _shipped(capsys, "--since", "main")

    requests, issues = found["change_requests"], found["issues"]
    assert isinstance(requests, list)
    assert isinstance(issues, list)
    assert [r["number"] for r in requests] == [9]
    assert [i["number"] for i in issues] == [7]


@pytest.mark.parametrize(
    ("day", "commit", "merged", "included"),
    [
        ("01", "", "2026-01-02T13:00:00Z", True),
        ("05", "", "2026-01-02T13:00:00Z", False),
        ("01", "", "2026-01-03T12:01:00Z", True),
        ("05", "", "2026-01-03T12:01:00Z", False),
        ("05", "", "2026-01-06T12:00:00Z", True),
        ("05", "f" * 40, "2026-01-05T13:00:00Z", False),
        ("05", "f" * 40, "2026-01-05T13:00:01Z", True),
    ],
)
def test_unknown_merges_keep_the_explicit_date_fallback_on_divergent_branches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    day: str,
    commit: str,
    merged: str,
    included: bool,
) -> None:
    inside, _ = _shared_hotfix(tmp_path, monkeypatch, fake_gh, day)
    fake_gh.on(
        "pr",
        "list",
        "--base",
        returns=[_pull(9, inside, [], merged), _pull(7, commit, [6], merged)],
    )
    _issue(fake_gh, 6, Criterion("AC-1", "When a, then b.", PENDING))

    assert main(["prerelease", "--since", "main", "--json"]) == 0
    output = capsys.readouterr()
    assert "PR #7" in output.err
    assert ("included by date" if included else "excluded by date") in output.err
    assert "PR #9" not in output.err
    found = json.loads(output.out)
    requests, issues = found["change_requests"], found["issues"]
    assert isinstance(requests, list)
    assert isinstance(issues, list)
    assert [r["number"] for r in requests] == ([7, 9] if included else [9])
    assert [i["number"] for i in issues] == ([6] if included else [])
    if included:
        assert issues[0]["criteria"][0]["id"] == "AC-1"


def test_a_shallow_release_tip_cannot_prove_which_merges_are_shared(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _, hotfix = _shared_hotfix(tmp_path, monkeypatch, fake_gh, "05")
    root = Path.cwd()
    (root / ".git/shallow").write_text(git.resolve("main", root) + "\n")
    fake_gh.on(
        "pr", "list", "--base", returns=[_pull(8, hotfix, [], "2026-01-03T12:01:00Z")]
    )

    assert main(["prerelease", "--since", "main", "--json"]) == 1
    out = capsys.readouterr()
    assert not out.out
    assert "shallow" in out.err


def test_a_shallow_clone_cannot_masquerade_as_a_first_release(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _repository(tmp_path, monkeypatch, fake_gh)
    _commit(root, "released")
    _tag(root, "v1.0.0")
    boundary = _commit(root, "boundary")
    _commit(root, "tip")
    clone = tmp_path / "clone"
    git.run(["clone", "--depth=2", root.as_uri(), str(clone)], root)
    monkeypatch.chdir(clone)

    assert main(["prerelease", "--json"]) == 1
    out = capsys.readouterr()
    assert not out.out
    assert "shallow" in out.err
    assert "full history" in out.err

    bounded = _shipped(capsys, "--since", boundary)
    assert bounded["start"] == boundary
    assert _subjects(bounded) == ["tip"]


def test_a_shallow_root_with_no_hidden_parents_allows_the_first_release(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _repository(tmp_path, monkeypatch, fake_gh)
    _commit(root, "first")
    _commit(root, "tip")
    clone = tmp_path / "clone"
    git.run(["clone", "--depth=2", root.as_uri(), str(clone)], root)
    monkeypatch.chdir(clone)

    assert _subjects(_shipped(capsys)) == ["tip", "first"]


def test_shallow_history_can_hide_a_higher_release_tag(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _repository(tmp_path, monkeypatch, fake_gh)
    _commit(root, "first")
    _tag(root, "v2.0.0")
    _commit(root, "boundary")
    _tag(root, "v1.0.0")
    _commit(root, "tip")
    clone = tmp_path / "clone"
    git.run(["clone", "--depth=2", root.as_uri(), str(clone)], root)
    monkeypatch.chdir(clone)

    assert main(["prerelease", "--json"]) == 1
    out = capsys.readouterr()
    assert not out.out
    assert "shallow" in out.err
    assert _subjects(_shipped(capsys, "--since", "v1.0.0")) == ["tip"]


@pytest.mark.parametrize("assistant", ["codex", "claude"])
@pytest.mark.parametrize("output", [[], ["--json"]])
def test_unrelated_baselines_stop_before_a_review(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    assistant: str,
    output: list[str],
) -> None:
    root = _repository(tmp_path, monkeypatch, fake_gh)
    _commit(root, "develop only")
    git.run(["switch", "--orphan", "release"], root)
    _commit(root, "unrelated release")
    args = ["--assistant", assistant, "prerelease", "--since", "release", *output]

    assert main(args) == 1
    out = capsys.readouterr()
    assert not out.out
    assert "common ancestor" in out.err
    assert "--since" in out.err
    assert "full history" in out.err


@pytest.mark.parametrize(
    ("reverse", "capped"),
    [(False, None), (True, None), (False, "prior"), (False, "recent")],
)
def test_old_topic_history_keeps_the_release_search_separate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    reverse: bool,
    capped: str | None,
) -> None:
    root = _repository(tmp_path, monkeypatch, fake_gh)
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-01-01T12:00:00Z")
    _commit(root, "shared")
    git.run(["switch", "-c", "topic"], root)
    _commit(root, "old topic")
    git.run(["switch", "develop"], root)
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-06-01T12:00:00Z")
    _commit(root, "released")
    _tag(root, "v1.0.0")
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-06-02T12:00:00Z")
    if reverse:
        git.run(["switch", "topic"], root)
    other = "develop" if reverse else "topic"
    git.run([*AUTHOR, "merge", "-s", "ours", "-m", "merged", other], root)
    if reverse:
        git.run(["switch", "develop"], root)
        git.run(["merge", "--ff-only", "topic"], root)
    prior = [_pull(n, "", [], "2026-01-01T12:01:00Z") for n in range(1, 1000)]
    recent = [_pull(1000, git.head(root), [], "2026-06-02T12:00:00Z")]
    if capped == "prior":
        prior.append(_pull(1001, "", [], "2026-01-02T12:01:00Z"))
    elif capped == "recent":
        recent.extend(
            _pull(n, "", [], "2026-06-02T12:00:00Z") for n in range(1001, 2000)
        )
    query = ["pr", "list", "--base", "develop", "--state", "merged", "--search"]
    fake_gh.on(*query, "merged:>=2026-01-01", returns=prior + recent)
    fake_gh.on(*query, "merged:2026-01-01..2026-05-31", returns=prior)
    fake_gh.on(*query, "merged:>=2026-06-01", returns=recent)

    if capped:
        assert main(["prerelease", "--json"]) != 0
        out, err = capsys.readouterr()
        assert not out
        assert "incomplete" in err
        assert "1000" in err
        return

    found = _shipped(capsys)
    requests = found["change_requests"]
    assert isinstance(requests, list)
    assert [r["number"] for r in requests] == [1000]
    assert any("merged:2026-01-01..2026-05-31" in call for call in fake_gh.calls)
