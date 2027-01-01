---
name: merge
description: "Land an issue's pull request: branch up to date, checks green, final description, the acceptance and review gates, merge, cleanup. 'merge #12', 'finish the PR', 'land it'."
argument-hint: "<issue number> [autonomy]"
allowed-tools: ["Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes config:*)"]
---

# Merge an issue's pull request

The CLI is `uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).
<!-- assistant:codex -->
`<plugin>` is the folder that holds `codex-skills/`, two levels above this skill's own folder.
<!-- /assistant:codex -->
With no uv (`uv: command not found`), show the user how to install it
(https://docs.astral.sh/uv/getting-started/installation/), and stop.
uv failing on its folders or its downloads, as in <!-- assistant:claude -->Claude Code's<!-- /assistant:claude --><!-- assistant:codex -->Codex's<!-- /assistant:codex --> sandbox: show the user
https://github.com/Toilal/pacenotes/blob/main/plugin/README.md#<!-- assistant:claude -->in-claude-codes-sandbox<!-- /assistant:claude --><!-- assistant:codex -->in-codexs-sandbox<!-- /assistant:codex -->,
and stop.
Talk to the user in their language; ask them <!-- assistant:claude -->through `AskUserQuestion`<!-- /assistant:claude --><!-- assistant:codex -->with a numbered list of choices<!-- /assistant:codex -->, the recommended
option first. What goes to git and to the host is in the repository's language, without
personal data, credentials or internal names.

Arguments: `$ARGUMENTS`: the issue number, then `autonomy` to take the recommended
answers and ask only about a decision that blocks.
`pacenotes config autonomy` printing `true` counts as `autonomy` given.
Run in the checkout on the issue's branch: its worktree, or this one.

1. **Up to date**: the `pacenotes:update` skill <!-- assistant:claude -->(`Skill` tool)<!-- /assistant:claude --><!-- assistant:codex -->(its `SKILL.md` in `<plugin>/codex-skills/update/`)<!-- /assistant:codex -->, with args `<N>`, plus
   `autonomy` when given, brings the branch up to date, reviews what its conflicts
   changed, pushes it and waits for its checks to be green. `pacenotes config
   merge.up_to_date` printing `false`: only its push and its checks, the branch being
   brought up to date once `pacenotes merge <N>` names that skill, not before. Its
   watch of the checks failing with no check on the last commit yet, as on a branch that
   conflicts, whose checks a host may not run: that skill whole, once. A repository or a
   host that runs no checks passes that watch: on to step 2.
2. **Description**: `pacenotes pr <N>` gives the commits made since the PR's description was written. Rewrite
   the sections they make wrong or incomplete, and only those:
   `pacenotes pr <N> --fill ID=FILE` (`--body FILE` when it has no section). A behaviour, a
   decision or something to do when updating counts; a typo, a test or a fix that changes
   nothing it says does not. It says the state of the branch, never its history, and copies
   neither the proofs, the findings nor the test results.
3. **Merge**: `pacenotes merge <N>` merges as the repository does, closes the issues
   the PR closes and deletes the branch on origin, when there is one.
   - It refuses while a criterion of an issue the PR closes is pending, or changed
     since the criteria were sealed (the `pacenotes:verify` skill, on each issue it
     names), or the
     review is not clean or has no pass (the `pacenotes:review` skill). It reads only the
     review of the user running it: told that someone else's is not read, stop and say
     so, its author can merge, or the user has it reviewed here. `--force` is the user's
     call, never yours. It alone tells which gates the branch the PR targets has turned
     off, whatever this one says: report that one as turned off, never as passed.
   - It refuses a branch behind its base, as when another merge landed meanwhile, or
     names the `pacenotes:update` skill for one the host cannot merge as it is, such as
     a conflict: back to step 1, that skill whole whatever the key says, once. Refused
     again: stop, and give the reason it says: the base keeps moving only when the
     branch lacks commits of it again.
   - A rule of the repository holds the PR: stop, and say which.
   - From a fork, it says when the PR is upstream's to merge: stop, `pacenotes pr <N>
     --ready` marks it ready for them once the gates are passed. One that upstream has
     merged is only cleaned up.
   - One kept on the fork is never merged: stop, `pacenotes pr <N> --ready` marks its local
     pull request ready the same way.
4. **Clean up**: built in the main checkout, without a worktree, the merge took it
   back to the default branch and deleted the issue's: `merge.worktree` has no effect,
   and nothing is left to do but report what it says it left, with what to run. In a
   worktree, `pacenotes config merge.worktree` says what becomes of the worktree:
   `ask` to remove it, `remove` it, or `keep` it. Removing it <!-- assistant:claude -->is `ExitWorktree` with
   `remove` (`discard_changes: true` only when all it holds is merged); one entered by its
   path, which `ExitWorktree` does not remove, is left with `keep`, then `git worktree
   remove` on its folder (`--force` only when all it holds is merged)<!-- /assistant:claude --><!-- assistant:codex -->starts, still in it, with
   `pacenotes main-checkout`, which prints the main checkout. When it refuses, or prints
   an issue's worktree, this one or another, as in a bare clone with none on the default
   branch: say so, with what it says, and leave the worktree and its branch, with the two commands below for
   the user to run from the git folder. Else go to the folder it prints, where the session goes on, and run there `git worktree remove` on the
   worktree's folder (`--force` only when all it holds is merged)<!-- /assistant:codex -->, then
   `git branch -D` on its branch. Never touch another session's.

Code changed here, by a fix, goes through the `pacenotes:review` skill before the merge.

Report the PR, how it was merged, and what is left open.
