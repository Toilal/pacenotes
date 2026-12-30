# Security policy

## Supported versions

Only the latest release gets fixes: the version on `main`, on PyPI and in the plugin
marketplace. Plugin users get it with `claude plugin update pacenotes@pacenotes`, CLI
users with `uv tool upgrade pacenotes`.

## Reporting a vulnerability

Do not open a public issue. Report it privately through GitHub's private vulnerability
reporting: https://github.com/Toilal/pacenotes/security/advisories/new.

Include the version (`pacenotes --version`), the Claude Code version, what an attacker
controls (an issue's text, a label, a repository file…) and what they get, and the
steps to reproduce it.

## Scope

pacenotes runs on your machine, as you, and reaches GitHub only through `gh`, GitLab
only through `glab`, with your login. Its skills pre-approve the `pacenotes` commands
that only read (`labels`, `next`, `issues`, `show`, `search`, `template`, `branch`,
`base`, `main-checkout`, `config`, `checks`, `prerelease`, `follow`), those that change one issue as asked (`set`, `check`,
`section`, `ac`, `seal`, `review`), `decisions`, which lists the decisions or writes one
in a file of the checkout, and `prototype`, which makes or removes an issue's folder
`.pacenotes/prototype/<N>/` in the main checkout, whichever worktree it runs from, and
adds that folder to the repository's `info/exclude` when `.gitignore` lacks it;
everything else Claude runs meets your permission rules. `fork`, which changes a fork's
configuration, turns gates off and says whose pull requests are gathered, is among these.
`reply` posts in public, a text the `fork-follow` skill has you approve first, word for
word. `prerelease` fetches origin's
tags and default branch first, and `base` that branch, as `git fetch` does. Whether pre-approved or not, a
command reads a file it is given only in the checkout or the temporary folder, writes no
file at a path it is given, and writes to no other repository than the checkout's, but
`new`, which always asks. A fork's checkout has two, told by its remotes: its issues and
pull requests are `upstream`'s, its branches are pushed to `origin`. There, the commands
that change an issue or a review also commit what upstream does not take to the fork's
branch `pacenotes` and push it to `origin`, and those that read an issue fetch it.

The reviewer of a review pass, an agent of your session, reads the checkout and runs one
command that writes: `pacenotes review NUMBER pass FILE`, which records its answer in
the review comment of the pull request.

In scope: anything an issue's text, a label or a repository file can do to make
pacenotes or its pre-approved commands act beyond what they say, or data leaving the
machine other than through the calls to the host the skills describe.

Out of scope: what Claude does with content you let it read (issue text is untrusted
input to Claude, as any other), commands you or your rules allowed, and
vulnerabilities in Claude Code, `gh` or `glab`.
