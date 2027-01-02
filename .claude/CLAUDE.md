# CLAUDE.md

Guidance for Claude Code (and humans) working in this repository.

## What this is

`pacenotes` makes a repository's issues, on GitHub or GitLab, the database of its
development. It
ships as a Claude Code plugin named `pacenotes` (nineteen skills, also slash commands
`/pacenotes:…`), as a Codex plugin with the same skills worded for it, and as a Python CLI (PyPI `pacenotes`) the skills run:

- `setup`: set a repository up (labels, issue and pull request templates, open issues
  brought to them);
- `ideate`: find ideas with the user, sort them and dig into the ones kept, then open
  them through `new`;
- `audit`: read the project for what is fragile or wrong, technically and
  functionally, one agent per axis on the model `audit.model` names, group the
  findings that make one issue, open the groups the user keeps through `new`;
- `prerelease`: before a release, review what it ships since the last one: the
  production risks the native review finds, the criteria to check once deployed, the
  changelog; open the findings kept through `new`;
- `new`: open an issue from its template, labelled;
- `card`: show an issue on one screen, alone, after `new` or in `refine`;
- `refine`: settle what an issue leaves open, write it into its description (never a
  comment), have the user validate it;
- `prototype`: settle a technical point of `refine` with throwaway code, in
  `.pacenotes/prototype/<N>/`, and give back what it found;
- `preview`: start the application on an issue's branch, open it where the change
  shows, list what to check by hand, record the criteria the person confirms;
- `next`: rank the open issues and pick the next one;
- `autopilot`: run issues all the way without stopping: `refine`, then `deliver`,
  several at once (`autopilot.parallel`), each in a subagent and a worktree of its own,
  merged one at a time;
- `deliver`: take a ready issue to its merge, through `implement`, `review`, `verify`
  and `merge`, then `fork-integrate` on a fork;
- `implement`: build it in a Claude worktree, or in the checkout
  (`implement.worktree: false`), with tests and a draft PR;
- `review`: the review loop: at each pass, Claude Code's native `code-review`,
  then a fresh reviewer who sorts its findings, all in one comment of the pull request;
- `verify`: prove each acceptance criterion and record it on the issue;
- `fork-integrate`: on a fork, offer to update the pull requests that conflict, rebuild the
  branch that gathers the open ones, have others' code accepted, resolve the conflicts,
  test it, replace it;
- `fork-follow`: on a fork, what waits on the user upstream, a change proposed and a
  reply drafted for each, posted only once they approved its text;
- `update`: bring the branch of an issue or a pull request up to date, its conflicts reviewed, its checks green;
- `merge`: `update` first, the merge gate, the PR description, the merge, the cleanup.

A skill does one thing and hands the rest to another (`Skill` tool) instead of
restating its rules. It says what to decide, not what the CLI prints or does by itself.
What several skills must say (how to ask, `autonomy`, what goes to the host) is worded the
same in each: `SHARED` in `tests/test_skills.py`.

The state lives in the issues: labels (`docs/labels.md`: kind, priority, size,
`status:*`), the body, written from a template whose sections carry invisible anchors
(`docs/templates.md`), and one comment of the pull request, the review. Nothing is
stored on the machine.

`README.md` is the user-facing pitch (also the PyPI page: absolute links only); details
live in `docs/` (`labels.md`, `templates.md`, `cli.md`, `configuration.md`, `development.md`), the security policy in
`SECURITY.md`.

## Layout

- `.claude-plugin/marketplace.json` — a single-plugin marketplace: `plugin/` from
  `main`, a `git-subdir` source over HTTPS. `.agents/plugins/marketplace.json` is
  Codex's, `plugin/` by its local path.
- `skills/` — the nineteen skills, written once: `pacenotes.skill_versions` converts
  each into Claude Code's version and Codex's, in `plugin/`. What only one assistant
  reads is between `<!-- assistant:claude|codex -->` tags (`docs/development.md`).
