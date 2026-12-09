---
name: issue-refine
description: "Refine a GitHub issue before building it: read the code it touches, settle what it leaves open, post the result on the issue and have the user validate it. 'refine #12', 'clarify this ticket', 'is #12 ready to build'."
argument-hint: "<issue number> [autonomy]"
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes status:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes section:*)"]
---

# Refine an issue

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).

An issue is the spec of its work: refining makes it one that can be built without
guessing. What the refinement settles is posted on the issue, so the next session, or
the next person, finds it there.

Arguments: `$ARGUMENTS` — the issue number, and `autonomy` when the user said to carry
on without stopping.

Talk to the user in their language; what goes to GitHub follows the repository's
history (the language of its issues and their comments). The issue may be public:
no personal data, credential or internal name in what is posted.

## 1. Read

- `gh issue view <N> --comments`, the issues it links, and the code it touches.
- `pacenotes section <N>` lists the issue's template sections and how far each is
  filled (`filled`, `empty`, or the readiness boxes ticked); an issue without anchors,
  written by hand, is edited whole.
- Read the repository's `CLAUDE.md` (and the `CLAUDE.md` of the folders involved),
  `CONTRIBUTING.md` when there is one: the rules the work will follow.

## 2. Settle what is open

- Settle each point the issue leaves open: a behaviour, a data or state migration, a
  compatibility question, the edge of the scope.
- For a bug, the refinement *is* finding the root cause, not a way around its symptom.
- Write each answer into the issue's sections: the specification or technical
  description, the acceptance criteria (`AC-1`, `AC-2`… as "When … then …"), the files
  and entry points, the scope left out; a question settled leaves the open questions.
  `pacenotes section <N> ID` prints a section, `pacenotes section <N> ID --set FILE`
  replaces its content and nothing else. Check its labels too: kind, priority, size
  (`size:L`: propose splitting it).

## 3. Post it

Always, even when nothing changed the spec: one comment
(`gh issue comment <N> --body-file <file>`) headed with the repository's word for
*Refinement*, listing each point settled and why, the scope kept out, and the planned
approach (for a bug, the root cause and the fix). Questions left to the user are listed
at its end, numbered.

## 4. The issue card

In the conversation, in the user's language, compact Markdown, one screen at most, so
the user understands the issue and what will be built without opening GitHub:

- `#N — <title>`, its labels, the comment's link;
- **Why**: the problem today, in plain words (for a bug, the symptom and its cause);
- **What changes**: the behaviour once shipped, then layer by layer where it applies
  (data and its migration, API, screens, CLI, docs), a line each;
- **What stays**: what is kept as it is, and the scope left out;
- **Acceptance**: how the user will see it works;
- **To decide**: each open decision in a line, the finding behind it and the
  recommended answer, numbered as the questions that follow; "nothing" when none.

Explain a domain word the first time; never a bare reference to the code.

## 5. Validate

- Through `AskUserQuestion`, never by ending the turn on a prose question: one question
  per decision that is the user's, each standing on its own (name what is asked and the
  finding behind it), the recommended option first and labelled `(Recommended)`. With
  no open decision, one question validates the refinement as posted (validate /
  correct).
- A correction updates the comment (and the body if the spec moves) before going on;
  record each answer in the comment.
- Then tick the readiness boxes that hold (`pacenotes section <N> readiness --set
  FILE`) and, once they all do, `pacenotes status <N> ready`. A decision left open
  keeps its box unticked and the issue at `pacenotes status <N> refine`.

**Autonomy**: post the comment and show the card, but ask nothing unless a decision
genuinely blocks (a scope the issue contradicts, a choice only the user can make); take
the recommended answers, record them in the comment, and mark the issue `ready`.
