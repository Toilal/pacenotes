---
issue: 104
date: 2026-12-14
paths: ["plugin/src/pacenotes/config.py", "plugin/src/pacenotes/hosts.py", "plugin/src/pacenotes/files.py"]
---
# Where the issues are is read from the main checkout first

**Why**: Each branch carries its own copy of `.pacenotes/config.yaml`, while the issues are one per repository. The main checkout's file is the one `setup --files` writes and every worktree reaches: when it says `host`, it decides, and `base_branch` comes from the same file. Saying nothing, the worktree's file still counts.

**Ruled out**: - The `pacenotes-issues` branch alone deciding: a repository that left the files would keep it. - Both the branch and the file: two places to keep in step.
