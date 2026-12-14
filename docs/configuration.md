# Configuration

What pacenotes does by default can be set in YAML files, all optional, from the most
general to the closest; the closest wins:

| Where | For |
|---|---|
| `~/.pacenotes/config.yaml` | yourself, everywhere |
| `pacenotes.yaml` in Claude Code's folder: `$CLAUDE_CONFIG_DIR`, else `~/.claude` | yourself, with this Claude account |
| `.pacenotes/config.yaml` at the root of the checkout, versioned | everyone on the project |

The files merge key by key, at every depth: a file gives only what it changes. A value
replaces the whole one before it, and `null` goes back to the default. An option given
on the command line wins over the files. The repository's file is read at the root of
the checkout the command runs in (in a worktree, the worktree's own); with `--repo`
naming another repository, only the personal files count.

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
| `review.native.first` | `low`, `medium`, `high`, `xhigh`, `max`, or one for each size, `XS` to `XL` | `medium` for `XS` and `S`, else `high` |
| `review.native.next` | the same | `medium` |
| `review.analysis.first.model` | `sonnet`, `opus`, `haiku`, `fable` | the session's |
| `review.analysis.first.effort` | `low` to `max` | the session's |
| `review.analysis.next.model` | the same as `first` | the session's |
| `review.analysis.next.effort` | the same as `first` | the session's |
| `review.passes` | 1 to 10 | 5 |
| `merge.method` | `auto`, `squash`, `rebase`, `merge` | `auto`: the allowed one the history uses most |
| `merge.worktree` | `ask`, `remove`, `keep` | `ask` |
| `language` | a language pacenotes has words for | the one of the repository's templates, else `en` |
| `host` | `github`, `gitlab`, `files` | the one the remote's name says |
| `base_branch` | a branch name | the remote's default branch, else the main checkout's branch |
| `next.limit` | a number | 5 |
| `autopilot.parallel` | a number | 3 |
| `ideate.ideas` | a number | 7 |
| `audit.model` | `sonnet`, `opus`, `haiku`, `fable` | `fable` |
| `audit.effort` | `low` to `max` | the session's |
| `audit.findings` | a number | 10 |
| `autonomy` | `true`, `false` | `false` |
| `status_block` | `true`, `false` | `true` |
| `advisor` | `true`, `false` | `true` |

- `review.native.first` is the level of Claude Code's native review at pass 1, taken for
  the largest issue the branch closes (one with no size counts as `M`);
  `review.native.next` at the passes after it. `ultra` is refused: it is billed apart,
  and only you start it.
- `review.analysis` is the model and effort of the agent who sorts the native findings,
  named in what `pacenotes review` says to do next.
- `language` counts only when the repository's own templates tell none: a personal
  `language: fr` does not turn an English repository's issues French.
- `host` is the host of a repository whose remote's name says neither `github` nor
  `gitlab`, such as a self-managed GitLab; unset, the one whose CLI alone is logged in
  to it. With no remote, `host: gitlab` has `--repo` name a project on gitlab.com; in
  a checkout with no remote and no `host` key, a command stops and names
  `pacenotes setup --files`.
- `merge.worktree` is what the `merge` skill does with the worktree once merged;
  `ideate.ideas`, how many ideas the `ideate` skill keeps at most.
- `autopilot.parallel` is how many issues the `autopilot` skill builds at once, each in
  a worktree of its own; `1` builds them one after another.
- `audit` is how the `audit` skill reads the project: the model and effort of its
  agents, one per axis, and how many findings it shows at most, the most critical
  first. A model the session cannot run falls back to the session's, and the skill
  says so.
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
  file, turns them off.

Nothing sets the gates: no key skips a proof, lets an open finding through, or turns
`--force` on. Nor the anchors and the names of the labels, the format of the issues.

## Mistakes

A value that is not allowed, or a file that is not valid YAML, stops the command, which
names the file, the key and what is allowed. An unknown key is only a warning: the file
may be written for a newer version of pacenotes.

`pacenotes config` shows the configuration in force: each key, its value, and the file
it comes from or `default`.
