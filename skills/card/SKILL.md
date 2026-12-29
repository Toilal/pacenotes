---
name: card
description: "Show an issue as a card, one screen to understand it without opening it: why, what changes, what stays, the acceptance criteria, what is left to decide. 'show me #12', 'what is #12 about', 'the card of #12'."
argument-hint: "<issue number>…"
allowed-tools: ["Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes show:*)"]
---

# Show an issue's card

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

Arguments: `$ARGUMENTS`: the issue numbers; by default, the one the conversation is about.

`pacenotes show <N> --comments none` is what the card is made from: nothing invented,
nothing changed on the host. A card an issue, one screen at most:

- `#N — title`, its labels, its link;
- **Why**: the need or the problem;
- **What changes**, then **What stays**, for whoever uses it;
- **Acceptance**: what will be checked, and how many criteria are proved already; turned
  off by the configuration: only that;
- **To decide**: each decision left open, the finding behind it, the recommended answer;
  say so when there is none.

Explain a domain word the first time; no bare reference to the code. Write the card
itself in your message: what a tool prints does not reach the user.
