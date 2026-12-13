from __future__ import annotations

import json
import re
from pathlib import Path

from pacenotes import __version__

ROOT = Path(__file__).parent.parent


def test_the_version_is_the_same_everywhere_semantic_release_bumps_it() -> None:
    pyproject = (ROOT / "pyproject.toml").read_text()
    project_version = re.search(r'^version = "(.+)"$', pyproject, flags=re.M)
    manifests = [
        json.loads((ROOT / f"plugin/{folder}/plugin.json").read_text())["version"]
        for folder in (".claude-plugin", ".codex-plugin")
    ]

    assert project_version is not None
    assert [project_version[1], *manifests] == [__version__] * 3


def test_a_release_writes_its_version_in_both_plugins() -> None:
    pyproject = (ROOT / "pyproject.toml").read_text()

    for folder in (".claude-plugin", ".codex-plugin"):
        assert f'"plugin/{folder}/plugin.json:version"' in pyproject
