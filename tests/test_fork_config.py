"""The fork's configuration, kept with its notes: how a key of its text is changed, and
`pacenotes fork` on real git repositories."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from pacenotes import (
    config,
    contribution,
    fork_config,
    git,
    notes,
    store,
)
from pacenotes.cli import main
from pacenotes.config import ConfigError
from pacenotes.fork_config import drop, put

from . import files_repo
from . import test_contribution as contributing
from . import test_notes as noting
from .conftest import FakeGh

fork = contributing.fork
up = noting.up
FILE = ".pacenotes/store/config.yaml"
REFS = ["for-each-ref", "--format=%(refname) %(objectname)"]

on_a_fork = [pytest.mark.spawns, pytest.mark.real_host]


# The text


WRITTEN = """\
# yaml-language-server: $schema=x
# Mine.
review:  # deep
  passes: 3  # enough
  # The first pass.
  native:
    first: { XS: low, L: xhigh }

# Others' work.
contribution:
  include:
    - 625  # trips
    - 626
  # Never this one.
  exclude: [1]
"""


@pytest.mark.parametrize(
    ("name", "value", "old", "new"),
    [
        ("review.passes", 4, "passes: 3  #", "passes: 4  #"),
        ("review.native.first.L", "max", "L: xhigh", "L: max"),
        ("review.native.first.M", "max", "L: xhigh }", "L: xhigh, M: max }"),
        ("review.native.first", "low", "{ XS: low, L: xhigh }", "low"),
        ("review.native.next", "low", "xhigh }\n", "xhigh }\n    next: low\n"),
        ("contribution.exclude", [], "[1]", "[]"),
        ("contribution.exclude", [1, "local-3"], "[1]", "[1, local-3]"),
        ("contribution.include", [626, 7], "    - 625  # trips\n", ""),
        ("contribution.include", [625, 626, 7], "- 626\n", "- 626\n    - 7\n"),
        ("contribution.branch", "mine", "[1]\n", "[1]\n  branch: mine\n"),
        ("next.limit", 9, "[1]\n", "[1]\nnext:\n  limit: 9\n"),
        ("autonomy", None, "[1]\n", "[1]\nautonomy: null\n"),
    ],
)
def test_a_key_set_leaves_the_rest_as_it_was(
    name: str, value: Any, old: str, new: str
) -> None:
    expected = WRITTEN.replace(old, new)
    if value == [626, 7]:
        expected = expected.replace("- 626\n", "- 626\n    - 7\n")

    assert put(WRITTEN, name, value, "f") == expected


@pytest.mark.parametrize(
    ("name", "gone"),
    [
        ("review.passes", "  passes: 3  # enough\n"),
        ("review.native.first.XS", "XS: low, "),
        ("review.native.first.L", ", L: xhigh"),
        ("review.native", "  native:\n    first: { XS: low, L: xhigh }\n"),
        ("contribution.exclude", "  exclude: [1]\n"),
        ("next.limit", ""),
        ("nothing.known", ""),
    ],
)
def test_a_key_removed_leaves_the_rest_as_it_was(name: str, gone: str) -> None:
    expected = WRITTEN.replace(gone, "").replace("low }", "low }")

    assert drop(WRITTEN, name, "f") == expected


@pytest.mark.parametrize(
    ("text", "name", "value", "after"),
    [
        ("", "review.passes", 3, "review:\n  passes: 3\n"),
        ("# Mine.", "advisor", False, "# Mine.\nadvisor: false\n"),
        ("{}\n", "review.passes", 3, "{review: {passes: 3}}\n"),
        ("next: {limit: 2}", "advisor", True, "next: {limit: 2}\nadvisor: true\n"),
        ("next.limit: 2\n", "next.limit", 3, "next.limit: 3\n"),
        (
            "review:\n  native:\n    first: high\n",
            "review.native.first.M",
            "low",
            (
                "review:\n  native:\n"
                "    first: {XS: high, S: high, M: low, L: high, XL: high}\n"
            ),
        ),
        ("ideate:\nadvisor: true\n", "ideate.ideas", 3, None),
        (
            "contribution:\n  include:  # mine\n    - 1\n    # Two.\n    - 2\n",
            "contribution.include",
            [2, 1],
            "contribution:\n  include: [2, 1]  # mine\n    # Two.\n",
        ),
        (
            "audit: {model: opus}\n",
            "audit.model",
            {"claude": "opus", "codex": "gpt: 6"},
            'audit: {model: {claude: opus, codex: "gpt: 6"}}\n',
        ),
    ],
)
def test_a_key_is_set_however_the_file_is_written(
    text: str, name: str, value: Any, after: str | None
) -> None:
    after = after or "ideate: {ideas: 3}\nadvisor: true\n"

    assert put(text, name, value, "f") == after
    assert put(after, name, value, "f") == after


def test_a_group_set_to_null_keeps_the_other_keys_at_their_default() -> None:
    text = "contribution:\nadvisor: true\n"
    after = put(text, "contribution.include", [1], "f")

    said = config.given(after, "f")
    assert said == {**config.given(text, "f"), "contribution.include": [1]}
    left = config.given(drop(text, "contribution.include", "f"), "f")
    assert "contribution.include" not in left
    assert left["contribution.branch"] is None


@pytest.mark.parametrize(
    ("text", "name", "after"),
    [
        ("review:  # deep\n  passes: 3\n", "review.passes", ""),
        ("review:\n  # Few.\n  passes: 3\n", "review.passes", "  # Few.\n"),
        ("a: 1\nreview: {native: {next: low}}\n", "review.native.next", "a: 1\n"),
        ("{advisor: true}\n", "advisor", "{}\n"),
        ("next.limit: 2\nnext: {limit: 3}\n", "next.limit", ""),
    ],
)
def test_the_last_key_of_a_group_takes_the_group_along(
    text: str, name: str, after: str
) -> None:
    assert drop(text, name, "f") == after


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("next: &x {limit: 3}\nideate: {ideas: 2}\nnext.limit: 4\n", "advisor"),
        ("review: {passes: &x 3}\nnext: {limit: *x}\n", "next.limit"),
        ("next.limit: 2\nnext:\n", "next.limit"),
    ],
)
def test_a_text_that_would_say_something_else_is_left_to_the_user(
    text: str, name: str
) -> None:
    if name == "advisor":
        assert put(text, name, True, "f") == f"{text}advisor: true\n"
        return
    with pytest.raises(ConfigError, match=f"f: {name} cannot be changed"):
        put(text, name, 9, "f")


@pytest.mark.parametrize(
    ("name", "words", "value"),
    [
        ("contribution.include", ["625", "626"], [625, 626]),
        ("contribution.include", ["[625, 626]"], [625, 626]),
        ("contribution.include", ["[]"], []),
        ("contribution.include", ["null"], None),
        ("review.passes", ["3"], 3),
        ("advisor", ["false"], False),
        ("contribution.branch", ["123"], "123"),
        ("contribution.branch", ["2026-01-01"], "2026-01-01"),
        ("language", ["fr"], "fr"),
        ("host", ["github"], "github"),
        ("host", ["null"], None),
        ("review.native.first", ["low"], "low"),
        ("audit.model", ["{claude: opus, codex: sol}"], None),
    ],
)
def test_the_words_of_the_command_line_are_values(
    name: str, words: list[str], value: Any
) -> None:
    if name == "audit.model":
        value = {"claude": "opus", "codex": "sol"}

    found = fork_config.value_of(name, words)

    assert found == value
    assert type(found) is type(value)
    text = put("", name, found, "f")
    assert set(map(str, config.given(text, "f").values())) == {str(value)}


REFUSED = [
    ("review.passes", ["99"], "review.passes: 99 is not allowed"),
    ("review.passes", ["3", "4"], "takes one value"),
    ("review.native.next.M", ["ultra"], "ultra is not allowed"),
    ("contribution.include", ["#625"], "is not allowed; allowed: a list of numbers"),
    ("contribution.include", ["1", "x"], "is not allowed; allowed: a list of numbers"),
    ("contribution.branch", [""], "is not allowed"),
    ("review", ["3"], "review is a group of keys"),
    ("nothing", ["3"], "nothing is no key"),
    ("host", ["files"], "host: files is no fork's to choose"),
    ("autonomy", ["true"], "set it in ~/.pacenotes/config.yaml"),
]


# Read


def _with_notes(root: Path, text: str) -> None:
    """The fork's configuration on its notes, on origin alone."""
    there = root.parent / "elsewhere"
    git.run(["init", "--quiet", "-b", store.BRANCH, str(there)], root)
    (there / notes.CONFIG).write_text(text, encoding="utf-8")
    (there / store.MARK).write_text("holds: notes\n", encoding="utf-8")
    git.run(["add", "."], there)
    git.run(["commit", "--quiet", "-m", "configuration"], there)
    git.run(["push", "--quiet", str(root.parent / "me/r"), store.BRANCH], there)


