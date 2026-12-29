---
issue: 221
date: 2026-12-23
paths: ["plugin/src/pacenotes/config.py", "plugin/src/pacenotes/commands/merge.py", "docs/configuration.md"]
---
# A repository chooses which gates it has, and no key opens a gate it kept

**Why**: A small project pays for steps it does not need, and its only way out was `--force`, past every gate at each merge. The choice is the team's: its own file makes it, read on the branch the pull request targets, and a gate turned off is said so, never passed.

**Ruled out**: - "Nothing sets the gates", the rule #25 set. - The keys in a personal file: one person would lower the team's gates. - Reading them on the issue's branch: a pull request would open its own gate. - A key opening a gate that is kept.
