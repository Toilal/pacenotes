# Labels

pacenotes keeps the state of the work in the issues' labels. `pacenotes labels`
compares a repository's labels with these; `pacenotes labels --apply` (or
`pacenotes setup --apply`) creates the missing ones and updates the ones whose color or description differ. A repository's
other labels (`area:*` and the like) are kept, and the skills use them.

| Group | Labels | Meaning |
|---|---|---|
| Kind | `bug`, `enhancement`, `robustness`, `tooling`, `documentation` | what kind of work it is, one per issue |
| Priority | `P1`, `P2`, `P3` | now, next, later |
| Size | `size:S`, `size:M`, `size:L` | a few hours, about a day, several days (consider splitting it) |
| Status | `status:refine`, `status:ready`, `status:doing`, `status:blocked` | where the issue stands |

## The life of an issue

```
issue-new ──► status:refine ──issue-refine──► status:ready ──issue-ship──► status:doing ──merge──► closed
                                                                               │
                                                                               └──► status:blocked
```

- An open issue without a status counts as `refine`.
- `status:ready`: refined, the refinement posted as a comment and validated.
- `status:doing`: a worktree and a draft pull request are on it.
- A merged pull request closes the issue (`Closes #N`), and its status is removed.

## The order of `pacenotes next`

`ready` before `refine`; then `P1`, `P2`, `P3`, none; bugs first; `size:S`, `M`, `L`,
none; the oldest first. `doing` and `blocked` issues are listed apart.
