# pacenotes

A repository's GitHub issues as the database of its development: five skills set a
repository up, open an issue, refine it with you, pick the next one, and ship it from spec to merge in a
worktree, with tests and a review. Install it from Claude Code:

```
/plugin install pacenotes --marketplace Toilal/pacenotes
```

See the [project's README](https://github.com/Toilal/pacenotes/blob/main/README.md).

## What it runs, reads and stores

- **Runs** `python3 scripts/pacenotes` (standard library only), which calls the GitHub
  CLI `gh` with your login and `git` in your checkout: it reads the repository's
  settings, labels, issues and comments; when asked, creates or updates pacenotes'
  labels, writes and commits issue templates into `.github/ISSUE_TEMPLATE/` (`setup`,
  `labels`, `templates`), opens issues (`new`), changes an issue's labels (`set`),
  body sections and readiness boxes (`section --fill`, `check`), posts or updates its
  refinement comment (`refinement`), marks its acceptance criteria (`ac`), rewrites issues on their template (`adopt`),
  pushes the current branch and opens or updates its pull request (`pr`), merges it,
  deletes its branch on origin and pulls the main checkout (`merge`).
- The skills also have Claude run `gh` and `git` directly: commits, the CI's checks,
  as each skill says.
- **Pre-approves** only these command lines: `pacenotes labels`, `next …`, `show …`,
  `search …`, `template …` and `section …` to read; `set …`, `check …`,
  `section … --fill …`, `refinement …` and `ac …`, which change one issue's labels,
  readiness boxes, sections, refinement comment or acceptance criteria. `pr` and `merge` always ask.
- **Stores** nothing on the machine: the state is the issues on GitHub.
- No hook, no network request of its own beyond `gh`.
