---
name: update
description: "Bring the branch of an issue or a pull request up to date: rebase or merge as the history does, resolve the conflicts, review what they changed, push, checks green. 'update #12', 'rebase the branch', 'update PR #12'."
argument-hint: "<issue number | --pr number> [autonomy]"
allowed-tools: ["Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes checks:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes base)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes branch:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes config:*)"]
---

# Bring an issue's branch up to date

The CLI is `uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).
<!-- assistant:codex -->
`<plugin>` is the folder that holds `codex-skills/`, two levels above this skill's own folder.
<!-- /assistant:codex -->
With no uv (`uv: command not found`), show the user how to install it
(https://docs.astral.sh/uv/getting-started/installation/), and stop.
uv failing on its folders or its downloads, as in <!-- assistant:claude -->Claude Code's<!-- /assistant:claude --><!-- assistant:codex -->Codex's<!-- /assistant:codex --> sandbox: show the user
https://github.com/Toilal/pacenotes/blob/main/plugin/README.md#<!-- assistant:claude -->in-claude-codes-sandbox<!-- /assistant:claude --><!-- assistant:codex -->in-codexs-sandbox<!-- /assistant:codex -->,
and stop.
Talk to the user in their language; ask them <!-- assistant:claude -->through `AskUserQuestion`<!-- /assistant:claude --><!-- assistant:codex -->with a numbered list of choices<!-- /assistant:codex -->, the recommended
option first. What goes to git and to the host is in the repository's language, without
personal data, credentials or internal names.

Arguments: `$ARGUMENTS`: the issue number, or `--pr N`, the number of a pull request of
the user's, then `autonomy` to take the recommended answers and ask only about a decision
that blocks.
`pacenotes config autonomy` printing `true` counts as `autonomy` given.
Run in the checkout on the issue's branch: its worktree, or this one.

**Given `--pr N`**, `pacenotes branch N --pr` comes first. It names the branch of the pull
request, `NAME`, where it is checked out and what its work goes by; it refuses one that is
not the user's to push: stop there, and say why. Two things it may say are settled before
anything is changed, whatever its work goes by. A pull request left as it is there has
nothing changed nor pushed, and the report names it and says why.

- **Commits here that origin lacks**: the push would publish them. Show them, and ask
  whether they go with the update, the recommended answer being to leave the pull request
  as it is; under `autonomy`, or with nobody to answer, leave it. Diverged from origin's:
  leave it, without asking.
- **Built on others**: they are updated first, or it would keep old copies of their
  commits. Ask for all of them at once, since each is pushed, unless the user has
  answered for them already; under `autonomy`, take them all. Then run this skill on the
  last one named, with `--pr`, its number and `autonomy` when given, which goes through the others the same way.
  Once it is pushed with its checks green, go on with this one: step 1 brings in that
  one's branch, and moves only the commits of its own. One of them refused or left as it
  is: leave this one too. Leave it also when it cannot follow them. When nothing tells which
  is built on the other, ask, and leave it under `autonomy` or with nobody to answer:
  built on that one, it follows it as said there; else go on without that one.

Then:

- **By the issue it closes**: go on with that issue's number as `<N>`, in the checkout on
  its branch; checked out nowhere, step 2 of `pacenotes:implement`, alone, puts it back
  first. The rest of this list is for the others, but its last item.
- **By `--pr`**: go on its branch: in its worktree <!-- assistant:claude -->under `.claude/worktrees/` (`EnterWorktree` with its
  path), else `EnterWorktree` under its name, or `pr-N` when it refuses that name, `git
  switch NAME`, or `git switch --no-track -c NAME origin/NAME` when it is not here yet, and
  `git branch -D` on the `worktree-` one it was made with<!-- /assistant:claude --><!-- assistant:codex -->under `.claude/worktrees/`, else `git worktree add .claude/worktrees/NAME NAME`, or `git
  worktree add --no-track -b NAME .claude/worktrees/NAME origin/NAME` when it is not here
  yet<!-- /assistant:codex -->; then `git merge --ff-only origin/NAME`. Refused, as the two
  have diverged, or checked out anywhere else: stop, and say so instead of reusing it.
  `START` is the commit it is at then, before step 1.
- `pacenotes pr N --pr` pushes it, `pacenotes checks N --pr --watch` waits
  for its checks, and the native review that `pacenotes branch N --pr` gives, run as it
  says, or none when it is turned off, takes the place of the `pacenotes:review` skill. Its findings are fixed, or shown
  to the user; a flaky test is named in the report. Nothing is written on the pull request but its commits: neither its title,
  its description nor a comment.
- Its push refused because the branch moved, or because git keeps no reflog of it: never
  force it another way. Drop what this run made, and nothing else: `git -c
  core.logAllRefUpdates=true reset --keep START`, even when the refusal names another
  commit. Then start again from `pacenotes branch N --pr`, and read the commits that came.
- One that cannot be settled: `git rebase --abort` or `git merge --abort`, push nothing,
  and say so.
- **At the end**, updated or not and whatever its work goes by, leave the worktree entered
  here, before the report: <!-- assistant:claude -->`ExitWorktree` with `keep`, or `remove` for one made here for
  the pull request alone, once its checks are green (`discard_changes: true` only when all it holds is
  pushed)<!-- /assistant:claude --><!-- assistant:codex -->go back to the folder the run started in, and `git worktree remove` one made
  here for the pull request alone, once its checks are green<!-- /assistant:codex -->; its branch stays.

1. **Bring in the default branch** as the repository's history does: rebase onto it, or
   merge it; the one `pacenotes base` fetches and names, origin's, upstream's for a
   fork, or the local one with no remote. A pull request that targets another branch brings in that one, the base
   the merge counts against and names when it refuses, at the commit `pacenotes branch N
   --pr` gives when it was run. One built on another, updated before it, brings in that
   one's branch, `BELOW`, instead: `git rebase --onto BELOW AFTER`, `AFTER` the commit its
   own come after, both as `pacenotes branch N --pr` gave them, or, when that one was
   brought up to date by a merge, `git merge BELOW`. A conflict is resolved by what
   each side meant, read from its commits and its issue; one that only the user can
   settle is asked, even under `autonomy`.
2. **Review**: code a conflict changed goes through the `pacenotes:review` skill, a pass
   on the whole branch, before anything else.
3. **Push**: `pacenotes pr <N>`.
4. **Checks**: `pacenotes checks <N> --watch`, in the background, until all are green.
   What the CI does not run, run here. A failing test that passes when run again is
   flaky: name it in the PR. Any other failure is fixed, and its fix goes through the
   `pacenotes:review` skill.

Report what came in from the default branch, the conflicts and how each was resolved,
and the checks.
