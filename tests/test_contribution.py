"""Contribution mode: a fork's checkout, whose issues and pull requests are upstream's
and whose branches go to origin."""

from __future__ import annotations

import json
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pacenotes import (
    config,
    contribution,
    git,
    github,
    gitlab,
    hosts,
    local,
    review_place,
)
from pacenotes.cli import main
from pacenotes.commands import prerelease
from pacenotes.host import HostError

from . import files_repo
from .conftest import FakeGh, FakeGit, FakeGlab, issue

SSH_HOST = hosts.ssh_host
UP, FORK = "up/r", "me/r"
PULL_URL = f"https://github.com/{UP}/pull"


def _commit(root: Path, name: str) -> str:
    (root / name).write_text("x\n", encoding="utf-8")
    git.run(["add", "--force", name], root)
    git.run(["commit", "--quiet", "-m", f"feat: {name}"], root)
    return git.head(root)


def _config(root: Path, text: str) -> None:
    (root / ".pacenotes").mkdir(exist_ok=True)
    (root / ".pacenotes" / "config.yaml").write_text(text, encoding="utf-8")


def _named(root: Path) -> None:
    """A faked checkout whose git configuration names an upstream."""
    (root / ".git").mkdir()
    text = '[remote "upstream"]\n'
    (root / ".git" / "config").write_text(text, encoding="utf-8")


@pytest.fixture
def fork(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_gh: FakeGh) -> Path:
    """The fork's checkout, on `main`, where origin is a commit behind upstream."""
    files_repo.identity(monkeypatch)
    seed = tmp_path / "seed"
    git.run(["init", "--quiet", "-b", "main", str(seed)], tmp_path)
    _commit(seed, "code.txt")
    for name in ("up", "me"):
        bare = tmp_path / name / "r"
        git.run(["clone", "--quiet", "--bare", str(seed), str(bare)], tmp_path)
    root = tmp_path / "repo"
    git.run(["clone", "--quiet", str(tmp_path / "me/r"), str(root)], tmp_path)
    git.run(["remote", "add", "upstream", str(tmp_path / "up/r")], root)
    _commit(seed, "later.txt")
    git.run(["push", "--quiet", str(tmp_path / "up/r"), "main"], seed)

    def reached(address: str) -> tuple[tuple[str, ...], str]:
        return ("github.com",), "/".join(Path(address).parts[-2:])

    monkeypatch.setattr(hosts, "reached", reached)
    monkeypatch.chdir(root)
    _permissions(fake_gh)
    _named_now(fake_gh, FORK)
    return root


def _permissions(fake: FakeGh, *given: str) -> None:
    fake.on(
        *("api", f"repos/{UP}"),
        returns={
            "default_branch": "main",
            "delete_branch_on_merge": True,
            "permissions": {name: name in given for name in ("triage", "push")},
        },
    )
    fake.on("api", f"repos/{UP}/git/trees/main?recursive=1", returns={"tree": []})


def _named_now(fake: FakeGh, name: str, now: str = "") -> None:
    fake.on("api", f"repos/{name}", returns={"full_name": now or name})


def _upstream_head(root: Path) -> str:
    return git.run(["rev-parse", "main"], root.parent / "up/r").strip()


def _on_origin(root: Path, branch: str) -> bool:
    listed = git.run(["for-each-ref", f"refs/heads/{branch}"], root.parent / "me/r")
    return bool(listed.strip())


def _item(*labels: str, **more: Any) -> dict[str, Any]:
    url = f"https://github.com/{UP}/issues/7"
    return {**issue(7, *labels, title="Trips"), "url": url, "body": "Why.", **more}


def _pull(number: int, source: str, **more: Any) -> dict[str, Any]:
    return {
        "number": number,
        "url": f"{PULL_URL}/{number}",
        "state": "OPEN",
        "isDraft": True,
        "baseRefName": "main",
        "headRefName": "feat-7-trips",
        "isCrossRepository": True,
        "headRepository": {"nameWithOwner": source},
        "body": "Text.\n\nCloses #7",
        **more,
    }


# The mode


@pytest.mark.spawns
@pytest.mark.real_host
def test_a_fork_reads_upstream_by_name(fork: Path, fake_gh: FakeGh) -> None:
    fake_gh.on("issue", "view", returns=_item(state="OPEN"))

    host = hosts.find(None)

    assert host.fork == FORK
    assert host.issue(7).title == "Trips"
    assert host.settings().default_branch == "main"
    assert fake_gh.calls[0][-2:] == ["--repo", UP]
    assert fake_gh.calls[1] == ["api", f"repos/{UP}"]


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("text", ["contribution: {enabled: false}\n", "host: files\n"])
def test_the_mode_turned_off_leaves_origin_the_repository(
    fork: Path, text: str
) -> None:
    _config(fork, text)

    assert contribution.at(fork) is None
    assert git.fetched_base("main", fork) == "origin/main"
    if "false" in text:
        assert isinstance(found := hosts.find(None), github.GitHub)
        assert (found.repo, found.fork) == (None, "")


@pytest.mark.spawns
def test_without_upstream_nothing_changes(fork: Path) -> None:
    git.run(["remote", "remove", "upstream"], fork)

    assert contribution.at(fork) is None
    assert git.fetched_base("main", fork) == "origin/main"


