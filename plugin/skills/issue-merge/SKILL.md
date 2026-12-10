---
name: issue-merge
description: "Land an issue's pull request: branch up to date, checks green, final description, the acceptance and review gates, merge, cleanup. 'merge #12', 'finish the PR', 'land it'."
argument-hint: "<issue number> [autonomy]"
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes show:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes ac:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes review:*)"]
---

# Merge an issue's pull request

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).

Arguments: `$ARGUMENTS`: the issue number, and `autonomy` when the user said to carry
on without stopping. Run in the checkout of the issue's branch. What goes to GitHub
follows the repository's language and conventions.

## 1. The gate

- Bring the branch up to date with the default branch the way the repository merges
  (a rebase for a linear history, a merge otherwise), then push it:
  `pacenotes pr <N>` pushes the branch and opens its draft pull request if it has
  none.
- Run the repository's full checks **in the background**, with the output going to a
  scratchpad log. Read the summary when they finish.
- `gh pr checks <PR> --watch`: the CI must be green.
- A failure is never waved through. Run a failing test again on its own: one that
  passes alone is named in the PR as flaky; one that keeps failing must be fixed (and
  that fix reviewed, with the `issue-review` skill) before the merge.

## 2. The description

Write it to a scratchpad file: what changed and why (for a bug, the root cause), each
acceptance criterion and its proof (as `pacenotes ac <N>` lists them), the checks run
and their results, and the review (`pacenotes review <N>`: its passes, the findings
fixed, those filed elsewhere). `pacenotes pr <N> --body FILE` puts it on the PR, keeping
`Closes #N`.

## 3. Merge

`pacenotes merge <N>` refuses to merge while an acceptance criterion is pending or out
of format, or while the review has an important finding open or a fix not reviewed
again. Its `--force` is the user's call, never yours. It then:

- marks the PR ready;
- merges it with the method the repository allows that its history uses (`--method`
  picks another);
- checks the issue closed and removes its status;
- deletes the branch on origin and pulls the main checkout.

When a rule holds the PR (a required review, a protected branch), it stops and says
so. Stop there too.

## 4. Clean up

- **Ask** before removing the worktree, with `AskUserQuestion` (under autonomy, remove
  it without asking). On yes: `ExitWorktree` with `remove`, and `discard_changes: true`
  only once everything is merged. Then delete the local branch
  (`git branch -D <branch>`). Never touch another session's worktree.
- Report: the PR and its commits, the result of the gate, and anything left open and
  where it was filed.
