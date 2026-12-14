---
issue: 119
date: 2026-12-14
paths: ["skills/preview/SKILL.md"]
---
# How the application starts is kept as a skill of the project

**Why**: How a project's application starts is kept as a skill of the project (`.claude/skills/`, `.agents/skills/`): both assistants read their project's skills, and Claude Code's built-in `run` skill looks for one first, so one description serves the preview, `run` and the person alike.

**Ruled out**: - A configuration key of pacenotes (a start command, a base URL): read by pacenotes alone, a second place to keep in step with the project's own. - A pacenotes command that starts the application or opens the page: the system's opener (`xdg-open`, `open`, `start`) already does it, and starting an application is the project's own knowledge.
