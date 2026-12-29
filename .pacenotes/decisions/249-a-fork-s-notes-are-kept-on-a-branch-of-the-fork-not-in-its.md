---
issue: 249
date: 2026-12-29
paths: ["plugin/src/pacenotes/notes.py", "plugin/src/pacenotes/upstream.py"]
---
# A fork's notes are kept on a branch of the fork, not in its own issues

**Why**: A contributor often may not label or edit upstream's issues, and a project without pacenotes should not be made to take its labels, templates and reviews. A branch of the fork needs only the right to push there, works alike on every host, keeps upstream's issue numbers and is read from any clone.

**Ruled out**: - The fork's own issues: other numbers, often turned off. - Files left out of git: lost with the machine. - Files on the code branches: they would reach upstream.
