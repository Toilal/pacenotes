---
issue: 82
date: 2026-12-13
paths: ["plugin/src/pacenotes/sessions.py"]
---
# Who holds an issue is read from Claude Code's session files

**Why**: Claude Code's listing of its sessions has no working folders; its session files (`sessions/<pid>.json`) do, kept up to date by `EnterWorktree`.

**Ruled out**: - The assistant's listing: no folders. - Every process's folder (`/proc`): Linux only, and a shell left in a worktree would hold it. - Failing on a file it cannot read: the format is not public, so it cannot tell instead.
