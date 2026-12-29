---
issue: 260
date: 2026-12-30
paths: ["plugin/src/pacenotes/config.py", "plugin/src/pacenotes/notes.py", "plugin/src/pacenotes/commands/fork.py"]
---
# A fork's configuration is on the branch of its notes, changed by a command of its own

**Why**: The project never asked for a pacenotes file. On the branch of the fork's own commits, one reaches the integration branch. The branch of the notes shares no history with the code and is read from any clone.

**Ruled out**: - A file kept out of git by `info/exclude`: lost with the machine. - `pacenotes config set`: the skills pre-approve `config`, while these keys turn gates off and say whose pull requests are gathered.
