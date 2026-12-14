from __future__ import annotations

import json
import subprocess
from collections.abc import Iterator
from typing import Any

import pytest

from pacenotes import models
from pacenotes.config import Config, ConfigError
from pacenotes.models import CatalogError, Model, model, newest

LISTED = (
    "gpt-6.2-sol",
    "gpt-6.3-astra",
    "gpt-6.2-astra",
    "gpt-6.1-terra",
    "gpt-6.1-sol",
    "gpt-6-luna",
)


CATALOG = models._catalog


@pytest.fixture(autouse=True)
def fresh_catalog() -> Iterator[None]:
    CATALOG.cache_clear()
    yield
    CATALOG.cache_clear()


@pytest.fixture
def listed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(models, "catalog", lambda: LISTED)


def _config(**values: Any) -> Config:
    return Config(values=values, sources=dict.fromkeys(values, "~/.pacenotes/x.yaml"))


def test_a_key_unset_names_no_model_for_either_assistant() -> None:
    assert model(_config(), "review.native.model", "claude") == Model(None)
    assert model(_config(), "review.native.model", "codex") == Model(None)


@pytest.mark.usefixtures("listed")
@pytest.mark.parametrize(
    ("value", "claude", "codex"),
    [
        ({"claude": "haiku", "codex": "gpt-6.1-sol"}, "haiku", "gpt-6.1-sol"),
        ({"claude": "haiku"}, "haiku", None),
        ({"codex": "sol"}, None, "gpt-6.2-sol"),
        ({"codex": "opus"}, None, "gpt-6.3-astra"),
    ],
)
def test_a_value_for_each_assistant_gives_each_its_own(
    value: dict[str, str], claude: str | None, codex: str | None
) -> None:
    config = _config(**{"review.native.model": value})

    assert model(config, "review.native.model", "claude").name == claude
    assert model(config, "review.native.model", "codex").name == codex


@pytest.mark.usefixtures("listed")
@pytest.mark.parametrize(
    ("alias", "codex"),
    [
        ("fable", "gpt-6.3-astra"),
        ("opus", "gpt-6.3-astra"),
        ("sonnet", "gpt-6.2-sol"),
        ("haiku", "gpt-6-luna"),
    ],
)
def test_a_claude_alias_gives_codex_the_newest_of_its_equivalent_family(
    alias: str, codex: str
) -> None:
    config = _config(**{"review.analysis.first.model": alias})

    assert model(config, "review.analysis.first.model", "claude").name == alias
    assert model(config, "review.analysis.first.model", "codex").name == codex


@pytest.mark.usefixtures("listed")
def test_the_configuration_replaces_an_equivalent() -> None:
    config = _config(
        **{"audit.model": "sonnet", "codex.models.sonnet": "terra"},
    )

    assert model(config, "audit.model", "codex").name == "gpt-6.1-terra"


@pytest.mark.usefixtures("listed")
def test_audit_unset_gives_codex_the_newest_astra() -> None:
    assert model(Config(), "audit.model", "claude").name == "fable"
    assert model(Config(), "audit.model", "codex").name == "gpt-6.3-astra"


@pytest.mark.usefixtures("listed")
def test_a_model_named_in_full_is_given_to_codex_as_it_is() -> None:
    config = _config(**{"review.native.model": "gpt-6.2-astra"})

    assert model(config, "review.native.model", "codex").name == "gpt-6.2-astra"


def test_a_plain_value_claude_code_does_not_run_is_refused_under_it() -> None:
    config = _config(**{"review.native.model": "gpt-6.2-astra"})

    with pytest.raises(ConfigError) as refused:
        model(config, "review.native.model", "claude")

    assert str(refused.value) == (
        "~/.pacenotes/x.yaml: review.native.model: 'gpt-6.2-astra' is no model "
        "Claude Code runs (sonnet, opus, haiku, fable): give one for each assistant, "
        "{claude: sonnet, codex: gpt-6.2-astra}"
    )


def test_a_family_is_its_highest_version_by_number(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    listed = ("gpt-6.9-astra", "gpt-6.10-astra", "gpt-7-astra-mini", "gpt-astra")
    monkeypatch.setattr(models, "catalog", lambda: listed)

    assert newest("astra") == Model("gpt-6.10-astra")


@pytest.mark.usefixtures("listed")
def test_a_family_codex_lists_no_model_of_names_none_and_why() -> None:
    assert newest("nova") == Model(None, "Codex lists no nova model")


def test_a_catalog_that_cannot_be_read_names_no_model_and_why(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unread() -> tuple[str, ...]:
        raise CatalogError("`codex debug models` failed: not found")

    monkeypatch.setattr(models, "catalog", unread)

    assert newest("astra") == Model(
        None, "Codex's models cannot be read: `codex debug models` failed: not found"
    )


def _ran(
    monkeypatch: pytest.MonkeyPatch, stdout: str = "", returncode: int = 0
) -> list[list[str]]:
    calls: list[list[str]] = []

    def run(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        return subprocess.CompletedProcess(args, returncode, stdout, "no login")

    monkeypatch.setattr(subprocess, "run", run)
    return calls


def test_the_catalog_is_what_codex_lists_of_its_models(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    printed = {
        "models": [
            {"slug": "gpt-6.3-astra", "visibility": "list"},
            {"slug": "gpt-reserve", "visibility": "hide"},
            {"slug": "gpt-6-luna", "visibility": "list"},
        ]
    }
    calls = _ran(monkeypatch, json.dumps(printed))

    assert models.catalog() == ("gpt-6.3-astra", "gpt-6-luna")
    assert models.catalog() == ("gpt-6.3-astra", "gpt-6-luna")
    assert calls == [["codex", "debug", "models"]]


@pytest.mark.parametrize(
    ("stdout", "returncode", "why"),
    [
        ("", 1, "`codex debug models` failed: no login"),
        ("not json", 0, "`codex debug models` printed no catalog"),
        ('{"models": [3]}', 0, "`codex debug models` printed no catalog"),
    ],
)
def test_a_catalog_codex_does_not_give_is_said(
    monkeypatch: pytest.MonkeyPatch, stdout: str, returncode: int, why: str
) -> None:
    _ran(monkeypatch, stdout, returncode)

    with pytest.raises(CatalogError, match=why):
        models.catalog()


def test_a_codex_that_cannot_start_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(args: list[str], **kwargs: Any) -> None:
        raise FileNotFoundError(2, "No such file", "codex")

    monkeypatch.setattr(subprocess, "run", missing)

    with pytest.raises(CatalogError, match="`codex debug models` failed"):
        models.catalog()


def test_a_catalog_codex_fails_to_give_is_asked_for_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _ran(monkeypatch, returncode=1)

    for _ in range(2):
        with pytest.raises(CatalogError):
            models.catalog()

    assert calls == [["codex", "debug", "models"]]
