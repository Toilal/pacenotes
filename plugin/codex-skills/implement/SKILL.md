---
name: implement
description: "Build a refined issue in a worktree, or in the checkout when configured: its branch, the change with its tests, a draft pull request from the first commit. 'implement #12', 'code this ticket', 'start on #12'."
---

# Implement an issue

The CLI is `uv run -q --script <plugin>/scripts/pacenotes --assistant codex` (written `pacenotes` below).
`<plugin>` is the folder that holds `codex-skills/`, two levels above this skill's own folder.
With no uv (`uv: command not found`), show the user how to install it
(https://docs.astral.sh/uv/getting-started/installation/), and stop.
uv failing on its folders or its downloads, as in Codex's sandbox: show the user
https://github.com/Toilal/pacenotes/blob/main/plugin/README.md#in-codexs-sandbox,
and stop.
Talk to the user in their language; ask them with a numbered list of choices, the recommended
option first. What goes to git and to the host is in the repository's language, without
personal data, credentials or internal names.

Arguments: what it was given: the args of the skill that runs it, else the user's request: the issue number, then `autonomy` to take the recommended
answers and ask only about a decision that blocks.
`pacenotes config autonomy` printing `true` counts as `autonomy` given.
`local` among them keeps the change on the fork, shown nowhere upstream: `pacenotes set
<N> --local` comes before anything else. It marks the issue, and every command follows
the mark: one marked already, `kept on the fork:` in `pacenotes show <N>`, needs no argument,
nor does `local#3`, an issue that only the fork has.

In contribution mode (pacenotes prints a `contribution mode:` line), read upstream's `CONTRIBUTING.md`, its templates
and what it says of AI-assisted contributions, and follow them. A rule that forbids or
restricts these is told to the user, quoted, before anything is proposed there; one that
forbids them is a decision that blocks, under `autonomy` too.

Before going against a decision `pacenotes decisions` lists, say when it was taken, on
which issue and why, then ask whether to keep it, the recommended answer, or go back on
it; under `autonomy`, it is kept.

1. **Start**: `pacenotes show <N> --comments none` is the spec. Neither
   `status:ready` nor `status:doing`: stop, the `pacenotes:refine` skill comes first.
   Its `held by:` line naming a session: say which, and ask whether to go on, the
   recommended answer being to leave it; under `autonomy`, leave it. Then
   `pacenotes set <N> --status doing`. When it says that upstream's text changed since
   the note was taken, read it at its link: a change to the spec goes back to the
   `pacenotes:refine` skill.
2. **Worktree**, or this checkout when `pacenotes config implement.worktree` prints
   `false` (the end of this step): `git fetch --prune` (with no remote, nothing is fetched nor pulled,
   and the local `DEFAULT` takes the place of `origin/DEFAULT`; `pacenotes base`
   printing `upstream/DEFAULT`, that takes its place, on every line below), then `pacenotes branch <N>`, the first issue's
   number for several. When it says the work goes on the branch of the issue's open pull
   request, continue there: in its worktree (`git worktree list`), else `git worktree add .claude/worktrees/NAME NAME`, where an issue started in either assistant goes on in the other; then `git pull --ff-only` when origin
   has it (stop on a refusal: the two have diverged); checked out anywhere else: say so
   instead of reusing it. When it refuses because branches are named for the issue
   without an open pull request: stop and say so, whether their work goes on is the
   user's to tell. Told it does: continue on it as on a pull request's branch. Told it
   is over: name it as below, with `--new`. When it says that the issue has an open pull
   request that is not the user's, the work may be a duplicate: before anything is built,
   tell the user of it, with its number and address, and ask whether to go on; on a no,
   `pacenotes set <N> --status ready` when step 1 changed it, and stop; under
   `autonomy`, go on, and the report names it. Otherwise its name is the one the
   repository's `AGENTS.md`, `CLAUDE.md` or `CONTRIBUTING.md` writes as a rule, else `pacenotes
   branch <N> --desc WORDS`, `WORDS` a few in the repository's language (`pacenotes
   branch <N> OTHER` for several issues on one branch); `git worktree add --no-track -b NAME .claude/worktrees/NAME origin/DEFAULT`, `DEFAULT` the default branch; refused, as the
   name is taken: stop and say so. Started in a worktree made for the issue, still
   empty, as a run of several issues at once starts each one: no `git fetch`, done before
   it started while other runs may be fetching, and the branch goes there,
   `git switch NAME` when it exists, else `git switch --no-track -c NAME origin/DEFAULT`, then `git branch -D` on the one it was made with, if any.
   **In this checkout**, when the key is `false` and the run was not started in a worktree
   made for the issue: the names and the refusals above hold, but no worktree is made.
   `pacenotes start NAME` puts the checkout on the new branch, from the up-to-date
   default one; `pacenotes start NAME --resume` on one that exists, unless it has a
   worktree, where its work goes on. Refused for changes pending, another branch checked
   out or a checkout that is itself a worktree: nothing was changed, say why, and ask
   whether to use a worktree instead, the recommended answer; under `autonomy`, use one.
   **In contribution mode**, where a new branch starts from, decided before it is made.
   Never the fork's own branch (`pacenotes config contribution.branch`) nor that of a local
   pull request (`local-3`), whose commits are not to be proposed, nor the integration
   branch. A change that needs the code of a local one is asked about: `pacenotes pr
   --publish` proposes that one first, only once the user agreed, even under `autonomy`.
   Only an issue kept on the fork may start from that one's branch. For every issue:
   - the change stands alone, or only conflicts in text with another open pull request:
     `upstream/DEFAULT`, nothing asked; the conflict is resolved in the integration branch;
   - it needs the code of one of the user's open pull requests: that one's branch;
   - it needs several of theirs: the last one's branch when they are already stacked on
     one another, else a base branch that gathers them;
   - it only completes one of theirs: commits on that one's branch, and no new pull
     request: `pacenotes pr <N>` has it close this issue too;
   - it needs someone else's: it waits until upstream merges that one.

   Any but the first and the last is asked first, saying what it costs: until the parents
   are merged, upstream shows their commits in the new pull request too, and it is then
   rebased by hand. Refused, under `autonomy`, or when it waits: `pacenotes set <N> --status
   blocked`, stop, and the report names the pull requests it waits on. Agreed: with the new
   branch made as above, still empty, `git reset --hard origin/PARENT` puts it on the
   parent's branch, or `git reset --hard stack/12-13` on a base branch, and the
   description names the parents, to be merged first. A parent is always taken as origin
   has it, never by its branch here, which may be behind or gone.
   **The base branch** of several is named by their numbers, lowest first: `stack/12-13`.
   It is only local, never pushed nor proposed. One that holds the last commit of each
   and the up-to-date `upstream/DEFAULT` is used as it is. Else `git switch --no-track -C stack/12-13 upstream/DEFAULT`, `git merge
   --no-ff origin/PARENT` for each, the conflicts resolved by what each side meant, then `git
   switch` back. A parent changed or merged since: one the same way for
   the parents still open, `stack/13` when one is left: only the up-to-date
   `upstream/DEFAULT` has the code of those merged. Then `git rebase --onto stack/13 OLD
   NAME` for each branch to move, or onto `upstream/DEFAULT` with none left, `OLD` the
   last merge of its former base branch in `git log --first-parent NAME`, and delete a
   base branch no longer used. A parent closed without being merged: ask.

   Either way, set it up as the repository's docs say, and run every command of the issue in its folder from then on. Never run the
   application against real data or services from there.
3. **Build** every point of the spec, by the repository's `AGENTS.md`, `CLAUDE.md` files and
   `CONTRIBUTING.md`:
   - Each change comes with its tests and its docs. For a bug, the failing test first; a
     race is made deterministic.
   - Mutation-check what pins the change: break the code, see the test fail, restore it
     from a saved copy (`git checkout` would drop the rest of the work).
   - A migration is a new file, never an edit of an applied one.
   - Before each commit, run the formatters, linters and tests. Messages follow the
     history's style, attribution lines included only if it has them.
   - At the first commit, `pacenotes pr <N> --fill ID=FILE --fill ID=FILE` opens the
     draft PR, titled as the issue: `--title` in the repository's language when the issue
     is in another. After later ones, `pacenotes pr <N>` alone pushes them.
     For an issue kept on the fork, it is a local pull request, which closes nothing: neither its
     description nor a commit message names an issue or a pull request of upstream.
   - Its description is written from the issue, as if the change were done:
     `pacenotes template pr` says what each section holds. Leave out those with nothing
     to say. A template that is not pacenotes' is filled whole, with `--body FILE`; so is
     the description when it says there is none, in upstream's manner.
   - Before the first change, `pacenotes decisions --path PATH` on the files it touches.
   - A choice of the spec that someone could reasonably question later, and that the
     code does not explain, gets its file, committed with its code:
     `pacenotes decisions add --issue <N> --title TITLE --why FILE --ruled-out FILE --path PATH`,
     `--replaces NAME` when it goes back on one. Most issues have none; never an
     implementation detail nor an open question. Add none when `pacenotes decisions`
     says they are turned off.
   - A decision the issue leaves open, or a scope it contradicts: ask.

Report the PR, what was built and what the tests cover.
