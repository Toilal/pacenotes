from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from pacenotes import config, files, git, sessions

from .conftest import FakeGit

RACES = [
    "error: cannot lock ref 'refs/remotes/origin/develop': is at 1a2b",
    "fatal: update_ref failed: incorrect old value provided",
    "fatal: Unable to create '/repo/.git/packed-refs.lock': File exists.",
]


@pytest.mark.spawns
@pytest.mark.parametrize("refs", [[], [""], ["refs/heads/another", ""]])
def test_first_merge_ref_on_a_branch_with_an_equals_sign(
    tmp_path: Path, refs: list[str]
) -> None:
    git.run(["init", "-q"], tmp_path)
    for ref in refs:
        git.run(["config", "--add", "branch.trips=v2.merge", ref], tmp_path)
    assert git.first_merge_ref("trips=v2", tmp_path) == (refs[0] if refs else None)


def _fetching(
    monkeypatch: pytest.MonkeyPatch, failures: list[str]
) -> tuple[list[Sequence[str]], list[float]]:
    calls: list[Sequence[str]] = []
    waited: list[float] = []

    def run(args: Sequence[str], cwd: Path, **options: object) -> str:
        calls.append(args)
        if failures:
            raise git.GitError(failures.pop(0))
        return ""

    monkeypatch.setattr(git, "run", run)
    monkeypatch.setattr(git.time, "sleep", waited.append)
    return calls, waited


@pytest.mark.parametrize("race", RACES)
def test_a_fetch_another_worktree_raced_is_run_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, race: str
) -> None:
    calls, waited = _fetching(monkeypatch, [race])

    git.fetch("develop", tmp_path)

    assert calls == [["fetch", "--quiet", "origin", "develop"]] * 2
    assert waited == [git.FETCH_WAIT[0]]


def test_a_fetch_that_fails_otherwise_is_not_run_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls, waited = _fetching(
        monkeypatch, ["fatal: Could not read from remote repository."]
    )

    with pytest.raises(git.GitError, match="Could not read from remote"):
        git.fetch("develop", tmp_path)

    assert len(calls) == 1
    assert waited == []


def test_a_fetch_still_raced_after_its_last_wait_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls, waited = _fetching(monkeypatch, [RACES[1]] * (len(git.FETCH_WAIT) + 1))

    with pytest.raises(git.GitError, match="incorrect old value"):
        git.fetch("develop", tmp_path)

    assert len(calls) == len(git.FETCH_WAIT) + 1
    assert waited == list(git.FETCH_WAIT)


def _real_git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, capture_output=True, check=True)


@pytest.fixture
def bare_clone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A bare clone whose default branch is `develop`, with no worktree yet."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "no-global-config"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    source = tmp_path / "source"
    source.mkdir()
    _real_git(source, "init", "-q", "-b", "develop")
    _real_git(
        source, "-c", "user.name=T", "-c", "user.email=t@example.com",
        "commit", "-q", "--allow-empty", "-m", "first",
    )  # fmt: skip
    _real_git(tmp_path, "clone", "-q", "--bare", str(source), "repo.git")
    return tmp_path / "repo.git"


@pytest.mark.spawns
def test_the_main_checkout_of_a_repository_with_no_bare_entry_is_its_first_worktree(
    tmp_path: Path, bare_clone: Path
) -> None:
    main = tmp_path / "main"
    _real_git(tmp_path, "clone", "-q", str(bare_clone), str(main))
    _real_git(main, "worktree", "add", "-q", "-b", "a", str(tmp_path / "a"))

    assert git.main_checkout(tmp_path / "a") == main
    assert git.main_checkout(main) == main


