"""The locale files, one per language pacenotes has words for. The hooks read them at
each turn: this module imports nothing that is slow to load."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

LOCALES = Path(__file__).parent / "locales"
DEFAULT_LANG = "en"


def languages() -> list[str]:
    return sorted(path.stem for path in LOCALES.glob("*.json"))


def read(lang: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(
        (LOCALES / f"{lang}.json").read_text(encoding="utf-8")
    )
    return loaded
