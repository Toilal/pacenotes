"""Which host a command goes through: the name of the checkout's remote, else the
`host` key, else the CLI logged in to it."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from pacenotes import git, github, gitlab, hosts
from pacenotes.cli import main
from pacenotes.host import HostError
from tests.conftest import FakeGh, FakeGit, FakeGlab

pytestmark = pytest.mark.real_host
SSH_HOST = hosts.ssh_host


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    (tmp_path / ".git").mkdir()
    return tmp_path


def _remote(fake_git: FakeGit, address: str, name: str = "origin") -> None:
    fake_git.on("remote", returns=f"{name}\n")
    fake_git.on("remote", "get-url", name, returns=f"{address}\n")


def _logged(monkeypatch: pytest.MonkeyPatch, *kinds: str) -> list[str]:
    asked: list[str] = []

    def adapter(kind: str):  # type: ignore[no-untyped-def]
        def logged_in(hostname: str) -> bool:
            asked.append(f"{kind} {hostname}")
            return kind in kinds

        return logged_in

    monkeypatch.setattr(github.GitHub, "logged_in", staticmethod(adapter("github")))
    monkeypatch.setattr(gitlab.GitLab, "logged_in", staticmethod(adapter("gitlab")))
    return asked


def _config(root: Path, text: str) -> None:
    (root / ".pacenotes").mkdir(exist_ok=True)
    (root / ".pacenotes" / "config.yaml").write_text(text)


@pytest.mark.parametrize(
    "address",
    ["git@github.com:o/r.git", "https://github.com/o/r", "ssh://git@github.com/o/r"],
)
def test_a_remote_on_github_goes_through_gh(
    checkout: Path, fake_git: FakeGit, address: str
) -> None:
    _remote(fake_git, address)

    found = hosts.find(None)

    assert isinstance(found, github.GitHub)
    assert found.repo is None


@pytest.mark.parametrize(
    ("address", "project", "hostname"),
    [
        ("https://gitlab.com/g/sub/p.git", "g/sub/p", "gitlab.com"),
        ("git@gitlab.com:g/p.git", "g/p", "gitlab.com"),
        (
            "ssh://git@gitlab.example.com:2222/team/p.git",
            "team/p",
            "gitlab.example.com",
        ),
    ],
)
def test_a_remote_on_gitlab_goes_through_glab(
    checkout: Path, fake_git: FakeGit, address: str, project: str, hostname: str
) -> None:
    _remote(fake_git, address)

    found = hosts.find(None)

    assert isinstance(found, gitlab.GitLab)
    assert (found.project, found.hostname) == (project, hostname)


def test_the_only_remote_counts_when_none_is_origin(
    checkout: Path, fake_git: FakeGit
) -> None:
    _remote(fake_git, "git@gitlab.com:g/p.git", name="upstream")

    assert isinstance(hosts.find(None), gitlab.GitLab)


@pytest.mark.parametrize(
    ("logged", "kind"), [("gitlab", gitlab.GitLab), ("github", github.GitHub)]
)
def test_a_host_its_name_does_not_say_is_the_one_logged_in(
    checkout: Path,
    fake_git: FakeGit,
    monkeypatch: pytest.MonkeyPatch,
    logged: str,
    kind: type,
) -> None:
    _remote(fake_git, "git@git.example.org:team/p.git")
    asked = _logged(monkeypatch, logged)

    found = hosts.find(None)

    assert isinstance(found, kind)
    assert asked == ["github git.example.org", "gitlab git.example.org"]


@pytest.mark.parametrize("logged", [(), ("github", "gitlab")])
def test_a_host_nothing_tells_stops_and_says_how_to_tell_it(
    checkout: Path,
    fake_git: FakeGit,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fake_gh: FakeGh,
    fake_glab: FakeGlab,
    logged: tuple[str, ...],
) -> None:
    _remote(fake_git, "git@git.example.org:team/p.git")
    _logged(monkeypatch, *logged)

    with pytest.raises(HostError, match="set `host: gitlab` or `host: github` in"):
        hosts.find(None)
    assert main(["show", "5"]) == 1
    assert "cannot tell which host git.example.org is" in capsys.readouterr().err
    assert (fake_gh.calls, fake_glab.calls) == ([], [])


@pytest.mark.parametrize(
    ("told", "kind"), [("gitlab", gitlab.GitLab), ("github", github.GitHub)]
)
def test_the_host_key_tells_a_host_its_name_does_not_say(
    checkout: Path,
    fake_git: FakeGit,
    monkeypatch: pytest.MonkeyPatch,
    told: str,
    kind: type,
) -> None:
    _remote(fake_git, "git@git.example.org:team/p.git")
    _config(checkout, f"host: {told}\n")
    asked = _logged(monkeypatch, "github", "gitlab")

    assert isinstance(hosts.find(None), kind)
    assert asked == []


def test_without_a_remote_github(checkout: Path, fake_git: FakeGit) -> None:
    fake_git.on("remote", returns="")

    assert isinstance(hosts.find(None), github.GitHub)
    assert isinstance(hosts.find("g/p"), github.GitHub)


def test_without_a_remote_the_key_may_say_gitlab_for_repo(
    checkout: Path, fake_git: FakeGit
) -> None:
    fake_git.on("remote", returns="")
    home = Path.home() / ".pacenotes"
    home.mkdir(parents=True)
    (home / "config.yaml").write_text("host: gitlab\n")

    found = hosts.find("g/p")

    assert isinstance(found, gitlab.GitLab)
    assert (found.project, found.hostname) == ("g/p", "gitlab.com")
    assert isinstance(hosts.find(None), github.GitHub)


def test_outside_a_checkout_github(fake_git: FakeGit) -> None:
    assert isinstance(hosts.find(None), github.GitHub)
    assert fake_git.calls == []


def test_repo_given_by_its_address_names_host_and_project(
    checkout: Path, fake_git: FakeGit
) -> None:
    _remote(fake_git, "git@github.com:o/r.git")

    found = hosts.find("https://gitlab.example.com/team/sub/p")

    assert isinstance(found, gitlab.GitLab)
    assert (found.project, found.hostname) == ("team/sub/p", "gitlab.example.com")


def test_repo_given_by_its_path_in_a_gitlab_checkout(
    checkout: Path, fake_git: FakeGit
) -> None:
    _remote(fake_git, "git@gitlab.example.com:team/p.git")

    found = hosts.find("team/other")

    assert isinstance(found, gitlab.GitLab)
    assert (found.project, found.hostname) == ("team/other", "gitlab.example.com")


def test_a_command_in_a_gitlab_checkout_goes_through_glab_alone(
    checkout: Path,
    fake_git: FakeGit,
    fake_gh: FakeGh,
    fake_glab: FakeGlab,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from tests.test_host import GitLabWorld

    _remote(fake_git, "git@gitlab.com:o/r.git")
    fake_git.on("branch", "--show-current", returns="trips\n")
    GitLabWorld(fake_glab).issue(5, title="Trips")

    assert main(["show", "5", "--comments", "none"]) == 0

    assert capsys.readouterr().out.startswith("#5 Trips (open)")
    assert fake_glab.calls
    assert fake_glab.hostnames == {"gitlab.com"}
    assert fake_gh.calls == []


def test_the_remotes_name_goes_before_the_key(
    checkout: Path, fake_git: FakeGit
) -> None:
    _remote(fake_git, "git@github.com:o/r.git")
    _config(checkout, "host: gitlab\n")

    assert isinstance(hosts.find(None), github.GitHub)


def test_a_command_that_never_reaches_the_host_never_looks_for_it(
    checkout: Path,
    fake_git: FakeGit,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _remote(fake_git, "git@bitbucket.org:team/app.git")
    asked = _logged(monkeypatch)

    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"cwd": str(checkout)})))

    assert main(["config"]) == 0
    assert main(["hook", "session-start"]) == 0

    assert asked == []
    assert "cannot tell" not in capsys.readouterr().err


def test_a_command_that_reaches_an_unknown_host_says_so(
    checkout: Path,
    fake_git: FakeGit,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _remote(fake_git, "git@bitbucket.org:team/app.git")
    _logged(monkeypatch)

    assert main(["show", "3"]) == 1

    assert "cannot tell which host bitbucket.org is" in capsys.readouterr().err


def _glab_logged_in(monkeypatch: pytest.MonkeyPatch, *hostnames: str) -> list[str]:
    asked: list[str] = []

    def logged_in(hostname: str) -> bool:
        asked.append(hostname)
        return hostname in hostnames

    monkeypatch.setattr(gitlab.GitLab, "logged_in", staticmethod(logged_in))
    return asked


def test_an_ssh_alias_reaches_the_host_it_stands_for(
    checkout: Path, fake_git: FakeGit, monkeypatch: pytest.MonkeyPatch
) -> None:
    _remote(fake_git, "git@gitlab-work:team/app.git")
    aliases = {"gitlab-work": "gitlab.com"}
    monkeypatch.setattr(hosts, "ssh_host", lambda alias: aliases.get(alias, alias))
    _glab_logged_in(monkeypatch, "gitlab.com")

    found = hosts.find(None)

    assert isinstance(found, gitlab.GitLab)
    assert (found.project, found.hostname) == ("team/app", "gitlab.com")


def test_an_https_remote_is_not_read_as_an_alias(
    checkout: Path, fake_git: FakeGit, monkeypatch: pytest.MonkeyPatch
) -> None:
    _remote(fake_git, "https://gitlab.example.org/team/app.git")
    monkeypatch.setattr(hosts, "ssh_host", lambda alias: "elsewhere")

    found = hosts.find(None)

    assert isinstance(found, gitlab.GitLab)
    assert found.hostname == "gitlab.example.org"


@pytest.mark.parametrize(
    ("shown", "host"),
    [
        ("user git\nhostname gitlab.com\nport 22\n", "gitlab.com"),
        ("port 22\n", "alias"),
    ],
)
def test_ssh_tells_the_host_of_an_alias(
    monkeypatch: pytest.MonkeyPatch, shown: str, host: str
) -> None:
    import subprocess

    ran: list[list[str]] = []

    def run(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        ran.append(args)
        return subprocess.CompletedProcess(args, 0, shown, "")

    monkeypatch.setattr(subprocess, "run", run)

    assert SSH_HOST("alias") == host
    assert ran == [["ssh", "-G", "alias"]]


def test_without_ssh_an_alias_stands_for_itself(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import subprocess

    def missing(args: list[str], **kwargs: object) -> None:
        raise FileNotFoundError(args[0])

    monkeypatch.setattr(subprocess, "run", missing)

    assert SSH_HOST("gitlab-work") == "gitlab-work"


@pytest.mark.parametrize(
    ("address", "ssh", "logged", "hostname"),
    [
        (
            "git@gitlab.com:team/app.git",
            "altssh.gitlab.com",
            ["gitlab.com"],
            "gitlab.com",
        ),
        (
            "git@gitlab.com-perso:team/app.git",
            "gitlab.com",
            ["gitlab.com"],
            "gitlab.com",
        ),
        ("git@gitlab-work:team/app.git", "gitlab.com", ["gitlab.com"], "gitlab.com"),
        ("git@gitlab.example.org:team/app.git", "10.0.0.5", [], "gitlab.example.org"),
        ("git@gl:team/app.git", "gitlab.corp.com", [], "gitlab.corp.com"),
        ("git@gitlab.com-perso:team/app.git", "gitlab.com", [], "gitlab.com-perso"),
        (
            "git@gitlab.com:team/app.git",
            "altssh.gitlab.com",
            ["altssh.gitlab.com", "gitlab.com"],
            "gitlab.com",
        ),
    ],
)
def test_only_an_alias_is_read_through_ssh(
    checkout: Path,
    fake_git: FakeGit,
    monkeypatch: pytest.MonkeyPatch,
    address: str,
    ssh: str,
    logged: list[str],
    hostname: str,
) -> None:
    _remote(fake_git, address)
    monkeypatch.setattr(hosts, "ssh_host", lambda alias: ssh)
    _glab_logged_in(monkeypatch, *logged)

    found = hosts.find(None)

    assert isinstance(found, gitlab.GitLab)
    assert found.hostname == hostname


def test_a_name_ssh_keeps_asks_no_login(
    checkout: Path, fake_git: FakeGit, monkeypatch: pytest.MonkeyPatch
) -> None:
    _remote(fake_git, "git@gitlab.com:team/app.git")
    asked = _glab_logged_in(monkeypatch)

    assert hosts.find(None).hostname == "gitlab.com"  # type: ignore[attr-defined]
    assert asked == []


GITHUB_REMOTE = "git@github.com:o/r.git"
GITLAB_REMOTE = "git@gitlab.com:company/mygroup/project.git"


@pytest.mark.parametrize(
    ("remote", "repo", "taken"),
    [
        (GITHUB_REMOTE, "o/r", True),
        (GITHUB_REMOTE, "O/R", True),
        (GITHUB_REMOTE, "github.com/o/r", False),
        (GITHUB_REMOTE, "https://github.com/o/r", True),
        (GITHUB_REMOTE, "https://github.com/o/r.git", True),
        ("https://user:token@github.com/o/r.git", "o/r", True),
        (GITHUB_REMOTE, "o/other", False),
        (GITHUB_REMOTE, "r", False),
        (GITHUB_REMOTE, "evil/o/r", False),
        (GITHUB_REMOTE, "ghe.corp/o/r", False),
        (GITHUB_REMOTE, "https://ghe.corp/o/r", False),
        (GITLAB_REMOTE, "company/mygroup/project", True),
        (GITLAB_REMOTE, "https://gitlab.com/company/mygroup/project", True),
        (GITLAB_REMOTE, "mygroup/project", False),
        (GITLAB_REMOTE, "victim/company/mygroup/project", False),
        (GITLAB_REMOTE, "https://gitlab.example.com/company/mygroup/project", False),
    ],
)
def test_a_command_that_writes_takes_only_a_repository_of_the_checkout(
    fake_git: FakeGit, checkout: Path, remote: str, repo: str, taken: bool
) -> None:
    fake_git.on("remote", "-v", returns=f"origin\t{remote} (fetch)\n")

    if taken:
        hosts.refuse_other(repo, checkout)
        return
    with pytest.raises(git.GitError, match=f"--repo {repo} is not a remote"):
        hosts.refuse_other(repo, checkout)


def _listed(**remotes: str) -> str:
    return "".join(f"{name}\t{url} (fetch)\n" for name, url in remotes.items())


FORK = _listed(origin="git@github.com:me/r.git", upstream=GITHUB_REMOTE)
TWO_HOSTS = _listed(origin="git@gitlab.com:me/x.git", upstream=GITHUB_REMOTE)
GHE = _listed(origin="git@github.mycorp.com:o/r.git")


@pytest.mark.parametrize(
    ("remotes", "repo", "taken"),
    [
        (FORK, "o/r", True),
        (FORK, "me/r", True),
        (TWO_HOSTS, "me/x", True),
        (TWO_HOSTS, "https://github.com/o/r", True),
        (TWO_HOSTS, "o/r", False),
        (TWO_HOSTS, "github.com/o/r", False),
        (_listed(origin="git@ghe.corp.example:o/r.git"), "o/r", False),
        (GHE, "o/r", False),
        (GHE, "https://github.mycorp.com/o/r", True),
        (_listed(origin="git@gitlab.company.com:g/p.git"), "g/p", True),
        (_listed(a=GITHUB_REMOTE, b="git@github.com:o/s.git"), "o/r", False),
    ],
)
def test_a_repository_given_by_its_path_is_taken_on_the_host_the_adapter_reaches(
    fake_git: FakeGit, checkout: Path, remotes: str, repo: str, taken: bool
) -> None:
    fake_git.on("remote", "-v", returns=remotes)

    if taken:
        hosts.refuse_other(repo, checkout)
        return
    with pytest.raises(git.GitError):
        hosts.refuse_other(repo, checkout)


def test_a_path_alone_on_a_host_of_no_known_kind_is_taken_as_the_host_key_says(
    fake_git: FakeGit, checkout: Path
) -> None:
    fake_git.on("remote", "-v", returns=_listed(origin="git@git.company.com:g/p.git"))
    (checkout / ".pacenotes").mkdir()
    (checkout / ".pacenotes" / "config.yaml").write_text("host: gitlab\n")
    hosts.refuse_other("g/p", checkout)


def test_an_ssh_alias_takes_the_host_it_stands_for(
    fake_git: FakeGit, checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_git.on("remote", "-v", returns="origin\tgh:o/r.git (fetch)\n")
    monkeypatch.setattr(hosts, "ssh_host", lambda alias: "github.com")

    hosts.refuse_other("https://github.com/o/r", checkout)
    with pytest.raises(git.GitError):
        hosts.refuse_other("https://gitlab.com/o/r", checkout)


def test_outside_a_checkout_no_repository_is_taken(
    fake_git: FakeGit, checkout: Path
) -> None:
    fake_git.on("remote", "-v", fails="fatal: not a git repository")

    hosts.refuse_other(None, checkout)
    with pytest.raises(git.GitError):
        hosts.refuse_other("o/r", checkout)
