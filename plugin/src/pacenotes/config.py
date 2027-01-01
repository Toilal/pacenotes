"""What pacenotes does by default, set in up to three YAML files, from the most general
to the closest: the closest wins, key by key. Which gates a repository has, and whether
it keeps decisions, is in its own file alone; no key opens a gate it kept."""

from __future__ import annotations

import os
import re
import stat
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pacenotes.locales import languages

if TYPE_CHECKING:
    from pacenotes.host import Host

LEVELS = ("low", "medium", "high", "xhigh", "max")
LEVELS_ALLOWED = ", ".join(LEVELS)
SIZES = ("XS", "S", "M", "L", "XL")
LIGHT = ("XS", "S")
MODELS = ("sonnet", "opus", "haiku", "fable")
ASSISTANTS = ("claude", "codex")
CODEX_FAMILIES = {"fable": "astra", "opus": "astra", "sonnet": "sol", "haiku": "luna"}
MODEL_ALLOWED = (
    f"a model, or one for each assistant: {{claude: {'|'.join(MODELS)}, codex: NAME}}"
)
METHODS = ("auto", "squash", "rebase", "merge")
WORKTREE = ("ask", "remove", "keep")
HOSTS = ("github", "gitlab", "files")
FULL, NATIVE, NONE = "full", "native", "none"
REVIEW_MODES = (FULL, NATIVE, NONE)
ACCEPTANCE, REVIEW_MODE = "acceptance", "review.mode"
DECISIONS = "decisions"
UP_TO_DATE = "merge.up_to_date"
TURNED_OFF = "turned off by the configuration"
REPO_FILE = Path(".pacenotes") / "config.yaml"
DEFAULT = "default"
ORIGIN_REFS = "refs/remotes/origin/"
CONTRIBUTING = "contribution.enabled"
FORK_BRANCH = "contribution.branch"
INTEGRATION = "contribution.integration"
INCLUDE, EXCLUDE = "contribution.include", "contribution.exclude"
LOCAL = re.compile(r"local-[1-9]\d*")
ONE_FOR_ALL = ("host", "base_branch")
"""The keys `of_repository` reads: where the issues are, whatever the worktree."""


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Key:
    name: str
    default: Any
    allowed: str
    valid: Callable[[Any], bool]
    personal: bool = False
    repo_values: tuple[Any, ...] = ()
    """Values only the repository's file gives: they change where its issues are."""
    of_repository: bool = False
    """Whether only the repository's file gives it, whatever the value: the team's
    rule, not one person's."""

    def refused_to_a_person(self, value: Any) -> bool:
        return value is not None and (self.of_repository or value in self.repo_values)


def _one_of(*values: Any) -> Callable[[Any], bool]:
    return lambda value: any(
        type(value) is type(allowed) and value == allowed for allowed in values
    )


def _number(low: int, high: int | None = None) -> Callable[[Any], bool]:
    def valid(value: Any) -> bool:
        if not isinstance(value, int) or isinstance(value, bool):
            return False
        return low <= value and (high is None or value <= high)

    return valid


def _language(value: Any) -> bool:
    return value in languages()


