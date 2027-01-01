---
issue: 300
date: 2027-01-01
paths: ["plugin/src/pacenotes/upstream.py", "plugin/src/pacenotes/local.py"]
---
# An issue kept on the fork is marked in its note before anything is written

**Why**: More than its pull request would show a change upstream: a label set when the work starts, the criteria, their proofs, the review. The first comes before any pull request exists. A mark in the issue's note holds them all back, and every command reads it, in any session. Criteria then stay in the note even where the user may edit upstream's issue, unlike #249.

**Ruled out**: - The branch's local pull request tells it: too late for what is written before. - An option on each command: forgotten once, it shows the change.
