---
name: issue-new
description: "Open a GitHub issue in this repository from a bug, an idea or the conversation, on its template and with pacenotes' labels: 'open an issue for this', 'file this bug', 'make a ticket of it', 'note this for later'."
argument-hint: "[what the issue is about] [autonomy]"
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes labels)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes template:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes search:*)"]
---

# Open an issue

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).
Talk to the user in their language; ask them through `AskUserQuestion`, the recommended
option first. What goes to git and GitHub is in the repository's language, without
personal data, credentials or internal names.

Arguments: `$ARGUMENTS`: what the issue is about (by default, what the conversation is
about), then `autonomy` to take the recommended answers and ask only about a decision
that blocks.

1. `pacenotes labels`: the labels and what each means. Any to create (`+`): the
   repository is not set up, offer the `issue-setup` skill first.
2. `pacenotes search WORDS`: an open issue that already covers it is shown to the user;
   offer to comment on it instead.
3. Decide, from what the labels mean: the kind, the priority, the size (the largest of
   the change's scope, uncertainty and risk; `XL`: offer to split it), the repository's
   own labels that apply, and the title.
4. `pacenotes template KIND --lang LANG`: the sections, with what each one holds.
   `LANG` is the code of the repository's language.
5. Write what is known, and nothing invented, one scratchpad file a section; leave out
   `readiness` and the sections with nothing to say. `acceptance` holds one criterion a
   line, "When …, then …", checkable, and nothing else. What is open goes to
   `questions`, or to `context` in a bug.
6. Open it:

```
pacenotes new KIND --title TITLE --lang LANG --priority P2 --size M --label LABEL --fill ID=FILE --fill ID=FILE
```

7. **Show the issue card**, one screen at most, enough to understand the issue without
   opening GitHub: `#N — title`, its labels and its link, then **Why**, **What
   changes**, **What stays**, **Acceptance** and **To decide** (each decision, the
   finding behind it, the recommended answer). Explain a domain word the first time; no
   bare reference to the code.

Then offer the `issue-refine` skill.
