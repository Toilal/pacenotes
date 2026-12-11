# pacenotes

A repository's GitHub issues as the database of its development: eleven skills set a
repository up, look for ideas with you, open an issue, refine it with you, pick the next
one, build it in a worktree, review and fix it in a loop, prove its acceptance criteria
and merge it; two of them chain the others. Install it from Claude Code:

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
  refinement comment (`refinement`), marks its acceptance criteria (`ac`), keeps its
  review comment (`review`), rewrites issues on their template (`adopt`),
  pushes the current branch and opens or updates its pull request (`pr`), merges it,
  deletes its branch on origin and pulls the main checkout (`merge`).
- The skills also have Claude run `gh` and `git` directly: commits, the CI's checks,
  as each skill says. `issue-ideate` has it search the web for comparable projects.
- **Pre-approves** only these command lines: `pacenotes labels`, `next …`, `show …`,
  `search …`, `template …` and `section …` to read; `set …`, `check …`,
  `section … --fill …`, `refinement …`, `ac …` and `review …`, which change one
  issue's labels, readiness boxes, sections, refinement comment, acceptance criteria
  or review comment. `pr` and `merge` always ask.
- **Stores** nothing on the machine: the state is the issues on GitHub.
- No hook, no network request of its own beyond `gh`.
