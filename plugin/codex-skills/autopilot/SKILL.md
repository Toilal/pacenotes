---
name: autopilot
description: "Run issues all the way without stopping, several at once: refine, implement, review, verify, merge. 'autopilot #12', 'do #12 and #13 end to end', 'clear the next 3 issues'."
---

# Issues on autopilot

The CLI is `uv run -q --script <plugin>/scripts/pacenotes --assistant codex` (written `pacenotes` below).
`<plugin>` is the folder that holds `codex-skills/`, two levels above this skill's own folder.
With no uv (`uv: command not found`), show the user how to install it
(https://docs.astral.sh/uv/getting-started/installation/), and stop.
uv failing on its folders or its downloads, as in Codex's sandbox: show the user
https://github.com/Toilal/pacenotes/blob/main/plugin/README.md#in-codexs-sandbox,
and stop.
Talk to the user in their language; ask them with a numbered list of choices, the recommended
option first.

Run each step by its skill, `pacenotes:<name>` (its `SKILL.md` in `<plugin>/codex-skills/<name>/`), always with `autonomy` at the
end of its args. Its rules are in it, not here. Autonomy never lowers a gate: no
`--force`, no criterion marked nor finding dismissed without its proof.

Arguments: what it was given: the args of the skill that runs it, else the user's request, the issues to take:

- numbers: those, in that order;
- a description: the one the `pacenotes:new` skill opens from it;
- a count: `pacenotes next --limit 3`, in its order; nothing given, the first one.

`local` beside them keeps the changes on the fork, shown nowhere upstream: `pacenotes set
<N> --local` on each issue comes before anything else, its refinement included. With a
description, the issue itself would be shown there: it is opened only once the user agreed
to its title and its text, even under `autonomy`; on a no, stop.

`pacenotes next N OTHER`, with their numbers in that order, gives the series: how many
run at once, and when each issue starts, `now`, `after` issues of the series, or `left`
and why. Say which ones. The `next:` line of `pacenotes show <N> --comments none` says
what to run for each. First, every issue of the series that it does not leave and whose
`next:` is `refine`: the `pacenotes:refine` skill, here, one after the other, so that
the questions of every refinement are asked before the first run starts, and none
after; an issue already ready is not refined again. An issue the series leaves when
it is first worked out and whose `next:` is `refine` stays left for this run, whatever
the series says later: refining it
then would ask after a run has started. Then run the series again, which
the refinements may have changed, take those it starts `now`, and run it again each
time a run ends, merged, stopped or left, for those it starts then that this run has
not taken yet:

- a step of a ready issue: its run;
- `refine`, as its refinement left it: a decision is the user's, leave it;
- `nothing`, closed or blocked: leave it, go on to the next one;
- `cannot tell`: stop the series, and say why.

A run that stops before its merge, or an issue left before its run, leaves the issues
the series starts after it; the others go on.

**One at a time**, when the series runs 1 at once: an issue's run is the
`pacenotes:deliver` skill, here, merged before the next one starts.

**Several at once**, up to as many as the series runs:

- **An issue's run**: one background subagent, in a worktree of its own made for it
  before it starts
  (`git worktree add --detach .claude/worktrees/issue-N origin/DEFAULT` from the main
  checkout, `DEFAULT` the default branch, every command of the subagent run in that
  folder). Each has its own whatever `implement.worktree` says. A worktree already on the issue's branch, or in that
  folder, (`git worktree list`) is removed when an earlier run of this skill made
  it, `git worktree remove` on its folder, never forced; any other,
  or one git refuses to remove, leaves the issue, the report naming that worktree for
  the user to remove. The main checkout on that branch leaves it too, for the user to
  switch. Here, `git fetch --prune`, again when it fails because a run was
  fetching too: the subagents never fetch, which all share the same refs. With no
  remote, nothing is fetched nor pulled, and the local `DEFAULT` takes the place of
  `origin/DEFAULT`; so does `upstream/DEFAULT` when `pacenotes base`, run here once,
  prints it. Its task: when
  `pacenotes branch <N>` says the work goes on the branch of the issue's open pull
  request, `git switch` to it there, then `git pull --ff-only` when origin has it;
  then the `pacenotes:deliver` skill with args `<N> autonomy`, all but its merge, and
  one line, `READY TO MERGE #N`, or `NEEDS DECISION #N` with the
  question and its recommended answer, or `STOPPED #N` and why; before it, the
  number and address of any open pull request for `<N>` that is not the user's.
- **A decision that blocks**: ask the user, then give the answer to the same subagent, which goes on where it stopped; the others keep running. One
  that cannot be resumed stops there, and the report says why.
- **The merges**, here, one at a time, as each is ready: the `pacenotes:merge` skill
  with args `<N> autonomy`, in the issue's worktree.
  Its first step brings the branch up to date with what merged before it, unless
  `merge.up_to_date` is `false`: then only when the merge asks for it.

**In contribution mode** (pacenotes prints a `contribution mode:` line), nothing is merged, one at a time or several at
once: each run is the `pacenotes:deliver` skill, up to the PR marked ready, and its line
is `READY #N`. Its `pacenotes:fork-integrate` is left out of those run at once, which
share one build: run it here, once, after them all. An issue the series starts after
another is left until upstream has merged that one. One that needs the code of an open
pull request is stopped, left blocked, and the report names that pull request.

Report one table, a row per issue: its PR, the review (passes, findings fixed), the
criteria (proved, deferred), "turned off" for the one the configuration turns off, the
outcome (merged, ready for upstream to merge, left, or stopped and why). Then what is
left to the user: decisions, criteria to check after deployment, issues filed, and each
open pull request that is not the user's for one of these issues, with its number and
address, the work may be a duplicate.
