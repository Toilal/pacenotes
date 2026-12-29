---
issue: 246
date: 2026-12-29
paths: ["plugin/src/pacenotes/contribution.py"]
---
# A fork's default branch follows upstream, its pull requests gather on a branch of their own

**Why**: A fork that uses all its open pull requests together needs a branch rebuilt, and force-pushed, at each change. Kept on the default branch, that work would travel with every branch started from it, break the pull of any other clone and the host's own way to bring a fork up to date.

**Ruled out**: The fork's default branch as the one that gathers every pull request.
