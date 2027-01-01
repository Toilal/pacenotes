# pacenotes

**Your repository's issues, as the notes Claude Code drives by.**

In a rally, the co-driver reads the pace notes and the driver takes each bend as they
say. pacenotes gives Claude Code the same notes: the repository's issues, on GitHub or
GitLab, or as Markdown files in the repository itself, with no issue tracker. An
issue's description is the spec of a piece of work, with what was decided, its labels say
what it is and where it stands, and one comment on its pull request keeps how the work
was reviewed. Nineteen skills read and write them:

| Skill | What it does |
|---|---|
| `/pacenotes:setup` | sets a repository up: the labels, the issue and pull request templates in your language, the open issues brought to them |
| `/pacenotes:ideate` | looks for ideas with you, from a theme, a problem or nothing, digs into the ones you keep and opens their issues |
| `/pacenotes:audit` | reads the project for what is fragile or wrong, on technical axes (architecture, reliability, maintainability, tests, dependencies, security) and functional ones (consistency between features, the domain model, the interface), one agent per axis on a top-tier model, groups the findings that belong together, and opens an issue for each group you keep |
| `/pacenotes:new` | opens an issue from a bug, an idea or the conversation, labelled, with a spec body |
| `/pacenotes:card` | shows an issue on one screen: why, what changes, what stays, the criteria, what is left to decide |
| `/pacenotes:refine` | reads the code, settles what the issue leaves open, writes it into its description and has you validate it |
| `/pacenotes:prototype` | settles a technical point reading the code does not, with throwaway code in a folder git ignores, and gives back what it found as a fact |
| `/pacenotes:next` | picks the next issue to work on: refined first, then by priority, bugs first, smaller first |
| `/pacenotes:autopilot` | runs issues all the way without stopping, from refining to merging: the questions of their refinements that are not evident first, then several at once, each in a worktree of its own |
| `/pacenotes:deliver` | takes a ready issue to its merge, through the four skills below |
| `/pacenotes:implement` | builds an issue in a worktree, or in the checkout if you say so, with its tests, and opens its draft pull request, described from the first commit |
| `/pacenotes:review` | reviews the branch and fixes what is found, in a loop: each pass is Claude Code's native review, then a fresh reviewer who checks and sorts its findings, all in one comment of the pull request |
| `/pacenotes:verify` | proves each acceptance criterion from the branch and records the proof on the issue |
| `/pacenotes:preview` | starts the application on the issue's branch, opens it where the change shows, lists what to check by hand and records the criteria you confirm |
| `/pacenotes:update` | brings the branch of an issue, or of a pull request (`--pr 12`), up to date with the default branch: rebase or merge as the history does, the conflicts resolved and their code reviewed, pushed, checks green |
| `/pacenotes:merge` | lands the pull request: branch up to date through `update`, the acceptance, review and up-to-date gates, merge, cleanup |
| `/pacenotes:fork-integrate` | on a fork, offers to update those of your open pull requests that conflict with the project, then rebuilds the branch that gathers them all, with those you keep on the fork alone and those of others you accepted: conflicts resolved once, tests run, then the branch replaced |
| `/pacenotes:fork-follow` | on a fork, lists what waits on you across your pull requests, issues and GitHub Discussions on the project, maintainers first: comments, reviews, failing checks, conflicts; proposes the changes, drafts the replies and posts only those you approve |
| `/pacenotes:prerelease` | before a release, reviews everything merged since the last one as one change: what could break in production once it runs together, the criteria to check once deployed, whether the changelog tells what ships; opens an issue for each finding you keep and gives a verdict |

Issues (feature, bug, technical task) and pull requests are written from templates in 14
languages, English by default, whose sections carry invisible anchors the skills fill
in; copy them into your repository to customize them
([docs/templates.md](https://github.com/Toilal/pacenotes/blob/main/docs/templates.md)).

Claude picks them from plain requests too: *"what should I work on next?"*, *"open an
issue for this bug"*, *"autopilot #12 and #13"*.

With Claude Code's advisor on (`/advisor`), the skills consult it at the three decisions
that cost the most when wrong: the spec, the approach, the fix of a serious finding. Each
call reads the whole conversation again, uncached, so it costs more late in a long
autopilot; `advisor: false` in the configuration stops the skills asking for it.

In a repository set up with pacenotes, each turn where Claude worked ends with three
lines, in your language: what is still running, what comes next, and what it waits for
from you ([docs/configuration.md](https://github.com/Toilal/pacenotes/blob/main/docs/configuration.md)
turns them off).

A small project can do with less: its configuration can turn acceptance criteria off, and
lighten the review or turn it off, for the whole team
([the gates](https://github.com/Toilal/pacenotes/blob/main/docs/configuration.md#the-gates)).

## Install

From Claude Code:

```
/plugin install pacenotes --marketplace Toilal/pacenotes
```

From Codex, whose skills are the same, worded for it, from the last release (`@main`):

```
codex plugin marketplace add Toilal/pacenotes@main
codex plugin add pacenotes@pacenotes
```

An issue started in one can be finished in the other: its state is on the issue.

It needs, logged in, the [GitHub CLI](https://cli.github.com) 2.94 or newer
(`gh auth login`) for a repository on GitHub, or the
[GitLab CLI](https://gitlab.com/gitlab-org/cli) (`glab auth login`) for a project on
GitLab, and [uv](https://docs.astral.sh/uv/getting-started/installation/) 0.5.17 or newer,
which runs its Python code: at the first run, uv downloads Python 3.12 or newer if the
machine has none, and the libraries the plugin asks for, and keeps them in its own
folders (`uv cache dir`, `uv python dir`); the runs after it need no network. Then, in
a repository, run `/pacenotes:setup`
(or ask Claude *"set up pacenotes"*): it creates the labels, installs the
templates in the language you pick and labels the open issues, asking before each
change. The labels and what each means are in
[docs/labels.md](https://github.com/Toilal/pacenotes/blob/main/docs/labels.md).

To contribute to a project that is not yours, add it as the `upstream` remote of your
fork's checkout: there is nothing to set up. What upstream does not take of pacenotes
(labels, refined text, reviews) is kept on a branch of your fork, and so is its
configuration, set with `pacenotes fork set`. `/pacenotes:deliver 12 local` keeps the whole
change on your fork, until you publish it, and `/pacenotes:new local` opens an issue that
only your fork has. A project that does not
use pacenotes sees none of it but the acceptance criteria, written in its own issue when
you may edit it
([docs/cli.md](https://github.com/Toilal/pacenotes/blob/main/docs/cli.md#contributing-to-another-project)).

What pacenotes does by default, such as how deep each review goes, can be set in a YAML
file, for yourself or for a repository: see
[docs/configuration.md](https://github.com/Toilal/pacenotes/blob/main/docs/configuration.md).

The CLI also installs on its own: `uv tool install pacenotes` (or
`pipx install pacenotes`); see
[docs/cli.md](https://github.com/Toilal/pacenotes/blob/main/docs/cli.md).

## License

MIT
