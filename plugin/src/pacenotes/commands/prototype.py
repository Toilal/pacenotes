"""The folder where an issue's throwaway prototype lives: `.pacenotes/prototype/<N>/`
of the main checkout, so that it can import the project's code, kept out of git by
the repository's `.gitignore`, else by its `info/exclude`: a tracked file left changed
in the main checkout would keep it from being pulled, and the files host from
merging."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from pacenotes import git
from pacenotes.host import Host
from pacenotes.numbers import slug

FOLDER = Path(".pacenotes") / "prototype"
IGNORED = f"/{FOLDER.as_posix()}/"


def folder(main: Path, number: int) -> Path:
    return main / FOLDER / slug(number)


def remove(main: Path, number: int) -> bool:
    """Deletes whatever is at the issue's prototype; False when there was nothing."""
    found = folder(main, number)
    git.check_local_folder(main, found.parent)
    if found.is_symlink() or found.is_file():
        found.unlink()
    elif found.is_dir():
        shutil.rmtree(found)
    else:
        return False
    return True


def run(args: argparse.Namespace, host: Host) -> int:
    main = git.main_checkout(Path.cwd())
    made = folder(main, args.number)
    try:
        if args.remove:
            print(
                f"{made}: {'removed' if remove(main, args.number) else 'already gone'}"
            )
            return 0
        git.check_local_folder(main, made)
        made.mkdir(parents=True, exist_ok=True)
        if not git.ignores(main / ".gitignore", IGNORED):
            exclude = git.exclude_file(main)
            if git.ignore(exclude, IGNORED):
                sys.stderr.write(
                    f"{exclude}: {IGNORED} added, as .gitignore lacks it "
                    "(`pacenotes setup --apply` adds it there)\n"
                )
    except OSError as error:
        sys.stderr.write(f"pacenotes: {made}: {error.strerror or error}\n")
        return 1
    print(made)
    return 0
