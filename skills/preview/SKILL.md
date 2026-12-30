---
name: preview
description: "Try an issue by hand: start the application on its branch, open it where the change shows, list what to check, and record the criteria the person confirms. 'let me try #12', 'show me the change', 'preview #12'."
argument-hint: "<issue number>"
allowed-tools: ["Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes show:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes ac:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes main-checkout)"]
---

# Try an issue by hand

Put the person in front of what the branch changes, with what to look at, and record
what they see.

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
option first. What goes to git and to the host is in the repository's language, without
personal data, credentials or internal names.
An issue is written wholly in its own language (`language:` in what pacenotes prints;
`not said`: the one its text is in): title, sections, criteria, findings and notes; only
code, commands and names stay as they are.

Arguments: `$ARGUMENTS`: the issue number. The checks are the person's: `autonomy`
changes nothing here, and nothing is checked for them.
Run in the checkout on the issue's branch: its worktree, or this one.

1. **Read** `pacenotes show <N> --comments none`, `pacenotes ac <N>` and the branch's
   diff against the default branch.
2. **Start the application** in the background, on a free port, as several worktrees
   may run at once, so the conversation goes on. Keep what stops it, what this preview
   started and nothing else: its task, or its process group (its tree on Windows,
   `taskkill /T`), which takes a reloader or a watcher with it; a container of
   `docker run -d`, the id it prints; containers of compose, under a project of its
   own, `COMPOSE_PROJECT_NAME=<repository>-preview-<N>`, lowercased and anything but
   `a-z0-9_-` made `-`, in the environment of whatever starts them, a script or a skill
   of the project included: it prevails over the compose file's `name:`, so the
   person's own containers are never taken. A script that names its own project (`-p`,
   `--project-name`, `COMPOSE_PROJECT_NAME`) is not run: say so, the person decides.
   Once started, `docker compose ls` shows that project, else stop there and say so.
   `docker compose -p NAME down` stops it, whatever stop a skill of the project writes.
   Never what its port leads to: the browser connects there, and Docker's proxy listens
   there for containers. The first way that applies:
   - a skill of the project that starts it, in <!-- assistant:claude -->`.claude/skills/`<!-- /assistant:claude --><!-- assistant:codex -->`.agents/skills/` at the root of the repository<!-- /assistant:codex -->;
<!-- assistant:claude -->
   - the built-in `run` skill (`Skill` tool), when it is listed: it looks for such a
     skill of the project too, else starts the application by its kind (CLI, server,
     TUI, Electron, browser, library);
<!-- /assistant:claude -->
   - what the repository says: its `CLAUDE.md`, `AGENTS.md`, `README` and scripts
     (`package.json`, `Makefile`, `docker-compose`…).
   Started without a skill of the project, offer to keep how it starts (the command,
   the base URL, what it needs first, how it stops, a compose project under the
   variable above) as one, in the folder named above, and in the
   other of `.claude/skills/` and `.agents/skills/` too when the repository has it: the
   next start is then the same. It is the project's, not the issue's: written in the
   main checkout, the folder `pacenotes main-checkout` prints (refused, or an
   issue's worktree, this one or another, as in a bare clone with none on the default
   branch: say so, with what it says, write it nowhere, and go on), for the
   person to commit on the default branch; when the issue is built in that checkout, only
   once merged and back on that branch: written before, it would hold the way back. Never
   against real data or services: what needs them is said, and the person decides.
3. **Land on the change**: from the issue's `screens` section and the routes and files
   the diff touches, the exact entry point. A web application's page opens in the
   person's browser at its URL, with the system's opener (`xdg-open` on Linux, `open` on
   macOS, `start` on Windows), its URL also given as a link, since an opener run from a
   sandbox can succeed with no window showing; with no graphical session (on Linux,
   neither `DISPLAY` nor `WAYLAND_DISPLAY`), the link alone. A CLI: the command to paste. An
   API: the request ready to send.
4. **List what to check**, in the issue's language, one point a line, each saying what
   to do and what must show: first the pending criteria only an observation proves,
   then the states `screens` names (loading, empty, error) and the edge cases the diff
   shows. The data a state needs (fixtures, a seed) is offered, never written to a
   shared system.
5. **Record** what the person says of each point. One they confirm that is a criterion:
   `pacenotes ac <N> AC-1 --proof "checked by hand: what was seen"`, a sentence without
   a code span, so that the issue shows it as an observation. One that fails: say what
   was seen; the criterion stays pending, and fixing it is the branch's work, reviewed
   by the `pacenotes:review` skill.
6. **Stop** everything it started, by what it kept, once the person is done; its port
   no longer answers. Still answering: say what listens there and leave it to the
   person, never stopped by its port.

Report each point with what was seen, the criteria marked, and those left pending.