def _own_branch(root: Path, text: str) -> None:
    contributing._on_fork(root, text)
    git.run(["push", "--quiet", "origin", "fork"], root)
    git.run(["switch", "--quiet", "main"], root)


def _source(key: str, capsys: pytest.CaptureFixture[str]) -> tuple[Any, str]:
    capsys.readouterr()
    assert main(["config", key, "--json"]) == 0
    said = json.loads(capsys.readouterr().out)[key]
    return said["value"], said["source"]


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("linked", [False, True])
@pytest.mark.parametrize("where", ["origin", "branch", "checkout"])
def test_the_configuration_is_read_from_the_notes(
    fork: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    linked: bool,
    where: str,
) -> None:
    text = "next: {limit: 9}\ncontribution: {integration: all, branch: mine}\n"
    _with_notes(fork, text)
    _own_branch(fork, "next: {limit: 2}\n")
    git.run(["fetch", "--quiet", "origin"], fork)
    git.fetched_base("main", fork)
    if where != "origin":
        git.run(["branch", "--no-track", store.BRANCH, store.TRACKED], fork)
    if where == "checkout":
        git.run(
            ["worktree", "add", "--quiet", str(fork / store.PLACE), store.BRANCH], fork
        )
    git.run(["switch", "--quiet", "--no-track", "-c", "x", "upstream/main"], fork)
    root = fork
    if linked:
        root = fork.parent / "tree"
        git.run(["worktree", "add", "--quiet", str(root)], fork)
    noting._go(monkeypatch, root)
    refs = git.run(REFS, fork)
    fetched = (fork / ".git/FETCH_HEAD").stat().st_mtime_ns

    shown = {
        "origin": "config.yaml of origin/pacenotes",
        "branch": "config.yaml of pacenotes",
        "checkout": FILE,
    }[where]
    assert _source("next.limit", capsys) == (9, shown)
    assert _source("contribution.branch", capsys) == ("mine", shown)
    mode = contribution.at(root)
    assert mode is not None
    assert (mode.integration, mode.branch) == ("all", "mine")
    assert git.run(REFS, fork) == refs
    assert (fork / ".git/FETCH_HEAD").stat().st_mtime_ns == fetched
    assert (fork / store.PLACE).exists() == (where == "checkout")


