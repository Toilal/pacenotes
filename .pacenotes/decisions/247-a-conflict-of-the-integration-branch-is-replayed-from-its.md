---
issue: 247
date: 2026-12-29
paths: ["plugin/src/pacenotes/integration.py"]
---
# A conflict of the integration branch is replayed from its earlier merges, not by git rerere

**Why**: The cache of git rerere is the one of the whole repository, and turns rerere on for every merge made there once it exists: resolutions made to use pull requests together would enter the pull requests themselves. It also cannot keep a file deleted on one side, a binary one, or an edit beside the conflict. The merges of the branch hold all of it, on every clone.

**Ruled out**: git rerere, trained from the merges of the branch.
