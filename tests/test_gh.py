"""What pacenotes says when the GitHub CLI cannot answer."""

from __future__ import annotations

import subprocess
from typing import Any

import pytest

from pacenotes import gh


@pytest.mark.parametrize(
    "error",
    [
        'Unknown JSON field: "blockedBy"\nAvailable: body',
        "unknown flag: --blocked-by\n\nUsage:  gh issue create [flags]",
        "unknown flag: --add-blocked-by",
    ],
)
def test_a_gh_too_old_for_the_dependencies_says_which_one_is_needed(
    monkeypatch: pytest.MonkeyPatch, error: str
) -> None:
    def old(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, 1, "", error)

    monkeypatch.setattr(subprocess, "run", old)

    with pytest.raises(gh.GhError, match=r"needs gh 2\.94 or newer, upgrade it: "):
        gh.run(["issue", "list"])


@pytest.mark.parametrize(
    "error",
    ["unknown flag: --nope", "--add-blocked-by: issue #99 could not be found"],
)
def test_another_refusal_is_left_as_gh_says_it(
    monkeypatch: pytest.MonkeyPatch, error: str
) -> None:
    def refused(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, 1, "", error)

    monkeypatch.setattr(subprocess, "run", refused)

    with pytest.raises(gh.GhError) as raised:
        gh.run(["issue", "list"])
    assert str(raised.value) == error
