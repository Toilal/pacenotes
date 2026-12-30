"""The commands of an issue's way from refined to merged: show, check --ready,
search, pr, merge."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pacenotes import sections
from pacenotes.cli import main
from pacenotes.commands.merge import CLOSE_WAIT, method
from pacenotes.description import closes, with_closes
from pacenotes.host import Settings
from pacenotes.sections import fill, parse, tick
from pacenotes.templates import render, split_meta

from .conftest import FakeGh, FakeGit, behind, clean_review, issue

FEATURE = split_meta(render("feature"))[1]
ACCEPTED = fill(
    FEATURE,
    {
        "acceptance": "- [x] <!-- pacenotes:ac AC-1 --> **AC-1** When x, then y.\n"
        "  proof: tests/test_x.py::test_y"
    },
)
NO_ACCEPTANCE = sections.render(
    parse(ACCEPTED)[0], [s for s in parse(ACCEPTED)[1] if s.id != "acceptance"]
)
REPO = {
    "default_branch": "develop",
    "allow_squash_merge": True,
    "allow_rebase_merge": True,
    "allow_merge_commit": True,
    "delete_branch_on_merge": False,
}


def _issue(*labels: str, body: str = FEATURE, comments: Any = ()) -> dict[str, Any]:
    return {
        **issue(7, *labels, title="Trips"),
        "state": "OPEN",
        "body": body,
        "comments": list(comments),
    }


def _comment(body: str, mine: bool = True, number: int = 123) -> dict[str, Any]:
    return {
        "author": {"login": "someone"},
        "body": body,
        "createdAt": "2026-12-01T10:00:00Z",
        "url": f"https://github.com/o/r/issues/7#issuecomment-{number}",
        "viewerDidAuthor": mine,
    }


# show


def test_show_reads_an_issue_without_its_hints(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_git.on("branch", fails="not a git repository")
    body = tick(
        fill(
            FEATURE,
            {
                "brief": "Riders see their trips.",
                "acceptance": "- [x] <!-- pacenotes:ac AC-1 --> **AC-1** When a, "
                "then b.\n  proof: tests/test_a.py",
            },
        ),
        ["context"],
    )
    fake_gh.on(
        "issue",
        "view",
        returns=_issue(
            "type:feature",
            "priority:medium",
            "size:M",
            "status:refine",
            "area:ui",
            body=body,
            comments=[_comment("A question?"), _comment("Settled.")],
        ),
    )

    assert main(["show", "7"]) == 0

    out = capsys.readouterr().out
    lines = out.splitlines()
    assert lines[0] == "#7 Trips (open)"
    assert lines[2] == "feature · priority:medium · size:M · refine · area:ui"
    assert lines[3] == "language: English (en)"
    assert lines[4].startswith("readiness 1/5, unticked: specs, acceptance")
    assert "empty: context, specs, screens" in out
    assert "Riders see their trips." in out
    assert "<!--" not in out
    assert "acceptance 1/1 verified" in out
    assert "AC-1 [verified] When a, then b.\n  proof: tests/test_a.py" in out
    assert "@someone 2026-12-01\nSettled." in out
    assert "A question?" in out
    assert len(out) < len(body) / 2


def test_show_leaves_the_comments_out_when_asked(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_git.on("branch", fails="not a git repository")
    fake_gh.on("issue", "view", returns=_issue(comments=[_comment("Chat.")]))

    assert main(["show", "7", "--comments", "none", "--json"]) == 0

    found = json.loads(capsys.readouterr().out)
    assert found["comments"] == []
    assert found["template"] is True
    assert {s["id"]: s["state"] for s in found["sections"]}[
        "readiness"
    ] == "0/5 checked"


def test_show_points_an_issue_on_no_template_to_adopt(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_git.on("branch", fails="not a git repository")
    fake_gh.on("issue", "view", returns=_issue("bug", body="It crashes."))

    assert main(["show", "7", "--comments", "none"]) == 0

    out = capsys.readouterr().out
    assert "bug · no status" in out
    assert "pacenotes adopt 7 --lang LANG --apply" in out
    assert out.endswith("It crashes.\n\nnext: refine, not specified yet\n")


@pytest.mark.parametrize("status", ["status:ready", "status:doing"])
def test_show_sends_an_issue_without_acceptance_section_back_to_refine(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str], status: str
) -> None:
    fake_git.on("branch", fails="not a git repository")
    fake_gh.on("issue", "view", returns=_issue(status, body=NO_ACCEPTANCE))
    fake_gh.on("pr", "list", returns=[])

    assert main(["show", "7", "--comments", "none"]) == 0

    assert capsys.readouterr().out.endswith("\nnext: refine, no acceptance section\n")


# check --ready


def test_check_ready_ticks_then_sets_ready(
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ticked = tick(ACCEPTED, None)
    fake_gh.on("issue", "view", returns={"body": FEATURE, "labels": []})
    fake_gh.on("issue", "edit")

    def view_after_edit(*_: Any) -> None:
        fake_gh.on(
            "issue",
            "view",
            returns={"body": ticked, "labels": [{"name": "status:refine"}]},
        )

    original = fake_gh.run

    def run(args: Any, repo: Any = None) -> str:
        out = original(args, repo)
        if list(args[:2]) == ["issue", "edit"] and "--body-file" in args:
            view_after_edit()
        return out

    import pacenotes.gh

    monkeypatch.setattr(pacenotes.gh, "run", run)

    assert main(["check", "7", "--all", "--ready"]) == 0

    out = capsys.readouterr().out
    assert "readiness 5/5, all ticked" in out
    assert "#7: +status:ready -status:refine" in out


def test_check_ready_sets_a_bug_ready_though_its_template_has_no_box(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    bug = fill(
        split_meta(render("bug"))[1],
        {"acceptance": "- [ ] <!-- pacenotes:ac AC-1 --> **AC-1** When x, then y."},
    )
    fake_gh.on("issue", "view", returns={"body": bug, "labels": []})
    fake_gh.on("issue", "edit")

    assert main(["check", "7", "--all", "--ready"]) == 0

    edits = [call for call in fake_gh.calls if call[:2] == ["issue", "edit"]]
    assert edits[0] == ["issue", "edit", "7", "--add-label", "status:ready"]
    assert edits[1][3] == "--body-file"
    out = capsys.readouterr().out
    assert "no readiness box" in out
    assert "+ac-sealed:AC-1" in out


def test_check_ready_refuses_an_issue_on_no_template(fake_gh: FakeGh) -> None:
    fake_gh.on("issue", "view", returns={"body": "Free text.", "labels": []})

    assert main(["check", "7", "--all", "--ready"]) == 1

    assert all(call[:2] != ["issue", "edit"] for call in fake_gh.calls)


def test_check_ready_refuses_while_a_box_is_unticked(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on("issue", "view", returns={"body": FEATURE, "labels": []})
    fake_gh.on("issue", "edit")

    assert main(["check", "7", "context", "--ready"]) == 1

    assert "#7 is not ready: unticked" in capsys.readouterr().err


# search


def test_search_prints_one_line_an_issue(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on(
        "issue",
        "list",
        returns=[
            {**issue(3, "status:ready", title="Login crash"), "state": "OPEN"},
            {**issue(1, title="Old crash"), "state": "CLOSED"},
        ],
    )

    assert main(["search", "crash", "login"]) == 0

    assert capsys.readouterr().out == (
        "#3 open ready Login crash\n#1 closed - Old crash\n"
    )
    assert "crash login" in fake_gh.calls[0]


# pr


def test_closes_reads_the_keywords_github_reads() -> None:
    assert closes("Fixes #7.", 7)
    assert closes("resolved: #7", 7)
    assert not closes("Closes #70", 7)
    assert with_closes("What and why.", 7) == "What and why.\n\nCloses #7\n"
    assert with_closes("Closes #7", 7) == "Closes #7"


ISSUE_7 = "https://github.com/o/r/issues/7"


@pytest.mark.parametrize(
    "line",
    [
        f"Closes {ISSUE_7}",
        f"Fixes: {ISSUE_7}.",
        f"- resolves {ISSUE_7}, closes #8",
    ],
)
def test_closes_reads_the_issues_own_link(line: str) -> None:
    assert closes(f"What.\n\n{line}\n", 7, ISSUE_7)
    assert with_closes(f"What.\n\n{line}\n", 7, ISSUE_7) == f"What.\n\n{line}\n"


@pytest.mark.parametrize(
    "line",
    [
        "Closes https://github.com/other/r/issues/7",
        "Closes https://github.com/o/r/issues/70",
        f"Closes {ISSUE_7}/files",
        f"Closes {ISSUE_7}0",
        f"`Closes {ISSUE_7}`",
    ],
)
def test_closes_reads_no_other_link_as_the_issues(line: str) -> None:
    assert not closes(line, 7, ISSUE_7)


@pytest.mark.parametrize(
    "address",
    [
        "",
        ".pacenotes/store/issues/7.md",
        "https://github.com/o/r/issues/70",
        "https://github.com/o/r/pull/7",
    ],
)
def test_closes_reads_no_address_but_a_link_to_the_issue(address: str) -> None:
    assert not closes(f"Closes {ISSUE_7}", 7, address)
    assert not closes(f"Closes {address}", 7, address)


def test_pr_pushes_and_opens_a_draft_closing_the_issue(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_git.on("branch", "--show-current", returns="trips\n")
    fake_git.on("push")
    fake_gh.on("repo", "view", returns={"nameWithOwner": "o/r"})
    fake_gh.on("api", returns=REPO)
    fake_gh.on("repo", "view", returns=VIEW)
    fake_gh.on("pr", "list", returns=[])
    fake_gh.on("issue", "view", returns={"title": "Trips", "body": ""})
    fake_gh.on("pr", "create", returns="https://github.com/o/r/pull/9\n")

    assert main(["pr", "7"]) == 0

    refspec = "refs/heads/trips:refs/heads/trips"
    lease = "--force-with-lease=refs/heads/trips:"
    assert ["push", lease, "-u", "origin", refspec] in fake_git.calls
    create = next(c for c in fake_gh.calls if c[:2] == ["pr", "create"])
    assert create[2:8] == ["--draft", "--base", "develop", "--head", "trips", "--title"]
    [body] = fake_gh.body_files
    assert body.endswith("\nCloses #7\n")
    assert "PR #9 opened as a draft, closing #7" in capsys.readouterr().out


def test_pr_updates_the_open_one_with_the_body_given(
    fake_gh: FakeGh, fake_git: FakeGit, tmp_path: Path
) -> None:
    fake_git.on("branch", "--show-current", returns="trips\n")
    fake_git.on("push")
    fake_gh.on("api", returns=REPO)
    fake_gh.on("repo", "view", returns=VIEW)
    fake_gh.on("pr", "view", returns={"body": "Closes #7"})
    fake_gh.on(
        "pr",
        "list",
        returns=[
            {"number": 9, "url": "u", "baseRefName": "develop", "body": "Closes #7"}
        ],
    )
    fake_gh.on("issue", "view", returns={"title": "Trips", "body": ""})
    fake_gh.on("pr", "edit")
    fake_git.on("rev-parse", "HEAD", returns=f"{'a' * 40}\n")
    fake_git.on("merge-base", "--is-ancestor")
    fake_git.on("fetch")
    fake_git.on("log")
    body = tmp_path / "pr.md"
    body.write_text("What and why.\n")

    assert main(["pr", "7", "--body", str(body)]) == 0

    assert fake_gh.body_files == [
        f"<!-- pacenotes:written {'a' * 40} -->\nWhat and why.\n\nCloses #7\n"
    ]


def test_pr_refuses_the_default_branch(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_git.on("branch", "--show-current", returns="develop\n")
    fake_gh.on("api", returns=REPO)
    fake_gh.on("repo", "view", returns=VIEW)

    assert main(["pr", "7"]) == 1

    assert "needs its own branch" in capsys.readouterr().err
    assert not any(call[0] == "push" for call in fake_git.calls)


# merge


@pytest.mark.parametrize(
    ("log", "expected"),
    [
        ("a\tfeat: x\nb\tfix: y\n", "rebase"),
        ("a\tfeat: x (#4)\nb\tfix: y (#3)\nc\tchore\n", "squash"),
        (
            "a\tfeat: x (change request 4)\nb\tfix: y (change request 3)\nc\tz\n",
            "squash",
        ),
        ("a b\tMerge pull request #4\nc d\tMerge #3\ne\tfix\n", "merge"),
    ],
)
def test_merge_follows_the_history_of_the_base_branch(
    fake_git: FakeGit, log: str, expected: str
) -> None:
    fake_git.on("fetch")
    fake_git.on("log", returns=log)

    every = Settings("develop", frozenset({"squash", "rebase", "merge"}))

    assert method(every, "develop", Path.cwd()) == expected


def test_merge_keeps_to_the_methods_allowed(fake_git: FakeGit) -> None:
    fake_git.on("fetch")
    fake_git.on("log", returns="a b\tMerge #4\n")

    squash = Settings("develop", frozenset({"squash"}))

    assert method(squash, "develop", Path.cwd()) == "squash"


def test_merge_takes_the_method_the_repository_offers_first(fake_git: FakeGit) -> None:
    fake_git.on("fetch")
    fake_git.on("log", returns="a\tfeat: x\nb\tfix: y\n")

    offered = Settings("develop", frozenset({"squash", "rebase"}), preferred="squash")

    assert method(offered, "develop", Path.cwd()) == "squash"


def test_a_method_offered_but_not_allowed_is_not_taken(fake_git: FakeGit) -> None:
    fake_git.on("fetch")
    fake_git.on("log", returns="a b\tMerge #4\n")

    offered = Settings("develop", frozenset({"merge"}), preferred="squash")

    assert method(offered, "develop", Path.cwd()) == "merge"


_PR = {
    "number": 9,
    "url": "https://github.com/o/r/pull/9",
    "state": "OPEN",
    "isDraft": True,
    "baseRefName": "develop",
    "headRefName": "trips",
    "headRefOid": "a" * 40,
    "body": "Closes #7",
    "comments": [clean_review()],
}


VIEW = {"nameWithOwner": "o/r", "url": "https://github.com/o/r"}


def _merge_call(method: str) -> list[str]:
    return ["pr", "merge", "9", method, "--match-head-commit", "a" * 40]


def _merge_world(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    body: str = "Closes #7",
    *,
    reviewed: bool = True,
) -> None:
    behind(fake_gh, 0)
    fake_git.on("branch", "--show-current", returns="trips\n")
    fake_git.on("fetch")
    fake_git.on("log", returns="a\tfeat: x\n")
    fake_git.on("push")
    fake_git.on("worktree", "list", returns="worktree /repo\0HEAD abc\0\0")
    fetched = Path.cwd() / "FETCH_HEAD"
    fetched.write_text("abc\t\tbranch 'develop' of o/r\n", encoding="utf-8")
    fake_git.on(
        *("rev-parse", "--path-format=absolute", "--git-path", "FETCH_HEAD"),
        returns=f"{fetched}\n",
    )
    fake_git.on("merge", "--quiet", "--ff-only")
    fake_gh.on("api", returns=REPO)
    fake_gh.on("repo", "view", returns=VIEW)
    listed = {"number": 9, "state": "OPEN", "isCrossRepository": False}
    fake_gh.on("pr", "list", returns=[listed])
    comments = _PR["comments"] if reviewed else []
    fake_gh.on("pr", "view", returns={**_PR, "body": body, "comments": comments})
    fake_gh.on("pr", "ready")
    fake_gh.on("pr", "merge")
    fake_gh.on("issue", "view", returns={"body": ACCEPTED, "state": "OPEN"})


@pytest.mark.parametrize(
    ("fetch", "push", "safe"),
    [
        ("git@github.com:o/r.git", "git@github.com:o/r.git", True),
        ("https://github.com/o/r", "https://github.com/o/r", True),
        ("git@github.com:fork/r.git", "git@github.com:fork/r.git", False),
        ("https://github.example/o/r", "https://github.example/o/r", False),
        ("https://github.com/o/r", "https://github.com/fork/r", False),
        (
            "https://github.com/o/r",
            "https://github.com/o/r\nhttps://github.com/fork/r",
            False,
        ),
        ("https://github.com/o/r", "", False),
    ],
)
def test_merge_merges_closes_and_cleans_up(
    fetch: str,
    push: str,
    safe: bool,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    _merge_world(fake_gh, fake_git)
    monkeypatch.delenv("GIT_SSH", raising=False)
    monkeypatch.delenv("GIT_SSH_COMMAND", raising=False)
    monkeypatch.setattr(
        "pacenotes.git.ssh_config",
        lambda *args, **kwargs: {"hostname": "github.com", "port": "22", "user": "git"},
    )
    fake_git.on("config", "--name-only", "--list", "-z")
    monkeypatch.setattr("pacenotes.git.secrets.token_hex", lambda _: "test")
    options = [
        "-c",
        "remote.pacenotes-test.url=pacenotes-test:",
        "-c",
        "remote.pacenotes-test.pushurl=pacenotes-test:",
        "-c",
        f"url.{fetch}.insteadOf=pacenotes-test:",
    ]
    fake_git.on(*options, "ls-remote", "--get-url", "pacenotes-test", returns=fetch)
    if fetch.startswith("https:"):
        options.extend(["-c", "http.followRedirects=false"])
    fake_git.on("config", "--get-all", "remote.origin.fetch")
    fake_git.on("update-ref", "-d", "refs/remotes/origin/trips")
    fake_git.on(*options, "push")
    fake_git.on("remote", "get-url", "origin", returns=fetch + "\n")
    fake_git.on("remote", "get-url", "--push", "--all", "origin", returns=push + "\n")
    original = fake_gh.run

    def run(args: Any, repo: Any = None) -> str:
        if list(args[:2]) == ["pr", "merge"]:
            fake_gh.on("pr", "view", returns={"state": "MERGED"})
            fake_gh.on(
                "issue",
                "view",
                returns={
                    "state": "CLOSED",
                    "body": "",
                    "labels": [{"name": "status:doing"}],
                },
            )
        return original(args, repo)

    import pacenotes.gh

    monkeypatch.setattr(pacenotes.gh, "run", run)
    fake_gh.on("issue", "edit")

    assert main(["merge", "7"]) == 0

    assert any(".behind_by" in call for call in fake_gh.calls)
    assert ["pr", "ready", "9"] in fake_gh.calls
    assert _merge_call("--rebase") in fake_gh.calls
    if not safe:
        assert not any("--delete" in call for call in fake_git.calls)
        assert "trips not deleted on origin: cannot verify" in capsys.readouterr().out
        return
    assert [
        *options,
        "push",
        "--quiet",
        "--force-with-lease=refs/heads/trips:" + "a" * 40,
        "pacenotes-test",
        "--delete",
        "refs/heads/trips",
    ] in fake_git.calls
    out = capsys.readouterr().out
    assert "PR #9 merged (rebase)" in out
    assert "#7 closed, -status:doing" in out
    assert "trips deleted on origin" in out


@pytest.mark.parametrize(("lacking", "said"), [(1, "1 commit"), (3, "3 commits")])
def test_merge_refuses_a_branch_behind_its_base_and_names_the_update_skill(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    lacking: int,
    said: str,
) -> None:
    _merge_world(fake_gh, fake_git)
    behind(fake_gh, lacking)

    assert main(["merge", "7"]) == 1

    assert capsys.readouterr().err == (
        f"pacenotes: PR #9 lacks {said} of develop: the `pacenotes:update` skill "
        f"brings it up to date (--force to merge anyway)\n"
    )
    written = {("pr", "ready"), ("pr", "merge"), ("issue", "edit")}
    assert not any(tuple(call[:2]) in written for call in fake_gh.calls)
    assert not any(call[0] in {"push", "merge"} for call in fake_git.calls)


def test_merge_force_merges_a_branch_behind_its_base_and_says_so(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    _merge_world(fake_gh, fake_git)
    behind(fake_gh, 2)
    fake_gh.on("pr", "view", "9", "--json", "state", returns={"state": "MERGED"})
    fake_gh.on("issue", "view", returns={"body": ACCEPTED, "state": "OPEN"})

    assert main(["merge", "7", "--force"]) == 0

    assert _merge_call("--rebase") in fake_gh.calls
    out = capsys.readouterr().out
    assert "PR #9 lacks 2 commits of develop (forced)" in out
    assert "PR #9 merged (rebase)" in out


@pytest.mark.parametrize("force", [False, True])
def test_a_behind_count_the_host_fails_stops_the_merge_unless_forced(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    force: bool,
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    _merge_world(fake_gh, fake_git)
    behind(fake_gh, 0)
    compared = "repos/o/r/compare/develop..." + "e" * 40
    slow = "this diff is taking too long to generate"
    fake_gh.on("api", compared, "--jq", ".behind_by", fails=slow)
    fake_gh.on("pr", "view", "9", "--json", "state", returns={"state": "MERGED"})

    assert main(["merge", "7", *(["--force"] * force)]) == 1 - force

    merged = _merge_call("--rebase") in fake_gh.calls
    assert merged == force
    said = capsys.readouterr()
    assert slow in (said.out if force else said.err)
    if force:
        assert "PR #9 behind develop: unknown" in said.out


def test_merge_does_not_ask_how_far_behind_a_merged_pr_is(
    fake_gh: FakeGh, fake_git: FakeGit, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    _merge_world(fake_gh, fake_git)
    behind(fake_gh, 4)
    fake_gh.on("pr", "view", returns={**_PR, "state": "MERGED"})
    fake_gh.on("issue", "view", returns={"state": "CLOSED", "labels": [], "body": ""})

    assert main(["merge", "7"]) == 0

    assert not any("--jq" in call for call in fake_gh.calls)


def test_merge_refuses_a_pr_that_does_not_close_the_issue(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _merge_world(fake_gh, fake_git, body="What and why.")

    assert main(["merge", "7"]) == 1

    assert "does not close #7: `pacenotes pr 7` adds" in capsys.readouterr().err
    assert not any(call[:2] == ["pr", "merge"] for call in fake_gh.calls)


@pytest.mark.parametrize(
    "body",
    [
        "Closes https://github.com/other/r/issues/7",
        "Closes https://github.com/o/r/issues/70",
    ],
)
def test_merge_refuses_a_pr_closing_another_issue_by_its_link(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str], body: str
) -> None:
    _merge_world(fake_gh, fake_git, body=body)
    fake_gh.on("issue", "view", returns={**_issue(body=ACCEPTED)})

    assert main(["merge", "7"]) == 1

    assert "does not close #7" in capsys.readouterr().err
    assert not any(call[:2] == ["pr", "merge"] for call in fake_gh.calls)


def test_merge_takes_a_pr_closing_the_issue_by_its_link(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _merge_world(fake_gh, fake_git, body=f"What.\n\nCloses {ISSUE_7}\n")
    fake_gh.on("issue", "view", returns={**_issue(body=ACCEPTED)})

    main(["merge", "7"])

    assert "does not close" not in capsys.readouterr().err
    assert any(call[:2] == ["pr", "merge"] for call in fake_gh.calls)


def test_merge_stops_on_a_rule_that_holds_the_pr(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _merge_world(fake_gh, fake_git)
    fake_gh.on("pr", "merge", fails="Pull request is not mergeable: review required")

    assert main(["merge", "7"]) == 1

    err = capsys.readouterr().err
    assert "PR #9" in err
    assert "Pull request is not mergeable" in err
    assert "restore" in err


def test_merge_keeps_the_status_of_an_issue_left_open(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    _merge_world(fake_gh, fake_git)
    fake_gh.on(
        "pr",
        "view",
        returns={
            "number": 9,
            "url": "u",
            "state": "MERGED",
            "baseRefName": "develop",
            "headRefName": "trips",
            "body": "Closes #7",
        },
    )
    fake_gh.on("issue", "view", returns={"state": "OPEN"})

    assert main(["merge", "7"]) == 0

    out = capsys.readouterr().out
    assert "PR #9 already merged" in out
    assert "#7 is still open" in out
    assert not any(call[:2] == ["issue", "edit"] for call in fake_gh.calls)


PENDING = fill(
    FEATURE,
    {"acceptance": "- [ ] <!-- pacenotes:ac AC-1 --> **AC-1** When a, then b."},
)


def _closing_both(fake_gh: FakeGh, fake_git: FakeGit) -> None:
    """A pull request closing #7 and #8."""
    _merge_world(fake_gh, fake_git, body="Closes #7\nCloses #8")
    references = [
        {"number": n, "url": f"https://github.com/o/r/issues/{n}"} for n in (7, 8)
    ]
    pull = {**_PR, "body": "Closes #7\nCloses #8"}
    fake_gh.on("pr", "view", returns={**pull, "closingIssuesReferences": references})


