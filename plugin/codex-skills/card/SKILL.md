---
name: card
description: "Show an issue as a card, one screen to understand it without opening it: why, what changes, what stays, the acceptance criteria, what is left to decide. 'show me #12', 'what is #12 about', 'the card of #12'."
---

# Show an issue's card

The CLI is `uv run -q --script <plugin>/scripts/pacenotes --assistant codex` (written `pacenotes` below).
`<plugin>` is the folder that holds `codex-skills/`, two levels above this skill's own folder.
With no uv (`uv: command not found`), show the user how to install it
(https://docs.astral.sh/uv/getting-started/installation/), and stop.
uv failing on its folders or its downloads, as in Codex's sandbox: show the user
https://github.com/Toilal/pacenotes/blob/main/plugin/README.md#in-codexs-sandbox,
and stop.
Talk to the user in their language; ask them with a numbered list of choices, the recommended
option first.

Arguments: what it was given: the args of the skill that runs it, else the user's request: the issue numbers; by default, the one the conversation is about.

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
