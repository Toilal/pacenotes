"""`setup --map OLD=NEW`: one of pacenotes' labels given to the open issues that carry
one of the repository's own, which they keep."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from pacenotes import gh
from pacenotes.schema import LABELS

OURS = {label.name for label in LABELS}


class MappingError(Exception):
    pass


@dataclass(frozen=True)
class LabelMap:
    old: str
    new: str

    @property
    def group(self) -> str:
        return group(self.new)


def group(name: str) -> str:
    """The group of one of pacenotes' labels: what comes before its colon."""
    return name.split(":", 1)[0]


def every_label(repo: str | None) -> list[dict[str, Any]]:
    """The repository's labels, all of them, page after page."""
    every = gh.api(
        "labels?per_page=100",
        repo,
        "--paginate",
        "--jq",
        ".[] | {name, color, description}",
    )
    return [json.loads(line) for line in every.splitlines()]


def read(
    written: Iterable[str],
    existing: Iterable[Mapping[str, Any]],
    renamed: Mapping[str, str],
) -> list[LabelMap]:
    """The mappings, each `OLD` by the name the repository gives it; refused, naming
    the mapping, before anything changes. `renamed`: pacenotes' labels the repository
    has under another name, by that name in lower case, which `setup` renames."""
    names = {str(label["name"]).lower(): str(label["name"]) for label in existing}
    mappings: list[LabelMap] = []
    for text in written:
        old, equals, new = text.rpartition("=")
        old, new = old.strip(), new.strip()
        if not equals or not old or not new:
            raise MappingError(f"--map {text!r}: write it OLD=NEW")
        if new not in OURS:
            raise MappingError(f"--map {text!r}: {new} is not one of pacenotes' labels")
        if old.lower() not in names:
            raise MappingError(f"--map {text!r}: the repository has no label {old}")
        if old.lower() in renamed:
            raise MappingError(
                f"--map {text!r}: {old} is pacenotes' {renamed[old.lower()]}, "
                f"which setup gives its name"
            )
        mapping = LabelMap(names[old.lower()], new)
        if any(m.old == mapping.old and m.group == mapping.group for m in mappings):
            raise MappingError(
                f"--map {text!r}: {mapping.old} is mapped twice to a "
                f"{mapping.group} label"
            )
        mappings.append(mapping)
    return mappings


def _carrying(old: str, repo: str | None) -> list[tuple[int, list[str]]]:
    """The open issues carrying the label, pull requests aside."""
    # `gh issue list --label` is a search, which stops at 1000 results.
    every = gh.api(
        f"issues?labels={quote(old)}&state=open&per_page=100",
        repo,
        "--paginate",
        "--jq",
        ".[] | select(.pull_request == null) | {number, labels: [.labels[].name]}",
    )
    found = map(json.loads, every.splitlines())
    return [(int(issue["number"]), list(issue["labels"])) for issue in found]


def step(
    mappings: list[LabelMap],
    repo: str | None,
    apply: bool,
    renamed: Mapping[str, str],
) -> dict[int, list[str]]:
    """Shows, per mapping, the issues it labels and those it leaves, and labels them
    with `apply`. A mapping leaves an issue that has a label of that group already,
    one an earlier mapping gave included, and one `setup` renames counted by its new
    name, so the plan says what `--apply` does. Returns the labels each issue gets."""
    given: dict[int, list[str]] = {}
    for mapping in mappings:
        labelled, left = [], 0
        for number, labels in _carrying(mapping.old, repo):
            has = [renamed.get(x.lower(), x) for x in [*labels, *given.get(number, [])]]
            if any(name in OURS and group(name) == mapping.group for name in has):
                left += 1
                continue
            labelled.append(number)
            given.setdefault(number, []).append(mapping.new)
        print(
            f"+ {mapping.old} → {mapping.new}: {len(labelled)} open issue(s) get it, "
            f"{left} keep the {mapping.group} label they have"
        )
        if apply:
            for number in labelled:
                gh.run(["issue", "edit", str(number), "--add-label", mapping.new], repo)
    return given
