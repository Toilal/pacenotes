"""The local git checkout: the templates `setup` writes are committed through it, a
pull request's branch pushed from it."""

from __future__ import annotations

import contextlib
import ctypes
import errno
import fnmatch
import getopt
import getpass
import hashlib
import itertools
import os
import re
import secrets
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Collection, Iterator, Mapping, Sequence
from pathlib import Path
from urllib.parse import unquote


class GitError(Exception):
    pass


REF_RACE = re.compile(
    r"cannot lock ref|incorrect old value provided|Unable to create .*\.lock"
)
RELEASE = re.compile(r"v?\d+\.\d+\.\d+")
FETCH_WAIT = (0.5, 1, 2)
UNKNOWN = "unknown"
USERINFO = re.compile(r"(?<=://)[^/\s]*@")


def anonymous(told: str) -> str:
    """What git says, its addresses without the user and password they may hold."""
    return USERINFO.sub("", told)


def run(
    args: Sequence[str],
    cwd: Path,
    *,
    missing_ok: bool = False,
    strict: bool = False,
    hooks: bool = True,
    index: Path | None = None,
    env: Mapping[str, str] | None = None,
    given: str = "",
) -> str:
    """Runs git, which reads `given` when there is some; without `hooks`, none of the
    repository's hooks runs."""
    if index:
        env = {**(os.environ if env is None else env), "GIT_INDEX_FILE": str(index)}
    options = [] if hooks else ["-c", f"core.hooksPath={os.devnull}"]
    command = ["git", *options, *args]
    if strict:
        # Preserve CR and CRLF in paths. Text mode normalizes both to LF.
        raw = subprocess.run(
            command, cwd=cwd, env=env, capture_output=True, check=False
        )
        if raw.returncode:
            told = raw.stderr.decode("utf-8", errors="replace").strip()
            raise GitError(anonymous(told))
        return raw.stdout.decode("utf-8")
    done = subprocess.run(
        command,
        cwd=cwd,
        env=env,
        input=given or None,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if missing_ok and done.returncode == 1 and not done.stderr and not done.stdout:
        return ""
    if done.returncode != 0:
        told = done.stderr.strip() or f"`git {' '.join(args)}` failed"
        raise GitError(anonymous(told))
    return done.stdout


def _base_remote(cwd: Path) -> str:
    # contribution imports git.
    from pacenotes import contribution

    return contribution.base_remote(cwd)


def fetch(base: str, cwd: Path, remote: str = "origin", *more: str) -> None:
    """Fetches `base`, and `more` refs with it, from the remote, again when another
    fetch of the repository, from one of its worktrees, was moving the same refs."""
    for wait in (*FETCH_WAIT, None):
        try:
            run(["fetch", "--quiet", remote, base, *more], cwd)
            return
        except GitError as error:
            if wait is None or not REF_RACE.search(str(error)):
                raise
            time.sleep(wait)


def branch(cwd: Path) -> str:
    name = run(["branch", "--show-current"], cwd).strip()
    if not name:
        raise GitError("HEAD is detached: check a branch out first")
    return name


def review_ssh_endpoint(root: Path, alias: str, port: str | None) -> dict[str, str]:
    """Resolve the destination in one OpenSSH query, preserving option order.
    Never execute the checkout's SSH command or read a file it specifies."""
    command = os.environ.get("GIT_SSH_COMMAND")
    if command is None:
        command = run(
            ["config", "--default", "", "--get", "core.sshCommand"], root
        ).removesuffix("\n")
        if not command and Path(os.environ.get("GIT_SSH", "ssh")).name != "ssh":
            return {}
    args: list[str] = []
    if command:
        try:
            words = shlex.split(command)
            if not words or Path(words[0]).name != "ssh":
                return {}
            options, rest = getopt.getopt(
                words[1:],
                "46AaCfGgKkMNnqsTtVvXxYyB:b:c:D:E:e:F:I:i:J:L:l:m:O:o:P:p:Q:R:S:W:w:",
            )
        except (ValueError, getopt.GetoptError):
            return {}
        if rest:
            return {}
        for option, value in options:
            if option == "-F" and value not in ("none", "/dev/null"):
                return {}
            if option in ("-p", "-P", "-l", "-F") or (
                option == "-o"
                and re.match(r"\s*(hostname|port|tag|user)(?:[=\s]|$)", value, re.I)
            ):
                args.extend((option, value))
    if port:
        args.extend(("-p", port))
    args.append(f"git@{alias}")
    return ssh_config(*args, cwd=root)


def first_merge_ref(branch: str, root: Path) -> str | None:
    """Git tracks the first merge value, even if a later one is empty.
    A missing key exits 1. A configured blank value still has a terminator."""
    key = f"branch.{branch}.merge"
    values = run(["config", "--null", "--get-all", key], root, missing_ok=True)
    return values.partition("\0")[0] if values else None


def main_checkout(cwd: Path) -> Path:
    """The repository's main working tree, whichever worktree `cwd` is in. In a bare
    clone, which has none, the worktree on the bare repository's `HEAD` branch, else
    the first one listed: git lists them by path, so the first changes as worktrees
    are added, while the default branch's stays."""
    first, *others = _listed(cwd)
    if "bare" not in first:
        return _main_working_tree(first, cwd)
    trees = [entry for entry in others if _worktree_path(entry).is_dir()]
    if not trees:
        raise GitError(f"{_worktree_path(first)} is bare, with no working tree")
    head = f"branch {_head_branch(_worktree_path(first))}"
    on_head = [entry for entry in trees if head in entry]
    return _worktree_path((on_head or trees)[0])


def _main_working_tree(first: list[str], cwd: Path) -> Path:
    """The main checkout of a repository that is not bare, `first` being the entry git
    lists it with: the git folder, where that one is kept elsewhere."""
    if not linked(cwd):
        with contextlib.suppress(GitError):
            return top(cwd)
    shared = common(cwd)
    named = _named_working_tree(shared)
    if named:
        return named
    listed = _worktree_path(first)
    if listed.resolve() != shared and not _lacks_its_files(listed, shared):
        return listed
    raise GitError(
        f"the git folder of this repository is kept elsewhere, in {shared}, and its "
        f"`core.worktree` names no checkout of it: run this from the main checkout, or "
        f"name that one with `{_naming(shared)}`"
    )


def _lacks_its_files(listed: Path, shared: Path) -> bool:
    """Whether none of the files the main checkout tracks is in that folder: git lists
    the parent of any git folder named `.git`, also of one kept elsewhere. With no file
    tracked, nothing tells the two apart."""
    asked = [f"--git-dir={shared}", f"--work-tree={listed}", "ls-files", "-z"]
    try:
        tracked = run(asked, listed).split("\0")[:-1]
    except GitError:
        return False
    return bool(tracked) and not any(os.path.lexists(listed / name) for name in tracked)


def _named_working_tree(shared: Path) -> Path | None:
    """The main checkout `core.worktree` names in that git folder, None without one.
    Git, given the folder from inside it, answers the folder itself when the key is
    unset."""
    try:
        asked = [f"--git-dir={shared}", "rev-parse", "--show-toplevel"]
        named = Path(run(asked, shared).removesuffix("\n"))
        if named.resolve() == shared or not named.is_dir():
            return None
        if common(named) == shared and not linked(named):
            return named
    except GitError:
        pass
    return None


def _naming(shared: Path) -> str:
    """The command that names the main checkout in that git folder. Under
    `extensions.worktreeConfig`, the shared file would name it for every worktree."""
    options = ["config"]
    asked = ["config", "--type=bool", "--get", "extensions.worktreeConfig"]
    if run([f"--git-dir={shared}", *asked], shared, missing_ok=True).strip() == "true":
        options.append("--worktree")
    git_dir = shlex.quote(f"--git-dir={shared}")
    return f"git {git_dir} {' '.join(options)} core.worktree MAIN_CHECKOUT"


def misplaced(folder: Path, cwd: Path) -> Path | None:
    """Where the worktree that belongs in that folder of the main checkout is, when it
    is in the folder git lists in place of that checkout; None otherwise."""
    first, *others = _listed(cwd)
    listed = _worktree_path(first)
    if "bare" in first or listed.resolve() == main_checkout(cwd).resolve():
        return None
    found = (listed / folder).resolve()
    there = [_worktree_path(entry) for entry in others]
    return next((at for at in there if at.resolve() == found and at.is_dir()), None)


def top(cwd: Path) -> Path:
    """The root of the checkout `cwd` is in."""
    return Path(run(["rev-parse", "--show-toplevel"], cwd).removesuffix("\n"))


def _git_folder(option: str, cwd: Path) -> Path:
    """The folder that option of `git rev-parse` asks for. Git before 2.31 gives it
    from `cwd`, and has no option for an absolute one."""
    return Path(cwd, run(["rev-parse", option], cwd).removesuffix("\n")).resolve()


def common(cwd: Path) -> Path:
    """The git folder every worktree of the repository shares."""
    return _git_folder("--git-common-dir", cwd)


def linked(cwd: Path) -> bool:
    """Whether `cwd` is in a worktree added to the repository, not in its main
    checkout."""
    return _git_folder("--git-dir", cwd) != common(cwd)


def switch(name: str, cwd: Path, *options: str) -> None:
    """Checks the branch out, writing over no ignored file. Which one is checked out
    tells whether it was done: git also fails for a post-checkout hook that does,
    once the branch is switched."""
    try:
        run(["switch", "--quiet", "--no-overwrite-ignore", *options], cwd)
    except GitError:
        if run(["branch", "--show-current"], cwd).strip() != name:
            raise


def pull(cwd: Path) -> None:
    """Fast-forwards the branch checked out to the one it follows, writing over no
    ignored file, which `git pull` would."""
    run(["fetch", "--quiet"], cwd)
    asked = ["rev-parse", "--path-format=absolute", "--git-path", "FETCH_HEAD"]
    file = Path(run(asked, cwd).removesuffix("\n"))
    fetched = file.read_text(encoding="utf-8", errors="replace")
    # With nothing to merge in FETCH_HEAD, `git merge` says it is up to date.
    if all("\tnot-for-merge\t" in line for line in fetched.splitlines()):
        raise GitError(f"{branch(cwd)} follows no branch origin has")
    run(["merge", "--quiet", "--ff-only", "--no-overwrite-ignore", "FETCH_HEAD"], cwd)


def follow_upstream(base: str, cwd: Path) -> None:
    """Fast-forwards the branch checked out to `base` as `upstream` gives it: in
    contribution mode, the one it follows is the fork's, which the merge left as is."""
    ahead = ["merge", "--quiet", "--ff-only", "--no-overwrite-ignore"]
    run([*ahead, upstream(base, cwd)], cwd)


def default_branch(cwd: Path) -> str:
    """The branch the checkout plays as the default one: a bare clone's `HEAD` branch,
    else the main checkout's, wherever `cwd` is."""
    first = worktrees(cwd)[0]
    if "bare" not in first:
        return branch(_worktree_path(first))
    name = _head_branch(_worktree_path(first)).removeprefix("refs/heads/")
    if not name:
        raise GitError(f"{_worktree_path(first)} is bare with a detached HEAD")
    return name


def worktrees(cwd: Path) -> list[list[str]]:
    """The repository's worktrees, each the lines git lists it with, the main checkout
    by its own path wherever its git folder is; when nothing names it, by what git
    gives, with the line `UNKNOWN`."""
    first, *others = _listed(cwd)
    if "bare" not in first:
        try:
            main = _main_working_tree(first, cwd)
            first = [f"worktree {main}", *first[1:]]
        except GitError:
            first = [*first, UNKNOWN]
    return [first, *others]


def _listed(cwd: Path) -> list[list[str]]:
    """The worktrees as git lists them, each path whole: `-z` keeps a newline in a
    path. A git older than 2.36 refuses it, in the words of the user's locale: the
    listing is then read without it, and a real failure is raised by that second
    call."""
    try:
        listed = run(["worktree", "list", "--porcelain", "-z"], cwd)
    except GitError:
        plain = run(["worktree", "list", "--porcelain"], cwd).split("\n\n")
        return [entry.splitlines() for entry in plain if entry.strip()]
    entries: list[list[str]] = [[]]
    for field in listed.split("\0"):
        if field:
            entries[-1].append(field)
        elif entries[-1]:
            entries.append([])
    return [entry for entry in entries if entry]


def _worktree_path(entry: list[str]) -> Path:
    return Path(entry[0].removeprefix("worktree "))


def _head_branch(bare: Path) -> str:
    try:
        return run(["symbolic-ref", "--quiet", "HEAD"], bare).strip()
    except GitError:
        return ""


def exclude_file(cwd: Path) -> Path:
    """The repository's `info/exclude`, which every worktree of it reads."""
    common = run(["rev-parse", "--path-format=absolute", "--git-common-dir"], cwd)
    return Path(common.strip()) / "info" / "exclude"


def ignores(ignore_file: Path, line: str) -> bool:
    return line in ignore_text(ignore_file).splitlines()


def ignore_text(ignore_file: Path) -> str:
    """An ignore file as text, whatever its encoding: git reads it as bytes."""
    if not ignore_file.exists():
        return ""
    return ignore_file.read_bytes().decode("utf-8", errors="replace")


def ignore(ignore_file: Path, line: str) -> bool:
    """Adds `line` to this ignore file, its bytes and line endings kept; False when it
    was there."""
    if ignores(ignore_file, line):
        return False
    data = ignore_file.read_bytes() if ignore_file.exists() else b""
    newline = b"\r\n" if b"\r\n" in data else b"\n"
    before = data if not data or data.endswith(b"\n") else data + newline
    ignore_file.parent.mkdir(parents=True, exist_ok=True)
    ignore_file.write_bytes(before + line.encode("utf-8") + newline)
    return True


def status(path: str, cwd: Path) -> str:
    """A file's two-letter `git status` code against HEAD, empty when unchanged."""
    return run(["status", "--porcelain", "--untracked-files=all", "--", path], cwd)[:2]


def indexed(path: str, cwd: Path) -> bytes:
    """A file's bytes as the index holds them, none when it holds none: read as they
    are, where a diff may be withheld (a binary attribute) or decoded."""
    done = subprocess.run(
        ["git", "cat-file", "blob", f":{path}"], cwd=cwd, capture_output=True
    )
    return done.stdout if done.returncode == 0 else b""


def blob_id(data: bytes, cwd: Path) -> str:
    """The id of the blob of these bytes, as they are."""
    return _hash_object(data, cwd, "--no-filters")


def blob(name: str, cwd: Path) -> bytes:
    """The bytes of the blob of that id."""
    done = subprocess.run(
        ["git", "cat-file", "blob", name], cwd=cwd, capture_output=True, check=False
    )
    if done.returncode != 0:
        raise GitError(done.stderr.decode("utf-8", errors="replace").strip())
    return done.stdout


def _hash_object(data: bytes, cwd: Path, *options: str) -> str:
    done = subprocess.run(
        ["git", "hash-object", *options, "--stdin"],
        cwd=cwd,
        input=data,
        capture_output=True,
        check=False,
    )
    if done.returncode != 0:
        raise GitError(done.stderr.decode("utf-8", errors="replace").strip())
    return done.stdout.decode().strip()


def entry(path: str, cwd: Path, index: Path | None = None) -> tuple[str, str] | None:
    """A file's mode and blob id in the index, or in this copy of it; none when it
    holds none."""
    env = {**os.environ, "GIT_INDEX_FILE": str(index)} if index else None
    listed = subprocess.run(
        ["git", "ls-files", "--stage", "--", path],
        cwd=cwd,
        env=env,
        capture_output=True,
        encoding="utf-8",
        check=False,
    ).stdout.split()
    return (listed[0], listed[1]) if len(listed) > 1 else None


def staged_as(path: str, cwd: Path) -> tuple[str, str] | None:
    """The mode and blob id `git add` would stage for a file, read from a copy of
    the index: its filters, line-ending conversions and what the index already holds
    all apply, and a file git takes as unchanged is read again. None when git would
    not add it."""
    index = Path(
        run(["rev-parse", "--path-format=absolute", "--git-path", "index"], cwd).strip()
    )
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / "index"
        if index.exists():
            shutil.copyfile(index, copy)
        env = {**os.environ, "GIT_INDEX_FILE": str(copy)}
        read_again = ["--no-assume-unchanged", "--no-skip-worktree"]
        subprocess.run(
            ["git", "update-index", *read_again, "--", path],
            cwd=cwd,
            env=env,
            capture_output=True,
            check=False,
        )
        added = subprocess.run(
            ["git", "add", "--", path], cwd=cwd, env=env, capture_output=True
        )
        if added.returncode != 0:
            return None
        return entry(path, cwd, copy)


def ssh_config(alias: str, *args: str, cwd: Path | None = None) -> dict[str, str]:
    """The destination OpenSSH would use without connecting to it."""
    try:
        shown = subprocess.run(
            ["ssh", "-G", alias, *args],
            cwd=cwd,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    return dict(
        re.findall(
            r"^(hostname|port|user|proxycommand|proxyjump|hostkeyalias|controlpath)"
            r"[ \t]+([^\r\n]+)$",
            shown,
            re.M,
        )
    )


def local_address(address: str) -> bool:
    return Path(address).is_absolute() or address.startswith("file:///")


def _address(output: str) -> str:
    """Git separates URLs with LF. Other line separators are path characters."""
    value = output.removesuffix("\n")
    return "" if "\n" in value else value


def local_repository(address: str, root: Path) -> Path | None:
    """Resolve local worktrees and bare remotes, including Git's .git fallback."""
    if address.startswith("file:///"):
        # A lossy conversion can conflate distinct Git destinations.
        try:
            address = unquote(address.removeprefix("file://"), errors="strict")
        except UnicodeDecodeError:
            return None
        if "\0" in address:
            return None
    for name in (address.rstrip("/"), address.rstrip("/") + ".git"):
        for candidate in (Path(name) / ".git", Path(name)):
            try:
                directory = _address(
                    run(
                        ["rev-parse", "--resolve-git-dir", str(candidate)],
                        root,
                        strict=True,
                    )
                )
            except UnicodeDecodeError:
                return None
            except GitError:
                continue
            return root / directory if directory else None
    return None


@contextlib.contextmanager
def cleanup_destination(root: Path) -> Iterator[str]:
    """Keep a local repository open from the identity check through deletion.
    If no stable path to the descriptor exists, leave the branch alone."""
    address = origin_destination(root)
    if not local_address(address):
        yield address
        return
    directory = local_repository(address, root)
    if directory is None:
        yield ""
        return
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:
        yield ""
        return
    try:
        pinned = Path(f"/proc/{os.getpid()}/fd/{fd}")
        yield str(pinned) if pinned.is_dir() else ""
    finally:
        os.close(fd)


def _config_keys(root: Path) -> set[str]:
    """Git section and variable names ignore case. Subsections preserve it."""
    names = run(["config", "--name-only", "--list", "-z"], root)
    keys = set()
    for key in names.split("\0"):
        section, _, rest = key.partition(".")
        subsection, dot, variable = rest.rpartition(".")
        keys.add(section.lower() + "." + subsection + dot + variable.lower())
    return keys


def delete_merged(root: Path, head: str, commit: str, address: str) -> None:
    """Use a per-command remote so a concurrent change to origin cannot
    append a second destination. An explicit push URL bypasses pushInsteadOf.
    Copy origin's fetch refspecs so Git updates the usual tracking ref."""
    name = f"pacenotes-{secrets.token_hex(12)}"
    # Git applies insteadOf once. Map a fresh, exact alias straight to
    # the verified destination in the push process, even if a rule for
    # origin or its resolved URL changes between checking and deleting.
    alias = name + ":"
    options = [
        "-c",
        f"remote.{name}.url={alias}",
        "-c",
        f"remote.{name}.pushurl={alias}",
    ]
    env = os.environ.copy()
    # Ordinary addresses work with -c even before Git 2.31. Git splits
    # -c at the first "=". Keep such keys and HTTP user info out of argv.
    if "=" in address or (
        address.startswith(("https://", "http://")) and "@" in address
    ):
        index = int(env.get("GIT_CONFIG_COUNT") or 0)
        env["GIT_CONFIG_COUNT"] = str(index + 1)
        env[f"GIT_CONFIG_KEY_{index}"] = f"url.{address}.insteadOf"
        env[f"GIT_CONFIG_VALUE_{index}"] = alias
    else:
        options.extend(["-c", f"url.{address}.insteadOf={alias}"])
    if (
        _address(run([*options, "ls-remote", "--get-url", name], root, env=env))
        != address
    ):
        raise GitError("cannot verify push destination")
    if address.startswith(("http://", "https://")):
        options.extend(["-c", "http.followRedirects=false"])
        # An empty proxy explicitly disables a general proxy. Keep any
        # credentials in the environment, out of the command line.
        keys = _config_keys(root)
        for key in ("proxy", "proxyauthmethod"):
            if f"remote.origin.{key}" in keys:
                variable = f"PACENOTES_ORIGIN_{key.upper()}"
                value = run(["config", "--get", f"remote.origin.{key}"], root)
                env[variable] = value.removesuffix("\n")
                options.append(f"--config-env=remote.{name}.{key}={variable}")
    try:
        mappings = run(["config", "--get-all", "remote.origin.fetch"], root)
    except GitError:
        mappings = ""
    for refspec in mappings.splitlines():
        options.extend(["-c", f"remote.{name}.fetch={refspec}"])
    ref = f"refs/heads/{head}"
    lease = f"--force-with-lease={ref}:{commit}"
    command = [*options, "push", "--quiet", lease, name, "--delete", ref]
    run(command, root, env=env)


def origin_destination(root: Path) -> str:
    """The sole push address if shared with fetch. Git expands URL rewrites."""
    try:
        # A replacement character could name a different repository.
        fetch = _address(run(["remote", "get-url", "origin"], root, strict=True))
        address = _address(
            run(["remote", "get-url", "--push", "--all", "origin"], root, strict=True)
        )
    except (GitError, UnicodeDecodeError):
        return ""
    if not address or address != fetch:
        return ""
    # Git config alone honors GIT_CONFIG. It might hide a worktree's overrides.
    if "GIT_CONFIG" in os.environ:
        return ""
    try:
        keys = _config_keys(root)
    except GitError:
        return ""
    if keys & {"remote.origin.vcs", "remote.origin.receivepack"}:
        return ""
    if Path(address).is_absolute() or address.startswith("file:///"):
        return address
    if address.startswith(("https://", "http://")):
        if any(
            key.startswith("http.")
            and key.endswith((".curloptresolve", ".followredirects"))
            for key in keys
        ):
            return ""
        return address
    if (
        "core.sshcommand" in keys
        or "GIT_SSH" in os.environ
        or "GIT_SSH_COMMAND" in os.environ
    ):
        return ""
    return address if _direct_ssh(address, root) else ""


def _direct_ssh(address: str, root: Path) -> bool:
    # SSH rules can match the current directory and the remote command.
    authority = r"(?:(?P<user>[\w.][\w.-]*)@)?(?P<host>[\w.][\w.-]*)"
    found = re.fullmatch(
        r"(?:ssh|git\+ssh|ssh\+git)://"
        + authority
        + r"(?P<port>:22)?(?P<path>/[\w./-]+)",
        address,
    ) or re.fullmatch(authority + r":(?P<path>[\w./-]+)", address)
    if not found:
        return False
    host, user = found["host"], found["user"]
    target = f"{user}@{host}" if user else host
    command = f"git-receive-pack '{found['path']}'"
    args = ["-p", "22", target] if found.groupdict().get("port") else [target]
    effective = ssh_config(*args, command, cwd=root)
    return effective == {
        "hostname": host,
        "port": "22",
        "user": user or getpass.getuser(),
    }


def hosted_destination(address: str, url: str, suffix: str) -> bool:
    """Match the full repository of a hosted request, including the server."""
    if not url.endswith(suffix):
        return False
    repo = url.removesuffix(suffix)
    match = re.fullmatch(
        r"https?://([a-zA-Z0-9.-]+(:[0-9]+)?)/([\w.-]+(?:/[\w.-]+)+)", repo
    )
    if not match:
        return False
    server, port, path = match.groups()
    address = address.removesuffix("/")
    if address in (repo, repo + ".git"):
        return True
    return not port and any(
        address in (url, url + ".git")
        for url in (
            f"git@{server}:{path}",
            f"ssh://git@{server}/{path}",
            f"ssh://git@{server}:22/{path}",
        )
    )


def has_remote(cwd: Path) -> bool:
    """Whether the repository has any remote: one not named `origin` still has its
    fetches and pushes tried, and refused by name."""
    return bool(run(["remote"], cwd).strip())


def upstream(base: str, cwd: Path) -> str:
    """Pin the fetched commit even in a single-branch clone, where fetching by
    name can leave origin/<base> missing or stale. Use the local base offline."""
    ref = fetched_base(base, cwd)
    return resolve(f"refs/remotes/{ref}", cwd) if ref != base else base


def fetched_base(base: str, cwd: Path) -> str:
    """The base's ref, up to date: `origin/BASE`, `upstream/BASE` in contribution
    mode, or the local branch with no remote."""
    if not has_remote(cwd):
        return base
    remote = _base_remote(cwd)
    fetch(f"+refs/heads/{base}:refs/remotes/{remote}/{base}", cwd, remote)
    return f"{remote}/{base}"


def fetched_commit(base: str, cwd: Path) -> str:
    """The commit the base is at on its remote, fetched with no ref moved: a push reads
    from them what this clone last knew of the branch it goes over."""
    fetch(f"refs/heads/{base}", cwd, _base_remote(cwd), "--refmap=")
    return resolve("FETCH_HEAD", cwd)


def pushes_elsewhere(cwd: Path) -> bool:
    """Whether a push to origin goes to another address than the one it is read at."""
    asked = ["remote", "get-url"]
    return run([*asked, "--push", "origin"], cwd) != run([*asked, "origin"], cwd)


def push(branch: str, lease: str, cwd: Path) -> None:
    """Pushes the branch to origin, over its history there only when origin still has
    it at `lease`, what `integration.may_go_over` gives, '' for none known. Both sides
    are named: git maps a branch named alone through `remote.origin.push`, whose `+`
    forces the push whatever the lease says."""
    ref, kept = f"refs/heads/{branch}", tracking(branch, cwd)
    leased = [f"--force-with-lease={ref}:{lease}"] if lease else []
    pushed = resolve(ref, cwd)
    try:
        run(["push", *leased, "-u", "origin", f"{ref}:{ref}"], cwd)
    except GitError as error:
        if "[rejected]" not in str(error):
            raise
        tip = lease
        with contextlib.suppress(GitError):
            # A commit taken in by hand may have left the ref of origin's branch behind.
            tip = run(["ls-remote", "origin", ref], cwd).partition("\t")[0]
        if tip != lease and lease and holds(tip, lease, cwd) and holds(ref, tip, cwd):
            push(branch, tip, cwd)
            return
        there = shlex.quote(kept)
        lost = f"`git log {there}..{lease}` names what it lost, not to be put back"
        raise GitError(
            f"{error}\n{branch} moved on origin since this clone last knew it there, "
            f"at {lease or 'no commit'}: left as it is. Before another push, "
            f"{reading(branch, cwd)} reads it{f', then {lost}' if lease else ''}. "
            f"Gone from there: `git update-ref -d {there}`."
        ) from None
    with contextlib.suppress(GitError):
        run(["update-ref", kept, pushed], cwd)


def reading(branch: str, cwd: Path) -> str:
    """The command that reads that branch where a push to origin goes."""
    refspec = shlex.quote(f"+refs/heads/{branch}:{tracking(branch, cwd)}")
    return f'`git fetch "$(git remote get-url --push origin)" {refspec}`'


def forget(branch: str, cwd: Path) -> None:
    """Drops the ref `push` had git write for a branch origin no longer has, which
    `git fetch --prune` leaves in a clone that does not follow that branch."""
    if not _followed(branch, cwd):
        run(["update-ref", "-d", f"refs/remotes/origin/{branch}"], cwd)


def tracking(branch: str, cwd: Path) -> str:
    """The ref this clone keeps what it last read of that branch of origin in."""
    return _followed(branch, cwd) or f"refs/remotes/origin/{branch}"


def _followed(branch: str, cwd: Path) -> str:
    """The ref the clone's own refspecs keep for that branch of origin, '' for none:
    one under `refs/heads/`, as a mirror's, is a branch of this clone."""
    ref = f"refs/heads/{branch}"
    asked = ["config", "--get-all", "remote.origin.fetch"]
    for refspec in run(asked, cwd, missing_ok=True).splitlines():
        source, _, kept = refspec.removeprefix("+").partition(":")
        # A ref's name holds none of the other wildcards `fnmatch` reads.
        if kept.startswith("refs/remotes/") and fnmatch.fnmatchcase(ref, source):
            start, _, end = source.partition("*")
            return kept.replace("*", ref.removeprefix(start).removesuffix(end))
    return ""


def is_checkout_of(repo: str, root: Path) -> bool:
    # hosts imports git through configuration and templates.
    from pacenotes.hosts import is_remote

    return is_remote(repo, root)


def commit(
    root: Path,
    paths: Sequence[Path],
    message: str,
    *,
    hooks: bool = True,
    ignored: bool = False,
) -> bool:
    """Commits these paths alone; False when they hold nothing new. Without `hooks`,
    none of the repository's hooks, which are its code's, runs; `ignored` commits those
    an ignore rule matches too, which git refuses otherwise."""
    names = [str(path.relative_to(root)) for path in paths]
    forced = ["--force"] if ignored else []
    run(["add", *forced, "--", *names], root, hooks=hooks)
    if not run(["diff", "--cached", "--name-only", "--", *names], root).strip():
        return False
    run(["commit", "--only", "-m", message, "--", *names], root, hooks=hooks)
    return True


def uncommitted(root: Path, paths: Sequence[Path]) -> dict[Path, bool]:
    """Those of the paths git has not committed as they are: new, staged or changed,
    each with whether git has an earlier version of it committed."""
    if not paths:
        return {}
    names = [str(path.relative_to(root)) for path in paths]
    status = run(
        ["status", "--porcelain", "-z", "--untracked-files=all", "--", *names], root
    )
    found = {entry[3:]: entry[:2] for entry in status.split("\0") if len(entry) > 3}
    return {
        path: found[name][0] not in "?A"
        for path, name in zip(paths, names, strict=True)
        if name in found
    }


def head(cwd: Path) -> str:
    return run(["rev-parse", "HEAD"], cwd).strip()


def resolve(ref: str, cwd: Path) -> str:
    """The full sha of the commit `ref` names."""
    try:
        return run(
            ["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], cwd
        ).strip()
    except GitError:
        raise GitError(f"{ref} is no commit of this checkout") from None


def tip(ref: str, cwd: Path) -> str:
    """The commit that ref is at, '' when there is none."""
    return resolve(ref, cwd) if known(ref, cwd) else ""


def file_at(commit: str, path: str, cwd: Path) -> str | None:
    """A file as it is in a commit, None when it is not there."""
    try:
        return run(["show", f"{commit}:{path}"], cwd)
    except GitError:
        return None


def subject(sha: str, cwd: Path) -> str:
    return run(["log", "--no-show-signature", "-1", "--format=%s", sha], cwd).strip()


def dirty(cwd: Path) -> bool:
    """Tracked files changed and not committed."""
    return bool(run(["status", "--porcelain", "--untracked-files=no"], cwd).strip())


def changed_between(base: str, head: str, cwd: Path) -> list[str]:
    """The files `git diff BASE...HEAD` names, from the repository's top."""
    names = run(["diff", "--name-only", "--no-renames", "-z", f"{base}...{head}"], cwd)
    return names.split("\0")[:-1]


def changed(cwd: Path, leaving: Path | None = None) -> bool:
    """Anything not committed, a tracked file changed or a new one, but `leaving`.

    `git status` names paths from the repository's top, wherever it runs.
    """
    paths = _pending(cwd)
    if leaving is not None:
        top = Path(run(["rev-parse", "--show-toplevel"], cwd).strip()).resolve()
        with contextlib.suppress(ValueError):
            named = leaving.parent.resolve() / leaving.name
            paths.discard(named.relative_to(top).as_posix())
    return bool(paths)


def _pending(cwd: Path) -> set[str]:
    status = run(["status", "--porcelain", "-z", "--untracked-files=all"], cwd)
    return {entry[3:] for entry in status.split("\0") if len(entry) > 3}


def holds_changes(cwd: Path) -> bool:
    """Anything not committed in the checkout, but the repository's own worktrees,
    which git lists as new folders where no ignore file names them."""
    root = top(cwd).resolve()
    trees = {_worktree_path(entry).resolve() for entry in worktrees(cwd)}
    return any(
        not path.endswith("/") or (root / path).resolve() not in trees
        for path in _pending(cwd)
    )


def is_ancestor(commit: str, cwd: Path, of: str = "HEAD") -> bool:
    """Whether the history of `of` has that commit."""
    try:
        run(["merge-base", "--is-ancestor", commit, of], cwd)
    except GitError:
        return False
    return True


def merge_base(base: str, cwd: Path) -> str:
    """Where HEAD left `base` as it stands (`upstream`)."""
    return run(["merge-base", "HEAD", upstream(base, cwd)], cwd).strip()


def own_subjects(start: str, base: str, cwd: Path) -> list[str]:
    """The subjects of the commits made here since `start`, all of them for '', the
    oldest first: neither the merges nor what `base` has on its remote, or here with no
    remote. `FETCH_HEAD` is there even in a clone that tracks no other branch than its
    own."""
    if has_remote(cwd):
        fetch(base, cwd, _base_remote(cwd))
        base = "FETCH_HEAD"
    log = ["log", "--no-show-signature", "--no-merges", "--reverse", "--format=%s"]
    since = [f"^{start}"] if start else []
    return run([*log, "HEAD", f"^{base}", *since], cwd).splitlines()


def fetch_tags(cwd: Path) -> None:
    """Fetches the tags of the remote that has the base, again when another fetch was
    moving the same refs."""
    remote = _base_remote(cwd)
    for wait in (*FETCH_WAIT, None):
        try:
            run(["fetch", "--quiet", "--tags", remote], cwd)
            return
        except GitError as error:
            if wait is None or not REF_RACE.search(str(error)):
                raise
            time.sleep(wait)


def last_release(ref: str, cwd: Path) -> str | None:
    """The highest release tag `ref` holds, `vX.Y.Z` or `X.Y.Z` ordered as versions; a
    pre-release such as `v2.0.0-rc.1` is no release."""
    releases = [
        tag
        for tag in run(["tag", "--merged", ref], cwd).split()
        if RELEASE.fullmatch(tag)
    ]
    return max(releases, key=_version, default=None)


def _version(tag: str) -> tuple[int, ...]:
    return tuple(int(part) for part in tag.removeprefix("v").split("."))


def empty_tree(cwd: Path) -> str:
    """Git knows the empty tree without storing it. Ask for its id in this
    repository's object format, which can be SHA-1 or SHA-256."""
    return _hash_object(b"", cwd, "-t", "tree")


def truncated(start: str | None, end: str, cwd: Path) -> bool:
    """A shallow boundary is a visible root. At exactly the history's depth
    it can be a genuine root, so check the parents in the commit itself."""
    if run(["rev-parse", "--is-shallow-repository"], cwd).strip() != "true":
        return False
    reach = f"{start}..{end}" if start else end
    for sha in run(["rev-list", "--max-parents=0", reach], cwd).split():
        headers = run(["cat-file", "commit", sha], cwd).partition("\n\n")[0]
        if "\nparent " in headers:
            return True
    return False


def first_commit(ref: str, cwd: Path) -> str:
    return run(["rev-list", "--max-parents=0", ref], cwd).split()[-1]


def commits(start: str | None, end: str, cwd: Path) -> list[tuple[str, str]]:
    """The commits `end` holds and `start` does not, every one for None, the newest
    first: each sha with its subject."""
    reach = f"{start}..{end}" if start else end
    log = ["log", "-z", "--no-show-signature", "--format=%H%x09%s"]
    listed = run([*log, reach], cwd)
    return [
        (sha, told)
        for line in listed.split("\0")[:-1]
        for sha, _, told in [line.partition("\t")]
    ]


def oldest_in_range(start: str, end: str, cwd: Path, *, divergent: bool) -> int:
    """Earliest shipped date, or all paths and boundaries on divergence."""
    options = ["--boundary"] if divergent else []
    listed = run(["rev-list", "--timestamp", *options, f"{start}..{end}"], cwd)
    return min(int(line.split()[0]) for line in listed.splitlines())


def date_of(commit: str, cwd: Path) -> str:
    """When the commit was made, as ISO 8601."""
    return run(
        ["show", "-s", "--no-show-signature", "--format=%cI", commit], cwd
    ).strip()


def holds(descendant: str, commit: str, cwd: Path) -> bool:
    """Whether `descendant`'s history has `commit`; False for one git does not have."""
    try:
        run(["merge-base", "--is-ancestor", commit, descendant], cwd)
    except GitError:
        return False
    return True


def addresses(cwd: Path) -> set[str]:
    """The addresses the user commits with: the one here, and those configured."""
    found = run(["config", "--get-all", "user.email"], cwd, missing_ok=True).split()
    with contextlib.suppress(GitError):
        told = run(["var", "GIT_AUTHOR_IDENT"], cwd)
        found.append(told.rpartition(">")[0].rpartition("<")[2])
    return {address.lower() for address in found if address}


def written(commits: Collection[str], cwd: Path) -> dict[str, tuple[str, str, str]]:
    """When each commit was written, to the second, and its author's address, which a
    rebase and an amend keep whatever they change in it; then the address of who
    committed it, which they do not."""
    if not commits:
        return {}
    log = ["log", "--no-walk", "--stdin", "--no-show-signature"]
    shown = subprocess.run(
        ["git", *log, "--format=%H %at %x00%ae%x00%ce"],
        cwd=cwd,
        input="".join(f"{sha}\n" for sha in commits).encode(),
        capture_output=True,
        check=False,
    )
    if shown.returncode:
        raise GitError(shown.stderr.decode("utf-8", errors="replace").strip())
    lines = shown.stdout.decode("utf-8", errors="replace").split("\n")
    found = {}
    for line in filter(None, lines):
        made, author, committer = line.split("\0")
        sha, date = made.split()
        found[sha] = (date, author.lower(), committer.lower())
    return found


def known(commit: str, cwd: Path) -> bool:
    """Whether this checkout has the commit."""
    try:
        run(["cat-file", "-e", f"{commit}^{{commit}}"], cwd)
    except GitError:
        return False
    return True


def _parents_exist(root: Path, path: Path, *, protect: bool = False) -> bool:
    """A tracked link or file can be replaced by a directory during checkout.
    Before that happens its descendants do not exist in this worktree."""
    current = root
    for part in path.parent.parts:
        current /= part
        try:
            if not stat.S_ISDIR(current.lstat().st_mode) or current.is_junction():
                if protect:
                    name = current.relative_to(root).as_posix()
                    if not run(
                        ["--literal-pathspecs", "ls-files", "-z", "--", name], root
                    ):
                        raise GitError(f"{name} would be overwritten")
                return False
        except FileNotFoundError:
            return False
    return True


def check_publication(
    cwd: Path, base: str, before: str, commit: str, index: Path | None = None
) -> list[str]:
    """Check before pushing, then again with the checkout index locked."""
    if branch(cwd) != base or head(cwd) != before or dirty(cwd):
        raise GitError("the checkout changed before publication")
    # read-tree may overwrite ignored files. Refuse even a file
    # ignored by the repository when it would become tracked here.
    with tempfile.TemporaryDirectory() as folder:
        added = _diff_paths(
            cwd, before, commit, Path(folder) / "names", "--diff-filter=A"
        )
    for relative in added:
        name = relative.as_posix()
        path = cwd / name
        if not _parents_exist(cwd, relative, protect=True) or not os.path.lexists(path):
            continue
        if path.is_dir() and not path.is_symlink():
            # Without exclusions ls-files includes ignored files too.
            others = run(
                [
                    "--literal-pathspecs",
                    "ls-files",
                    "--others",
                    "-z",
                    "--",
                    name,
                ],
                cwd,
            )
            if not others:
                continue
        raise GitError(f"{name} would be overwritten")
    checkout = ["read-tree", "-u", "-m", before, commit]
    run([*checkout, "--dry-run"], cwd, index=index)
    return checkout


def publish(cwd: Path, base: str, before: str, commit: str, candidate: Path) -> None:
    """Fast-forward the named branch to the published commit. Keep Git switches
    out while checking the checkout, updating the ref and installing its index.
    Check file conflicts before moving the ref, but don't write files until Git
    has accepted the ref update (including its locks and reflog)."""
    index = Path(
        run(["rev-parse", "--path-format=absolute", "--git-path", "index"], cwd).strip()
    )
    pending = index.with_name(index.name + ".lock")
    try:
        target = pending.open("xb")
        try:
            with target, index.open("rb") as source:
                shutil.copyfileobj(source, target)
            checkout = check_publication(cwd, base, before, commit, pending)
            with contextlib.ExitStack() as cleanup:
                originals = tempfile.TemporaryDirectory(
                    prefix="pacenotes-originals-", delete=False
                )
                cleanup.callback(originals.cleanup)
                backup = Path(originals.name)
                paths = _save_paths(cwd, backup, before, commit)
                ref = f"refs/heads/{base}"
                run(["update-ref", ref, commit, before], cwd)
                completed = False
                direct: set[Path] = set()
                try:
                    with contextlib.ExitStack() as stack:
                        prepared = _prepare_smudges(cwd, pending, backup, stack, direct)
                        _install_checkout(cwd, checkout, pending, backup, prepared)
                    completed = True
                    os.replace(pending, index)
                except (GitError, OSError) as failure:
                    # The original index is still installed, but read-tree may
                    # have written only some of the files before failing.
                    try:
                        if branch(cwd) != base:
                            raise GitError(
                                "checkout changed during publication"
                            ) from None
                        recovery = _restore_paths(
                            cwd,
                            candidate,
                            backup,
                            paths,
                            rollback=(ref, before, commit),
                            index=pending if completed else None,
                            direct=direct,
                        )
                    except (GitError, OSError) as error:
                        # A file/directory replacement can block restores
                        # above or below the conflicting path. Retain the
                        # original bytes in situ, even on a full volume.
                        saved = [
                            f"{path}: original retained at {backup / str(i)}"
                            for i, path in enumerate(paths)
                            if os.path.lexists(backup / str(i))
                        ]
                        if saved:
                            cleanup.pop_all()
                            raise GitError(f"{error}. {', '.join(saved)}") from None
                        raise
                    if recovery:
                        raise GitError(
                            f"{failure}. Displaced files retained in {recovery}"
                        ) from None
                    raise
        except BaseException:
            pending.unlink(missing_ok=True)
            raise
    except OSError as error:
        raise GitError(f"cannot update the index: {error}") from None


def check_local_folder(root: Path, folder: Path) -> None:
    """Reject links anywhere below the checkout, including dangling links."""
    current = root
    for part in folder.relative_to(root).parts:
        current /= part
        try:
            mode = current.lstat().st_mode
        except FileNotFoundError:
            return
        if stat.S_ISLNK(mode) or current.is_junction():
            raise OSError(f"refusing to follow a link at {current}")


def _diff_paths(
    cwd: Path, before: str, commit: str, names: Path, *options: str
) -> list[Path]:
    """Keep arbitrary file names out of text decoding and newline conversion."""
    run(
        [
            "diff",
            "--no-renames",
            "--name-only",
            "-z",
            *options,
            f"--output={names}",
            before,
            commit,
        ],
        cwd,
    )
    return [Path(os.fsdecode(n)) for n in names.read_bytes().split(b"\0") if n]


def _save_paths(cwd: Path, backup: Path, before: str, commit: str) -> list[Path]:
    """Save actual checkout bytes: a failed filter cannot be used to recover them."""
    paths = _diff_paths(cwd, before, commit, backup / "names")
    for i, path in enumerate(paths):
        source = cwd / path
        if not _parents_exist(cwd, path):
            continue
        if source.is_symlink() or source.is_file():
            shutil.copy2(source, backup / str(i), follow_symlinks=False)
    return paths


def _sparse_paths(cwd: Path, backup: Path) -> set[bytes]:
    """Git before check-rules can still mark skip-worktree entries. Use
    a private index and empty worktree so reapply touches no user files."""
    index, empty = backup / "selection", backup / "empty"
    empty.mkdir()
    tree = f"--work-tree={empty}"
    run([tree, "read-tree", "HEAD"], cwd, index=index)
    run([tree, "sparse-checkout", "reapply"], cwd, index=index)
    result = subprocess.run(
        ["git", tree, "ls-files", "-t", "-z"],
        cwd=cwd,
        env={**os.environ, "GIT_INDEX_FILE": str(index)},
        capture_output=True,
        check=False,
    )
    if result.returncode:
        raise GitError(os.fsdecode(result.stderr))
    return {
        entry[2:] for entry in result.stdout.split(b"\0") if entry.startswith(b"H ")
    }


def _prepare_smudges(
    cwd: Path,
    pending: Path,
    backup: Path,
    stack: contextlib.ExitStack,
    direct: set[Path],
) -> dict[Path, Path]:
    """Materialize each filtered file once on its destination volume. Keep
    only a digest for rollback, as clean can discard independent edits and
    smudging again can produce different bytes."""
    try:
        config = run(
            ["config", "-z", "--get-regexp", r"^filter\..*\.(process|smudge)$"], cwd
        )
    except GitError:
        return {}  # No configured drivers.
    settings = dict(item.split("\n", 1) for item in config.split("\0") if "\n" in item)
    active = {key[7:].rsplit(".", 1)[0] for key, command in settings.items() if command}
    prepared: dict[Path, Path] = {}
    sparse = False
    with contextlib.suppress(GitError):
        sparse = (
            run(["config", "--bool", "--get", "core.sparseCheckout"], cwd).strip()
            == "true"
        )
    selected = None
    with (backup / "names").open("rb") as names:
        if sparse:
            rules = subprocess.run(
                ["git", "sparse-checkout", "check-rules", "-z"],
                stdin=names,
                cwd=cwd,
                capture_output=True,
                check=False,
            )
            selected = (
                _sparse_paths(cwd, backup)
                if rules.returncode
                else set(rules.stdout.split(b"\0"))
            )
            names.seek(0)
        attrs = subprocess.run(
            ["git", "-c", "attr.tree=HEAD", "check-attr", "-z", "--stdin", "filter"],
            stdin=names,
            cwd=cwd,
            capture_output=True,
            check=False,
            env={**os.environ, "GIT_INDEX_FILE": str(pending)},
        )
    if attrs.returncode:
        raise GitError(os.fsdecode(attrs.stderr))
    for raw, _, value in itertools.batched(attrs.stdout.split(b"\0")[:-1], 3):
        driver = os.fsdecode(value)
        if driver not in active or (selected is not None and raw not in selected):
            continue
        path = Path(os.fsdecode(raw))
        name = path.as_posix()
        mode = run(
            ["--literal-pathspecs", "ls-tree", "-z", "HEAD", "--", name], cwd
        ).partition(" ")[0]
        if mode not in ("100644", "100755"):
            continue
        # Select the deepest existing parent without traversing links,
        # including when checkout replaces a file with a directory.
        parent = cwd
        for part in path.parts[:-1]:
            child = parent / part
            if child.is_symlink() or child.is_junction() or not child.is_dir():
                break
            parent = child
        folder = _private_recovery(parent)
        stack.callback(shutil.rmtree, folder)
        # Check the destination filesystem before running any filter or
        # removing the old path. Where neither primitive works, leave this
        # path in the tree for Git's normal checkout.
        probe = folder / "probe"
        probe.touch()
        try:
            _install_exclusive(probe, folder / "installed")
        except OSError:
            direct.add(path)
            continue
        output = folder / "converted"
        # Git uses the committed executable bit and the destination umask.
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        fd = os.open(output, flags, 0o777 if mode == "100755" else 0o666)
        with os.fdopen(fd, "wb") as target:
            converted = subprocess.run(
                [
                    "git",
                    "-c",
                    "attr.tree=HEAD",
                    "cat-file",
                    "--filters",
                    f"--path={name}",
                    f"HEAD:{name}",
                ],
                stdout=target,
                cwd=cwd,
                stderr=subprocess.PIPE,
                check=False,
                env={**os.environ, "GIT_INDEX_FILE": str(pending)},
            )
        if converted.returncode:
            output.unlink()
            raise GitError(os.fsdecode(converted.stderr))
        digest = backup / "smudged" / path
        digest.parent.mkdir(exist_ok=True, parents=True)
        digest.write_bytes(_filtered_identity(output))
        prepared[path] = output
    return prepared


def _install_checkout(
    cwd: Path,
    checkout: list[str],
    pending: Path,
    backup: Path,
    prepared: dict[Path, Path],
) -> None:
    if not prepared:
        run(checkout, cwd, index=pending)
        return
    # Let Git remove the previous files and handle directory transitions.
    # Excluding the prepared paths prevents read-tree from running their
    # filters a second time. Install them exclusively before updating the index.
    commit = checkout[-1]
    reduced = backup / "reduced"
    run(["read-tree", commit], cwd, index=reduced)
    for path in prepared:
        run(
            ["update-index", "--force-remove", "--", path.as_posix()],
            cwd,
            index=reduced,
        )
    tree = run(["write-tree"], cwd, index=reduced).strip()
    run([*checkout[:-1], tree], cwd, index=pending)
    for path, output in prepared.items():
        here = cwd / path
        check_local_folder(cwd, here.parent)
        here.parent.mkdir(exist_ok=True, parents=True)
        _install_exclusive(output, here)
    run(["read-tree", "-m", tree, commit], cwd, index=pending)


def _filtered_identity(path: Path) -> bytes:
    return path.stat().st_mode.to_bytes(4, "big") + _digest(path)


def _digest(path: Path) -> bytes:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").digest()


def _matches(here: Path, other: Path) -> bool:
    if here.is_symlink() or other.is_symlink():
        return (
            here.is_symlink()
            and other.is_symlink()
            and os.readlink(here) == os.readlink(other)
        )
    return (
        here.is_file()
        and other.is_file()
        and here.stat().st_mode == other.stat().st_mode
        and here.stat().st_size == other.stat().st_size
        and _digest(here) == _digest(other)
    )


def _matches_checkout(
    cwd: Path,
    candidate: Path,
    path: Path,
    index: Path | None = None,
    rendered: Path | None = None,
) -> bool:
    """An incomplete checkout has no published index. Check conversions in
    the base worktree. Otherwise the pending index records what
    Git wrote and _restore_paths checks its stat data after classification."""
    if rendered is not None and rendered.is_file():
        here = cwd / path
        return (
            not here.is_symlink()
            and here.is_file()
            and _filtered_identity(here) == rendered.read_bytes()
        )
    if not _parents_exist(candidate, path):
        return False
    here, there = cwd / path, candidate / path
    if here.is_symlink() or there.is_symlink():
        return _matches(here, there)
    if (
        not here.is_file()
        or not there.is_file()
        or here.stat().st_mode != there.stat().st_mode
    ):
        return False
    if index is not None:
        return True
    # Incomplete read-tree kept the original index. Ask Git for the
    # published blob with this checkout's conversions, never those of the
    # detached worktree. Stream plain blobs even with automatic CRLF enabled.
    filters = _conversion(cwd, path, here)
    blob = run(["rev-parse", "--verify", f"HEAD:{path.as_posix()}"], candidate).strip()
    pending = run(
        ["rev-parse", "--path-format=absolute", "--git-path", "index.lock"], cwd
    ).strip()
    with tempfile.TemporaryFile() as output:
        filtered = subprocess.run(
            [
                "git",
                "-c",
                "attr.tree=HEAD",
                "cat-file",
                *(["--filters", f"--path={path.as_posix()}"] if filters else ["blob"]),
                blob,
            ],
            cwd=cwd,
            stdout=output,
            env={**os.environ, "GIT_INDEX_FILE": pending},
            stderr=subprocess.DEVNULL,
            check=False,
        )
        output.seek(0)
        return (
            filtered.returncode == 0
            and _digest(here) == hashlib.file_digest(output, "sha256").digest()
        )


def _conversion(cwd: Path, path: Path, here: Path) -> bool:
    fields = run(
        [
            "-c",
            "attr.tree=HEAD",
            "check-attr",
            "-z",
            "filter",
            "text",
            "crlf",
            "eol",
            "working-tree-encoding",
            "ident",
            "--",
            path.as_posix(),
        ],
        cwd,
    ).split("\0")
    driver, text, legacy, eol, encoding, ident = fields[2::3]
    for option in ("process", "smudge"):
        with contextlib.suppress(GitError):
            if run(["config", "--get", f"filter.{driver}.{option}"], cwd).strip():
                return True
    inactive = {"unset", "unspecified"}
    if encoding not in inactive or ident not in inactive:
        return True
    if text == "unset":
        return False
    if text == "set" or legacy not in inactive or eol not in inactive:
        return True
    with here.open("rb") as source:
        if b"\0" in source.read(8000):
            return False
    if text == "auto":
        return True
    with contextlib.suppress(GitError):
        if run(["config", "--bool", "--get", "core.autocrlf"], cwd).strip() == "true":
            return True
    return False


def _identity(path: Path) -> tuple[int, int, int, int, bytes]:
    """Catch in-place writes, replaced files, mode changes and retargeted links."""
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode):
        content = os.fsencode(os.readlink(path))
    elif stat.S_ISREG(info.st_mode):
        content = _digest(path)
    else:
        raise GitError("independent change")
    now = path.lstat()
    if not os.path.samestat(info, now) or (
        info.st_ctime_ns,
        info.st_mtime_ns,
        info.st_size,
        info.st_mode,
    ) != (now.st_ctime_ns, now.st_mtime_ns, now.st_size, now.st_mode):
        raise GitError("independent change")
    return info.st_dev, info.st_ino, info.st_mode, info.st_ctime_ns, content


def _move_aside(
    path: Path, moved: Path, expected: tuple[int, int, int, int, bytes]
) -> None:
    """An editor may still hold the original file open even after a rename.
    Keep the displaced inode available for recovery, including late saves."""
    moved.parent.mkdir(exist_ok=True, parents=True)
    if _identity(path) != expected:
        raise GitError("independent change")
    os.rename(path, moved)
    try:
        actual = _identity(moved)
        # Renaming changes ctime, but not inode, mode, or contents.
        if expected[:3] != actual[:3] or expected[-1] != actual[-1]:
            raise GitError("independent change")
    except (GitError, OSError) as error:
        try:
            os.link(moved, path, follow_symlinks=False)
        except OSError:
            raise GitError(f"independent change preserved at {moved}") from error
        raise
    if os.path.lexists(path):
        raise GitError("independent change")


def _restore_missing(saved: Path, here: Path) -> None:
    """Install the saved file exclusively, even if an editor saves mid-copy."""
    here.parent.mkdir(exist_ok=True, parents=True)
    if saved.is_symlink():
        os.symlink(os.readlink(saved), here)
        return
    folder = _private_recovery(here.parent)
    retained = False
    try:
        copy = folder / "original"
        with saved.open("rb") as source, copy.open("xb") as target:
            shutil.copyfileobj(source, target)
        shutil.copystat(saved, copy)
        try:
            _install_exclusive(copy, here)
        except FileExistsError:
            raise
        except OSError as error:
            retained = True
            raise OSError(
                f"{error}. Original file not installed; original retained at {copy}"
            ) from error
    finally:
        if not retained:
            shutil.rmtree(folder)


def _install_exclusive(source: Path, destination: Path) -> None:
    """Install a staged file, leaving any remaining link for caller cleanup."""
    if os.name != "nt":
        try:
            os.link(source, destination)
            return
        except FileExistsError:
            raise
        except OSError:
            # The filesystem may support rename even when it cannot
            # allocate a hard link. Never copy into the final name.
            pass
    _rename_exclusive(source, destination)


def _rename_exclusive(source: Path, destination: Path) -> None:
    """Publish the complete private copy without replacing any concurrent save."""
    if os.name == "nt":
        # Windows rename is atomic and refuses an existing destination.
        source.rename(destination)
        return
    libc = ctypes.CDLL(None, use_errno=True)
    src, dst = os.fsencode(source), os.fsencode(destination)
    if sys.platform == "linux" and hasattr(libc, "renameat2"):
        # AT_FDCWD, RENAME_NOREPLACE
        result = libc.renameat2(-100, src, -100, dst, 1)
    elif sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        result = libc.renamex_np(src, dst, 4)  # RENAME_EXCL
    else:
        raise OSError(errno.ENOTSUP, "exclusive rename unavailable")
    if result:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), destination)


