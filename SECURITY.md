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
`config`, `decisions`, `checks`) and those that change one issue as asked (`set`,
`check`, `section`, `ac`, `review`); everything else Claude runs meets your permission
rules.

The reviewer of a review pass, an agent of your session, reads the checkout and runs one
command that writes: `pacenotes review NUMBER pass FILE`, which records its answer in
the review comment of the pull request.

In scope: anything an issue's text, a label or a repository file can do to make
pacenotes or its pre-approved commands act beyond what they say, or data leaving the
machine other than through the calls to the host the skills describe.

Out of scope: what Claude does with content you let it read (issue text is untrusted
input to Claude, as any other), commands you or your rules allowed, and
vulnerabilities in Claude Code, `gh` or `glab`.
