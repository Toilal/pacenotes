---
name: issue-review
description: "Review an issue's branch and fix what is found, in a loop: Claude Code's native review first, then a fresh reviewer for each round of fixes, every pass in one issue comment. 'review #12', 'review and fix', 'loop the review'."
argument-hint: "<issue number> [autonomy]"
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes review:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes show:*)"]
---

# Review a branch, then fix

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).

Two roles, never merged. This session is the **author**: it fixes and commits. The
**reviewer** judges: Claude Code's native `code-review` skill for the first pass, a
new subagent with a fresh context for each later one. The author never reviews its own
fixes, and never rewords, filters or drops a finding.

`pacenotes review <N>` keeps the loop: the passes, the findings numbered `F1`, `F2`… and
how each was settled, all in one comment on the issue, which it updates at each step.
It ends with a `next:` line that says what comes next: follow it.

Arguments: `$ARGUMENTS`: the issue number, and `autonomy` when the user said to carry
on without stopping. Run in the checkout of the issue's branch. Commit everything
before a pass: `pass` refuses a checkout with uncommitted changes. Talk to the user in
their language.

## The loop

1. `pacenotes review <N>`: where the review stands, and `next:`.
2. **Native review** (`next:` names it): invoke the `code-review` skill with the
   `Skill` tool, with exactly the args `next:` gives, `<level> <base>...<head>`. These
   are full shas: given no range, the skill reviews another checkout. Never pass
   `--fix`, `--comment`, `max` or `ultra`. Write the findings it reports verbatim, as
   a JSON list in its own fields (`severity`, `file`, `line`, `short_summary`,
   `summary`, `failure_scenario`), to a scratchpad file; `[]` when there are none.
   Then run `pacenotes review <N> pass FILE`.
3. **Settle** each finding `next:` lists:
   - `important` (a bug the change adds or makes worse): fix it with a test that
     fails without the fix, and mutation-check that test. Then commit and run
     `pacenotes review <N> fix F1 --test "tests/test_x.py::test_y"` (add `--commit SHA`
     when the fix is not `HEAD`). Findings with one cause share one commit and are
     listed together. A finding that does not hold:
     `pacenotes review <N> dismiss F1 --reason "the proof"`. The proof is a test run,
     or the code that rules it out; inconvenience is no reason to dismiss.
   - `pre_existing`: fix it when it is of the issue's own class. Otherwise open an
     issue with the `issue-new` skill, linked to this one, then run
     `pacenotes review <N> file F2 --issue OTHER`.
   - `nit`: fix it when it is cheap and clearly right; otherwise run
     `pacenotes review <N> skip F3`.
   - Ask the user through `AskUserQuestion`, recommended option first, when a fix
     needs a mechanism the issue does not ask for (a dependency, a lock, a stored
     field, a public option), or when a finding contradicts a decision of the issue.
   - Before each commit, run the repository's formatters and linters, and the tests of
     what changed.
4. **Review again** (`next:` says so): `pacenotes review <N> brief` prints the next
   reviewer's task. Start the reviewer with the `Agent` tool: a fresh general-purpose
   agent, never a fork. Its prompt is that output verbatim, with nothing added (no
   summary of the work, no case for a fix). Write its last message verbatim to a
   scratchpad file, run `pacenotes review <N> pass FILE`, then go back to 3.
5. The loop ends when `next:` says the review is clean. After five passes, if
   important fixes have still not been reviewed again, it stops: ask the user about
   each one (`AskUserQuestion`). They either dismiss it, with their reason, or decide
   on more work.

Asked to review commits added after a clean review: go to step 4. The brief covers what
changed since the last pass.

Report: the passes and the comment's link, the findings fixed (commit and test), those
dismissed and why, those filed and where.

**Autonomy**: ask only about a decision that blocks; take the recommended answers.
