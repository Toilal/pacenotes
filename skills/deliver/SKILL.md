---
name: deliver
description: "Deliver a ready issue to its merge: implement it, review and fix it in a loop, prove its acceptance criteria, merge it. 'deliver #12', 'do ticket #12 and merge it', 'resume #12'."
argument-hint: "<issue number> [local] [autonomy]"
allowed-tools: ["Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes show:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes set:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes config:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes base)"]
---

# Deliver a ready issue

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

Arguments: `$ARGUMENTS`: the issue number, then `autonomy` to take the recommended
answers and ask only about a decision that blocks.
`pacenotes config autonomy` printing `true` counts as `autonomy` given.
`local` among them keeps the change on the fork, shown nowhere upstream: `pacenotes set
<N> --local` comes before anything else. It marks the issue, and every command follows
the mark: one marked already, `kept on the fork:` in `pacenotes show <N>`, needs no argument,
nor does `local#3`, an issue that only the fork has.

In `pacenotes show <N> --comments none`, its `held by:` line naming a session: say
which, and ask whether to go on, the recommended answer being to leave it; under
`autonomy`, leave it.

The `next:` line of `pacenotes show <N> --comments none` says where to start:

- one of the four steps below: at that step, in the checkout on the issue's branch once
  started; checked out nowhere, step 2 of `pacenotes:implement`, alone, puts it back first;
- `refine`: stop, and offer the `pacenotes:refine` skill, or `pacenotes:autopilot` to go
  all the way;
- no skill: stop, and say why it gives.

With the review turned off by the configuration, a pull request opened does not say that
the work is finished: check its branch against the issue first, and go on with
`implement` when some is left.

Run each step <!-- assistant:claude -->with the `Skill` tool (`pacenotes:<name>`)<!-- /assistant:claude --><!-- assistant:codex -->by its skill, `pacenotes:<name>` (its `SKILL.md` in `<plugin>/codex-skills/<name>/`)<!-- /assistant:codex -->, with args `<N>`, plus
`autonomy` when given. Its rules are in it, not here.

1. `pacenotes:implement`: the branch, the change and its tests, the draft PR.
2. `pacenotes:review`: the review and its fixes, until it is clean.
3. `pacenotes:verify`: the proof of each acceptance criterion.
4. `pacenotes:merge`: the checks, the merge, the cleanup.
   In contribution mode (pacenotes prints a `contribution mode:` line), its steps 1 and 2 alone, then
   `pacenotes pr <N> --ready`, which checks the same gates and marks the PR ready: the
   merge is upstream's, and 5 comes next. Once upstream has merged it, that skill
   whole, for its cleanup. So for an issue kept on the fork, whose local pull request is
   neither merged nor published.

5. `pacenotes:fork-integrate`, with `autonomy` alone as args when given, in contribution
   mode (`pacenotes base` prints `upstream/…`), whether 4 merged or left that to upstream,
   once the branch `pacenotes config contribution.integration` names exists, here or on
   origin: the fork's branch that gathers every open pull request.

Leave out 2 when `show` says that the review is turned off by the configuration, 3 when
it says so of the acceptance: the report says "turned off", never clean nor accepted.

A step that fails or waits on the user stops the run: never skip it. The issue stays
`status:doing`, to resume later.

Report what was delivered (the PR; for a bug, the root cause), what the review fixed, the
criteria to check after deployment, the issues filed.
