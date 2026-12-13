---
issue: 97
date: 2026-12-13
paths: ["plugin/src/pacenotes/inputs.py"]
---
# A command reads a file it is given in the checkout, the system's temporary folder or /tmp

**Why**: The skills write the files they give a command in Claude Code's scratchpad, under `/tmp` whatever the system's temporary folder is: on macOS, `tempfile.gettempdir()` is under `/var/folders`, and a scratchpad file would be refused. `/tmp` holds what the session wrote, while the files the refusal guards (`~/.ssh`, `~/.aws`, shell profiles) stay out.

**Ruled out**: - The system's temporary folder alone: the skills' scratchpad files refused on macOS. - Folders listed in the configuration: one a repository's own configuration could widen.
