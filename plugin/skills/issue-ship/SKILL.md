---
name: issue-ship
description: "Take a GitHub issue from spec to merge in a Claude worktree: refine and validate it, implement with tests, adversarial review and fixes, merge gate, PR, merge, cleanup. 'ship #12', 'do ticket #12 and merge it', 'chain #12 and #13'."
argument-hint: "<issue number, or a description to open one from> [autonomy]"
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes set:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes next:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes section:*)"]
---

# Ship an issue

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).

The rules the work follows are the repository's: its `CLAUDE.md`, the `CLAUDE.md` of
each folder the change touches, `CONTRIBUTING.md` — read them, don't restate them. This
skill is the **order of operations**. Talk to the user in their language; what goes to
git and GitHub (commits, PR, issue comments) follows the repository's history, its
language and its commit convention.

Arguments: `$ARGUMENTS` — an issue number, or a description to open one from, then the
run's standing choices, if any.

**Autonomy** ("in autonomy", said for the run or passed in the arguments): the run goes
on without stopping for the user. The refinement is still posted and its card shown,
but not put to a question. The worktree is removed after the merge without asking. In a
series, the next issue follows directly. What still stops the run is a decision that
genuinely blocks: a scope the issue contradicts, a finding that cannot be fixed inside
the diff without the user's say, a login, a payment, anything the repository's rules
leave to the user. Pass the choice on in the arguments of each following issue. A
question about progress is answered in a few lines (a table per issue), not a stop.

## 1. The issue is the spec

- No issue yet: open one with the `issue-new` skill.
- `status:ready` with a refinement comment the user validated: build on it.
- Otherwise refine it with the `issue-refine` skill (passing `autonomy` on), and build
  nothing before it is validated.
- Then `pacenotes set <N> --status doing`.
- Any later decision that is the user's (a scope question a review raises, a finding to
  defer) goes through `AskUserQuestion`, not a stop.

## 2. Worktree

- `EnterWorktree` with `name: "<slug>"` (under `.claude/worktrees/`). Name the branch
  as the repository's branches are named (`git branch -r`). If `git worktree list`
  shows the branch checked out elsewhere, say so instead of reusing it.
- Set the worktree up as the repository's docs say (dependencies, ignored files such as
  `node_modules` linked from the main checkout).
- Never run the application against real data or real services from the worktree; the
  tests are isolated, the rest waits for the merge.
- Write edit scripts and PR bodies to the scratchpad; run git commands on their own.

## 3. Implement

- Tests for every change, as the repository writes them; docs and skills touched in the
  same change.
- **Mutation-check** the assertions that pin the fix or the feature: break the code
  they guard, see them fail, restore it from a saved copy (never `git checkout`, which
  would drop the rest of the work).
- For a race or a bug, write the failing test first; make an interleaving deterministic
  rather than hoping the scheduler reproduces it.
- A migration (data, schema, state) is a new file, never an edit of an applied one.
- Run the repository's formatters, linters and tests before each commit.
- Commit messages as the history writes them; the last commit closes the issue
  (`Closes #N`). No attribution lines unless the repository uses them.
- **Open the PR at the first commit**, as a draft, against the default branch
  (`gh repo view --json defaultBranchRef`): `git push -u origin <branch>`, then
  `gh pr create --draft --base <default> --head <branch> --title "<title>"
  --body-file <file>`. The body starts with a summary of what and why, and
  `Closes #N`. Push every later commit as it lands (`--force-with-lease` after a
  rebase).

## 4. Adversarial review, then fix

- Run the `code-review` skill on the branch, everything committed:
  `args: "high <branch>"`; `medium` for a fix confined to one module. Never `max` or
  `ultra` unless the user asks. No `--fix`: a fix lands with its test.
- The review checks correctness and the repository's rules, not the spec: check each
  of the issue's acceptance criteria (`pacenotes section <N> acceptance`, `AC-1`…)
  against the diff and its tests yourself.
- Fix the material findings with tests, each mutation-checked, then commit. Fix the
  pre-existing findings of the same class as the issue too; open a **new issue**
  (`issue-new`, linked) for the others rather than widening the PR. Take a nit only
  when it is cheap and clearly right.
- Verify the fixes, then stop: one review pass, no second full review.

## 5. Merge gate

- Bring the branch up to date with the default branch the way the repository merges
  (a rebase for a linear history, a merge otherwise), then push.
- Run the repository's full checks **in the background**, output to a scratchpad log,
  and read the summary when it finishes.
- `gh pr checks <number> --watch`: the CI must be green.
- A failure is never waved through. Re-run a failing test alone: one that passes alone
  is named in the PR as flaky, one that keeps failing is yours to fix before merging.

## 6. Finish the PR and merge

- Bring the draft's body up to date (`gh pr edit <number> --body-file <file>`): what
  and why (the root cause for a bug), each acceptance criterion and the test or check
  that proves it, the checks run and their results, the mutation checks, the review's findings fixed and those filed elsewhere, `Closes #N`.
- `gh pr ready <number>`, then merge it with a method the repository allows and its
  history uses (`gh repo view --json mergeCommitAllowed,rebaseMergeAllowed,squashMergeAllowed`):
  `gh pr merge <number> --rebase|--squash|--merge`. When a rule keeps the PR from
  being merged (a required review, a protected branch), stop there and say so.
- Confirm: `gh pr view <number> --json state,mergeCommit` and
  `gh issue view <N> --json state` (closed), then `pacenotes set <N> --status none`.

## 7. Report and clean up

- Report: what shipped (PR, commits), the root cause, the fixes the review drove, the
  gate's result, anything left open and where it was filed.
- **Ask** before removing the worktree, with `AskUserQuestion` (under autonomy, remove
  it without asking). On yes: `ExitWorktree` (`remove`; `discard_changes: true` only
  once everything is pushed and merged), delete the local branch, then
  `git pull --ff-only` in the main checkout. Never touch another session's worktree.
- Several issues in a row: one worktree each, in turn; `pacenotes next` gives the
  following one when the user asked for "the next ones".

A request for only part of this ("finish the PR", "merge it", "remove the worktree")
runs that step alone, on the work in hand, not the cycle from the top. When the run
stops before the merge, the issue stays `status:doing`, its draft PR showing where the
work stands.
