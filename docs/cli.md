# CLI

```
pacenotes [--version] COMMAND …
```

The commands that reach the host go through `gh` on GitHub and `glab` on GitLab, with
your login. The host is the one the name of the checkout's remote says (`upstream` in
[contribution mode](#contributing-to-another-project), else `origin`, else
its only remote; over SSH, its name, else the HostName `ssh -G` gives it, whichever the
CLI is logged in to first, by its login or by a token in the environment for the host
it names; logged in to neither, an alias, a name without a dot, goes by its HostName), else the [`host` key](configuration.md), else the one whose CLI alone
is logged in to it; nothing telling it, the command stops and says so, naming
`pacenotes setup --files`, as it does in a checkout with no remote and no `host` key. The `host` key is read, in a worktree, from
the main checkout's `.pacenotes/config.yaml` when it says one, else from the
worktree's: whatever the branch checked out, the issues are where the repository keeps
them. The main checkout is the repository's first worktree; in a bare clone, which has
none, the worktree on the bare repository's `HEAD` branch, else the first one listed.
With a git folder kept elsewhere (`git init --separate-git-dir`, a submodule), it is
the checkout itself, and from a linked worktree the one `core.worktree` names in that
git folder. When that key names none, as after `--separate-git-dir`, git keeps no trace
of it: a command that needs the main checkout refuses there and gives the command that
sets the key, which pacenotes never writes itself. A git folder kept elsewhere under
the name `.git` is told by its parent holding none of the files tracked.
They take
`--repo OWNER/NAME`, a GitLab project by its full path or its address (default: the
checkout's). Those that
change something show what they would do and wait for `--apply`, unless they change a
single issue as asked (`new`, `set`, `check`, `section --fill`), or
work on the current branch's pull request (`pr`, `merge`).

`--assistant codex`, given before the command, says Codex runs it, as Codex's version of
the skills does; without it, Claude Code. It changes only the models a command names
(`review`'s next steps, `config`) and how `review` says to run the native review.

Those that write (`set`, `check`, `section --fill`, `ac` marking criteria or with
`--format`, `review` with an action, `pr`, `merge`, `link`, `adopt --apply`) take
`--repo` only when it names the checkout's only remote, by its whole path or its
address; they refuse any other, and any with several remotes (which one a command
reaches without `--repo` is then its host CLI's choice), before reaching the host or
git, and reach that one as without `--repo`. `setup` takes any remote of the checkout,
where its templates go, by its whole path or its address; `new`, which no skill pre-approves, takes any, like the
commands that only read. A `FILE` a command reads (`--fill
ID=FILE`, `--body`, `--why`, `--ruled-out`, `--rule`, `review … pass|brief FILE`) is
read only inside the checkout or the temporary folder (the system's, and `/tmp`), its
symlinks resolved; any other, or one missing or not UTF-8, is refused in one line
naming the option and the path, before anything is sent or written.

## Setting a repository up

```
pacenotes setup [--lang LANG] [--map OLD=NEW]… [--files] [--apply [--adopt] [--force] [--no-commit]]
```

Everything at once, from a checkout of the repository; without `--apply`, the plan of it
all:

- with `--files`, the [issues in files](#issues-in-files), whatever the remote: the
  worktree of their branch at `.pacenotes/store/`, the lines of `.gitignore` that
  leave it and the [prototypes](#prototypes) out of git (`/.pacenotes/store/`,
  `/.pacenotes/prototype/`), and `host: files` in `.pacenotes/config.yaml` with
  `base_branch`, the branch checked out (the [configuration](configuration.md)),
  committed together unless `--no-commit`. `.gitignore` follows the rule below: left as
  it is, its lines are the user's to add (`… yours to add`), and the worktree is left
  out of git by the repository's `info/exclude` meanwhile; refused in a worktree whose main checkout's `.pacenotes/config.yaml`
  says another host, which decides for every worktree. The templates then go to
  `.pacenotes/templates/`, the change request's as `change_request.md`, and the labels
  to `.pacenotes/store/labels.yaml`;

- pacenotes' [templates](templates.md) in `LANG` (by default, the language of the
  repository's own templates, else `en`), against the checkout's
  `.github/ISSUE_TEMPLATE/` and `.github/pull_request_template.md`: `+` to write, or
  lacking only its language comment, `=` up to date (`(not committed)` when git does
  not have it committed as it is, after a commit that failed), `~` differs (customized,
  or another language; overwritten with `--force` only). A pull request template that
  is not pacenotes' is kept, even with `--force`.
  The templates written and those up to date but not committed, and only them, are
  committed, unless `--no-commit`. With them goes the line of `.gitignore` that keeps
  [prototypes](#prototypes) out of git, `/.pacenotes/prototype/`: `+` to add, `=` there
  (`(not committed)` likewise), committed alone when the templates are
  (`chore: keep pacenotes' prototypes out of git`). It is written and committed only
  when `.gitignore` is as HEAD has it, in the index and the working tree, but for
  pacenotes' own lines, that one and `/.pacenotes/store/`: staged, deleted or with
  other changes, it is left as it is, the user's to commit, the lines it lacks theirs
  to add (`~ … (left as it is: …)`).
  In a repository that [inherits](templates.md#inherited-from-an-organization-or-a-group)
  pacenotes' templates and has none of its own, none is written, each shown as
  `= NAME (from WHERE)`, `WHERE` the owner's `.github` repository or the group's
  template project, and `LANG` is by default theirs: a copy would hide them. Inherited
  ones that are not this version's say so, and that `setup --org` updates them. With a
  `--lang` other than theirs, the repository's own are written, `(hides WHERE's)`. An
  inherited pull request template counts only when the host fills new pull requests
  with it;
- one line in the repository's instructions for assistants, the first of `CLAUDE.md`,
  `.claude/CLAUDE.md`, `AGENTS.md` and `.claude/AGENTS.md` there is, else a new
  `CLAUDE.md`, in `LANG`. A `CLAUDE.md` that only imports one of these `AGENTS.md`
  (`@AGENTS.md`) is passed over for it, so that every assistant reads the line. None is
  created next to an `AGENTS.md`: Claude Code would then stop reading it. It says
  where the [decisions](#decisions) are, and to ask before going against one. `+` to add, `=` there already: a line that ends with its
  invisible marker `<!-- pacenotes:decisions -->`, even reworded. `--apply` appends it
  after a blank line, the rest of the file unchanged, and never commits it: the file is
  yours, and may hold work of yours not committed. A file not in UTF-8 is left as
  it is. With [`decisions: false`](configuration.md#keys), none is added, and one there
  already is left, said to be of no use any more and yours to delete;
- pacenotes' [labels](labels.md), as `labels` lists them;
- with `--map OLD=NEW` (repeatable), pacenotes' label `NEW` given to the open issues
  that carry the repository's `OLD` (its case aside), pull requests aside. They keep
  `OLD`, which stays in the repository. An issue that has a label of pacenotes of the
  same group (kind, priority, size, status) keeps it; in the order given, the first
  mapping wins. The plan says, per mapping, how many issues get the label and how many
  keep theirs. A host's default label read as a kind can be mapped too:
  `--map enhancement=type:tech` makes those issues technical tasks. A mapping without
  `=`, an `OLD` the repository lacks, a `NEW` that is not pacenotes', or one `OLD`
  mapped twice in a group, is refused before anything changes, and so is an `OLD` that is
  one of pacenotes' labels under an old name, which `setup` renames;
- the open issues, rewritten by `adopt --all` with `--adopt` only, after the mappings:
  an issue a mapping gives its kind is rewritten in the same run.

### A whole organization

```
pacenotes setup --org [--lang LANG] [--only NAME… | --except NAME…] [--apply [--force]]
```

The organization that owns the checkout's repository at once; without
`--apply`, the plan of it all. It does the labels and the templates, nothing else:
rewriting the open issues, mapping a repository's own labels and the line in each
`CLAUDE.md` or `AGENTS.md` stay with `setup` in each repository's checkout, so
`--adopt`, `--map`, `--no-commit` and `--files` are refused with `--org`.

- The repositories: all those the user can see, but the archived ones and the forks
  (`Left out, …`) and the organization's `.github`; `--only` and `--except` choose
  among them by name, and one that is not there is refused before anything is read.
- pacenotes' templates, in `LANG` (by default, that of pacenotes' templates already in
  `.github`, else the checkout's repository's), against those of the organization's
  `.github` repository, every repository's without templates of its own: `+`, `=` and
  `~` as above, a pull request template that is not pacenotes' kept. `--apply`
  proposes them by a pull request there, from the branch
  `pacenotes-templates`, committed without cloning anything; one still open is updated,
  not opened again, and the same files make no commit. The templates apply once it is
  merged, which `setup` leaves to the organization. A `.github` missing is shown
  `+ ORG/.github, public` and `--apply` creates it, public, as GitHub shares only a
  public one; a private one reaches no repository: the plan says so, writes nothing
  there, and leaves its visibility as it is.
- The repositories whose own issue templates or pull request template hide the
  organization's, named.
- pacenotes' labels in each repository, as `labels` would show only those to change,
  `= N of pacenotes' … labels already there` for the rest.
- The labels to enter as the organization's default ones, for the repositories to
  come, with their color and description and the page to enter them on: GitHub has no
  API for them. Otherwise `setup --org` run again catches a new repository up.
- The rights missing, each `! WHERE: what`: pushing to a repository, to create its
  labels; pushing to `.github`; creating a public repository, when `.github` is
  missing. With `--apply`, one missing refuses before any change.

On GitLab, the group that owns the checkout's project, its subgroups included, the same
way, but for what GitLab shares otherwise:

- The projects: those of the group and its subgroups the user can see, but the archived
  ones and the forks; `--only` and `--except` name them by their path within the group
  (`app`, `tools/cli`).
- pacenotes' labels once, in the group (`Labels, in GROUP, for all its repositories`),
  which its projects and subgroups have, and the projects to come: no label is created
  in a project, and nothing is to enter for those to come. A label an ancestor group
  has counts as there. A project's own label of the same name is kept, the plan naming
  it with the project's labels page, where it can be promoted to the group's.
- pacenotes' templates in the group's template project, its own or its closest
  ancestor's, by a merge request from the branch `pacenotes-templates`, as on GitHub,
  and the projects whose own templates hide them named. Without a template project, the
  templates go to each project chosen, each by a merge request of its own; none is
  created nor set.
- The rights missing: Reporter or more in the group, to create its labels; Developer or
  more where the templates go.

Once the changes have started, a repository failing leaves the others done: the end
names each failure and the command to run again, `--only` the repositories that failed.
A repository that belongs to a person is refused, as there is no organization; with
the issues in files, `--org` is refused before anything is read.

```
pacenotes labels
```

pacenotes' [labels](labels.md) and what each means: `+` to create, or to rename
from an old name, `~` whose color or description differs, `=` up to date, or
`(inherited)` when the repository has it from its group on GitLab, left as the group
holds it: never created, updated, renamed nor merged in the project, which renames
only the old names it holds itself (the group's are `setup --org`'s). A label of the
project under its old name or in another case is merged into it: its issues get the
inherited label, unless they have one of pacenotes' of its group, then it is deleted.
The
repository's other labels are listed after them. It changes nothing: `setup --apply`
does.

```
pacenotes adopt (NUMBER… | --all) [--lang LANG] [--kind {feature,bug,tech}] [--apply]
```

Rewrites issues on the template of their kind (their `type:*` label, else GitHub's default
`bug`, `enhancement` → feature or `documentation` → tech; or `--kind`), adding the
`type:*` label when missing, their text
kept, quoted, in the context section, and shows the language each is then said to be in
(`--lang` to give it); adds `status:refine` to those without a status.
Issues already on a template are left alone, those without a kind label listed.


## Issues in files

With `host: files` in the repository's `.pacenotes/config.yaml` (`setup --files`
writes it), the issues are Markdown files, with no issue tracker, whatever the remote:

```
.pacenotes/
  config.yaml          host: files
  templates/           the issue templates, and the change request's
  store/               the worktree of the branch pacenotes
    store.yaml         holds: issues
    labels.yaml
    issues/
      12-trips-on-the-map.md
    changes/
      13/
        change.md      the change request of a branch, closing #12
        1.md           its review
```

- **One copy**: the issues are on a branch of their own, `pacenotes`, with no
  history in common with the code, checked out as a worktree at `.pacenotes/store/` of
  the main checkout. Every worktree of the repository reads and writes that copy, so an
  issue set to `doing` in one is `doing` everywhere. Your ignore rules do not keep a
  change there from being committed. The code's branches leave the
  folder out (`.gitignore`, else the repository's `info/exclude` while `setup` leaves
  `.gitignore` to the user): none carries the issues, and they never conflict at a
  merge. Found in the git folder instead, when that one is kept elsewhere, they are not
  moved: the command refuses and gives the `git worktree move` that brings them back.
- **A branch that says what it holds**: a fork's [notes](#the-forks-notes) are on a
  branch of the same name. `store.yaml`, written with the first commit, tells them
  apart: `holds: issues`, or `holds: notes`. A branch `pacenotes` that holds the other,
  or has no such file, here or, when there is none here, on `origin` as last fetched, is
  left as it is: the command stops, says what it found and asks you to rename it.
- **An issue** is one file, `issues/<number>-<words>.md`, readable and editable by hand:
  a YAML front matter (`number`, `title`, `state` `open` or `closed`, `labels`,
  `waits_on` issue numbers, `created`, `updated`, and once closed `closed`), then its
  body, as on any host: the same templates, anchors and criteria. The file is found by its number:
  the words are for the reader, and may be renamed. A new issue takes the number after
  the highest one ever given on the branch, including deleted issues and change
  requests. If Git cannot read that history, creation of either stops before
  writing a file. An issue has no comments.
- **Each change is one commit** of the branch `pacenotes`, touching only what
  changed; the code's branch and its index are left alone, and the repository's git
  hooks, which are its code's, do not run there. Its subject names the number without
  `#`, `issue 1: opened, Trips`, `change request 2: merged (squash)`: pushed to a host
  of issues, `#N` would link the commit to that host's own issue N. pacenotes never
  pushes it: push it to share the issues, or keep them to yourself.
- **Writers take turns**: two commands writing at once, as two runs of the autopilot,
  take a lock in git's folder, so no number is given twice; each file is written whole,
  aside then renamed. Under that lock, writers and setup verify that the existing
  `.pacenotes/store/` is the root of a worktree of this repository on `pacenotes`.
  On a mismatch, save any changes and restore the correct worktree before retrying.
- **A change is written and committed as one step**: when its writing or its commit
  fails (an `index.lock` left by another git, a full disk), each file it touched gets
  back what it held, one it created removed and one it deleted written again, what it
  staged is unstaged when git allows it, and the command fails saying nothing is
  changed: run again, it does the change. Only a file that cannot be put back is named,
  left as the change wrote it.
- **A file that cannot be read** (its front matter broken, a number given to two files,
  a name without one) is named, and the command changes nothing.
- **No links**: a reference to the code, a test or a commit stays as it was written.
- **A branch is its change request**: `pr` records it in `changes/<number>/change.md`,
  its number from the issues' sequence, as GitHub numbers pull requests: a front matter
  (`number`, `title`, `branch`, `base`, `state` `open`, `closed` or `merged`, `draft`,
  `closes` issue numbers, `created`, `updated`, once merged `merged_at`), then its
  description. Open requests take their closing issues from the current description,
  even after a manual edit. If the set changes after validation, run `merge` again to
  check the new set before recording the merge. Merged requests retain the recorded
  list. Each comment kept on it, as the [review](#shipping), is a file beside it,
  `1.md`, `2.md`…, its `author` and `created` in a front matter. Commands read and write
  them as they would a pull request.
- **Merged by git**: `merge` keeps its gates, then merges the branch into its base by the
  repository's method, chosen from the base's history (`squash` commits the subject of
  the branch's first commit, which the repository's hooks passed already, then
  `(change request N)`; `merge` a merge commit, `Merge branch 'BRANCH'`; `rebase`
  fast-forwards the base), with the code's hooks. What it adds to the commit names no
  number as `#N`, which the remote's host would read as one of its own: the subject's
  suffix, and the description without its lines closing issues, which the merge closes
  itself; the description's sections and the branch's commit subjects stay as
  written. Git looks up the source branch locally first.
  Without a local branch, it fetches that branch from origin and merges the
  fetched commit. A failed fetch stops the merge even if a cached copy exists.
  A tag with the same name never substitutes for the branch. If the source or base
  changes after the behind check, run the merge command again to check both tips.
  The base checkout must have no uncommitted changes to tracked files.
  If absent, a temporary checkout is made for it. Local merges run one at a time
  across worktrees of the repository, from reading the request through recording.
  Every issue, the change request and the default branch are read first. Without a
  remote the merge runs in the base checkout. Pacenotes checks incoming paths
  first and refuses to overwrite ignored files. When the branches have diverged
  or the base has merge options, it previews the merge in a temporary worktree
  without running hooks. The actual merge uses the base checkout's hooks and
  configuration. Pacenotes rechecks the base immediately before invoking Git.
  Keep the base checkout idle during the merge. Other Git processes do not
  share the Pacenotes lock and can change HEAD after this final check.
  A custom merge driver that depends on checkout-local files can
  prevent the preview from completing. Avoid concurrent edits during a merge,
  since files created after the check can still be overwritten.
  With an origin, the local base must
  match the fetched branch or be its ancestor. If it is ahead or has diverged,
  save the unpublished commits and reconcile the branches before retrying.
  Git builds from the fetched commit and pushes
  the merge in a separate detached worktree, then fast-forwards the base checkout.
  A refused push leaves that checkout untouched. If its branch or commit changes
  during the push, inspect the reported conflict before retrying. Temporary
  worktrees are removed afterwards. If installing a published merge fails and
  recovery moves files aside, the error lists each private recovery folder. Look for
  `pacenotes-recovery-*` in the common Git directory or beside the checkout.
  On other mounts Git ignores the private `.pacenotes-recovery-*/files` location
  inside the affected directory. Each location preserves relative paths and
  later writes by editors with files still open. Close those editors and recover
  any edits you need before removing the listed recovery folders (including
  the enclosing `.pacenotes-recovery-*` directory for ignored locations).
  If the filesystem supports neither hard links nor exclusive rename,
  Git installs filtered files directly. After an interruption, recovery leaves
  ambiguous files in place. If recovery cannot finish, the error maps each
  backed-up path to its numbered original inside a private
  `pacenotes-originals-*` folder in the system temporary directory. Recover
  those bytes before temporary storage is cleared, then remove the folder.
  The change request is marked `merged` and
  issues closed only once the base and any origin both hold the merge.
  The merge-commit method explicitly commits even when the branch sets
  `mergeOptions = --no-commit`. After a merge commit or fast-forward, the
  resulting history must contain the source commit before recording the merge.
  A record that cannot be committed says the base holds the merge
  and the change request is not recorded. Run again, `merge` goes on from where it stopped: a base
  that holds the merge already (the current branch tip is in it, or a commit of its own ends with
  `(change request N)` and the branch has its files, or those of the base it took in
  since, or gives them once merged where that commit was made) is not merged again, whatever the method, nor counted behind, and a squash
  that would add nothing commits nothing; it is pushed, then recorded.
- **No checks**: the files run no CI; `checks` says so and succeeds: the tests run where
  the change is built.
- **With or without a remote**: with an `origin`, `pr` pushes the branch, `merge` brings
  the base up to date from it first, then pushes it and deletes the branch there.
  Without one, no fetch, push or pull is needed.
- **No comments on issues**: a comment goes on a change request only.

## Contributing to another project

A checkout with a remote named `upstream`, another repository of the same host than
`origin`, is in contribution mode: `upstream` is the project changes are proposed to,
`origin` the fork the branches are pushed to. `contribution.enabled: false`
([configuration](configuration.md#keys)) turns it off, and so does `host: files`. The
fork's configuration is [kept with its notes](#the-forks-configuration), off the
project's code.

- Issues, pull requests, settings and checks are upstream's. The host's CLI is given
  upstream by name, whichever remote it would choose.
- `start`, `base`, `pr`, `review`, `merge` and `prerelease` take the base branch, and
  the tags, from upstream. `start` also leaves from the integration branch.
- `pr` pushes to `origin` and opens the pull request on upstream, from the fork. Only a
  pull request from that fork is taken for the branch's.
- `pr` refuses, before it pushes, the integration branch
  (`contribution.integration`), which gathers every open pull request, and a branch
  that holds one of its merges: it would propose the others' work with its own. It
  refuses too the fork's own branch (`contribution.branch`) and a branch that holds one of
  its commits, here or on `origin` as last read, and names them: they are kept off
  upstream. A commit is told by its sha, so that one taken with `git cherry-pick` onto a
  branch from upstream is proposed; those already in an open pull request of yours are
  not counted. A branch that has a [local pull request](#local-pull-requests), or holds a
  commit of one, is refused too.
- A change that needs the code of an open pull request of yours starts from its branch,
  one that needs several from a [base branch](#a-change-built-on-several-pull-requests).
- `merge` stops before changing anything when you may not merge there. Once upstream
  has merged the pull request, it cleans up as usual.
- `pr NUMBER --ready` marks the pull request ready once it passes the
  [gates](configuration.md#the-gates) a merge checks. `deliver` and `autopilot` go no
  further, but for the integration branch.
- `setup` needs nothing here: it says what the mode does, and writes nothing whatever
  its options.
- `integrate` rebuilds the integration branch, below; `pr` says when a push left it
  behind.
- `follow` lists what waits on you upstream, and `reply` answers there, below.
- `branch`, `pr` and `checks` take the number of a pull request of yours that closes no
  issue with [`--pr`](#shipping), so that the `update` skill repairs one that conflicts.

### The integration branch

```
pacenotes integrate [--accept N@COMMIT | --accept local-N@COMMIT ...]
pacenotes integrate --continue | --skip N | --skip local-N | --abort
pacenotes integrate --push
pacenotes integrate --move-default COMMIT
```

Rebuilds the branch `contribution.integration` names (`integration`), to use every open
pull request at once: upstream's default branch, then one merge commit for each pull
request, `Merge BRANCH (#N) into integration`, upstream's then the
[local ones](#local-pull-requests), lowest number first, a stacked one after
the one it is based on, then the fork's own branch (`contribution.branch`, `fork`) when
it exists. The branch is generated: never commit to it, what the fork keeps goes to a
local pull request, its configuration [with its notes](#the-forks-configuration). The pull requests are yours, drafts included, plus those of
`contribution.include`, less those of `contribution.exclude`. One merged or closed
leaves at the next build. Out of contribution mode, the command says so and changes
nothing.

One left out by `contribution.exclude` or `--skip` leaves out those stacked on it: those
that target its branch or have its commits, rebased or amended since or not, which the
author and the second they were written at tell. The command says which, and one that
only happens to be written at the same second is told apart by
`git commit --amend --date=now`. When two share commits and nothing tells which is based on the other, as
after a new push to both, the commits you wrote are taken as those of your pull request,
or of the first opened of yours: it goes in, and a line says so.

- **Code you did not write** goes in only at a commit you accepted, given by its full
  sha: `--accept N@COMMIT`. That commit is read back from its merge at the next builds.
  - Someone else's pull request: new commits, or one never accepted, are shown with the
    command to read them; meanwhile the accepted one stays in, or the pull request out.
  - Yours goes in as it is when each of its commits that upstream's default branch lacks
    is one you accepted, with that pull request or another, or one of yours: its author
    and its committer are addresses of git's `user.email`. Else it is left out whole, and
    shown the same way: one built on someone else's, or on another branch of upstream
    ahead of its default one, one where you rebased a commit you accepted, one with a
    commit made on the host's site, or by a maintainer over yours. git does not prove
    who made a commit: read what you take from others.
- **The build** happens in a worktree under `.pacenotes/integrate/` of the main checkout,
  which `info/exclude` keeps out of git, with none of the repository's hooks. No branch
  checked out is touched. On a conflict, the command stops, prints the files and exits
  with 1: resolve them there, `git add` or `git rm` them, then `--continue`. `--skip N`
  leaves that pull request out, `--abort` drops the build. There is one build at a time:
  a finished one, maybe being tested, is replaced only by the answer of `--accept`, by a
  commit made on the fork's own branch or on a local pull request, opened or closed
  since or not, or once the branch it was to replace has moved,
  else `--push` or `--abort` comes first. The one that replaces it is made in a worktree
  beside it: the finished one stays, to be pushed, until the new one is finished or
  stopped at a conflict, and when it fails. A build cut short after a conflict was
  resolved goes on with `--continue`.
- **A conflict resolved once** is not asked again, a file deleted on one side and an edit
  beside the conflict included. All of it is learnt from the merges of the branch as it
  is, so a new clone knows it too, and of the finished build a new one replaces;
  `git rerere` neither gives nor keeps any of it. `--abort` forgets what was resolved in
  that build.
- **An edit that cannot be replayed** is asked again: when git merges alone a file an
  earlier merge had deleted, or changed and it is binary or a submodule, the file is put
  in conflict and listed with what that merge had done. `--continue` waits until `git add`
  or `git rm` settles it, for git's version too.
- **`--skip N` keeps what is resolved**: stopped at a conflict with files already resolved
  or changed, it refuses and names them. Finish that merge and `--continue`, then skip,
  which replays it; or drop them with the `git reset` it gives.
- **To resolve again** a conflict already pushed, push a build with the pull request in
  `contribution.exclude`, then one without.
- **`--push`** replaces the branch by what was built, on `origin` then here, once you
  tested it in that worktree. It is refused, the branch unchanged, when someone pushed to
  it since the build started. A checkout of the branch with changes pending is not moved,
  and the command says so.
- **Nothing is lost**: a commit of the branch found neither upstream, nor in a pull
  request, local or not, nor on the fork's own branch, by its sha or by the same change, stops the
  rebuild and is named. So does a merge made by hand that changes more than what it
  merges.
- **Nothing changed** since the last build: nothing is built nor pushed. A pull request
  left out by `--skip` counts as unchanged until something else is: the last merge says
  so, and a build left with none forgets it.
- **The fork's default branch** is fast-forwarded to upstream's, here and on `origin`. One
  that holds commits upstream lacks is left as it is, and said. `--move-default COMMIT`,
  with the commit it is at, creates the integration branch from it when there is none,
  then resets it to upstream's.

Without an `upstream` remote, none of this applies.

### Local pull requests

```
pacenotes set NUMBER --local | --no-local
pacenotes pr [NUMBER] --local [--title TITLE] [--body FILE | --fill ID=FILE]
pacenotes pr [NUMBER] --publish [--title TITLE] [--body FILE | --fill ID=FILE]
```

A change kept from upstream, until it is ready or for good, is an open pull request of
yours in the fork's own repository, from one of its branches. It is as public as the
fork, but upstream is told nothing of it. It is written `local-3`, as the fork numbers its
pull requests apart from upstream's.

- **`integrate`** takes each one in as it does those open upstream, by the same rules:
  `Merge BRANCH (local-3) into integration`, stacked ones after what they are based on,
  whichever of the two is local; `--accept local-3@COMMIT`, `--skip local-3` and
  `contribution.exclude: [12, local-3]` name it. A branch open in both places goes in
  once, as upstream's; one that gathers others, as the integration branch, is none of
  them. When the fork's pull requests cannot be read, nothing is built.
- **`pr --local`** pushes the branch and opens it, as a draft against the fork's default
  branch, or updates its title and description when given. With `NUMBER`, the issue is
  marked as [kept on the fork](#an-issue-kept-on-the-fork), and gives the title and the
  template. A text that names an issue or a pull
  request of upstream, as `OWNER/REPO#N` or by its link, is refused, as the host would
  show the mention there; so is the message of a commit about to be pushed. The fork's default branch is first fast-forwarded to
  upstream's, so that the diff holds the change alone; one that holds commits upstream
  lacks is left as it is, and said.
- **`pr --publish`** proposes its branch upstream, as `pr NUMBER` does, with the title and
  the description given, else its own, then closes it. It stays open when upstream's
  cannot be opened; run again, the command finishes what was cut short. One stacked on
  another that is still local is refused: publish that one first. A conflict resolved in
  the integration branch is not asked again.

#### An issue kept on the fork

`set NUMBER --local` marks an issue of upstream as kept on the fork, in its
[note](#the-forks-notes), for its work to go through the usual steps without upstream being
shown any of it. `implement`, `deliver` and `autopilot` do it when given `local`. While it
is marked:

- its labels, its text, its criteria and their proofs go to the note, even where you may
  label and edit upstream's issue;
- `pr NUMBER` opens and updates its local pull request, by the rules of a description for
  upstream, so that it can be published as it is. It closes no issue: the fork would take
  the number for one of its own. The note links the two;
- its review is a comment of that pull request, with links to the fork, whether upstream
  uses pacenotes or not. One that names an issue or a pull request of upstream by its
  address is refused, as the description is;
- `branch`, `checks`, `review` and `show` follow that pull request; `branch local-3 --pr` and
  `checks local-3 --pr` name it. A fork often runs no check: `checks --watch` says so and
  passes;
- `pr NUMBER --ready` marks it ready, once the review is clean and the criteria proved;
  `merge` refuses it.

It is refused out of contribution mode, when the fork takes no pull request, and when you
have an open pull request upstream for the issue.

`pr --publish` ends it: upstream's pull request closes the issue and is given the review,
which is not asked again for the same commits; the local one is closed, and the mark taken
off. The labels and the text stay in the note until their next change, which goes where it
usually does. `set NUMBER --no-local` takes the mark off an issue whose local pull request
is not open.

#### An issue of the fork alone

```
pacenotes new {feature,bug,tech} --local --title TITLE [--fill ID=FILE]…
pacenotes set local#3 [--title TITLE] [--close {done,turned-down,duplicate} | --reopen]
```

`new --local` opens an issue that only the fork has, for a change no issue of upstream is
about: a difference the fork keeps, or a change not to be shown yet. It is a file of the
[notes](#the-forks-notes), `issues/local-3.md`, and is written `local#3`, with the `#` of
an issue, where the pull request `local-3` has a dash: nothing ties the two, and a command
given one for the other refuses it. The names of its branch, its prototype and its
decisions take the dash, `feat-local-3-words`.

- The commands that take an issue take it, and `next`, `issues` and `search` list it with
  upstream's, after them in the last two, `--limit` aside. In JSON, its `number` is -3 and
  its `name` `local#3`.
- It is [kept on the fork](#an-issue-kept-on-the-fork) without a mark, and always:
  `--no-local` is refused. Its sections are pacenotes' even on an upstream that does not
  use it, its labels any you give, and its links go to the fork.
- It may wait on an issue of upstream, and the reverse: the notes alone say so.
- Its number is the one after the highest ever given. When another machine pushed the same
  one meanwhile, it takes the next before it is printed. Opened while `origin` cannot be
  reached, it is kept here: if another machine gives its number too, the commands say so,
  as for any [note changed on two machines](#the-forks-notes), and neither is overwritten.
- `pr local#3` opens its local pull request, or takes the one its branch has already.
- `pr local#3 --ready` closes it as done once the gates are passed: nothing merges its pull
  request, which stays open for `integrate`, and `pr` goes on pushing it. `set` closes it
  by hand, opens it again and changes its title, which an issue of upstream has its host for.
- `pr local#3 --publish` proposes its change alone, without an issue: upstream's pull
  request never names it, but for the name of its branch; a decision taken on it is
  refused there until it is taken out or given the number of an issue of upstream. The issue goes on with that one,
  for its criteria, its review and `pr local#3 --ready`, and `merge local#3` cleans up once
  upstream merged it. Should upstream close it, `pr local#3 --local` keeps the change on
  the fork again.
- `pr 45 --publish`, on its branch, proposes the change for issue 45 of upstream, opened
  for it, and closes `local#3` as done. The criteria are then those of issue 45.

### A change built on several pull requests

```
pacenotes stack NUMBER...
pacenotes stack --continue | --abort
```

A change that needs the code of pull requests 12 and 13, not stacked on one another,
starts from a base branch that gathers them, named by their numbers, lowest first:

```sh
base=$(pacenotes stack 12 13) && git switch --no-track -c feat-15-share "$base"
```

`stack` fetches, builds `stack/12-13`, upstream's default branch then a merge for the last
commit of each on `origin`, and prints its name alone on stdout, the rest on stderr. When
nothing changed, it says so and leaves the branch at the same commit.

- It is only local, and several changes can share it. `pr` refuses to propose it.
- Until upstream merges the parents, it shows their commits in the new pull request too.
  `integrate` merges that one after them.
- **A parent changed, or upstream merged it**: run it again with the same numbers. One
  merged into upstream's default branch is left out, `stack/13`, and with none left the
  base printed is `upstream/main`. The branch is built again, and the commit it was at
  printed.
- **The changes made from it** are yours to move: it prints, for each of your local
  branches, `git rebase --onto stack/13 OLD feat-15-share`, `OLD` the last merge of the
  base it was made from, then the `git branch -D` of the base branches no longer used.
  One built on another is taken onto that one, after it: run them in the order given. Two
  are named without a command, to take there by hand: one with merges made since, of
  upstream for instance, whose commits a rebase would make again, and one that shares
  commits with another branch when neither holds the other.
- **Refused**, nothing changed: someone else's pull request, one closed without being
  merged, one merged into another branch. Take it out of the numbers when the change
  does not need it any more: a base branch is replaced by the one of the same pull
  requests still open, and one proposed from the fork since goes by its new number.
- **[Local pull requests](#local-pull-requests)** are taken too, `stack 12 local-3`,
  after upstream's in the name, `stack/12-local-3`, for an [issue kept on the
  fork](#an-issue-kept-on-the-fork): `pr` refuses to propose upstream what is made from
  one. One merged in the fork's repository is refused: upstream lacks its code.
- **The build** is that of [`integrate`](#the-integration-branch), in a worktree of its own
  under `.pacenotes/stack/`, one at a time: neither touches the other's, nor the checkout.
  At a conflict, it prints the files and exits with 1: resolve them there, `git add` or
  `git rm` them, then `--continue`, or `--abort` to drop the build, the base branch left
  as it was. A conflict resolved once is not asked again, in the base that replaces it
  either.
- **Nothing is lost**: a base branch that holds commits found nowhere else is not
  replaced, nor said to be deleted, and they are named. One checked out with changes pending is not moved:
  `--continue` moves it once they are settled.

Never start from the integration branch nor from the fork's own one: both hold commits
that are not to be proposed.

### Upstream's discussions

```
pacenotes follow [--since TIME] [--json]
pacenotes reply N [--pr | --issue | --discussion] [--thread ID] --body FILE
```

`follow` changes nothing. It reads upstream's open issues and pull requests that you
opened, commented or reviewed, the pull requests of `contribution.include`, and, on
GitHub, the open Discussions that you opened, commented or replied in, and prints one
line for each thing that waits on you: its kind, who asks, how long ago, the title and
the link. It keeps nothing: what waits is worked out from the host each time.

| Kind | Waits on you |
|---|---|
| `comment` | someone else's comment after your last word on that issue or pull request; every comment when you said nothing there |
| `review` | someone else's review, the same way, until you push to the pull request when it is yours. One that only opens threads is told by them |
| `thread` | an unresolved review thread whose last word is not yours, whatever you pushed since |
| `checks` | the checks that failed on an open pull request of yours |
| `conflict` | an open pull request of yours that conflicts with its base |

- **Your last word** is your last comment or review, or a reaction of yours on someone
  else's: react to what needs no reply, and it leaves the list with all that came before
  it. Each review thread is a discussion of its own: an answer in one says nothing of the
  others, nor of the comments. The review comment pacenotes keeps is not your word.
- **A Discussion** is written `discussion #N`. Each comment with its replies is a
  conversation, told in one line: `comment` when its last word is the comment itself,
  `thread` when it is a reply. Your own comment on the Discussion answers all that was
  said there before it, as on an issue; your reply, or a reaction of yours, answers what
  came before it in that conversation alone. In a Discussion someone else opened, until
  you comment on it, only the conversations you replied in can wait on you.
- **A push** is yours when the commit or the forced push is, as the host knows them, or
  when it knows nobody by the commit's addresses. Commits someone else made again, by a
  rebase of your branch, are theirs. GitHub does not date the other pushes:
  the date of the commit stands for it, so a review that came between your commit and
  its push stays listed.
- **The order**: what those who maintain upstream ask first (who may push there, or
  belongs to its organization), then the oldest; what has no date comes last.
- **Bots** are left out: the accounts the host says are, and those whose name ends in
  `-bot`, `_bot`, `-robot` or `_robot`.
- **`--since TIME`** (`2026-01-31T09:00:00Z`) keeps what is from then on, and adds what
  was merged or closed since. What has no date is always kept: a
  conflict, checks when the host does not say when one of them ended. The last line,
  `next_since` in `--json`, gives the time to pass next: ten minutes before this pass,
  for a clock ahead of the host's or a search that lags, so what came in between is
  told twice.
- **What cannot be read** is named, the command exits with 1, and it never says then that
  nothing waits; the time to pass next stays the one given. A failed search of the
  Discussions names them so and hides nothing else; one of the issues and pull requests
  ends the command.
- `--json` gives the texts, the id of each review thread or comment to reply under
  (`thread`), whether it is a Discussion's (`discussion`) and what was merged or closed.
  What others wrote is printed without control characters.
- On GitLab, a review is an approval or a request for changes; its summary is a comment.
  The discussions you wrote on are found in what GitLab keeps of your activity, three
  years, over all its projects: a long one takes a while to read.

`reply` posts the text of FILE as it is, on issue or pull request N, or in the review
thread `--thread` names, and prints its address. It is public at once, so it is never
pre-approved. `--pr` or `--issue` says which N is where they are numbered apart, as on
GitLab, which refuses a number that is both's without it; a number that is not of the
kind said gets nothing. `--discussion` posts on GitHub's Discussion N: under the comment
`--thread` names, or the one that reply is under, else as a new comment. A comment of
another Discussion gets nothing, and GitLab, which has no Discussions of this kind,
refuses it. In a review you have not
submitted on GitHub, the reply would be seen by you alone: the command says so and fails.

Out of contribution mode, both say so and change nothing. Issues in files have no
discussion to follow: both refuse.

### The fork's notes

What upstream does not take is kept on the branch `pacenotes` of the fork, which
shares no history with its code: an issue's labels, its refined text, its criteria where
you may not edit the issue, the issues it waits on, and a pull request's review. Titles,
states and comments stay upstream's. The commands read and write as anywhere else; `show`
names the note. An [issue of the fork alone](#an-issue-of-the-fork-alone) is there whole.

- The branch is checked out at `.pacenotes/store/` of the main checkout, left out of git
  by the repository's `info/exclude`, never by a file it tracks. It is made with the
  first note, or taken from `origin` when another clone made it. When `origin` cannot be
  asked, it starts from the notes as last fetched. When it answers that it has none, as
  once they were deleted, the first change written takes nothing from that last fetch, the
  configuration in it included, and moves it to `refs/pacenotes/dropped/<short commit>`, a
  ref of this clone alone that nothing reads, fetches nor pushes. It says so, with the
  `git merge` that brings those notes back, which the next change pushes. A command that
  is refused or changes nothing leaves the last fetch where it is, its configuration in
  force.
- The notes are committed whatever your ignore rules say.
- One file per issue (`issues/N.md`) and per pull request (`pulls/N.md`), one commit per
  change, pushed to `origin` at once. A push that fails is said, the note is kept, and
  the next push takes it along; the command ends as it would have.
- Notes changed on another machine are merged. A note changed on both sides is not: the
  command says so, neither version is overwritten, and that note takes no change until
  you merge the branch in `.pacenotes/store/`. The other notes go on, unpushed until
  then. While you merge, the notes are read as last committed and none is written.
- Where git's folder cannot be written, as in a sandbox, the notes are read as they are
  here, and the command says so.
- A label kept in the notes that upstream could have had, one of its own or one of
  pacenotes' where it uses pacenotes, is said.
- `show` says that the checkout contributes (`contribution mode:`; `fork` in `--json`)
  and when upstream's text changed since the note was taken (`note` and
  `upstream_changed_since`). A note of labels alone follows upstream's text;
  one with a text of its own stays about the text it was written from.
- The notes are as public as the fork.
- The branch says `holds: notes` in its `store.yaml`. A branch `pacenotes` that holds
  [issues in files](#issues-in-files), as one copied from upstream, or that you made
  yourself, or one named `pacenotes/…`, which leaves no room for it, here or on
  `origin`, is never written to: the commands that read or write notes stop, say what
  it holds and ask you to rename it.

What goes where depends on whether upstream uses pacenotes: whether its default branch
has a `.pacenotes/config.yaml`, or a template with pacenotes' marker.

| | Upstream uses pacenotes | It does not |
|---|---|---|
| pacenotes' labels | upstream, for those it has, where you may label (triage on GitHub, Reporter on GitLab); else the notes | the notes |
| an issue's criteria, their seal and proofs | with its text | upstream's issue where you may edit it, as its author or by your rights; else the notes |
| the rest of an issue's text | upstream where you may push; else the notes | the notes |
| a new issue | on its template, `--fill` | the whole text, `new --body FILE`, and `--fill acceptance=FILE` |
| the description | on its template, `--fill` | the whole text, `pr --body FILE`, and `Closes #N` |
| the review | a comment of the pull request | the notes |
| the gates | those of upstream's configuration | those of the fork's |

On an upstream that does not use it, pacenotes writes no label of its own, no template, no
review, nothing hidden in a pull request, and no section but the acceptance criteria:

- They go in the section upstream's issue has for them (*Acceptance criteria*,
  *Definition of done*…, or that title in one of pacenotes' languages), else at its end
  under a plain heading in the issue's language, between two hidden anchors,
  `<!-- pacenotes:criteria -->` and `<!-- pacenotes:criteria-end -->`. The rest of the
  text is not touched, not even its line ends.
- The host says whether you may edit the issue, and its text is read again just before
  the criteria are written. An edit made meanwhile elsewhere in the text is kept; when the
  criteria themselves changed, nothing is written and the command says to run again.
- They are in one place at a time, which `show` tells (`criteria:`, `criteria_in` in
  `--json`). Criteria a note holds count until they next change on an issue you may edit:
  they then move to it, unless it was given others meanwhile, in which case they stay in
  the note and the command says so.
- Removed from upstream's issue, they are missing, which every command that reads the
  issue says: they are never put back by themselves.

## Working on issues

```
pacenotes next [--limit N] [--json]
pacenotes next N [N ...] [--json]
```

The open issues to take, best first (`next.limit`, 5 by default), then those being built and those
blocked. The command reads every page of the open issues before it ranks them: `--limit` and
`next.limit` only size the list shown. When a later page cannot be read, it lists the issues it read
and tells on stderr that the list is incomplete, with none to take it does not say the backlog is
empty. An issue blocked by an open one on GitHub (*blocked by*; GitLab has none here)
is never among those to take: it is listed with the blocked ones, followed by what it waits on (`waits on #2`),
until its blockers are closed. This includes work already under way. It keeps its
`doing` status and returns to the list of work being built when its last blocker
closes. Each issue in that list is followed by who holds it
(`held by:`), from Claude Code's sessions running on this machine (one file a session,
`sessions/<pid>.json` in `$CLAUDE_CONFIG_DIR`, else `~/.claude`, the current session
left out) and the folders its branch is checked out or being rebased in (`git worktree
list`, but those whose folder is gone): its
branches are those named for it as `branch` names them, else the heads of its open pull
requests. One of four answers:

- a session, by its name, its process and its folder: one works in a folder of its branch;
- `no session, left in FOLDER`: its branch is checked out here, where no session works;
- `no session here`: its branch is checked out in no folder of this machine: built on
  another, or its worktree removed;
- `cannot tell` and why: no session folder, a session file it cannot read (their format
  is Claude Code's, not a public one), Windows, or `--repo` naming another repository
  than this folder's.

`--json` prints `{"next": [...], "doing": [...], "blocked": [...]}`, with `incomplete`, the error,
when a later page could not be read; each issue with its
`number`, `title`, `status`, `priority`, `kind`, `size`, `url` and `waits_on`, its open
blockers (`#2`, `owner/repo#9` for another repository's); those in `doing` also with
`held_by`: its `answer` (`held`, `left`, `not here`, `cannot tell`), the line it is
`said` as, its `sessions` (`name`, `pid`, `cwd`), its `folders` and `why`.

Given issue numbers, the series the `autopilot` skill takes, in that order: how many of
them run at once (`autopilot.parallel`, 3 by default), then each one with when it
starts: `now`; `after` the issues of the series it waits on, until they are closed; or
`left`, and why: closed, `status:blocked`, waiting on an issue outside the series, after
one left, or waiting on each other. `--json` prints `{"parallel": 3, "series": [...]}`,
each issue with its `state`, `start`, `after` (their numbers) and `why`. Not with
`--limit`.

```
pacenotes show NUMBER [--comments {all,none}] [--json]
```

An issue in one read: its kind, priority, size, status and other labels, its language,
the open issues it waits on (`waits on #2`), its readiness boxes, the pull request that
closes it and where its review stands, who holds it when it is being built (`held by:`,
as `next` says it; `held_by` in `--json`, `null` otherwise), whether its acceptance
criteria match their seal or which changed since (`seal:`; `seal` in `--json`, empty
when the issue has none), its sections without their hints (the empty ones only named), and its comments unless
`--comments none`. An issue on no template is printed as it is.

It ends with `next:`, the skill to run now (its name, without `pacenotes:`) and why, from the first case that holds: the
issue closed, nothing; an open blocker, nothing until it is closed; `status:blocked`,
nothing; neither `status:ready` nor `status:doing`,
`refine`; no acceptance section, `refine`; `status:ready` or no review pass yet,
`implement`; the review not
clean (a finding open, a minor one included, a pass under way, fixes not reviewed again),
`review`; the acceptance holding the merge back, a criterion pending or changed since
its seal, `verify`; otherwise
`merge`. A review that cannot be read gives no skill. A gate the checkout's
[configuration](configuration.md#the-gates) turns off is never next: its line says
"turned off by the configuration", and with the review off, `implement` is next until the
issue has a pull request, your own in contribution mode. `--json` gives it as
`"next": {"skill": ..., "why": ...}`, `skill` `null` when there is none to run.

```
pacenotes branch NUMBER… [--desc WORDS] [--kind {feature,bug,tech}] [--new]
pacenotes branch NUMBER --pr
```

The name of the branch and the worktree of an issue, and nothing changed. An issue with
an open pull request goes on with its branch, whatever its name, and stderr says so (one
from a fork is refused); no other branch is read for whether its work is done. In
[contribution mode](#contributing-to-another-project), only your own pull request
counts: with none open, stderr gives the number and address of each open one that is not
yours, and your branch is named as when the issue has none. A batch
is found from its first issue. Otherwise: `<kind>-<number>-<description>`, the kind
`feat`, `bug` or `tech` (`feat-23-review-two-steps`). Several numbers: the first one,
then `batch` (`feat-23-batch-review-loop`); only the first issue is read. The
description is the words of `--desc`, else of the first issue's title, lowercase and
without accents (`œ`, `æ`, `ß`… spelled `oe`, `ae`, `ss`), any other character than an
ASCII letter or a digit separating them; the name stops at 64 characters, between two
words, down to the prefix and the number alone. With no open pull request, branches
named for the issue here or on origin as last fetched, in any kind and as a worktree's
too, are refused: whether their work goes on is the user's to tell; `--new` names a
new one when it is over, unless a branch has that name already. An issue with no
kind label is refused, with the command that gives it one, unless `--kind` tells it.

With `--pr`, NUMBER is a pull request of yours, and the name is that of its branch.
stderr says where it is checked out and what its work goes by: the open issue it closes,
when that issue's work goes on there; else the pull request alone. Either way, its branch
and its base are fetched, and stderr gives the commit the first is at on origin, and the
second by its ref, or by its commit when it is not the default branch. When origin has a
push address of its own, the branch is not fetched: it is said to be at the commit this
clone last knew there, or not to be known, with the command that reads it.
Neither the ref of the branch nor that of such a base is moved. By the pull request alone,
stderr also gives the native review to run on what the conflicts change, at the level of
`review.native.next` for a size `M`. One [`pr --pr`](#shipping) would refuse for what it
is, someone else's or closed, is refused. No other option goes with it.

stderr also lists the commits origin's branch had when this clone last read it, by a fetch
or a push, and no longer has: they were removed there, and a push of the branch is refused
rather than put them back. The command that lets an update go on once the branch here holds
none of them, or is not here, is given. With none, it lists the commits the branch has here
that origin's and its base lack: a push would publish them, or, when origin's has some too,
the two have diverged. With none, it lists those origin's has and the branch here never
held, to take in before anything else, then those it held and dropped, which the base lacks
too: a push would take them off.

A branch held by a worktree whose folder is gone, which git refuses to check out elsewhere,
is said to be, with what frees it: `git worktree prune`, after `git worktree unlock` for a
locked one.

One tied to another open pull request of yours is refused too, before anything is changed,
and left for you to update; the refusal names each other one. Two are tied, whichever is
given, when one targets the other's branch, or when a commit of one is in the other, known
once rebased as for [`integrate`](#the-integration-branch). A commit made by the same author
at the same second counts as the same; a branch missing on origin, which cannot be
compared, ties too. One from a default branch, the repository's or the fork's, as a
release's, ties none: no update rewrites that branch.

```
pacenotes base
```

Fetches the branch a new one starts from and prints its ref: `origin/main`, or
`upstream/main` in [contribution mode](#contributing-to-another-project); the local
branch with no remote.

```
pacenotes main-checkout
```

Prints the absolute path of the repository's main checkout, alone, from any of its
worktrees, a git folder kept elsewhere included ([which one it is](#cli)). When git
cannot tell it, or outside a repository, it prints nothing on stdout, says why on stderr,
with the command that sets `core.worktree` when the git folder is kept elsewhere, and
exits 1. It reads git alone, never the host, and writes
nothing.

```
pacenotes start NAME [--resume]
```

Puts the main checkout on the branch `NAME`, for an issue built without a worktree
(`implement.worktree: false`): created from the default branch as origin has it now, or
the local one with no remote. `--resume` goes on with a branch of that name, here or on
origin, whose commits the one here lacks are brought in; two that have diverged are
refused. It refuses, and changes nothing, in a worktree, on another branch than the
default one (or the integration branch, in contribution mode), with issues in files when neither origin nor `base_branch` tells the
default one, with anything not committed (an untracked file included, another issue's
worktree not), or when an ignored file would be written over. A new `NAME` already taken
is refused too.

```
pacenotes issues [--limit N] [--json]
```

Every issue, read only: the open ones by number, newest first, then the closed ones by
the date they were closed, latest first. One line each, `#19 refine · feature ·
priority:medium · size:S · Title`, the labels it lacks left out, then its "In short"
text indented on one line, when it has one. Where it stands: an open issue's status,
else `open`; a closed one's `done`, `turned down` (closed as not planned) or
`duplicate`. `--limit` (500) says how many are read; as many as the limit, stderr says
there may be more. `--json` gives a list of `number`, `title`, `state`, `kind`,
`priority`, `size`, `brief`, `url`.

```
pacenotes search WORDS… [--limit N] [--json]
```

Issues open or closed matching the words, one line each: number, state, status, title.

```
pacenotes template {feature,bug,tech,pr} [--lang LANG]
```

The body of a new issue: the repository's own template (in the checkout's
`.github/ISSUE_TEMPLATE/`, any file carrying `<!-- pacenotes:template KIND -->`), else
the one it [inherits](templates.md#inherited-from-an-organization-or-a-group), else
pacenotes' in `LANG` (by default, the language of the repository's other templates, else
`en`), on stdout: redirect it to keep it in a file. On stderr: where it came from, its language and the labels it sets. With `pr`, the
template of the [pull requests](templates.md#the-pull-request). On an upstream
[that does not use pacenotes](#the-forks-notes), `pr` gives only upstream's, its own or
the one it inherits, none when it has none, and the others say on stderr where
upstream's own issue templates are.

```
pacenotes new {feature,bug,tech} --title TITLE [--lang LANG] [--priority {high,medium,low}]
              [--size {XS,S,M,L,XL}] [--label LABEL]… [--fill ID=FILE]…
              [--body FILE] [--blocked-by NUMBER…] [--local] [--json]
```

Opens an issue from that template, the sections named filled with the files'
content, with the template's labels and those given, then linked as blocked by the issues
given: links that fail leave it opened, its number printed. Prints its number and link. With
`--repo`, the checkout's own templates are used only when one of its remotes is that
repository, as for `adopt`. Templates and project settings require the full namespace
and, for a URL, a matching host. Personal settings still apply across repositories.
`--body FILE` gives the whole text instead, only and always on an upstream
[that does not use pacenotes](#the-forks-notes), where `--fill` takes only `acceptance`,
the criteria, titled in `LANG`. `--local` opens it
[on the fork alone](#an-issue-of-the-fork-alone).

```
pacenotes set NUMBER [--kind KIND] [--priority PRIORITY] [--size S] [--status STATUS] [--force]
              [--blocked-by NUMBER…] [--not-blocked-by NUMBER…]
pacenotes set local#N [--title TITLE] [--close {done,turned-down,duplicate} | --reopen]
```

`--blocked-by` links the issue as blocked by those given, on GitHub, `--not-blocked-by`
removes the links (GitLab refuses both: its blocking links are a paid plan's); the changes are printed with the labels' (`+blocked-by:#2`).

Sets labels, each replacing the issue's other label of its group (`--kind feature`
sets `type:feature`). `--status ready` waits for every readiness box ticked and for
an acceptance section with criteria in pacenotes' format; refused, it names the command
that adds what is missing (`section NUMBER --fill acceptance=FILE` for the section).
With `acceptance: false`, neither the section nor criteria are needed, and none is sealed.
`--status none` removes the status. `--force` sets `status:ready` all the same.

```
pacenotes check NUMBER (BOX… | --all) [--uncheck] [--ready]
```

Ticks (or unticks) readiness boxes by their id (`context`, `specs`, `description`,
`acceptance`, `out_of_scope`, `questions`), and says which are left. `--ready` then
sets `status:ready`, refused as `set --status ready` is. The bug template has no box:
`--all --ready` sets the status alone. Both seal the acceptance criteria of an issue
that has no seal yet; on one sealed, they leave the seal as it is and say which
criteria changed since (see `seal`).

```
pacenotes ac NUMBER [AC… (--proof TEXT | --defer HOW | --reset)] [--format] [--json]
```

The issue's [acceptance criteria](templates.md#acceptance-criteria) and where each
stands: pending, verified (with its proof) or deferred to after deployment (with how
to check it then); lines out of format are reported. With criteria named, marks them.
On the issue, an emoji says the [kind of proof](templates.md#acceptance-criteria), and
a test (`path/to/file.ext::name`) links to its line in the checkout's commit, which
must be on the host. `--format` puts lines written by hand (`AC-1 When…`, a list item, a
sentence) and proofs written `proof: …` in pacenotes' format. `--json` adds what keeps
the issue from being merged (`blocking`), whether it is sealed (`sealed`) and the
criteria changed since (`changed_since_seal`). On a sealed issue, a `seal:` line says
whether the criteria still match their seal, else which were reworded, added and
removed since; marking a criterion keeps the seal.

```
pacenotes seal NUMBER
```

Seals the issue's acceptance criteria as they are: one fingerprint of each one's text,
in the acceptance section ([its anchor](templates.md#acceptance-criteria)), whatever
their status or proof. The criteria are sealed when the issue first becomes ready;
those changed since keep it from being merged until `seal` takes them in, and it
prints what it took in. `section --fill acceptance=FILE` keeps the seal as it was,
whatever the file holds: no fill writes one. It is evidence of a change, not a lock:
whoever runs it, or edits the body, can reseal.

```
pacenotes section NUMBER [ID] [--fill ID=FILE]…
```

An issue's template sections, found by their anchors: without `ID`, each one and how
far it is filled (`filled`, `empty`, or the boxes ticked); with `ID`, its content;
with `--fill`, replaces the sections named, the rest of the body as it is, in one edit.
A section the issue lacks is added when pacenotes' template of the issue's kind has it:
its anchor and its heading in the issue's language, after the nearest section that
template puts before it, else at the end (`acceptance added`). Any other section the
issue lacks is refused, and nothing is written.
A text with a code block or a comment never closed is refused, naming its file, and
nothing is written: the host would show all that follows it as code. The same goes for
`new --fill`.

What `new` and `section --fill` write is [linked to the code](#links-to-the-code); `show`
and `section ID` print it as it was written, without the links.

### Links to the code

A code span that is a reference to the code becomes a link, its text as written:
`` `path/to/file.ext:12` `` or `` `:12-20` `` to these lines, `` `path/to/file.ext` `` to
the file, `` `path/to/file.ext::test` `` to the test's line, `` `abc1234` `` to the
commit. A path has a `/` or an extension. A link opens the file at one commit: in an
issue, the checkout's `HEAD` when the host has it, else the default branch as last fetched;
in the review, the commit the pass reviewed. A file not in that commit, a hash that is
neither it nor one before it, a code block, a link already, a checkout of another
repository or none: the text stays as written. Every section is linked but `acceptance`,
whose proofs link their tests, and `readiness`.

```
pacenotes link NUMBER
```

Puts the links in what the issue and its review already say, and changes nothing else;
refused outside a checkout of the repository with a commit the host has. It
prints the sections linked, and the review comment when it changed.

### Decisions

```
pacenotes decisions [WORDS…] [--path PATH]… [--all] [--json]
pacenotes decisions add --issue N --title TITLE --why FILE [--ruled-out FILE] [--path PATH]… [--replaces NAME]
```

The decisions taken on the issues, one file each in `.pacenotes/decisions/`, versioned
with the code they are about. A decision is a choice someone could reasonably question
later, and that the code does not explain: most issues have none.

Alone, `decisions` prints one line per decision in force, by date: its file, its date,
its issue and its title. `WORDS` keeps those holding each word in their title or text,
ignoring case; `--path` those about one of the files given, a decision on a folder
covering the files in it and one on the repository's top (`.`) every file. `--all` lists those replaced too, `--json` gives each with its `name`, `date`,
`issue`, `title`, `paths`, `replaces` and `text`. They are read in the checkout where it
runs, at the top of its repository: a worktree reads those of its branch. A file that
cannot be read is named on stderr, and the rest listed; without the folder, it says
there is none.

With [`decisions: false`](configuration.md#keys) in the repository's configuration,
`decisions` lists none, whatever the folder holds, and says they are turned off (on
stderr with `--json`, which gives `[]`); `decisions add` refuses.

`decisions add` writes one and commits nothing: `<issue>-`, `local-3-` for `local#3`, then the title's words, cut
to 64 characters, refused when taken. It refuses links in the folder path and
creates a new file only, even when a dangling link takes its name.

```markdown
---
issue: 21
date: 2026-12-11
paths: ["plugin/src/pacenotes/schema.py"]
---
# An old priority label is recognised by its name and its description

**Why**: a repository may have a `P1` label of its own, which we must not rename.

**Ruled out**: the name alone, which could take over someone else's label.
```

The title is the decision, as one sentence; the why and what was ruled out, read from
their files, hold at most 100 words together, and the labels are in the repository's
language. A path is given from the current folder and must exist in the checkout.
`--replaces NAME` goes back on a decision in force, named by its file, with or without
`.md`: the old file does not change, and is no longer in force.

A pass's reviewer is given the decisions in force on the files the branch changes: one
the change goes against, with no decision of the branch that replaces it, is a finding.
With `decisions: false`, it is given none.

### Prototypes

```
pacenotes prototype NUMBER [--remove]
```

The folder where the `prototype` skill tries, with throwaway code, what reading the
code does not settle: `.pacenotes/prototype/NUMBER/` (`local-3/` for `local#3`) at the root of the main checkout,
whichever worktree it runs from, so that the code there can import the project's. It
makes the folder and prints its path. `setup` adds `/.pacenotes/prototype/` to
`.gitignore` and commits it (see `setup`); until then, `prototype` adds the line
to the repository's `info/exclude`, which every worktree reads, and says so on stderr:
it never changes a file git tracks, which would keep the main checkout from being
pulled. `--remove` deletes what is at that path and
nothing else, a path already gone included; `merge` removes those of the issues it
closes. Neither creation nor cleanup follows links in the prototype path. Cleanup
removes a final link itself. If cleanup fails, the merge reports a warning and
continues. It reaches no host.

## Shipping

They run in the checkout of the work's branch (its worktree, or the main checkout).

```
pacenotes pr NUMBER [--title TITLE] [--fill ID=FILE]… [--body FILE]
pacenotes pr NUMBER --ready
pacenotes pr NUMBER --pr
pacenotes pr [NUMBER] --local | --publish
```

Pushes the current branch and opens its pull request as a draft
against the default branch, titled as the issue, its description on the
[pull request template](templates.md#the-pull-request) and ending with `Closes #NUMBER`.
A branch rebased or amended is pushed over origin's, read first, never over a commit it
does not know: the push is refused when origin's has commits the branch here never held, and
names them, with how to take them in. The branch's reflog tells what it held: with none, any
push that would drop commits of origin is refused, and what it says to run starts one. It is
refused too when origin's lost commits since this clone last read it, by a fetch or a push,
and names them, or when it is gone, with the git command that lets it through.
When origin has a push address of its own, its branch is not read: the one it is fetched
from may be a mirror that lags behind. The push is judged on the commit this clone last knew
there, by a push or a fetch, and git refuses it when the branch moved since: the refusal
names no commit, but gives the commands that read the branch and name what it lost. No
branch of this clone is moved, whatever its refspecs.
The push goes to origin's branch of the same name, whatever `remote.origin.push` says:
neither its other names nor its `+`, which forces every push, are followed.
A pull request from another repository than `origin` with the same branch name is ignored. If only a fork
matches, the command opens a new draft for this repository’s branch.
A single-branch clone, whose configuration stays as it is, gets a ref for the branch from
the first push that goes through, and `merge` drops it with the branch.
With the pull request open, pushes and updates its title or description when given, and
adds a missing `Closes #NUMBER`: it reads the issue first, refuses one it cannot read
and changes nothing then, and says that the pull request now also closes it. A closing
line naming the issue by its own link closes it as `#NUMBER` does, on GitLab in either
form, `/-/issues/NUMBER` or `/-/work_items/NUMBER`; a link to an issue of another
repository, or of another number, does not.

- **`--fill ID=FILE`** writes a section and keeps the others, what was changed by hand
  included; one the description lacks is added where the template has it. The root cause
  is left out when the issue is no bug, unless it is given.
- **`--body FILE`** gives the whole description: for a repository whose template is not
  pacenotes', or a pull request written without sections. `--fill` is refused there, and
  nothing is pushed. Contributing to a project
  [that does not use pacenotes](#the-forks-notes), it is the only way: `--fill` is
  refused, a pull request is not opened without `--body`, and the text is published as
  given, with its closing line and none of pacenotes' hidden comments.
- **`--ready`** marks the branch's pull request ready and merges nothing. It refuses,
  naming what is missing, while the review or the acceptance criteria would hold a
  [merge](#shipping). It pushes nothing and goes with no other option.
- **`--pr`** takes the number of a pull request instead of an issue's, for one that may
  close none, and only pushes: its title and description stay as they are, and no other
  option goes with it. It runs on the branch of that pull request, and
  is refused as any push above. So is that of a pull request that is someone else's, closed, from another
  repository than `origin`, or from a default branch, the repository's or the fork's.
- **`--local`** and **`--publish`**, in contribution mode, are for
  [a pull request kept on the fork](#local-pull-requests). Without either, `pr NUMBER` goes
  by the issue: [kept on the fork](#an-issue-kept-on-the-fork), its pull request is there.

A text with a code block or a comment never closed is refused before the push: the host
would take what follows it for code or a comment.

It ends with where the description stands: none yet, up to date, or the commits made
since it was written, neither the merges nor what they brought from the base branch. The
hidden comment set by `--fill` and `--body` holds the full SHA-1 or SHA-256 commit ID.
Updating the description replaces any duplicate leading markers. When the branch
no longer has that commit, all the branch's commits are given. Sections left empty
are named.

```
pacenotes review NUMBER [--json]
pacenotes review NUMBER pass FILE
pacenotes review NUMBER brief [FILE --commit START...SHA [--extra]]
pacenotes review NUMBER native FILE --commit START...SHA [--extra]
pacenotes review NUMBER fix ID [--commit SHA | --same-as ID] [--test TEST]
pacenotes review NUMBER dismiss ID… --reason PROOF
pacenotes review NUMBER file ID… --issue OTHER
pacenotes review NUMBER skip ID… [--reason WHY]
pacenotes review NUMBER move
pacenotes review NUMBER check ID --rule FILE
```

The branch's review, kept in one comment on its pull request, marked by an invisible
`<!-- pacenotes:review -->` and updated in place. That pull request is the one of the
branch checked out, found by its name, when it closes the issue; elsewhere, the one
the host links to the issue, the newest open one, else the last merged one. Without one,
nothing is written: `pacenotes pr NUMBER` opens it, or adds the missing `Closes #NUMBER`
to the branch's own. Issues closed by one pull request share its review, made against
the spec of each and at the level of the largest. The comment shows where the review
stands and what is left to settle, the most serious first, then one folding panel per
pass: who reviewed which commits, the fixes it checked, what became of the native
review's findings, and each finding it found, whole, with how it was settled (a fixed
one links to its commit). Its commits are links, each pass's as a comparison, and so are
the places in the code its findings name: under each finding, the URL of its lines alone
on a line, which GitHub shows as the code itself, at the commit reviewed. A panel stays
unfolded while a finding in it is open; there
too the open ones come first, the most serious first. The comment is in the language of
the issue, its fixed words and its findings: `language:` and `brief` name that
[language](templates.md#languages). A last line the host does not show holds the loop's
state, every finding whole. A comment over what its host keeps (262,144 bytes on GitHub,
1,000,000 on GitLab) shows its settled findings shortened to their heading and outcome,
the oldest pass first, until it fits; open ones stay whole. When even that is too long,
the command says so and writes nothing.

Start a pass on the source branch of the selected pull request, even when the issue
links to it from another checkout. Local fixes on that branch can be reviewed before
pushing. A tracked branch must follow the source repository and branch, including
for a fork. This allows local amendments. Without tracking, the checkout must
include the published tip when there is one.
A standalone `pass FILE` from a detached checkout requires that exact tip as well.

Its layout is one file, `plugin/src/pacenotes/review_comment.md`, which says how it is
written.

The native review and the recorded pass use the merge base with the pull request's
target branch. The repository default applies when no target is available. The review
uses the fetched base commit even in a single-branch clone that tracks only the
feature branch. With no remote it uses the local base.

Without an action, `review` says where the review stands and what comes next:

1. A first pass, on the whole branch: the assistant's native review, then a reviewer
   with a fresh context who checks and sorts its findings. Under Claude Code, the
   `code-review` skill, run by a fresh agent on `review.native.model` when that key
   names one; under Codex, the `codex review` command to run, given the pass's level as
   its effort and that key's model as its review model.
2. The findings to settle.
3. Another pass, the same way, when a critical or major finding the change adds, or a
   finding a pass reopened, was fixed since the last one. It is on the commits since
   that pass, or on the whole branch when its commit is no longer in it or the merge
   base with the target branch has changed.
4. Clean. Fixes recorded after the last pass, minor or pre-existing ones no pass
   reopened, are named in the verdict as fixed without a pass, after the commit that
   pass reviewed. On the issue's branch, when commits were made since that commit, it
   says so and gives the pass to make for the code among them that a review must read, on
   the same range as any later pass. A rebase without conflict needs none, and the merge
   does not wait for it.

With [`review.mode`](configuration.md#the-gates) `native` in the checkout's
configuration, a pass is the native review alone, and `review` gives the `native` action
in place of `brief`. With `none`, nothing comes next, and the review's lines and its
comment say "turned off by the configuration".

After 5 passes, the user decides: one more (`--extra`), dismiss the fixes not reviewed
again, or `merge --force`.

The first pass finds the defects of the branch: its native review runs at `medium` on an
`XS` or `S` issue, at `high` otherwise, and gives its nits and what was there before the
change. The later ones check the fixes: at `medium`, without these, and their reviewer
keeps only a fix that does not hold or a critical or major defect the branch adds. What
they leave is listed in their panel, dismissed with why.

Other details of the actions:

- **`check ID --rule FILE`** prints the task of whoever checks, with a fresh context, a
  reopened finding's new fix before its commit, and writes nothing: no pass, none of the
  5, and the next pass still checks the fix. Until a pass reads that new fix, a check
  takes it again, recorded with `fix` or not, as when one check found a case missing.
  `FILE` is the author's: the rule the code must follow in one sentence, then each case
  it decides with its test. The task gives the finding, why its last fix did not hold
  and the pass that said so, the rule and its cases, and the fix to read: all that
  changed since the commit that pass read, committed or not, in `git diff COMMIT` and
  `git status`; it asks whether the fix holds and for the cases missing, and tells it
  never to touch the checkout, which holds the only copy of what is not committed. It
  refuses a finding dismissed, skipped or filed, one never fixed (the next pass reads
  its first fix), one never reopened, one whose new fix a pass found to hold, a checkout
  without the commit the pass that reopened it read, one with nothing changed since its
  last commit (`FILE` itself does not count), and a `FILE` empty, missing or not UTF-8.

- **`brief FILE --commit START...SHA`** opens a pass and prints the task of its reviewer, who
  records its answer itself: the task ends with the file to write it to, in the system's
  temporary folder, named after the issue and the brief and new each time the task is
  printed, so that a fresh reviewer never finds another's answer, and the whole
  command that records it, `pass` with the CLI as it was started (`uv run -q --script`
  and the script's path from the plugin). `FILE` is
  what the native review found, as it gave it: a JSON list, `[]` for none; `SHA` is the
  full SHA of the commit it read, which must be the one the branch is at. `START` is the full SHA
  the native diff started from. If retargeting the request changes that start, run
  the review again. Older callers giving only `SHA` must rerun `review NUMBER` and use the
  range it prints.
  The pass is saved in the
  comment first: the native findings, numbered `N1`…, the commit and the fixes to check.
  Until its answer is recorded, `review` gives it as the next step, the merge waits,
  `brief` without `FILE` prints the task again, and `brief FILE --commit START...SHA` starts it
  over on the current commit. It refuses a checkout with uncommitted changes, a finding still open,
  and a sixth pass: `--extra` allows one more, each time.
- **`native FILE --commit START...SHA`**, with `review.mode: native`, records a pass from
  what the native review found, in the file `brief` takes and on the range it checks. Each
  finding is a new one, graded from its `severity`: `important` major, `pre_existing`
  major and there before the change, `nit` minor, none or another major. Codex gives a
  priority instead, as its `severity` or before its text (`[P3] …`): `P0` to `P2` are
  major, `P3` minor. The fixes made
  since the last pass hold. The comment's panel names the native review alone as who
  reviewed. In another mode, it is refused; `brief` works in each, and reads all that no
  reviewer has read: the way to a merge into a branch whose configuration asks for one.
- **`pass`** records the reviewer's answer, for the commit its brief named. The JSON may
  sit in a fence or in prose:

  ```json
  {"brief": "2-959d507-1f0c3a",
   "findings": [{"native": ["N1", "N3"], "criticality": "major", "title": "…"}],
   "dismissed": {"N2": {"title": "…", "reason": "the proof"}},
   "known": {"N4": "F3"},
   "reopened": {"F1": "why the fix does not hold"}}
  ```

  `brief` names the brief it answers: the one of a pass started over since is refused.
  Each native finding has one place in it: in the `native` of a finding (several when
  they are the same defect), `known` as a finding of an earlier pass (one that is fixed
  is then in `reopened` too), or `dismissed` with a reason. Otherwise nothing is
  recorded, and it names every entry at fault (`findings[2].criticality`, `N3`,
  `reopened.F1`…), one a line, with what is expected there. A fix made since the brief is left to the
  next pass. Without a pass under way, it records a review made elsewhere on the current
  commit, a JSON list of findings or `{"findings": […], "reopened": {…}}`, and refuses
  the answer to a brief: it is recorded already. An object without its `findings` list,
  `[]` for none, is always refused, and so is the answer to a brief without `reopened`,
  `{}` for none. A finding has:
  - `criticality`: `critical` (data lost or damaged, a security hole, the main use
    broken), `major` (a wrong result or a failure when the documented use is followed) or
    `minor` (no wrong result for the user, or one that takes a misuse and loses no data);
  - `title` and `problem`, and unless it is minor, `scenario` and `consequence`;
  - `file`, `line`, and `pre_existing`, true when it was there before the change;
  - or Claude Code's own fields: `short_summary` for the title, `summary` for the
    problem, `failure_scenario` for the scenario, and `severity`: `pre_existing`, `nit`,
    or `important`, which is never minor.
- **`fix`** settles one finding by its commit, whose subject tells the fix. It refuses a
  commit that already fixes another finding (`--same-as F1` when one change fixes both),
  and one that the host does not have yet, since the comment links to it:
  `pacenotes pr` pushes it.
- **Settling** follows the grade: a critical or major finding the change adds is fixed
  with a test, or dismissed with a proof, never filed; only a minor one is skipped.

- **`move`** takes a review still on the issue to the pull request, and deletes it from the
  issue once the copy reads back the same. Until then it is read on the issue, and any
  action that changes it moves it. When the pull request has another review, the issue's
  is left, and the command says so.

`--json` adds `next` and `blocking`, the reason a merge waits.

```
pacenotes checks NUMBER [--pr] [--watch]
```

Prints each check of the last commit of the issue's pull request, or with `--pr` of pull
request NUMBER (on GitLab, the jobs of
its merge request's pipeline for that commit, a trigger job standing as its downstream
pipeline once it has one, as GitLab reports that pipeline's status), its state,
`passed`, `failed`, `pending`, `skipped` or `blocked` (it waits on someone to start it,
as a manual job that the pipeline needs), and its link, then how many and what is left.
GitLab jobs and trigger jobs are read from the project running the pipeline, which
can be the contributor’s fork.
Exits 0 only when there are checks and none failed, is pending nor blocked: no check on
that commit yet is not green. `--watch` waits until none is pending, and for the first check up to five
minutes: none by then and no CI seen on the pull request, the repository runs none, and
it exits 0; a CI that ran on the pull request but not on that commit is not green.
On GitHub, the command searches older commits in pages of 100 until it finds a check
or reaches the beginning of the pull request. If GitHub stops before returning all commits or
the head changes during pagination, the command cannot confirm that CI is absent and fails.
On GitLab, a pipeline without a job (as a broken `.gitlab-ci.yml` leaves it) is one check,
`pipeline`, in its own state. If a failed or canceled pipeline has jobs or trigger jobs
and none reports a failure, an extra `pipeline` check reports it and links to the pipeline.

```
pacenotes merge NUMBER [--pr PR] [--method {squash,rebase,merge}]
```

Merges the current branch's pull request (or `--pr`), which must close the issue
(`Closes #NUMBER`, or the issue's own link), once
every acceptance criterion of the issue, and of each other open issue it closes, is
verified or deferred and matches its seal when the issue has one (any of them is
given, once for the pull request; one that holds it is named, a criterion changed since
its seal with `seal` to take it in) and its review has a pass, and no
critical or major finding of the change open, nor the fix of one (or of a finding a
pass reopened) waiting to be reviewed again, nor a pass under way (`--force` to merge anyway; it says so).
Which of these gates there are is read on the pull request's target branch, as the host has
its `.pacenotes/config.yaml` ([the gates](configuration.md#the-gates)): one turned off
there holds nothing, and `merge` says so, with the findings still open; where a reviewer
is asked for, a last pass of the native review alone holds the merge. When that file
cannot be read or is not valid, every gate is kept, and `merge` says why.
An open minor or pre-existing finding alone does not block a merge. It cannot
waive a required review of another fix, even at the pass limit. The review is the
one of the pull request it merges, else the one still on the issue. A pull request never
reviewed is refused: the message says how to run the first pass, and when the branch's own
configuration turns off the review its target asks for. A pass that found nothing is
enough. Only the review of the user running `merge` is read, as anyone could write
another: when someone else's is on the pull request, the message says that it is not read,
and its author can merge instead. With `--force`, `merge` says that the pull request was
not reviewed and that it was forced; one already merged is never held. It refuses, before changing anything, a pull
request whose branch lacks a commit of its base, as the host counts them for what it
would merge (a fork's branch included): it says how many and that the `update` skill
brings it up to date (`--force` to merge anyway; it says so). On GitLab, a missing or invalid
`diverged_commits_count` also stops the merge unless you pass `--force`. The command
reports when you override an unknown count. With `merge.up_to_date: false` on the target
branch, neither stops it: `merge` says how many commits the branch lacks and that the
check is turned off. When the host refuses the merge because the branch conflicts with
its base, or because the host requires it up to date (a protected branch, a
fast-forward), the error names the `update` skill. On GitHub and GitLab,
`merge` requires the original head commit when requesting the merge, even with
`--force`. It rechecks a draft before marking it ready. If its target branch
or the set of issues the host says it closes has changed, check the request and
run `merge` again, even if someone else has already marked it ready. A change
in issue order alone is harmless. Marking a draft ready is separate from
the merge, so a later refusal can leave the request ready. If someone already
marked it ready, the command skips that update. After a ready attempt, a lost
response can mean the host accepted the operation. Check the linked request,
its current title and status, and any pending merge before retrying. Restore
draft status manually on the host only if the request remains open, no merge
is pending and the team still wants a draft. The command never rolls back the
change automatically, since that could overwrite another maintainer's edit.
If the commit is
missing or has changed, check the branch and run `merge` again.
For a queued or automatic merge the match applies when the host accepts the
request. The host decides whether later pushes keep the merge scheduled.
Where the host is set to
write the description in the commit (GitLab: a commit template holding
`%{description}`), `merge` gives it without its comments nor the sections left empty,
and with the co-authors GitHub names.
A GitLab squash can also produce a merge commit unless the project uses
fast-forward merges. Pacenotes cleans each message whose template includes
`%{description}` and leaves the other messages to GitLab.
On GitLab, the methods are the project's (`merge`, semi-linear as `merge`, fast-forward
as `rebase`) and `squash` unless it never squashes; a running pipeline has the merge
request merge once it passes, and `merge` says it is not merged yet.
If the GitLab project disallows the method selected by `--method` or `merge.method`,
the command stops before marking the request ready. An explicit `--method`
overrides the configuration. With automatic selection, the command uses the method the
repository offers first (on GitLab, `squash` when it squashes by default, else its merge
method), else with the method it allows that the base branch's last 30 commits use most
(merge commits, squashed `(#N)` or `(change request N)` subjects, or a linear history:
rebase). It marks the request ready and merges it unless a rule holds it.
It then checks that each issue it closes is closed and removes its status. Unless the
host handles deletion or the branch belongs to a fork, Git deletes the source branch
on origin only if it still points to the exact commit merged by this run. The single
push URL must match the fetch URL. Cleanup uses a temporary remote name for
the push so a concurrent change to origin cannot add another destination. Hooks
that check the remote name see this temporary name. On GitHub and GitLab it must also identify the
request's repository by its web URL or standard Git SSH address. SSH cleanup
requires direct access to the expected server on port 22 without custom SSH commands.
HTTP cleanup disables redirects. In file mode,
the destination must match the one used by the worktree that pushed the merge.
Local filesystem cleanup requires a stable handle to the repository through
`/proc` and confirmation that the remote base received the merge.
Otherwise cleanup leaves the branch in place and explains why. A refused
deletion is reported without undoing the merge. On a retry of an already merged
request, the branch is left alone. Cleanup still pulls the main checkout when it is
on the base branch. From a worktree that cannot tell the main checkout, its git folder
kept elsewhere, the merge is done and says that the prototype and the pull are left.

Run from the main checkout on the merged branch, as `start` leaves it, `merge` then
switches it back to the default branch, pulls it (`--ff-only`), and deletes the branch
there when its last commit is the one merged by this run; otherwise it keeps the branch
and says why. With anything not committed, it leaves the checkout as it is and says what
to run. A worktree is left on its branch, for the `merge` skill to remove.

## Releasing

```
pacenotes prerelease [--since REF] [--json]
```

Reads what the next release ships. It fetches origin’s tags and default branch
and lists the commits of that branch from the last
release to its head. The last release is the highest tag `vX.Y.Z` or `X.Y.Z` the branch
holds, ordered as versions (`v1.10.0` above `v1.9.0`), a pre-release such as
`v2.0.0-rc.1` left out, the local tags when origin's cannot be fetched (one of them
moved there), which it says; `--since REF` starts there instead, for a repository that
releases by merging into a branch (`--since origin/main`). With neither, the range is
the whole history, and it says so; with no commit in it, it says there is nothing to
review.

A shallow clone can hide the highest release tag. Automatic selection requires
the complete history of the default branch. Fetch the full history or use
`--since REF` for a complete range starting at a reachable commit.
The reference and the default branch must share a common ancestor for the
native review. An unrelated branch stops the command before it prints a report.

On GitHub, a search that returns 1,000 merged pull requests may omit more matches.
The command stops before printing a report, even when exactly 1,000 match. Use
`--since REF` to review a shorter range and check earlier changes separately.

With a release tag or an explicit baseline, the search for merged requests starts
on the earliest date among the baseline and all shipped commits. After a merge
back, either parent can contain older requests from the default branch. For
divergent branches the search also covers the immediate parents of shipped
commits. When the baseline is an ancestor, GitHub searches earlier days separately
from the baseline day onwards. The 1,000-result limit applies to each search.
Use a full checkout for divergent branches. A known merge commit must belong
to the default branch and be absent from the release branch. When the merge
commit is unavailable, as for requests tracked in files, the date remains an
approximation. Only requests merged after the original start time qualify,
even when the search starts earlier. On divergent branches, the command names
each request included or excluded by date on standard error for manual review.

It lists the pull requests merged into the default branch in the range,
the issues each closes with their acceptance criteria (how many are
verified, the deferred ones with where and when to check them, the pending ones), and
the native review to run on the range: Claude Code's `code-review` skill with args
`LEVEL START...END`, or `codex review --base START`, which reads the checkout, so it
says when the checkout is not at the branch's head. For a first release without a
baseline, the comparison is `EMPTY_TREE..END` for both assistants, including files
unchanged since the initial commit. Codex takes this diff as its review target because
`--base` needs a common ancestor. The comparison works with a read-only Git directory.
`prerelease.native.level` and
`prerelease.native.model` set its level and model ([configuration](configuration.md)).
`--json` prints it for the `prerelease` skill.

### The fork's configuration

```
pacenotes fork set KEY VALUE [VALUE...]
pacenotes fork unset KEY
```

Changes the fork's [configuration](configuration.md), `config.yaml` on the branch
`pacenotes` of its notes: no branch of the project's code holds it, so neither a pull
request nor the integration branch does, and every clone of the fork reads it.
`pacenotes config` shows what is in force.

- `VALUE` is read as YAML (`false`, `3`, `null`). A key that is a list takes several, the
  whole list each time: `pacenotes fork set contribution.include 625 626`.
  `review.native.first` and `review.native.next` take one level for every size. `unset`
  also takes a group of keys, such as `review`.
- A key or a value that is not allowed is refused and nothing is written; so are
  `autonomy`, which only your personal files set, and `host: files`, as a fork's issues
  are upstream's.
- The rest of the file stays as it was: comments, order, layout. When a key cannot be
  changed without changing something else, as one written with a YAML alias, the command
  says so and leaves it to you.
- Each change is one commit, pushed to `origin` as the notes are: a push that fails is
  said, and the change is kept.
- Once [the notes are deleted on `origin`](#the-forks-notes), the keys of their last fetch
  stay in force until a change is written. `unset`, for one of them, says that it comes
  from there, and gives the command that sets the whole last fetch aside.
- The first time, when the configuration is on another of the fork's branches (its own
  one, the integration branch, its default one), the file starts from it, and the command
  names that branch: the file there is of no use any more, and is left for you to remove.
- A `.pacenotes/config.yaml` in the checkout, or in the main one, is read first: the
  change is written all the same, and the command says which file hides it.
- Out of contribution mode, the command says why and changes nothing. After
  `contribution.enabled false`, turn it on again in the file the command names, by hand.

## Configuration

```
pacenotes config [KEY] [--json] [--repo OWNER/NAME]
```

The configuration in force where it runs: each key, its value, and the file it comes
from or `default`. A key the repository's file gives but only a personal file sets is
said not read. A model is the one of the assistant running the command, Codex's family
resolved to the newest model of it Codex lists, or `null` with why on stderr when none
is found. With `KEY`, that value alone, or the keys of that group; `--json` gives
each key's value and source. The files, the keys and what each changes are in
[configuration.md](configuration.md). A value not allowed, or a file that is not YAML,
stops every command that reads the configuration, naming the file and the key.

## Hooks

```
pacenotes hook session-start|stop
```

What one of Claude Code's hooks answers, from the JSON it gives on stdin; the plugin's
`hooks/hooks.json` runs it. In a repository set up with pacenotes (its
`.pacenotes/config.yaml`, an issue template carrying pacenotes' marker, or the
line `setup` adds to its `CLAUDE.md` or `AGENTS.md`),
`session-start` gives Claude the status block to end each turn that called tools with,
its three last lines in the language it talks to you in:

```
In progress: <what is still running, or nothing>
Next: <the next step>
Waiting on you: <what is expected from you, or nothing>
```

Several things expected from you are listed under its last label, one item each, and a
closing question may follow it, in a paragraph of its own, as Claude Code's auto mode
asks of a question to approve an action; nothing else comes after it. A message that
only waits on work running in the background ends with it too. `stop` asks for it once,
when the turn called tools and its last message does not end with it, in the labels of
one language (case, emphasis, list markers and the spacing around the colon aside). Both
answer nothing in a session that is not interactive (`CI`, the SDK), outside such a
repository, with `status_block: false` in the configuration, or on any error.

## In Claude Code

| Skill | Runs | Hands off to |
|---|---|---|
| `setup` | `setup`, `set`, `adopt` | |
| `ideate` | `issues`, `show`, `search`, `config`, `decisions` | `new`, `refine` |
| `audit` | `next`, `search`, `config` | `new`, `refine` |
| `prerelease` | `prerelease`, `search` | `new` |
| `new` | `labels`, `search`, `template`, `new`, `config` | `setup`, `card`, `refine` |
| `card` | `show` | |
| `next` | `next`, `labels` | `setup`, `deliver`, `refine`, `autopilot` |
| `refine` | `show`, `adopt`, `section`, `ac`, `seal`, `set`, `labels`, `check`, `config`, `decisions` | `prototype`, `card`, `deliver` |
| `prototype` | `show`, `prototype`, `config` | `new`, `refine` |
| `autopilot` | `next`, `show`, `set`, `branch`, `base` | `new`, `refine`, `deliver`, `merge`, `fork-integrate` |
| `deliver` | `show`, `set`, `pr`, `config`, `base` | `refine`, `autopilot`, `implement`, `review`, `verify`, `merge`, `fork-integrate` |
| `fork-integrate` | `integrate`, `follow`, `config`, `fork`, `pr` | `deliver`, `new`, `update` |
| `fork-follow` | `follow`, `reply`, `config` | `implement`, `review`, `update`, `new`, `fork-integrate` |
| `implement` | `show`, `set`, `branch`, `base`, `stack`, `start`, `pr`, `template`, `config`, `decisions` | `refine` |
| `review` | `review`, `show`, `pr`, `config` | `new` |
| `verify` | `ac`, `section`, `seal`, `pr`, `config` | `preview`, `review` |
| `preview` | `show`, `ac`, `main-checkout` | `review` |
| `update` | `base`, `branch`, `pr`, `checks`, `config` | `implement`, `review` |
| `merge` | `pr`, `merge`, `config` | `update`, `verify`, `review` |
