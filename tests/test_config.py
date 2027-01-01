"""The configuration: three files merged key by key, the closest winning, each value
checked, and applied where pacenotes chose by itself."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from pacenotes import config, git, models
from pacenotes.cli import main
from pacenotes.config import BY_NAME, KEYS, SIZES, ConfigError, load
from pacenotes.templates import languages

from . import files_repo
from .conftest import FakeGh, FakeGit, behind

ROOT = Path(__file__).parent.parent
SCHEMA = ROOT / "plugin" / "src" / "pacenotes" / "config.schema.json"
DOCS = ROOT / "docs" / "configuration.md"


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return tmp_path / "home"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A checkout, the current directory."""
    root = tmp_path / "checkout"
    (root / ".git").mkdir(parents=True)
    return root


def _personal(home: Path, text: str) -> Path:
    return _write(home / ".pacenotes" / "config.yaml", text)


def _claudes(home: Path, text: str) -> Path:
    return _write(home / ".claude" / "pacenotes.yaml", text)


def _repos(root: Path, text: str) -> Path:
    return _write(root / ".pacenotes" / "config.yaml", text)


def test_with_no_file_every_key_is_worth_its_default(home: Path) -> None:
    loaded = load(None)

    assert {key.name: loaded.get(key.name) for key in KEYS} == {
        key.name: key.default for key in KEYS
    }
    assert {loaded.source(key.name) for key in KEYS} == {"default"}


def test_the_defaults_are_what_pacenotes_does_without_a_file() -> None:
    defaults = {key.name: key.default for key in KEYS}

    assert [defaults[f"review.native.first.{s}"] for s in SIZES] == [
        "medium",
        "medium",
        "high",
        "high",
        "high",
    ]
    assert {defaults[f"review.native.next.{s}"] for s in SIZES} == {"medium"}
    assert defaults["review.passes"] == 5
    assert defaults["merge.method"] == "auto"
    assert defaults["next.limit"] == 5
    assert defaults["ideate.ideas"] == 7
    assert defaults["audit.model"] == "fable"
    assert defaults["audit.effort"] is None
    assert defaults["audit.findings"] is None
    assert defaults["autonomy"] is False


@pytest.mark.parametrize(
    ("value", "taken"),
    [
        ([12, "local-3"], True),
        ([], True),
        (["local-0"], False),
        (["3"], False),
        ([-3], False),
        ([True], False),
        ("local-3", False),
    ],
)
def test_what_exclude_takes(value: object, taken: bool) -> None:
    key = BY_NAME["contribution.exclude"]

    assert key.valid(value) == taken
    assert not BY_NAME["contribution.include"].valid(["local-3"])


def test_config_shows_each_key_as_default_with_no_file(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["config"]) == 0

    lines = capsys.readouterr().out.splitlines()
    assert [line.split()[0] for line in lines] == [key.name for key in KEYS]
    assert {line.split()[-1] for line in lines} == {"default"}


