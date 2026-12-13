---
issue: 98
date: 2026-12-14
paths: ["plugin/src/pacenotes/files.py"]
---
# A change request in files is recorded merged only once its base holds the merge and origin has it

**Why**: Git merging and pushing the base cannot be undone, so the record comes last: it never says merged what origin lacks, and a re-run needs no state of its own. It tells from git whether the base holds the merge, then pushes and records. `merge` stays the same for every host.

**Ruled out**: - Recording first, with a `merging` state to resume from: a field the other hosts lack, a record ahead of origin, one more state a hand edit can leave wrong.
