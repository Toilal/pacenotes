"""How pacenotes runs the GitLab CLI."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from pacenotes import glab


def test_a_call_names_the_host_and_sends_its_fields_as_a_body(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[tuple[list[str], Any]] = []

    def answer(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        body = argv[argv.index("--input") + 1] if "--input" in argv else None
        seen.append((argv, json.loads(Path(body).read_text()) if body else None))
        return subprocess.CompletedProcess(argv, 0, '{"iid": 3}', "")

    monkeypatch.setattr(subprocess, "run", answer)

    made = glab.send("POST", "projects/o%2Fr/issues", "git.example.org", {"t": "[a]"})

    [(argv, body)] = seen
    assert made == {"iid": 3}
    assert argv[:5] == ["glab", "api", "projects/o%2Fr/issues", "-X", "POST"]
    assert argv[-2:] == ["--hostname", "git.example.org"]
    assert argv[argv.index("-H") + 1] == "Content-Type: application/json"
    assert body == {"t": "[a]"}


def test_pages_ask_for_every_page(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[list[str]] = []

    def answer(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        seen.append(argv)
        return subprocess.CompletedProcess(argv, 0, "[1, 2]", "")

    monkeypatch.setattr(subprocess, "run", answer)

    assert glab.pages("projects/o%2Fr/labels", "gitlab.com") == [1, 2]
    assert "--paginate" in seen[0]


def test_a_refusal_is_said_as_glab_says_it(monkeypatch: pytest.MonkeyPatch) -> None:
    def refused(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(argv, 1, "", "glab: 404 Not Found")

    monkeypatch.setattr(subprocess, "run", refused)

    with pytest.raises(glab.GlabError, match="404 Not Found"):
        glab.get("projects/o%2Fr", "gitlab.com")


def test_without_glab_it_says_how_to_get_it(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(argv: list[str], **kwargs: Any) -> None:
        raise FileNotFoundError(argv[0])

    monkeypatch.setattr(subprocess, "run", missing)

    with pytest.raises(glab.GlabError, match="`glab` is not installed"):
        glab.get("user", "gitlab.com")
    assert glab.logged_in("gitlab.com") is False


@pytest.mark.parametrize(("code", "logged"), [(0, True), (1, False)])
def test_whether_glab_is_logged_in_to_a_host(
    monkeypatch: pytest.MonkeyPatch, code: int, logged: bool
) -> None:
    for name in (*glab.TOKEN_VARIABLES, *glab.HOST_VARIABLES):
        monkeypatch.delenv(name, raising=False)

    def status(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert argv == ["glab", "auth", "status", "--hostname", "git.example.org"]
        return subprocess.CompletedProcess(argv, code, "", "")

    monkeypatch.setattr(subprocess, "run", status)

    assert glab.logged_in("git.example.org") is logged


@pytest.mark.parametrize(
    "shown", ["[1, 2, 3]\n", "[1, 2]\n[3]\n", "[1, 2][3]", "[1, 2]\n[]\n[3]", ""]
)
def test_pages_are_read_however_glab_joins_them(
    monkeypatch: pytest.MonkeyPatch, shown: str
) -> None:
    def answer(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(argv, 0, shown, "")

    monkeypatch.setattr(subprocess, "run", answer)

    assert glab.pages("projects/o%2Fr/labels", "gitlab.com") == (
        [1, 2, 3] if shown else []
    )


@pytest.mark.parametrize(
    ("variables", "hostname", "logged"),
    [
        (
            {"GITLAB_TOKEN": "t", "GITLAB_HOST": "gitlab.corp.com"},
            "gitlab.corp.com",
            True,
        ),
        (
            {"GITLAB_TOKEN": "t", "GL_HOST": "https://gitlab.corp.com/"},
            "gitlab.corp.com",
            True,
        ),
        ({"OAUTH_TOKEN": "t"}, "gitlab.com", True),
        ({"GITLAB_TOKEN": "t", "GITLAB_HOST": "gitlab.corp.com"}, "gl", False),
        ({"GITLAB_HOST": "gitlab.corp.com"}, "gitlab.corp.com", False),
    ],
)
def test_a_token_in_the_environment_logs_glab_in_to_the_host_it_names(
    monkeypatch: pytest.MonkeyPatch,
    variables: dict[str, str],
    hostname: str,
    logged: bool,
) -> None:
    for name in (*glab.TOKEN_VARIABLES, *glab.HOST_VARIABLES):
        monkeypatch.delenv(name, raising=False)
    for name, value in variables.items():
        monkeypatch.setenv(name, value)

    def status(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(argv, 1, "", "")

    monkeypatch.setattr(subprocess, "run", status)

    assert glab.logged_in(hostname) is logged
