"""The status block that ends a working turn in a pacenotes repository: three lines,
what is still running, what comes next and what the user is expected to do, in the
language Claude talks to the user in.

Claude Code's hooks ask for it: at session start, the instruction; at a stop, once, when
a turn that called tools ends without it. Both let the session go on untouched in a
session that is not interactive, outside a pacenotes repository, when the configuration
turns it off, and on any error.

A session waits for them at each turn: what is slow to import (`config`, `templates`,
`decisions`) is imported only once the answer depends on it."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator, Mapping
from functools import cache
from pathlib import Path
from typing import Any

from pacenotes.locales import DEFAULT_LANG, languages, read

PARTS = ("in_progress", "next", "waiting")
TAIL_BYTES = 8 * 1024 * 1024
BLOCK_BYTES = 64 * 1024
INSTRUCTIONS = ("CLAUDE.md", ".claude/CLAUDE.md", "AGENTS.md", ".claude/AGENTS.md")
ISSUE_TEMPLATES = (".github/ISSUE_TEMPLATE", ".gitlab/issue_templates")
_EMPHASIS = str.maketrans("", "", "*_`")
_COLON = re.compile("[:\uff1a]")
_MARKER = re.compile(r"^(?:[-\u2022>]|\d+[.)])\s*")
_LIST_ITEM = re.compile(r"\s*(?:[-*\u2022]|\d+[.)])\s")


@cache
def labels() -> dict[str, tuple[str, ...]]:
    """Each locale's three labels, then its word for nothing."""
    return {
        lang: tuple(status[part] for part in (*PARTS, "nothing"))
        for lang in languages()
        for status in [read(lang)["status"]]
    }


def _block(words: tuple[str, ...]) -> str:
    in_progress, next_, waiting, nothing = words
    return (
        f"{in_progress}: <what is still running, or {nothing}>\n"
        f"{next_}: <the next step>\n"
        f"{waiting}: <what you expect from the user, or {nothing}>"
    )


def _languages() -> str:
    return "\n".join(
        f"- {lang}: {' / '.join(words)}"
        for lang, words in labels().items()
        if lang != DEFAULT_LANG
    )


def _format() -> str:
    return (
        f"{_block(labels()[DEFAULT_LANG])}\n"
        "Several things expected from the user go under its last label, one list "
        "item each. A closing question, such as one asking to approve an action, may "
        "follow the block, in a paragraph of its own; nothing else does.\n"
        "Write it in the language you talk to the user in: its three labels and its "
        "word for nothing are, by language code,\n"
        f"{_languages()}\n"
        "and any other language takes the English ones."
    )


def instruction() -> str:
    return (
        "In this session, when a turn calls tools, end its last message (the one that "
        "hands control back to the user) with the status block, its three lines "
        f"last:\n{_format()}\n"
        "A message that only waits on work running in the background hands control "
        "back too: it ends with the block. A turn without any tool call needs no "
        "block."
    )


def reason() -> str:
    return (
        "End your message with the status block, its three lines last:\n"
        f"{_format()}\n"
        "Add only this block, without repeating the rest of your message."
    )


def _matches(line: str, label: str, empty: bool = False) -> bool:
    cleaned = _MARKER.sub("", line.translate(_EMPHASIS).strip())
    parts = _COLON.split(cleaned, maxsplit=1)
    if len(parts) != 2:
        return False
    name, value = parts
    named = " ".join(name.split()).casefold() == label.casefold()
    return named and (empty or bool(value.strip()))


def _labelled(block: list[str], listed: bool) -> bool:
    return len(block) == len(PARTS) and any(
        all(map(_matches, block[:-1], words[: len(PARTS) - 1]))
        and _matches(block[-1], words[len(PARTS) - 1], empty=listed)
        for words in labels().values()
    )


def _ends_with_labels(lines: list[str]) -> bool:
    """Whether the lines end with the three labels, then only list items in the same
    paragraph, an item going on over indented lines, which let the last label's value
    be empty; a block written as a list is a block too."""
    end, continued = len(lines), False
    while True:
        written = [line for line in lines[:end] if line.strip()]
        last = end and lines[end - 1].strip()
        if (
            not continued
            and last
            and _labelled(written[-len(PARTS) :], end < len(lines))
        ):
            return True
        line = lines[end - 1] if end else ""
        if _LIST_ITEM.match(line):
            continued = False
        elif line[:1].isspace() and line.strip():
            continued = True
        else:
            return False
        end -= 1


def has_block(message: str) -> bool:
    """Whether the message ends with the block, in the labels of one locale: its three
    lines, then the things expected from the user listed under the last one, then at
    most one closing paragraph that asks a question."""
    paragraphs = re.split(r"\n\s*\n", message.strip())
    if _ends_with_labels(message.strip().splitlines()):
        return True
    closing = paragraphs[-1].translate(_EMPHASIS).strip()
    if not closing.endswith(("?", "\uff1f")):
        return False
    return _ends_with_labels("\n\n".join(paragraphs[:-1]).splitlines())


