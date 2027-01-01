---
issue: 301
date: 2027-01-02
paths: ["plugin/src/pacenotes/notes.py", "plugin/src/pacenotes/numbers.py", "plugin/src/pacenotes/upstream.py"]
---
# An issue only the fork has is written local#3, and closed once its pull request is ready

**Why**: A lasting difference has no upstream issue, so it needs one whose number cannot be taken for upstream's, kept where the fork's notes are. `local#3` keeps the `#` of an issue beside the pull request `local-3`. Nothing merges its local pull request, so the issue is closed once that one passes the gates: left open, it would stay among the work under way for as long as the fork differs.

**Ruled out**: - `fork-3`: unlike an issue's number. - Closing it by hand, or at its publication only. - Always opening an issue upstream at the publication: many projects want none.
