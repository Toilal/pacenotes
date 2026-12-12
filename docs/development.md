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
