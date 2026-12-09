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

## `templates`

```
pacenotes templates [--lang LANG] [--apply [--force]]
```

Compares the repository's `.github/ISSUE_TEMPLATE/` with pacenotes'
[templates](templates.md) in `LANG` (`en` by default): `+` for one to write, `=` for one
up to date, `~` for one that differs (customized, or in another language). `--apply`
writes the missing ones, `--force` also overwrites those that differ. The repository's
other templates are left alone. It works on the checkout of the current directory.

## `template`

```
pacenotes template {feature,bug,tech} [--lang LANG] [--output FILE]
```

The body of a new issue of that kind: the repository's own template (in the current
checkout's `.github/ISSUE_TEMPLATE/`, any file carrying
`<!-- pacenotes:template KIND -->`), else pacenotes' in `LANG` (`en` by default),
without its front matter. On stderr: where it came from and the labels it sets.

## `section`

```
pacenotes section NUMBER [ID] [--set FILE]
```

An issue's template sections, found by their anchors: without `ID`, each one and how
far it is filled (`filled`, `empty`, or the boxes ticked); with `ID`, its content; with
`--set`, replaces that content with `FILE`'s, leaving the rest of the body as it is.

## In Claude Code

| Skill | Runs |
|---|---|
| `issue-new` | `labels`, `template` |
| `issue-refine` | `status`, `section` |
| `issue-next` | `next`, `labels`, `templates` |
| `issue-ship` | `status`, `next`, `section` |
