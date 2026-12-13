---
issue: 75
date: 2026-12-13
paths: ["plugin/src/pacenotes/commands/merge.py", "plugin/src/pacenotes/host.py"]
---
# The merge asks the host how far a branch is behind its base

**Why**: The host knows what it will merge, a fork's branch included, where git would need both the base and the branch fetched first, and a checkout that is not the branch's could answer for another commit than the one the pull request holds.

**Ruled out**: - Counting with git (`git rev-list --count HEAD..origin/BASE`) in the checkout: it needs a fresh fetch, misses a fork's branch, and answers for whatever is checked out. - Checking only in the `merge` skill: the gap between bringing the branch up to date and merging stays open.
