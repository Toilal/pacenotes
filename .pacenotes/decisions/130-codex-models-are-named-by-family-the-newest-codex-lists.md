---
issue: 130
date: 2026-12-14
paths: ["plugin/src/pacenotes/models.py", "plugin/src/pacenotes/config.py"]
---
# Codex models are named by family, the newest Codex lists

**Why**: Codex has no alias of its own (`gpt-astra` is refused) and its models change faster than pacenotes is released: Claude Code's aliases give Codex a family, the newest model of it `codex debug models` lists. Claude Code's native review runs on its caller's model, so a fresh agent on the model chosen runs it.

**Ruled out**: - Codex models by version in a table pacenotes ships: a release for each new model. - No equivalents, one value for each assistant in every key. - Guessing the assistant from the environment rather than `--assistant`.
