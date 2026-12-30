---
issue: 261
date: 2026-12-30
paths: ["plugin/src/pacenotes/config.py", "plugin/src/pacenotes/hosts.py", "plugin/src/pacenotes/files.py", "plugin/src/pacenotes/commands/setup.py"]
replaces: 104-where-the-issues-are-is-read-from-the-main-checkout-first
---
# The main checkout's configuration says where the issues are, not the branch pacenotes

**Why**: Each branch carries its own copy of `.pacenotes/config.yaml`, while the issues are one per repository. The main checkout's file is the one every worktree reaches: when it says `host`, it decides, `base_branch` comes from the same file, and `setup --files` in a worktree refuses when it says another host. Saying nothing, the worktree's file still counts.

**Ruled out**: - The branch `pacenotes` alone deciding, by what its `store.yaml` says it holds: a repository that left the files would keep it. - Both the branch and the file: two places to keep in step.