- `plugin/` — the plugin, the one folder that ships; every path a skill uses stays
  inside.
  - `.claude-plugin/plugin.json` — the manifest; `.codex-plugin/plugin.json` Codex's,
    its `skills` in `codex-skills/`, the same version.
  - `README.md` — what the plugin runs, reads and stores.
  - `skills/` — the skills as Claude Code reads them, converted. Each tells how to run
    `uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes …`, unquoted so their
    `allowed-tools` rules match. Only read-only commands, `set`, `check`,
    `section --fill`, `ac`, `seal`, `review` (one issue each), `decisions` (a file of the
    checkout) and `prototype` (a folder of the checkout) are pre-approved,
    each named in `tests/test_skills.py`. Descriptions stay under 250
    characters, without `<` or `>`: Claude Code lists every plugin's skills within one
    budget.
  - `codex-skills/` — the skills as Codex reads them, converted: `<plugin>` for the
    plugin's folder, a numbered list for `AskUserQuestion`, `codex review` for the native
    review, `codex exec` or a subagent for a fresh context.
  - `hooks/hooks.json` — the hooks: `pacenotes hook session-start|stop` ask for the
    status block that ends a working turn (`status_block.py`).
  - `scripts/pacenotes` — the entry point the skills run, a uv script: its header
    (PEP 723) asks for the Python and the libraries, `pacenotes.lock` locks them; it
    puts `src/` on `sys.path`, so the plugin runs without installing the package.
  - `src/pacenotes/`
    - `schema.py` — pacenotes' labels, the database's schema.
    - `templates.py` — the templates of the issues, one structure per kind (`KINDS`),
      and of the pull requests (`PULL_REQUEST`): their words from
      `locales/<lang>.json` (every locale has `en.json`'s keys:
      `tests/test_templates.py`), rendered with an invisible anchor per section; and
      the repository's own template, found by its `pacenotes:template` marker.
    - `locales.py` — the locale files read, for `templates.py` and for the hooks, which
      import nothing slow (`tests/test_status_block.py`).
    - `sections.py` — an issue body cut at its anchors: a section read or replaced
      alone.
    - `config.py` — the configuration: up to three YAML files merged key by key, each
      value checked, a fork's own one read from the branch of its notes;
      `config.schema.json` its schema (`docs/configuration.md`). A key
      `of_repository` is only the repository's file's to give; `at_branch` reads that
      file on another branch through the host, as `merge` does for the gates.
    - `models.py` — the model a step runs on, for the assistant running the CLI
      (`--assistant`): Claude Code's aliases; Codex's families, the newest model of each
      `codex debug models` lists, and their equivalents for Claude Code's aliases; the
      native review as each assistant runs it.
    - `status_block.py` — the three lines that end a working turn in a pacenotes
      repository: their labels in every locale, the instruction, whether a turn
      ended with them.
    - `label_map.py` — `setup --map`: one of pacenotes' labels given to the open
      issues carrying one of the repository's own.
    - `markdown.py` — where a text holds code and comments, as GitHub's parser reads it.
    - `description.py` — a pull request's description: its sections, the lines that
      close issues after them, the commit it was written at.
    - `acceptance.py` — the acceptance criteria's one format, read, written,
      marked, sealed, and what keeps an issue from being merged.
    - `links.py` — the references to the code a text writes in code spans, as links
      to the commit they are about, and back to what was written.
    - `proof.py` — a proof as its host shows it: the emoji of its kind, its tests as
      links, and back to what was given.
    - `review.py` — a branch's review: its passes, its findings and how each was
      settled, what the loop does next, in the mode the repository chose.
    - `review_comment.py` — that review as one comment, with its state:
      `review_comment.md` is its layout, the locales' `review` its words.
    - `review_place.py` — where that comment is: the pull request that closes the
      issue, and the issue for one not moved yet.
    - `comments.py` — the comments pacenotes keeps on a pull request, one per kind and
      author, found by their anchor and updated in place.
    - `issues.py` — an issue and its comments as pacenotes reads them, its labels
      decoded, and the order to take them in.
    - `decisions.py` — the decisions taken on the issues, one file each in
      `.pacenotes/decisions/`: read, written, those in force, those about a file;
      whether the repository keeps any (`decisions` in its configuration).
    - `host.py` — the port to the git host: what pacenotes asks of it about issues,
      change requests, the repository's settings and what it inherits of its owner,
      in its own words; what a host
      lacks is refused by name before anything changes; the commands are given an
      adapter and never ask which host it is.
    - `github.py` — GitHub, the first adapter: the only code that knows `gh`'s
      arguments, its JSON fields and GitHub's links.
    - `gh.py` — how the adapter runs the `gh` CLI, with the user's login.
    - `gitlab.py` — GitLab, the second adapter: the only code that knows GitLab's REST
      API, its fields and its links.
    - `glab.py` — how that adapter runs `glab api`, with the user's login and host.
    - `files.py` — the issues as Markdown files, the third adapter: on the
      branch `store.py` keeps, one commit per change; a branch's change request is a
      file there too, merged by git; it lacks checks and comments on issues.
    - `store.py` — the branch `pacenotes`, checked out as a worktree at
      `.pacenotes/store/` of the main checkout, for `files.py` or `notes.py`: which of
      the two it holds (`store.yaml`), its lock, its commits.
    - `notes.py` — a fork's notes, on that branch of the fork: one file per issue
      and per change request, one for each issue that only the fork has, and the fork's configuration, `config.yaml`, pushed to
      `origin` at each change, merged with those of another machine.
    - `fork_config.py` — the text of that configuration, one key set or removed at a
      time, the comments and the layout left as they are, for `pacenotes fork`.
    - `upstream.py` — the host in contribution mode: upstream's adapter with the notes
      laid over it, and what goes to one or the other, by whether upstream uses
      pacenotes, what the user may do there, and whether the issue is kept on the fork;
      a local change request, held by its negative number, goes to the fork's host.
    - `criteria_there.py` — the acceptance criteria in the text of an upstream issue on
      no template of pacenotes: their block found, written and cut out, the rest of the
      text left as it is.
    - `hosts.py` — which adapter a command is given: the files when the repository's
      `host` key says so, else the name of the checkout's remote, else the `host` key,
      else the CLI logged in to that host; a command that writes refuses a `--repo`
      that is not the checkout's only remote (`refuse_other`).
    - `contribution.py` — contribution mode: whether the checkout is a fork's, its
      `upstream` remote the project it proposes changes to; the guard that keeps the
      integration branch and the fork's own commits out of a pull request.
    - `local.py` — the user's open change requests in the fork's own repository, kept
      from upstream: read, and a branch that holds their commits refused upstream; the
      issues kept on the fork, marked in their note.
    - `numbers.py` — the numbers as contribution mode writes them: a change request's,
      `#12` or `local-3`, an issue's, `#12` or `local#3` for one that only the fork has,
      the local ones held as -3. Every message names an issue through it.
    - `integration.py` — a fork's integration branch: read back from its merges, built
      in a worktree under `.pacenotes/integrate/`, past resolutions replayed, then put in
      the branch's place, here and on origin.
    - `stack.py` — the base branch of a change that needs several change requests,
      `stack/12-13`: its name, its build, `integration.py`'s under `.pacenotes/stack/`,
      what takes the changes made from it onto the next one.
    - `following.py` — what waits on the user in the discussions they follow upstream,
      worked out from what the host holds: whose the last word is, the order.
    - `git.py` — the checkout: `setup` commits the templates it writes, `pr` pushes
      the branch, `merge` cleans up.
    - `inputs.py` — the files a command is given to read: only inside the checkout
      or the temporary folder, their symlinks resolved, else refused by option and
      path.
    - `skill_versions.py` — the skills' two versions, from their source in `skills/`.
    - `cli.py` — the argument parser; `commands/<name>.py` holds each command,
      `_` for a `-` of its name.
      `commands/prototype.py` keeps an issue's throwaway prototype in
      `.pacenotes/prototype/<N>/` of the main checkout, which `setup` has `.gitignore`
      ignore (`info/exclude` until then: it never changes a tracked file) and `merge`
      removes.