def interactive(env: Mapping[str, str]) -> bool:
    return not env.get("CI") and not env.get("CLAUDE_CODE_ENTRYPOINT", "").startswith(
        "sdk-"
    )


def _names_pacenotes(root: Path) -> bool:
    """Whether the checkout at `root` may be set up with pacenotes: one of the files
    that tell it names pacenotes, wherever in its text."""
    if (root / ".pacenotes").exists():
        return True
    files = [root / name for name in INSTRUCTIONS]
    for folder in ISSUE_TEMPLATES:
        files += (root / folder).glob("*.md")
    return any(path.is_file() and b"pacenotes:" in path.read_bytes() for path in files)


def _checkout(cwd: object) -> Path | None:
    """The checkout holding `cwd`, when it may be set up with pacenotes."""
    start = Path(cwd if isinstance(cwd, str) and cwd else os.getcwd()).absolute()
    checkouts = (at for at in (start, *start.parents) if (at / ".git").exists())
    root = next(checkouts, None)
    return root if root is not None and _names_pacenotes(root) else None


def _set_up(root: Path) -> bool:
    from pacenotes.config import NOTES_FILE, REPO_FILE

    if any((root / file).is_file() for file in (REPO_FILE, NOTES_FILE)):
        return True
    from pacenotes.decisions import where_told
    from pacenotes.templates import glance, issue_templates, marked

    return any(marked(glance(path)) for path in issue_templates(root)) or bool(
        where_told(root)
    )


def asked_in(cwd: object) -> bool:
    """Whether the block is asked for in a session at `cwd`: a checkout set up with
    pacenotes (its configuration, or a fork's with its notes, an issue template of its
    own carrying pacenotes' marker, or the line `setup` adds to its `CLAUDE.md` or
    `AGENTS.md`, for one that inherits its templates), where neither the
    configuration in force nor the personal files alone turn it off, so a repository
    never turns it on for whoever turned it off."""
    root = _checkout(cwd)
    if root is None or not _set_up(root):
        return False
    from pacenotes.config import load, personal

    return all(said(root).get("status_block") for said in (personal, load))


def _reversed_lines(path: Path) -> Iterator[bytes]:
    """The lines of the file's last `TAIL_BYTES`, the last first, read in blocks that
    double: the turn's last tool call is most often near the end."""
    with path.open("rb") as handle:
        end = handle.seek(0, os.SEEK_END)
        floor, size, rest = max(0, end - TAIL_BYTES), BLOCK_BYTES, b""
        while end > floor:
            start = max(floor, end - size)
            handle.seek(start)
            rest, *lines = (handle.read(end - start) + rest).split(b"\n")
            yield from reversed(lines)
            end, size = start, size * 2
        yield rest


def _reversed_entries(transcript: Path) -> Iterator[dict[str, Any]]:
    for raw in _reversed_lines(transcript):
        try:
            entry = json.loads(raw)
        except ValueError:
            continue
        if isinstance(entry, dict):
            yield entry


def _marker(entry: dict[str, Any]) -> bool | None:
    """True: a tool call of the current turn. False: the prompt that opened it. None:
    neither: a tool's result, an injected message, a compaction's summary, a
    subagent's entry."""
    if entry.get("isSidechain"):
        return None
    kind = entry.get("type")
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    blocks = (
        [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
    )
    if kind == "assistant":
        return True if any(b.get("type") == "tool_use" for b in blocks) else None
    if kind != "user" or entry.get("isMeta") or entry.get("isCompactSummary"):
        return None
    if any(b.get("type") == "tool_result" for b in blocks):
        return None
    return False


def turn_used_tools(transcript: Path) -> bool:
    """Whether the current turn, the end of the transcript, called a tool."""
    for entry in _reversed_entries(transcript):
        marker = _marker(entry)
        if marker is not None:
            return marker
    return False


def session_start(event: Mapping[str, Any], env: Mapping[str, str]) -> dict[str, Any]:
    """The SessionStart hook's output: the instruction, or nothing."""
    if not interactive(env) or not asked_in(event.get("cwd")):
        return {}
    return {
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": instruction(),
        }
    }


def stop(event: Mapping[str, Any], env: Mapping[str, str]) -> dict[str, Any]:
    """The Stop hook's output: a block asking for the status block, or nothing."""
    if not interactive(env) or event.get("stop_hook_active"):
        return {}
    message = event.get("last_assistant_message")
    if not isinstance(message, str) or not message.strip() or has_block(message):
        return {}
    transcript = event.get("transcript_path")
    if not isinstance(transcript, str) or not transcript:
        return {}
    cwd = event.get("cwd")
    if _checkout(cwd) is None or not turn_used_tools(Path(transcript)):
        return {}
    if not asked_in(cwd):
        return {}
    return {"decision": "block", "reason": reason()}
