---
name: verify
description: "Prove each acceptance criterion of an issue from its branch (a test, a command, a check) and record it on the issue, or defer one only a deployment can check. 'verify the criteria of #12', 'is #12 accepted'."
argument-hint: "<issue number> [autonomy]"
allowed-tools: ["Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes ac:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes section:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes seal:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes config:*)"]
---

# Verify the acceptance criteria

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
An issue is written wholly in its own language (`language:` in what pacenotes prints;
`not said`: the one its text is in): title, sections, criteria, findings and notes; only
code, commands and names stay as they are.

Arguments: `$ARGUMENTS`: the issue number, then `autonomy` to take the recommended
answers and ask only about a decision that blocks.
`pacenotes config autonomy` printing `true` counts as `autonomy` given.
Run in the checkout on the issue's branch: its worktree, or this one.

`pacenotes ac <N>` lists the criteria and where each stands; lines it reports out of
format: `pacenotes ac <N> --format`. When it says that acceptance is turned off by the
configuration, there is nothing to prove: say so, and stop. For each one pending:

- **The branch proves it**, by a test that fails without the change, a command and its
  output, or a check run:
  `pacenotes ac <N> AC-1 --proof "tests/test_inbox.py::test_empty"`. A command goes
  between backticks, in single quotes; a check run is given by its link.
- **Only a deployment can check it**:
  `pacenotes ac <N> AC-3 --defer "where, when, what is measured"`.
- **Only an observation proves it** (a screen, an empty state, a message): offer the
  `pacenotes:preview` skill, where the person checks it by hand; under `autonomy`, as
  any other.
- **Nothing proves it**: work is left. Write the missing test, or the missing code and
  have it reviewed with the `pacenotes:review` skill; commit, then `pacenotes pr <N>`
  pushes.
- **It is wrong**: ask, then rewrite the whole list, one criterion a line:
  `pacenotes section <N> --fill acceptance=FILE`. Those kept word for word keep their
  status.
- Criteria changed on an issue whose criteria are sealed (a `seal:` line in what
  `pacenotes ac <N>` prints): when the change keeps what they check, a rewording, a
  criterion split in two or one added for a case the issue already says,
  `pacenotes seal <N>` takes it in; when a criterion is removed or weakened, or checks
  something else, show the person what changed and seal only once they approve it:
  under `autonomy`, a decision that blocks, and with `pacenotes config autonomy`
  printing `true`, left unsealed for the merge to refuse. Report each seal with the
  criteria it took in.

In contribution mode, criteria and proofs may be in upstream's issue (a `criteria:` line
says so when the issue is shown): write them for its maintainers, who know nothing of
pacenotes.

Never mark one to get past the merge; `pacenotes ac <N> AC-1 --reset` undoes a mark.

Done when nothing is pending. Report each criterion with its proof, or how to check it
after deployment.
