# pacenotes

A repository's GitHub issues as the database of its development: four skills open an
issue, refine it with you, pick the next one, and ship it from spec to merge in a
worktree, with tests and a review. Install it from Claude Code:

```
/plugin install pacenotes --marketplace Toilal/pacenotes
```

See the [project's README](https://github.com/Toilal/pacenotes/blob/main/README.md).

## What it runs, reads and stores

- **Runs** `python3 scripts/pacenotes` (standard library only), which calls the GitHub
  CLI `gh` with your login: it reads the repository's labels and issues, creates or
  updates pacenotes' labels (`labels --apply`, only when asked) and sets an issue's
  `status:*` label (`status`).
- The skills also have Claude run `gh` and `git` directly: they open and comment
  issues, push branches, open and merge pull requests, as each skill says.
- **Pre-approves** only these command lines: `pacenotes labels` (read-only),
  `pacenotes next …` (read-only) and `pacenotes status …` (one label of one issue).
- **Stores** nothing on the machine: the state is the issues on GitHub.
- No hook, no network request of its own beyond `gh`.
