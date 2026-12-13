---
issue: 5
date: 2026-12-13
paths: ["skills/autopilot/SKILL.md", "skills/implement/SKILL.md"]
---
# The autopilot runs each issue in a subagent and a worktree made for it, and merges in the main session

**Why**: A subagent can run the review's fresh reviewer, so each issue keeps every gate of `deliver`, but it cannot create or enter a worktree: one that tried moved the whole session's directory under the other runs. Merging in the main session, one at a time, checks each branch again against what merged before it, and lets it ask the user.

**Ruled out**: - Background sessions or tabs, one per issue: one assistant only. - The subagent's own `git worktree add` and a `cd` per command: one slip writes into the main checkout. - Each subagent merging its own issue: two merges race.