def test_the_closest_file_wins(
    home: Path, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _personal(home, "review: {passes: 2}\nnext: {limit: 1}\nideate: {ideas: 1}\n")
    _claudes(home, "review: {passes: 3}\nnext: {limit: 2}\n")
    _repos(repo, "review: {passes: 4}\n")

    loaded = load(repo)

    assert loaded.get("review.passes") == 4
    assert loaded.source("review.passes") == ".pacenotes/config.yaml"
    assert loaded.get("next.limit") == 2
    assert loaded.source("next.limit") == "~/.claude/pacenotes.yaml"
    assert loaded.get("ideate.ideas") == 1
    assert loaded.source("ideate.ideas") == "~/.pacenotes/config.yaml"


def test_two_files_giving_keys_of_one_object_both_count(home: Path, repo: Path) -> None:
    _personal(home, "merge: {method: rebase}\nreview: {native: {first: {XS: low}}}\n")
    _repos(repo, "merge: {worktree: keep}\nreview: {native: {first: {L: max}}}\n")

    loaded = load(repo)

    assert (loaded.get("merge.method"), loaded.get("merge.worktree")) == (
        "rebase",
        "keep",
    )
    assert loaded.get("review.native.first.XS") == "low"
    assert loaded.get("review.native.first.L") == "max"
    assert loaded.get("review.native.first.M") == "high"


@pytest.mark.parametrize(
    "closer",
    ["review: {passes: null}\n", "review: null\n"],
)
def test_null_goes_back_to_the_default(home: Path, repo: Path, closer: str) -> None:
    _personal(home, "review: {passes: 2}\n")
    _repos(repo, closer)

    loaded = load(repo)

    assert loaded.get("review.passes") == 5
    assert loaded.source("review.passes") == "default"


def test_a_level_for_every_size_replaces_the_one_for_some(
    home: Path, repo: Path
) -> None:
    _personal(home, "review: {native: {first: {XS: low}}}\n")
    _repos(repo, "review: {native: {first: max}}\n")

    loaded = load(repo)

    assert {loaded.get(f"review.native.first.{s}") for s in SIZES} == {"max"}


def test_a_checkout_at_home_reads_the_personal_file_once(home: Path) -> None:
    _personal(home, "review: {passes: 5}\nautonomy: true\n")
    _claudes(home, "review: {passes: 3}\n")

    loaded = load(home)

    assert loaded.get("review.passes") == 3
    assert loaded.source("review.passes") == "~/.claude/pacenotes.yaml"
    assert loaded.get("autonomy") is True
    assert loaded.ignored == {}


def test_claude_codes_folder_is_the_one_its_variable_names(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _claudes(home, "next: {limit: 2}\n")
    other = tmp_path / "claude-config"
    _write(other / "pacenotes.yaml", "next: {limit: 3}\n")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(other))

    loaded = load(None)

    assert loaded.get("next.limit") == 3
    assert loaded.source("next.limit") == str(other / "pacenotes.yaml")


def test_config_prints_each_key_its_value_and_its_file(
    home: Path, repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    _repos(repo, "review: {passes: 3}\nmerge: {method: squash}\n")
    monkeypatch.chdir(repo)

    assert main(["config"]) == 0

    rows = {
        line.split()[0]: line.split()[1:]
        for line in capsys.readouterr().out.splitlines()
    }
    assert rows["review.passes"] == ["3", ".pacenotes/config.yaml"]
    assert rows["merge.method"] == ["squash", ".pacenotes/config.yaml"]
    assert rows["next.limit"] == ["5", "default"]


def test_config_gives_one_value_alone_or_as_json(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _personal(home, "ideate: {ideas: 3}\n")

    assert main(["config", "ideate.ideas"]) == 0
    assert capsys.readouterr().out == "3\n"
    assert main(["config", "ideate", "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown == {"ideate.ideas": {"value": 3, "source": "~/.pacenotes/config.yaml"}}


def test_a_key_config_does_not_know_fails(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["config", "review.depth"]) == 1
    assert "no key review.depth" in capsys.readouterr().err


def test_a_repository_does_not_set_autonomy(
    home: Path, repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    _repos(repo, "autonomy: true\n")
    monkeypatch.chdir(repo)

    assert main(["config"]) == 0

    [line] = [
        line for line in capsys.readouterr().out.splitlines() if "autonomy" in line
    ]
    assert line.split()[1:3] == ["false", "default"]
    assert "not read from .pacenotes/config.yaml" in line


def test_a_personal_file_sets_autonomy(home: Path) -> None:
    _claudes(home, "autonomy: true\n")

    assert load(None).get("autonomy") is True


@pytest.mark.parametrize(
    ("text", "key", "allowed"),
    [
        ("review: {passes: 11}\n", "review.passes", "a number from 1 to 10"),
        ("review: {passes: true}\n", "review.passes", "a number from 1 to 10"),
        ("merge: {method: fast}\n", "merge.method", "auto, squash, rebase, merge"),
        ("next: {limit: 0}\n", "next.limit", "a number from 1"),
        ("autonomy: yes\n", "autonomy", "true, false"),
        ("autonomy: 1\n", "autonomy", "true, false"),
        ("autonomy: 0.0\n", "autonomy", "true, false"),
        (
            "review: {native: {next: {M: deep}}}\n",
            "review.native.next.M",
            "low, medium, high, xhigh, max",
        ),
        (
            "review: {analysis: {first: {model: gpt}}}\n",
            "review.analysis.first.model",
            "sonnet, opus, haiku, fable",
        ),
        (
            "review: {native: {model: {claude: gpt}}}\n",
            "review.native.model",
            "{claude: sonnet|opus|haiku|fable, codex: NAME}",
        ),
        ("review: {native: {model: ' '}}\n", "review.native.model", "a model"),
        ("audit: {model: {copilot: x}}\n", "audit.model", "a model"),
        ("audit: {model: {}}\n", "audit.model", "a model"),
        (
            "codex: {models: {sonnet: ''}}\n",
            "codex.models.sonnet",
            "a Codex family or model",
        ),
        ("language: xx\n", "language", "a language pacenotes has words for"),
        ("review: {native: 3}\n", "review.native", "a mapping"),
        (
            "review: {native: {first: [low, high]}}\n",
            "review.native.first",
            "low, medium, high, xhigh, max, or one for each size",
        ),
        (
            "review: {native: {next: deep}}\n",
            "review.native.next",
            "low, medium, high, xhigh, max, or one for each size",
        ),
    ],
)
def test_a_value_not_allowed_names_the_file_the_key_and_what_is_allowed(
    home: Path, capsys: pytest.CaptureFixture[str], text: str, key: str, allowed: str
) -> None:
    _personal(home, text)

    assert main(["config"]) == 1

    err = capsys.readouterr().err
    assert f"~/.pacenotes/config.yaml: {key}: " in err
    assert allowed in err


def test_a_file_that_is_not_yaml_is_named(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _personal(home, "review: [\n")

    assert main(["config"]) == 1
    assert "~/.pacenotes/config.yaml is not valid YAML" in capsys.readouterr().err


@pytest.mark.parametrize(
    "content",
    [
        "language: fr # \xe9\n".encode("latin-1"),
        b"language: 2024-02-30\n",
        b"language: !!int abc\n",
        b"language: !!bool maybe\n",
        b"language: " + b"9" * 5000 + b"\n",
        b"[" * 100_000,
    ],
)
def test_a_file_that_is_not_yaml_pacenotes_reads_is_named(
    home: Path, capsys: pytest.CaptureFixture[str], content: bytes
) -> None:
    path = home / ".pacenotes" / "config.yaml"
    path.parent.mkdir(parents=True)
    path.write_bytes(content)

    assert main(["config"]) == 1
    assert "~/.pacenotes/config.yaml is not valid YAML" in capsys.readouterr().err


def test_a_folder_where_the_file_goes_is_named(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (home / ".pacenotes" / "config.yaml").mkdir(parents=True)

    assert main(["config"]) == 1
    assert "~/.pacenotes/config.yaml is not a file" in capsys.readouterr().err


def test_a_link_to_no_file_is_named(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (home / ".pacenotes").mkdir(parents=True)
    (home / ".pacenotes" / "config.yaml").symlink_to(home / "gone.yaml")

    assert main(["config"]) == 1
    assert "~/.pacenotes/config.yaml links to no file" in capsys.readouterr().err


@pytest.mark.parametrize("method", ["stat", "read_text"])
def test_a_file_that_cannot_be_read_is_named(
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    method: str,
) -> None:
    path = _personal(home, "review: {passes: 2}\n")
    real = getattr(Path, method)

    def refused(self: Path, *args: Any, **kwargs: Any) -> Any:
        if self == path:
            raise PermissionError(13, "Permission denied")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, method, refused)

    assert main(["config"]) == 1
    assert "~/.pacenotes/config.yaml cannot be read: Permission denied" in (
        capsys.readouterr().err
    )


def test_ultra_is_left_to_the_user(home: Path) -> None:
    _personal(home, "review: {native: {first: ultra}}\n")

    with pytest.raises(ConfigError, match="ultra is not allowed: it is billed apart"):
        load(None)


def test_an_unknown_key_is_a_warning(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _personal(home, "review: {passes: 2, depth: 3}\nfuture: on\n")

    assert main(["config", "review.passes"]) == 0

    out, err = capsys.readouterr()
    assert out == "2\n"
    assert "unknown key review.depth, ignored" in err
    assert "unknown key future, ignored" in err


def test_no_is_a_language_code_not_false(home: Path) -> None:
    _personal(home, "language: no\n")

    with pytest.raises(ConfigError, match=r"language: 'no' is not allowed"):
        load(None)


def test_another_repositorys_folder_is_not_read(
    home: Path,
    repo: Path,
    fake_git: FakeGit,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _repos(repo, "review: {passes: 3}\n")
    monkeypatch.chdir(repo)
    fake_git.on("remote", "-v", returns="origin\tgit@github.com:o/r.git (fetch)\n")

    assert main(["config", "review.passes", "--repo", "o/other"]) == 0
    assert capsys.readouterr().out == "5\n"
    assert main(["config", "review.passes", "--repo", "o/r"]) == 0
    assert capsys.readouterr().out == "3\n"


def test_the_level_is_that_of_the_largest_issue(home: Path) -> None:
    _personal(home, "review: {native: {first: {XS: low, S: low, M: xhigh}}}\n")
    loaded = load(None)

    assert loaded.level("first", ["XS", "S"]) == "low"
    assert loaded.level("first", ["XS", None]) == "xhigh"
    assert loaded.level("first", ["XS", "L"]) == "high"
    assert loaded.level("next", ["XL"]) == "medium"


def test_a_personal_language_does_not_change_the_repositorys(
    home: Path, repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    _personal(home, "language: fr\n")
    monkeypatch.chdir(repo)

    assert main(["template", "feature"]) == 0
    assert "<!-- pacenotes:lang fr -->" in capsys.readouterr().out

    _write(
        repo / ".github" / "ISSUE_TEMPLATE" / "bug.md",
        "<!-- pacenotes:template bug -->\n<!-- pacenotes:lang en -->\n",
    )
    assert main(["template", "feature"]) == 0
    assert "<!-- pacenotes:lang en -->" in capsys.readouterr().out
    assert main(["template", "feature", "--lang", "fr"]) == 0
    assert "<!-- pacenotes:lang fr -->" in capsys.readouterr().out


def _issues(count: int) -> list[dict[str, Any]]:
    return [
        {
            "number": n,
            "title": f"Issue {n}",
            "labels": [],
            "createdAt": f"2026-01-{n:02d}T00:00:00Z",
            "url": f"https://github.com/o/r/issues/{n}",
        }
        for n in range(1, count + 1)
    ]


def test_next_lists_as_many_as_configured_unless_told(
    home: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _personal(home, "next: {limit: 2}\n")
    fake_gh.on("issue", "list", returns=_issues(6))

    assert main(["next", "--json"]) == 0
    assert len(json.loads(capsys.readouterr().out)["next"]) == 2
    assert main(["next", "--json", "--limit", "4"]) == 0
    assert len(json.loads(capsys.readouterr().out)["next"]) == 4


def _merging(fake_gh: FakeGh, fake_git: FakeGit) -> None:
    behind(fake_gh, 0)
    pull = {
        "number": 9,
        "url": "u",
        "state": "OPEN",
        "mergedAt": None,
        "isDraft": False,
        "isCrossRepository": True,
        "baseRefName": "develop",
        "headRefName": "trips",
        "headRefOid": "a" * 40,
        "body": "Trips.\r\n\r\nCloses #7",
        "comments": [],
        "closingIssuesReferences": [],
    }
    fake_gh.on("pr", "view", returns=pull)
    fake_gh.on("pr", "view", "9", "--json", "state", returns={"state": "MERGED"})
    fake_gh.on("pr", "view", "9", "--json", "id", returns={"id": "PR_9"})
    fake_gh.on("pr", "merge")
    fake_gh.on("api", returns={"default_branch": "develop", "allow_squash_merge": True})
    node = {"data": {"node": {"viewerMergeBodyText": "Trips."}}}
    fake_gh.on("api", "graphql", returns=node)
    fake_gh.on("repo", "view", returns={"nameWithOwner": "o/r"})
    view = {"state": "CLOSED", "body": "", "labels": [], "comments": []}
    fake_gh.on("issue", "view", returns=view)
    fake_git.on("worktree", "list", returns="worktree /repo\0\0")
    fake_git.on("branch", "--show-current", returns="trips\n")


@pytest.mark.parametrize(
    ("given", "used"), [([], "--rebase"), (["--method", "squash"], "--squash")]
)
def test_merge_uses_the_configured_method_unless_told(
    home: Path, fake_gh: FakeGh, fake_git: FakeGit, given: list[str], used: str
) -> None:
    _personal(home, "merge: {method: rebase}\n")
    _merging(fake_gh, fake_git)

    assert main(["merge", "7", "--pr", "9", "--force", *given]) == 0

    [merged] = [call for call in fake_gh.calls if call[:2] == ["pr", "merge"]]
    assert merged[3] == used


REPOSITORYS = [
    "acceptance: false",
    "acceptance: true",
    "review: {mode: native}",
    "decisions: false",
    "decisions: true",
    "merge: {up_to_date: false}",
    "merge: {up_to_date: true}",
]


@pytest.mark.parametrize("text", REPOSITORYS)
@pytest.mark.parametrize("write", [_personal, _claudes])
def test_a_personal_file_never_sets_what_is_the_repository_s_to_choose(
    home: Path,
    write: Callable[[Path, str], Path],
    text: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write(home, f"{text}\n")

    assert main(["config"]) == 1

    err = capsys.readouterr().err
    assert "is the repository's to choose: set it in its .pacenotes/config.yaml" in err
    assert re.sub(r"(\w+): \{(.*)\}", r"\1.\2", text) in err


@pytest.mark.parametrize("text", REPOSITORYS)
def test_a_checkout_at_home_sets_what_is_the_repository_s_to_choose(
    home: Path, text: str, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    (home / ".git").mkdir(parents=True)
    _personal(home, f"{text}\nautonomy: true\n")
    monkeypatch.chdir(home)

    assert main(["config"]) == 0

    rows = {
        line.split()[0]: line.split()[1:]
        for line in capsys.readouterr().out.splitlines()
    }
    name, value = re.sub(r"(\w+): \{(.*)\}", r"\1.\2", text).split(": ")
    assert rows[name] == [value, "~/.pacenotes/config.yaml"]
    assert rows["autonomy"] == ["true", "~/.pacenotes/config.yaml"]


def test_a_checkout_at_home_is_known_through_a_link(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _personal(home, "acceptance: false\n")
    link = tmp_path / "link"
    link.symlink_to(home, target_is_directory=True)

    assert load(link).get("acceptance") is False
    monkeypatch.setenv("HOME", str(link))
    assert load(home).get("acceptance") is False


def test_no_personal_file_changes_what_a_checkout_at_home_alone_may_say(
    home: Path,
) -> None:
    _personal(home, "acceptance: false\nreview: {mode: none, passes: 2}\nhost: files\n")
    _claudes(home, "acceptance: null\nreview: null\nhost: null\n")

    found = load(home)

    assert (found.get("acceptance"), found.get("review.mode")) == (False, "none")
    assert found.get("host") == "files"
    assert found.get("review.passes") == 5

    _claudes(home, "host: github\n")
    assert load(home).get("host") == "files"


def test_a_checkout_at_home_leaves_claude_codes_file_personal(home: Path) -> None:
    _claudes(home, "acceptance: false\n")

    with pytest.raises(ConfigError, match=r"~/\.claude/pacenotes\.yaml: acceptance"):
        load(home)


@pytest.mark.parametrize("text", [*REPOSITORYS, "host: files"])
@pytest.mark.parametrize("linked", [False, True])
def test_the_file_of_a_checkout_at_home_stays_personal_in_another_repository(
    home: Path, repo: Path, text: str, linked: bool
) -> None:
    (home / ".git").mkdir(parents=True)
    path = _personal(home, f"{text}\n")
    if linked:
        (repo / ".pacenotes").mkdir()
        (repo / ".pacenotes" / "config.yaml").symlink_to(path)

    load(home)
    with pytest.raises(ConfigError, match="is the repository's to choose"):
        load(repo)


@pytest.mark.spawns
def test_a_worktree_of_a_checkout_at_home_takes_the_repositorys_keys_from_its_branch(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files_repo.identity(monkeypatch)
    _personal(home, "acceptance: false\nautonomy: true\n")
    git.run(["init", "--quiet"], home)
    git.run(["commit", "--quiet", "--allow-empty", "-m", "init"], home)
    tree = tmp_path / "tree"
    git.run(["worktree", "add", "--quiet", str(tree)], home)

    found = load(tree)
    assert (found.get("acceptance"), found.get("autonomy")) == (True, True)

    _repos(tree, "acceptance: false\n")
    assert load(tree).source("acceptance") == ".pacenotes/config.yaml"


@pytest.mark.parametrize("text", ["acceptance: null", "review: null"])
def test_a_personal_null_leaves_the_gates_to_the_repository(
    home: Path, repo: Path, text: str
) -> None:
    _personal(home, f"{text}\n")
    _repos(repo, "acceptance: false\nreview: {mode: none}\n")

    found = load(repo)

    assert (found.get("acceptance"), found.get("review.mode")) == (False, "none")
    assert found.source("acceptance") == ".pacenotes/config.yaml"


@pytest.mark.spawns
def test_a_worktree_whose_copy_links_to_the_home_file_takes_its_keys(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files_repo.identity(monkeypatch)
    shared = _write(tmp_path / "shared.yaml", "acceptance: false\nautonomy: true\n")
    (home / ".pacenotes").mkdir(parents=True)
    (home / config.REPO_FILE).symlink_to(shared)
    git.run(["init", "--quiet"], home)
    git.run(["add", "--", str(config.REPO_FILE)], home)
    git.run(["commit", "--quiet", "-m", "init"], home)
    tree = tmp_path / "tree"
    git.run(["worktree", "add", "--quiet", str(tree)], home)

    found = load(tree)

    assert (tree / config.REPO_FILE).is_symlink()
    assert (found.get("acceptance"), found.get("autonomy")) == (False, True)
    assert found.ignored == {}


@pytest.fixture
def home_apart(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A repository rooted at the home folder, its git folder elsewhere."""
    files_repo.identity(monkeypatch)
    _personal(home, "acceptance: false\nhost: files\n")
    apart = str(tmp_path / "dots.git")
    git.run(["init", "--quiet", f"--separate-git-dir={apart}"], home)
    git.run(["commit", "--quiet", "--allow-empty", "-m", "init"], home)
    return home


@pytest.mark.spawns
def test_a_checkout_at_home_with_its_git_folder_elsewhere_sets_its_keys(
    home_apart: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    monkeypatch.chdir(home_apart)

    assert main(["config", "acceptance"]) == 0
    assert main(["config", "host"]) == 0
    assert capsys.readouterr().out == "false\nfiles\n"


@pytest.mark.spawns
def test_a_worktree_of_a_home_with_its_git_folder_elsewhere_reads_its_own_copy(
    home_apart: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    tree = tmp_path / "tree"
    git.run(["worktree", "add", "--quiet", str(tree)], home_apart)
    _repos(tree, "review: {mode: none}\n")
    monkeypatch.chdir(tree)

    assert main(["config", "acceptance"]) == 0
    assert main(["config", "review.mode"]) == 0
    assert main(["config", "host"]) == 0
    assert capsys.readouterr().out == "true\nnone\nfiles\n"


@pytest.mark.spawns
@pytest.mark.parametrize("apart", [False, True])
@pytest.mark.parametrize("linked", [False, True])
def test_another_repository_is_refused_the_keys_of_a_home_with_its_git_folder_elsewhere(
    home_apart: Path, tmp_path: Path, apart: bool, linked: bool
) -> None:
    root = tmp_path / "other"
    root.mkdir()
    where = [f"--separate-git-dir={tmp_path / 'other.git'}"] if apart else []
    git.run(["init", "--quiet", *where], root)
    git.run(["commit", "--quiet", "--allow-empty", "-m", "init"], root)
    if linked:
        git.run(["worktree", "add", "--quiet", str(tmp_path / "tree")], root)
        root = tmp_path / "tree"

    with pytest.raises(ConfigError, match="is the repository's to choose"):
        config.of_repository(root)


def _schema_keys(
    node: dict[str, Any], defs: dict[str, Any], prefix: str
) -> Iterator[str]:
    if "$ref" in node:
        node = defs[node["$ref"].rsplit("/", 1)[1]]
    if "oneOf" in node:
        objects = [n for n in node["oneOf"] if n.get("type") == "object"]
        node = objects[0] if objects else node
    properties = node.get("properties")
    if not properties:
        yield prefix
        return
    for name, child in properties.items():
        yield from _schema_keys(child, defs, f"{prefix}.{name}" if prefix else name)


def test_every_key_is_in_the_schema_and_the_docs() -> None:
    schema = json.loads(SCHEMA.read_text())

    assert sorted(_schema_keys(schema, schema["definitions"], "")) == sorted(BY_NAME)
    keys = DOCS.read_text().split("## Keys", 1)[1].split("\n## ", 1)[0]
    documented = set(re.findall(r"^\| `([a-z._]+)`", keys, flags=re.M))
    by_size = {name.rsplit(".", 1)[0] for name in BY_NAME if name[-1].isupper()}
    assert documented == {n for n in BY_NAME if n[-1].islower()} | by_size


def test_the_schema_allows_what_the_code_does() -> None:
    schema = json.loads(SCHEMA.read_text())
    props = schema["properties"]

    assert props["language"]["enum"] == [*languages(), None]
    assert props["review"]["properties"]["passes"]["maximum"] == 10
    assert schema["definitions"]["level"]["enum"][:-1] == list(config.LEVELS)
    assert props["merge"]["properties"]["method"]["enum"][:-1] == list(config.METHODS)
    for name in ("passes",):
        assert (
            props["review"]["properties"][name]["default"]
            == BY_NAME[f"review.{name}"].default
        )
    assert props["acceptance"]["default"] is BY_NAME["acceptance"].default
    mode = props["review"]["properties"]["mode"]
    up_to_date = props["merge"]["properties"]["up_to_date"]
    assert up_to_date["default"] is BY_NAME["merge.up_to_date"].default
    assert mode["enum"] == [*config.REVIEW_MODES, None]
    assert mode["default"] == BY_NAME["review.mode"].default
    audit = props["audit"]["properties"]
    model = schema["definitions"]["model"]["anyOf"][1]["properties"]["claude"]
    assert model["enum"] == list(config.MODELS)
    assert audit["model"]["default"] == BY_NAME["audit.model"].default
    codex = props["codex"]["properties"]["models"]["properties"]
    assert {a: k["default"] for a, k in codex.items()} == config.CODEX_FAMILIES
    assert audit["effort"]["enum"][:-1] == list(config.LEVELS)
    for name in ("model", "effort", "findings"):
        assert audit[name]["default"] == BY_NAME[f"audit.{name}"].default


@pytest.mark.spawns
def test_a_command_that_reads_no_configuration_loads_no_yaml(
    home: Path, tmp_path: Path
) -> None:
    _personal(home, "review: {passes: 2}\n")
    bin_ = tmp_path / "bin"
    _write(bin_ / "gh", "#!/bin/sh\necho '[]'\n").chmod(0o755)
    code = (
        "import sys; from pacenotes.cli import main; main(['search', 'trips']); "
        "print('ruamel' in {m.split('.')[0] for m in sys.modules})"
    )
    env = {
        **os.environ,
        "HOME": str(home),
        "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}",
    }

    done = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )

    assert done.stdout.splitlines()[-1] == "False"


def _accepts_null(node: dict[str, Any], defs: dict[str, Any]) -> bool:
    if "$ref" in node:
        node = defs[node["$ref"].rsplit("/", 1)[1]]
    types = node.get("type", [])
    return None in node.get("enum", []) or "null" in (
        types if isinstance(types, list) else [types]
    )


def _one_ofs(node: Any) -> Iterator[list[dict[str, Any]]]:
    if isinstance(node, dict):
        if "oneOf" in node:
            yield node["oneOf"]
        for child in node.values():
            yield from _one_ofs(child)
    elif isinstance(node, list):
        for child in node:
            yield from _one_ofs(child)


def test_the_schema_takes_null_where_the_files_may_give_it() -> None:
    schema = json.loads(SCHEMA.read_text())
    one_ofs = list(_one_ofs(schema))

    assert one_ofs
    for branches in one_ofs:
        assert sum(_accepts_null(b, schema["definitions"]) for b in branches) == 1


@pytest.mark.parametrize(("written", "shown"), [(None, "true"), ("false", "false")])
def test_the_advisor_is_asked_for_unless_a_file_says_false(
    home: Path, capsys: pytest.CaptureFixture[str], written: str | None, shown: str
) -> None:
    if written:
        _personal(home, f"advisor: {written}\n")

    assert main(["config", "advisor"]) == 0

    assert capsys.readouterr().out == f"{shown}\n"


@pytest.mark.parametrize(
    ("key", "default"),
    [("audit.model", "fable"), ("audit.effort", "null"), ("audit.findings", "null")],
)
def test_the_audit_runs_on_fable_at_the_sessions_effort_and_shows_every_finding(
    home: Path, capsys: pytest.CaptureFixture[str], key: str, default: str
) -> None:
    assert main(["config", key]) == 0

    assert capsys.readouterr().out == f"{default}\n"


@pytest.mark.parametrize(
    ("written", "key"),
    [
        ("audit: {model: gpt}\n", "audit.model"),
        ("audit: {effort: ultra}\n", "audit.effort"),
        ("audit: {effort: extreme}\n", "audit.effort"),
        ("audit: {findings: 0}\n", "audit.findings"),
        ("audit: {findings: many}\n", "audit.findings"),
    ],
)
def test_an_audit_value_not_allowed_is_refused_by_its_key(
    home: Path, capsys: pytest.CaptureFixture[str], written: str, key: str
) -> None:
    _personal(home, written)

    assert main(["config"]) == 1
    assert f"~/.pacenotes/config.yaml: {key}: " in capsys.readouterr().err


@pytest.mark.parametrize(
    ("assistant", "shown"),
    [
        ([], {"review.analysis.first.model": "sonnet", "audit.model": "fable"}),
        (
            ["--assistant", "codex"],
            {
                "review.analysis.first.model": "gpt-6.2-sol",
                "audit.model": "gpt-6.3-astra",
            },
        ),
    ],
)
def test_config_gives_the_models_of_the_assistant_running_it(
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    assistant: list[str],
    shown: dict[str, str],
) -> None:
    monkeypatch.setattr(models, "catalog", lambda: ("gpt-6.3-astra", "gpt-6.2-sol"))
    _personal(home, "review: {analysis: {first: {model: sonnet}}}\n")

    for name, value in shown.items():
        assert main([*assistant, "config", name]) == 0
        assert capsys.readouterr().out == f"{value}\n"
    assert main([*assistant, "config", "--json"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert {name: printed[name]["value"] for name in shown} == shown


@pytest.mark.parametrize("json_", [[], ["--json"]])
def test_a_model_claude_code_does_not_run_hides_no_other_key(
    home: Path, capsys: pytest.CaptureFixture[str], json_: list[str]
) -> None:
    _personal(home, "audit: {model: sol}\nmerge: {method: squash}\n")

    assert main(["config", *json_]) == 1

    out, err = capsys.readouterr()
    assert "squash" in out
    assert "review.passes" in out
    assert "audit.model: 'sol' is no model Claude Code runs" in err


def test_a_limit_on_the_audits_findings_is_the_one_set(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _personal(home, "audit: {findings: 10}\n")

    assert main(["config", "audit.findings"]) == 0
    assert capsys.readouterr().out.strip() == "10"


def test_the_docs_and_the_schema_say_every_finding_is_shown_unless_limited() -> None:
    docs = (SCHEMA.parents[3] / "docs" / "configuration.md").read_text()
    schema = json.loads(SCHEMA.read_text())["properties"]["audit"]["properties"]

    assert "| `audit.findings` | a number | all of them |" in docs
    assert "(all of them unless set)" in " ".join(docs.split())
    assert "its last group whole, so a few more may be" in " ".join(docs.split())
    assert "its last group whole" in schema["findings"]["description"]
    assert schema["findings"]["description"].endswith("unset, all of them.")
