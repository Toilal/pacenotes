# Development

```sh
uv sync
uv run pre-commit install
uv run pytest
```

Pre-commit runs ruff (lint and format), mypy (strict), `uv lock --script --check` (the
lock of `plugin/scripts/pacenotes` matches its header) and commitizen (Conventional
Commits). The skills run that script with `uv run --script`: its header asks for the
Python and the libraries `pyproject.toml` does (`tests/test_script.py`), and after a
change of either, `uv lock --script plugin/scripts/pacenotes` locks them again. The
plugin is the `plugin/` folder, and only it ships: the tests, the docs and the tooling
stay outside.

```sh
claude plugin validate --strict --profile directory plugin   # the plugin
claude plugin validate --strict .                            # the marketplace
```

See [`.claude/CLAUDE.md`](../.claude/CLAUDE.md) for the code layout and its
constraints.

## Writing a skill

A skill is written once, in `skills/<name>/SKILL.md`; `plugin/skills/` (Claude Code's
version) and `plugin/codex-skills/` (Codex's) are converted from it, never edited by
hand:

```sh
uv run python -m pacenotes.skill_versions           # write both versions
uv run python -m pacenotes.skill_versions --check   # what CI and pre-commit run
```

What only one assistant must read goes between `<!-- assistant:claude -->` and
`<!-- /assistant:claude -->`, or the same with `codex`, on lines of their own or within
a line. Codex's version keeps only `name` and `description` in its front matter, and
reads "what it was given: the args of the skill that runs it, else the user's
request" for `$ARGUMENTS` and `<plugin>` for `${CLAUDE_PLUGIN_ROOT}`:
anything else only Claude Code has goes in a `claude` block, next to the `codex` one
that stands for it.

To try the Codex version, add the clone as a marketplace in a throwaway Codex home:

```sh
export CODEX_HOME="$(mktemp -d)"
codex plugin marketplace add "$PWD" && codex plugin add pacenotes@pacenotes
codex debug prompt-input | grep -o 'pacenotes:issue-[a-z]*' | sort -u
```

## Running your working copy as the plugin

Link the clone's `plugin/` folder into the `skills/` folder of your Claude config dir
(`~/.claude`, or `$CLAUDE_CONFIG_DIR` if you set it):

```sh
ln -s "$PWD/plugin" "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills/pacenotes"
claude plugin list    # shows pacenotes@skills-dir
```

Claude Code loads it straight from the folder: Python changes apply at the next call,
`skills/` and `plugin.json` changes to new sessions (or after `/reload-plugins`).
Uninstall a `/plugin install`ed copy first so the two don't both run.
