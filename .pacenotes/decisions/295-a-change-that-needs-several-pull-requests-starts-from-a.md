---
issue: 295
date: 2027-01-01
paths: ["plugin/src/pacenotes/contribution.py", "skills/implement/SKILL.md"]
---
# A change that needs several pull requests starts from a local base branch

**Why**: A change that needs the code of several open pull requests cannot start from one of them, and the integration branch also holds the fork's own commits. A branch named by the parents' numbers, `stack/12-13`, can be shared by several changes and built again when a parent changes. It is local.

**Ruled out**: - Waiting until upstream merges the parents: it can take months. - Merging them into the change's own branch: no base to share. - Starting from the fork's own branch or the integration branch: both would propose the fork's commits.
