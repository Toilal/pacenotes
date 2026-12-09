"""The checks the tools make for us, as `lint` and the pre-commit hooks run them."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
FLOOR_CHECK = "vermin --target=3.9- --violations --no-tips plugin/src plugin/scripts"


def test_lint_and_the_pre_commit_hook_run_the_same_floor_check() -> None:
    for config in (".github/workflows/ci.yml", ".pre-commit-config.yaml"):
        assert FLOOR_CHECK in (ROOT / config).read_text(), config


@pytest.mark.spawns
def test_a_call_python_39_lacks_fails_the_floor_check(tmp_path: Path) -> None:
    vermin = shutil.which("vermin")
    if vermin is None:
        pytest.skip("vermin is in the lint group: the `lint` job runs this test")
    module = tmp_path / "pairs.py"
    module.write_text("pairs = list(zip('ab', 'cd', strict=True))\n")
    options = FLOOR_CHECK.split()[1:-2]

    done = subprocess.run(
        [vermin, *options, str(module)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 1
    assert "'zip(strict)' requires !2, 3.10" in done.stdout


def test_an_unknown_marker_fails_the_test_run() -> None:
    with pytest.raises(pytest.fail.Exception, match="'spwans' not found in `markers`"):
        pytest.mark.spwans  # noqa: B018