@pytest.mark.parametrize("given", ["7", "8"])
def test_merge_waits_for_the_criteria_of_every_issue_the_pr_closes(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str], given: str
) -> None:
    _closing_both(fake_gh, fake_git)
    fake_gh.on("issue", "view", "7", returns={"body": ACCEPTED, "state": "OPEN"})
    fake_gh.on("issue", "view", "8", returns={"body": PENDING, "state": "OPEN"})

    assert main(["merge", given, "--repo", "o/r"]) == 1

    err = capsys.readouterr().err
    assert "#8 is not accepted: AC-1 pending (pacenotes ac 8;" in err
    assert "#7 is not accepted" not in err
    assert err.endswith("; --force to merge anyway)\n")
    assert not any(call[:2] == ["pr", "merge"] for call in fake_gh.calls)


def test_merge_names_each_issue_the_pr_closes_whose_criteria_hold_it(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _closing_both(fake_gh, fake_git)
    fake_gh.on("issue", "view", returns={"body": PENDING, "state": "OPEN"})

    assert main(["merge", "7", "--repo", "o/r"]) == 1

    err = capsys.readouterr().err
    assert "#7 is not accepted: AC-1 pending (pacenotes ac 7;" in err
    assert "); #8 is not accepted: AC-1 pending (pacenotes ac 8;" in err


def test_merge_leaves_out_of_its_gate_an_issue_the_pr_closes_already_closed(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    _closing_both(fake_gh, fake_git)
    fake_gh.on("issue", "view", "7", returns={"body": ACCEPTED, "state": "OPEN"})
    fake_gh.on("issue", "view", "8", returns={"body": PENDING, "state": "CLOSED"})
    fake_gh.on("pr", "view", "9", "--json", "state", returns={"state": "MERGED"})
    fake_gh.on("issue", "edit")

    assert main(["merge", "7", "--repo", "o/r"]) == 0

    out = capsys.readouterr().out
    assert "PR #9 merged" in out
    assert "#8 acceptance" not in out


def test_merge_checks_each_issue_the_pr_closes_closed_and_removes_its_status(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    _closing_both(fake_gh, fake_git)
    fake_gh.on("issue", "view", returns={"body": ACCEPTED, "state": "OPEN"})
    original = fake_gh.run

    def run(args: Any, repo: Any = None) -> str:
        if list(args[:2]) == ["pr", "merge"]:
            fake_gh.on(
                "pr", "view", "9", "--json", "state", returns={"state": "MERGED"}
            )
            closed = {
                "state": "CLOSED",
                "body": "",
                "labels": [{"name": "status:doing"}],
            }
            fake_gh.on("issue", "view", returns=closed)
        return original(args, repo)

    import pacenotes.gh

    monkeypatch.setattr(pacenotes.gh, "run", run)
    fake_gh.on("issue", "edit")

    assert main(["merge", "8", "--repo", "o/r"]) == 0

    out = capsys.readouterr().out
    assert "#7 acceptance 1/1 verified" in out
    assert "#8 acceptance 1/1 verified" in out
    assert "#8 closed, -status:doing\n#7 closed, -status:doing\n" in out
    edited = [call[2] for call in fake_gh.calls if call[:2] == ["issue", "edit"]]
    assert sorted(edited) == ["7", "8"]


def test_merge_waits_once_for_all_the_issues_the_pr_closes(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    slept: list[float] = []
    monkeypatch.setattr("time.sleep", slept.append)
    _closing_both(fake_gh, fake_git)
    fake_gh.on("issue", "view", returns={"body": ACCEPTED, "state": "OPEN"})
    pull = {**_PR, "state": "MERGED", "body": "Closes #7\nCloses #8"}
    references = [
        {"number": n, "url": f"https://github.com/o/r/issues/{n}"} for n in (7, 8)
    ]
    fake_gh.on("pr", "view", returns={**pull, "closingIssuesReferences": references})

    assert main(["merge", "7", "--repo", "o/r"]) == 0

    assert sum(slept) == sum(CLOSE_WAIT)
    out = capsys.readouterr().out
    assert "#7 is still open: `Closes #7` closes it only once merged" in out
    assert "#8 is still open: `Closes #8` closes it only once merged" in out


def test_an_issue_the_host_links_without_a_closing_line_is_said_open_by_the_host(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    _closing_both(fake_gh, fake_git)
    fake_gh.on("issue", "view", returns={"body": ACCEPTED, "state": "OPEN"})
    pull = {**_PR, "state": "MERGED", "body": "Closes #7"}
    references = [
        {"number": n, "url": f"https://github.com/o/r/issues/{n}"} for n in (7, 8)
    ]
    fake_gh.on("pr", "view", returns={**pull, "closingIssuesReferences": references})

    assert main(["merge", "7", "--repo", "o/r"]) == 0

    out = capsys.readouterr().out
    assert "#7 is still open: `Closes #7` closes it only once merged" in out
    assert "#8 is still open: the host closes it only once merged" in out


def test_an_issue_closed_by_its_link_is_said_open_by_that_link(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    body = f"Closes {ISSUE_7}"
    _merge_world(fake_gh, fake_git, body=body)
    fake_gh.on("issue", "view", returns={**_issue(body=ACCEPTED)})
    fake_gh.on("pr", "view", returns={**_PR, "state": "MERGED", "body": body})

    assert main(["merge", "7", "--repo", "o/r"]) == 0

    out = capsys.readouterr().out
    assert "#7 is still open: its closing link closes it only once merged" in out


def test_search_says_when_nothing_matches(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on("issue", "list", returns=[])

    assert main(["search", "nothing"]) == 0

    assert capsys.readouterr().out == "no issue found\n"


def test_search_json_gives_each_issue_decoded(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on(
        "issue",
        "list",
        returns=[
            {**issue(3, "type:bug", "priority:high", title="Crash"), "state": "OPEN"}
        ],
    )

    assert main(["search", "crash", "--json"]) == 0

    [found] = json.loads(capsys.readouterr().out)
    assert (found["number"], found["kind"], found["priority"], found["state"]) == (
        3,
        "bug",
        "high",
        "open",
    )


def test_pr_renames_the_open_one_and_leaves_its_body(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_git.on("branch", "--show-current", returns="trips\n")
    fake_git.on("push")
    fake_gh.on("api", returns=REPO)
    fake_gh.on("repo", "view", returns=VIEW)
    fake_gh.on("pr", "view", returns={"body": "Closes #7"})
    fake_gh.on(
        "pr",
        "list",
        returns=[
            {"number": 9, "url": "u", "baseRefName": "develop", "body": "Closes #7"}
        ],
    )
    fake_gh.on("issue", "view", returns={"title": "Trips", "body": ""})
    fake_gh.on("pr", "edit")

    assert main(["pr", "7", "--title", "Trips for riders"]) == 0

    edit = next(c for c in fake_gh.calls if c[:2] == ["pr", "edit"])
    assert edit == ["pr", "edit", "9", "--title", "Trips for riders"]
    assert capsys.readouterr().out == (
        "PR #9 pushed, title updated: u\ndescription: none yet\n"
    )


def test_pr_open_with_nothing_to_change_only_pushes(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_git.on("branch", "--show-current", returns="trips\n")
    fake_git.on("push")
    fake_gh.on("api", returns=REPO)
    fake_gh.on("repo", "view", returns=VIEW)
    fake_gh.on("pr", "view", returns={"body": "Closes #7"})
    fake_gh.on(
        "pr",
        "list",
        returns=[
            {"number": 9, "url": "u", "baseRefName": "develop", "body": "Closes #7"}
        ],
    )
    fake_gh.on("issue", "view", returns={"title": "Trips", "body": ""})

    assert main(["pr", "7"]) == 0

    assert not any(call[:2] == ["pr", "edit"] for call in fake_gh.calls)
    assert capsys.readouterr().out == "PR #9 pushed: u\ndescription: none yet\n"


def test_merge_with_no_method_allowed_says_so(fake_git: FakeGit) -> None:
    with pytest.raises(Exception, match="allows no merge method"):
        method(Settings("develop"), "develop", Path.cwd())


def test_merge_refuses_a_closed_pr(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _merge_world(fake_gh, fake_git)
    fake_gh.on("pr", "view", returns={**_PR, "state": "CLOSED"})

    assert main(["merge", "7"]) == 1

    assert "closed without being merged" in capsys.readouterr().err


def test_merge_held_by_a_queue_says_so(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _merge_world(fake_gh, fake_git)
    original = fake_gh.run

    def run(args: Any, repo: Any = None) -> str:
        if list(args[:2]) == ["pr", "merge"]:
            fake_gh.on("pr", "view", returns={**_PR, "state": "OPEN"})
        return original(args, repo)

    import pacenotes.gh

    monkeypatch.setattr(pacenotes.gh, "run", run)

    assert main(["merge", "7", "--method", "squash"]) == 1

    assert _merge_call("--squash") in fake_gh.calls
    err = capsys.readouterr().err
    assert "not merged yet (OPEN)" in err
    assert "the host controls how later pushes affect the merge" in err


def test_merge_leaves_the_branch_to_github_and_reports_a_failed_pull(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    _merge_world(fake_gh, fake_git)
    fake_gh.on("api", returns={**REPO, "delete_branch_on_merge": True})
    fake_gh.on("pr", "view", returns={**_PR, "state": "MERGED"})
    fake_gh.on("issue", "view", returns={"state": "CLOSED", "labels": [], "body": ""})
    fake_git.on("branch", "--show-current", returns="develop\n")
    fake_git.on("merge", "--quiet", "--ff-only", fails="Not possible to fast-forward")

    assert main(["merge", "7", "--pr", "9"]) == 0

    assert not any("--delete" in call for call in fake_git.calls)
    out = capsys.readouterr().out
    assert "#7 closed\n" in out
    assert "/repo: not pulled (Not possible to fast-forward)" in out


def test_merge_of_a_fork_leaves_the_branch_of_that_name_on_origin(
    fake_gh: FakeGh, fake_git: FakeGit, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    _merge_world(fake_gh, fake_git)
    fork = {**_PR, "state": "MERGED", "isCrossRepository": True}
    fake_gh.on("pr", "view", returns=fork)
    fake_gh.on("issue", "view", returns={"state": "CLOSED", "labels": [], "body": ""})

    assert main(["merge", "7", "--pr", "9"]) == 0

    asked = next(call for call in fake_gh.calls if call[:2] == ["pr", "view"])
    assert "isCrossRepository" in asked[asked.index("--json") + 1]
    assert not any("--delete" in call for call in fake_git.calls)


def test_merge_pulls_only_a_main_checkout_on_the_base_branch(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    _merge_world(fake_gh, fake_git)
    fake_gh.on("pr", "view", returns={**_PR, "state": "MERGED"})
    fake_gh.on("issue", "view", returns={"state": "CLOSED", "labels": [], "body": ""})
    fake_git.on("push", fails="remote ref does not exist")

    assert main(["merge", "7"]) == 0

    assert not any(call[0] == "merge" for call in fake_git.calls)
    assert not any("--delete" in call for call in fake_git.calls)
    assert "trips not deleted on origin: merged head unknown" in capsys.readouterr().out


def test_pr_has_the_open_one_close_the_issue_when_it_does_not(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_git.on("branch", "--show-current", returns="trips\n")
    fake_git.on("push")
    fake_git.on("fetch")
    fake_git.on("log", returns="feat: trips\n")
    fake_gh.on("api", returns=REPO)
    fake_gh.on("repo", "view", returns=VIEW)
    fake_gh.on("pr", "view", returns={"body": "What."})
    fake_gh.on(
        "pr",
        "list",
        returns=[{"number": 9, "url": "u", "baseRefName": "develop", "body": "What."}],
    )
    fake_gh.on("pr", "edit")
    fake_gh.on("issue", "view", "7", returns=_issue())

    assert main(["pr", "7"]) == 0

    assert fake_gh.body_files == ["What.\n\nCloses #7\n"]
    out = capsys.readouterr().out
    assert out.startswith("PR #9 pushed, body updated: u\nPR #9 now also closes #7\n")


def test_pr_leaves_an_open_one_closing_the_issue_by_its_link_as_it_is(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_git.on("branch", "--show-current", returns="trips\n")
    fake_git.on("push")
    fake_git.on("fetch")
    fake_git.on("log", returns="feat: trips\n")
    fake_gh.on("api", returns=REPO)
    fake_gh.on("repo", "view", returns=VIEW)
    body = f"What.\n\nCloses {ISSUE_7}\n"
    fake_gh.on("pr", "view", returns={"body": body})
    listed = {"number": 9, "url": "u", "baseRefName": "develop", "body": body}
    fake_gh.on("pr", "list", returns=[listed])
    fake_gh.on("issue", "view", "7", returns=_issue())

    assert main(["pr", "7"]) == 0

    assert not any(call[:2] == ["pr", "edit"] for call in fake_gh.calls)
    out = capsys.readouterr().out
    assert out.startswith("PR #9 pushed: u\n")
    assert "now also closes" not in out


def test_pr_refuses_to_close_an_issue_it_cannot_read_and_changes_nothing(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_git.on("branch", "--show-current", returns="trips\n")
    fake_git.on("push")
    fake_gh.on("repo", "view", returns=VIEW)
    fake_gh.on("api", returns=REPO)
    fake_gh.on(
        "pr",
        "list",
        returns=[{"number": 9, "url": "u", "baseRefName": "develop", "body": "What."}],
    )
    missing = "Could not resolve to an issue or pull request with the number of 44."
    fake_gh.on("issue", "view", "44", fails=missing)

    assert main(["pr", "44", "--repo", "o/r"]) == 1

    assert capsys.readouterr().err == (
        f"pacenotes: #44 cannot be read, PR #9 is left without `Closes #44`: "
        f"{missing}\n"
    )
    assert not any(call[:2] == ["pr", "edit"] for call in fake_gh.calls)
    assert not any(call[0] == "push" for call in fake_git.calls)


def test_pr_refuses_a_body_given_that_closes_an_issue_it_cannot_read(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    fake_git.on("branch", "--show-current", returns="trips\n")
    fake_git.on("push")
    fake_gh.on("repo", "view", returns=VIEW)
    fake_gh.on("api", returns=REPO)
    listed = {"number": 9, "url": "u", "baseRefName": "develop", "body": "Closes #7"}
    fake_gh.on("pr", "list", returns=[listed])
    fake_gh.on("issue", "view", "7", fails="HTTP 502")
    body = tmp_path / "pr.md"
    body.write_text("What and why.\n")

    assert main(["pr", "7", "--body", str(body), "--repo", "o/r"]) == 1

    assert capsys.readouterr().err == (
        "pacenotes: #7 cannot be read, PR #9 is left without `Closes #7`: HTTP 502\n"
    )
    assert not any(call[:2] == ["pr", "edit"] for call in fake_gh.calls)


def test_pr_closing_the_issue_already_neither_reads_it_nor_says_it_closes_it(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_git.on("branch", "--show-current", returns="trips\n")
    fake_git.on("push")
    fake_git.on("fetch")
    fake_git.on("log", returns="feat: trips\n")
    fake_gh.on("repo", "view", returns=VIEW)
    fake_gh.on("api", returns=REPO)
    body = "What.\n\nCloses #7\n"
    fake_gh.on("pr", "view", returns={"body": body})
    listed = {"number": 9, "url": "u", "baseRefName": "develop", "body": body}
    fake_gh.on("pr", "list", returns=[listed])

    assert main(["pr", "7", "--repo", "o/r"]) == 0

    assert not any(call[:2] == ["issue", "view"] for call in fake_gh.calls)
    assert "now also closes" not in capsys.readouterr().out


def test_merge_names_what_adds_the_acceptance_section_an_issue_lacks(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _merge_world(fake_gh, fake_git)
    fake_gh.on("issue", "view", returns={"body": NO_ACCEPTANCE, "state": "OPEN"})

    assert main(["merge", "7", "--repo", "o/r"]) == 1

    assert capsys.readouterr().err == (
        "pacenotes: #7 is not accepted: no acceptance section "
        "(`pacenotes section 7 --fill acceptance=FILE` adds it; --force to merge "
        "anyway)\n"
    )
    assert not any(call[:2] == ["pr", "merge"] for call in fake_gh.calls)


def test_merge_removes_the_prototype_of_the_issue_it_closes(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    _merge_world(fake_gh, fake_git)
    fake_git.on("worktree", "list", returns=f"worktree {tmp_path}\0HEAD abc\0\0")
    fake_gh.on("pr", "view", returns={**_PR, "state": "MERGED"})
    fake_gh.on("issue", "edit")
    kept = tmp_path / ".pacenotes" / "prototype" / "8"
    kept.mkdir(parents=True)
    removed = tmp_path / ".pacenotes" / "prototype" / "7"
    (removed / "deep").mkdir(parents=True)
    (removed / "deep" / "try.py").write_text("print(1)\n")

    assert main(["merge", "7"]) == 0

    assert not removed.exists()
    assert kept.is_dir()
    assert f"{removed}: removed" in capsys.readouterr().out


def test_merge_goes_on_with_its_cleanup_when_a_prototype_cannot_be_removed(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _merge_world(fake_gh, fake_git)
    fake_git.on("worktree", "list", returns=f"worktree {tmp_path}\0HEAD abc\0\0")
    fake_gh.on("pr", "view", returns={**_PR, "state": "MERGED"})
    fake_gh.on("issue", "edit")
    (tmp_path / ".pacenotes" / "prototype" / "7").mkdir(parents=True)

    def refused(path: Any) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr("shutil.rmtree", refused)

    assert main(["merge", "7"]) == 0

    out = capsys.readouterr().out
    assert "7: not removed (Permission denied)" in out
    assert not any("--delete" in call for call in fake_git.calls)


@pytest.mark.parametrize("reply", ['{"state":', "{}", "null"])
def test_unreadable_merge_state_after_ready(
    fake_gh: FakeGh, fake_git: FakeGit, capsys: pytest.CaptureFixture[str], reply: str
) -> None:
    _merge_world(fake_gh, fake_git)
    fake_gh.on("pr", "view", "9", "--json", "state", returns=reply)
    assert main(["merge", "7"]) == 1
    err = capsys.readouterr().err
    assert "checking merge status" in err
    assert "restore draft" in err
