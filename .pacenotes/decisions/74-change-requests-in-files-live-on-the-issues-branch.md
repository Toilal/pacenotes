---
issue: 74
date: 2026-12-13
paths: ["plugin/src/pacenotes/files.py"]
---
# Change requests in files live on the issues' branch

**Why**: Committed on the reviewed branch, a review would move its head at each pass, so the next pass would see code it never read, and every branch would conflict on it at merges, as #73's decision says of issues. On the issues' branch, the adapter implements the port's change requests: `pr`, `review` and `merge` stay the same for every host, a description included.

**Ruled out**: - Reviews in `.pacenotes/reviews/` committed on the code's branch, and no description.