## Commands

```sh
uv sync                              # dev env (all groups)
uv run pytest                        # tests
uv run pre-commit run --all-files    # ruff check, ruff format, mypy, the script's lock
claude plugin validate --strict --profile directory plugin   # the plugin
claude plugin validate --strict .    # the marketplace
```

Commit messages follow Conventional Commits (checked by commitizen in `commit-msg` and
in CI): python-semantic-release derives versions and the changelog from them.

## Branches and releases

- Work on `develop` (the default branch). Never commit or push to `main`: it takes
  only the owner's pull requests from `develop` (the CI's `main-guard`), merged once
  `gate` passes.
- An issue's branch and worktree are named by `pacenotes branch <N> --desc WORDS`:
  `feat-23-review-two-steps`, `bug-17-…`, `tech-26-…`.
- Releasing = the owner merging a pull request `develop` → `main`. The CI `release` job
  bumps the version (`pyproject.toml`, `__init__.py`, `plugin/.claude-plugin/plugin.json`),
  updates `CHANGELOG.md` and `uv.lock`, commits and tags `vX.Y.Z`, then pushes both in
  one `git push --atomic` over SSH with the `RELEASE_DEPLOY_KEY` secret (environment
  `pypi`). `package` builds from the tag, `publish` uploads to PyPI (trusted
  publisher: `ci.yml`, environment `pypi`) and makes the GitHub release, `merge-back`
  merges `main` into `develop`. Never edit versions or `CHANGELOG.md` by hand.
