"""The text of a fork's configuration, one key set or removed at a time: only what the
key needs is changed, the comments, the order and the layout stay as they were."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import Any

from pacenotes import config
from pacenotes.config import BY_NAME, GROUPS, ConfigError

ADDRESS = "fork set"
PLAIN = re.compile(r"[A-Za-z0-9][\w./-]*")
NULLS = ("null", "Null", "NULL", "~")
GONE = object()
"""What a key removed is given, in place of a value."""

Entry = tuple[Any, Any]
Span = tuple[int, int, str]
"""What the text from one index to another becomes."""


def value_of(name: str, words: list[str]) -> Any:
    """The value a command line's words give to that key, refused as in any file."""
    key = config.settable(name)
    if key is None:
        what = "a group of keys, set one of them" if name in GROUPS else "no key"
        raise ConfigError(f"{ADDRESS}: {name} is {what}")
    if key.personal:
        raise ConfigError(
            f"{ADDRESS}: {name} is yours alone to choose, not the fork's: set it in "
            f"~/{config.REPO_FILE.as_posix()}"
        )
    values = [_read(word) for word in words]
    given = values[0]
    if isinstance(key.default, list):
        if len(values) > 1 or not (given is None or isinstance(given, list)):
            given = values
    elif len(values) > 1:
        raise ConfigError(f"{ADDRESS}: {name} takes one value")
    elif given is not None and not key.valid(given) and key.valid(words[0]):
        given = words[0]
    config.check(key, given, ADDRESS)
    if given in key.repo_values:
        raise ConfigError(
            f"{ADDRESS}: {name}: {given} is no fork's to choose: its issues are "
            f"upstream's"
        )
    return given


def _read(word: str) -> Any:
    """The word as YAML has it, itself when that says nothing."""
    try:
        found = _yaml().load(word)
    except Exception:
        return word
    return word if found is None and word.strip() not in NULLS else found


def put(text: str, name: str, value: Any, shown: str) -> str:
    """The text once the key has the value."""
    if config.given(_flow({name: value}), shown).items() <= (
        config.given(text, shown).items()
    ):
        return text
    changed = _changed(text, name, value)
    expected = {
        **config.given(text, shown),
        **config.given(_flow({name: value}), shown),
    }
    return _checked(changed, expected, name, shown)


def drop(text: str, name: str, shown: str) -> str:
    """The text without the key, or without any key of the group."""
    kept = {
        key: value
        for key, value in config.given(text, shown).items()
        if key != name and not key.startswith(f"{name}.")
    }
    changed = text
    while (after := _changed(changed, name, GONE)) != changed:
        changed = after
    return text if changed == text else _checked(changed, kept, name, shown)


def _checked(text: str, expected: dict[str, Any], name: str, shown: str) -> str:
    """The text, refused unless it says what is expected and nothing else."""
    try:
        said = config.given(text, shown)
    except ConfigError:
        said = None
    if said != expected:
        raise ConfigError(
            f"{shown}: {name} cannot be changed as the file is written, without "
            f"changing something else: edit it by hand, commit and push it"
        )
    return text


def _yaml() -> Any:
    from ruamel.yaml import YAML

    return YAML(typ="safe", pure=True)


def _changed(text: str, name: str, value: Any) -> str:
    try:
        root = _yaml().compose(text)
    except Exception:
        return text
    if root is None or root.id == "scalar":
        return text if value is GONE else _line(text) + _block(name, value, 0)
    if root.id != "mapping":
        return text
    for start, end, new in sorted(_spans(text, root, name, "", value), reverse=True):
        text = text[:start] + new + text[end:]
    return text


def _spans(text: str, node: Any, name: str, prefix: str, value: Any) -> list[Span]:
    """What to change of the mapping, whose keys come after `prefix`."""
    entry = _entry(node, name, prefix)
    if entry is None:
        return [] if value is GONE else [_added(text, node, name, prefix, value)]
    key, old = entry
    full = f"{prefix}{key.value}"
    if full == name:
        if value is GONE:
            return _removed(text, node, entry)
        if old.id == "sequence" and not old.flow_style:
            items = _items(text, old, value)
            if items is not None:
                return items
        return _replaced(text, entry, _flow(value))
    if old.id == "mapping":
        if value is GONE and _holds_only(old, name, f"{full}."):
            return _removed(text, node, entry)
        return _spans(text, old, name, f"{full}.", value)
    if value is GONE and name not in BY_NAME and name not in GROUPS:
        return []
    return _replaced(text, entry, _flow(_spread(full, _said(old), name, value)))


def _entry(node: Any, name: str, prefix: str) -> Entry | None:
    """The last entry that gives the key, else the last one that may hold it."""
    entries: list[Entry] = [(k, v) for k, v in node.value if k.id == "scalar"]
    exact = [e for e in entries if f"{prefix}{e[0].value}" == name]
    above = [e for e in entries if name.startswith(f"{prefix}{e[0].value}.")]
    return next(reversed(exact or above), None)


def _holds_only(node: Any, name: str, prefix: str) -> bool:
    if len(node.value) != 1:
        return False
    key, below = node.value[0]
    full = f"{prefix}{key.value}"
    return full == name or (
        below.id == "mapping" and _holds_only(below, name, f"{full}.")
    )


def _said(node: Any) -> Any:
    return None if node.value in ("", *NULLS) else node.value


