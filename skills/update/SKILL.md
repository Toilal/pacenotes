---
name: update
description: "Bring an issue's branch up to date with the default branch: rebase or merge as the history does, resolve the conflicts, review what they changed, push, checks green. 'update #12', 'rebase the branch', 'bring #12 up to date'."
argument-hint: "<issue number> [autonomy]"
allowed-tools: ["Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes checks:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes base)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes config:*)"]
---

# Bring an issue's branch up to date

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

Arguments: `$ARGUMENTS`: the issue number, then `autonomy` to take the recommended
answers and ask only about a decision that blocks.
`pacenotes config autonomy` printing `true` counts as `autonomy` given.
Run in the checkout on the issue's branch: its worktree, or this one.

1. **Bring in the default branch** as the repository's history does: rebase onto it, or
   merge it; the one `pacenotes base` fetches and names, origin's, upstream's for a
   fork, or the local one with no remote. A pull request that targets another branch brings in that one, the base
   the merge counts against and names when it refuses. A conflict is resolved by what
   each side meant, read from its commits and its issue; one that only the user can
   settle is asked, even under `autonomy`.
2. **Review**: code a conflict changed goes through the `pacenotes:review` skill, a pass
   on the whole branch, before anything else.
3. **Push**: `pacenotes pr <N>`.
4. **Checks**: `pacenotes checks <N> --watch`, in the background, until all are green.
   What the CI does not run, run here. A failing test that passes when run again is
   flaky: name it in the PR. Any other failure is fixed, and its fix goes through the
   `pacenotes:review` skill.

Report what came in from the default branch, the conflicts and how each was resolved,
and the checks.
