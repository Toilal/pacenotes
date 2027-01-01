from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from pacenotes import config, gh, git, github, gitlab, glab, hosts
from pacenotes.github import GitHubAddresses
from pacenotes.host import Inheritance
from pacenotes.review import Review
from pacenotes.review_comment import render


@pytest.fixture(autouse=True)
def isolated_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A test runs outside any checkout: this repository's own templates stay out."""
    monkeypatch.chdir(tmp_path)


@pytest.fixture(autouse=True)
def isolated_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A test reads no configuration of the user's own, and none another test read,
    nor the sessions running on the machine: its Claude Code folder has none."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    monkeypatch.setattr(config, "_loaded", {})
    monkeypatch.setattr(config, "_contributing", {})
    monkeypatch.setattr(gh, "hostname", "")


@pytest.fixture(autouse=True)
def no_real_gh(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """A unit test starts no program, `gh` least of all, unless marked `spawns`."""
    if request.node.get_closest_marker("spawns"):
        return

    def refused(*args: Any, **kwargs: Any) -> None:
        raise AssertionError(f"a test started a program: {args[0] if args else ''}")

    monkeypatch.setattr(subprocess, "run", refused)
    monkeypatch.setattr(subprocess, "Popen", refused)


@pytest.fixture(autouse=True)
def github_host(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A command goes through GitHub, without looking at a checkout, unless the test
    is marked `real_host`."""
    if not request.node.get_closest_marker("real_host"):
        monkeypatch.setattr(hosts, "find", lambda repo: github.GitHub(repo))


@pytest.fixture(autouse=True)
def nothing_inherited(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A repository inherits no template of its owner, unless the test is marked
    `inherits`: it then answers the host's calls for them itself."""
    if not request.node.get_closest_marker("inherits"):
        for adapter in (github.GitHub, gitlab.GitLab):
            monkeypatch.setattr(adapter, "inherited", lambda self: Inheritance())


@pytest.fixture(autouse=True)
def no_ssh_config(monkeypatch: pytest.MonkeyPatch) -> None:
    """An SSH alias stands for itself: no test reads `~/.ssh/config`."""
    monkeypatch.setattr(hosts, "ssh_host", lambda alias: alias)


Answer = Callable[[list[str]], Any]


@dataclass
class FakeGh:
    """Answers `gh` calls by their leading arguments, and records them. The repository
    has no configuration on the host unless one is given."""

    answers: dict[tuple[str, ...], Any] = field(default_factory=dict)
    calls: list[list[str]] = field(default_factory=list)
    body_files: list[str] = field(default_factory=list)

    def on(
        self, *prefix: str, returns: Any = "", fails: str | None = None, repo: str = ""
    ) -> None:
        """`repo`, for the calls on that one alone."""
        of_repo = (f"--repo={repo}",) if repo else ()
        answer = gh.GhError(fails) if fails is not None else returns
        self.answers[(*of_repo, *prefix)] = answer

    def run(
        self, args: Sequence[str], repo: str | None = None, accept: Any = ()
    ) -> str:
        call = [*args, *(["--repo", repo] if repo else [])]
        self.calls.append(call)
        if args[0] == "api" and args[1].endswith("/"):
            raise gh.GhError("gh: Not Found (HTTP 404)")
        if "--body-file" in args:
            path = Path(args[list(args).index("--body-file") + 1])
            self.body_files.append(path.read_text(encoding="utf-8"))
        for arg in args:
            if arg.startswith("body=@"):
                self.body_files.append(Path(arg[6:]).read_text(encoding="utf-8"))
        if args[0] == "api" and "/contents/.pacenotes/config.yaml?" in args[1]:
            if ("api", args[1]) not in self.answers:
                raise gh.GhError("gh: Not Found (HTTP 404)")
        listed = self.answers.get(("issue", "list"))
        if isinstance(listed, list):
            if (
                args[:2] == ["repo", "view"]
                and args[-2:] == ["--json", "url"]
                and not any(tuple(args[: len(key)]) == key for key in self.answers)
            ):
                return json.dumps({"url": "https://github.com/o/r"})
            if args[:2] == ["api", "graphql"] and f"query={github.ISSUE_PAGE}" in args:
                start = next(
                    (
                        int(arg.split("=")[1])
                        for arg in args
                        if arg.startswith("after=")
                    ),
                    0,
                )
                nodes = [
                    {**item, "labels": {"nodes": item.get("labels", [])}}
                    for item in listed[start : start + 100]
                ]
                info = {
                    "hasNextPage": start + 100 < len(listed),
                    "endCursor": str(start + 100),
                }
                return json.dumps(
                    {
                        "data": {
                            "repository": {"issues": {"nodes": nodes, "pageInfo": info}}
                        }
                    }
                )
        named = [f"--repo={repo}", *args]
        for prefix in sorted(self.answers, key=len, reverse=True):
            if prefix in (tuple(args[: len(prefix)]), tuple(named[: len(prefix)])):
                answer = self.answers[prefix]
                if isinstance(answer, gh.GhError):
                    raise answer
                if isinstance(answer, list) and "--limit" in args:
                    limit = int(args[list(args).index("--limit") + 1])
                    answer = answer[:limit]
                elif isinstance(answer, list) and args[:3] == ["pr", "list", "--head"]:
                    answer = answer[:30]
                return answer if isinstance(answer, str) else json.dumps(answer)
        raise AssertionError(f"unexpected gh call: {call}")


def behind(fake: FakeGh, lacking: int, number: int = 9, base: str = "develop") -> None:
    """The pull request's branch lacks that many commits of its base."""
    head = "e" * 40
    view = ("pr", "view", str(number), "--json", "baseRefName,headRefOid")
    fake.on(*view, returns={"baseRefName": base, "headRefOid": head})
    compared = f"repos/o/r/compare/{base}...{head}"
    fake.on("api", compared, "--jq", ".behind_by", returns=f"{lacking}\n")


@pytest.fixture
def fake_gh(monkeypatch: pytest.MonkeyPatch) -> FakeGh:
    fake = FakeGh()
    monkeypatch.setattr(gh, "run", fake.run)
    return fake


def on_base(
    fake: FakeGh, text: str = "", base: str = "develop", fails: str | None = None
) -> None:
    """The repository's configuration, as that branch of o/r has it on GitHub."""
    path = f"repos/o/r/contents/.pacenotes/config.yaml?ref={base}"
    fake.on("api", path, returns=text, fails=fails)


@dataclass
class FakeGit:
    """Answers `git` calls by their leading arguments, and records them."""

    answers: dict[tuple[str, ...], str | git.GitError] = field(default_factory=dict)
    calls: list[list[str]] = field(default_factory=list)

    def on(self, *prefix: str, returns: str = "", fails: str | None = None) -> None:
        self.answers[prefix] = git.GitError(fails) if fails is not None else returns

    def run(
        self,
        args: Sequence[str],
        cwd: Path,
        *,
        hooks: bool = True,
        missing_ok: bool = False,
        strict: bool = False,
        env: dict[str, str] | None = None,
    ) -> str:
        self.calls.append(list(args))
        for prefix in sorted(self.answers, key=len, reverse=True):
            if tuple(args[: len(prefix)]) == prefix:
                answer = self.answers[prefix]
                if isinstance(answer, git.GitError):
                    raise answer
                return answer
        raise AssertionError(f"unexpected git call: {list(args)}")


def gitignore_as_committed(monkeypatch: pytest.MonkeyPatch) -> None:
    """In a checkout faked by its `.git` folder alone, `.gitignore` is as committed."""

    def committed(path: str, cwd: Path) -> bytes:
        file = cwd / path
        return file.read_bytes() if file.exists() else b""

    def entry(path: str, cwd: Path) -> tuple[str, str]:
        return "100644", committed(path, cwd).hex()

    monkeypatch.setattr(git, "status", lambda path, cwd: "")
    monkeypatch.setattr(git, "indexed", committed)
    monkeypatch.setattr(git, "entry", entry)
    monkeypatch.setattr(git, "staged_as", entry)
    monkeypatch.setattr(git, "blob_id", lambda data, cwd: data.hex())


@pytest.fixture
def fake_git(monkeypatch: pytest.MonkeyPatch) -> FakeGit:
    """A checkout of o/r, its only remote `origin`."""
    fake = FakeGit()
    fake.on("config", "--default", "", "--get")
    fake.on("config", "--null", "--get-all")
    fake.on("remote", returns="origin\n")
    fake.on("update-ref")
    trips = "refs/heads/trips^{commit}"
    fake.on("rev-parse", "--verify", "--quiet", trips, returns="a" * 40)
    fake.on(
        *("config", "--get-all", "remote.origin.fetch"),
        returns="+refs/heads/*:refs/remotes/origin/*\n",
    )
    fake.on("remote", "-v", returns="origin\tgit@github.com:o/r.git (fetch)\n")
    for option in ([], ["--push"]):
        address = "git@github.com:o/r.git\n"
        fake.on("remote", "get-url", *option, "origin", returns=address)
    fake.on(
        "rev-parse",
        "--verify",
        "--quiet",
        "refs/remotes/origin/develop^{commit}",
        returns="f" * 40,
    )
    for name in ("trips", "feat-7-trips"):
        ref = f"refs/remotes/origin/{name}^{{commit}}"
        fake.on("cat-file", "-e", ref, fails="")
        fake.on("cat-file", "-e", f"refs/heads/{name}^{{commit}}", fails="")
    fake.on("ls-remote", "origin")
    fake.on("rev-parse", "--git-dir", returns="/repo/.git/worktrees/trips\n")
    fake.on("rev-parse", "--git-common-dir", returns="/repo/.git\n")
    fake.on("--git-dir=/repo/.git")
    fake.on("--git-dir=/repo/.git", "rev-parse", returns="/repo/.git\n")
    monkeypatch.setattr(git, "run", fake.run)
    gitignore_as_committed(monkeypatch)
    return fake


@dataclass
class FakeGlab:
    """Answers `glab api` calls by their method and the leading part of their
    endpoint, and records them with the fields they send. The project has no
    configuration on the host unless one is given."""

    answers: dict[tuple[str, str], Any] = field(default_factory=dict)
    calls: list[tuple[str, str, Any]] = field(default_factory=list)
    hostnames: set[str] = field(default_factory=set)

    def on(
        self, method: str, path: str, returns: Any = None, fails: str | None = None
    ) -> None:
        self.answers[(method, path)] = (
            glab.GlabError(fails) if fails is not None else returns
        )

    def run(self, args: Sequence[str], hostname: str) -> str:
        path, *options = args
        method = options[options.index("-X") + 1] if "-X" in options else "GET"
        sent = None
        if "--input" in options:
            given = options[options.index("--input") + 1]
            sent = json.loads(Path(given).read_text(encoding="utf-8"))
        self.calls.append((method, path, sent))
        self.hostnames.add(hostname)
        known = [
            (m, p)
            for m, p in self.answers
            if m == method and (path == p or path.startswith((f"{p}/", f"{p}?")))
        ]
        if not known and "/files/.pacenotes%2Fconfig.yaml/raw?" in path:
            raise glab.GlabError("glab: 404 File Not Found (HTTP 404)")
        if not known:
            raise AssertionError(f"unexpected glab call: {method} {path}")
        answer = self.answers[max(known, key=lambda key: len(key[1]))]
        if isinstance(answer, glab.GlabError):
            raise answer
        if callable(answer):
            answer = answer(path)
        return answer if isinstance(answer, str) else json.dumps(answer)


@pytest.fixture
def fake_glab(monkeypatch: pytest.MonkeyPatch) -> FakeGlab:
    fake = FakeGlab()
    monkeypatch.setattr(glab, "run", fake.run)
    return fake


def clean_review(*, mine: bool = True) -> dict[str, Any]:
    """The comment of a pull request whose review, the user's own or not, has one pass
    that found nothing."""
    review = Review()
    review.record("a" * 40, "b" * 40, "2026-12-10 10:00", [])
    return {
        "body": render(review, GitHubAddresses("https://github.com/o/r")),
        "url": "https://github.com/o/r/pull/9#issuecomment-1",
        "viewerDidAuthor": mine,
    }


def issue(
    number: int, *labels: str, title: str = "", created_at: str = ""
) -> dict[str, Any]:
    return {
        "number": number,
        "title": title or f"Issue {number}",
        "labels": [{"name": label} for label in labels],
        "createdAt": created_at or f"2026-01-{number:02d}T00:00:00Z",
        "url": f"https://github.com/o/r/issues/{number}",
    }