@pytest.mark.spawns
def test_a_bare_clones_main_checkout_is_the_worktree_on_its_head_branch(
    tmp_path: Path, bare_clone: Path
) -> None:
    develop = tmp_path / "zz-develop"
    first = tmp_path / "aa-feature"
    _real_git(bare_clone, "worktree", "add", "-q", str(develop), "develop")
    _real_git(bare_clone, "worktree", "add", "-q", "-b", "feat", str(first))

    assert git.main_checkout(first) == develop
    assert git.main_checkout(develop) == develop


@pytest.mark.spawns
def test_a_bare_clone_with_no_worktree_on_its_head_branch_takes_the_first_listed(
    tmp_path: Path, bare_clone: Path
) -> None:
    _real_git(bare_clone, "worktree", "add", "-q", "-b", "b", str(tmp_path / "bb"))
    _real_git(bare_clone, "worktree", "add", "-q", "-b", "a", str(tmp_path / "aa"))

    assert git.main_checkout(tmp_path / "bb") == tmp_path / "aa"


@pytest.mark.spawns
def test_a_bare_repository_with_no_working_tree_has_no_main_checkout(
    bare_clone: Path,
) -> None:
    with pytest.raises(git.GitError, match="no working tree"):
        git.main_checkout(bare_clone)


@pytest.mark.spawns
def test_a_bare_clones_worktree_whose_folder_is_gone_is_never_its_main_checkout(
    tmp_path: Path, bare_clone: Path
) -> None:
    _real_git(bare_clone, "worktree", "add", "-q", str(tmp_path / "aa"), "develop")
    _real_git(bare_clone, "worktree", "add", "-q", "-b", "z", str(tmp_path / "zz"))
    shutil.rmtree(tmp_path / "aa")

    assert git.main_checkout(tmp_path / "zz") == tmp_path / "zz"


@pytest.mark.spawns
def test_the_default_branch_of_a_repository_with_no_bare_entry_is_its_main_checkouts(
    tmp_path: Path, bare_clone: Path
) -> None:
    main = tmp_path / "main"
    _real_git(tmp_path, "clone", "-q", str(bare_clone), str(main))
    _real_git(main, "worktree", "add", "-q", "-b", "a", str(tmp_path / "a"))

    assert git.default_branch(tmp_path / "a") == "develop"


@pytest.mark.spawns
@pytest.mark.parametrize("on_head", [True, False])
def test_a_bare_clones_default_branch_is_its_head_branch_wherever_it_is_checked_out(
    tmp_path: Path, bare_clone: Path, on_head: bool
) -> None:
    _real_git(bare_clone, "worktree", "add", "-q", "-b", "feat", str(tmp_path / "aa"))
    if on_head:
        _real_git(bare_clone, "worktree", "add", "-q", str(tmp_path / "zz"), "develop")
    else:
        _real_git(bare_clone, "worktree", "add", "-q", "-b", "z", str(tmp_path / "zz"))

    assert git.default_branch(tmp_path / "zz") == "develop"
    assert git.default_branch(tmp_path / "aa") == "develop"


@pytest.mark.spawns
def test_a_bare_clones_locked_worktree_whose_folder_is_gone_is_never_its_main_checkout(
    tmp_path: Path, bare_clone: Path
) -> None:
    _real_git(bare_clone, "worktree", "add", "-q", str(tmp_path / "aa"), "develop")
    _real_git(bare_clone, "worktree", "add", "-q", "-b", "z", str(tmp_path / "zz"))
    _real_git(bare_clone, "worktree", "lock", str(tmp_path / "aa"))
    shutil.rmtree(tmp_path / "aa")

    assert git.main_checkout(tmp_path / "zz") == tmp_path / "zz"


@pytest.mark.spawns
def test_paths_holding_a_newline_are_read_whole_by_every_reader_of_the_worktrees(
    tmp_path: Path, bare_clone: Path
) -> None:
    main = tmp_path / "ma\nin"
    other = tmp_path / "ot\nher"
    _real_git(tmp_path, "clone", "-q", str(bare_clone), str(main))
    _real_git(main, "worktree", "add", "-q", "-b", "x", str(other))

    assert git.main_checkout(other) == main
    assert git.default_branch(other) == "develop"
    assert files._checkout_of(other, "x") == other
    assert [(each.folder, each.branch) for each in sessions.worktrees(other)] == [
        (main, "develop"),
        (other, "x"),
    ]


