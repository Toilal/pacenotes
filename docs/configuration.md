# Configuration

What pacenotes does by default can be set in YAML files, all optional, from the most
general to the closest; the closest wins:

| Where | For |
|---|---|
| `~/.pacenotes/config.yaml` | yourself, everywhere |
| `pacenotes.yaml` in Claude Code's folder: `$CLAUDE_CONFIG_DIR`, else `~/.claude` | yourself, with this Claude account |
| `.pacenotes/config.yaml` at the root of the checkout, versioned | everyone on the project |
| `config.yaml` on the branch `pacenotes` of a fork, in its place | your [fork](#a-forks-configuration) of a project that is not yours |

The files merge key by key, at every depth: a file gives only what it changes. A value
replaces the whole one before it, and `null` goes back to the default. An option given
on the command line wins over the files. The repository's file is read at the root of
the checkout the command runs in (in a worktree, the worktree's own); with `--repo`
naming another repository, only the personal files count.

In a repository rooted at the home folder (dotfiles), `~/.pacenotes/config.yaml` is both
yours and the repository's: it may also set the keys only a repository's file sets, and
`pacenotes.yaml` of Claude Code's folder still wins over it on every other key. In a
worktree of that repository, those keys come from the worktree's own copy, `host` aside
(below). In any other repository, the file is personal and those keys are refused.

The files are YAML 1.2, read in its safe mode: `language: no` is Norwegian, not `false`.
Name the schema in the first line to have your editor explain, complete and check each
key:

```yaml
# yaml-language-server: $schema=https://raw.githubusercontent.com/Toilal/pacenotes/main/plugin/src/pacenotes/config.schema.json
review:
  native:
    first: { XS: low, L: xhigh }  # the other sizes keep their default
    next: medium
  analysis:
    first: { model: opus, effort: high }
    next: { model: sonnet }
  passes: 3
```

## Keys

| Key | Values | Default |
|---|---|---|
| `acceptance` | `true`, `false` | `true` |
| `review.mode` | `full`, `native`, `none` | `full` |
| `review.native.first` | `low`, `medium`, `high`, `xhigh`, `max`, or one for each size, `XS` to `XL` | `medium` for `XS` and `S`, else `high` |
| `review.native.next` | the same | `medium` |
| `review.native.model` | a model, or one for each assistant (below) | the session's |
| `review.analysis.first.model` | the same | the session's |
| `review.analysis.first.effort` | `low` to `max` | the session's |
| `review.analysis.next.model` | the same as `first` | the session's |
| `review.analysis.next.effort` | the same as `first` | the session's |
| `review.passes` | 1 to 10 | 5 |
| `implement.worktree` | `true`, `false` | `true` |
| `merge.method` | `auto`, `squash`, `rebase`, `merge` | `auto`: the allowed one the history uses most |
| `merge.up_to_date` | `true`, `false` | `true` |
| `merge.worktree` | `ask`, `remove`, `keep` | `ask` |
| `language` | a language pacenotes has words for | the one of the repository's templates, else `en` |
| `host` | `github`, `gitlab`, `files` | the one the remote's name says |
| `base_branch` | a branch name | the remote's default branch, else the main checkout's branch |
| `contribution.enabled` | `true`, `false` | `true` |
| `contribution.integration` | a branch name | `integration` |
| `contribution.branch` | a branch name | `fork` |
| `contribution.include` | a list of numbers | `[]` |
| `contribution.exclude` | a list of numbers, or `local-3` for a [local one](cli.md#local-pull-requests) | `[]` |
| `next.limit` | a number | 5 |
| `autopilot.parallel` | a number | 3 |
| `ideate.ideas` | a number | 7 |
| `audit.model` | a model, or one for each assistant (below) | `fable` |
| `audit.effort` | `low` to `max` | the session's |
| `audit.findings` | a number | all of them |
| `prerelease.native.level` | `low` to `max` | `medium` |
| `prerelease.native.model` | a model, or one for each assistant (below) | the session's |
| `decisions` | `true`, `false` | `true` |
| `autonomy` | `true`, `false` | `false` |
| `status_block` | `true`, `false` | `true` |
| `advisor` | `true`, `false` | `true` |
| `codex.models.fable` | a Codex family or model | `astra` |
| `codex.models.opus` | the same | `astra` |
| `codex.models.sonnet` | the same | `sol` |
| `codex.models.haiku` | the same | `luna` |

- `acceptance`, `review.mode` and `merge.up_to_date` are [the gates](#the-gates) a
  repository can turn off: only its own file sets them.
- `review.native.first` is the level of the assistant's native review at pass 1, taken
  for the largest issue the branch closes (one with no size counts as `M`);
  `review.native.next` at the passes after it. `ultra` is refused: it is billed apart,
  and only you start it. Codex is given it as `-c model_reasoning_effort=`, and brings
  an effort its model lacks down to one it has.
- `review.native.model` is the model of that review. Claude Code's `/code-review` runs
  on the model of whoever calls it, so with this key set a fresh agent on that model
  runs it and gives back its findings. That agent costs about the same whatever the
  diff (it loads its context and makes three or four requests, never reading the
  diff), at the price of the model chosen: a fourth of a mid-sized pass or so. The key
  pays for a model much cheaper than the session's, barely for one a step down. Codex
  is given it as `codex review -c review_model=`, with nothing in between.
- `review.analysis` is the model and effort of the agent who sorts the native findings,
  named in what `pacenotes review` says to do next.
- `prerelease.native` is the level and the model of the native review the `prerelease`
  skill runs on everything the next release ships, as `review.native`'s are for a pass:
  a model set has a fresh agent on it run Claude Code's `/code-review`, and is given to
  Codex as `review_model`.
- A model is named for the assistant running pacenotes, which Codex's version of the
  skills tells the CLI (`--assistant codex`). A key takes a plain value, given to
  whichever assistant runs, or one for each, `{claude: sonnet, codex: sol}`:
  - Claude Code takes `sonnet`, `opus`, `haiku` or `fable`; a plain value it does not
    take is refused, with the form for each assistant shown.
  - Codex takes a family, `astra`, `sol`, `luna` or `terra`, which is the newest model
    of it that `codex debug models` lists, so that a new model needs no change here; or
    a model by its full name, `gpt-6.3-astra`. Codex has no alias of its own:
    `gpt-astra` is refused. A family Codex lists no model of, or a catalog that cannot
    be read, names no model, and `pacenotes review` says why: the session's runs.
  - One of Claude Code's names given to Codex is its equivalent, `codex.models.NAME`:
    `astra`, Codex's most capable, for `fable` and `opus`; `sol`, its everyday one,
    for `sonnet`; `luna`, its fast and affordable one, for `haiku`. Set one to choose
    another family or model.
- `language` counts only when the repository's own templates tell none: a personal
  `language: fr` does not turn an English repository's issues French.
- `host` is the host of a repository whose remote's name says neither `github` nor
  `gitlab`, such as a self-managed GitLab; unset, the one whose CLI alone is logged in
  to it. With no remote, `host: gitlab` has `--repo` name a project on gitlab.com; in
  a checkout with no remote and no `host` key, a command stops and names
  `pacenotes setup --files`.
- `implement.worktree` is whether the `implement` skill builds an issue in a worktree of
  its own. With `false`, it works on the issue's branch in the main checkout, created
  from the up-to-date default branch; when changes are pending there, or a branch other
  than the default one is checked out, it touches nothing and offers a worktree (under
  `autonomy`, it uses one). Once merged, `pacenotes merge` takes the checkout back to the
  default branch ([docs/cli.md](cli.md#shipping)). The `autopilot` skill running several
  issues at once keeps a worktree for each.
- `merge.worktree` is what the `merge` skill does with the worktree once merged, and
  changes nothing for an issue built without one;
  `ideate.ideas`, how many ideas the `ideate` skill keeps at most.
- `autopilot.parallel` is how many issues the `autopilot` skill builds at once, each in
  a worktree of its own; `1` builds them one after another.
- `audit` is how the `audit` skill reads the project: the model and effort of its
  agents, one per axis, and how many findings it shows, the most critical first
  (all of them unless set): it stops once that many are shown, its last group whole, so
  a few more may be. A model the session cannot run falls back to the session's, and the
  skill says so.
- `host: files` keeps the issues as Markdown files, with no issue tracker, whatever the
  remote ([docs/cli.md](cli.md#issues-in-files)); `setup --files` writes it. Only the
  repository's file chooses it: it changes where everyone's issues are.
- `host` and `base_branch` are read, in a worktree, from the main checkout's
  `.pacenotes/config.yaml` when it says `host`, else from the worktree's own, then the
  personal files: where the issues are is one for the repository, whatever the branch
  checked out, while each branch carries its own copy of the file.
- `base_branch` is, with `host: files`, the branch change requests are opened against
  and merged into when the remote names no default branch, as with no remote at all;
  `setup --files` writes the branch checked out then, and the remote's default branch
  wins over it.
- `contribution.enabled` is whether an `upstream` remote puts the checkout in
  [contribution mode](cli.md#contributing-to-another-project), and
  `contribution.integration` the fork's branch that gathers every open pull request,
  which `pr` never proposes and [`integrate`](cli.md#the-integration-branch) rebuilds.
  `contribution.branch` is the fork's branch that keeps commits never proposed upstream
  outside any [local pull request](cli.md#local-pull-requests), which `pr` refuses in a pull request, never a default one, merged last into
  it when it exists, `contribution.include` the numbers of other contributors' pull requests that go in
  too, which [`follow`](cli.md#upstreams-discussions) follows with yours, `contribution.exclude` those of the pull requests that do not.
  They are set with the rest of [the fork's configuration](#a-forks-configuration), and
  are the fork's even where upstream has a file of its own.
- `decisions` is whether the repository keeps the [decisions](cli.md#decisions) taken on
  its issues in `.pacenotes/decisions/`. With `false`, for a team that keeps them
  elsewhere or wants none, the skills neither read nor add any, a pass's reviewer is
  given none, and `setup` adds no line on them to `CLAUDE.md` or `AGENTS.md`;
  the files already there are left as they are, and so is a line `setup` added earlier:
  delete it, as an assistant still reads it there. Only the repository's file sets it: in a personal file, the command stops and says where to set it.
  In [contribution mode](cli.md#contributing-to-another-project), none is read nor added
  on a branch that holds no `.pacenotes/decisions/`: it would be proposed to upstream.
- `autonomy: true` counts as the `autonomy` argument given to the skills that take it.
  It is read only from the two personal files: a repository does not decide for whoever
  clones it that they are no longer asked. It goes further in the `refine` skill: given
  the `autonomy` argument alone, as the `autopilot` skill gives it, `refine` still asks
  a decision that is not evident (one that goes against what the issue writes, or one
  with several reasonable answers, none clearly better); with `autonomy: true`, it asks
  nothing, for a run left unattended.
- `advisor` is whether the skills ask for Claude Code's advisor (`/advisor`), when it is
  on, at the three decisions that cost the most when wrong: the `refine` skill before
  writing the issue, the `implement` skill before the first change (size `M` or more),
  the `review` skill before committing the fix of a critical or major finding. `false`
  stops them asking; Claude may still consult it by itself. No key turns the advisor on.
- `status_block` is whether Claude ends each turn that called tools with three lines,
  in the language it talks to you in: what is still running, what comes next, what it
  waits for from you (`In progress:`, `Next:`, `Waiting on you:`). The plugin's hooks
  ask for it in a repository set up with pacenotes; `false` there, or in a personal
  file, turns them off. A fork's configuration kept with its notes does not make the
  project one set up with pacenotes.

Nothing sets the anchors and the names of the labels, the format of the issues.

## A fork's configuration

In [contribution mode](cli.md#contributing-to-another-project), the project's code never
holds your configuration: it is `config.yaml` on the branch `pacenotes` of the fork, beside
[its notes](cli.md#the-forks-notes), and stands for the repository's file.
[`pacenotes fork set`](cli.md#the-forks-configuration) changes it, commits it and pushes
it:

```
pacenotes fork set contribution.include 625 626
pacenotes fork set review.mode native
pacenotes fork unset review.mode
```

A checkout that has no `.pacenotes/config.yaml` takes the first of these there is, alone:

1. the main checkout's `.pacenotes/config.yaml`;
2. the notes' `config.yaml`: in their checkout, `.pacenotes/store/`, else on the branch
   `pacenotes` here, else on `origin`'s as last fetched. Reading it fetches nothing;
3. a `.pacenotes/config.yaml` committed on `contribution.branch`, else on the integration
   branch, else on the fork's default branch, each here then on `origin`; never on another
   branch, which may be someone else's work, nor from a pull request merged into the
   integration branch. To name one of the first two otherwise than by default, use the
   personal files, the main checkout's or the notes', read before these branches are.

## The gates

A repository chooses which gates it has; no key opens a gate it kept: none skips a
proof, lets an open finding through, or turns `--force` on. Three can be turned off:

- `acceptance: false`: the issues need no acceptance criteria. pacenotes' templates have
  neither their section nor its readiness box, an issue goes `status:ready` without any
  and none is sealed, the `verify` skill is left out and the merge waits for none.
  Criteria an issue has already stay in it, are still shown and hold nothing. A template
  of the repository's own, or one it inherits, keeps the section and the box it has, and
  the box is ticked like any other; `setup` leaves the templates installed as they are
  and says that their acceptance section holds nothing (delete one and run `setup` again
  to have it without).
- `review.mode`:
  - `full`: each pass is the assistant's native review, then a reviewer with a fresh
    context who sorts its findings;
  - `native`: the native review alone. Its findings are graded from their severity:
    `important` is major, `pre_existing` major and there before the change, `nit` minor,
    and one without a severity major; of Codex's priorities, `P3` is minor and the
    others major. They are settled as in `full`, and the fixes of
    those that block are read by another native review, within `review.passes`: a fix
    holds unless that pass reports a finding, which is a new one;
  - `none`: no review. The `review` skill is left out and the merge waits for none. A
    review made already stays on its pull request, and its open findings hold nothing:
    `merge` says how many there are. With `full` and `native`, a pull request never
    reviewed is not merged: `none` is the way to have no such gate. `none`, not `off`,
    which some YAML readers take for `false`.
- `merge.up_to_date: false`: the merge no longer refuses a branch behind its base, so
  that a merge does not send every other pull request back to an update and a whole run
  of checks. `merge` says how many commits the branch lacks, and merges it: what lands
  is then a combination no check ran on. The `merge` skill brings the branch up to date
  only when `merge` names the `update` skill: the host cannot merge the branch as it
  is, because it conflicts with its base or because the host itself requires it up to
  date (a protected branch, a fast-forward), which no key changes. That skill reads the key in the issue's
  checkout: a branch made before the key was set is still brought up to date first.

What keeps them the team's choice:

- **Only the repository's `.pacenotes/config.yaml` sets them**, or [the fork's
  configuration](#a-forks-configuration) where upstream does not use pacenotes. In a
  personal file, the command stops and says where to set them, as for `host: files`.
- **The merge reads them on the branch the pull request targets**, as the host has it
  (with the issues in files, on the local base branch), never on the issue's own branch:
  a pull request cannot turn off its own review, and one that tries is merged only once
  reviewed. A change of these keys counts from the
  next pull request on. No file there means the defaults; one that cannot be read or is
  not valid keeps every gate, and `merge` says why. The other commands (`show`, `set`,
  `check`, `template`, `new`, `setup`, `review`) read the checkout's own file: they only
  say what comes next.
- **Turned off is not passed**: `show`, `merge` and the review's comment say "turned off
  by the configuration", never "clean" nor "accepted".

The issue, its status and its pull request, `refine` and green checks cannot be turned
off.

## Mistakes

A value that is not allowed, or a file that is not valid YAML, stops the command, which
names the file, the key and what is allowed. An unknown key is only a warning: the file
may be written for a newer version of pacenotes.

`pacenotes config` shows the configuration in force: each key, its value, and the file
it comes from or `default`.
