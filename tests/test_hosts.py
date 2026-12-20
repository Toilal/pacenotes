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

    with pytest.raises(
        HostError,
        match=r"set `host: gitlab` or `host: github` in .*`pacenotes setup --files`",
    ):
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


def test_without_a_remote_github_for_a_repository_named(
    checkout: Path, fake_git: FakeGit
) -> None:
    fake_git.on("remote", returns="")

    assert isinstance(hosts.find("g/p"), github.GitHub)


def test_without_a_remote_nor_host_key_the_checkout_is_told_of_issues_in_files(
    checkout: Path,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    fake_gh: FakeGh,
) -> None:
    fake_git.on("remote", returns="")

    with pytest.raises(HostError, match=r"no remote.*`pacenotes setup --files`"):
        hosts.find(None)
    assert main(["show", "5"]) == 1
    assert "`pacenotes setup --files`" in capsys.readouterr().err
    assert fake_gh.calls == []


def test_without_a_remote_the_key_may_say_github(
    checkout: Path, fake_git: FakeGit
) -> None:
    fake_git.on("remote", returns="")
    _config(checkout, "host: github\n")

    assert isinstance(hosts.find(None), github.GitHub)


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
    with pytest.raises(HostError, match="no remote"):
        hosts.find(None)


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
        (GITHUB_REMOTE, "o/r.git", True),
        (GITHUB_REMOTE, "https://github.com/o/r", True),
        (GITHUB_REMOTE, "https://github.com/o/r.git/", True),
        ("https://user:token@github.com/o/r.git", "o/r", True),
        (GITHUB_REMOTE, "o/other", False),
        (GITHUB_REMOTE, "r", False),
        (GITHUB_REMOTE, "evil/o/r", False),
        (GITHUB_REMOTE, "github.com/o/r", False),
        (GITHUB_REMOTE, "ghe.corp/o/r", False),
        (GITHUB_REMOTE, "https://ghe.corp/o/r", False),
        (GITLAB_REMOTE, "company/mygroup/project", True),
        (GITLAB_REMOTE, "https://gitlab.com/company/mygroup/project", True),
        (GITLAB_REMOTE, "mygroup/project", False),
        (GITLAB_REMOTE, "victim/company/mygroup/project", False),
        (GITLAB_REMOTE, "https://gitlab.example.com/company/mygroup/project", False),
        ("/srv/git/r.git", "srv/git/r", False),
    ],
)
def test_a_command_that_writes_takes_only_the_checkout_s_repository(
    fake_git: FakeGit, checkout: Path, remote: str, repo: str, taken: bool
) -> None:
    _remote(fake_git, remote)

    if taken:
        hosts.refuse_other(repo, checkout)
        return
    with pytest.raises(git.GitError, match=f"--repo {repo} is not this checkout's"):
        hosts.refuse_other(repo, checkout)


@pytest.mark.parametrize("repo", ["me/r", "o/r", "https://github.com/o/r"])
def test_a_checkout_with_several_remotes_takes_no_repository(
    fake_git: FakeGit, checkout: Path, repo: str
) -> None:
    fake_git.on("remote", returns="origin\nupstream\n")
    fake_git.on("remote", "get-url", "origin", returns="git@github.com:me/r.git\n")
    fake_git.on("remote", "get-url", "upstream", returns=f"{GITHUB_REMOTE}\n")

    with pytest.raises(git.GitError, match="several remotes"):
        hosts.refuse_other(repo, checkout)
    assert hosts.is_remote(repo, checkout)


def test_the_only_remote_is_the_checkout_s_repository_whatever_its_name(
    fake_git: FakeGit, checkout: Path
) -> None:
    _remote(fake_git, GITHUB_REMOTE, name="upstream")

    hosts.refuse_other("o/r", checkout)


