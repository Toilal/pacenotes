---
name: next
description: "Pick the next issue to work on from the labels: refined first, then by priority, bugs first, smaller first. 'what should I work on', 'next ticket', 'what is left to do', 'show the backlog'."
argument-hint: "[how many to list]"
allowed-tools: ["Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes next:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes labels)"]
---

# The next issue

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
option first.

Arguments: `$ARGUMENTS`: how many to list; by default, as many as the configuration says.

1. `pacenotes next`, with `--limit N` only when a count is given: the issues to take,
   best first, then those being built and those blocked. When none has a label,
   `pacenotes labels` says whether the repository is set up: any to create (`+`), offer
   the `pacenotes:setup` skill.
2. Show them, one line each with why it ranks there, then those being built apart, each
   with who holds it (its `held by:`), and what is blocked. A question about the backlog
   alone stops here.
3. Ask which to take, among the issues ranked and those being built left (`held by: no
   session, left`), then run its skill:
   - `ready`, or being built and left: the `pacenotes:deliver` skill;
   - `refine` or no status: the `pacenotes:refine` skill, or `pacenotes:autopilot` to
     go all the way without stopping.

   None to take: say there is nothing new to take, and stop. Any other issue being built
   (held by a session, not here, or who holds it cannot be told) is not offered: resumed
   only when the user names it, with the `pacenotes:deliver` skill.
