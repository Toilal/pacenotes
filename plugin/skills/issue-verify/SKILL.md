---
name: issue-verify
description: "Prove each acceptance criterion of an issue from its branch (a test, a command, a check) and record it on the issue, or defer one only a deployment can check. 'verify the criteria of #12', 'is #12 accepted'."
argument-hint: "<issue number> [autonomy]"
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes ac:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes show:*)"]
---

# Verify the acceptance criteria

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).

The criteria live in the issue, one line each, with where each stands. The CLI reads
and marks them; the merge refuses an issue with a criterion pending. You find what
proves each one.

Arguments: `$ARGUMENTS`: the issue number, and `autonomy` when the user said to carry
on without stopping. Run in the checkout of the issue's branch.

1. `pacenotes ac <N>`: the criteria and where each stands. Lines reported out of
   format: `pacenotes ac <N> --format`.
2. For each pending criterion, find in the branch what proves it: a test that fails
   without the change, a command and its output, a check run. Record it:
   `pacenotes ac <N> AC-1 --proof "tests/test_inbox.py::test_empty"`.
3. A criterion only a deployment can check:
   `pacenotes ac <N> AC-3 --defer "where, when, what is measured"`.
4. A criterion nothing proves is work left. A missing test: write it and commit it. A
   change to the code: make it, then have it reviewed with the `issue-review` skill.
   A criterion that should change: ask the user (`AskUserQuestion`); the `issue-refine`
   skill rewrites it. Never mark a criterion just to get past the merge. One marked
   wrongly: `pacenotes ac <N> AC-1 --reset`.

It is done when `pacenotes ac <N>` shows nothing pending. Report each criterion with
its proof, or with how it will be checked after deployment.
