---
name: review
description: "Review an issue's branch and fix what is found, in a loop: each pass is the assistant's native review, then a fresh reviewer who sorts its findings, all in one PR comment. 'review #12', 'review and fix', 'loop the review'."
argument-hint: "<issue number> [autonomy]"
allowed-tools: ["Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes review:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes show:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes config:*)"]
---

# Review a branch, then fix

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
An issue is written wholly in its own language (`language:` in what pacenotes prints;
`not said`: the one its text is in): title, sections, criteria, findings and notes; only
code, commands and names stay as they are.

Arguments: `$ARGUMENTS`: the issue number, then `autonomy` to take the recommended
answers and ask only about a decision that blocks.
`pacenotes config autonomy` printing `true` counts as `autonomy` given.
Run in the checkout on the issue's branch: its worktree, or this one.
<!-- assistant:claude -->
When Claude Code's advisor is available and `pacenotes config advisor` prints `true`,
consult it at each moment named below, once each time: write in a few lines what you
submit, call it, then say in one line what its advice changed, or that it changed
nothing. It is neither a gate nor a reviewer: no finding is dismissed nor criterion
marked on its word, and where it goes against the issue or a test, say so and keep to
the issue, or ask. Without it, go on and say nothing of it; never turn it on, nor ask
the user to.
<!-- /assistant:claude -->

You are the **author**: you fix. The **reviewer** is someone else at every pass, so never
review your own fixes, nor grade, translate, reword, filter or drop a finding.

`pacenotes review <N>` keeps the loop in one comment of the issue's pull request, and ends
with `next:`, what to do now. Follow it until the review is clean; commit before each
pass. The first pass finds the defects of the branch; the later ones only check its fixes.
When it says that the review is turned off by the configuration, there is none to make:
say so, never that the branch is reviewed, and stop.

**Before the first pass**, check the description. `pacenotes pr <N>` gives the commits made since the PR's description was written. Rewrite
the sections they make wrong or incomplete, and only those:
`pacenotes pr <N> --fill ID=FILE` (`--body FILE` when it has no section). A behaviour, a
decision or something to do when updating counts; a typo, a test or a fix that changes
nothing it says does not. It says the state of the branch, never its history, and copies
neither the proofs, the findings nor the test results.

- **A pass**, the same each time:
  1. <!-- assistant:claude -->Run the `code-review` skill with exactly the args `next:` gives. When `next:` names
     a model for it, give that instead to a fresh general-purpose agent (`Agent` tool,
     never a fork) on that model: it runs the skill with those args, waits for its
     result, which comes in the background, and answers with all its findings.<!-- /assistant:claude --><!-- assistant:codex -->Run the `codex review` command `next:` gives, and read its findings.<!-- /assistant:codex --> Write all its
     findings verbatim to a scratchpad file, as a JSON list in their own fields
     (`severity`, `file`, `line`, `summary`, `failure_scenario`), `[]` for none.
  2. `pacenotes review <N> brief FILE --commit START...SHA`, as `next:` gives it, opens the pass
     and prints the reviewer's task: give it, verbatim and alone, to a fresh
     <!-- assistant:claude -->general-purpose agent (`Agent` tool, never a fork)<!-- /assistant:claude --><!-- assistant:codex -->context: a subagent, else `codex exec --sandbox workspace-write` with the task as its only prompt, in the sandbox the skills run in (`<plugin>/README.md`), so that it can record its answer<!-- /assistant:codex -->, with the model and effort
     `next:` names. `pacenotes review <N> brief` prints it again.
  3. That agent records its answer itself, with the command its task ends with: never
     copy, read nor complete it. Then `pacenotes review <N>`. Still under way: <!-- assistant:claude -->ask the
     agent to go on (`SendMessage`), or give the task to a fresh one.<!-- /assistant:claude --><!-- assistant:codex -->give the task to a fresh context.<!-- /assistant:codex -->
- **A pass with no reviewer**, when `next:` gives `native FILE` where it would give
  `brief FILE`: the native review as in 1, then that command, which grades its findings
  and records the pass. It replaces 2 and 3: launch no reviewer.
- **Settle** each finding:
  - Critical or major, before its commit: write in one sentence the rule the code must
    follow, from the cause and not from the finding's scenario; list every case it has
    to decide, those that worked already included, each with a test; see each fail
    without the fix, but those that worked, which pass with and without it. When the
    rule comes from the issue and is what goes wrong: ask, never patch around it.
  - There before the change: fix it when it is the issue's own subject; otherwise open
    an issue with the `pacenotes:new` skill, then
    `pacenotes review <N> file F2 --issue OTHER`. For an issue kept on the fork, that one
    would be upstream's: opened only once the user agreed, even under `autonomy`, and
    until then `dismiss` it, as there before the change, and name it in the report.
  - Minor: fix it only when cheap and clearly right, else `pacenotes review <N> skip F3`:
    each fix is new code to review.
  - Reopened: its fix was the wrong one. Go back to the cause and change the design, by
    removing code when that does it; never one more guard on top. Before its commit,
    the rule and its cases in a scratchpad file, then
    `pacenotes review <N> check F1 --rule FILE` prints the task of a check: give it,
    verbatim and alone, to a fresh <!-- assistant:claude -->general-purpose agent (`Agent` tool, never a fork)<!-- /assistant:claude --><!-- assistant:codex -->context: a subagent, else `codex exec --sandbox workspace-write` with the task as its only prompt, in the sandbox the skills run in (`<plugin>/README.md`), so that it can record its answer<!-- /assistant:codex -->.
    Complete the fix with what it finds missing; it is no pass.
  - Out of the issue's scope: never fixed here. Dismiss it, quoting the issue, or file it.
  - One that does not hold, whatever its criticality:
    `pacenotes review <N> dismiss F1 --reason "the proof"`, a test run or the code that
    rules it out.
  - Ask when a fix needs what the issue does not (a dependency, a stored field, a public
    option), or when the finding contradicts the issue (`pacenotes show <N>`).
<!-- assistant:claude -->
- **The advisor**, any size: the fix of a critical or major finding, ready, before its
  commit, submitted with the rule it follows and the cases it decides.
<!-- /assistant:claude -->
- **Fix** one finding a commit, whose subject says what the fix changes: run the
  formatters, linters and tests, commit, `pacenotes pr <N>` to push, then
  `pacenotes review <N> fix F1 --commit SHA --test "tests/test_x.py::test_y"`. Only when
  one change cannot be split: `pacenotes review <N> fix F2 --same-as F1`.
- **The user decides**, after the last pass allowed, on the fixes not reviewed again:
  one more pass (the command `next:` gives, with its `--extra`), dismiss them
  with their reason, or merge with `--force`. `autonomy` takes none of the three: stop
  there.

Code added after a clean review, such as a conflict solved at the merge, is one more pass:
commit it, then make the pass `pacenotes review <N>` gives for the commits made since, with
its args, its range and its commands. After the last pass allowed, it is the user's call.

Report the passes, the comment's link, and the findings fixed, dismissed (why) and filed
(where).
