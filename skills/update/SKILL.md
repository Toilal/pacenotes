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

**Given `--pr N`**, `pacenotes branch N --pr` comes first. It names the branch of the
pull request, `NAME`, where it is checked out, the commit origin's is at, `COMMIT`
below, its base and what its work goes by. It refuses one that is not the user's to
push, or that is tied to another open one of theirs: stop there, under `autonomy` too.
Origin's said not to be known here: run the command given to read it, then this one again.
Commits here that origin lacks, or some of origin's dropped here, are settled before
anything is changed, whatever its work goes by: the push would publish the first and take
off the others. Show them, and ask whether the first go with the update, and whether the
others leave the pull request or are taken back (`git reset --keep COMMIT`, once on the
branch), the recommended answer being to leave the pull request as it is; under
`autonomy`, or with nobody to answer, leave it. Diverged from origin's, commits removed
from it there, some dropped here beside others to take in, or no such branch there: leave
it, without asking. A pull request left as
it is has nothing changed nor pushed, and the report names it and says why, with the
command given to go on without the commits removed, for the user to run.

Then:

- **By the issue it closes**: go on with that issue's number as `<N>`, in the checkout on
  its branch; checked out nowhere, step 2 of `pacenotes:implement`, alone, puts it back
  first. The rest of this list is for the others, but its last item.
- **By `--pr`**: go on its branch: in the checkout the run started in when it is on it
  already, with no worktree made, and only when `git status --porcelain` prints nothing:
  with changes pending, stop and say so. Else in its worktree <!-- assistant:claude -->under `.claude/worktrees/` (`EnterWorktree` with its
  path), else `EnterWorktree` under its name, or `pr-N` when it refuses that name, `git
  switch NAME`, or `git switch --no-track -c NAME COMMIT` when it is not here yet, and
  `git branch -D` on the `worktree-` one it was made with<!-- /assistant:claude --><!-- assistant:codex -->under `.claude/worktrees/`, else `git worktree add .claude/worktrees/NAME NAME`, or `git
  worktree add --no-track -b NAME .claude/worktrees/NAME COMMIT` when it is not here
  yet<!-- /assistant:codex -->; then `git merge --ff-only COMMIT` when origin's was said to
  have commits to take in. Refused, as the two have diverged, or checked out anywhere
  else: stop, and say so instead of reusing it.
  Held by a worktree that is gone: stop, and give the user the command that frees it.
  `START` is the commit it is at then, before step 1.
- `pacenotes pr N --pr` pushes it, `pacenotes checks N --pr --watch` waits
  for its checks, and the native review that `pacenotes branch N --pr` gives, run as it
  says, or none when it is turned off, takes the place of the `pacenotes:review` skill. Its findings are fixed, or shown
  to the user; a flaky test is named in the report. Nothing is written on the pull request but its commits: neither its title,
  its description nor a comment.
- Its push refused because the branch moved, or because git keeps no reflog of it: never
  force it another way. Drop what this run made, and nothing else: `git -c
  core.logAllRefUpdates=true reset --keep START`, even when the refusal names another
  commit. Run what the refusal gives to read origin's branch, if it does, then start
  again from `pacenotes branch N --pr`, and read the commits that came.
- One that cannot be settled: `git rebase --abort` or `git merge --abort`, push nothing,
  and say so.
- **At the end**, updated or not and whatever its work goes by, leave the worktree entered
  here, before the report: <!-- assistant:claude -->`ExitWorktree` with `keep`, or `remove` for one made here for
  the pull request alone, once its checks are green (`discard_changes: true` only when all it holds is
  pushed)<!-- /assistant:claude --><!-- assistant:codex -->go back to the folder the run started in, and `git worktree remove` one made
  here for the pull request alone, once its checks are green<!-- /assistant:codex -->; its branch stays. The
  checkout the run started in is left on the branch it was on.

**When the work goes by the issue**, `--pr` given or not, `pacenotes pr <N>` comes first:
refused only as origin's branch has commits this one never held, take them in as it says,
before anything else. Refused as the branch moved where a push goes: run what it gives to
read it and to name what it lost, then `pacenotes pr <N>` again when it lost nothing.
Refused for another reason, or for commits origin no longer has as well: stop, the pull
request left as it is, and say why.
In contribution mode (`pacenotes base` prints `upstream/…`), then `pacenotes branch N
--pr`, unless it was run, `N` the pull request `pacenotes pr <N>` named: refused as tied
to another open one, leave out steps 1 and 2 and go on with the checks. A rebase would
copy the other's commits; the report says that bringing it up to date is the user's.

1. **Bring in the default branch** as the repository's history does: rebase onto it, or
   merge it; the one `pacenotes base` fetches and names, origin's, upstream's for a
   fork, or the local one with no remote. A pull request that targets another branch brings in that one, the base
   the merge counts against and names when it refuses, at the commit `pacenotes branch N
   --pr` gives when it was run. A conflict is resolved by what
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
