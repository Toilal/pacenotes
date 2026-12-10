---
name: issue-autopilot
description: "Run GitHub issues all the way without stopping: refine, implement, review, verify, merge, then the next one. 'autopilot #12', 'do #12 and #13 end to end', 'ship #12 in autonomy', 'clear the next 3 issues'."
argument-hint: "<issue numbers, a description to open one from, or how many of the next ones>"
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes next:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes show:*)"]
---

# Issues on autopilot

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).

From an issue to its merge, without stopping for the user. Each step is a skill of its
own: run it with the `Skill` tool (`pacenotes:<name>`), always with `autonomy` after
the issue number. Its rules are in it, not here. Talk to the user in their language.

**Autonomy** means taking the recommended answers and recording them where each skill
says. The user is asked (`AskUserQuestion`) only about a decision that genuinely
blocks: a scope the issue contradicts, a finding that cannot be fixed inside the diff
without their say, a login, a payment, anything the repository's rules leave to them.
It never lowers a gate: no `--force`, no criterion marked without its proof, no finding
dismissed without one.

Arguments: `$ARGUMENTS`.

## 1. Which issues

- Issue numbers: those, in the order given.
- A description: open its issue with the `issue-new` skill, then take it.
- "The next ones", or a count: `pacenotes next --limit 3`, in its order. Nothing given:
  the first one alone.

Say which issues are taken, in which order, then start.

## 2. Each issue, one after the other

1. `pacenotes show <N> --comments refinement`. Unless it is `status:ready` or
   `status:doing`, run `issue-refine`. An issue still not ready after it has a decision
   left open: leave it, and go on to the next one.
2. `issue-ship`: implement, review, verify, merge.

A run that stops before its merge stops the series: the next issues may build on it.
A question about progress is answered in a few lines, without stopping.

## 3. Report

One table, a row per issue: its PR, the review (passes, findings fixed), the criteria
(proved, deferred), and the outcome (merged, left unrefined, or stopped and why). Then
what is left to the user: the criteria to check after deployment, the decisions left
open, the issues filed along the way.
