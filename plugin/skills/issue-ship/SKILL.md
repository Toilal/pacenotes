---
name: issue-ship
description: "Take a ready GitHub issue to its merge: implement it in a worktree, review and fix it in a loop, prove its acceptance criteria, merge it. 'ship #12', 'do ticket #12 and merge it', 'resume #12'."
argument-hint: "<issue number> [autonomy]"
allowed-tools: ["Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes show:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes review:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes ac:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes config:*)"]
---

# Ship a ready issue

The CLI is `uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).
With no uv (`uv: command not found`), show the user how to install it
(https://docs.astral.sh/uv/getting-started/installation/), and stop.
uv failing on its folders or its downloads, as in Claude Code's sandbox: show the user
https://github.com/Toilal/pacenotes/blob/main/plugin/README.md#in-claude-codes-sandbox,
and stop.
Talk to the user in their language; ask them through `AskUserQuestion`, the recommended
option first.

Arguments: `$ARGUMENTS`: the issue number, then `autonomy` to take the recommended
answers and ask only about a decision that blocks.
`pacenotes config autonomy` printing `true` counts as `autonomy` given.

`pacenotes show <N> --comments none` says where to start:

- `status:ready`: at step 1;
- `status:doing`: in its worktree, at the first step not done. Its PR shows what is
  built, `pacenotes review <N>` and `pacenotes ac <N>` where the rest stands;
- `status:blocked`: stop, and say what it waits on;
- otherwise it is not specified: stop, and offer the `issue-refine` skill, or
  `issue-autopilot` to go all the way.

Run each step with the `Skill` tool (`pacenotes:<name>`), with args `<N>`, plus
`autonomy` when given. Its rules are in it, not here.

1. `issue-implement`: the worktree, the change and its tests, the draft PR.
2. `issue-review`: the review and its fixes, until it is clean.
3. `issue-verify`: the proof of each acceptance criterion.
4. `issue-merge`: the checks, the merge, the cleanup.

A step that fails or waits on the user stops the run: never skip it. The issue stays
`status:doing`, to resume later.

Report what shipped (the PR; for a bug, the root cause), what the review fixed, the
criteria to check after deployment, the issues filed.