@pytest.mark.spawns
def test_a_worktree_whose_path_holds_a_blank_line_is_one_entry_with_its_branch(
    tmp_path: Path, bare_clone: Path
) -> None:
    develop = tmp_path / "zz\n\ndevelop"
    _real_git(bare_clone, "worktree", "add", "-q", str(develop), "develop")
    _real_git(bare_clone, "worktree", "add", "-q", "-b", "f", str(tmp_path / "aa"))

    assert git.main_checkout(tmp_path / "aa") == develop
    assert files._checkout_of(tmp_path / "aa", "develop") == develop


@pytest.mark.parametrize(
    "refusal",
    ["error: unknown switch `z'", "error : bascule inconnue « z »"],
)
def test_a_git_that_refuses_z_has_its_worktrees_read_without_it(
    fake_git: FakeGit, refusal: str
) -> None:
    fake_git.on("worktree", "list", "--porcelain", "-z", fails=refusal)
    fake_git.on(
        "worktree", "list", "--porcelain",
        returns="worktree /r\nHEAD abc\nbranch refs/heads/main\n\n"
        "worktree /w\nHEAD abc\nbranch refs/heads/x\n\n",
    )  # fmt: skip

    assert git.worktrees(Path("/r")) == [
        ["worktree /r", "HEAD abc", "branch refs/heads/main"],
        ["worktree /w", "HEAD abc", "branch refs/heads/x"],
    ]
    assert git.main_checkout(Path("/w")) == Path("/r")


def test_worktrees_git_cannot_list_at_all_raise_its_error(fake_git: FakeGit) -> None:
    fake_git.on("worktree", "list", fails="fatal: not a git repository")

    with pytest.raises(git.GitError, match="not a git repository"):
        git.worktrees(Path("/nowhere"))


