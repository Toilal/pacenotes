---
name: issue-refine
description: "Refine a GitHub issue before building it: read the code it touches, settle what it leaves open, fill its sections and have the user validate it. 'refine #12', 'clarify this ticket', 'is #12 ready to build'."
argument-hint: "<issue number> [autonomy]"
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes show:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes labels)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes section:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes check:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes set:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes refinement:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes ac:*)"]
---

# Refine an issue

Make the issue a spec that can be built without guessing.

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).
Talk to the user in their language; ask them through `AskUserQuestion`, the recommended
option first. What goes to git and GitHub is in the repository's language, without
personal data, credentials or internal names.

Arguments: `$ARGUMENTS`: the issue number, then `autonomy` to take the recommended
answers and ask only about a decision that blocks.

1. **Read** `pacenotes show <N>`, the issues it links
   (`pacenotes show OTHER --comments none`), the code it touches, the repository's
   `CLAUDE.md` files and `CONTRIBUTING.md`. An issue on no template:
   `pacenotes adopt <N> --apply` first.
2. **Settle** each point it leaves open: a behaviour, a migration, a compatibility, the
   edge of the scope. For a bug, find the root cause.
3. **Write** the sections this changes, one scratchpad file each, all in one call:
   `pacenotes section <N> --fill ID=FILE --fill ID=FILE`.
   - `acceptance` holds one criterion a line, "When …, then …", checkable by a test, a
     command or an observation, and nothing else; one only a deployment can check says
     where, when and what is measured. Lines `show` reports out of format:
     `pacenotes ac <N> --format`.
   - Labels wrong or missing: `pacenotes set <N> --kind feature --priority P2 --size M`,
     from what `pacenotes labels` says each means. The size is the largest of the
     change's scope, uncertainty and risk; `XL`: offer to split it.
4. **Post** the refinement, even when the spec did not change:
   `pacenotes refinement <N> FILE` keeps it in one comment. Under the repository's word
   for *Refinement*: each point settled and why, the scope left out, the approach (for a
   bug, the root cause and the fix), the decisions left, numbered.
5. **Show the issue card**, one screen at most, enough to understand the issue without
   opening GitHub: `#N — title`, its labels, the comment's link, then **Why**, **What
   changes**, **What stays**, **Acceptance** and **To decide** (each decision, the
   finding behind it, the recommended answer). Explain a domain word the first time; no
   bare reference to the code.
6. **Validate**: one question per decision, each standing on its own; with none, one
   question on the refinement as a whole. The answers (the recommended ones taken under
   `autonomy`) go into the sections and the comment.
   - Nothing left open: `pacenotes check <N> --all --ready`.
   - Otherwise tick only the boxes that hold (`pacenotes check <N> context acceptance`),
     and the issue stays `status:refine`.

Once ready, offer the `issue-ship` skill.
