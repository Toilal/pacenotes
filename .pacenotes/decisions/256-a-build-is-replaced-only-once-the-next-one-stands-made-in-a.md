---
issue: 256
date: 2026-12-29
paths: ["plugin/src/pacenotes/integration.py"]
---
# A build is replaced only once the next one stands, made in a worktree beside it

**Why**: What was resolved by hand is only in the merges of the build. Dropped before the next one stands, it is lost whenever anything fails in between, and a guard for each failure leaves one out. Made in another worktree, the new build takes over only when its state is saved.

**Ruled out**: Rebuilding in the same worktree, reset on failure: a process killed halfway leaves it at another commit. Keeping what `--skip` finds resolved in an unfinished merge: no merge holds it to replay, so it refuses and names it.
