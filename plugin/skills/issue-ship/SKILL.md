---
name: issue-ship
description: "Take a ready GitHub issue to its merge: implement it in a worktree, review and fix it in a loop, prove its acceptance criteria, merge it. 'ship #12', 'do ticket #12 and merge it', 'resume #12'."
argument-hint: "<issue number> [autonomy]"
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes show:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes review:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes ac:*)"]
---

# Ship a ready issue

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).

This skill is the **order of the steps**. Each one is a skill of its own: run it with
the `Skill` tool (`pacenotes:<name>`), with args `<N>`, plus `autonomy` when the run
has it. Its rules are in it, not here. Talk to the user in their language.

Arguments: `$ARGUMENTS`: the issue number, and `autonomy` when the user said to carry
on without stopping.

`pacenotes show <N> --comments none` first. An issue that is neither `status:ready`
nor `status:doing` is not specified yet: stop and offer the `issue-refine` skill, or
`issue-autopilot` for the whole way.

1. `issue-implement`: the worktree, the change and its tests, the draft PR.
2. `issue-review`: the review loop and its fixes, then `pacenotes pr <N>` to push them.
3. `issue-verify`: each acceptance criterion proved on the issue, then
   `pacenotes pr <N>` if it committed a test. If it changed the code, go back to 2.
4. `issue-merge`: the gate, the description, the merge, the cleanup.

**Resuming** a `status:doing` issue: start at the first step not done. Its draft PR
shows what is built, `pacenotes review <N>` where the review stands, and
`pacenotes ac <N>` which criteria are proved.

A step that stops on a decision of the user's, or that fails, stops the run there.
Never skip it to reach the next one. The issue stays `status:doing`, its draft PR
showing where the work stands.

Report: what shipped (the PR), the root cause for a bug, the fixes the review drove,
the criteria left to check after deployment, and what was filed elsewhere.
