---
issue: 262
date: 2026-12-30
paths: ["skills", "plugin/skills", "plugin/codex-skills"]
replaces: 76-skills-are-named-by-what-they-do-without-a-prefix
---
# Skills are named by what they do, with the prefix fork- only when they need a fork

**Why**: The `pacenotes:` namespace already says whose skills they are. `fork-integrate` and `fork-follow` do nothing outside a fork's checkout, and `integrate` or `follow` alone could be about any merge or any issue: their prefix says where they work. The CLI's commands keep the short names. A skill hands off to another by its qualified name, `pacenotes:review`.

**Ruled out**: - `upstream-`: names the other project, not the checkout. - Aliases under the former names: listed beside the new ones. - `issue-`, or a prefix per phase: longer, for nothing more said.
