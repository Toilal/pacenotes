---
issue: 102
date: 2026-12-14
paths: ["plugin/src/pacenotes/commands/merge.py"]
---
# A pull request closing several issues is merged once, on the gates of each

**Why**: A pull request is merged once, so its gate must hold then for every issue it closes: `merge N`, given any of them, checks each open one the host says it closes.

**Ruled out**: - `merge` once per issue: the first run merges on its own gates. - The description's `Closes #` lines rather than the host's: the host decides what the merge closes.
