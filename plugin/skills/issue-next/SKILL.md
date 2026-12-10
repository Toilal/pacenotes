---
name: issue-next
description: "Pick the next GitHub issue to work on from the labels: refined first, then by priority, bugs first, smaller first. 'what should I work on', 'next ticket', 'what is left to do', 'show the backlog'."
argument-hint: "[how many to list]"
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes next:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes labels)"]
---

# The next issue

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).

```
pacenotes next [--limit N] [--json] [--repo OWNER/NAME]
```

Lists the open issues to take, best first: `status:ready` before `status:refine` (or no
status), then by priority (`P1`, `P2`, `P3`, none), bugs first, the smaller first
(`size:XS`, `S`, `M`, `L`, `XL`, none), the oldest first. Issues `status:doing` and
`status:blocked` are listed apart, after them. `--json` gives the same as
`{"next": [...], "doing": [...], "blocked": [...]}`.

Arguments: `$ARGUMENTS` — how many to list (default 5).

## Present them

Talk to the user in their language. For the first few, one line each: number, title,
and why it ranks there (its status, priority, kind, size). Then say what is being built
(`doing`: work to finish before starting more?) and what is blocked.

When nothing has pacenotes' labels (`pacenotes labels` says which are missing), the
repository is not set up: offer the `issue-setup` skill, which creates the labels,
installs the templates and labels the open issues.

## Pick one

Ask through `AskUserQuestion` which to take, the first ranked one recommended, each
option naming its issue and why. Then:

- `ready`: ship it with the `issue-ship` skill;
- `refine` or no status: refine it with `issue-refine` first, then ship it; or run
  `issue-autopilot`, which does both without stopping;
- a `doing` one to resume: `issue-ship`, which picks up the work in hand.

A question about the backlog alone ("what is left?") is answered from the list,
without asking to pick one.
