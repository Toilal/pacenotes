---
name: setup
description: "Set pacenotes up in this repository: its labels on its host, its issue and pull request templates in the language chosen, and the open issues rewritten on them. 'set up pacenotes', 'install the issue templates', 'migrate our issues'."
argument-hint: "[language code, e.g. en or fr]"
---

# Set pacenotes up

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

One script does it all, from the repository's checkout: the labels on the host, the
templates of the issues and of the pull requests, committed, and with `--adopt` the open
issues rewritten on theirs, their text kept.

```
pacenotes setup [--lang LANG] [--map OLD=NEW]…                    # shows the plan, changes nothing
pacenotes setup [--lang LANG] [--map OLD=NEW]… --apply [--adopt]   # does it
pacenotes setup --files [--lang LANG] [--apply]                    # the issues in files
pacenotes setup --org [--only NAME… | --except NAME…] [--apply]    # the whole organization
```

**Issues in files** (`--files`): the issues as Markdown files on a branch of the
repository, with no issue tracker. Offer them, recommended, when the plan stops because
the checkout has no remote or its host cannot be told, beside adding a remote or setting
the `host` key the error names; offer them too when the user wants no issue tracker.
Taken, every step below runs with `--files`.

**A fork's checkout**, in contribution mode: the plan says that it needs no setup and
that nothing is written, whatever the options. Show it, and stop.

1. **Language**: `$ARGUMENTS`; else none when the plan without `--lang` shows templates
   the repository inherits of its owner (`= … (from …)`), as a language of its own
   would write copies that hide them; else that of the repository's issues and docs,
   among `en`, `fr`, `de`, `es`, `it`, `pt`, `nl`, `pl`, `ru`, `uk`, `tr`, `ja`, `zh`,
   `ko`.
2. Run the plan and show its output as it is.
   - **The repository's own labels**, listed after pacenotes' ones: propose a mapping
     for each whose name or description tells a kind, a priority, a size or a status
     (`--map "roadmap=type:feature"`, `--map "priority: medium=priority:medium"`). Ask
     the user which to keep, one question with them all; then run the plan again with
     the mappings kept, and show it.
3. Ask: apply and adopt the open issues (when the plan lists some), apply without them
   (recommended when they are many or carefully written), or cancel.
4. Apply, and show the output.
5. Say what is left: push the templates' commit, when there is one, the way the
   repository does, commit the
   line written in `CLAUDE.md` or `AGENTS.md`, whichever the output names, when the
   repository versions that file, and for each
   issue listed without a kind, `pacenotes set <N> --kind bug` (or another) then
   `pacenotes adopt <N> --lang LANG --apply`.

**An organization**: when the repository belongs to one, offer to set it up whole: its
labels once where it shares them, else in each repository, and its templates by a pull
request on the repository it shares them from, else on each repository. Run
`pacenotes setup --org` and show its plan as it is; ask which repositories to take
(all, `--only NAME…` or `--except NAME…`) and whether to apply, then apply and show the
output. Say what is left: merging the templates' pull requests, the default labels to
enter on the page the plan gives, if it gives one, the labels a repository keeps of its
own, the rights missing, and the command to run again for the repositories that failed.