@pytest.mark.spawns
@pytest.mark.parametrize("case", ["missing", "stale", "tag", "concurrent"])
def test_upstream_in_a_clone_tracking_only_the_feature(
    tmp_path: Path, bare_clone: Path, case: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = git.head(bare_clone)
    source = tmp_path / "source"
    _real_git(
        source,
        "-c",
        "user.name=T",
        "-c",
        "user.email=t@example.com",
        "commit",
        "--allow-empty",
        "-m",
        "second",
    )
    _real_git(source, "push", str(bare_clone), "develop", "develop:feature")
    clone = tmp_path / "clone"
    _real_git(
        tmp_path,
        "clone",
        "--single-branch",
        "-b",
        "feature",
        str(bare_clone),
        str(clone),
    )
    if case == "stale":
        _real_git(clone, "update-ref", "refs/remotes/origin/develop", first)

    elif case == "tag":
        _real_git(bare_clone, "tag", "develop", first)
    elif case == "concurrent":
        _real_git(bare_clone, "branch", "other", first)
        fetch = git.fetch

        def raced(base: str, cwd: Path, remote: str) -> None:
            fetch(base, cwd, remote)
            fetch("other", cwd)

        monkeypatch.setattr(git, "fetch", raced)

    assert git.merge_base("develop", clone) == git.head(source)


@pytest.mark.spawns
def test_upstream_without_a_remote_uses_the_local_base(
    tmp_path: Path, bare_clone: Path
) -> None:
    source = tmp_path / "source"
    assert git.merge_base("develop", source) == git.head(source)


@pytest.mark.parametrize(
    "address",
    [
        "git@host:team/repo",
        "deploy@host:team/repo",
        "host:team/repo",
        "ssh://deploy@host/team/repo",
        "ssh://git@host:22/team/repo",
        "git+ssh://host/team/repo",
        "ssh+git://host/team/repo",
    ],
)
@pytest.mark.parametrize(
    "custom", ["", "GIT_SSH", "GIT_SSH_COMMAND", "core.sshCommand"]
)
def test_origin_destination_only_trusts_standard_ssh(
    fake_git: FakeGit, monkeypatch: pytest.MonkeyPatch, address: str, custom: str
) -> None:
    monkeypatch.delenv("GIT_SSH", raising=False)
    monkeypatch.delenv("GIT_SSH_COMMAND", raising=False)
    if custom.startswith("GIT_"):
        monkeypatch.setenv(custom, "other")
    fake_git.on("remote", "get-url", returns=address)
    fake_git.on("remote", "get-url", "origin", returns=address)
    fake_git.on("config", "--name-only", "--list", "-z", returns=custom)
    monkeypatch.delenv("GIT_CONFIG", raising=False)
    monkeypatch.setattr("getpass.getuser", lambda: "default")
    user = address.split("://")[-1].split("@")[0] if "@" in address else "default"
    monkeypatch.setattr(
        git,
        "ssh_config",
        lambda *args, **kwargs: {"user": user, "hostname": "host", "port": "22"},
    )
    assert git.origin_destination(Path.cwd()) == ("" if custom else address)


@pytest.mark.parametrize(
    "override",
    [
        "GIT_CONFIG",
        "remote.origin.receivepack",
        "remote.origin.vcs",
        "http.curloptresolve",
        "http.https://host/.curloptresolve",
    ],
)
def test_origin_destination_rejects_transport_overrides(
    fake_git: FakeGit, monkeypatch: pytest.MonkeyPatch, override: str
) -> None:
    fake_git.on("config", "--name-only", "--list", "-z", returns=override)
    if override == "GIT_CONFIG":
        monkeypatch.setenv("GIT_CONFIG", "/dev/null")
    fake_git.on("remote", "get-url", returns="https://host/o/p")
    fake_git.on("remote", "get-url", "origin", returns="https://host/o/p")
    assert not git.origin_destination(Path.cwd())


@pytest.mark.parametrize(
    "address", ["http://host/o/p", "https://host/o/p", "/repo.git", "file:///repo.git"]
)
def test_non_ssh_destinations_ignore_ssh_commands(
    fake_git: FakeGit, monkeypatch: pytest.MonkeyPatch, address: str
) -> None:
    monkeypatch.setenv("GIT_SSH", "other")
    fake_git.on("config", "--name-only", "--list", "-z", returns="core.sshcommand")
    fake_git.on("remote", "get-url", returns=address)
    fake_git.on("remote", "get-url", "origin", returns=address)
    assert git.origin_destination(Path.cwd()) == address


@pytest.mark.spawns
@pytest.mark.parametrize("proxy", ["", "http://proxy.example.test:8080"])
def test_cleanup_respects_origin_proxy_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, proxy: str
) -> None:
    address = "https://git.example.test/team/project.git"
    git.run(["init", "--quiet"], tmp_path)
    git.run(["remote", "add", "origin", address], tmp_path)
    git.run(["config", "remote.origin.proxy", proxy], tmp_path)
    git.run(["config", "remote.origin.proxyAuthMethod", "anyauth"], tmp_path)
    run = git.run

    def inspect(args, cwd, **kwargs):
        if "push" not in args:
            return run(args, cwd, **kwargs)
        opts, name = args[: args.index("push")], args[-3]
        for key, value in [("proxy", proxy), ("proxyAuthMethod", "anyauth")]:
            assert (
                run([*opts, "config", "--get", f"remote.{name}.{key}"], cwd, **kwargs)
                == value + "\n"
            )
        assert not proxy or proxy not in " ".join(args)
        return ""

    monkeypatch.setattr(git, "run", inspect)
    git.delete_merged(tmp_path, "topic", "a" * 40, address)


