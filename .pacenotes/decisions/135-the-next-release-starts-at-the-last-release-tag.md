---
issue: 135
date: 2026-12-15
paths: ["plugin/src/pacenotes/commands/prerelease.py", "skills/prerelease/SKILL.md"]
---
# The next release starts at the last release tag

**Why**: A tag `vX.Y.Z` is the one mark of a release every repository shares, whatever makes it. The highest one the default branch holds, by version order, is where what ships starts. A repository that releases by merging into a branch, as this one into `main`, names it with `--since`. The skill only reviews: how a release is made stays each repository's own.

**Ruled out**: - The release branch read from the configuration: one more key, wrong for repositories that release by tags. - The skill making the release (tag, pull request to `main`): each repository does it its own way.