@pytest.mark.real_host
@pytest.mark.parametrize(
    ("upstream", "fork"),
    [
        ("git@github.com:Up/R.git", ""),
        ("git@gitlab.com:other/r.git", ""),
        ("git@github.com:other/r.git", "up/r"),
    ],
)
def test_only_another_repository_of_the_same_host_is_an_upstream(
    tmp_path: Path, fake_git: FakeGit, upstream: str, fork: str
) -> None:
    _named(tmp_path)
    fake_git.on("remote", returns="origin\nupstream\n")
    fake_git.on("symbolic-ref", "--quiet")
    fake_git.on("for-each-ref")
    fake_git.on("remote", "get-url", "origin", returns="https://github.com/up/r\n")
    fake_git.on("remote", "get-url", "upstream", returns=f"{upstream}\n")

    mode = contribution.at(tmp_path)

    assert (mode.fork if mode else "") == fork


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize(("repo", "forked"), [(UP, FORK), (FORK, ""), ("x/y", "")])
def test_a_repository_named_is_the_one_reached(
    fork: Path, repo: str, forked: str
) -> None:
    host = hosts.find(repo)

    assert isinstance(host.sibling(repo), github.GitHub)
    assert host.fork == forked


@pytest.mark.spawns
def test_a_worktree_without_a_configuration_takes_the_main_checkout_s(
    fork: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _config(fork, "next: {limit: 9}\ncontribution: {integration: all}\n")
    tree = fork.parent / "tree"
    git.run(["worktree", "add", "--quiet", str(tree)], fork)
    monkeypatch.chdir(tree)

    assert main(["config", "next.limit"]) == 0
    assert "9" in capsys.readouterr().out
    mode = contribution.at(tree)
    assert mode is not None
    assert mode.integration == "all"

    _config(tree, "next: {limit: 2}\n")
    _forget(monkeypatch)
    assert main(["config", "next.limit"]) == 0
    assert "2" in capsys.readouterr().out
    assert contribution.at(tree) == mode


def _forget(monkeypatch: pytest.MonkeyPatch) -> None:
    """The next command reads the configuration again."""
    monkeypatch.setattr("pacenotes.config._loaded", {})
    monkeypatch.setattr("pacenotes.config._contributing", {})


def _on_fork(root: Path, text: str, name: str = "fork") -> None:
    """The fork's file, committed on its own branch alone."""
    git.run(["switch", "--quiet", "-c", name], root)
    _config(root, text)
    git.run(["add", "--force", ".pacenotes"], root)
    git.run(["commit", "--quiet", "-m", "chore: configuration"], root)


@pytest.mark.spawns
@pytest.mark.parametrize("linked", [False, True])
def test_the_fork_s_configuration_holds_on_a_branch_made_from_upstream(
    fork: Path, monkeypatch: pytest.MonkeyPatch, linked: bool
) -> None:
    _on_fork(fork, "next: {limit: 9}\ncontribution: {integration: all}\n")
    git.fetched_base("main", fork)
    git.run(["switch", "--quiet", "--no-track", "-c", "x", "upstream/main"], fork)
    root = fork
    if linked:
        root = fork.parent / "tree"
        git.run(["worktree", "add", "--quiet", str(root)], fork)
    _forget(monkeypatch)

    assert not (root / ".pacenotes" / "config.yaml").exists()
    mode = contribution.at(root)
    assert mode is not None
    assert mode.integration == "all"
    assert config.at(root).get("next.limit") == 9


@pytest.mark.spawns
def test_upstream_s_own_configuration_does_not_hide_the_fork_s_branch(
    fork: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed = fork.parent / "seed"
    _on_fork(seed, "next: {limit: 3}\n", name="theirs")
    git.run(["push", "--quiet", str(fork.parent / "up/r"), "HEAD:main"], seed)
    _on_fork(fork, "contribution: {integration: all}\n")
    git.fetched_base("main", fork)
    git.run(["switch", "--quiet", "--no-track", "-c", "x", "upstream/main"], fork)
    _forget(monkeypatch)

    mode = contribution.at(fork)
    assert mode is not None
    assert mode.integration == "all"
    assert config.at(fork).get("next.limit") == 3


@pytest.mark.spawns
def test_the_mode_turned_off_on_the_fork_s_branch_stays_off(
    fork: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = "next: {limit: 9}\ncontribution: {enabled: false}\n"
    _on_fork(fork, text)
    git.fetched_base("main", fork)
    git.run(["fetch", "--quiet", "upstream"], fork)
    git.run(["switch", "--quiet", "--no-track", "-c", "x", "upstream/main"], fork)
    _forget(monkeypatch)

    assert contribution.at(fork) is None
    assert config.at(fork).get("next.limit") == 5


@pytest.mark.spawns
def test_a_worktree_out_of_the_mode_does_not_take_it(
    fork: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    git.run(["remote", "remove", "upstream"], fork)
    _config(fork, "next: {limit: 9}\n")
    tree = fork.parent / "tree"
    git.run(["worktree", "add", "--quiet", str(tree)], fork)
    monkeypatch.chdir(tree)

    assert main(["config", "next.limit"]) == 0
    assert "5" in capsys.readouterr().out


@pytest.mark.real_host
@pytest.mark.parametrize(
    ("address", "ssh_name", "server"),
    [
        ("git@github.com:{}.git", "", "github.com"),
        ("https://github.com/{}.git", "", "github.com"),
        ("git@github.example.com:{}.git", "", "github.example.com"),
        ("ssh://git@ssh.github.com:443/{}.git", "", "github.com"),
        ("git@github.com:{}.git", "ssh.github.com", "github.com"),
        ("git@work-github:{}.git", "ssh.github.com", "github.com"),
        ("git@github.work:{}.git", "ssh.github.com", "github.com"),
        ("git@work-github:{}.git", "github.example.com", "github.example.com"),
        ("ssh://git@ssh.github.example.com/{}.git", "", "ssh.github.example.com"),
    ],
)
def test_upstream_is_asked_of_its_own_server(
    tmp_path: Path,
    fake_git: FakeGit,
    monkeypatch: pytest.MonkeyPatch,
    address: str,
    ssh_name: str,
    server: str,
) -> None:
    _named(tmp_path)
    monkeypatch.setattr(hosts, "ssh_host", SSH_HOST)
    monkeypatch.setattr(git, "ssh_config", lambda alias: _ssh(ssh_name))
    fake_git.on("remote", returns="origin\nupstream\n")
    fake_git.on("symbolic-ref", "--quiet")
    fake_git.on("for-each-ref")
    for remote, path in (("origin", FORK), ("upstream", UP)):
        fake_git.on("remote", "get-url", remote, returns=address.format(path))
    asked: list[Any] = []

    def run(argv: list[str], **options: Any) -> subprocess.CompletedProcess[str]:
        if argv[1:3] == ["auth", "status"]:
            known = argv[-1] in ("github.com", "github.example.com")
            return subprocess.CompletedProcess(argv, 0 if known else 1, "", "")
        asked.append((options["env"] or {}).get("GH_HOST"))
        return subprocess.CompletedProcess(argv, 0, "[]", "")

    monkeypatch.setattr(subprocess, "run", run)
    hosts.find(None).labels()

    assert asked == [server]


def _ssh(hostname: str) -> dict[str, str]:
    return {"hostname": hostname} if hostname else {}


@pytest.mark.real_host
@pytest.mark.parametrize(
    ("own", "theirs", "ssh_name", "found"),
    [
        ("ssh://git@ssh.github.com:443/me/r.git", "https://github.com/up/r", "", True),
        ("https://github.com/me/r", "ssh://git@ssh.github.com:443/up/r.git", "", True),
        ("git@work:me/r.git", "https://github.com/up/r", "ssh.github.com", True),
        ("git@work:me/r.git", "https://github.com/up/r", "github.com", True),
        ("ssh://git@altssh.gitlab.com:443/me/r", "https://gitlab.com/up/r", "", True),
        ("git@work:me/r.git", "https://gitlab.com/up/r", "altssh.gitlab.com", True),
        ("ssh://git@ssh.github.com:443/me/r.git", "https://gitlab.com/up/r", "", False),
        ("git@ssh.example.com:me/r.git", "https://example.com/up/r", "", False),
        ("ssh://git@ssh.github.com:443/up/r.git", "https://github.com/up/r", "", False),
    ],
)
def test_a_fork_is_told_whatever_name_ssh_reaches_the_host_by(
    tmp_path: Path,
    fake_git: FakeGit,
    monkeypatch: pytest.MonkeyPatch,
    own: str,
    theirs: str,
    ssh_name: str,
    found: bool,
) -> None:
    _named(tmp_path)
    monkeypatch.setattr(hosts, "ssh_host", SSH_HOST)
    monkeypatch.setattr(git, "ssh_config", lambda alias: _ssh(ssh_name))
    fake_git.on("remote", returns="origin\nupstream\n")
    fake_git.on("remote", "get-url", "origin", returns=f"{own}\n")
    fake_git.on("remote", "get-url", "upstream", returns=f"{theirs}\n")

    assert (contribution.forked(tmp_path) is not None) is found


@pytest.mark.real_host
@pytest.mark.parametrize(
    "repo", ["ssh://git@ssh.github.com:443/me/r.git", "https://github.com/me/r"]
)
def test_a_repository_is_named_by_either_of_its_addresses(
    tmp_path: Path, fake_git: FakeGit, monkeypatch: pytest.MonkeyPatch, repo: str
) -> None:
    monkeypatch.setattr(git, "ssh_config", lambda alias: {})
    fake_git.on("remote", returns="origin\n")
    address = "ssh://git@ssh.github.com:443/me/r.git\n"
    fake_git.on("remote", "get-url", "origin", returns=address)

    assert hosts.is_remote(repo, tmp_path)


@pytest.mark.real_host
def test_out_of_the_mode_gh_chooses_the_server(
    tmp_path: Path, fake_git: FakeGit, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".git").mkdir()
    asked: list[Any] = []

    def run(argv: list[str], **options: Any) -> subprocess.CompletedProcess[str]:
        asked.append(options["env"])
        return subprocess.CompletedProcess(argv, 0, "[]", "")

    monkeypatch.setattr(subprocess, "run", run)
    hosts.find(None).labels()

    assert asked == [None]


# Decisions


@pytest.mark.spawns
@pytest.mark.parametrize("kept", [False, True])
def test_a_decision_is_added_only_where_upstream_keeps_some(
    fork: Path, capsys: pytest.CaptureFixture[str], kept: bool
) -> None:
    folder = fork / ".pacenotes" / "decisions"
    if kept:
        folder.mkdir(parents=True)
        _commit(folder, "1-old.md")
    why = fork / "why.txt"
    why.write_text("Because.\n", encoding="utf-8")
    add = ["decisions", "add", "--issue", "7", "--title", "One", "--why", str(why)]

    assert main(add) == (0 if kept else 1)

    captured = capsys.readouterr()
    assert ("written, not committed" in captured.out) is kept
    assert ("in contribution mode" in captured.err) is not kept
    assert folder.exists() is kept
    assert main(["decisions"]) == 0
    assert ("contribution mode" in capsys.readouterr().out) is not kept


@pytest.mark.spawns
def test_out_of_the_mode_the_first_decision_is_added(
    fork: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    git.run(["remote", "remove", "upstream"], fork)
    why = fork / "why.txt"
    why.write_text("Because.\n", encoding="utf-8")
    add = ["decisions", "add", "--issue", "7", "--title", "One", "--why", str(why)]

    assert main(add) == 0


# Branches


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("on", ["main", "integration"])
def test_start_leaves_from_upstream(fork: Path, on: str) -> None:
    if on != "main":
        git.run(["switch", "--quiet", "-c", on], fork)
    _commit(fork, "mine.txt")

    assert main(["start", "feat-7-trips"]) == 0

    assert git.branch(fork) == "feat-7-trips"
    assert git.head(fork) == _upstream_head(fork)


@pytest.mark.spawns
@pytest.mark.real_host
def test_base_prints_what_it_fetched(
    fork: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["base"]) == 0

    assert capsys.readouterr().out == "upstream/main\n"
    assert git.resolve("upstream/main", fork) == _upstream_head(fork)


@pytest.mark.parametrize(
    ("labels", "given", "named"),
    [
        ((), ["--kind", "feature"], "feat-7-trips\n"),
        (("type:bug",), [], "bug-7-trips\n"),
        ((), [], ""),
    ],
)
def test_branch_takes_the_kind_no_label_tells(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    labels: tuple[str, ...],
    given: list[str],
    named: str,
) -> None:
    fake_git.on("for-each-ref")
    fake_gh.on("issue", "view", returns=_item(*labels, state="OPEN"))

    assert main(["branch", "7", *given]) == (0 if named else 1)

    assert capsys.readouterr().out == named


@pytest.mark.parametrize("state", ["OPEN", "MERGED"])
@pytest.mark.parametrize(("own", "found"), [(True, 9), (False, 20)])
def test_the_user_s_own_pull_request_comes_before_a_newer_one(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    monkeypatch: pytest.MonkeyPatch,
    state: str,
    own: bool,
    found: int,
) -> None:
    monkeypatch.setattr(hosts, "find", lambda repo: github.GitHub(UP, FORK))
    fake_git.on("branch", fails="HEAD is detached")
    _named_now(fake_gh, FORK)
    for number, source in ((9, FORK if own else "a/r"), (20, "b/r")):
        merged = f"2026-12-{number:02d}T00:00:00Z" if state == "MERGED" else None
        pull = _pull(number, source, state=state, mergedAt=merged)
        fake_gh.on("pr", "view", str(number), returns=pull)
    item = replace(github.issue_of(_item(state="OPEN")), closed_by=(9, 20))

    pulled = review_place.pull_request(7, item, github.GitHub(UP, FORK))

    assert pulled is not None
    assert pulled.number == found


def _closed_by(
    fake: FakeGh, monkeypatch: pytest.MonkeyPatch, **sources: dict[str, Any]
) -> None:
    """Issue 7 of upstream, which the pull requests given close: `pN` the fields of
    pull request N, its `source` the repository of its branch."""
    monkeypatch.setattr(hosts, "find", lambda repo: github.GitHub(UP, FORK))
    _named_now(fake, FORK)
    closing = []
    for name, fields in sources.items():
        number = int(name[1:])
        fake.on("pr", "view", str(number), returns=_pull(number, **fields))
        closing.append({"number": number, "url": f"{PULL_URL}/{number}"})
    item = _item("bug", state="OPEN", closedByPullRequestsReferences=closing)
    fake.on("issue", "view", returns=item)


def test_branch_goes_on_with_the_user_s_own_pull_request(
    fake_gh: FakeGh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    theirs = {"source": "b/r", "headRefName": "theirs"}
    _closed_by(fake_gh, monkeypatch, p9={"source": FORK}, p20=theirs)

    assert main(["branch", "7"]) == 0

    out, err = capsys.readouterr()
    assert out == "feat-7-trips\n"
    assert "open pull request #9: its work goes on there" in err


def test_branch_names_the_user_s_beside_the_pull_requests_of_others(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_git.on("for-each-ref")
    _closed_by(
        fake_gh,
        monkeypatch,
        p20={"source": "b/r"},
        p12={"source": UP, "isCrossRepository": False},
        p8={"source": "b/r", "state": "CLOSED"},
    )

    assert main(["branch", "7", "--kind", "bug", "--desc", "words"]) == 0

    out, err = capsys.readouterr()
    assert out == "bug-7-words\n"
    assert err.splitlines() == [
        f"#7 has an open pull request that is not yours: #{n}, {PULL_URL}/{n}"
        for n in (12, 20)
    ]


def test_branch_leaves_the_user_s_own_branch_to_them_beside_another_s_pull_request(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_git.on("for-each-ref", returns="refs/heads/bug-7-first-try\n")
    _closed_by(fake_gh, monkeypatch, p20={"source": "b/r"})
    asked = ["branch", "7", "--kind", "bug", "--desc", "words"]

    assert main(asked) == 1

    out, err = capsys.readouterr()
    assert out == ""
    assert f"#20, {PULL_URL}/20" in err
    assert "you have no open pull request for #7, but branches" in err
    assert "bug-7-first-try" in err

    assert main([*asked, "--new"]) == 0

    assert capsys.readouterr().out == "bug-7-words\n"


@pytest.mark.parametrize(
    ("fork", "pulls", "skill"),
    [
        (FORK, {}, "implement"),
        (FORK, {"p20": "b/r"}, "implement"),
        (FORK, {"p12": UP}, "implement"),
        (FORK, {"p9": FORK}, "merge"),
        (FORK, {"p9": FORK, "p20": "b/r"}, "merge"),
        ("", {"p20": "b/r"}, "merge"),
    ],
)
def test_without_a_review_only_the_user_s_own_pull_request_says_it_is_built(
    tmp_path: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fork: str,
    pulls: dict[str, str],
    skill: str,
) -> None:
    (tmp_path / ".git").mkdir()
    _config(tmp_path, "review: {mode: none}\nacceptance: false\n")
    monkeypatch.chdir(tmp_path)
    fake_git.on("branch", fails="HEAD is detached")
    sources = {name: {"source": source} for name, source in pulls.items()}
    _closed_by(fake_gh, monkeypatch, **sources)
    monkeypatch.setattr(hosts, "find", lambda repo: github.GitHub(UP, fork))
    fake_gh.answers["issue", "view"]["labels"] = [{"name": "status:doing"}]

    assert main(["show", "7", "--json"]) == 0

    assert json.loads(capsys.readouterr().out)["next"]["skill"] == skill


# Pull requests


def _made(fake: FakeGh) -> list[str]:
    return next(c for c in fake.calls if c[:2] == ["api", f"repos/{UP}/pulls"])


@pytest.mark.spawns
@pytest.mark.real_host
def test_pr_pushes_to_the_fork_and_opens_on_upstream(
    fork: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["start", "feat-7-trips"]) == 0
    _commit(fork, "trips.txt")
    fake_gh.on("issue", "view", returns=_item(state="OPEN"))
    fake_gh.on("pr", "list", returns=[_pull(8, "someone/r")])
    made = {"number": 9, "html_url": f"{PULL_URL}/9"}
    fake_gh.on("api", f"repos/{UP}/pulls", returns=made)

    text = fork / "body.md"
    text.write_text("What it does.\n", encoding="utf-8")

    assert main(["pr", "7", "--body", str(text)]) == 0

    assert _on_origin(fork, "feat-7-trips")
    listed = git.run(["for-each-ref"], fork.parent / "up/r")
    assert "feat-7-trips" not in listed
    call = _made(fake_gh)
    assert "head=me:feat-7-trips" in call
    assert "base=main" in call
    assert "draft=true" in call
    assert not any(arg.startswith("head_repo=") for arg in call)
    assert fake_gh.body_files == ["What it does.\n\nCloses #7\n"]
    assert f"PR #9 opened as a draft, closing #7: {PULL_URL}/9" in (
        capsys.readouterr().out
    )


@pytest.mark.spawns
@pytest.mark.real_host
def test_pr_finds_the_fork_s_own_again(
    fork: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["start", "feat-7-trips"]) == 0
    _commit(fork, "trips.txt")
    own = _pull(9, "Me/R")
    fake_gh.on("pr", "list", returns=[_pull(8, "someone/r"), own])
    fake_gh.on("pr", "view", returns=own)

    assert main(["pr", "7"]) == 0

    assert "PR #9 pushed" in capsys.readouterr().out
    listed = next(c for c in fake_gh.calls if c[:2] == ["pr", "list"])
    assert "headRepository" in listed[listed.index("--json") + 1]


@pytest.mark.parametrize("refused", [False, True])
def test_a_fork_that_cannot_share_its_branch_is_proposed_all_the_same(
    fake_gh: FakeGh, monkeypatch: pytest.MonkeyPatch, refused: bool
) -> None:
    calls: list[list[str]] = []

    def run(args: list[str], repo: str | None = None, accept: Any = ()) -> str:
        calls.append(list(args))
        if refused and "maintainer_can_modify=true" in args:
            raise github.gh.GhError("Fork collab can't be granted (HTTP 422)")
        return json.dumps({"number": 9, "html_url": f"{PULL_URL}/9"})

    monkeypatch.setattr(github.gh, "run", run)

    made = github.GitHub(UP, FORK).open_change_request("main", "x", "T", "B")

    assert made.number == 9
    assert len([call for call in calls if "POST" in call]) == 1 + refused
    assert ("maintainer_can_modify=true" in calls[-1]) is not refused


def test_another_refusal_of_a_pull_request_is_said(fake_gh: FakeGh) -> None:
    fake_gh.on("api", f"repos/{UP}/pulls", fails="Validation Failed (HTTP 422)")
    _named_now(fake_gh, FORK)

    with pytest.raises(HostError, match="Validation Failed"):
        github.GitHub(UP, FORK).open_change_request("main", "x", "T", "B")

    assert len([call for call in fake_gh.calls if "POST" in call]) == 1


def test_a_fork_of_the_same_owner_is_named(fake_gh: FakeGh) -> None:
    made = {"number": 9, "html_url": f"{PULL_URL}/9"}
    fake_gh.on("api", f"repos/{UP}/pulls", returns=made)

    _named_now(fake_gh, "Up/r-fork")
    github.GitHub(UP, "Up/r-fork").open_change_request("main", "x", "T", "B")

    assert "head_repo=r-fork" in _made(fake_gh)


def test_a_renamed_fork_is_still_the_user_s(fake_gh: FakeGh) -> None:
    _named_now(fake_gh, FORK, now="new/name")
    pulls = [_pull(8, "x/r"), _pull(9, "New/Name"), _pull(10, "")]
    fake_gh.on("pr", "list", returns=pulls)
    made = {"number": 11, "html_url": f"{PULL_URL}/11"}
    fake_gh.on("api", f"repos/{UP}/pulls", returns=made)
    host = github.GitHub(UP, FORK)

    found = host.change_requests("feat-7-trips")
    host.open_change_request("main", "x", "T", "B")

    assert [p.number for p in found if not p.from_fork] == [9]
    assert "head=new:x" in _made(fake_gh)
    assert fake_gh.calls.count(["api", f"repos/{FORK}"]) == 1


# The integration branch


def _integration(root: Path, name: str = "integration") -> None:
    """The branch as built: upstream's, then a merge of each pull request."""
    base = git.fetched_base("main", root)
    git.run(["switch", "--quiet", "--no-track", "-c", "other", base], root)
    _commit(root, "other.txt")
    git.run(["switch", "--quiet", "--no-track", "-C", name, base], root)
    title = f"Merge other (#3) into {name}"
    git.run(["merge", "--quiet", "--no-ff", "-m", title, "other"], root)


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("case", ["itself", "from it", "from an earlier build", "hand"])
def test_pr_refuses_what_integration_gathers(
    fork: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str], case: str
) -> None:
    _integration(fork)
    if case == "hand":
        git.run(["commit", "--quiet", "--amend", "-m", "all of them"], fork)
    if case != "itself":
        git.run(["switch", "--quiet", "-c", "feat-7-trips"], fork)
        _commit(fork, "trips.txt")
    if case == "from an earlier build":
        git.run(["branch", "--quiet", "-D", "integration"], fork)
    fake_gh.on("pr", "list", returns=[])

    assert main(["pr", "7"]) == 1

    err = capsys.readouterr().err
    assert "upstream/main" in err
    assert ("gathers every open" if case == "itself" else "holds a merge") in err
    assert not _on_origin(fork, git.branch(fork))


@pytest.mark.spawns
def test_a_branch_brought_up_to_date_by_a_merge_is_no_integration(
    fork: Path, fake_gh: FakeGh
) -> None:
    fake_gh.on("pr", "list", returns=[])
    mode = contribution.at(fork)
    assert mode is not None
    git.run(["switch", "--quiet", "-c", "feat-7-trips"], fork)
    _commit(fork, "trips.txt")
    base = git.fetched_base("main", fork)
    git.run(["merge", "--quiet", "--no-ff", "-m", "Merge main", base], fork)
    git.run(["switch", "--quiet", "--no-track", "-c", "integration", base], fork)
    title = "Merge feat-7-trips (#9) into integration"
    git.run(["merge", "--quiet", "--no-ff", "-m", title, "feat-7-trips"], fork)
    git.run(["switch", "--quiet", "feat-7-trips"], fork)

    contribution.refuse(mode, "feat-7-trips", "main", github.GitHub(UP, FORK), fork)


def _kept(root: Path, where: str = "here") -> str:
    """The fork's own branch, with a commit never proposed; the checkout on it."""
    base = git.fetched_base("main", root)
    git.run(["switch", "--quiet", "--no-track", "-c", "fork", base], root)
    made = _commit(root, "kept.txt")
    if where == "on origin":
        git.run(["push", "--quiet", "origin", "fork"], root)
        git.run(["switch", "--quiet", "--detach"], root)
        git.run(["branch", "--quiet", "-D", "fork"], root)
    return made


def _proposes(root: Path, fake: FakeGh, *pulls: dict[str, Any]) -> int:
    fake.on("issue", "view", "7", returns=_item(state="OPEN"))
    fake.on("pr", "list", returns=list(pulls))
    fake.on(
        *("api", f"repos/{UP}/pulls"),
        returns={"number": 9, "html_url": f"{PULL_URL}/9"},
    )
    fake.on("pr", "view", returns=_pull(9, FORK))
    text = root.parent / "text.md"
    text.write_text("What it does.\n", encoding="utf-8")
    return main(["pr", "7", "--body", str(text)])


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("where", ["here", "on origin"])
def test_pr_refuses_a_commit_of_the_fork_s_own_branch(
    fork: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str], where: str
) -> None:
    kept = _kept(fork, where)
    git.run(["switch", "--quiet", "-c", "feat-7-trips"], fork)
    _commit(fork, "trips.txt")

    assert _proposes(fork, fake_gh) == 1

    err = capsys.readouterr().err
    assert f"  {kept[:7]}" in err
    assert "feat: kept.txt" in err
    assert "feat: trips.txt" not in err
    assert "git rebase --onto upstream/main LAST feat-7-trips" in err
    assert not _on_origin(fork, "feat-7-trips")


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("name", ["fork", "fork of merges", "stack/12-13", "stack/13"])
def test_pr_never_proposes_the_branches_others_start_from(
    fork: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    if name == "fork":
        _kept(fork)
    else:
        name = name.split()[0]
        base = git.fetched_base("main", fork)
        git.run(["switch", "--quiet", "--no-track", "-c", "feat-3-parent", base], fork)
        _commit(fork, "parent.txt")
        git.run(["push", "--quiet", "origin", "feat-3-parent"], fork)
        git.run(["switch", "--quiet", "--no-track", "-c", name, base], fork)
        merge = ["merge", "--quiet", "--no-ff", "-m", "Merge feat-3-parent"]
        git.run([*merge, "feat-3-parent"], fork)
    fake_gh.on("pr", "list", "--head", returns=[])

    parent = _pull(3, FORK, headRefName="feat-3-parent")
    assert _proposes(fork, fake_gh, parent) == 1

    assert "never proposed itself" in capsys.readouterr().err
    assert not _on_origin(fork, name)


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("picked", [False, True])
def test_pr_proposes_a_branch_from_upstream_beside_the_fork_s_own(
    fork: Path, fake_gh: FakeGh, monkeypatch: pytest.MonkeyPatch, picked: bool
) -> None:
    kept = _kept(fork)
    assert main(["start", "feat-7-trips"]) == 1
    base = git.fetched_base("main", fork)
    git.run(["switch", "--quiet", "--no-track", "-c", "feat-7-trips", base], fork)
    if picked:
        monkeypatch.setenv("GIT_COMMITTER_DATE", "2030-01-01T00:00:00Z")
        git.run(["cherry-pick", kept], fork)
    else:
        _commit(fork, "trips.txt")

    assert _proposes(fork, fake_gh) == 0

    assert _on_origin(fork, "feat-7-trips")


@pytest.mark.spawns
@pytest.mark.real_host
def test_pr_proposes_a_branch_built_on_several_pull_requests(
    fork: Path, fake_gh: FakeGh
) -> None:
    _kept(fork)
    base = git.fetched_base("main", fork)
    parents = ["feat-3-parent", "feat-4-parent"]
    for name in parents:
        git.run(["switch", "--quiet", "--no-track", "-c", name, base], fork)
        _commit(fork, f"{name}.txt")
        git.run(["push", "--quiet", "origin", name], fork)
    git.run(["switch", "--quiet", "--no-track", "-c", "stack/3-4", base], fork)
    for name in parents:
        git.run(["merge", "--quiet", "--no-ff", f"origin/{name}"], fork)
    git.run(["switch", "--quiet", "-c", "feat-7-trips"], fork)
    _commit(fork, "trips.txt")

    assert _proposes(fork, fake_gh) == 0

    assert _on_origin(fork, "feat-7-trips")
    assert not _on_origin(fork, "stack/3-4")


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("theirs", [False, True])
def test_pr_counts_no_commit_of_an_open_pull_request_as_the_fork_s_own(
    fork: Path, fake_gh: FakeGh, theirs: bool
) -> None:
    base = git.fetched_base("main", fork)
    git.run(["switch", "--quiet", "--no-track", "-c", "feat-3-parent", base], fork)
    _commit(fork, "parent.txt")
    git.run(["push", "--quiet", "origin", "feat-3-parent"], fork)
    git.run(["branch", "--quiet", "fork"], fork)
    git.run(["switch", "--quiet", "-c", "feat-7-trips"], fork)
    _commit(fork, "trips.txt")
    source = "someone/r" if theirs else FORK
    parent = _pull(3, source, headRefName="feat-3-parent")
    fake_gh.on("pr", "list", "--head", returns=[])

    assert _proposes(fork, fake_gh, parent) == int(theirs)

    assert _on_origin(fork, "feat-7-trips") is not theirs


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("mode", [True, False])
def test_tags_not_fetched_are_said_of_the_remote_asked(
    fork: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str], mode: bool
) -> None:
    if not mode:
        _config(fork, "contribution: {enabled: false}\n")
    asked, bare = ("upstream", "up/r") if mode else ("origin", "me/r")
    git.run(["tag", "v1.0.0", "main"], fork.parent / bare)
    _commit(fork, "mine.txt")
    git.run(["tag", "v1.0.0"], fork)
    _permissions(fake_gh)

    prerelease._range(github.GitHub(UP), fork, None)

    assert f"{asked}'s tags were not fetched" in capsys.readouterr().err


# Rights


def test_merge_stops_where_it_may_not(
    fake_gh: FakeGh,
    fake_git: FakeGit,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(hosts, "find", lambda repo: github.GitHub(UP, FORK))
    monkeypatch.setattr(local, "is_kept", lambda host, number: False)
    _permissions(fake_gh, "triage")
    fake_gh.on("pr", "view", returns=_pull(9, FORK, comments=[]))

    assert main(["merge", "7", "--pr", "9"]) == 1

    assert "PR #9 is upstream's to merge" in capsys.readouterr().err
    assert {tuple(c[:2]) for c in fake_gh.calls} == {
        ("pr", "view"),
        ("api", f"repos/{UP}"),
    }


@pytest.mark.spawns
def test_the_fork_s_branch_is_where_a_merged_one_is_deleted(fake_gh: FakeGh) -> None:
    host = github.GitHub(UP, FORK)
    _permissions(fake_gh)
    pull = github.change_request_of(_pull(9, FORK), is_fork=FORK.__eq__)

    assert host.source_url(pull) == f"https://github.com/{FORK}"
    assert host.merged_to(pull, f"https://github.com/{FORK}.git")
    assert not host.merged_to(pull, f"https://github.com/{UP}.git")
    assert not host.settings().deletes_merged


@pytest.mark.spawns
@pytest.mark.real_host
@pytest.mark.parametrize("own", [False, True])
def test_merge_brings_the_checkout_up_to_upstream(
    fork: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str], own: bool
) -> None:
    mine = _commit(fork, "mine.txt") if own else ""
    merged = _pull(9, FORK, state="MERGED", comments=[], headRefName="gone")
    fake_gh.on("pr", "view", returns=merged)
    fake_gh.on("issue", "view", returns=_item(state="CLOSED", comments=[]))

    assert main(["merge", "7", "--pr", "9"]) == 0

    out = capsys.readouterr().out
    assert ("main brought up to upstream's" in out) is not own
    assert ("not pulled" in out) is own
    assert git.head(fork) == (mine or _upstream_head(fork))


# GitLab


@pytest.fixture
def merge_requests(fake_glab: FakeGlab) -> gitlab.GitLab:
    home = "https://gitlab.com"
    fake_glab.on(
        *("GET", "projects/up%2Fr"),
        returns={
            "id": 1,
            "default_branch": "main",
            "permissions": {"project_access": None, "group_access": None},
        },
    )
    forked = {"id": 2, "web_url": f"{home}/{FORK}", "ssh_url_to_repo": "ssh"}
    fake_glab.on("GET", "projects/me%2Fr", returns=forked)
    return gitlab.GitLab(UP, "gitlab.com", FORK)


def test_a_merge_request_is_opened_from_the_fork_s_project(
    merge_requests: gitlab.GitLab, fake_glab: FakeGlab
) -> None:
    url = f"https://gitlab.com/{UP}/-/merge_requests/9"
    made = {"iid": 9, "web_url": url}
    fake_glab.on("POST", "projects/me%2Fr/merge_requests", returns=made)

    assert merge_requests.open_change_request("main", "x", "T", "B").url == url

    sent = next(sent for method, _, sent in fake_glab.calls if method == "POST")
    assert sent["target_project_id"] == 1
    assert (sent["source_branch"], sent["target_branch"]) == ("x", "main")


def test_the_fork_s_merge_requests_are_told_from_others(
    merge_requests: gitlab.GitLab, fake_glab: FakeGlab
) -> None:
    url = f"https://gitlab.com/{UP}/-/merge_requests"
    found = [
        {
            "iid": 8 + n,
            "web_url": f"{url}/{8 + n}",
            "state": "opened",
            "source_project_id": source,
            "target_project_id": 1,
        }
        for n, source in enumerate((3, 2, 1))
    ]
    fake_glab.on("GET", "projects/up%2Fr/merge_requests", returns=found)

    requests = merge_requests.change_requests("x")

    assert [r.number for r in requests if not r.from_fork] == [9]
    assert merge_requests.source_url(requests[1]) == f"https://gitlab.com/{FORK}"


@pytest.mark.parametrize(
    ("group", "shared", "may"),
    [(None, 0, False), (10, 10, False), (20, 20, True), (None, 30, True)],
)
def test_rights_on_gitlab(
    merge_requests: gitlab.GitLab,
    fake_glab: FakeGlab,
    group: int | None,
    shared: int,
    may: bool,
) -> None:
    access = {"access_level": group} if group else None
    given = {"permissions": {"project_access": None, "group_access": access}}
    fake_glab.on("GET", "projects/up%2Fr", returns={"id": 1, **given})
    fake_glab.on("GET", "user", returns={"id": 5})
    member = "projects/1/members/all/5"
    if shared:
        fake_glab.on("GET", member, returns={"access_level": shared})
    else:
        fake_glab.on("GET", member, fails="404 Not found")
    request = {"iid": 9, "user": {"can_merge": may}}
    fake_glab.on("GET", "projects/up%2Fr/merge_requests/9", returns=request)

    assert merge_requests.may_label() is may
    assert merge_requests.may_merge(9) is may
