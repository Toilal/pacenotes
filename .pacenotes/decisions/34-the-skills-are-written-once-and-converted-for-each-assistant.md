---
issue: 34
date: 2026-12-13
paths: ["skills", "plugin/skills", "plugin/codex-skills"]
---
# The skills are written once and converted for each assistant

**Why**: Claude Code gives a skill's HTML comments to the model as they are (checked with a plugin skill holding a Codex block): a source it read directly would tell it what only Codex must do. So both assistants read a converted version of the one source, committed, since a marketplace installs the repository's files as they are.

**Ruled out**: - Claude Code reading the source with Codex blocks in it. - A hand-kept Codex copy of each skill. - Converting at install time: a marketplace runs no step of ours.