def _spread(full: str, old: Any, name: str, value: Any) -> dict[str, Any]:
    """What one value given for a whole group says of each key under it, that key
    changed."""
    found: dict[str, Any] = {}
    for key in BY_NAME:
        if not key.startswith(f"{full}."):
            continue
        part = key.removeprefix(f"{full}.").split(".")[0]
        below = f"{full}.{part}"
        if below == name:
            found[part] = value
        elif name.startswith(f"{below}."):
            found[part] = _spread(below, old, name, value)
        else:
            found[part] = old
    return {part: said for part, said in found.items() if said is not GONE}


# Where things are in the text


def _colon(text: str, key: Any) -> int:
    """The index after the colon of a key."""
    return text.index(":", key.end_mark.index) + 1


def _end(text: str, entry: Entry) -> int:
    """Where an entry's last word ends: a block's own mark is after the comments that
    follow it."""
    key, node = entry
    if node.start_mark.index == node.end_mark.index:
        return _colon(text, key)
    if node.id == "scalar" or node.flow_style:
        return int(node.end_mark.index)
    if node.id == "mapping":
        return _end(text, node.value[-1])
    return int(node.value[-1].end_mark.index)


def _is_block(node: Any) -> bool:
    return node.id != "scalar" and not node.flow_style


def _whole_lines(text: str, start: int, end: int) -> Span:
    after = text.find("\n", end)
    return text.rfind("\n", 0, start) + 1, len(text) if after < 0 else after + 1, ""


def _lines(text: str, entry: Entry) -> Iterator[Span]:
    """The lines of an entry of a block, those of comments alone left out."""
    key, node = entry
    if _is_block(node):
        yield _whole_lines(text, key.start_mark.index, _colon(text, key))
        yield from _lines_below(text, node)
    else:
        yield _whole_lines(text, key.start_mark.index, _end(text, entry))


def _lines_below(text: str, node: Any) -> Iterator[Span]:
    if node.id == "mapping":
        for entry in node.value:
            yield from _lines(text, entry)
    else:
        for item in node.value:
            yield _whole_lines(text, item.start_mark.index, item.end_mark.index)


# The changes


def _replaced(text: str, entry: Entry, new: str) -> list[Span]:
    key, node = entry
    colon = _colon(text, key)
    if _is_block(node):
        return [(colon, colon, f" {new}"), *_lines_below(text, node)]
    if node.start_mark.index == node.end_mark.index:
        return [(colon, colon, f" {new}")]
    return [(node.start_mark.index, node.end_mark.index, new)]


def _removed(text: str, node: Any, entry: Entry) -> list[Span]:
    if not node.flow_style:
        return list(_lines(text, entry))
    start, end = entry[0].start_mark.index, _end(text, entry)
    following = re.compile(r"[ \t]*,[ \t]*").match(text, end)
    if following:
        return [(start, following.end(), "")]
    before = re.search(r"\s*,\s*\Z", text[:start])
    return [(before.start() if before else start, end, "")]


def _added(text: str, node: Any, name: str, prefix: str, value: Any) -> Span:
    if node.flow_style:
        rest = name.removeprefix(prefix)
        inside = _flow(_nested(rest, value))[1:-1]
        if not node.value:
            at = node.start_mark.index + 1
            return at, at, inside
        at = _end(text, node.value[-1])
        return at, at, f", {inside}"
    _, at, _ = _whole_lines(text, 0, _end(text, node.value[-1]))
    line = "" if text[:at].endswith("\n") else "\n"
    indent = node.value[0][0].start_mark.column
    return at, at, line + _block(name.removeprefix(prefix), value, indent)


def _items(text: str, node: Any, value: Any) -> list[Span] | None:
    """The changes to a list written one item a line, each item kept with its comment;
    None when they would not give the items in the order asked."""
    items = {str(item.value): item for item in node.value}
    if not isinstance(value, list) or not value or len(items) != len(node.value):
        return None
    asked = [str(item) for item in value]
    kept = [item for item in items if item in asked]
    new = asked[len(kept) :]
    if asked[: len(kept)] != kept or set(new) & set(items):
        return None
    spans = [
        _whole_lines(text, item.start_mark.index, item.end_mark.index)
        for said, item in items.items()
        if said not in asked
    ]
    if new:
        last = node.value[-1].end_mark.index
        _, at, _ = _whole_lines(text, last, last)
        line = "" if text[:at].endswith("\n") else "\n"
        dash = " " * node.start_mark.column + "- "
        spans.append((at, at, line + "".join(f"{dash}{item}\n" for item in new)))
    return spans


def _line(text: str) -> str:
    return text if not text or text.endswith("\n") else f"{text}\n"


def _nested(name: str, value: Any) -> dict[str, Any]:
    first, _, rest = name.partition(".")
    return {first: _nested(rest, value) if rest else value}


def _block(name: str, value: Any, indent: int) -> str:
    first, _, rest = name.partition(".")
    start = f"{' ' * indent}{first}:"
    if rest:
        return f"{start}\n{_block(rest, value, indent + 2)}"
    return f"{start} {_flow(value)}\n"


def _flow(value: Any) -> str:
    """The value on one line, as YAML reads it back."""
    if isinstance(value, dict):
        return "{" + ", ".join(f"{k}: {_flow(v)}" for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ", ".join(map(_flow, value)) + "]"
    if isinstance(value, str) and PLAIN.fullmatch(value) and _read(value) == value:
        return value
    return json.dumps(value, ensure_ascii=False)