def _restore_paths(
    cwd: Path,
    candidate: Path,
    backup: Path,
    paths: list[Path],
    *,
    rollback: tuple[str, str, str] | None = None,
    index: Path | None = None,
    direct: set[Path] | None = None,
) -> str | None:
    """Classify all files before removing any (including .gitattributes).
    A conflict on one path must not prevent restoration of other paths."""
    problems: dict[Path, str] = {}
    remove = []
    for i, path in enumerate(paths):
        try:
            here = cwd / path
            if not _parents_exist(cwd, path) or not (
                here.is_symlink() or here.is_file()
            ):
                continue
            if _matches(here, backup / str(i)):
                continue
            if direct and path in direct:
                # A second conversion could differ from what Git wrote, or
                # even match an independent edit. Keep both versions.
                problems[path] = "ambiguous filtered file left in place"
                continue
            identity = _identity(here)
            if _matches_checkout(
                cwd, candidate, path, index, backup / "smudged" / path
            ):
                remove.append((path, identity))
            else:
                problems[path] = "independent change"
        except (OSError, GitError) as error:
            problems[path] = str(error)
    # read-tree recorded the files it installed, including worktree-specific
    # conversions. Check metadata after taking identities so edits on either
    # side of that read are detected without running filters again.
    if index is not None and remove:
        changed = backup / "changed"
        try:
            run(
                [
                    "-c",
                    "core.trustctime=true",
                    "-c",
                    "core.checkStat=default",
                    "-c",
                    "attr.tree=HEAD",
                    "diff-files",
                    "--no-ext-diff",
                    "--no-textconv",
                    "--name-only",
                    "-z",
                    f"--output={changed}",
                ],
                cwd,
                index=index,
            )
            edited = {
                Path(os.fsdecode(name))
                for name in changed.read_bytes().split(b"\0")
                if name
            }
            for path, _ in remove:
                if path in edited and not (backup / "smudged" / path).is_file():
                    problems[path] = "independent change"
        except (GitError, OSError) as error:
            for path, _ in remove:
                problems[path] = str(error)
    if rollback:
        ref, before, commit = rollback
        if ref != f"refs/heads/{branch(cwd)}":
            raise GitError("checkout changed during publication")
        run(["update-ref", ref, before, commit], cwd)
    folders: dict[Path, Path] = {}
    common = None
    for path, identity in remove:
        if path in problems:
            continue
        try:
            check_local_folder(cwd, (cwd / path).parent)
            if rollback:
                if common is None:
                    common = Path(
                        run(
                            ["rev-parse", "--path-format=absolute", "--git-common-dir"],
                            cwd,
                        ).strip()
                    )
                _displace_locally(cwd, path, identity, folders, common)
            else:
                folders[backup] = backup / "displaced"
                _move_aside(cwd / path, folders[backup] / path, identity)
        except (OSError, GitError) as error:
            problems[path] = str(error)
    for i, path in enumerate(paths):
        saved, here = backup / str(i), cwd / path
        if not os.path.lexists(saved):
            continue
        try:
            check_local_folder(cwd, here.parent)
            if here.is_dir() and not here.is_symlink():
                for child in reversed(list(here.rglob("*"))):
                    if child.is_dir() and not child.is_symlink():
                        with contextlib.suppress(OSError):
                            child.rmdir()
                here.rmdir()
            if not os.path.lexists(here):
                _restore_missing(saved, here)
            elif not _matches(here, saved):
                problems.setdefault(path, "independent change")
        except OSError as error:
            problems.setdefault(path, str(error))
    recovery = ", ".join(
        str(folder) for folder in folders.values() if _retained(folder)
    )
    if problems:
        details = ", ".join(f"{path}: {reason}" for path, reason in problems.items())
        if recovery:
            details += f". Displaced files retained in {recovery}"
        raise GitError(f"could not fully restore the checkout: {details}")
    return recovery or None


