---
name: issue-ship
description: "Take a GitHub issue from spec to merge in a Claude worktree: refine it, implement it with tests, then hand off to the review, verify and merge skills. 'ship #12', 'do ticket #12 and merge it', 'chain #12 and #13'."
argument-hint: "<issue number, or a description to open one from> [autonomy]"
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes show:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes set:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes next:*)"]
---

# Ship an issue

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).

This skill is the **order of operations**. Each step that has its own skill is handed
to it with the `Skill` tool (`pacenotes:<name>`), with args `<N>`, plus `autonomy`
when the run has it; that skill's rules are not restated here. The rules the work
follows are the repository's: its `CLAUDE.md` files and `CONTRIBUTING.md`. Talk to the
user in their language. What goes to git and GitHub follows the repository's history.

Arguments: `$ARGUMENTS`: an issue number, or a description to open one from, then the
run's standing choices.

**Autonomy** ("in autonomy", said for the run or passed in the arguments): the run, and
every skill it hands work to, goes on without stopping for the user. What still stops
it is a decision that genuinely blocks: a scope the issue contradicts, a finding that
cannot be fixed inside the diff without the user's say, a login, a payment, anything
the repository's rules leave to the user. A question about progress is answered in a
few lines (a table per issue), not by stopping.

## 1. The spec

- No issue yet: hand off to the `issue-new` skill.
- `pacenotes show <N> --comments refinement`. If the issue is `status:ready` with a
  refinement comment the user validated, build on it. Otherwise hand off to
  `issue-refine`, and build nothing before the refinement is validated.
- `pacenotes set <N> --status doing`.

## 2. Worktree

- `EnterWorktree` with `name: "<slug>"` (under `.claude/worktrees/`). Name the branch
  as the repository names its branches (`git branch -r`). If `git worktree list` shows
  the branch checked out elsewhere, say so instead of reusing it.
- Set the worktree up as the repository's docs say: dependencies, and ignored files
  such as `node_modules` linked from the main checkout.
- Never run the application against real data or real services from the worktree; the
  tests are isolated, the rest waits for the merge.
- Write edit scripts and PR bodies to the scratchpad. Run git commands on their own.

## 3. Implement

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

## 4. Hand off

In turn, each on the work in hand:

1. `issue-review`: the review loop and its fixes. Then `pacenotes pr <N>` to push
   them.
2. `issue-verify`: each acceptance criterion proved on the issue.
3. `issue-merge`: the gate, the description, the merge and the cleanup.

When one of them stops on a decision of the user's, stop: the issue stays
`status:doing`, its draft PR showing where the work stands.

## 5. Report and go on

- Report: what shipped (PR, commits), the root cause, the fixes the review drove, the
  gate's result, and anything left open and where it was filed.
- Several issues in a row: one worktree each, in turn. When the user asked for "the
  next ones", `pacenotes next` gives the next one.

A request for only part of this ("review it", "merge it") goes to the skill for that
part, on the work in hand.
