---
name: audit
description: "Audit this repository for what is fragile or wrong: architecture, reliability, maintainability, tests, dependencies, security, consistency, domain, UX; sort the findings with the user, open their issues. 'audit the project', 'tech debt review'."
argument-hint: "[an axis or a folder]"
allowed-tools: ["Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes next:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes search:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes config:*)"]
---

# Audit the project

The CLI is `uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).
<!-- assistant:codex -->
`<plugin>` is the folder that holds `codex-skills/`, two levels above this skill's own folder.
<!-- /assistant:codex -->
With no uv (`uv: command not found`), show the user how to install it
(https://docs.astral.sh/uv/getting-started/installation/), and stop.
uv failing on its folders or its downloads, as in <!-- assistant:claude -->Claude Code's<!-- /assistant:claude --><!-- assistant:codex -->Codex's<!-- /assistant:codex --> sandbox: show the user
https://github.com/Toilal/pacenotes/blob/main/plugin/README.md#<!-- assistant:claude -->in-claude-codes-sandbox<!-- /assistant:claude --><!-- assistant:codex -->in-codexs-sandbox<!-- /assistant:codex -->,
and stop.
Talk to the user in their language; ask them <!-- assistant:claude -->through `AskUserQuestion`<!-- /assistant:claude --><!-- assistant:codex -->with a numbered list of choices<!-- /assistant:codex -->, the recommended
option first.

Arguments: `$ARGUMENTS`: one axis, or a folder, to audit alone; by default, the whole
project on every axis. A word that names both an axis and a folder of the project, such
as `tests`: ask which one is meant.

The audit finds and the user decides: it changes nothing in the project, neither its code
nor its files. Nothing is written to the host before the user has chosen, and no
`autonomy` skips that choice.

1. **Frame**: read what the project is for and for whom (its `README.md`, docs and
   <!-- assistant:codex -->`AGENTS.md`, <!-- /assistant:codex -->`CLAUDE.md`), how it is laid out, and `pacenotes next --limit 50`, the backlog.
   Screens and a CLI (its output, messages and options) are an interface: a project with
   neither has no `ux` axis to audit.
2. **Read**: `pacenotes config audit` gives the model, the effort and how many findings
   to show before stopping (`null`: all of them).
   Launch, together, one general-purpose agent per axis to audit <!-- assistant:claude -->(`Agent` tool,
   never a fork)<!-- /assistant:claude --><!-- assistant:codex -->(a subagent each, else `codex exec` with its brief alone)<!-- /assistant:codex -->, every axis or only the one given, with that model and that effort,
   each unless it is `null`:
   - architecture: how the parts depend on each other, what one cannot change without
     another;
   - reliability: errors swallowed or unhandled, races, inputs not checked, what fails
     silently;
   - maintainability: duplication, code the rest bypasses, names and docs that mislead;
   - tests: behaviours nothing pins, tests that pass whatever the code does;
   - dependencies: unmaintained, unpinned or vulnerable ones, more than the need;
   - security: secrets, injections, permissions, what an outside input can reach;
   - consistency: one concept that behaves differently from one feature to another, a
     rule applied in one place and not in another, a path left incomplete (created but
     never deleted), docs that contradict the behaviour;
   - domain: states the model allows that make no sense, domain concepts duplicated or
     confused, names that drift from the domain's vocabulary;
   - ux: labels and messages that disagree, missing states (empty, loading, error),
     errors that do not say what to do, dead ends, accessibility.

   Each agent gets the frame, its axis, the folder when one is given, and this task: read
   the code, the docs and the templates, run nothing of the application, change nothing,
   and return every finding, minor ones included, each with what is fragile or wrong,
   where (file and line), what it costs or when it fails, the remedy in a sentence, and
   its criticality:
   - `critical`: data can be lost or damaged, a security hole, the main use can break;
   - `major`: a failure or a wrong result waiting for an ordinary use, a user misled
     into a wrong action, or a part that cannot change without breaking another;
   - `minor`: it costs time to whoever maintains or uses the project and breaks nothing.

   Nothing the code shows: no finding. What the project chose on purpose, as its docs
   say, is no finding either. A launch refused for its model: launch it again without
   one, on the session's, and say once that the audit runs on it.
3. **Sort**: merge what several axes found twice, and drop what the code does not show.
   `pacenotes search WORDS` on each: drop it if an issue covers it or turned it down, and
   say so.
4. **Group** the findings left, whatever their axis, so that each group makes one issue:
   those with one cause, one remedy, or the same part of the code to change for one
   purpose. An axis, a criticality or a file in common is not enough: a group is built
   and reviewed in one pull request. A finding close to no other is a group alone. A
   group is as critical as its most critical finding.
5. **Show** every group, minor ones included, numbered, the most critical first, one
   short block each: the issue it would make, its criticality, and each of its findings:
   what is fragile or wrong and where, what it costs, the remedy. Only when
   `pacenotes config audit.findings` prints a number, stop once that many findings are
   shown, never cutting a group, and count the others in one line. Say which you would
   open first, and why.
6. **Choose**: ask which groups to open: all those shown, or those the user names; the
   user keeps, drops, merges or splits them, drops one finding of a group, or asks for
   the groups a limit held back, shown the same way before any of them is opened.
7. **Open** one issue for each group kept, with the `pacenotes:new` skill and
   `autonomy`: every finding of the group, where it is, what it costs, its remedy.

Give the axes audited, and the `ux` axis left out when the project has no interface; the
issues opened and the findings set aside, each with its reason. Then offer the
`pacenotes:refine` skill on the first one.
