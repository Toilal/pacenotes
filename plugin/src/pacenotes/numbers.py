"""The number of a change request as pacenotes writes it in contribution mode: `#12`,
or `local-3` for one of the fork's own repository, held as -3."""

from __future__ import annotations

import re

LOCAL = "local-"
GIVEN = re.compile(rf"(?:[#!]?|({LOCAL}))([1-9]\d*)")
TITLED = rf"(?:[#!]|({LOCAL}))(\d+)"
"""The same in the text of a merge, its two groups `of` reads."""


def of(local: str | None, number: str) -> int:
    return -int(number) if local else int(number)


def given(text: str) -> int | None:
    """The number a person gave, None for what is none."""
    told = GIVEN.fullmatch(text)
    return of(told[1], told[2]) if told else None


def written(number: int, sign: str = "") -> str:
    return f"{LOCAL}{-number}" if number < 0 else f"{sign}{number}"


def place(number: int) -> tuple[bool, int]:
    """Where it comes in an order: upstream's first, then the lowest."""
    return number < 0, abs(number)
