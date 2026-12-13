"""The skills as each assistant reads them, converted from their one source."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from pacenotes import skill_versions
from pacenotes.skill_versions import SkillError, claude, codex

ROOT = Path(__file__).parent.parent
SOURCES = sorted((ROOT / "skills").glob("*/SKILL.md"))
CODEX = sorted((ROOT / "plugin" / "codex-skills").glob("*/SKILL.md"))
CLAUDE = sorted((ROOT / "plugin" / "skills").glob("*/SKILL.md"))
CLAUDE_ONLY = (
    "AskUserQuestion",
    "`Skill` tool",
    "`Agent` tool",
    "EnterWorktree",
    "ExitWorktree",
    "SendMessage",
    "`code-review`",
    "advisor",
    "Claude Code",
    "allowed-tools",
    "argument-hint",
)

SKILL = """---
name: probe
description: "A probe."
argument-hint: "<issue number>"
allowed-tools: ["Bash(${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes show:*)"]
---

Run `${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes`.
Arguments: `$ARGUMENTS`: the issue.
Ask <!-- assistant:claude -->through `AskUserQuestion`<!-- /assistant:claude -->\
<!-- assistant:codex -->with a numbered list<!-- /assistant:codex -->, first.
<!-- assistant:claude -->
Only Claude reads this.
<!-- /assistant:claude -->
<!-- assistant:codex -->
Only Codex reads this.
<!-- /assistant:codex -->
The end.
"""


def test_each_assistant_keeps_its_blocks_untagged_and_drops_the_others() -> None:
    assert claude(SKILL).endswith(
        "Ask through `AskUserQuestion`, first.\nOnly Claude reads this.\nThe end.\n"
    )
    assert codex(SKILL).endswith(
        "Ask with a numbered list, first.\nOnly Codex reads this.\nThe end.\n"
    )


def test_claude_keeps_its_front_matter_and_its_words() -> None:
    shown = claude(SKILL)

    assert shown.startswith(SKILL.split("Run", 1)[0])
    assert "Arguments: `$ARGUMENTS`" in shown


def test_codex_reads_its_front_matter_and_words_of_its_own() -> None:
    shown = codex(SKILL)

    assert shown.startswith('---\nname: probe\ndescription: "A probe."\n---\n')
    assert "Run `<plugin>/scripts/pacenotes`." in shown
    assert (
        "Arguments: what it was given: the args of the skill that runs it, else the "
        "user's request: the issue." in shown
    )


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("a <!-- assistant:cursor -->b<!-- /assistant:cursor --> c", "cursor"),
        ("a <!-- assistant:codex -->b c", "left open"),
        ("a <!-- assistant:codex -->b<!-- /assistant:claude --> c", "left open"),
        ("a b<!-- /assistant:codex --> c", "left open"),
    ],
)
def test_a_tag_unknown_or_left_open_is_refused(text: str, said: str) -> None:
    with pytest.raises(SkillError, match=said):
        claude(text)


def test_codex_refuses_a_skill_without_front_matter() -> None:
    with pytest.raises(SkillError, match="front matter"):
        codex("no front matter\n")


def _source(root: Path, body: str) -> Path:
    source = root / "skills" / "issue-probe" / "SKILL.md"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(f"---\nname: issue-probe\ndescription: probe\n---\n{body}")
    return source


def test_a_version_out_of_date_or_left_from_a_skill_gone_fails_the_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = _source(tmp_path, "One.\n")
    gone = tmp_path / "plugin" / "codex-skills" / "issue-gone" / "SKILL.md"
    gone.parent.mkdir(parents=True)
    gone.write_text("old")

    assert skill_versions.main(["--root", str(tmp_path)]) == 0
    assert not gone.parent.exists()
    assert skill_versions.main(["--check", "--root", str(tmp_path)]) == 0
    source.write_text(source.read_text().replace("One.", "Two."))
    capsys.readouterr()

    assert skill_versions.main(["--check", "--root", str(tmp_path)]) == 1

    assert capsys.readouterr().err == (
        "not up to date: plugin/codex-skills/issue-probe/SKILL.md\n"
        "not up to date: plugin/skills/issue-probe/SKILL.md\n"
        f"run `{skill_versions.COMMAND}`\n"
    )


def test_a_source_with_a_bad_tag_names_its_file(tmp_path: Path) -> None:
    _source(tmp_path, "a <!-- assistant:codex -->b\n")

    with pytest.raises(SkillError, match=r"skills/issue-probe/SKILL.md: a tag"):
        skill_versions.stale(tmp_path)


def test_the_versions_committed_are_up_to_date() -> None:
    late = skill_versions.stale(ROOT)

    assert not late, f"run `{skill_versions.COMMAND}`"
    assert [p.parent.name for p in CODEX] == [p.parent.name for p in SOURCES]
    assert [p.parent.name for p in CLAUDE] == [p.parent.name for p in SOURCES]


@pytest.mark.parametrize("path", CODEX, ids=lambda p: p.parent.name)
def test_a_codex_skill_names_nothing_only_claude_code_has(path: Path) -> None:
    text = path.read_text()

    assert "assistant:" not in text
    assert "$ARGUMENTS" not in text
    assert "CLAUDE_PLUGIN_ROOT" not in text
    assert [word for word in CLAUDE_ONLY if word in text] == []


@pytest.mark.parametrize("path", CLAUDE, ids=lambda p: p.parent.name)
def test_a_claude_skill_is_told_nothing_only_codex_must_do(path: Path) -> None:
    text = path.read_text()
    source = (ROOT / "skills" / path.parent.name / "SKILL.md").read_text()
    codex_only = re.findall(
        r"<!-- assistant:codex -->(.*?)<!-- /assistant:codex -->", source, re.S
    )

    assert "assistant:" not in text
    assert codex_only
    assert [part for part in codex_only if part.strip() in text] == []


@pytest.mark.parametrize("path", CODEX, ids=lambda p: p.parent.name)
def test_a_codex_skill_runs_the_cli_of_its_own_plugin(path: Path) -> None:
    text = path.read_text()

    assert "`uv run -q --script <plugin>/scripts/pacenotes`" in text
    assert (
        "`<plugin>` is the folder that holds `codex-skills/`, two levels above this "
        "skill's own folder." in " ".join(text.split())
    )
    skill_folder = path.parent
    assert skill_folder.parent.name == "codex-skills"
    assert (skill_folder.parent.parent / "scripts" / "pacenotes").is_file()
    for skill in re.findall(r"`<plugin>/codex-skills/([a-z-]+)/`", text):
        assert (path.parent.parent / skill / "SKILL.md").is_file()


def test_a_review_in_codex_has_its_native_findings_and_a_fresh_reviewer() -> None:
    text = " ".join(
        (ROOT / "plugin/codex-skills/issue-review/SKILL.md").read_text().split()
    )

    assert "Run `codex review --base BASE`" in text
    assert "write all its findings verbatim" in text.lower()
    assert (
        "give it, verbatim and alone, to a fresh context: a subagent, else "
        "`codex exec --sandbox workspace-write` with the task as its only prompt, in "
        "the sandbox the skills run in" in text
    )
    assert text.count("`codex exec --sandbox workspace-write`") == 2
    assert "That agent records its answer itself" in text


def test_codex_reads_its_own_skills_from_the_one_plugin_folder() -> None:
    claude_manifest = json.loads(
        (ROOT / "plugin/.claude-plugin/plugin.json").read_text()
    )
    codex_manifest = json.loads((ROOT / "plugin/.codex-plugin/plugin.json").read_text())
    marketplace = json.loads((ROOT / ".agents/plugins/marketplace.json").read_text())

    assert codex_manifest["skills"] == "./codex-skills/"
    for key in ("name", "version", "description"):
        assert codex_manifest[key] == claude_manifest[key]
    assert [p["source"] for p in marketplace["plugins"]] == [
        {"source": "local", "path": "./plugin"}
    ]


def test_a_codex_skill_run_by_another_takes_the_args_it_was_given() -> None:
    skills = ROOT / "plugin" / "codex-skills"
    ship = " ".join((skills / "issue-ship" / "SKILL.md").read_text().split())
    refine = " ".join((skills / "issue-refine" / "SKILL.md").read_text().split())
    assert "with args `<N>`, plus `autonomy` when given" in ship
    assert "Arguments: what it was given: the args of the skill that runs it" in refine


def test_codex_is_told_to_install_the_last_release() -> None:
    for doc in ("README.md", "plugin/README.md"):
        commands = re.findall(
            r"codex plugin marketplace add \S+", (ROOT / doc).read_text()
        )
        assert commands == ["codex plugin marketplace add Toilal/pacenotes@main"], doc


def test_both_assistants_keep_an_issues_worktree_in_the_same_folder() -> None:
    claude = " ".join(
        (ROOT / "plugin/skills/issue-implement/SKILL.md").read_text().split()
    )
    codex = " ".join(
        (ROOT / "plugin/codex-skills/issue-implement/SKILL.md").read_text().split()
    )
    assert "in its worktree under `.claude/worktrees/` (`git worktree list`" in claude
    assert "`git worktree add .claude/worktrees/NAME NAME`" in codex
    assert (
        "`git worktree add --no-track -b NAME .claude/worktrees/NAME origin/DEFAULT`, "
        "`DEFAULT` the default branch" in codex
    )
    for skill in (ROOT / "plugin/codex-skills").glob("*/SKILL.md"):
        assert not re.search(r"(?<!claude/)\.worktrees/", skill.read_text()), skill


def test_codex_works_in_the_issues_worktree_and_leaves_it_to_remove_it() -> None:
    skills = ROOT / "plugin" / "codex-skills"
    implement = " ".join((skills / "issue-implement/SKILL.md").read_text().split())
    merge = " ".join((skills / "issue-merge/SKILL.md").read_text().split())
    assert "run every command of the issue in its folder from then on" in implement
    assert (
        "`git branch -D` on its branch, both run from the main checkout, the first "
        "folder `git worktree list` gives" in merge
    )


@pytest.mark.parametrize(
    "name", ["issue-ideate", "issue-audit", "issue-refine", "issue-implement"]
)
def test_codex_reads_the_repositorys_rules_in_agents_md_too(name: str) -> None:
    codex = (ROOT / "plugin/codex-skills" / name / "SKILL.md").read_text()
    claude = (ROOT / "plugin/skills" / name / "SKILL.md").read_text()
    assert codex.count("`AGENTS.md`, `CLAUDE.md`") == codex.count("`CLAUDE.md`") > 0
    assert "AGENTS.md" not in claude


def test_codex_writes_its_temporary_files_outside_the_checkout() -> None:
    skills = sorted((ROOT / "plugin/codex-skills").glob("*/SKILL.md"))
    texts = [" ".join(p.read_text().split()) for p in skills]
    assert not [t for t in texts if "scratchpad" in t]
    assert sum(t.count("temporary file outside the checkout") for t in texts) == 4


def test_the_converter_works_on_its_own_repository_wherever_it_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "skills" / "issue-x").mkdir(parents=True)
    (tmp_path / "skills" / "issue-x" / "SKILL.md").write_text(SKILL)
    monkeypatch.chdir(tmp_path)

    assert skill_versions.main(["--check"]) == 0
    assert not (tmp_path / "plugin").exists()


def test_codex_keeps_a_front_matter_value_written_on_several_lines() -> None:
    text = (
        "---\nname: issue-x\ndescription: >-\n  Do the thing,\n  then the next.\n"
        'allowed-tools: >-\n  ["Bash(x)"]\n---\n\nBody.\n'
    )

    assert codex(text) == (
        "---\nname: issue-x\ndescription: >-\n  Do the thing,\n  then the next.\n"
        "---\n\nBody.\n"
    )
