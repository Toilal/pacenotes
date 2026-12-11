---
name: issue-review
description: "Review an issue's branch and fix what is found, in a loop: Claude Code's native review first, then a fresh reviewer for each round of fixes, every pass in one issue comment. 'review #12', 'review and fix', 'loop the review'."
argument-hint: "<issue number> [autonomy]"
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes review:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes show:*)"]
---

# Review a branch, then fix

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).
Talk to the user in their language; ask them through `AskUserQuestion`, the recommended
option first. What goes to git and GitHub is in the repository's language, without
personal data, credentials or internal names.
An issue is written wholly in its own language (`language:` in what pacenotes prints;
`not said`: the one its text is in): title, sections, criteria, findings and notes; only
code, commands and names stay as they are.

Arguments: `$ARGUMENTS`: the issue number, then `autonomy` to take the recommended
answers and ask only about a decision that blocks.
Run in the worktree of the issue's branch.

You are the **author**: you fix. The **reviewer** is someone else at every pass, so never
review your own fixes, nor reword, filter or drop a finding.

`pacenotes review <N>` keeps the loop in one comment of the issue, and ends with `next:`,
what to do now. Follow it until the review is clean; commit before each pass.

- **Native review**: run the `code-review` skill with exactly the args `next:` gives.
  Write its findings verbatim to a scratchpad file, as a JSON list in their own fields
  (`severity`, `file`, `line`, `summary`, `failure_scenario`), `[]` for none. Texts in
  another language than the issue's are translated, and only that: nothing reworded,
  softened, shortened or left out. Add to each, for a reader who does not know the code:
  - `title`: the defect in a few words;
  - `consequence`: what it costs whoever runs into it;
  - `criticality`: `critical` (data lost or damaged, a security hole, the main use
    broken), `major` (a wrong result or a failure in a real case) or `minor` (no wrong
    result for the user).

  Then `pacenotes review <N> pass FILE`.
- **Settle** each finding:
  - Critical or major: fix it with a test that fails without the fix.
  - There before the change: fix it when it is the issue's own subject; otherwise open
    an issue with the `issue-new` skill, then
    `pacenotes review <N> file F2 --issue OTHER`.
  - Minor: fix it when cheap and clearly right, or `pacenotes review <N> skip F3`.
  - One that does not hold, whatever its criticality:
    `pacenotes review <N> dismiss F1 --reason "the proof"`, a test run or the code that
    rules it out.
  - Ask when a fix needs what the issue does not (a dependency, a stored field, a public
    option), or when the finding contradicts the issue (`pacenotes show <N>`).
- **Fix** one finding a commit, whose subject says what the fix changes: run the
  formatters, linters and tests, commit, `pacenotes pr <N>` to push, then
  `pacenotes review <N> fix F1 --commit SHA --test "tests/test_x.py::test_y"`. Only when
  one change cannot be split: `pacenotes review <N> fix F2 --same-as F1`.
- **Review again**: give the output of `pacenotes review <N> brief`, verbatim and alone,
  to a fresh general-purpose agent (`Agent` tool, never a fork). Write its last message
  verbatim to a scratchpad file, then `pacenotes review <N> pass FILE`.
- **The user decides**, after the last pass allowed, on each fix not reviewed again:
  dismiss it with their reason, or merge with `--force`.

`next:` does not see commits added after a clean review: start those at **Review again**.

Report the passes, the comment's link, and the findings fixed, dismissed (why) and filed
(where).
