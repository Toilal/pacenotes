"""The fork's configuration, changed on the branch of its notes: see `fork_config`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pacenotes import config, contribution, fork_config, git, notes, store
from pacenotes.host import Host

SHOWN = (store.PLACE / notes.CONFIG).as_posix()


def run(args: argparse.Namespace, host: Host) -> int:
    contribution.needed(Path.cwd())
    root = git.top(Path.cwd())
    name = args.key
    value = fork_config.GONE
    if args.action == "set":
        value = fork_config.value_of(name, args.value)
    started = _write(root, name, value)
    hidden = config.hiding(root, name)
    if started:
        when = "once no checkout has it" if hidden else "any more"
        print(
            f"{SHOWN} starts from {config.REPO_FILE.as_posix()} of {started}, which is "
            f"of no use {when} and is left there"
        )
    if hidden:
        sys.stderr.write(
            f"pacenotes: {hidden} hides {name} of {SHOWN}: it is read first\n"
        )
    return 0


def _write(root: Path, name: str, value: object) -> str:
    """Changes the key, and gives the branch whose file the new one started from, ''
    when it did not."""
    removing = value is fork_config.GONE
    started, changed, last = "", False, ""

    def change(file: notes.ConfigFile) -> None:
        nonlocal started, changed, last
        started, changed = "", False
        text, shown = file.text, SHOWN
        if text is None:
            noted = config.noted_file(root, fetched=not file.gone)
            found = noted or config.committed_file(root)
            if found:
                text, shown = found.text, found.shown
                started = found.branch
        before = text or ""
        if removing:
            after = fork_config.drop(before, name, shown)
        else:
            after = fork_config.put(before, name, value, shown)
        changed = after != before
        if removing and not changed and file.gone:
            last = _fetched(root, name)
        known = config.settable(name) or name in config.GROUPS
        if removing and not changed and not known:
            raise config.ConfigError(f"fork unset: {name} is no key")
        if changed or (file.text is None and not removing):
            file.text = after

    told = f"{'unset' if removing else 'set'} {name}"
    notes.Notes.at(root).change_config(told, change)
    if last:
        ref = store.dropped(last, root)
        aside = f"git update-ref {ref} {last}"
        gone = f"git update-ref -d {store.TRACKED} {last}"
        print(
            f"{name}: not set in {SHOWN}, but in the last fetch of notes that origin "
            f"has no more, read until a change is written: set that fetch aside now, "
            f"all its notes and keys with it, at {ref}, with `{aside} && {gone}`"
        )
    elif removing:
        print(f"{name}: unset in {SHOWN}" if changed else f"{name}: not set in {SHOWN}")
    elif changed:
        print(f"{name}: set in {SHOWN}")
    else:
        print(f"{name}: already so in {SHOWN}")
    return started if changed or not removing else ""


def _fetched(root: Path, name: str) -> str:
    """The commit of origin's notes as last fetched when they give the key, those here
    having no configuration, else ''."""
    last = git.tip(store.TRACKED, root)
    if not last or config.noted_file(root, fetched=False):
        return ""
    file = config.noted_file(root)
    given = config.given(file.text or "", file.shown) if file else {}
    found = any(key == name or key.startswith(f"{name}.") for key in given)
    return last if found else ""
