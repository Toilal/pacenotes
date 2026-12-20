"""The model a step runs on, for the assistant that runs the CLI: Claude Code's by its
alias, Codex's by a model or a family, the newest model of it Codex offers, and by its
equivalent family for one of Claude Code's aliases."""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from functools import cache

from pacenotes.config import MODELS, Config, ConfigError

CLAUDE = "claude"
CODEX = "codex"
FAMILY = re.compile(r"[a-z]+")
CATALOG = ["codex", "debug", "models"]


class CatalogError(Exception):
    pass


@dataclass(frozen=True)
class Model:
    """The model named, or none with why when the configuration names one that cannot
    be found: the session's model runs."""

    name: str | None
    why: str = ""


def model(config: Config, key: str, assistant: str) -> Model:
    value = config.get(key)
    if isinstance(value, dict):
        value = value.get(assistant)
    if value is None:
        return Model(None)
    if assistant == CLAUDE:
        if value not in MODELS:
            raise ConfigError(
                f"{config.source(key)}: {key}: {value!r} is no model Claude Code runs "
                f"({', '.join(MODELS)}): give one for each assistant, "
                f"{{claude: sonnet, codex: {value}}}"
            )
        return Model(value)
    if value in MODELS:
        value = config.get(f"codex.models.{value}")
    return newest(value) if FAMILY.fullmatch(value) else Model(value)


def check(config: Config, assistant: str, *keys: str) -> None:
    """Refuses, before a command writes anything, a model Claude Code does not run;
    Codex's are only found when used."""
    if assistant == CLAUDE:
        for key in keys:
            model(config, key, assistant)


def newest(family: str) -> Model:
    """The model of that family with the highest version among those Codex lists."""
    try:
        listed = catalog()
    except CatalogError as error:
        return Model(None, f"Codex's models cannot be read: {error}")
    of_family = re.compile(rf"gpt-(\d+(?:\.\d+)*)-{re.escape(family)}")
    versions = [
        (tuple(map(int, found.group(1).split("."))), slug)
        for slug in listed
        if (found := of_family.fullmatch(slug))
    ]
    if not versions:
        return Model(None, f"Codex lists no {family} model")
    return Model(max(versions)[1])


def catalog() -> tuple[str, ...]:
    """The models Codex offers the user, as its model picker lists them, read once
    even when Codex fails to give them."""
    read = _catalog()
    if isinstance(read, CatalogError):
        raise read
    return read


@cache
def _catalog() -> tuple[str, ...] | CatalogError:
    try:
        return _read_catalog()
    except CatalogError as error:
        return error


def _read_catalog() -> tuple[str, ...]:
    try:
        done = subprocess.run(
            CATALOG,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise CatalogError(f"`{' '.join(CATALOG)}` failed: {error}") from None
    if done.returncode:
        raise CatalogError(
            f"`{' '.join(CATALOG)}` failed: {done.stderr.strip() or done.returncode}"
        )
    try:
        data = json.loads(done.stdout)
        models = data["models"] if isinstance(data, dict) else data
        return tuple(
            str(entry["slug"])
            for entry in models
            if entry.get("visibility") == "list" and entry.get("slug")
        )
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise CatalogError(
            f"`{' '.join(CATALOG)}` printed no catalog: {error}"
        ) from None


def native_review(
    config: Config,
    assistant: str,
    level: str,
    args: str,
    key: str = "review.native.model",
    *,
    whole_tree: bool = False,
) -> str:
    """The assistant's native review, at that level, on the commits `args` ends with,
    on the model `key` gives: Claude Code's `code-review` skill, run by a fresh agent
    on that model when there is one, since its fork runs on its caller's; Codex's
    `codex review`, given the model and the effort."""
    chosen = model(config, key, assistant)
    if assistant == CODEX:
        # --base looks for a merge base, which a tree object cannot have.
        base = args.rsplit(" ", 1)[-1].split("...")[0]
        target = (
            f"'Review the changes in git diff {args}'"
            if whole_tree
            else f"--base {base}"
        )
        configured = [f'-c model_reasoning_effort="{level}"']
        if chosen.name:
            configured.append(f'-c review_model="{chosen.name}"')
        return f"`codex review {target} {' '.join(configured)}`{unresolved(chosen)}"
    skill = f'the `code-review` skill, args "{level} {args}"'
    if not chosen.name:
        return skill
    return (
        f"{skill}, run by a fresh agent with model {chosen.name}, which waits for its "
        f"result and answers with all its findings"
    )


def unresolved(chosen: Model) -> str:
    return f" (no model: {chosen.why}, the session's runs)" if chosen.why else ""
