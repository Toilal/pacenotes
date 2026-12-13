---
issue: 73
date: 2026-12-13
paths: ["plugin/src/pacenotes/files.py"]
---
# Issues in files live on a branch of their own

**Why**: Versioned with the code, each branch would carry a stale copy of every issue, conflicting at its merge, and a checkout on another branch would see the files change under it, which can keep git from switching branches. A branch of their own, checked out once and shared by every worktree, keeps the issues out of the code's history.

**Ruled out**: - Versioned with the code on the default branch. - Left out of git: nothing to share them with.
