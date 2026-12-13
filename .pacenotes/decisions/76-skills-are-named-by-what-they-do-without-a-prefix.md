---
issue: 76
date: 2026-12-13
paths: ["skills", "plugin/skills", "plugin/codex-skills"]
---
# Skills are named by what they do, without a prefix

**Why**: The `pacenotes:` namespace already says whose skills they are; an `issue-` prefix repeated it and was wrong for `setup`, `ideate` and `audit`. Where a bare name reads as a CLI command or a status, write "the `review` skill".

**Ruled out**: - `issue-` kept only on the skills that take an issue: a mixed prefix. - A prefix per phase (`plan-`, `build-`): longer. - `issue`, `open` or `show` for `new` and `card`: no clearer.
