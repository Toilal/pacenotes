# Labels

pacenotes keeps the state of the work in the issues' labels. `pacenotes labels`
compares a repository's labels with these; `pacenotes setup --apply` creates the missing
ones and updates those whose color or description differ. A repository's other labels
(`area:*` and the like) are kept, and the skills use them.

| Group | Labels | Meaning |
|---|---|---|
| Kind | `type:feature`, `type:bug`, `type:tech` | what kind of work it is, one per issue: its [template](templates.md). GitHub's default `bug`, `enhancement` and `documentation` are left alone, read only to pick the template of an issue without a `type:*` |
| Priority | `priority:high`, `priority:medium`, `priority:low` | now, next, later |
| Size | `size:XS`, `size:S`, `size:M`, `size:L`, `size:XL` | how much the change is, not how long it takes: [sizing](#sizing) |
| Status | `status:refine`, `status:ready`, `status:doing`, `status:blocked` | where the issue stands |

Pacenotes' own `P1`, `P2` and `P3`, told by their descriptions (`Priority: now`, `next`,
`later`), are other names of the priorities: read as such, and renamed by
`setup --apply`, the issues keeping them. When the new label is there already, the issues
without one get it and the old label is deleted.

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
new ──► status:refine ──refine──► status:ready ──deliver──► status:doing ──merge──► closed
                                                                │
                                                                └──► status:blocked
```

Each arrow is the skill that moves the issue on.

- Status names match regardless of case, including labels inherited from a group.
  An open issue without a status counts as `refine`.
  Pacenotes ignores other status labels such as `status:todo` when ranking issues
  and keeps them when changing or clearing its own status.
- `status:ready`: refined in its description, and validated.
- `status:doing`: a worktree and a draft pull request are on it.
- A merged pull request closes the issue (`Closes #N`), and its status is removed.
- `status:blocked` is for what is outside the issues (an answer, a third party). An
  issue that needs another one first is linked to it on GitHub (*blocked by*:
  `pacenotes set N --blocked-by OTHER`) and waits, whatever its status, until that one
  is closed. GitLab has no such link here: its blocking links are a paid plan's.

## The order of `pacenotes next`

`ready` before `refine`; then `priority:high`, `medium`, `low`, none; bugs first; `size:XS`, `S`, `M`, `L`, `XL`,
none; the oldest first. `doing` and `blocked` issues are listed apart, with those
blocked by an open issue.