@pytest.mark.spawns
@pytest.mark.parametrize("case", ["ordinary", "multiple", "changed"])
def test_cleanup_resolves_origin_once(
    case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    address = "https://git.example.test/team/project.git"
    git.run(["init", "--quiet"], tmp_path)
    git.run(["remote", "add", "origin", "company:team/project.git"], tmp_path)
    git.run(["config", "url.https://git.example.test/.insteadOf", "company:"], tmp_path)
    git.run(
        [
            "config",
            "url.https://mirror.example.test/.insteadOf",
            "https://git.example.test/",
        ],
        tmp_path,
    )
    if case == "multiple":
        git.run(
            [
                "remote",
                "set-url",
                "--add",
                "origin",
                "https://read.example.test/project.git",
            ],
            tmp_path,
        )
        git.run(
            ["remote", "set-url", "--push", "origin", "company:team/project.git"],
            tmp_path,
        )
    assert git.origin_destination(tmp_path) == address
    run = git.run
    checked = []

    def inspect(args, cwd, **kwargs):
        if "push" not in args:
            return run(args, cwd, **kwargs)
        opts, name = args[: args.index("push")], args[-3]
        if case == "changed":
            run(["config", "--unset", "url.https://git.example.test/.insteadOf"], cwd)
            run(
                ["config", "url.https://other.example.test/.insteadOf", "company:"], cwd
            )
        checked.append(
            run([*opts, "ls-remote", "--get-url", name], cwd, **kwargs).strip()
        )
        return ""

    monkeypatch.setattr(git, "run", inspect)
    git.delete_merged(tmp_path, "topic", "a" * 40, address)
    assert checked == [address]


@pytest.mark.spawns
def test_cleanup_ignores_proxy_of_another_remote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    address = "https://git.example.test/team/project.git"
    git.run(["init", "--quiet"], tmp_path)
    git.run(["remote", "add", "origin", address], tmp_path)
    git.run(["config", "remote.Origin.proxy", "http://other.example.test"], tmp_path)
    run = git.run

    def inspect(args, cwd, **kwargs):
        if "push" not in args:
            return run(args, cwd, **kwargs)
        assert not any(".proxy" in arg for arg in args)
        return ""

    monkeypatch.setattr(git, "run", inspect)
    git.delete_merged(tmp_path, "topic", "a" * 40, address)


@pytest.mark.spawns
@pytest.mark.parametrize("suffix", ["plain", "a=b", "a=b=c"])
def test_cleanup_preserves_the_complete_address(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suffix: str
) -> None:
    address = f"https://git.example.test/team/{suffix}.git"
    git.run(["init", "--quiet"], tmp_path)
    git.run(["remote", "add", "origin", address], tmp_path)
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "test.existing")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "retained")
    run = git.run

    def inspect(args, cwd, **kwargs):
        if "push" not in args:
            return run(args, cwd, **kwargs)
        opts, name = args[: args.index("push")], args[-3]
        assert (
            run([*opts, "ls-remote", "--get-url", name], cwd, **kwargs).strip()
            == address
        )
        assert (
            run([*opts, "config", "--get", "test.existing"], cwd, **kwargs).strip()
            == "retained"
        )
        return ""

    monkeypatch.setattr(git, "run", inspect)
    git.delete_merged(tmp_path, "topic", "a" * 40, address)


@pytest.mark.spawns
def test_cleanup_on_git_without_indexed_configuration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    address = "https://git.example.test/team/project.git"
    git.run(["init", "--quiet"], tmp_path)
    git.run(["remote", "add", "origin", address], tmp_path)
    run = git.run

    def legacy(args, cwd, **kwargs):
        env = kwargs.get("env")
        if env:
            kwargs["env"] = {
                k: v for k, v in env.items() if not k.startswith("GIT_CONFIG_")
            }
        if "push" not in args:
            return run(args, cwd, **kwargs)
        opts, name = args[: args.index("push")], args[-3]
        assert (
            run([*opts, "ls-remote", "--get-url", name], cwd, **kwargs).strip()
            == address
        )
        return ""

    monkeypatch.setattr(git, "run", legacy)
    git.delete_merged(tmp_path, "topic", "a" * 40, address)


