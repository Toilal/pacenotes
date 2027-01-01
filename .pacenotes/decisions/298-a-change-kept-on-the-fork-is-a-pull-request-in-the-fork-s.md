---
issue: 298
date: 2027-01-01
paths: ["plugin/src/pacenotes/local.py", "plugin/src/pacenotes/numbers.py"]
---
# A change kept on the fork is a pull request in the fork's own repository

**Why**: A change held back, or a difference the fork keeps, needs a title, a diff, comments and a way to be taken out or published. The host already gives all of it to a pull request in the fork's own repository. The fork numbers them apart from upstream's, and `#3` or `fork#3` would be made a link to something else: `local-3` is a name no host reads.

**Ruled out**: - A list of branches in the configuration: no description, state or diff. - Only the fork's own branch: one heap, nothing to take out or publish alone. It stays, as a fallback.
