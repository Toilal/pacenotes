# CLI

```
pacenotes [--version] COMMAND …
```

The commands that reach GitHub take `--repo OWNER/NAME` (default: the repository `gh`
finds from the current directory) and go through `gh`, with your login. Those that
change something show what they would do and wait for `--apply`, unless they change a
single issue as asked (`new`, `set`, `check`, `section --fill`, `refinement`), or
work on the current branch's pull request (`pr`, `merge`).

## Setting a repository up

```
pacenotes setup [--lang LANG] [--apply [--adopt] [--force] [--no-commit]]
```

Everything at once, from a checkout of the repository; without `--apply`, the plan of it
all:

- pacenotes' [templates](templates.md) in `LANG` (`en` by default), against the checkout's
  `.github/ISSUE_TEMPLATE/`: `+` to write, `=` up to date, `~` differs (customized, or
  another language; overwritten with `--force` only). The templates written, and only
  them, are committed, unless `--no-commit`;
- pacenotes' [labels](labels.md), as `labels` lists them;
- the open issues, rewritten by `adopt --all` with `--adopt` only.

```
pacenotes labels
```

pacenotes' [labels](labels.md) and what each means: `+` to create, `~` whose color or
description differs, `=` up to date. The repository's other labels are listed after
them. It changes nothing: `setup --apply` does.

```
pacenotes adopt (NUMBER… | --all) [--lang LANG] [--kind {feature,bug,tech}] [--apply]
```

Rewrites issues on the template of their kind (their `type:*` label, else GitHub's
`bug`, `enhancement` → feature or `documentation` → tech; or `--kind`), adding the
`type:*` label when missing, their text
kept, quoted, in the context section; adds `status:refine` to those without a status.
Issues already on a template are left alone, those without a kind label listed.

## Working on issues

```
pacenotes next [--limit N] [--json]
```

The open issues to take, best first (5 by default), then those being built and those
blocked. `--json` prints `{"next": [...], "doing": [...], "blocked": [...]}`, each
issue with its `number`, `title`, `status`, `priority`, `kind`, `size` and `url`.

```
pacenotes show NUMBER [--comments {all,refinement,none}] [--json]
```

An issue in one read: its kind, priority, size, status and other labels, its readiness
boxes, its sections without their hints (the empty ones only named), and its comments,
the refinement comment marked. An issue on no template is printed as it is.

```
pacenotes search WORDS… [--limit N] [--json]
```

Issues open or closed matching the words, one line each: number, state, status, title.

```
pacenotes template {feature,bug,tech} [--lang LANG] [--output FILE]
```

The body of a new issue: the repository's own template (in the checkout's
`.github/ISSUE_TEMPLATE/`, any file carrying `<!-- pacenotes:template KIND -->`), else
pacenotes' in `LANG`. On stderr: where it came from and the labels it sets.

```
pacenotes new {feature,bug,tech} --title TITLE [--lang LANG] [--priority {P1,P2,P3}]
              [--size {XS,S,M,L,XL}] [--label LABEL]… [--fill ID=FILE]… [--json]
```

Opens an issue from that template, the sections named filled with the files'
content, with the template's labels and those given. Prints its number and link.

```
pacenotes set NUMBER [--kind KIND] [--priority P] [--size S] [--status STATUS] [--force]
```

Sets labels, each replacing the issue's other label of its group (`--kind feature`
sets `type:feature`). `--status ready` waits for every readiness box ticked and for
acceptance criteria in pacenotes' format. `--status none`
removes the status. `--status ready` refuses while a readiness box is unticked, unless
`--force`.

```
pacenotes check NUMBER (BOX… | --all) [--uncheck] [--ready]
```

Ticks (or unticks) readiness boxes by their id (`context`, `specs`, `description`,
`acceptance`, `out_of_scope`, `questions`), and says which are left. `--ready` then
sets `status:ready`, refused while a box is unticked. The bug template has no box:
`--all --ready` sets the status alone.

```
pacenotes ac NUMBER [AC… (--proof TEXT | --defer HOW | --reset)] [--format] [--json]
```

The issue's [acceptance criteria](templates.md#acceptance-criteria) and where each
stands: pending, verified (with its proof) or deferred to after deployment (with how
to check it then); lines out of format are reported. With criteria named, marks them.
`--format` puts lines written by hand (`AC-1 When…`, a list item, a sentence) in
pacenotes' format. `--json` adds what keeps the issue from being merged (`blocking`).

```
pacenotes refinement NUMBER FILE
```