@pytest.mark.spawns
@pytest.mark.skipif(os.name != "posix", reason="raw filesystem bytes")
@pytest.mark.parametrize("suffix", [b"\xff", b"\xfe", b"\xef\xbf\xbd"])
def test_cleanup_never_replaces_destination_bytes(
    tmp_path: Path, suffix: bytes
) -> None:
    git.run(["init", "--quiet"], tmp_path)
    target = os.fsencode(tmp_path) + b"/repo-" + suffix
    subprocess.run(["git", "remote", "add", "origin", target], cwd=tmp_path, check=True)
    expected = os.fsdecode(target) if suffix == b"\xef\xbf\xbd" else ""
    assert git.origin_destination(tmp_path) == expected


@pytest.fixture
def git_before_2_31(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A git that echoes `--path-format`, which it does not know, back as a line."""
    known = shutil.which("git")
    old = tmp_path / "old" / "git"
    old.parent.mkdir()
    old.write_text(
        "#!/bin/sh\n"
        "for arg do\n"
        "  shift\n"
        '  case "$arg" in\n'
        '    --path-format=*) echo "$arg" ;;\n'
        '    *) set -- "$@" "$arg" ;;\n'
        "  esac\n"
        "done\n"
        f'exec "{known}" "$@"\n',
        encoding="utf-8",
    )
    old.chmod(0o755)
    monkeypatch.setenv("PATH", f"{old.parent}{os.pathsep}{os.environ['PATH']}")


def _linked_worktree(root: Path) -> Path:
    """A repository at `root`, with a folder in it; the worktree added to it."""
    (root / "folder").mkdir(parents=True)
    git.run(["init", "--quiet"], root)
    who = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    git.run([*who, "commit", "--quiet", "--allow-empty", "-m", "init"], root)
    tree = root.with_name(f"{root.name}-tree")
    git.run(["worktree", "add", "--quiet", "-b", "side", str(tree)], root)
    (tree / "folder").mkdir()
    return tree


def _tells_worktrees_apart(root: Path) -> None:
    tree = _linked_worktree(root)
    assert [git.linked(at) for at in (root, root / "folder")] == [False, False]
    assert [git.linked(at) for at in (tree, tree / "folder")] == [True, True]
    shared = (root / ".git").resolve()
    assert {git.common(at) for at in (root, root / "folder", tree)} == {shared}


@pytest.mark.spawns
def test_a_worktree_is_told_from_the_main_checkout(tmp_path: Path) -> None:
    _tells_worktrees_apart(tmp_path / "repo")


@pytest.mark.spawns
@pytest.mark.skipif(os.name == "nt", reason="the older git is a shell script")
@pytest.mark.usefixtures("git_before_2_31")
def test_a_worktree_is_told_from_the_main_checkout_by_an_older_git(
    tmp_path: Path,
) -> None:
    _tells_worktrees_apart(tmp_path / "repo")


@pytest.mark.spawns
@pytest.mark.skipif(os.name == "nt", reason="no newline in a path there")
def test_a_worktree_is_told_from_the_main_checkout_in_a_path_with_a_newline(
    tmp_path: Path,
) -> None:
    _tells_worktrees_apart(tmp_path / "re\npo")


@pytest.mark.spawns
@pytest.mark.skipif(os.name == "nt", reason="the older git is a shell script")
@pytest.mark.usefixtures("git_before_2_31")
def test_the_configuration_of_a_worktree_is_read_with_an_older_git(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    tree = _linked_worktree(root)
    file = root / ".pacenotes" / "config.yaml"
    file.parent.mkdir()
    file.write_text("host: files\n", encoding="utf-8")
    assert config.deciding_checkout(tree) == root
