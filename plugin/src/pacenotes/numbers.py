"""The numbers pacenotes writes in contribution mode: `#12`, `local-3` for a change
request of the fork's own repository, and `local#3` for an issue that only its notes
have. The last two are held as -3, one among the change requests, the other among the
issues."""

from __future__ import annotations

import re

LOCAL = "local-"
GIVEN = re.compile(rf"(?:[#!]?|({LOCAL}))([1-9]\d*)")
OWN = "local#"
OWN_ISSUE = re.compile(rf"{OWN}([1-9]\d*)")
TITLED = rf"(?:[#!]|({LOCAL}))(\d+)"
"""`GIVEN` in the text of a merge, its two groups `of` reads."""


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


def issue_given(text: str) -> int | None:
    """The number of an issue a person gave or a list names, None for what is none."""
    own = OWN_ISSUE.fullmatch(text)
    if own:
        return -int(own[1])
    told = re.fullmatch(r"#?([1-9]\d*)", text)
    return int(told[1]) if told else None


def named_issue(number: int) -> str:
    return f"{OWN}{-number}" if number < 0 else f"#{number}"


def typed(number: int) -> str:
    """An issue's number as a command takes it."""
    return named_issue(number) if number < 0 else str(number)


def slug(number: int) -> str:
    """An issue's number in the name of a file or a branch."""
    return written(number)


def no_issue(text: str) -> str:
    """Why a text is the number of no issue."""
    told = GIVEN.fullmatch(text)
    if told and told[1]:
        return (
            f"{text} is a change request of the fork, not {OWN}{told[2]}, an issue "
            "that "
            f"only the fork has: `branch` and `checks` take it with --pr"
        )
    return f"{text!r} is no issue's number, nor {OWN}N"


def no_request(text: str) -> str:
    """Why a text is the number of no change request."""
    own = OWN_ISSUE.fullmatch(text)
    if own:
        return (
            f"{text} is an issue that only the fork has, not {LOCAL}{own[1]}, a change "
            f"request of the fork: give it without --pr"
        )
    return f"{text!r} is no number, nor {LOCAL}N"
