---
name: issue-setup
description: "Set pacenotes up in this repository: its labels on GitHub, its issue templates in the language chosen, and the open issues rewritten on them. 'set up pacenotes', 'install the issue templates', 'migrate our issues'."
argument-hint: "[language code, e.g. en or fr]"
---

# Set pacenotes up

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).

The setup is one script; this skill only runs it, from the repository's checkout:

```
pacenotes setup --lang LANG                          # shows the plan, changes nothing
pacenotes setup --lang LANG --apply [--adopt]        # does it
```

It creates and updates pacenotes' labels on GitHub, writes the missing issue templates
into `.github/ISSUE_TEMPLATE/` and commits them (`--no-commit` to leave them
uncommitted, `--force` to overwrite templates that differ), and with `--adopt`
rewrites every open issue on the template of its kind, its text kept quoted in the
context. Issues without a kind label are listed, not touched.

1. **Language**: `$ARGUMENTS` when given, else the repository's language when it is
   obvious from its issues and docs, else `en`. Codes: `en`, `fr`, `de`, `es`, `it`,
   `pt`, `nl`, `pl`, `ru`, `uk`, `tr`, `ja`, `zh`, `ko`.
2. Run the plan and show its output as it is.
3. Ask through `AskUserQuestion`, in the user's language: apply with the open issues
   adopted (when the plan lists some), apply without them (recommended when the open
   issues are many or carefully written), or cancel.
4. Run `--apply` with the choice, and show its output.
5. Tell the user the templates' commit is local: push it as the repository's flow
   says (straight, or through a pull request). For the issues listed without a kind
   label: `pacenotes set N --kind bug` (or another kind label), then
   `pacenotes adopt N --apply`.
