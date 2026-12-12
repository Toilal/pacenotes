"""The entry point the skills run: a uv script that asks for what `pyproject.toml` asks
for, and runs the code next to it."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parent.parent
SCRIPT = ROOT / "plugin" / "scripts" / "pacenotes"
HEADER = re.compile(r"(?m)^# /// script\n((?:^#(?: .*)?\n)+)^# ///$")
RUN = ["uv", "run", "-q", "--script"]


def _header(script: str) -> dict[str, Any]:
    found = HEADER.search(script)
    assert found, "no `# /// script` header"
    toml = "".join(line[2:] + "\n" for line in found[1].splitlines())
    return tomllib.loads(toml)


def _project() -> dict[str, Any]:
    with (ROOT / "pyproject.toml").open("rb") as file:
        project: dict[str, Any] = tomllib.load(file)["project"]
    return project


def test_the_script_asks_for_the_python_and_libraries_the_project_does() -> None:
    header, project = _header(SCRIPT.read_text()), _project()

    assert header["requires-python"] == project["requires-python"]
    assert header["dependencies"] == project["dependencies"]


def test_the_script_runs_through_uv_by_its_own_path() -> None:
    first = SCRIPT.read_text().splitlines()[0]

    assert first == "#!/usr/bin/env -S " + " ".join(RUN)
    assert os.access(SCRIPT, os.X_OK)


@pytest.fixture
def plugin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A copy of the plugin's script and code, as a link to a checkout would serve,
    whose environment uv keeps in a cache of its own."""
    monkeypatch.setenv("UV_CACHE_DIR", str(tmp_path / "uv-cache"))
    copy = tmp_path / "plugin"
    (copy / "scripts").mkdir(parents=True)
    for name in ("pacenotes", "pacenotes.lock"):
        shutil.copy2(SCRIPT.parent / name, copy / "scripts" / name)
    shutil.copytree(
        ROOT / "plugin" / "src" / "pacenotes",
        copy / "src" / "pacenotes",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    return copy


def _set_version(plugin: Path, version: str) -> None:
    init = plugin / "src" / "pacenotes" / "__init__.py"
    old = r'__version__ = "[^"]*"'
    init.write_text(re.sub(old, f'__version__ = "{version}"', init.read_text()))


def _version(command: list[str], **env: str) -> str:
    done = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, **env},
    )
    return done.stdout.strip()


@pytest.mark.spawns
def test_a_change_in_the_code_is_in_force_at_the_next_command(plugin: Path) -> None:
    script = str(plugin / "scripts" / "pacenotes")
    _set_version(plugin, "1.0.0")
    assert _version([*RUN, script, "--version"]) == "1.0.0"

    # Python's bytecode cache knows a source by its size and its second of change.
    _set_version(plugin, "10.0.0")

    assert _version([*RUN, script, "--version"], UV_OFFLINE="1") == "10.0.0"


@pytest.mark.spawns
def test_the_script_run_by_its_path_goes_through_uv(plugin: Path) -> None:
    _set_version(plugin, "3.0.0")

    assert _version([str(plugin / "scripts" / "pacenotes"), "--version"]) == "3.0.0"
