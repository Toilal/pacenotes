---
name: issue-audit
description: "Audit this repository for what is fragile: architecture, reliability, maintainability, tests, dependencies, security; sort the findings with the user and open their issues. 'audit the project', 'what is fragile here', 'tech debt review'."
argument-hint: "[an axis or a folder]"
allowed-tools: ["Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes next:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes search:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes config:*)"]
---

# Audit the project

The CLI is `uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).
With no uv (`uv: command not found`), show the user how to install it
(https://docs.astral.sh/uv/getting-started/installation/), and stop.
uv failing on its folders or its downloads, as in Claude Code's sandbox: show the user
https://github.com/Toilal/pacenotes/blob/main/plugin/README.md#in-claude-codes-sandbox,
and stop.
Talk to the user in their language; ask them through `AskUserQuestion`, the recommended
option first.

Arguments: `$ARGUMENTS`: one axis, or a folder, to audit alone; by default, the whole
project on every axis. A word that names both an axis and a folder of the project, such
as `tests`: ask which one is meant.

The audit finds and the user decides: it changes nothing in the project, neither its code
nor its files. Nothing is written to GitHub before the user has chosen, and no
`autonomy` skips that choice.

1. **Frame**: read what the project is for and for whom (its `README.md`, docs and
   `CLAUDE.md`), how it is laid out, and `pacenotes next --limit 50`, the backlog.
2. **Read**: `pacenotes config audit` gives the model, the effort and how many findings
   to show. Launch, together, one general-purpose agent per axis to audit (`Agent` tool,
   never a fork), every axis or only the one given, with that model, and that effort
   unless it is `null`:
   - architecture: how the parts depend on each other, what one cannot change without
     another;
   - reliability: errors swallowed or unhandled, races, inputs not checked, what fails
     silently;
   - maintainability: duplication, code the rest bypasses, names and docs that mislead;
   - tests: behaviours nothing pins, tests that pass whatever the code does;
   - dependencies: unmaintained, unpinned or vulnerable ones, more than the need;
   - security: secrets, injections, permissions, what an outside input can reach.

   Each agent gets the frame, its axis, the folder when one is given, and this task: read
   the code, change nothing, and return each finding with what is fragile, where (file
   and line), what it costs or when it fails, the remedy in a sentence, and its
   criticality:
   - `critical`: data can be lost or damaged, a security hole, the main use can break;
   - `major`: a failure or a wrong result waiting for an ordinary use, or a part that
     cannot change without breaking another;
   - `minor`: it costs time to whoever maintains the project and breaks nothing.

   Nothing the code shows: no finding. What the project chose on purpose, as its docs
   say, is no finding either. A launch refused for its model: launch it again without
   one, on the session's, and say once that the audit runs on it.
3. **Sort**: merge what several axes found twice, and drop what the code does not show.
   `pacenotes search WORDS` on each: drop it if an issue covers it or turned it down, and
   say so.
4. **Show** at most as many as `pacenotes config audit.findings` prints, the most
   critical first, one short block each: what is fragile and where, what it costs, the
   remedy, its criticality. Count the others in one line. Say which you would open
   first, and why.
5. **Choose**: ask which to open; the user keeps, drops or merges them, or asks for the
   others.
6. **Open** each one kept with the `issue-new` skill and `autonomy`: the finding, where
   it is, what it costs, the remedy. Findings with one remedy go into one issue.

Give the issues opened and the findings set aside, each with its reason, then offer the
`issue-refine` skill on the first one.