Posts the refinement comment, marked by an invisible `<!-- pacenotes:refinement -->`,
or updates the one you posted before: one refinement comment per issue.

```
pacenotes section NUMBER [ID] [--fill ID=FILE]…
```

An issue's template sections, found by their anchors: without `ID`, each one and how
far it is filled (`filled`, `empty`, or the boxes ticked); with `ID`, its content;
with `--fill`, replaces the sections named, the rest of the body as it is, in one edit.

## Shipping

They run in the checkout of the work's branch (a worktree).

```
pacenotes pr NUMBER [--title TITLE] [--body FILE]
```

Pushes the current branch (`--force-with-lease`) and opens its pull request as a draft
against the default branch, titled as the issue, its description ending with
`Closes #NUMBER`. With the pull request open, pushes and updates its title or
description when given.

```
pacenotes review NUMBER [--json]
pacenotes review NUMBER pass FILE
pacenotes review NUMBER brief
pacenotes review NUMBER fix ID… [--commit SHA] [--test TEST]
pacenotes review NUMBER dismiss ID… --reason PROOF
pacenotes review NUMBER file ID… --issue OTHER
pacenotes review NUMBER skip ID… [--reason WHY]
```

The branch's review, kept in one comment on the issue, marked by an invisible
`<!-- pacenotes:review -->` and updated in place. The comment holds a table of the
passes (head, base, reviewer, findings by severity), the findings with how each was
settled, and the loop's state in a hidden JSON block.

Without an action, `review` says where the review stands and what comes next:

1. Claude Code's native review of `<merge base>...<HEAD>`, at `medium` for an `XS` or
   `S` issue and `high` otherwise.
2. The findings to settle.
3. Another pass, when an `important` finding was fixed since the last one.
4. Clean.

Other details of the actions:

- **`pass`** records a reviewer's report: a JSON list of findings (`severity`
  `important`, `pre_existing` or `nit`; `file`, `line`, `title` or `short_summary`,
  `detail` or `summary` and `failure_scenario`), or
  `{"findings": […], "reopened": {"F1": "why"}}` for the fixes that do not hold. The
  JSON may sit in a fence or in prose. It refuses a checkout with uncommitted changes,
  a finding still open, and a sixth pass.
- **`brief`** prints the task of the next reviewer, who starts with a fresh context:
  the range, the fixes to check and the answer expected.
- **Settling** follows the severity: an `important` finding is fixed with a test, or
  dismissed with a proof, never filed; only a `nit` is skipped.

`--json` adds `next` and `blocking`, the reason a merge waits.

```
pacenotes merge NUMBER [--pr PR] [--method {squash,rebase,merge}]
```

Merges the current branch's pull request (or `--pr`), which must close the issue,
once every acceptance criterion of the issue is verified or deferred and the review,
if any, has no `important` finding open nor a fix waiting to be reviewed again
(`--force` to merge anyway; it says so): marks it ready, merges it with the method the repository allows that the base
branch's last 30 commits use most (merge commits, squashed `(#N)` subjects, or a
linear history: rebase), and stops when a rule holds it. Then checks the issue closed
and removes its status, deletes the branch on origin (unless GitHub does, or it is a fork's) and pulls
the main checkout when it is on the base branch. Run again on a merged pull request,
it does the rest.

## In Claude Code

| Skill | Runs | Hands off to |
|---|---|---|
| `issue-setup` | `setup`, `set`, `adopt` | |
| `issue-ideate` | `next`, `search` | `issue-new`, `issue-refine` |
| `issue-new` | `labels`, `search`, `template`, `new` | `issue-setup`, `issue-refine` |
| `issue-next` | `next`, `labels` | `issue-setup`, `issue-ship`, `issue-refine`, `issue-autopilot` |
| `issue-refine` | `show`, `adopt`, `section`, `ac`, `set`, `labels`, `refinement`, `check` | `issue-ship` |
| `issue-autopilot` | `next`, `show` | `issue-new`, `issue-refine`, `issue-ship` |
| `issue-ship` | `show`, `review`, `ac` | `issue-refine`, `issue-autopilot`, `issue-implement`, `issue-review`, `issue-verify`, `issue-merge` |
| `issue-implement` | `show`, `set`, `pr` | `issue-refine` |
| `issue-review` | `review`, `show`, `pr` | `issue-new` |
| `issue-verify` | `ac`, `section`, `pr` | `issue-review` |
| `issue-merge` | `pr`, `merge` | `issue-verify`, `issue-review` |
