from __future__ import annotations

import json
import re
from pathlib import Path

from pacenotes import __version__

ROOT = Path(__file__).parent.parent


def test_the_version_is_the_same_everywhere_semantic_release_bumps_it() -> None:
    pyproject = (ROOT / "pyproject.toml").read_text()
    project_version = re.search(r'^version = "(.+)"$', pyproject, flags=re.M)
    manifest = json.loads((ROOT / "plugin/.claude-plugin/plugin.json").read_text())

    assert project_version is not None
    assert project_version[1] == manifest["version"] == __version__