def _name(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _numbers(value: Any) -> bool:
    number = _number(1)
    return isinstance(value, list) and all(number(item) for item in value)


def _requests(value: Any) -> bool:
    """Numbers of change requests, a local one's written `local-3`."""
    return isinstance(value, list) and all(
        _number(1)(one) or (isinstance(one, str) and bool(LOCAL.fullmatch(one)))
        for one in value
    )


def _model(value: Any) -> bool:
    """A model for whichever assistant runs, or one for each: Claude Code's checked
    against its aliases, Codex's a family or a model of its own."""
    if not isinstance(value, dict):
        return _name(value)
    return (
        bool(value)
        and set(value) <= set(ASSISTANTS)
        and value.get("claude", "sonnet") in MODELS
        and _name(value.get("codex", "sol"))
    )


def _models(*names: str, default: Any = None) -> list[Key]:
    return [Key(name, default, MODEL_ALLOWED, _model) for name in names]


def _levels(name: str, default: Callable[[str], str]) -> list[Key]:
    return [
        Key(f"{name}.{size}", default(size), LEVELS_ALLOWED, _one_of(*LEVELS))
        for size in SIZES
    ]


KEYS: tuple[Key, ...] = (
    Key(ACCEPTANCE, True, "true, false", _one_of(True, False), of_repository=True),
    Key(
        REVIEW_MODE,
        FULL,
        ", ".join(REVIEW_MODES),
        _one_of(*REVIEW_MODES),
        of_repository=True,
    ),
    *_levels("review.native.first", lambda s: "medium" if s in LIGHT else "high"),
    *_levels("review.native.next", lambda s: "medium"),
    *_models("review.native.model"),
    *(
        key
        for when in ("first", "next")
        for key in (
            *_models(f"review.analysis.{when}.model"),
            Key(
                f"review.analysis.{when}.effort", None, LEVELS_ALLOWED, _one_of(*LEVELS)
            ),
        )
    ),
    Key("review.passes", 5, "a number from 1 to 10", _number(1, 10)),
    Key("implement.worktree", True, "true, false", _one_of(True, False)),
    Key("merge.method", "auto", ", ".join(METHODS), _one_of(*METHODS)),
    Key(UP_TO_DATE, True, "true, false", _one_of(True, False), of_repository=True),
    Key("merge.worktree", "ask", ", ".join(WORKTREE), _one_of(*WORKTREE)),
    Key("language", None, "a language pacenotes has words for", _language),
    Key("host", None, ", ".join(HOSTS), _one_of(*HOSTS), repo_values=("files",)),
    Key("base_branch", None, "a branch name", _name),
    Key(CONTRIBUTING, True, "true, false", _one_of(True, False)),
    Key(INTEGRATION, "integration", "a branch name", _name),
    Key(FORK_BRANCH, "fork", "a branch name", _name),
    Key(INCLUDE, [], "a list of numbers", _numbers),
    Key(EXCLUDE, [], "a list of numbers, or `local-3` for a local one", _requests),
    Key("next.limit", 5, "a number from 1", _number(1)),
    Key("autopilot.parallel", 3, "a number from 1", _number(1)),
    Key("ideate.ideas", 7, "a number from 1", _number(1)),
    *_models("audit.model", default="fable"),
    Key("audit.effort", None, LEVELS_ALLOWED, _one_of(*LEVELS)),
    Key("audit.findings", None, "a number from 1", _number(1)),
    Key("prerelease.native.level", "medium", LEVELS_ALLOWED, _one_of(*LEVELS)),
    *_models("prerelease.native.model"),
    Key(DECISIONS, True, "true, false", _one_of(True, False), of_repository=True),
    Key("autonomy", False, "true, false", _one_of(True, False), personal=True),
    Key("status_block", True, "true, false", _one_of(True, False)),
    Key("advisor", True, "true, false", _one_of(True, False)),
    *(
        Key(f"codex.models.{alias}", family, "a Codex family or model", _name)
        for alias, family in CODEX_FAMILIES.items()
    ),
)
BY_NAME = {key.name: key for key in KEYS}
BY_SIZE = ("review.native.first", "review.native.next")
GROUPS = {key.name.rsplit(".", n)[0] for key in KEYS for n in range(1, 4)} - set(
    BY_NAME
)


@dataclass
class Config:
    """The value of each key, and where it comes from: a file, or the default."""

    values: dict[str, Any] = field(default_factory=dict)
    sources: dict[str, str] = field(default_factory=dict)
    ignored: dict[str, str] = field(default_factory=dict)
    of_repository: set[str] = field(default_factory=set)
    """The keys the repository's file gives, even when another file wins."""
    warnings: list[str] = field(default_factory=list)

    def get(self, name: str) -> Any:
        return self.values.get(name, BY_NAME[name].default)

    def source(self, name: str) -> str:
        return self.sources.get(name, DEFAULT)

    def level(self, when: str, sizes: list[str | None]) -> str:
        """The native review's level for issues of these sizes: that of the largest,
        an issue with no size counting as M."""
        known = [size if size in SIZES else "M" for size in sizes] or ["M"]
        largest = max(known, key=SIZES.index)
        return str(self.get(f"review.native.{when}.{largest}"))


@dataclass(frozen=True)
class File:
    """A file that may set it, and how it is shown. That of a checkout rooted at the
    home folder is both personal and the repository's."""

    path: Path
    shown: str
    personal: bool = False
    of_repository: bool = False
    text: str | None = None
    """What it says, for one read from a commit."""
    branch: str = ""
    """The branch it was read from, for one of the fork's branches."""


def files(root: Path | None) -> list[File]:
    """The files that may set it for a checkout at `root`, or for none, the most
    general first."""
    found = _personal_files(root)
    own = _own_file(root, found)
    if root is not None and (root / ".git").exists():
        lent = _lent(root)
        if lent and _merged([*found, lent], root).get(CONTRIBUTING):
            return [*found, lent]
    return [*found, own] if own else found


def _own_file(root: Path | None, personal: list[File]) -> File | None:
    """The file of the checkout itself, none when it is one of the personal ones."""
    known = {file.path.resolve() for file in personal}
    if root is None or (root / REPO_FILE).resolve() in known:
        return None
    return File(root / REPO_FILE, str(REPO_FILE), of_repository=True)


def _personal_files(root: Path | None) -> list[File]:
    home = Path.home()
    claude = Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude")
    return [
        File(
            home / REPO_FILE,
            f"~/{REPO_FILE.as_posix()}",
            personal=True,
            of_repository=_is_home(root)
            or (_same_file(root, home) and _is_home(_main_checkout(root))),
        ),
        File(
            claude / "pacenotes.yaml", _shown(claude / "pacenotes.yaml"), personal=True
        ),
    ]


def _lent(root: Path) -> File | None:
    """The fork's file, for a checkout of one that has none, as on a branch made from
    upstream: the main checkout's, else the fork's own."""
    from pacenotes import contribution

    if (root / REPO_FILE).exists() or (root / REPO_FILE).is_symlink():
        return None
    if contribution.forked(root) is None:
        return None
    main = _main_checkout(root)
    if main is None or _is_home(main) or not (main / REPO_FILE).is_file():
        return _of_fork(root)
    return File(main / REPO_FILE, str(main / REPO_FILE), of_repository=True)


def _of_fork(root: Path) -> File | None:
    """The fork's own file: the one beside its notes, else one of its code's."""
    from pacenotes import git

    noted = noted_file(root)
    if noted:
        return noted
    try:
        return committed_file(root)
    except git.GitError:
        return None


def noted_file(root: Path, *, fetched: bool = True) -> File | None:
    """The file of the notes' branch: in its checkout, else on the branch here, else,
    when `fetched`, on origin's as last fetched. Nothing is fetched nor made to read
    it."""
    from pacenotes import git, notes, store

    folder = (_main_checkout(root) or root) / store.PLACE
    if store.settled(folder, store.OF_NOTES) and (folder / notes.CONFIG).is_file():
        shown = (store.PLACE / notes.CONFIG).as_posix()
        return File(folder / notes.CONFIG, shown, of_repository=True)
    refs = [store.HERE, *([store.TRACKED] if fetched else [])]
    listed = git.run(["for-each-ref", "--format=%(refname)", *refs], root).split()
    for ref in (ref for ref in refs if ref in listed):
        ours = store.holds(ref, root) == store.OF_NOTES
        text = git.file_at(ref, notes.CONFIG, root) if ours else None
        if text is not None:
            name = ref.removeprefix("refs/heads/").removeprefix("refs/remotes/")
            shown = f"{notes.CONFIG} of {name}"
            return File(Path(notes.CONFIG), shown, of_repository=True, text=text)
    return None


def committed_file(root: Path) -> File | None:
    """The file on the first of the fork's branches of code to have one that is not
    upstream's: its own, the integration branch, its default one, each here then on
    origin. Any other may be someone else's work, which chooses nothing here."""
    from pacenotes import git

    root = _main_checkout(root) or root
    path = REPO_FILE.as_posix()
    log = ["log", "-1", "--no-show-signature", "--format=%H"]
    for ref, commit in _fork_commits(root):
        asked = [*log, commit, "--not", "--remotes=upstream", "--", path]
        last = git.run(asked, root).strip()
        text = git.file_at(commit, path, root) if last else None
        if text is not None:
            shown = f"{path} of {last[:7]}"
            branch = ref.removeprefix("refs/heads/").removeprefix("refs/remotes/")
            return File(REPO_FILE, shown, of_repository=True, text=text, branch=branch)
    return None


def _fork_commits(root: Path) -> list[tuple[str, str]]:
    """The refs that may give the fork's file, the first to be read first, each with
    the commit to read it at. The two
    named by the configuration are named by what is read before that file. For an
    integration branch that was built, the fork's own branch as it was merged there:
    the rest is what the pull requests say."""
    from pacenotes import git, integration

    personal = _personal_files(root)
    own = _own_file(root, personal)
    said = _merged([*personal, *([own] if own else [])], root)
    into = str(said.get(INTEGRATION))
    names = [str(said.get(FORK_BRANCH)), into]
    for remote in ("origin", "upstream"):
        prefix = f"refs/remotes/{remote}/"
        asked = ["symbolic-ref", "--quiet", f"{prefix}HEAD"]
        default = git.run(asked, root, missing_ok=True).strip()
        if default:
            names.append(default.removeprefix(prefix))
            break
    refs = [f"{at}{name}" for name in names for at in ("refs/heads/", ORIGIN_REFS)]
    listed = git.run(["for-each-ref", "--format=%(refname)", *refs], root).split()
    found: list[tuple[str, str]] = []
    for ref in (ref for ref in refs if ref in listed):
        built = ref in (f"refs/heads/{into}", f"{ORIGIN_REFS}{into}")
        commits = integration.own_side(ref, into, root) if built else [ref]
        found += [(ref, commit) for commit in commits]
    return found


def _same_file(root: Path | None, home: Path) -> bool:
    return root is not None and (
        (root / REPO_FILE).resolve() == (home / REPO_FILE).resolve()
    )


def _is_home(root: Path | None) -> bool:
    return root is not None and root.resolve() == Path.home().resolve()


def _shown(path: Path) -> str:
    try:
        return f"~/{path.relative_to(Path.home())}"
    except ValueError:
        return str(path)


def _read(path: Path, shown: str) -> dict[str, Any] | None:
    """The keys the file gives; None when there is no file."""
    try:
        mode = path.stat().st_mode
    except FileNotFoundError:
        if path.is_symlink():
            raise ConfigError(f"{shown} links to no file") from None
        return None
    except OSError as error:
        raise _unreadable(shown, error) from None
    if not stat.S_ISREG(mode):
        raise ConfigError(f"{shown} is not a file")
    try:
        return _parse(path.read_text(encoding="utf-8"), shown)
    except OSError as error:
        raise _unreadable(shown, error) from None
    except UnicodeDecodeError as error:
        raise ConfigError(f"{shown} is not valid YAML: {error}") from None


def _parse(text: str, shown: str) -> dict[str, Any]:
    from ruamel.yaml import YAML

    yaml = YAML(typ="safe", pure=True)
    try:
        data = yaml.load(text)
    except Exception as error:
        # ruamel's constructors raise ValueError, KeyError or RecursionError, not
        # only YAMLError, on some text they cannot build.
        raise ConfigError(f"{shown} is not valid YAML: {error}") from None
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ConfigError(f"{shown}: the file must be a mapping of keys")
    return data


def _unreadable(shown: str, error: OSError) -> ConfigError:
    return ConfigError(f"{shown} cannot be read: {error.strerror or error}")


def _every_size(name: str) -> Key:
    allowed = f"{LEVELS_ALLOWED}, or one for each size"
    return Key(name, None, allowed, _one_of(*LEVELS))


def settable(name: str) -> Key | None:
    """What may be set under that name: a key, or one level for every size."""
    return _every_size(name) if name in BY_SIZE else BY_NAME.get(name)


def given(text: str, shown: str) -> dict[str, Any]:
    """Each key the text of a file sets, its value checked."""
    found = dict(_leaves(_parse(text, shown), shown, []))
    for name, value in found.items():
        check(BY_NAME[name], value, shown)
    return found


def _leaves(
    data: dict[Any, Any], shown: str, warnings: list[str], prefix: str = ""
) -> Iterator[tuple[str, Any]]:
    """Each key the file sets, as its full name; a group set to null sets each of its
    keys to null, a level given for every size sets each size."""
    for name_part, value in data.items():
        name = f"{prefix}{name_part}"
        if name in BY_NAME:
            yield name, value
        elif name in BY_SIZE and not isinstance(value, dict):
            check(_every_size(name), value, shown)
            for size in SIZES:
                yield f"{name}.{size}", value
        elif name in GROUPS and value is None:
            yield from ((key, None) for key in BY_NAME if key.startswith(f"{name}."))
        elif name in GROUPS and isinstance(value, dict):
            yield from _leaves(value, shown, warnings, f"{name}.")
        elif name in GROUPS:
            raise ConfigError(f"{shown}: {name}: {value!r} is not allowed: a mapping")
        else:
            warnings.append(f"{shown}: unknown key {name}, ignored")


def check(key: Key, value: Any, shown: str) -> None:
    if value is None or key.valid(value):
        return
    if value == "ultra" and key.valid("max"):
        raise ConfigError(
            f"{shown}: {key.name}: ultra is not allowed: it is billed apart, and only "
            f"the user starts it; allowed: {key.allowed}"
        )
    raise ConfigError(
        f"{shown}: {key.name}: {value!r} is not allowed; allowed: {key.allowed}"
    )


def load(root: Path | None) -> Config:
    """The configuration in force for a checkout at `root`, or for none."""
    return _merged(files(root), root)


def personal(root: Path | None) -> Config:
    """What the personal files alone say, for a checkout at `root`, or for none."""
    return _merged([file for file in files(root) if file.personal], root)


def _merged(found: list[File], root: Path | None) -> Config:
    config = Config()
    for file in found:
        if file.text is None:
            data = _read(file.path, file.shown)
        else:
            data = _parse(file.text, file.shown)
        if data is not None:
            _merge(config, data, file, root)
    return config


def _merge(
    config: Config, data: dict[str, Any], file: File, root: Path | None = None
) -> None:
    for name, value in _leaves(data, file.shown, config.warnings):
        key = BY_NAME[name]
        check(key, value, file.shown)
        if key.refused_to_a_person(value) and not file.of_repository:
            if _of_main_checkout(file, root):
                continue
            raise ConfigError(
                f"{file.shown}: {key.name}: {_written(value)} is the repository's to "
                f"choose: set it in its {REPO_FILE.as_posix()}"
            )
        if key.personal and not file.personal:
            config.ignored[name] = file.shown
            continue
        given = config.values.get(name) if name in config.of_repository else None
        if key.refused_to_a_person(given) and not file.of_repository:
            continue
        if value is None:
            config.values.pop(name, None)
            config.sources.pop(name, None)
        else:
            config.values[name] = value
            config.sources[name] = file.shown
        if file.of_repository and value is not None:
            config.of_repository.add(name)


def _of_main_checkout(file: File, root: Path | None) -> bool:
    """Whether the file is the one of the main checkout, rooted at the home folder, of
    the worktree at `root`: the worktree's own copy gives the repository's keys."""
    return file.path == Path.home() / REPO_FILE and _is_home(_main_checkout(root))


def _written(value: Any) -> str:
    return str(value).lower() if isinstance(value, bool) else str(value)


def at_branch(host: Host, branch: str) -> tuple[Config, str]:
    """What the repository's file alone says on that branch or commit, as the
    host has it, for a rule no other branch may change. With why when it cannot be read
    or is not valid: every key is then at its default."""
    from pacenotes.host import HostError

    shown = f"{REPO_FILE.as_posix()} of {branch}"
    config = Config()
    try:
        text = host.file(REPO_FILE.as_posix(), branch)
        if text is not None:
            file = File(REPO_FILE, shown, of_repository=True)
            _merge(config, _parse(text, shown), file)
    except HostError as error:
        return Config(), f"{shown} cannot be read: {error}"
    except ConfigError as error:
        return Config(), str(error)
    return config, ""


def hiding(root: Path, name: str) -> str:
    """The file read for that key before the one of the fork's notes, in the checkout
    at `root` or the main one; '' when there is none."""
    main = _main_checkout(root) or root
    noted = noted_file(root)
    if noted is None:
        return ""
    if f"{name}.".startswith("contribution."):
        found = _contribution_files(main)
        after = found[found.index(noted) + 1 :]
        return next((f.shown for f in reversed(after) if _gives(f, name)), "")
    places = [root, main]
    if name in ONE_FOR_ALL and "host" in load(main).of_repository:
        places = [main]
    for place in places:
        file = next((f for f in reversed(files(place)) if f.of_repository), None)
        if file and file != noted:
            return file.shown if place == root else str(file.path)
    return ""


def _gives(file: File, name: str) -> bool:
    data = _read(file.path, file.shown) or {}
    return any(
        key == name or key.startswith(f"{name}.")
        for key, _ in _leaves(data, file.shown, [])
    )


_loaded: dict[Path | None, Config] = {}
_contributing: dict[Path, Config] = {}


def at(root: Path | None) -> Config:
    """The configuration for a checkout at `root`, or for none: read once, its warnings
    written to stderr."""
    if root not in _loaded:
        config = load(root)
        for warning in config.warnings:
            sys.stderr.write(f"pacenotes: {warning}\n")
        _loaded[root] = config
    return _loaded[root]


def checkout(repo: str | None = None) -> Path | None:
    """The checkout the command runs in; none outside one, or with `repo` naming
    another repository."""
    from pacenotes import git
    from pacenotes.templates import repo_root

    root = repo_root(Path.cwd())
    if root is not None and repo and not git.is_checkout_of(repo, root):
        return None
    return root


def for_checkout(repo: str | None = None) -> Config:
    """The configuration for the checkout the command runs in; with `repo` naming
    another repository, only the personal files."""
    return at(checkout(repo))


def of_repository(root: Path | None) -> Config:
    """The configuration that tells where the issues of the checkout at `root` are
    (`host`, `base_branch`): its main checkout's when that one's file says `host`,
    else its own. Each branch carries its own copy of the file, while the issues are
    one for the repository."""
    main = deciding_checkout(root)
    return at(main if main is not None else root)


def of_contribution(root: Path | None) -> Config:
    """The configuration that tells what the checkout at `root` contributes to: its
    main checkout's, over the fork's own file where upstream has one too, which hides
    it on a branch made from upstream."""
    from pacenotes import contribution

    main = _main_checkout(root)
    root = main if main is not None else root
    if root is None or contribution.forked(root) is None:
        return at(root)
    if root not in _contributing:
        _contributing[root] = _merged(_contribution_files(root), root)
    return _contributing[root]


def _contribution_files(root: Path) -> list[File]:
    """The files that say what the main checkout at `root` contributes to, the fork's
    own one before the one checked out."""
    own = _of_fork(root)
    personal = [file for file in files(root) if file.personal]
    others = [file for file in files(root) if not file.personal and file != own]
    return [*personal, *([own] if own else []), *others]


def deciding_checkout(root: Path | None) -> Path | None:
    """The main checkout of the linked worktree at `root` when its file says `host`:
    it then decides for every worktree."""
    main = _main_checkout(root)
    if main is None:
        return None
    try:
        said = at(main)
    except ConfigError as error:
        raise ConfigError(f"the main checkout {main}: {error}") from None
    return main if "host" in said.of_repository else None


def has_repository_file(root: Path | None) -> bool:
    """Whether the checkout at `root`, or its main checkout, has the repository's file:
    without one, nothing need be read to know the issues are not in files."""
    places = (root, _main_checkout(root))
    return any(place is not None and (place / REPO_FILE).is_file() for place in places)


def _main_checkout(root: Path | None) -> Path | None:
    """The main checkout of the linked worktree at `root`, none for any other."""
    if root is None or not (root / ".git").is_file():
        return None
    from pacenotes import git

    try:
        if not git.linked(root):
            return None
        try:
            main = git.main_checkout(root)
        except git.GitError:
            return Path.home() if _of_home(root) else None
    except git.GitError:
        return None
    return None if main.resolve() == root.resolve() else main


def _of_home(root: Path) -> bool:
    """Whether the worktree at `root` is of the repository rooted at the home folder,
    asked when its git folder is elsewhere and does not name the main checkout."""
    from pacenotes import git

    home = Path.home()
    return (home / ".git").exists() and git.common(home) == git.common(root)
