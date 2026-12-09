---
name: issue-new
description: "Open a GitHub issue in this repository from a bug, an idea or the conversation, with pacenotes' labels and a spec body: 'open an issue for this', 'file this bug', 'make a ticket of it', 'note this for later'."
argument-hint: "[what the issue is about]"
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes labels)"]
---

# Open an issue

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).

The repository's issues are its database: an issue is the spec of a piece of work, its
labels say what it is and where it stands, its comments keep what was decided. This
skill writes one entry, well enough for someone who has not seen the conversation.

Arguments: `$ARGUMENTS` — what the issue is about; otherwise take it from the
conversation.

## 1. Language and privacy

- Talk to the user in their language. The issue follows the repository's history:
  read a few titles (`gh issue list --state all --limit 10`) and write in their
  language.
- The issue may be public: no personal data, credential, token, internal hostname or
  customer name in it. Say what was left out if it matters.

## 2. Not a duplicate

`gh issue list --state all --search "<a few key words>"`. An open issue that already
covers it: show it and ask whether to comment on it instead. A closed one: link it from
the new issue.

## 3. Labels

`pacenotes labels` compares the repository's labels with pacenotes' own (it changes
nothing). When labels are missing, ask the user before running
`pacenotes labels --apply`, which creates them on GitHub; without them, open the issue
with the labels that exist.

Give the issue:

- one **kind**: `bug`, `enhancement`, `robustness`, `tooling` or `documentation`;
- a **priority**: `P1` (now), `P2` (next) or `P3` (later), from what the user said or
  the impact; ask when it is not clear;
- a **size**: `size:S` (a few hours), `size:M` (about a day), `size:L` (several days:
  propose splitting it);
- its `area:*` labels, when the repository has them (`gh label list`);
- `status:refine`: a new issue is refined (`issue-refine`) before it is built.

## 4. Body

Short sections, in the repository's language:

- **Why**: the problem today, as the user or the developer meets it; for a bug, the
  steps, what happens and what was expected;
- **What changes**: the behaviour once done;
- **What stays**: what is kept as it is, and the scope left out;
- **Acceptance**: how to see it works, a checklist.

Write what is known and mark what is open as a question: refining settles it, not this
skill. Read the code only as far as needed to name things right.

## 5. Open it

Write the body to a scratchpad file, then
`gh issue create --title "<title>" --body-file <file> --label "<a>,<b>,…"`.
Give the user the link and a two-line summary, then offer to refine it now
(`issue-refine`) or to leave it for later.
