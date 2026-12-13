"""The files a command is given to read: only those of the checkout or of the
temporary folder, their symlinks resolved, so that no command, pre-approved or not,
sends another file of the machine to the host."""

from __future__ import annotations

import tempfile
from pathlib import Path

from pacenotes import git

SCRATCH = Path("/tmp")


class InputError(Exception):
    pass


def _temporary() -> list[Path]:
    """The system's temporary folder, and `/tmp`, where Claude Code keeps its
    scratchpad whatever the system's folder is."""
    folders = (Path(tempfile.gettempdir()), SCRATCH)
    return list(dict.fromkeys(f.resolve() for f in folders if f.is_dir()))


def _checkout(cwd: Path) -> Path | None:
    try:
        return Path(git.run(["rev-parse", "--show-toplevel"], cwd).strip()).resolve()
    except git.GitError:
        return None


def readable(path: Path, cwd: Path) -> bool:
    """Whether `path`, resolved, is in the temporary folder or the checkout `cwd` is
    in."""
    if any(path.is_relative_to(folder) for folder in _temporary()):
        return True
    root = _checkout(cwd)
    return root is not None and path.is_relative_to(root)


def read(given: str, option: str, cwd: Path | None = None) -> str:
    """The text of the file `option` names, refused by option and path when it is
    outside the checkout and the temporary folder, missing, unreadable or not UTF-8."""
    here = cwd or Path.cwd()
    path = (here / given).resolve()
    if not readable(path, here):
        raise InputError(
            f"{option} {given}: pacenotes reads only a file of the checkout or of the "
            f"temporary folder"
        )
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise InputError(f"{option} {given}: no such file") from None
    except UnicodeDecodeError:
        raise InputError(f"{option} {given}: not UTF-8") from None
    except OSError as error:
        raise InputError(f"{option} {given}: {error.strerror or error}") from None
