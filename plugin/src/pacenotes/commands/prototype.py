"""The folder where an issue's throwaway prototype lives: `.pacenotes/prototype/<N>/`
of the main checkout, so that it can import the project's code, kept out of git by
the repository's `.gitignore`."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from pacenotes import git
from pacenotes.host import Host

FOLDER = Path(".pacenotes") / "prototype"
IGNORED = f"/{FOLDER.as_posix()}/"


def folder(main: Path, number: int) -> Path:
    return main / FOLDER / str(number)


def remove(main: Path, number: int) -> bool:
    """Deletes the issue's prototype; False when there was none."""
    found = folder(main, number)
    if not found.is_dir():
        return False
    shutil.rmtree(found)
    return True


def run(args: argparse.Namespace, host: Host) -> int:
    main = git.main_checkout(Path.cwd())
    if args.remove:
        if remove(main, args.number):
            print(f"{folder(main, args.number)}: removed")
        else:
            print(f"{folder(main, args.number)}: already gone")
        return 0
    if git.ignore(main / ".gitignore", IGNORED):
        sys.stderr.write(
            f".gitignore: {IGNORED} added, not committed "
            "(`pacenotes setup --apply` commits it)\n"
        )
    made = folder(main, args.number)
    made.mkdir(parents=True, exist_ok=True)
    print(made)
    return 0
