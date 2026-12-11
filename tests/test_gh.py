"""What pacenotes says when the GitHub CLI cannot answer."""

from __future__ import annotations

import subprocess
from typing import Any

import pytest

from pacenotes import gh


def test_a_gh_too_old_for_a_field_says_which_one_is_needed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def old(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        error = 'Unknown JSON field: "closedByPullRequestsReferences"\nAvailable: body'
        return subprocess.CompletedProcess(args, 1, "", error)

    monkeypatch.setattr(subprocess, "run", old)

    with pytest.raises(gh.GhError, match=r"needs gh 2\.73 or newer, upgrade it: Unkno"):
        gh.run(["issue", "view", "7"])
