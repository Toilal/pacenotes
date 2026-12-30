---
issue: 262
date: 2026-12-30
paths: ["skills", "plugin/skills", "plugin/codex-skills"]
replaces: 76-skills-are-named-by-what-they-do-without-a-prefix
---
# Skills are named by what they do, with the prefix fork- only when they need a fork

**Why**: The `pacenotes:` namespace already says whose skills they are. `fork-integrate` and `fork-follow` do nothing outside a fork's checkout, which `integrate` or `follow` alone does not say. A skill hands off to another by its qualified name, `pacenotes:review`, since a bare one can be another skill's; the docs write "the `review` skill" where a bare name reads as a command or a status.

**Ruled out**: - `upstream-`: the other project, not the checkout. - Aliases: listed beside the new names. - `issue-`, or a prefix per phase: longer.
