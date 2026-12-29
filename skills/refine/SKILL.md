---
name: refine
description: "Refine an issue before building it: read the code it touches, settle what it leaves open, fill its sections and have the user validate it. 'refine #12', 'clarify this ticket', 'is #12 ready to build'."
argument-hint: "<issue number> [autonomy]"
allowed-tools: ["Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes show:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes labels)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes section:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes check:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes set:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes ac:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes seal:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes config:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes decisions:*)"]
---

# Refine an issue

Make the issue a spec that can be built without guessing.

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
<!-- assistant:claude -->
When Claude Code's advisor is available and `pacenotes config advisor` prints `true`,
consult it at each moment named below, once each time: write in a few lines what you
submit, call it, then say in one line what its advice changed, or that it changed
nothing. It is neither a gate nor a reviewer: no finding is dismissed nor criterion
marked on its word, and where it goes against the issue or a test, say so and keep to
the issue, or ask. Without it, go on and say nothing of it; never turn it on, nor ask
the user to.
<!-- /assistant:claude -->

In contribution mode (pacenotes prints a `contribution mode:` line), read upstream's `CONTRIBUTING.md`, its templates
and what it says of AI-assisted contributions, and follow them. A rule that forbids or
restricts these is told to the user, quoted, before anything is proposed there; one that
forbids them is a decision that blocks, under `autonomy` too.

Before going against a decision `pacenotes decisions` lists, say when it was taken, on
which issue and why, then ask whether to keep it, the recommended answer, or go back on
it; under `autonomy`, it is kept.

1. **Read** `pacenotes show <N>`, its comments included, the issues it links
   (`pacenotes show OTHER --comments none`), the code it touches, the repository's
   <!-- assistant:codex -->`AGENTS.md`, <!-- /assistant:codex -->`CLAUDE.md` files and `CONTRIBUTING.md`, and `pacenotes decisions --path PATH` on the
   files it touches. An issue on no template:
   `pacenotes adopt <N> --lang LANG --apply` first, `LANG` the code of the language it
   is written in. When `show` says that upstream's text changed since the note was
   taken, read it at its link, and take what changed into the sections.
2. **Settle** each point it leaves open: a behaviour, a migration, a compatibility, the
   edge of the scope. For a bug, find the root cause.
   A technical point reading the code does not settle (whether an approach works, how a
   library or an API really behaves, what a query costs, a bug to reproduce) goes to
   the `pacenotes:prototype` skill <!-- assistant:claude -->(`Skill` tool)<!-- /assistant:claude --><!-- assistant:codex -->(its `SKILL.md` in `<plugin>/codex-skills/prototype/`)<!-- /assistant:codex -->, with args
   `<N>` and the point, plus `autonomy` when given, before it becomes a question; its
   finding is written at step 3 like any point settled.
<!-- assistant:claude -->
   **The advisor**, size `M` or more (none yet: as the points settled make it, else `M`):
   the points settled, before they are written, submitted with what was left out.
<!-- /assistant:claude -->
3. **Write** it all into the issue's description, and nowhere else: never a comment.
   One scratchpad file for each section that changes, all in one call:
   `pacenotes section <N> --fill ID=FILE --fill ID=FILE`.
   - Each point settled goes to the section it is about, with why in a few words: the
     behaviour and the approach to `specs` or `description`, a bug's root cause and its
     fix to `diagnosis`, what is left out to `out_of_scope`. `questions` keeps only the
     decisions still open (`context`, in a bug), each with the finding behind it and the
     recommended answer.
   - `acceptance`, unless `show` says it is turned off by the configuration, holds one
     criterion a line, "When …, then …", checkable by a test, a
     command or an observation, and nothing else; one only a deployment can check says
     where, when and what is measured. In contribution mode, they are written in
     upstream's issue when the user may edit it: in its language, for maintainers who
     know nothing of pacenotes. Lines `show` reports out of format:
     `pacenotes ac <N> --format`.
   - Criteria changed on an issue whose criteria are sealed (a `seal:` line in what
     `pacenotes ac <N>` prints): when the change keeps what they check, a rewording, a
     criterion split in two or one added for a case the issue already says,
     `pacenotes seal <N>` takes it in; when a criterion is removed or weakened, or checks
     something else, show the person what changed and seal only once they approve it:
     under `autonomy`, a decision that blocks, and with `pacenotes config autonomy`
     printing `true`, left unsealed for the merge to refuse. Report each seal with the
     criteria it took in.
   - Labels wrong or missing: `pacenotes set <N> --kind feature --priority medium --size M`,
     from what `pacenotes labels` says each means. The size is the largest of the
     change's scope, uncertainty and risk; `XL`: offer to split it.
   - An open issue it needs first, as its text or the code shows:
     `pacenotes set <N> --blocked-by OTHER`, and tell the user which.
4. **Show** its card: the `pacenotes:card` skill <!-- assistant:claude -->(`Skill` tool)<!-- /assistant:claude --><!-- assistant:codex -->(its `SKILL.md` in `<plugin>/codex-skills/card/`)<!-- /assistant:codex -->, with args `<N>`.
5. **Validate**: one question per decision, each standing on its own; with none, one
   question on the issue as a whole. Under `autonomy`, a decision that is not evident
   blocks, and only it is asked: one that goes against what the issue writes, its
   recommended answer or its scope, or one with several reasonable answers, none of them
   clearly better; nothing is asked on the issue as a whole. With
   `pacenotes config autonomy` printing `true`, which only the user sets, no decision
   blocks: none is asked.
   The answers, and the recommended ones taken without asking, with why, go into the
   description.
   - Nothing left open: `pacenotes check <N> --all --ready`.
   - Otherwise tick only the boxes that hold (`pacenotes check <N> context acceptance`),
     and the issue stays `status:refine`.

Once ready, offer the `pacenotes:deliver` skill.
