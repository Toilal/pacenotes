---
issue: 261
date: 2026-12-30
paths: ["plugin/src/pacenotes/store.py", "plugin/src/pacenotes/files.py", "plugin/src/pacenotes/notes.py"]
---
# The issues in files and a fork's notes are on one branch, which says what it holds

**Why**: The two are never used together, as `host: files` turns contribution mode off, and share their code. A file at the root of the branch, written with its first commit, says which one it holds: a fork that copied the branch of a project whose issues are in files is refused rather than mixed up, and a branch the user made is left alone.

**Ruled out**: - A branch and a folder for each: two names for one thing. - Telling them apart by their content: a guess, wrong on an empty branch.
