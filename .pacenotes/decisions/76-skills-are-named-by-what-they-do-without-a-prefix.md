---
issue: 76
date: 2026-12-13
paths: ["skills", "plugin/skills", "plugin/codex-skills"]
---
# Skills are named by what they do, without a prefix

**Why**: The `pacenotes:` namespace already says whose skills they are; an `issue-` prefix repeated it and was wrong for `setup`, `ideate` and `audit`. A skill hands off to another by its qualified name, `pacenotes:review`, since a bare one can be another skill's; the docs write "the `review` skill" where a bare name reads as a command or a status.

**Ruled out**: - `issue-` kept only on the skills that take an issue: a mixed prefix. - A prefix per phase (`plan-`, `build-`): longer. - `issue`, `open` or `show` for `new` and `card`: no clearer.
