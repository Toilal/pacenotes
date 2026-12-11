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
DEFINED = (
    r"^\s*(?:[\w@.()]+\s+)*(?:(?:def|class|function|fn|fun|void|Task"
    r"|mod|module|namespace|object|interface|trait|struct)\s+"
    r"|func\s+(?:\([^)]*\)\s*)?)`?{}`?\s*(?:[(:<{{\[]|extends\b|implements\b|$)"
)
CALLED = (
    r"^\s*(?:(?:it|test|describe|context|specify|scenario|suite)\b[^\"'`]*"
    r"|[\])}}]+\()[\"'`]{}[\"'`]"
)
LONG = re.compile(r"(\"\"\"|''').*?\1|^[ \t]*/\*.*?\*/", re.DOTALL | re.MULTILINE)
NO_END = ("(", ")", "[", "]", "{", "}", '"', "'", "#", "//")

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


def names_a_test(line: str) -> bool:
    return bool(LINK.search(line) or UNLINKED.search(line))


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _defined(lines: list[str], name: str, start: int, end: int) -> int:
    """Where a name is defined, the outermost one, -1 for none or more than one."""
    word = re.escape(name)
    known = re.compile(f"{DEFINED.format(word)}|{CALLED.format(word)}")
    hits = [i for i in range(start, end) if known.search(lines[i])]
    least = min((_indent(lines[i]) for i in hits), default=0)
    outermost = [i for i in hits if _indent(lines[i]) == least]
    return outermost[0] if len(outermost) == 1 else -1


def _block_end(lines: list[str], at: int, end: int) -> int:
    """The first line of code after a definition that is no deeper."""
    for i in range(at + 1, end):
        text = lines[i].strip()
        deeper = _indent(lines[i]) > _indent(lines[at])
        if text and not deeper and not text.startswith(NO_END):
            return i
    return end


def _emptied(text: re.Match[str]) -> str:
    """A string or a comment of several lines, without what it says."""
    count = text[0].count("\n")
    return "\n" * count + '""' if count else text[0]


def line_of(source: str, name: str) -> int:
    """The line of a test in its file, each part of `Class::test` looked for in the one
    before, 0 when it is not there or more than one could be it."""
    lines = LONG.sub(_emptied, source).split("\n")
    at, end = -1, len(lines)
    for part in PARAMETERS.sub("", name).split("::"):
        at = _defined(lines, part.strip(), at + 1, end) if part.strip() else -1
        if at < 0:
            return 0
        end = _block_end(lines, at, end)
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
