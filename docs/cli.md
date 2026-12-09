# CLI

```
pacenotes [--version] COMMAND [--repo OWNER/NAME] …
```

Every command works on the repository `gh` finds from the current directory, or the
one `--repo` names. It reaches GitHub only through `gh`, with your login.

## `labels`

```
pacenotes labels [--apply]
```

Compares the repository's labels with pacenotes' own ([labels](labels.md)): `+` for one
to create, `~` for one whose color or description differs. `--apply` creates and
updates them; without it, nothing changes.

## `next`

```
pacenotes next [--limit N] [--json]
```

The open issues to take, best first (5 by default), then those being built and those
blocked. `--json` prints `{"next": [...], "doing": [...], "blocked": [...]}`, each
issue with its `number`, `title`, `status`, `priority`, `kind`, `size` and `url`.

## `status`

```
pacenotes status NUMBER {refine,ready,doing,blocked,none}
```

Sets the issue's `status:*` label, removing any other; `none` removes it.

## In Claude Code

| Skill | Runs |
|---|---|
| `issue-new` | `labels` |
| `issue-refine` | `status` |
| `issue-next` | `next`, `labels` |
| `issue-ship` | `status`, `next` |
