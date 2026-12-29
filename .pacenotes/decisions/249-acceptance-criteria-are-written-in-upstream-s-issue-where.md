---
issue: 249
date: 2026-12-29
paths: ["plugin/src/pacenotes/criteria_there.py", "plugin/src/pacenotes/upstream.py"]
---
# Acceptance criteria are written in upstream's issue where the user may edit it

**Why**: Upstream's maintainers then see what the change is held to, in their own issue and on their own template. The two anchors are invisible to them and let pacenotes read its criteria back without changing the rest of the text.

**Ruled out**: - Always in the fork's note: the maintainers would not see them. - In both places: two copies to keep in step. - pacenotes' own template or sections in the issue: imposed on a project that did not choose them.
