# CLI

```
pacenotes [--version] COMMAND …
```

The commands that reach GitHub take `--repo OWNER/NAME` (default: the repository `gh`
finds from the current directory) and go through `gh`, with your login. Those that
change something show what they would do and wait for `--apply`, unless they change a
single issue as asked (`new`, `set`, `check`, `section --fill`).

## Setting a repository up

```
pacenotes setup [--lang LANG] [--apply [--adopt] [--force] [--no-commit]]
```

Everything at once: `labels`, `templates` (committed), and with `--adopt` the open
issues rewritten by `adopt --all`. Without `--apply`, the plan of all three.

```
pacenotes labels [--apply]
```

pacenotes' [labels](labels.md): `+` to create, `~` whose color or description differs.
The repository's other labels are kept.

```
pacenotes templates [--lang LANG] [--apply [--force] [--commit]]
```

pacenotes' [templates](templates.md) in `LANG` (`en` by default) against the
checkout's `.github/ISSUE_TEMPLATE/`: `+` to write, `=` up to date, `~` differs
(customized, or another language; overwritten with `--force` only). `--commit` commits
the templates written, and only them.

```
pacenotes adopt (NUMBER… | --all) [--lang LANG] [--kind {feature,bug,tech}] [--apply]
```

Rewrites issues on the template of their kind (their `bug`, `enhancement` → feature
or `tech` label, else GitHub's `documentation` → tech; or `--kind`), adding the kind's
label when missing, their text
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

Sets labels, each replacing the issue's other label of its group. `--kind` takes the
template's name and sets its label (`feature` → `enhancement`). `--status none`
removes the status. `--status ready` refuses while a readiness box is unticked, unless
`--force`.

```
pacenotes check NUMBER (BOX… | --all) [--uncheck]
```

Ticks (or unticks) readiness boxes by their id (`context`, `specs`, `description`,
`acceptance`, `out_of_scope`, `questions`), and says which are left.

```
pacenotes section NUMBER [ID] [--fill ID=FILE]…
```

An issue's template sections, found by their anchors: without `ID`, each one and how
far it is filled (`filled`, `empty`, or the boxes ticked); with `ID`, its content;
with `--fill`, replaces the sections named, the rest of the body as it is, in one edit.

## In Claude Code

| Skill | Runs |
|---|---|
| `issue-new` | `labels`, `template`, `new` |
| `issue-next` | `next`, `labels` |
| `issue-refine` | `section`, `check`, `set`, `adopt` |
| `issue-setup` | `setup` |
| `issue-ship` | `set`, `next`, `section` |
