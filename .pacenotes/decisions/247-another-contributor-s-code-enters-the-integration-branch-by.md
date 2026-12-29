---
issue: 247
date: 2026-12-29
paths: ["plugin/src/pacenotes/integration.py", "plugin/src/pacenotes/commands/integrate.py"]
---
# Another contributor's code enters the integration branch by its commit

**Why**: What enters the integration branch runs on the user's machine. A number names a moving target: its author can push anything after it was read. The commit is what was read, so it is what is accepted, and new ones wait, even when a skill runs without asking. One of the user's own pull requests may hold someone else's commits too, whichever pull request they came from: it goes in only when the user wrote or accepted each of them, and is left out otherwise.

**Ruled out**: Including a pull request by its number alone, or following its new commits once it was accepted. Guessing from the open pull requests which of the user's holds commits not accepted: a commit rebased, amended or dropped since is no longer recognised, and its code gets in.
