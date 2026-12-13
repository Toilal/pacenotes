"""The checks the tools make for us, as `lint` and the pre-commit hooks run them."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parent.parent
SCRIPT = ROOT / "plugin" / "scripts" / "pacenotes"
LOCK_CHECK = "uv lock --script plugin/scripts/pacenotes --check"


def test_lint_and_the_pre_commit_hook_run_the_same_lock_check() -> None:
    for config in (".github/workflows/ci.yml", ".pre-commit-config.yaml"):
        assert LOCK_CHECK in (ROOT / config).read_text(), config


@pytest.mark.spawns
def test_a_lock_that_no_longer_matches_the_script_fails_the_check(
    tmp_path: Path,
) -> None:
    for name in ("pacenotes", "pacenotes.lock"):
        shutil.copy2(SCRIPT.parent / name, tmp_path / name)
    script = tmp_path / "pacenotes"
    script.write_text(script.read_text().replace(">=3.12", ">=3.13"))
    command = [*LOCK_CHECK.split()[:-2], str(script), "--check"]

    done = subprocess.run(command, capture_output=True, text=True, check=False)

    assert done.returncode == 1
    assert "needs to be updated" in done.stderr


@pytest.mark.spawns
def test_the_lock_matches_the_script() -> None:
    command = [*LOCK_CHECK.split()[:-2], str(SCRIPT), "--check"]

    done = subprocess.run(command, capture_output=True, text=True, check=False)

    assert done.returncode == 0, done.stderr


def test_an_unknown_marker_fails_the_test_run() -> None:
    with pytest.raises(pytest.fail.Exception, match="'spwans' not found in `markers`"):
        pytest.mark.spwans  # noqa: B018


def test_lint_and_the_pre_commit_hook_check_the_skills_versions() -> None:
    for config in (".github/workflows/ci.yml", ".pre-commit-config.yaml"):
        assert (
            "python -m pacenotes.skill_versions --check" in (ROOT / config).read_text()
        )


def test_the_skills_versions_hook_runs_when_the_converter_changes() -> None:
    hooks = [
        hook
        for repo in yaml.safe_load((ROOT / ".pre-commit-config.yaml").read_text())[
            "repos"
        ]
        for hook in repo["hooks"]
        if hook["id"] == "skill-versions"
    ]
    assert len(hooks) == 1
    for path in (
        "skills/issue-new/SKILL.md",
        "plugin/codex-skills/issue-new/SKILL.md",
        "plugin/skills/issue-new/SKILL.md",
        "plugin/src/pacenotes/skill_versions.py",
    ):
        assert re.search(hooks[0]["files"], path), path