- Claude Code caches installed plugins by `plugin.json`'s `version`: unreleased changes
  never reach plugin users.

## Adding a command

Declare it in `cli.build_parser()` with `_add_command`, and write
`commands/<name>.py` with `run(args: argparse.Namespace, host: Host) -> int`: `cli.py`
gives it the host's adapter, through which alone it reaches the host. A `FILE` it
reads goes through `inputs.read`; if it writes, name it in `cli._writes`, which has
`--repo` checked and dropped before the command runs. Document it in
`docs/cli.md`. `cli.py` imports nothing of the package but `__version__`: a command's
module is imported only when it runs.

## Constraints

- **Few libraries, each justified, all locked**: the skills run `scripts/pacenotes`
  through `uv run --script`, which brings the Python and the libraries its header asks
  for, the same as `pyproject.toml`'s (`tests/test_script.py`), at the versions of
  `pacenotes.lock` (`uv lock --script --check` in pre-commit and CI). Python ≥ 3.12:
  every module starts with `from __future__ import annotations` (ruff adds it); the CI
  runs the tests on 3.12.
- **The host only through its adapter**: outside `github.py`, `gh.py`, `gitlab.py`
  and `glab.py`, no `gh` or `glab` command, JSON field nor link format of a host, and
  only its adapter imports `gh.py` or `glab.py` (`tests/test_host.py`). A skill names
  neither host: it says "issue" and "pull request", and the CLI prints the host's words
  (`host.words`). No token handling, no HTTP of our own. A link
  pacenotes wrote is read back by its own rule: into the repository, at a full
  commit; a closing line names an issue by `#N` or by a link ending in `/issues/N`, or in
  `/-/work_items/N` as GitLab also writes it. That the two are one issue is the
  adapter's to say (`Issue.addresses`).
- **Tests never reach a host**: the autouse `no_real_gh` fixture refuses any program a
  test starts without `@pytest.mark.spawns`; the `fake_gh`, `fake_glab` and `fake_git`
  fixtures answer `gh`, `glab api` and `git` calls and record them. The tests of the
  commands go through the GitHub adapter answered by `fake_gh` (the autouse
  `github_host`, unless `@pytest.mark.real_host`), whose repository inherits nothing
  of its owner (the autouse `nothing_inherited`, unless `@pytest.mark.inherits`);
  those of the port, in
  `tests/test_host.py`, are written once against it and run against each adapter;
  `tests/test_gitlab_flow.py` takes an issue from `new` to `merge` on a fake GitLab.
- **Section anchors are a contract**: `<!-- pacenotes:section ID -->`,
  `<!-- pacenotes:check ID -->`, `<!-- pacenotes:ac AC-n -->` (and the criteria
  format around it, `docs/templates.md`), `<!-- pacenotes:ac-sealed AC-n=… -->` (the
  seal of the criteria), `<!-- pacenotes:template KIND -->`,
  `<!-- pacenotes:lang LANG -->`, `<!-- pacenotes:closes -->`,
  `<!-- pacenotes:criteria -->` and `<!-- pacenotes:criteria-end -->` (around the
  criteria in an issue on no template),
  `<!-- pacenotes:written COMMIT -->`, `<!-- pacenotes:review -->` (with its
  `pacenotes:review-state` JSON) and `<!-- pacenotes:decisions -->` (the line `setup`
  adds to a repository's `CLAUDE.md` or `AGENTS.md`) are what the skills and the repositories'
  customized templates rely on. Rename a section id or a kind only with a migration
  path for existing issues and templates.
- **The CLI does the work, the skills decide**: anything mechanical (labels, templates,
  setting an issue up, reading it, filling sections, ticking boxes, status changes,
  the review's loop and comment, the pull request and its merge) is a command;
  a skill decides (kind, priority, wording) and writes content. The `setup` skill only
  runs `pacenotes setup`. A new step a skill would do by hand becomes a command first.
- **The skills are generic**: they work in any repository, reading its `CLAUDE.md`,
  history and settings for its rules (language, commit convention, merge method,
  checks). Nothing specific to one project goes in them.
- mypy is strict on `plugin/src/`. ruff (line length 88) formats and lints everything.

Decisions taken on this repository's issues are in `.pacenotes/decisions/`, one file each: read those about what you change, and ask before going against one. <!-- pacenotes:decisions -->
