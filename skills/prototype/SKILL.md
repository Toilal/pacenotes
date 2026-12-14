---
name: prototype
description: "Settle a technical point an issue leaves open with throwaway code: an approach, a library's or an API's real behaviour, a query's cost, a bug to reproduce. 'prototype it', 'try whether X works', 'spike this'."
argument-hint: "<issue number> <the point to settle> [autonomy]"
allowed-tools: ["Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes prototype:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes show:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes config:*)"]
---

# Settle a point with a prototype

Find out by running code what reading it does not tell, and give it back as a fact.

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

Arguments: `$ARGUMENTS`: the issue number, the point to settle, then `autonomy` to take
the recommended answers and ask only about a decision that blocks.
`pacenotes config autonomy` printing `true` counts as `autonomy` given.

A technical point only: whether an approach works, how a library or an API really
behaves, the shape of a payload, what a query costs, a bug to reproduce. A behaviour or
the edge of the scope is the user's to decide: give it back as a question.

1. **Read** `pacenotes show <N> --comments none` and the code the point is about.
2. **Make its folder**: `pacenotes prototype <N>` prints it, in the main checkout, out
   of git. Everything goes there, which can import the project's code; never edit a file
   of the project, not even to try.
3. **Try** the smallest thing that settles the point:
   - Nothing shared without the user's consent: no production database, no real mail,
     no paid third-party API, nothing changed on the host; dev or sandbox accounts,
     mocks and fixtures instead. That consent is asked even under `autonomy`; with
     `pacenotes config autonomy` printing `true`, no such prototype runs and the point
     stays open.
   - No secret written in the folder: read it from where the project keeps it.
   - Past about ten files or half a day of work, stop and offer an issue of its own
     instead: the `pacenotes:new` skill, kind `tech`.
4. **Give back** the finding, and write nothing to the issue: what holds, as a direct
   statement, and what it rules out. A statement a later reader could doubt (a
   library's support, an API's behaviour, a measured cost) carries a half-sentence of
   proof, such as "the library supports X (checked by a prototype during refinement)";
   never the folder nor the prototype's code.
5. **Throw it away**: `pacenotes prototype <N> --remove`, asked first, removing it the
   recommended answer; under `autonomy`, removed without asking.

Called alone, offer the `pacenotes:refine` skill to write the finding into the issue.
