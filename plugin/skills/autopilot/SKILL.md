---
name: autopilot
description: "Run issues all the way without stopping: refine, implement, review, verify, merge, then the next one. 'autopilot #12', 'do #12 and #13 end to end', 'ship #12 in autonomy', 'clear the next 3 issues'."
argument-hint: "<issue numbers, a description to open one from, or how many of the next ones>"
allowed-tools: ["Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes next:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes show:*)"]
---

# Issues on autopilot

The CLI is `uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).
With no uv (`uv: command not found`), show the user how to install it
(https://docs.astral.sh/uv/getting-started/installation/), and stop.
uv failing on its folders or its downloads, as in Claude Code's sandbox: show the user
https://github.com/Toilal/pacenotes/blob/main/plugin/README.md#in-claude-codes-sandbox,
and stop.
Talk to the user in their language; ask them through `AskUserQuestion`, the recommended
option first.

Run each step with the `Skill` tool (`pacenotes:<name>`), always with `autonomy` at the
end of its args. Its rules are in it, not here. Autonomy never lowers a gate: no
`--force`, no criterion marked nor finding dismissed without its proof.

Arguments: `$ARGUMENTS`, the issues to take:

- numbers: those, in that order;
- a description: the one the `pacenotes:new` skill opens from it;
- a count: `pacenotes next --limit 3`, in its order; nothing given, the first one.

Say which ones, then take them one after the other. The `next:` line of
`pacenotes show <N> --comments none` says what to run for each:

- `refine`: the `pacenotes:refine` skill, then `pacenotes:deliver` if it is now ready. If
  it is not, a decision is the user's: leave it, go on to the next one;
- any other skill, a step of a ready issue: `pacenotes:deliver`;
- `nothing`, closed or blocked: leave it, go on to the next one;
- `cannot tell`: stop the series, and say why.

A run that stops before its merge stops the series: the next issues may build on it.

Report one table, a row per issue: its PR, the review (passes, findings fixed), the
criteria (proved, deferred), the outcome (merged, left, or stopped and why). Then what is
left to the user: decisions, criteria to check after deployment, issues filed.
