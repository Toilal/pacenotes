"""A proof as GitHub shows it, an emoji for its kind and its tests as links, and back to
what was given."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote, unquote

from pacenotes import git

TEST, CI, COMMAND, SEEN, LATER = "🧪", "🤖", "💻", "👁️", "🚀"
SHOWN = re.compile("^(🧪|🤖|💻|👁️?|🚀) (.*)$")
FILE = r"[^\s:`,]+\.\w+"
NAMED = re.compile(
    rf"(?P<before>^|,\s*)(?:`(?P<quoted_file>{FILE})::(?P<quoted>[^`]+)`"
    rf"|(?P<file>{FILE})::(?P<name>(?:\[[^\]]*\]|(?!,\s|,{FILE}::|\s*`)[^`])+))"
)
LINK = re.compile(r"\[`([^`]+)`\]\(\S+?/blob/[0-9a-f]{40}/([^)#\s]+)(?:#L\d+)?\)")
UNLINKED = re.compile(r"`([^\s:`]+\.\w+::[^`]+)`")
RUN = re.compile(r"https://\S+/actions/runs/\d+")
CODE = re.compile(r"`[^`]+`")
PARAMETERS = re.compile(r"(?<=\w)\[.*\]$")
DEFINED = r"\b(?:def|class|func|function|fn|fun|void)\s+{}\b"
WRITTEN = r"(?<!\w){}(?!\w)"

Locate = Callable[[str, str], str]
"""The link to a test, from its file and its name, '' when it has none."""


def nowhere(path: str, name: str) -> str:
    return ""


def linked_tests(text: str, locate: Locate) -> str:
    """The tests a text names, separated by commas, each as a link, '' without any.
    A name that holds a comma and a space goes between backticks, but in brackets."""

    def linked(test: re.Match[str]) -> str:
        path = test["quoted_file"] or test["file"]
        name = test["quoted"] or test["name"]
        url = locate(path, name)
        return test["before"] + (f"[`{name}`]({url})" if url else f"`{path}::{name}`")

    line, count = NAMED.subn(linked, text)
    return line if count else ""


def shown(text: str, locate: Locate = nowhere) -> str:
    tests = linked_tests(text, locate)
    if tests:
        return f"{TEST} {tests}"
    if RUN.search(text):
        return f"{CI} {text}"
    return f"{COMMAND if CODE.search(text) else SEEN} {text}"


def shown_later(text: str) -> str:
    return f"{LATER} {text}"


def given(line: str) -> tuple[str, str] | None:
    """The kind of a proof shown and the text it was given as, None for another line."""
    found = SHOWN.match(line)
    if not found:
        return None
    kind, text = found[1], found[2].strip()
    if kind == TEST:
        text = LINK.sub(lambda link: f"{unquote(link[2])}::{link[1]}", text)
        text = UNLINKED.sub(r"\1", text)
    return kind, text


def line_of(source: str, name: str) -> int:
    """The line of a test in its file, each part of `Class::test` looked for after the
    one before, 0 when it is not there."""
    lines = source.splitlines()
    at = 0
    for part in PARAMETERS.sub("", name).split("::"):
        word = re.escape(part.strip())
        if not word:
            return 0
        for pattern in (DEFINED, WRITTEN):
            hits = (
                index
                for index in range(at, len(lines))
                if re.search(pattern.format(word), lines[index])
            )
            hit = next(hits, None)
            if hit is not None:
                break
        else:
            return 0
        at = hit
    return at + 1


def at_commit(repo_url: str, commit: str, root: Path) -> Locate:
    """Links to the tests as they are in that commit of the checkout."""

    def locate(path: str, name: str) -> str:
        path = path.removeprefix("./")
        source = git.file_at(commit, path, root)
        if source is None:
            return ""
        line = line_of(source, name)
        anchor = f"#L{line}" if line else ""
        return f"{repo_url}/blob/{commit}/{quote(path)}{anchor}"

    return locate
