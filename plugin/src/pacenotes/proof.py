"""A proof as its host shows it, an emoji for its kind and its tests as links, and
back to what was given."""

from __future__ import annotations

import ast
import re
import warnings
from collections.abc import Callable, Iterator
from pathlib import Path
from urllib.parse import unquote

from pacenotes import git
from pacenotes.host import Addresses

TEST, CI, COMMAND, SEEN, LATER = "🧪", "🤖", "💻", "👁️", "🚀"
SHOWN = re.compile("^(🧪|🤖|💻|👁️?|🚀) (.*)$")
FILE = r"[^\s:`,]+\.\w+"
NAMED = re.compile(
    rf"(?P<before>^|,\s*)(?:`(?P<quoted_file>{FILE})::(?P<quoted>[^`]+)`"
    rf"|(?P<file>{FILE})::(?P<name>(?:\[[^\]]*\]|(?!,\s|,{FILE}::|\s*`)[^`])+))"
)
# A test pacenotes linked: to its file at a full commit, at its line.
LINK = re.compile(r"\[`([^`]+)`\]\(\S+?/[0-9a-f]{40}/([^)#\s]+)(?:#[^)\s]*)?\)")
UNLINKED = re.compile(r"`([^\s:`]+\.\w+::[^`]+)`")
CODE = re.compile(r"`[^`]+`")
PARAMETERS = re.compile(r"(?<=\w)\[.*\]$")
MODIFIERS = r"^\s*(?:[\w@.()]+\s+)*"
BLOCKS = r"class|mod|module|namespace|object|interface|trait|struct"
SUITES = r"[xf]?(?:describe|context)|suite"
DEFINED = (
    rf"{MODIFIERS}(?:(?:def|function|fn|fun|void|Task|{BLOCKS})\s+"
    r"|func\s+(?:\([^)]*\)\s*)?)`?{}`?\s*(?:[(:<{{\[]|extends\b|implements\b|$)"
)
CALLED = (
    rf"^\s*(?:(?:it|test|specify|scenario|{SUITES})\b[^\"'`]*"
    r"|[\])}}]+\()[\"'`]{}[\"'`]"
)
BLOCK = re.compile(
    rf"{MODIFIERS}(?:{BLOCKS})\s+\w|^\s*(?:[\w.]+\.)?(?:{SUITES})\s*[.(\"'`]"
)
COMMENT = re.compile(r"^([ \t]*)/\*.*?\*/[ \t]*", re.DOTALL | re.MULTILINE)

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


def never(text: str) -> bool:
    return False


def shown(
    text: str, locate: Locate = nowhere, is_run: Callable[[str], bool] = never
) -> str:
    """`is_run`: whether the text names a check run of the host."""
    tests = linked_tests(text, locate)
    if tests:
        return f"{TEST} {tests}"
    if is_run(text):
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


def _only[Hit](hits: list[tuple[int, Hit]]) -> Hit | None:
    """The outermost of what was found, each with its depth, when there is only one."""
    least = min((depth for depth, _ in hits), default=0)
    outermost = [hit for depth, hit in hits if depth == least]
    return outermost[0] if len(outermost) == 1 else None


def _definitions(
    node: ast.AST, depth: int = 0
) -> Iterator[tuple[int, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef]]:
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            yield depth, child
            yield from _definitions(child, depth + 1)
        elif not isinstance(child, ast.expr):
            yield from _definitions(child, depth)


def _line_in_python(tree: ast.AST, names: list[str]) -> int:
    line = 0
    for name in names:
        found = _only([hit for hit in _definitions(tree) if hit[1].name == name])
        if found is None:
            return 0
        tree, line = found, found.lineno
    return line


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _line_in_text(lines: list[str], names: list[str]) -> int:
    """Found by the words that define it. A block goes on until the next one that is no
    deeper: any other line may be the text of a string."""
    at, end, depth = -1, len(lines), -1
    for name in names:
        word = re.escape(name)
        known = re.compile(f"{DEFINED.format(word)}|{CALLED.format(word)}")
        hits = [(_indent(lines[i]), i) for i in range(at + 1, end)]
        found = _only(
            [hit for hit in hits if hit[0] > depth and known.search(lines[hit[1]])]
        )
        if found is None:
            return 0
        at, depth = found, _indent(lines[found])
        blocks = (i for i in range(at + 1, end) if BLOCK.search(lines[i]))
        end = next((i for i in blocks if _indent(lines[i]) <= depth), end)
    return at + 1


def line_of(source: str, name: str) -> int:
    """The line of a test in its file, each part of `Class::test` looked for in the one
    before, 0 when it is not there or more than one could be it."""
    names = [part.strip() for part in PARAMETERS.sub("", name).split("::")]
    if not all(names):
        return 0
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        code = COMMENT.sub(lambda it: "\n" * it[0].count("\n") + it[1], source)
        return _line_in_text(code.split("\n"), names)
    return _line_in_python(tree, names)


def at_commit(addresses: Addresses, commit: str, root: Path) -> Locate:
    """Links to the tests as they are in that commit of the checkout."""

    def locate(path: str, name: str) -> str:
        path = path.removeprefix("./")
        source = git.file_at(commit, path, root)
        if source is None:
            return ""
        return addresses.file(commit, path, line_of(source, name))

    return locate
