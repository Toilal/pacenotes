---
name: issue-autopilot
description: "Run GitHub issues all the way without stopping: refine, implement, review, verify, merge, then the next one. 'autopilot #12', 'do #12 and #13 end to end', 'ship #12 in autonomy', 'clear the next 3 issues'."
argument-hint: "<issue numbers, a description to open one from, or how many of the next ones>"
allowed-tools: ["Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes next:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes show:*)"]
---

# Issues on autopilot

The CLI is `uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).
With no uv (`uv: command not found`), show the user how to install it
(https://docs.astral.sh/uv/getting-started/installation/), and stop.
uv failing on its folders or its downloads, as in Claude Code's sandbox: run the command
again outside the sandbox, which the user is asked about, and point them to
https://github.com/Toilal/pacenotes/blob/main/plugin/README.md#in-claude-codes-sandbox.
Talk to the user in their language; ask them through `AskUserQuestion`, the recommended
option first.

Run each step with the `Skill` tool (`pacenotes:<name>`), always with `autonomy` at the
end of its args. Its rules are in it, not here. Autonomy never lowers a gate: no
`--force`, no criterion marked nor finding dismissed without its proof.

Arguments: `$ARGUMENTS`, the issues to take:

- numbers: those, in that order;
- a description: the one `issue-new` opens from it;
- a count: `pacenotes next --limit 3`, in its order; nothing given, the first one.

Say which ones, then take them one after the other. `pacenotes show <N> --comments none`
says where each stands:

- `status:ready` or `status:doing`: `issue-ship`;
- `status:blocked` or closed: leave it, go on to the next one;
- otherwise `issue-refine`, then `issue-ship` if it is now ready. If it is not, a
  decision is the user's: leave it, go on to the next one.

A run that stops before its merge stops the series: the next issues may build on it.

Report one table, a row per issue: its PR, the review (passes, findings fixed), the
criteria (proved, deferred), the outcome (merged, left, or stopped and why). Then what is
left to the user: decisions, criteria to check after deployment, issues filed.
