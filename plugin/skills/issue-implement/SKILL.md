---
name: issue-implement
description: "Build a refined GitHub issue in a Claude worktree: its branch, the change with its tests, a draft pull request from the first commit. 'implement #12', 'code this ticket', 'start on #12'."
argument-hint: "<issue number> [autonomy]"
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes show:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes set:*)"]
---

# Implement an issue

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).

Arguments: `$ARGUMENTS`: the issue number, and `autonomy` when the user said to carry
on without stopping. The rules the work follows are the repository's: its `CLAUDE.md`
files and `CONTRIBUTING.md`. Talk to the user in their language. What goes to git and
GitHub follows the repository's history.

## 1. Start

- `pacenotes show <N> --comments refinement`: the spec and what the refinement
  settled. Not `status:ready` nor `status:doing`: stop, the `issue-refine` skill comes
  first.
- `pacenotes set <N> --status doing`.

## 2. Worktree

- `EnterWorktree` with `name: "<slug>"` (under `.claude/worktrees/`). Name the branch
  as the repository names its branches (`git branch -r`). Work already started on the
  issue continues in its own worktree. If `git worktree list` shows the branch checked
  out anywhere else, say so instead of reusing it.
- Set the worktree up as the repository's docs say: dependencies, and ignored files
  such as `node_modules` linked from the main checkout.
- Never run the application against real data or real services from the worktree; the
  tests are isolated, the rest waits for the merge.
- Write edit scripts and PR bodies to the scratchpad. Run git commands on their own.

## 3. Build

- Tests for every change, written as the repository writes them. Docs and skills the
  change touches are updated in the same change.
- **Mutation-check** the assertions that pin the fix or the feature: break the code
  they guard, see them fail, then restore it from a saved copy (never `git checkout`,
  which would drop the rest of the work).
- For a race or a bug, write the failing test first. Make an interleaving
  deterministic rather than hoping the scheduler reproduces it.
- A migration (data, schema, state) is a new file, never an edit of an applied one.
- Run the repository's formatters, linters and tests before each commit.
- Commit messages follow the history's style; the last commit closes the issue
  (`Closes #N`). No attribution lines unless the repository uses them.
- **Open the PR at the first commit**: `pacenotes pr <N>` pushes the branch and opens
  its draft pull request, titled as the issue, closing it. Run it again after later
  commits: it pushes and keeps the same PR.
- A scope the issue contradicts, or a decision it leaves open: ask the user
  (`AskUserQuestion`), recommended option first.

Done when every point of the spec is built, committed and pushed. Report the PR, what
was built, and what the tests cover.
