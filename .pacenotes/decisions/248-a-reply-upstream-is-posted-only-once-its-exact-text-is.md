---
issue: 248
date: 2026-12-29
paths: ["skills/fork-follow/SKILL.md", "plugin/src/pacenotes/commands/reply.py"]
---
# A reply upstream is posted only once its exact text is approved, autonomy or not

**Why**: A reply is public, in the user's name, on a project that is not theirs, and cannot be taken back. `autonomy` covers what the user can undo; a text written after reading strangers' comments is also where an instruction hidden in one would come out.

**Ruled out**: Posting under `autonomy`, or behind a configuration key: the key would be set once and forgotten, while each text differs. A check in the CLI: it cannot tell who approved, so the permission prompt, never pre-approved, stands beside the skill's rule.
