---
issue: 287
date: 2026-12-30
paths: ["plugin/src/pacenotes/git.py", "plugin/src/pacenotes/integration.py"]
---
# A push to an address of its own is judged on what the clone last knew there

**Why**: Reading the address a push goes to took a remote made for one command, with options git gained in 2.31, and brought a defect at each fix. The commit this clone last knew there, which each push updates, tells enough: the push is leased to it, and git refuses when the branch moved.

**Ruled out**: Reading the branch at the push address: it depends on the version of git, the proxy and the credentials. Reading it at the fetch address: it may be a mirror that lags behind.
