---
name: ideate
description: "Find ideas for this repository with the user, from a theme, a problem or nothing, sort them, dig into the ones kept and open their issues. 'give me ideas', 'brainstorm with me', 'what could we add', 'I have a vague idea'."
argument-hint: "[a theme, a problem or a vague idea]"
allowed-tools: ["Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes issues:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes show:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes search:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes config:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes decisions:*)"]
---

# Find ideas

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

Arguments: `$ARGUMENTS`: the theme, problem or vague idea to start from; by default, the
whole project.

Nothing is written to the host before the user has chosen.

Before going against a decision `pacenotes decisions` lists, say when it was taken, on
which issue and why, then ask whether to keep it, the recommended answer, or go back on
it; under `autonomy`, it is kept.

1. **Frame**: read what the project is for and for whom (its `README.md`, docs and
   <!-- assistant:codex -->`AGENTS.md`, <!-- /assistant:codex -->`CLAUDE.md`), the code the theme touches, `pacenotes issues`, `pacenotes decisions`,
   and `pacenotes show OTHER --comments none` on the issues the theme touches. Ask only what these do not
   say and the ideas depend on: who it is for, what hurts, what is off the table.
2. **Diverge**: start from the issues: what they leave out taken together, what those
   done make possible. An idea an issue holds already, whatever its words, is no idea:
   look further. Then look from each of these angles before judging any idea:
   - what its users struggle with or work around;
   - what the code almost does already;
   - what comparable projects do, or fail at (a web search, with nothing private in it);
   - what to simplify, merge or remove;
   - one bold idea that changes what the project is.
3. **Sort**: keep at most `pacenotes config ideate.ideas`, each answering a real need
   that something shows: code, an issue, a source. Check each against the issues,
   `pacenotes search WORDS` for words the list does not show: one an issue holds is
   dropped; one close to an issue is kept only for what it adds, and names it; one
   turned down is kept only when something has changed since, and says what.
4. **Show** them, the best first, one short block each: the idea in a sentence, who it
   helps and with what, what shows the need, the effort (`XS` to `XL`), the main risk,
   the issue it is close to. Those dropped because an issue holds them are only counted,
   with the issues' numbers. Say which you would take, and why.
5. **Dig**: ask which to pursue; the user may also mix, turn round or reject them all,
   which starts again from 2 with what they said. For each one kept, argue against it:
   the strongest reason not to do it, a simpler way to the same end, the smallest
   version that would prove it. Settle with the user what is in and what is out.
6. **Open** the ones the user confirms, with the `pacenotes:new` skill and `autonomy`:
   the need, the idea, what was settled, what is still open. One too big for an issue
   becomes several, the smallest useful version first. One that only adds to an open
   issue is offered as a change to that issue, not as a new one.

Give the issues opened and the ideas set aside, each with its reason, then offer the
`pacenotes:refine` skill on the first one.