@pytest.mark.spawns
@pytest.mark.real_host
def test_a_configuration_not_fetched_yet_is_not_looked_for(
    fork: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _with_notes(fork, "next: {limit: 9}\n")

    assert _source("next.limit", capsys) == (5, "default")


@pytest.mark.spawns
@pytest.mark.real_host
def test_a_checkout_s_file_is_read_before_the_notes(
    fork: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _with_notes(fork, "next: {limit: 9}\ncontribution: {include: [5]}\n")
    git.run(["fetch", "--quiet", "origin"], fork)
    contributing._config(fork, "next: {limit: 2}\n")
    tree = fork.parent / "tree"
    git.run(["worktree", "add", "--quiet", str(tree)], fork)

    for root, shown in (
        (fork, ".pacenotes/config.yaml"),
        (tree, str(fork / ".pacenotes/config.yaml")),
    ):
        noting._go(monkeypatch, root)
        assert _source("next.limit", capsys) == (2, shown)
        assert _source("contribution.include", capsys)[0] == [5]


@pytest.mark.spawns
@pytest.mark.real_host
def test_while_the_notes_are_merged_their_last_commit_is_read(
    fork: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["fork", "set", "next.limit", "8"]) == 0
    folder = fork / store.PLACE
    (folder / "config.yaml").write_text("<<<<<<< HEAD\n", encoding="utf-8")
    merging = Path(git.run(["rev-parse", "--git-path", "MERGE_HEAD"], folder).strip())
    (folder / merging).write_text(f"{git.head(folder)}\n", encoding="utf-8")
    contributing._forget(monkeypatch)

    assert _source("next.limit", capsys) == (8, "config.yaml of pacenotes")
    assert main(["fork", "set", "next.limit", "7"]) == 1
    assert "a merge is under way" in capsys.readouterr().err


# Written


@pytest.mark.spawns
@pytest.mark.real_host
def test_a_key_set_is_in_force_and_pushed_by_one_commit(
    fork: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    head = git.head(fork)

    assert main(["fork", "set", "contribution.include", "625", "626"]) == 0

    assert capsys.readouterr() == (f"contribution.include: set in {FILE}\n", "")
    contributing._forget(monkeypatch)
    assert _source("contribution.include", capsys) == ([625, 626], FILE)
    told = "configuration: set contribution.include"
    assert noting._noted(fork) == [told, noting.STARTED]
    there = git.run(["show", "pacenotes:config.yaml"], fork.parent / "me/r")
    assert there == "contribution:\n  include: [625, 626]\n"

    assert main(["fork", "set", "contribution.include", "625", "626"]) == 0
    assert "already so" in capsys.readouterr().out
    assert main(["fork", "unset", "contribution.include"]) == 0
    assert main(["fork", "unset", "contribution.include"]) == 0
    assert f"not set in {FILE}" in capsys.readouterr().out
    assert len(noting._noted(fork)) == 3
    assert (git.head(fork), git.run(["status", "--porcelain"], fork)) == (head, "")


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize(("name", "words", "told"), REFUSED)
def test_what_is_not_allowed_is_refused_and_writes_nothing(
    fork: Path,
    capsys: pytest.CaptureFixture[str],
    name: str,
    words: list[str],
    told: str,
) -> None:
    refs = git.run(REFS, fork)

    assert main(["fork", "set", name, *words]) == 1

    assert told in capsys.readouterr().err
    assert git.run(REFS, fork) == refs
    assert not (fork / ".pacenotes").exists()


@pytest.mark.spawns
@pytest.mark.real_host
def test_removing_what_was_never_set_starts_no_notes(
    fork: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    refs = git.run(REFS, fork)

    assert main(["fork", "unset", "next.limit"]) == 0

    assert capsys.readouterr() == (f"next.limit: not set in {FILE}\n", "")
    assert git.run(REFS, fork) == refs


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("linked", [False, True])
def test_the_first_write_starts_from_the_fork_s_branch(
    fork: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    linked: bool,
) -> None:
    text = "# Mine.\nnext: {limit: 9}\ncontribution: {integration: all}\n"
    _own_branch(fork, text)
    own = git.run(["rev-parse", "fork"], fork)
    if linked:
        tree = fork.parent / "tree"
        git.run(["worktree", "add", "--quiet", str(tree)], fork)
        noting._go(monkeypatch, tree)

    assert main(["fork", "set", "review.passes", "3"]) == 0

    out = capsys.readouterr().out
    assert f"{FILE} starts from .pacenotes/config.yaml of fork, " in out
    written = (fork / FILE).read_text(encoding="utf-8")
    assert written == f"{text}review:\n  passes: 3\n"
    contributing._forget(monkeypatch)
    assert _source("next.limit", capsys) == (9, FILE)
    assert _source("contribution.integration", capsys) == ("all", FILE)
    assert git.run(["rev-parse", "fork"], fork) == own

    assert main(["fork", "set", "review.passes", "4"]) == 0
    assert "starts from" not in capsys.readouterr().out


@pytest.mark.spawns
@pytest.mark.real_host
def test_a_configuration_emptied_does_not_give_the_branch_s_back(
    fork: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _own_branch(fork, "next: {limit: 9}\n")

    assert main(["fork", "unset", "next.limit"]) == 0

    assert "starts from" in capsys.readouterr().out
    contributing._forget(monkeypatch)
    assert _source("next.limit", capsys) == (5, "default")


@pytest.mark.spawns
@pytest.mark.real_host
def test_a_first_write_out_of_reach_goes_on_from_the_notes_last_fetched(
    fork: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _with_notes(fork, "next: {limit: 9}\n")
    git.run(["fetch", "--quiet", "origin"], fork)
    git.run(["remote", "set-url", "origin", str(fork.parent / "gone/r")], fork)

    assert main(["fork", "set", "review.passes", "3"]) == 0

    assert "not pushed to origin" in capsys.readouterr().err
    written = (fork / FILE).read_text(encoding="utf-8")
    assert written == "next: {limit: 9}\nreview:\n  passes: 3\n"
    assert git.is_ancestor(store.TRACKED, fork, store.BRANCH)


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("first", ["set", "unset", "note"])
def test_a_configuration_deleted_with_the_notes_does_not_come_back(
    fork: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    first: str,
) -> None:
    """Origin's notes are fetched by no refspec, so a push leaves their last fetch."""
    _with_notes(fork, "next: {limit: 9}\n")
    git.run(["fetch", "--quiet", "origin"], fork)
    git.run(["config", "remote.origin.fetch", "+refs/heads/main:refs/x/main"], fork)
    noting._deleted(fork)
    last = git.resolve(store.TRACKED, fork)
    if first == "note":
        notes.Notes.at(fork).change_issue(7, "body", noting._worded("Mine.\n"))
        assert "is set aside" in capsys.readouterr().err
    if first == "unset":
        assert main(["fork", "unset", "next.limit"]) == 0
        command = capsys.readouterr().out.split("`")[1]
        subprocess.run(command, shell=True, cwd=fork, check=True)
        assert noting._dropped(fork) == [last]
        assert not store.has(fork, store.TRACKED)
        assert not store.has(fork, store.HERE)
    else:
        assert main(["fork", "set", "review.passes", "3"]) == 0

        there = git.run(["show", "pacenotes:config.yaml"], fork.parent / "me/r")
        assert there == "review:\n  passes: 3\n"
    contributing._forget(monkeypatch)
    assert _source("next.limit", capsys) == (5, "default")


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize(
    ("args", "code", "said"),
    [
        (["unset", "next.limit"], 0, "next.limit: not set in {file}, but in {last}"),
        (["unset", "next"], 0, "next: not set in {file}, but in {last}"),
        (["unset", "nxt.limit"], 1, "nxt.limit is no key"),
        (["unset", "review.passes"], 0, "review.passes: not set in {file}\n"),
        (["unset", "review.pases"], 1, "review.pases is no key"),
        (["set", "review.passes", "99"], 1, "99 is not allowed"),
    ],
)
def test_a_key_of_deleted_notes_stays_until_a_change_is_written(
    fork: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    args: list[str],
    code: int,
    said: str,
) -> None:
    _with_notes(fork, "next: {limit: 9}\nnxt: {limit: 1}\n")
    git.run(["fetch", "--quiet", "origin"], fork)
    noting._deleted(fork)
    refs = git.run(REFS, fork)
    capsys.readouterr()

    assert main(["fork", *args]) == code

    out, err = capsys.readouterr()
    told = "the last fetch of notes that origin has no more"
    assert said.format(file=FILE, last=told) in out + err
    assert "is set aside" not in err
    assert git.run(REFS, fork) == refs
    contributing._forget(monkeypatch)
    assert _source("next.limit", capsys) == (9, "config.yaml of origin/pacenotes")


@pytest.mark.spawns
@pytest.mark.real_host
def test_a_last_fetch_that_goes_away_does_not_fail_unset(
    fork: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Another command sets it aside before this one says what it found."""
    _with_notes(fork, "next: {limit: 9}\n")
    git.run(["fetch", "--quiet", "origin"], fork)
    noting._deleted(fork)
    changes = notes.Notes.change_config

    def then(*given: Any) -> None:
        changes(*given)
        git.run(["update-ref", "-d", store.TRACKED], fork)

    monkeypatch.setattr(notes.Notes, "change_config", then)

    assert main(["fork", "unset", "next.limit"]) == 0

    assert f"next.limit: not set in {FILE}" in capsys.readouterr().out


@pytest.mark.spawns
@pytest.mark.real_host
def test_a_key_the_notes_here_hide_is_not_said_to_come_from_the_deleted_ones(
    fork: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["fork", "set", "next.limit", "9"]) == 0
    noting._keep_from(fork.parent / "me/r", "closed")
    assert main(["fork", "unset", "next.limit"]) == 0
    noting._keep_from(fork.parent / "me/r")
    git.run(["update-ref", "-d", store.HERE], fork.parent / "me/r")
    capsys.readouterr()

    assert main(["fork", "unset", "next.limit"]) == 0

    assert capsys.readouterr().out == f"next.limit: not set in {FILE}\n"


@pytest.mark.spawns
@pytest.mark.real_host
def test_a_first_write_goes_on_from_notes_origin_has_that_are_not_taken(
    fork: Path,
) -> None:
    """A note changed on both sides keeps origin's from being merged."""
    here = notes.Notes.at(fork)
    here.change_issue(7, "body", noting._worded("First.\n"))
    other = noting._clone(fork)
    noting._keep_from(fork.parent / "me/r", "closed")
    here.change_issue(7, "body", noting._worded("Here.\n"))
    noting._keep_from(fork.parent / "me/r")
    there = notes.Notes.at(other)
    there.change_issue(7, "body", noting._worded("There.\n"))
    there.change_config("set", lambda file: setattr(file, "text", "autonomy: null\n"))

    assert main(["fork", "set", "review.passes", "3"]) == 0

    written = (fork / FILE).read_text(encoding="utf-8")
    assert written == "autonomy: null\nreview:\n  passes: 3\n"


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("where", ["exclude", "global"])
def test_a_key_is_set_whatever_git_ignores(
    fork: Path, monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    files_repo.ignoring(fork, "config.yaml", where, monkeypatch)

    assert main(["fork", "set", "contribution.include", "625"]) == 0
    assert main(["fork", "set", "contribution.include", "626"]) == 0

    there = git.run(["show", "pacenotes:config.yaml"], fork.parent / "me/r")
    assert there == "contribution:\n  include: [626]\n"


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize(
    ("text", "name", "value", "hides"),
    [
        ("next: {limit: 2}\n", "next.limit", "9", True),
        ("next: {limit: 2}\n", "review.passes", "3", True),
        ("contribution: {include: [1]}\n", "contribution.include", "5", True),
        ("next: {limit: 2}\n", "contribution.include", "5", False),
    ],
)
@pytest.mark.parametrize("linked", [False, True])
def test_a_file_read_before_the_notes_is_named(
    fork: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    text: str,
    name: str,
    value: str,
    hides: bool,
    linked: bool,
) -> None:
    contributing._config(fork, text)
    if linked:
        tree = fork.parent / "tree"
        git.run(["worktree", "add", "--quiet", str(tree)], fork)
        noting._go(monkeypatch, tree)

    assert main(["fork", "set", name, value]) == 0

    captured = capsys.readouterr()
    assert captured.out == f"{name}: set in {FILE}\n"
    assert (f".pacenotes/config.yaml hides {name} of {FILE}" in captured.err) == hides
    contributing._forget(monkeypatch)
    assert (_source(name, capsys)[1] == FILE) != hides


@pytest.mark.spawns
@pytest.mark.real_host
def test_a_push_that_fails_keeps_the_change(
    fork: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    origin = fork.parent / "me/r"
    noting._keep_from(origin, "closed for the night")

    assert main(["fork", "set", "next.limit", "9"]) == 0

    err = capsys.readouterr().err
    assert "not pushed to origin" in err
    assert "closed for the night" in err
    contributing._forget(monkeypatch)
    assert _source("next.limit", capsys) == (9, FILE)
    noting._keep_from(origin)
    assert main(["fork", "set", "review.passes", "3"]) == 0
    assert len(noting._noted(fork)) == 3


@pytest.mark.spawns
@pytest.mark.real_host
def test_a_configuration_changed_on_two_machines_is_refused(
    fork: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    other = noting._clone(fork)
    noting._keep_from(fork.parent / "me/r", "closed")
    assert main(["fork", "set", "next.limit", "9"]) == 0
    noting._keep_from(fork.parent / "me/r")
    noting._go(monkeypatch, other)
    assert main(["fork", "set", "next.limit", "8"]) == 0
    noting._go(monkeypatch, fork)
    capsys.readouterr()

    assert main(["fork", "set", "next.limit", "7"]) == 1

    assert "config.yaml of the notes changed on another machine too" in (
        capsys.readouterr().err
    )
    assert _source("next.limit", capsys) == (9, FILE)


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("name", ["pacenotes", "pacenotes/mine"])
@pytest.mark.parametrize("where", ["here", "on origin", "on origin, fetched"])
@pytest.mark.parametrize(
    "command", [["fork", "set", "next.limit", "9"], ["show", "7"], ["set", "7"]]
)
def test_a_branch_of_the_user_s_own_that_has_the_name_is_left_alone(
    fork: Path,
    up: noting.World,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    where: str,
    command: list[str],
) -> None:
    root = fork if where == "here" else noting._clone(fork)
    git.run(["switch", "--quiet", "-c", name], root)
    contributing._commit(root, "config.yaml")
    (root / "config.yaml").write_text("next: {limit: 2}\n", encoding="utf-8")
    git.run(["commit", "--quiet", "-am", "mine"], root)
    git.run(["switch", "--quiet", "main"], root)
    if where != "here":
        git.run(["push", "--quiet", "origin", name], root)
    if "fetched" in where:
        git.run(["fetch", "--quiet", "origin"], fork)
    noting._go(monkeypatch, fork)
    origin = fork.parent / "me/r"
    here = git.run([*REFS, "refs/heads"], fork)
    there = git.run(REFS, origin)

    assert _source("next.limit", capsys) == (5, "default")
    more = ["--size", "S"] if command[0] == "set" else []
    assert main([*command, *more]) == 1

    err = capsys.readouterr().err
    assert f"the branch {name} {where.split(',')[0]}" in err
    assert "rename it" in err
    assert git.run([*REFS, "refs/heads"], fork) == here
    assert git.run(REFS, origin) == there
    assert not (fork / ".pacenotes").exists()


@pytest.mark.spawns
@pytest.mark.real_host
def test_the_notes_of_a_shallow_clone_are_known(
    fork: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["fork", "set", "next.limit", "9"]) == 0
    root = fork.parent / "shallow"
    address = (fork.parent / "me/r").as_uri()
    shallow = ["clone", "--quiet", "--depth", "1", "--no-single-branch"]
    git.run([*shallow, address, str(root)], fork.parent)
    git.run(["remote", "add", "upstream", str(fork.parent / "up/r")], root)
    noting._go(monkeypatch, root)

    shown = "config.yaml of origin/pacenotes"
    assert _source("next.limit", capsys) == (9, shown)


@pytest.mark.spawns
@pytest.mark.real_host
def test_the_configuration_is_no_note(fork: Path, up: noting.World) -> None:
    assert main(["fork", "set", "next.limit", "9"]) == 0
    assert main(["set", "7", "--size", "S"]) == 0

    kept = notes.Notes.at(fork)

    assert list(kept.issues()) == [7]
    assert isinstance(kept, store.Store)
    assert (fork / FILE).read_text(encoding="utf-8") == "next:\n  limit: 9\n"


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("why", ["no upstream", "off"])
@pytest.mark.parametrize("change", [["set", "next.limit", "9"], ["unset", "advisor"]])
def test_out_of_contribution_mode_nothing_is_changed(
    fork: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    why: str,
    change: list[str],
) -> None:
    if why == "off":
        assert main(["fork", "set", "contribution.enabled", "false"]) == 0
        contributing._forget(monkeypatch)
    else:
        git.run(["remote", "remove", "upstream"], fork)
    refs = git.run(REFS, fork)
    capsys.readouterr()

    assert main(["fork", *change]) == 1

    err = capsys.readouterr().err
    assert "not in contribution mode" in err
    assert "nothing was changed" in err
    assert (f"`contribution.enabled` is false in {FILE}" in err) == (why == "off")
    assert git.run(REFS, fork) == refs


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("on", ["fork", "main"])
def test_the_file_started_from_is_of_no_use_once_no_checkout_has_it(
    fork: Path, capsys: pytest.CaptureFixture[str], on: str
) -> None:
    _own_branch(fork, "next: {limit: 9}\n")
    git.run(["switch", "--quiet", on], fork)

    assert main(["fork", "set", "review.passes", "3"]) == 0

    captured = capsys.readouterr()
    assert ("of no use once no checkout has it" in captured.out) == (on == "fork")
    assert ("of no use any more" in captured.out) == (on == "main")
    assert ("hides review.passes" in captured.err) == (on == "fork")


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize(
    ("text", "hides"),
    [("next: {limit: 2}\n", False), ("contribution: {exclude: [3]}\n", True)],
)
def test_the_contribution_group_is_hidden_by_a_file_that_gives_some_of_it(
    fork: Path, capsys: pytest.CaptureFixture[str], text: str, hides: bool
) -> None:
    contributing._config(fork, text)
    assert main(["fork", "set", "contribution.include", "5"]) == 0

    assert main(["fork", "unset", "contribution"]) == 0

    assert ("hides contribution of" in capsys.readouterr().err) == hides


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("name", ["pacenotes", "pacenotes/mine"])
def test_a_branch_met_at_the_push_does_not_fail_the_change(
    fork: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    name: str,
) -> None:
    """Origin cannot be asked first, then can."""
    other = noting._clone(fork)
    git.run(["switch", "--quiet", "-c", name], other)
    git.run(["push", "--quiet", "origin", name], other)
    asked = notes.Notes._on_origin
    answers = iter([lambda self: ""])
    monkeypatch.setattr(
        notes.Notes, "_on_origin", lambda self: next(answers, asked)(self)
    )

    assert main(["fork", "set", "next.limit", "9"]) == 0

    captured = capsys.readouterr()
    assert captured.out == f"next.limit: set in {FILE}\n"
    assert "not pushed to origin" in captured.err
    assert f"the branch {name} on origin" in captured.err


@pytest.mark.spawns
@pytest.mark.real_host
def test_only_a_key_that_is_there_or_known_is_removed(
    fork: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _with_notes(fork, "reveiw: {mode: none}\n")

    assert main(["fork", "unset", "reviwe.mode"]) == 1
    assert "reviwe.mode is no key" in capsys.readouterr().err

    for name in ("reveiw.mode", "review.native.first", "review", "review.mode"):
        assert main(["fork", "unset", name]) == 0
    assert (fork / FILE).read_text(encoding="utf-8") == ""


def test_a_checkout_that_is_no_fork_s_starts_no_program(
    tmp_path: Path, fake_gh: FakeGh
) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git/config").write_text("", encoding="utf-8")
    contributing._config(tmp_path, "next: {limit: 9}\n")
    folder = tmp_path / store.PLACE
    folder.mkdir()
    (folder / notes.CONFIG).write_text("next: {limit: 1}\n", encoding="utf-8")

    assert config.at(tmp_path).get("next.limit") == 9
    (tmp_path / config.REPO_FILE).unlink()
    assert config.load(tmp_path).get("next.limit") == 5


@pytest.mark.spawns
@pytest.mark.real_host
def test_the_notes_checkout_is_read_without_starting_git(
    fork: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert main(["fork", "set", "next.limit", "9"]) == 0

    def refused(*args: Any, **kwargs: Any) -> None:
        raise AssertionError(f"started {args}")

    monkeypatch.setattr(subprocess, "run", refused)
    file = config.noted_file(fork)

    assert file is not None
    assert file.shown == FILE
    assert file.text is None
