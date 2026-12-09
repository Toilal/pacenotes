---
name: issue-refine
description: "Refine a GitHub issue before building it: read the code it touches, settle what it leaves open, fill its sections and have the user validate it. 'refine #12', 'clarify this ticket', 'is #12 ready to build'."
argument-hint: "<issue number> [autonomy]"
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes show:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes section:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes check:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes set:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes refinement:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes ac:*)"]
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

- `pacenotes show <N>`: the issue in one read, its labels decoded, its sections
  without their hints (the empty ones named), its readiness boxes, its comments. An
  issue it says is on no template: `pacenotes adopt <N> --apply` first.
- The issues it links (`pacenotes show OTHER --comments none`), the code it touches, the
  repository's `CLAUDE.md` (and those of the folders involved), `CONTRIBUTING.md`.

## 2. Settle what is open

- Settle each point the issue leaves open: a behaviour, a data or state migration, a
  compatibility question, the edge of the scope. For a bug, the refinement *is*
  finding the root cause.
- Write the sections it changes, each to a scratchpad file (the specification or
  technical description, the files and entry points, the scope left out, the open
  questions left), then write them all at once:
  `pacenotes section <N> --fill ID=FILE --fill ID=FILE`.
- **Acceptance criteria**: the `acceptance` file holds one criterion a line, each a
  single statement checkable by a test, a command or an observation, "When …, then
  …"; one that only a deployment can check says where, when and what is measured.
  The CLI numbers them and writes them in its format; a criterion rewritten with the
  same words keeps its id and status. `pacenotes ac <N>` lists them; lines written
  by hand on GitHub are reported out of format: `pacenotes ac <N> --format`.
- Labels: `pacenotes set <N> --kind feature --priority P2 --size M` for what is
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

Always, even when nothing changed the spec: the refinement comment, written to a
scratchpad file headed with the repository's word for *Refinement*: each point settled
and why, the scope kept out, the planned approach (for a bug, the root cause and the
fix), the questions left to the user, numbered. `pacenotes refinement <N> FILE` posts
it, or updates the one you posted before: one refinement comment per issue.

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
- A correction updates the sections (`section --fill`) and the comment
  (`pacenotes refinement <N> FILE` again) before going on.
- Tick the readiness boxes that hold and set the issue ready in one call:
  `pacenotes check <N> --all --ready` (or the boxes by name:
  `pacenotes check <N> context acceptance`). `--ready` is refused while a box is
  unticked: a decision left open keeps its box unticked and the issue at
  `status:refine` (`pacenotes set <N> --status refine`).

**Autonomy**: post the comment and show the card, but ask nothing unless a decision
genuinely blocks; take the recommended answers, record them in the comment, tick the
boxes and set the issue `ready`.