def test_an_ssh_alias_takes_the_host_it_stands_for(
    fake_git: FakeGit, checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _remote(fake_git, "gh:o/r.git")
    monkeypatch.setattr(hosts, "ssh_host", lambda alias: "github.com")

    hosts.refuse_other("https://github.com/o/r", checkout)
    with pytest.raises(git.GitError):
        hosts.refuse_other("https://gitlab.com/o/r", checkout)


def test_a_checkout_without_a_remote_has_no_repository_to_take(
    fake_git: FakeGit, checkout: Path
) -> None:
    fake_git.on("remote", returns="")

    with pytest.raises(git.GitError):
        hosts.refuse_other("o/r", checkout)


@pytest.mark.parametrize(
    ("names", "matches"),
    [
        ("broken\norigin", True),
        ("origin\nbroken", True),
        ("broken", False),
        (None, False),
    ],
)
def test_an_unreadable_remote_does_not_hide_another(
    fake_git: FakeGit, checkout: Path, names: str | None, matches: bool
) -> None:
    if names is None:
        fake_git.on("remote", fails="cannot list remotes")
    else:
        fake_git.on("remote", returns=names)
    fake_git.on("remote", "get-url", "broken", fails="No such remote")

    assert git.is_checkout_of("o/r", checkout) is matches
    assert not git.is_checkout_of("other/o/r", checkout)
    with pytest.raises(git.GitError):
        hosts.refuse_other("o/r", checkout)


@pytest.mark.parametrize(
    ("address", "matches"),
    [
        ("https://alice@github.com/owner/repo.git", True),
        ("https://GITHUB.COM/Owner/repo/", True),
        ("git@github.com:owner/Repo.git", True),
        ("ssh://git@github.com/owner/repo", True),
        ("ssh://git@github.com:22/owner/repo", True),
        ("ssh://git@github.com:2222/owner/repo", False),
        ("https://github.com@other.org/Owner/Repo", False),
        ("https://github.com:8443/Owner/Repo", False),
        ("https://github.com/Fork/Repo", False),
        ("https://other.org/path/@github.com/Owner/Repo", False),
        ("github.com/Owner/Repo", False),
    ],
)
def test_review_remote_identity(
    address: str, matches: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        git,
        "review_ssh_endpoint",
        lambda root, alias, port: {
            "hostname": alias,
            "port": port or "22",
            "user": "git",
        },
    )
    assert hosts.matches_remote("https://github.com/Owner/Repo", address) is matches


@pytest.mark.parametrize(
    ("address", "matches"),
    [
        ("ssh://git@gitlab.example.org:2222/o/r.git", True),
        ("ssh://git@alias:2222/o/r", True),
        ("ssh://git@gitlab.example.org:2223/o/r.git", False),
        ("ssh://git@gitlab.example.org:2222/fork/r.git", False),
        ("ssh://git@other.example.org:2222/o/r.git", False),
        ("git@gitlab.example.org:o/r", False),
    ],
)
def test_review_uses_the_advertised_ssh_endpoint(
    address: str, matches: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        git,
        "review_ssh_endpoint",
        lambda root, alias, port: {
            "hostname": "gitlab.example.org" if alias == "alias" else alias,
            "port": port or "22",
            "user": "git",
        },
    )
    source = "ssh://git@gitlab.example.org:2222/o/r.git"
    assert hosts.matches_remote(source, address) is matches


@pytest.mark.parametrize(("scheme", "default"), [("http", "80"), ("https", "443")])
def test_review_compares_effective_web_ports(scheme: str, default: str) -> None:
    plain = f"{scheme}://example.org/o/r"
    explicit = f"{scheme}://example.org:{default}/o/r"
    custom = f"{scheme}://example.org:8443/o/r"
    assert hosts.matches_remote(plain, explicit + ".git")
    assert hosts.matches_remote(explicit, plain + ".git")
    assert hosts.matches_remote(custom, custom + ".git")
    assert not hosts.matches_remote(custom, plain + ".git")
    assert not hosts.matches_remote(plain, custom + ".git")
    assert not hosts.matches_remote("http://example.org/o/r", "https://example.org/o/r")


@pytest.mark.parametrize(
    ("address", "configured", "expected"),
    [
        ("git@alias:o/r.git", "2222", True),
        ("ssh://git@alias/o/r", "2222", True),
        ("ssh://git@alias:2222/o/r", "22", True),
        ("ssh://git@alias:22/o/r", "2222", False),
        ("git@alias:o/r", "22", False),
    ],
)
def test_review_uses_the_effective_ssh_port(
    address: str,
    configured: str,
    expected: bool,
    monkeypatch: pytest.MonkeyPatch,
    fake_git: FakeGit,
) -> None:
    import subprocess

    def run(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        configured_port = args[args.index("-p") + 1] if "-p" in args else configured
        shown = f"user git\nhostname gitlab.example.org\nport {configured_port}\n"
        return subprocess.CompletedProcess(args, 0, shown, "")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(hosts, "ssh_host", SSH_HOST)
    source = "ssh://git@gitlab.example.org:2222/o/r.git"
    assert hosts.matches_remote(source, address) is expected


@pytest.mark.parametrize(
    ("command", "environment", "expected"),
    [
        ("ssh -p 22", None, True),
        ("ssh -l other -p 22", None, False),
        ("ssh -o User=other -p 22", None, False),
        ("ssh -p22 -o Port", None, False),
        ("ssh -P review", None, True),
        ("ssh -P review -p 22", None, True),
        ("ssh -o HostName=other.example.org -p 22", None, False),
        ("ssh -p 022", None, True),
        ("ssh -p ssh", None, True),
        ("ssh -o Port=022", None, True),
        ("ssh -o Port=ssh", None, True),
        ("custom-ssh -p22", None, False),
        ("ssh -F custom.conf -p22", None, False),
        ("ssh -p22", None, True),
        ("ssh -o Port=22", None, True),
        ("ssh -oPort=22", None, True),
        ("ssh -p 22", "ssh -p 2222", False),
        ("ssh -p 2222", "ssh -p 22", True),
        ("ssh -p 22 -p 2222", None, True),
        ("ssh -i private-key", None, False),
        ("ssh -i private-key -p22", None, True),
        ("ssh -i '-p22'", None, False),
    ],
)
@pytest.mark.spawns
def test_review_checks_gits_ssh_port_override(
    tmp_path: Path,
    fake_git: FakeGit,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    environment: str | None,
    expected: bool,
) -> None:
    monkeypatch.delenv("GIT_SSH_COMMAND", raising=False)
    if environment:
        monkeypatch.setenv("GIT_SSH_COMMAND", environment)
    fake_git.on("config", "--default", "", "--get", "core.sshCommand", returns=command)
    import shutil

    if not shutil.which("ssh"):
        pytest.skip("OpenSSH is unavailable")
    conf = tmp_path / "ssh_config"
    tagged = "Match tagged review\n  Port 22\n" if "-P review" in command else ""
    conf.write_text(tagged + "Host alias\n  HostName example.org\n  Port 2222\n")
    resolve = git.ssh_config
    if "-P review" in command and not resolve(
        "-F", str(conf), "-P", "review", "git@alias"
    ):
        pytest.skip("OpenSSH lacks -P")
    monkeypatch.setattr(
        git,
        "ssh_config",
        lambda *args, **kwargs: resolve("-F", str(conf), *args, **kwargs),
    )
    source = "ssh://git@example.org/o/r.git"
    assert hosts.matches_remote(source, "git@alias:o/r") is expected
    if command != "ssh -P review":
        assert hosts.matches_remote(source, "ssh://git@alias:2222/o/r") is expected
    assert (
        hosts.matches_remote("ssh://git@example.org:022/o/r.git", "git@alias:o/r")
        is expected
    )


def test_a_custom_git_ssh_wrapper_cannot_identify_the_remote(
    monkeypatch: pytest.MonkeyPatch, fake_git: FakeGit
) -> None:
    monkeypatch.delenv("GIT_SSH_COMMAND", raising=False)
    monkeypatch.setenv("GIT_SSH", "my-wrapper")
    monkeypatch.setattr(
        git,
        "ssh_config",
        lambda *args, **kwargs: {
            "hostname": "example.org",
            "port": "22",
            "user": "git",
        },
    )
    assert not hosts.matches_remote("https://example.org/o/r", "git@alias:o/r")


@pytest.mark.spawns
@pytest.mark.parametrize("wrapper", [None, "ssh", "custom-wrapper"])
def test_review_with_real_git_default_ssh_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, wrapper: str | None
) -> None:
    monkeypatch.delenv("GIT_SSH_COMMAND", raising=False)
    monkeypatch.delenv("GIT_SSH", raising=False)
    if wrapper:
        monkeypatch.setenv("GIT_SSH", wrapper)
    git.run(["init", "-q"], tmp_path)
    monkeypatch.setattr(
        git,
        "ssh_config",
        lambda *args, **kwargs: {
            "hostname": "example.org",
            "port": "22",
            "user": "git",
        },
    )
    source = "https://example.org/o/r"
    assert hosts.matches_remote(source, "git@example.org:o/r") is (
        wrapper != "custom-wrapper"
    )
    git.run(["config", "core.sshCommand", "ssh -p 22"], tmp_path)
    assert hosts.matches_remote(source, "git@example.org:o/r")


@pytest.mark.spawns
@pytest.mark.parametrize("value", ["none", "/dev/null"])
def test_review_with_ssh_configuration_disabled(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    import shutil

    if not shutil.which("ssh"):
        pytest.skip("OpenSSH is unavailable")
    source = "https://example.org/o/r"
    monkeypatch.setenv("GIT_SSH_COMMAND", f"ssh -F {value}")
    assert hosts.matches_remote(source, "git@example.org:o/r")
    monkeypatch.setenv("GIT_SSH_COMMAND", f"ssh -F {value} -p 2222")
    assert not hosts.matches_remote(source, "git@example.org:o/r")
