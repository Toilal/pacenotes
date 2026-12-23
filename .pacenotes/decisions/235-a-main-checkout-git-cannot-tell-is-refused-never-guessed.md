---
issue: 235
date: 2026-12-23
paths: ["plugin/src/pacenotes/git.py", "plugin/src/pacenotes/files.py"]
---
# A main checkout git cannot tell is refused, never guessed

**Why**: With `git init --separate-git-dir`, git records nowhere which folder is the main checkout. Taking the git folder for it wrote the issues where nobody looks. The user alone knows the folder: a command that needs it refuses from a linked worktree, and gives the `core.worktree` command that names it.

**Ruled out**: - pacenotes writing `core.worktree` itself: it changes how git reads the repository, for every tool. - Using the linked worktree as the main checkout: each worktree would have its own issues. - Moving by itself the issues found in the git folder: they may hold changes not committed.
