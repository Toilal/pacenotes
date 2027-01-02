# pacenotes

A repository's issues, on GitHub or GitLab, as the database of its development: nineteen skills set a
repository up, look for ideas with you, audit what is fragile or wrong in it, open an
issue, show it on one screen, refine it with you, settle what reading the code does not
with a throwaway prototype, pick the next one, build it in a
worktree, review and fix it in a loop, start it for you to try by hand, prove its
acceptance criteria, bring its branch up
to date and merge it, review what a release ships before it goes, keep a fork's branch that gathers its open pull requests, and follow what waits on you there; two of them chain the others. Install it from Claude Code:

```
/plugin install pacenotes --marketplace Toilal/pacenotes
```

or from Codex, which reads its own version of the skills, in `codex-skills/`:

```
codex plugin marketplace add Toilal/pacenotes@main
codex plugin add pacenotes@pacenotes
```

See the [project's README](https://github.com/Toilal/pacenotes/blob/main/README.md).

## What it runs, reads and stores

- **Runs** `uv run -q --script scripts/pacenotes`, which calls the GitHub CLI `gh` or
  the GitLab CLI `glab` (`glab api`), whichever host the checkout's remote is on, with
  your login, `ssh -G` to read the host an SSH alias of the remote stands for, under
  Codex `codex debug models` to find the newest model of a family the configuration
  names, and
  `git` in your checkout: it reads the repository's
  settings, labels, issues and comments; when asked, creates or updates pacenotes'
  labels, renames those under an old name (or, when the new one is there already, gives it
  to their issues and pull requests, then deletes the old one), writes and commits the
  templates of the issues and of the pull requests into `.github/` (`.gitlab/` on
  GitLab), writes one line in
  the repository's `CLAUDE.md` or `AGENTS.md` saying where the decisions are (unless
  `decisions: false`), committing it never, and,
  when asked, gives pacenotes' labels to the open issues carrying one of the repository's own (`setup`), opens issues (`new`), changes an issue's labels (`set`), the sections and readiness
  boxes of its description (`section --fill`, `check`) and the marks on its acceptance
  criteria (`ac`), keeps the review in a comment of its pull request, taking there one
  still on the issue (`review`), rewrites issues on their
  template (`adopt`), writes a decision's file in `.pacenotes/decisions/`, committing
  nothing (`decisions add`), puts the main checkout on an issue's branch when
  `implement.worktree` is `false` (`start`),
  pushes the current branch and opens or updates its pull request, whose description
  says in a hidden comment the commit it was written at (`pr`), or only pushes one of
  your pull requests, never over commits its branch here did not hold (`pr --pr`), merges it,
  deletes its branch on origin and pulls the main checkout, taken back to the default
  branch and its merged branch deleted when it was on it (`merge`), reads its
  checks (`checks`), and, in a fork's checkout, builds the branch that gathers its open
  pull requests in a worktree under `.pacenotes/integrate/`, replaces that branch by a
  forced push to the fork, never over a push it has not seen, and fast-forwards the fork's
  default branch, or resets it when given the commit to leave (`integrate`), builds in the same way, under
  `.pacenotes/stack/`, the local branch a change that needs several of them starts from
  (`stack`), changes the fork's
  configuration, a file beside its notes, by a commit it pushes to the fork (`fork`), reads what others
  wrote on the issues, pull requests and Discussions you take part in upstream (`follow`), and posts
  there a reply whose text you approved (`reply`).
- The skills also have Claude run `git` directly, for the commits, as each skill says. When Claude Code's advisor is on, the `refine`,
  `implement` and `review` skills consult it once at the decision each names (unless
  `advisor: false`); none turns it on. The `ideate` skill has it search the web for
  comparable projects. The `audit` skill has it launch one agent per axis, on the model
  `audit.model` names (`fable` unless set), which reads the code, the docs and the
  templates, runs nothing of the application and changes nothing. The `preview` skill
  has it start the repository's application in the background, on the issue's branch,
  open its page with the system's opener (`xdg-open`, `open`, `start`) and stop it at
  the end; it may offer to write how the application starts as a skill of the project,
  for you to commit.
- **Pre-approves** only these commands: those that only read (`labels`, `next`,
  `issues`, `show`, `search`, `template`, `branch`, `base`,
  `main-checkout`, `config`, `checks`, `prerelease`, `follow`);
  `decisions`,
  which lists the decisions or writes one in a file of the checkout, never on the host;
  `prototype`, which makes or removes an issue's folder `.pacenotes/prototype/<N>/` in
  the main checkout, adding it to the repository's `info/exclude` when `.gitignore`
  lacks it; `set`, `check`, `section`, `ac`, `seal` and `review`, which change one
  issue's labels, readiness boxes, sections, acceptance criteria and their seal, or the
  review comment of its pull request. `start`, `pr`, `merge`, `integrate`, `stack`, `fork` and `reply` always ask. Any command reads a file it is given only in
  the checkout or the temporary folder, and writes to no other repository than the
  checkout's, but `new`, which always asks. A fork's checkout has two: its issues and
  pull requests are those of its `upstream` remote, its branches go to `origin`. There,
  the commands that change an issue or a review also commit to the fork's branch
  `pacenotes` and push it to `origin`, and those that read an issue fetch it.
