---
issue: 24
date: 2026-12-12
paths: ["plugin/src/pacenotes/decisions.py"]
---
# Decisions are kept in the repository, one file each, not on GitHub

**Why**: they are merged with the code they are about, so a branch's review reads its own, and a later issue finds them where it changes the code.

**Ruled out**: the closed issues and the pull requests on GitHub, which nobody reads again before deciding and no branch carries.
