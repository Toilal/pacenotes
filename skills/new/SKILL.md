---
name: new
description: "Open an issue in this repository from a bug, an idea or the conversation, on its template and with pacenotes' labels: 'open an issue for this', 'file this bug', 'make a ticket of it', 'note this for later'."
argument-hint: "[what the issue is about] [local] [autonomy]"
allowed-tools: ["Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes labels)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes template:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes search:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes config:*)"]
---

# Open an issue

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

Arguments: `$ARGUMENTS`: what the issue is about (by default, what the conversation is
about), then `autonomy` to take the recommended answers and ask only about a decision
that blocks.
`pacenotes config autonomy` printing `true` counts as `autonomy` given.
`local` among them, in contribution mode, opens the issue on the fork alone, `local#3`,
for a change no issue of upstream is about: nothing of it is shown there, and every skill
takes `local#3` as an issue's number.
In contribution mode (pacenotes prints a `contribution mode:` line), read upstream's `CONTRIBUTING.md`, its templates
and what it says of AI-assisted contributions, and follow them. A rule that forbids or
restricts these is told to the user, quoted, before anything is proposed there; one that
forbids them is a decision that blocks, under `autonomy` too.

1. `pacenotes labels`: the labels and what each means. Any to create (`+`): the
   repository is not set up, offer the `pacenotes:setup` skill first; in contribution
   mode, go on: the fork's notes keep those upstream does not take.
2. `pacenotes search WORDS`: an open issue that already covers it is shown to the user;
   offer to comment on it instead.
3. Decide, from what the labels mean: the kind, the priority, the size (the largest of
   the change's scope, uncertainty and risk; `XL`: offer to split it), the repository's
   own labels that apply, and the title.
4. `pacenotes template KIND`: the sections, with what each one holds, then where the
   template comes from and its language. When it is `not said`, or pacenotes' own in
   another language than the repository's, add `--lang LANG`, the code of the
   repository's, here and in step 6.
5. Write what is known, and nothing invented, one scratchpad file a section; leave out
   `readiness` and the sections with nothing to say. `acceptance`, when the template
   has it, holds one criterion a line, "When …, then …", checkable, and nothing else. What is open goes to
   `questions`, or to `context` in a bug, with the recommended answer. An open issue it
   needs first, as its text or the code shows: `--blocked-by OTHER` in step 6, and tell
   the user which.
6. Open it:

```
pacenotes new KIND --title TITLE --priority medium --size M --label LABEL --fill ID=FILE --fill ID=FILE
```

   With `local`, that command and `--local`, its sections filled whether upstream uses
   pacenotes or not.

   Without it, when step 4 says that upstream does not use pacenotes, the issue is opened as
   upstream writes its own: the whole text in one file, on upstream's own template when
   that step names one, without a section nor a word of pacenotes. Its criteria alone go
   in a file of their own, in place of that template's section for them, left empty. Show
   both to the user as they will be published, and ask whether to open it (under
   `autonomy`, only show them), then
   `pacenotes new KIND --title TITLE --lang LANG --body FILE --fill acceptance=FILE`,
   with the same labels.

7. **Show** its card: the `pacenotes:card` skill <!-- assistant:claude -->(`Skill` tool)<!-- /assistant:claude --><!-- assistant:codex -->(its `SKILL.md` in `<plugin>/codex-skills/card/`)<!-- /assistant:codex -->, with args `<N>`.

Then offer the `pacenotes:refine` skill.