- **Needs** [uv](https://docs.astral.sh/uv/getting-started/installation/) 0.5.17 or newer (`uv self update`): at the first
  run, it downloads Python 3.12 or newer if the machine has none, and the libraries
  the script's header and its lock file `scripts/pacenotes.lock` name, then keeps them
  in its own folders (`uv cache dir`, `uv python dir`). The runs after it need no
  network.
- **Reads** its configuration, when there is one: `~/.pacenotes/config.yaml`,
  `pacenotes.yaml` in Claude Code's folder and `.pacenotes/config.yaml` in the
  repository, or `config.yaml` on a fork's branch `pacenotes`
  ([docs/configuration.md](https://github.com/Toilal/pacenotes/blob/main/docs/configuration.md)).
  For an issue being built (`next`, `show`), the files Claude Code keeps of its
  sessions running on the machine (`sessions/*.json` in its folder): their process and
  the folder each works in, to tell whether one holds the issue.
- **Stores** nothing else on the machine: the state is the issues on their host, and the
  decisions are files of the repository, versioned with its code. With `host: files`,
  the host is the repository itself: the issues are Markdown files on its branch
  `pacenotes`, checked out at `.pacenotes/store/`, with each branch's change
  request and its review, committed there and never pushed by pacenotes
  ([docs/cli.md](https://github.com/Toilal/pacenotes/blob/main/docs/cli.md#issues-in-files)).
  In a fork's checkout, what upstream does not take, and the fork's configuration, are on the fork's branch
  `pacenotes`, checked out at `.pacenotes/store/` of the main checkout and left out
  of git by `info/exclude`
  ([docs/cli.md](https://github.com/Toilal/pacenotes/blob/main/docs/cli.md#the-forks-notes)).
  The `prototype` skill keeps an issue's throwaway code in `.pacenotes/prototype/<N>/`
  of the main checkout, which `.gitignore` or `info/exclude` keeps out of git, until it
  removes it or
  `merge` does. A build of `integrate` is in `.pacenotes/integrate/` until it is pushed or
  dropped, one of `stack` in `.pacenotes/stack/` until it is finished or dropped.
- **Hooks** (`hooks/hooks.json`), in a repository set up with pacenotes (its
  `.pacenotes/config.yaml`, an issue template carrying pacenotes' marker, or the
  line `setup` adds to its `CLAUDE.md` or `AGENTS.md`): at session
  start, `pacenotes hook session-start` asks Claude to end each turn that called tools
  with three lines, what is still running, what comes next and what it waits for from
  you; at each stop, `pacenotes hook stop` reads the end of the session's transcript and,
  when that turn called tools and its last message lacks those lines, asks for them
  once. Neither runs `gh` nor `glab`, nor stores anything. With `status_block: false` they ask
  for nothing, though the transcript's end is still read, before the configuration;
  without uv they do nothing.
- No network request of its own beyond `gh` or `glab` and uv's downloads.

## In Claude Code's sandbox

Claude Code's sandbox lets a command write only in the working directory and its
temporary folder, and asks before it reaches a new host. uv writes to its cache at every
run, to take a lock, and at the first one downloads what is missing into its cache and
its Python folder. So that the skills run in the sandbox:

1. Add uv's two folders, those `uv cache dir` and `uv python dir` print, to
   `sandbox.filesystem.allowWrite` in your Claude Code settings. On Linux, create them
   first: `mkdir -p "$(uv cache dir)" "$(uv python dir)"`.

```json
{
  "sandbox": {
    "filesystem": { "allowWrite": ["~/.cache/uv", "~/.local/share/uv/python"] }
  }
}
```

2. At the first run, allow the hosts uv downloads from when Claude Code asks about
   them, or list them in `sandbox.network.allowedDomains`. The runs after it need no
   network of their own.

## In Codex's sandbox

Codex's `workspace-write` sandbox lets a command write only in the working directory,
with no network, and keeps `.git` read-only. uv writes to its cache at every run and
downloads what is missing at the first one; almost every pacenotes command asks the
host's CLI, over the network. So that the skills run in the sandbox, add uv's two
folders, those `uv cache dir` and `uv python dir` print, as absolute paths to
`writable_roots`, and allow the network, in `~/.codex/config.toml`:

```toml
[sandbox_workspace_write]
writable_roots = ["/home/you/.cache/uv", "/home/you/.local/share/uv/python"]
network_access = true
```

The commits, the pushes and `git worktree` write to `.git`: Codex asks before each,
unless you approve them for the session.
