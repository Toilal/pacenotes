"""The scripts the `ci` workflow's jobs run (`.github/scripts/`), and the jobs they
stand for."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).parent.parent
WORKFLOW = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
JOBS = ("main-guard", "lint", "test", "plugin", "commitizen", "build")


def _script(name: str) -> ModuleType:
    path = ROOT / ".github" / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


commit_range = _script("commit_range")
gate = _script("gate")


def _needs_of(job: str) -> list[str]:
    found = re.search(
        rf"^  {job}:\n(?:(?:    .*)?\n)*?    needs: \[(.*)\]$", WORKFLOW, re.M
    )
    assert found is not None, job
    return found.group(1).replace(",", " ").split()


def _results(default: str = "success", **results: str) -> dict[str, dict[str, str]]:
    return {
        job: {"result": results.get(job.replace("-", "_"), default)} for job in JOBS
    }


def test_the_gate_needs_every_check_and_a_release_all_but_the_guard() -> None:
    assert _needs_of("gate") == list(JOBS)
    assert _needs_of("release") == [job for job in JOBS if job != "main-guard"]


def test_a_push_whose_jobs_all_succeeded_passes_the_gate() -> None:
    assert gate.failures(_results(main_guard="skipped"), "push", "", False) == []


@pytest.mark.parametrize("job", ["lint", "test", "plugin", "commitizen"])
@pytest.mark.parametrize("result", ["failure", "cancelled"])
def test_a_job_that_failed_or_was_cancelled_fails_the_gate(
    job: str, result: str
) -> None:
    needs = _results(main_guard="skipped", **{job: result})

    assert gate.failures(needs, "push", "", False) == [f"{job}: {result}"]


def test_a_job_skipped_because_another_failed_fails_the_gate() -> None:
    needs = _results(main_guard="skipped", lint="failure", build="skipped")

    assert gate.failures(needs, "push", "", False) == [
        "build: skipped",
        "lint: failure",
    ]


def test_a_pull_request_from_a_branch_of_the_repository_leaves_it_to_the_pushes() -> (
    None
):
    assert gate.failures(_results("skipped"), "pull_request", "develop", False) == []


def test_the_release_pull_request_skips_no_job() -> None:
    found = gate.failures(_results("skipped"), "pull_request", "main", False)

    assert found == [f"{job}: skipped" for job in sorted(JOBS)]


def test_a_pull_request_from_a_fork_skips_only_the_guard_of_main() -> None:
    found = gate.failures(_results("skipped"), "pull_request", "develop", True)

    assert found == [f"{job}: skipped" for job in sorted(JOBS) if job != "main-guard"]


def test_the_gate_job_names_what_failed_and_exits_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("NEEDS", json.dumps(_results(plugin="failure")))
    monkeypatch.setenv("EVENT_NAME", "pull_request")
    monkeypatch.setenv("BASE_REF", "main")
    monkeypatch.setenv("FROM_FORK", "false")

    assert gate.main() == 1
    assert capsys.readouterr().out == "::error::plugin: failure\n"

    monkeypatch.setenv("NEEDS", json.dumps(_results()))
    assert gate.main() == 0


def _git(*args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, "GIT_CONFIG_NOSYSTEM": "1"},
    )
    return done.stdout.strip()


def _commit(message: str) -> str:
    _git("commit", "--allow-empty", "-m", message)
    return _git("rev-parse", "HEAD")


@pytest.fixture
def branch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """A clone standing on a branch that left `develop` at the commit returned."""
    monkeypatch.chdir(tmp_path)
    _git("init", "--initial-branch", "develop")
    _commit("chore: the first commit")
    left_at = _commit("fix: the last commit of develop")
    _git("update-ref", "refs/remotes/origin/develop", left_at)
    _git("checkout", "-b", "topic")
    return left_at


def _push(ref: str, before: str = commit_range.NO_COMMIT) -> str:
    env = {"EVENT_NAME": "push", "REF_NAME": ref, "BEFORE": before, "AFTER": "HEAD"}
    return str(commit_range.commit_range(env))


@pytest.mark.spawns
def test_the_first_push_of_a_branch_has_every_commit_since_develop_checked(
    branch: str,
) -> None:
    _commit("feature: a mistyped type")
    _commit("fix: the last commit")

    found = _push("topic")

    assert _git("log", "--format=%s", found).splitlines() == [
        "fix: the last commit",
        "feature: a mistyped type",
    ]


@pytest.mark.spawns
def test_a_later_push_of_a_branch_checks_it_whole_again(branch: str) -> None:
    pushed_first = _commit("feature: a mistyped type")
    _commit("fix: the last commit")

    assert _push("topic", before=pushed_first) == f"{branch}..HEAD"


@pytest.mark.spawns
def test_a_branch_without_a_commit_of_its_own_has_its_last_commit_checked(
    branch: str,
) -> None:
    assert _push("topic") == "HEAD~1..HEAD"


@pytest.mark.spawns
def test_a_push_to_develop_has_the_commits_pushed_checked(branch: str) -> None:
    _git("checkout", "develop")
    _commit("fix: one more")

    assert _push("develop", before=branch) == f"{branch}..HEAD"


@pytest.mark.spawns
def test_a_before_the_clone_does_not_hold_leaves_the_last_commit_checked(
    branch: str,
) -> None:
    _git("checkout", "develop")

    assert _push("develop", before="1" * 40) == "HEAD~1..HEAD"


@pytest.mark.spawns
def test_the_first_push_of_a_repository_has_its_root_commit_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    _git("init", "--initial-branch", "develop")
    _commit("feat: the first commit")

    found = _push("develop")

    assert found == "HEAD"
    assert _git("log", "--format=%s", found).splitlines() == ["feat: the first commit"]


def test_a_pull_request_has_its_own_commits_checked() -> None:
    env = {"EVENT_NAME": "pull_request", "PR_BASE_SHA": "abc", "PR_HEAD_SHA": "def"}

    assert commit_range.commit_range(env) == "abc..def"