def _displace_locally(
    cwd: Path,
    path: Path,
    identity: tuple[int, int, int, int, bytes],
    folders: dict[Path, Path],
    common: Path,
) -> None:
    # Only rename itself can detect bind mounts. Try outside the checkout
    # first, then the shallowest location on the right mount so recovery
    # never blocks restoring a file that became a directory.
    parents = [common, cwd.parent, *(cwd / p for p in reversed(path.parents))]
    for parent in parents:
        try:
            if parent not in folders:
                if parent in (common, cwd.parent):
                    folders[parent] = Path(
                        tempfile.mkdtemp(prefix="pacenotes-recovery-", dir=parent)
                    )
                else:
                    folders[parent] = _private_recovery(parent) / "files"
            _move_aside(cwd / path, folders[parent] / path, identity)
            return
        except OSError:
            # Even a writable directory on another mount can fill up
            # while preparing the nested path. Never retry a GitError
            # (identity mismatch or independent save).
            if parent == parents[-1]:
                raise


def _private_recovery(parent: Path) -> Path:
    private = Path(tempfile.mkdtemp(prefix=".pacenotes-recovery-", dir=parent))
    try:
        (private / ".gitignore").write_text("*\n", encoding="ascii")
    except OSError:
        shutil.rmtree(private, ignore_errors=True)
        raise
    return private


def _retained(folder: Path) -> bool:
    """Prune empty directories left by rejected renames."""
    for root, _, _ in os.walk(folder, topdown=False):
        with contextlib.suppress(OSError):
            Path(root).rmdir()
    if folder.exists():
        return True
    if folder.name == "files":
        with contextlib.suppress(OSError):
            (folder.parent / ".gitignore").unlink()
            folder.parent.rmdir()
    return False
