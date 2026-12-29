"""What pacenotes says when the GitHub CLI cannot answer."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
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


@pytest.mark.parametrize(("code", "out", "kept"), [(8, "[1]", True), (8, "", False)])
def test_an_exit_code_accepted_still_gives_the_output(
    monkeypatch: pytest.MonkeyPatch, code: int, out: str, kept: bool
) -> None:
    def pending(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, code, out, "checks pending")

    monkeypatch.setattr(subprocess, "run", pending)

    if kept:
        assert gh.run(["pr", "checks", "9"], accept={8}) == out
    else:
        with pytest.raises(gh.GhError, match="checks pending"):
            gh.run(["pr", "checks", "9"], accept={8})
    with pytest.raises(gh.GhError):
        gh.run(["pr", "checks", "9"])


@pytest.mark.parametrize(("code", "logged"), [(0, True), (1, False)])
def test_whether_gh_is_logged_in_to_a_host(
    monkeypatch: pytest.MonkeyPatch, code: int, logged: bool
) -> None:
    asked: list[list[str]] = []

    def status(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        asked.append(argv)
        return subprocess.CompletedProcess(argv, code, "", "")

    monkeypatch.setattr(subprocess, "run", status)

    assert gh.logged_in("git.example.org") is logged
    assert asked == [["gh", "auth", "status", "--hostname", "git.example.org"]]


def test_a_text_is_given_with_its_own_line_ends_on_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = os.fdopen

    def on_windows(handle: int, mode: str, **asked: Any) -> Any:
        ends = asked.pop("newline", None)
        return opened(handle, mode, newline="\r\n" if ends is None else ends, **asked)

    monkeypatch.setattr(os, "fdopen", on_windows)
    text = "Upstream's\r\n\nown text\r\n"
    with gh.body_file(text) as path:
        assert Path(path).read_bytes() == text.encode()
