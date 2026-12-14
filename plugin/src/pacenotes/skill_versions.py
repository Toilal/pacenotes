"""The skills, written once in `skills/`, as each assistant reads them: Claude Code's
in `plugin/skills/`, Codex's in `plugin/codex-skills/`.

What only one assistant must read is between `<!-- assistant:NAME -->` and
`<!-- /assistant:NAME -->`, on lines of their own or within a line: each version keeps
its own blocks, untagged, and drops the others'. Claude Code gives a skill's comments
to the model as they are, so its version is converted too.

`python -m pacenotes.skill_versions` writes both versions; `--check` says which are not
up to date."""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Callable
from pathlib import Path

ASSISTANTS = ("claude", "codex")
COMMAND = "uv run python -m pacenotes.skill_versions"
REPOSITORY = Path(__file__).resolve().parents[3]
CODEX_FRONT_MATTER = ("name", "description")
CODEX_WORDS = {
    "`$ARGUMENTS`": (
        "what it was given: the args of the skill that runs it, else the user's request"
    ),
    "${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes`": (
        "<plugin>/scripts/pacenotes --assistant codex`"
    ),
    "${CLAUDE_PLUGIN_ROOT}": "<plugin>",
    "scratchpad file": "temporary file outside the checkout",
}

BLOCK = re.compile(
    r"^<!-- assistant:(\w+) -->\n(.*?)^<!-- /assistant:\1 -->\n", re.M | re.S
)
INLINE = re.compile(r"<!-- assistant:(\w+) -->(.*?)<!-- /assistant:\1 -->", re.S)
TAG = re.compile(r"<!-- /?assistant:[^>]*-->")
FRONT_MATTER = re.compile(r"\A---\n(.*?\n)---\n", re.S)


class SkillError(ValueError):
    pass


def for_assistant(text: str, assistant: str) -> str:
    """The text as `assistant` reads it: its blocks untagged, the others' dropped."""
    for found in (*BLOCK.findall(text), *INLINE.findall(text)):
        if found[0] not in ASSISTANTS:
            raise SkillError(f"unknown assistant in a tag: {found[0]}")

    def kept(match: re.Match[str]) -> str:
        return match[2] if match[1] == assistant else ""

    shown = INLINE.sub(kept, BLOCK.sub(kept, text))
    stray = TAG.search(shown)
    if stray:
        raise SkillError(f"a tag left open or misplaced: {stray[0]}")
    return shown


def claude(text: str) -> str:
    return for_assistant(text, "claude")


def codex(text: str) -> str:
    """Codex's version: its front matter cut down to what Codex reads, and the words
    of Claude Code's that Codex does not fill in."""
    shown = for_assistant(text, "codex")
    head = FRONT_MATTER.match(shown)
    if head is None:
        raise SkillError("a skill starts with its front matter")
    lines, kept = [], False
    for line in head[1].splitlines(keepends=True):
        if not line[:1].isspace():
            kept = line.split(":", 1)[0] in CODEX_FRONT_MATTER
        if kept:
            lines.append(line)
    shown = "---\n" + "".join(lines) + "---\n" + shown[head.end() :]
    for word, codex_word in CODEX_WORDS.items():
        shown = shown.replace(word, codex_word)
    return shown


VERSIONS: dict[str, Callable[[str], str]] = {
    "plugin/skills": claude,
    "plugin/codex-skills": codex,
}


def expected(root: Path) -> dict[Path, str]:
    """Every converted file and what it holds, from the sources under `root/skills`."""
    found: dict[Path, str] = {}
    for source in sorted((root / "skills").glob("*/SKILL.md")):
        text = source.read_text(encoding="utf-8")
        for folder, convert in VERSIONS.items():
            target = root / folder / source.parent.name / "SKILL.md"
            try:
                found[target] = convert(text)
            except SkillError as error:
                raise SkillError(f"{source.relative_to(root)}: {error}") from None
    return found


def stale(root: Path) -> list[Path]:
    """The converted files that are missing, out of date, or left from a skill gone."""
    wanted = expected(root)
    there = {p for folder in VERSIONS for p in (root / folder).glob("*/SKILL.md")}
    return sorted(
        {
            p
            for p, text in wanted.items()
            if not p.is_file() or p.read_text(encoding="utf-8") != text
        }
        | (there - set(wanted))
    )


def write(root: Path) -> list[Path]:
    wanted = expected(root)
    changed = stale(root)
    for path in changed:
        if path in wanted:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(wanted[path], encoding="utf-8")
        else:
            path.unlink()
            if not any(path.parent.iterdir()):
                path.parent.rmdir()
    return changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog=COMMAND, description=__doc__)
    parser.add_argument("--check", action="store_true", help="change nothing")
    parser.add_argument("--root", type=Path, default=REPOSITORY)
    args = parser.parse_args(argv)
    if args.check:
        late = stale(args.root)
        for path in late:
            print(f"not up to date: {path.relative_to(args.root)}", file=sys.stderr)
        if late:
            print(f"run `{COMMAND}`", file=sys.stderr)
        return 1 if late else 0
    for path in write(args.root):
        print(f"written: {path.relative_to(args.root)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
