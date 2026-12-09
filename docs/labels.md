# Labels

pacenotes keeps the state of the work in the issues' labels. `pacenotes labels`
compares a repository's labels with these; `pacenotes labels --apply` (or
`pacenotes setup --apply`) creates the missing ones and updates the ones whose color or description differ. A repository's
other labels (`area:*` and the like) are kept, and the skills use them.

| Group | Labels | Meaning |
|---|---|---|
| Kind | `type:feature`, `type:bug`, `type:tech` | what kind of work it is, one per issue: its [template](templates.md). GitHub's default `bug`, `enhancement` and `documentation` are left alone, read only to pick the template of an issue without a `type:*` |
| Priority | `P1`, `P2`, `P3` | now, next, later |
| Size | `size:XS`, `size:S`, `size:M`, `size:L`, `size:XL` | how much the change is, not how long it takes: [sizing](#sizing) |
| Status | `status:refine`, `status:ready`, `status:doing`, `status:blocked` | where the issue stands |

## Sizing

A size says what the change is, not how long it takes: time depends on who does the
work. Judge three things the refined issue shows, and take **the largest**:

- **scope**: how many places the change touches (its files and entry points);
- **uncertainty**: how many decisions were open, how much is unknown;
- **risk**: a data migration, a public interface or a compatibility to keep, security.

| Size | Scope | Uncertainty | Risk |
|---|---|---|---|
| `XS` | one spot (a value, a line, a label) | none | none |
| `S` | one module or component | a clear behaviour, nothing to settle | local |
| `M` | several modules of one layer, or a feature across two layers | a few points settled while refining | moderate, covered by tests |
| `L` | several layers (data, API, screens), or a public interface | several design decisions | a migration, a compatibility to keep |
| `XL` | too much for one reviewable pull request | too many unknowns to commit to | split it before building |

A one-line change inside a data migration is not `XS`.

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

`ready` before `refine`; then `P1`, `P2`, `P3`, none; bugs first; `size:XS`, `S`, `M`, `L`, `XL`,
none; the oldest first. `doing` and `blocked` issues are listed apart.
