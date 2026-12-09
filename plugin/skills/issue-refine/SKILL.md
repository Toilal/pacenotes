---
name: issue-refine
description: "Refine a GitHub issue before building it: read the code it touches, settle what it leaves open, fill its sections and have the user validate it. 'refine #12', 'clarify this ticket', 'is #12 ready to build'."
argument-hint: "<issue number> [autonomy]"
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes section:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes check:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes set:*)"]
---

# Refine an issue

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).

An issue is the spec of its work: refining makes it one that can be built without
guessing. The CLI reads and writes the issue (its sections, its readiness boxes, its
labels); you settle what is open and write the content.

Arguments: `$ARGUMENTS` — the issue number, and `autonomy` when the user said to carry
on without stopping.

Talk to the user in their language; what goes to GitHub follows the repository's (the
language of its issues). The issue may be public: no personal data, credential or
internal name in what is posted.

## 1. Read

- `gh issue view <N> --comments`, the issues it links, the code it touches, the
  repository's `CLAUDE.md` (and those of the folders involved), `CONTRIBUTING.md`.
- `pacenotes section <N>` lists its sections and how far each is filled;
  `pacenotes section <N> ID` prints one. An issue that is on no template:
  `pacenotes adopt <N> --apply` puts it on the template of its kind first.

## 2. Settle what is open

- Settle each point the issue leaves open: a behaviour, a data or state migration, a
  compatibility question, the edge of the scope. For a bug, the refinement *is*
  finding the root cause.
- Write the sections it changes, each to a scratchpad file (the specification or
  technical description, the acceptance criteria `AC-1`… as "When … then …", the files
  and entry points, the scope left out, the open questions left), then write them all
  at once: `pacenotes section <N> --fill ID=FILE --fill ID=FILE`.
- Labels: `pacenotes set <N> --kind enhancement --priority P2 --size M` for what is
  wrong or missing.
- **Size** says what the change is, not how long it takes. Grade what the refined
  issue shows and take the largest:

  | Size | Scope (its files and entry points) | Uncertainty | Risk |
  |---|---|---|---|
  | `XS` | one spot | none | none |
  | `S` | one module or component | clear behaviour | local |
  | `M` | several modules of a layer, or two layers | a few points settled | moderate, tested |
  | `L` | several layers, or a public interface | several design decisions | a migration, a compatibility |
  | `XL` | too much for one reviewable PR | too many unknowns | propose splitting it |

## 3. Post it

Always, even when nothing changed the spec: one comment
(`gh issue comment <N> --body-file <file>`) headed with the repository's word for
*Refinement*: each point settled and why, the scope kept out, the planned approach
(for a bug, the root cause and the fix), the questions left to the user, numbered.

## 4. The issue card

In the conversation, in the user's language, one screen at most, so the user
understands the issue without opening GitHub: `#N — <title>`, its labels, the
comment's link; **Why** (for a bug, the symptom and its cause); **What changes**,
layer by layer where it applies; **What stays** and the scope left out;
**Acceptance**; **To decide**: each open decision, the finding behind it and the
recommended answer, numbered as the questions that follow ("nothing" when none).
Explain a domain word the first time; never a bare reference to the code.

## 5. Validate

- Through `AskUserQuestion`, never by ending the turn on a prose question: one question
  per decision that is the user's, each standing on its own, the recommended option
  first and labelled `(Recommended)`; with none, one question validates the refinement
  as posted.
- A correction updates the sections and the comment before going on.
- Tick the readiness boxes that hold: `pacenotes check <N> context acceptance …`
  (`--all` when they all do). It prints the boxes left.
- `pacenotes set <N> --status ready`: it refuses while a box is unticked. A decision
  left open keeps its box unticked and the issue at `--status refine`.

**Autonomy**: post the comment and show the card, but ask nothing unless a decision
genuinely blocks; take the recommended answers, record them in the comment, tick the
boxes and set the issue `ready`.
