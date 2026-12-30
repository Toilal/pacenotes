---
issue: 280
date: 2026-12-30
paths: ["plugin/src/pacenotes/commands/branch.py", "skills/update/SKILL.md"]
---
# A pull request tied to another open one is left for the user to update

**Why**: Which of two tied pull requests is built on the other can only be guessed, from targets, dates and authors, and a forced push follows the guess: a wrong one drops a commit or rewrites a shared branch. Refused on any doubt, a wrong match costs one update made by hand. A pull request from a default branch, a release's, ties none (#282): no update rewrites that branch.

**Ruled out**: Working out the order, the start of the pull request's own commits and the branch to move them onto (#278): each case told apart left another one wrong, for a rare need.
