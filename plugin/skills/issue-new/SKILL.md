---
name: issue-new
description: "Open a GitHub issue in this repository from a bug, an idea or the conversation, on its template and with pacenotes' labels: 'open an issue for this', 'file this bug', 'make a ticket of it', 'note this for later'."
argument-hint: "[what the issue is about]"
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes labels)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes template:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes search:*)"]
---

# Open an issue

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).

The CLI builds the issue: its template, its labels, its creation. You decide what the
issue is and write the content of its sections, nothing else.

Arguments: `$ARGUMENTS` — what the issue is about; otherwise take it from the
conversation.

Talk to the user in their language; the issue is written in the repository's (the
language of its issues). The issue may be public: no personal data, credential, token,
internal hostname or customer name in it.

1. **Set up?** `pacenotes labels`: when it lists labels to create, the repository is
   not set up: offer the `issue-setup` skill first.
2. **Not a duplicate**: `pacenotes search WORDS` (open and closed issues, one line
   each). An open issue covering it: show it and ask whether to comment on it
   instead.
3. **Decide**: the kind, which is the template and its `type:*` label (`feature` a
   new behaviour, `bug` a defect, `tech` a migration, dependencies, infrastructure,
   refactoring), the priority (`P1` now, `P2`
   next, `P3` later; ask when unclear), the size (what the change is, not how long it
   takes: the largest of its scope, uncertainty and risk, as `issue-refine` grades
   them; `XL` means propose splitting it), the repository's `area:*` labels that apply (`gh label list`), the title.
4. **Read the sections**: `pacenotes template KIND --lang LANG` prints the template,
   each section after its `<!-- pacenotes:section ID -->` anchor with a hint in a
   comment. `LANG` is the repository's language code (`en` by default); the
   repository's own template, when it has one, wins whatever `LANG`.
5. **Write** each section you have content for into its own scratchpad file: what is
   known, nothing invented. The `acceptance` file holds one criterion a line, a single
   checkable statement "When …, then …" (in the repository's language), nothing
   else: the CLI numbers them `AC-1`, `AC-2`… and writes them in its format. What is
   open goes to the `questions` section. Leave out the
   sections nothing is known about yet, and `readiness`: refining fills them.
6. **Open it**:

```
pacenotes new KIND --title TITLE --lang LANG --priority P2 --size M --label LABEL --fill ID=FILE --fill ID=FILE
```

It prints the issue's number and link. Give them with a two-line summary, then offer
to refine it now (`issue-refine`) or leave it for later.
