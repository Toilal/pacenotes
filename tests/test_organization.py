"""`setup --org`: pacenotes' labels in each repository of a GitHub organization, its
templates once, by a pull request on the organization's `.github` repository."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from pacenotes import gh, github, gitlab, hosts
from pacenotes.cli import main
from pacenotes.schema import LABELS
from pacenotes.templates import GITHUB_LAYOUT, KINDS, PR, render
from tests.conftest import FakeGh, FakeGit, FakeGlab

pytestmark = pytest.mark.inherits

ISSUES = GITHUB_LAYOUT.issues.as_posix()
PR_TEMPLATE = GITHUB_LAYOUT.change_request.as_posix()
OURS = [
    {"name": x.name, "color": x.color, "description": x.description} for x in LABELS
]
BASE, TREE, NEW_TREE, MADE = "b" * 40, "t" * 40, "n" * 40, "m" * 40
PROPOSED = "https://github.com/o/.github/pull/1"


def current() -> dict[str, str]:
    files = {f"{ISSUES}/{kind}.md": render(kind, "en", GITHUB_LAYOUT) for kind in KINDS}
    return {**files, PR_TEMPLATE: render(PR, "en", GITHUB_LAYOUT)}


class Org:
    """A GitHub organization `o`, its repositories and its `.github`, answered through
    the fake `gh`, each repository's labels and templates apart."""

    def __init__(self, fake: FakeGh, monkeypatch: pytest.MonkeyPatch) -> None:
        self.fake = fake
        self.labels: dict[str, list[dict[str, str]]] = {}
        self.own: dict[str, list[str]] = {}
        self.failing: dict[str, str] = {}
        self.repos: list[dict[str, Any]] = []
        self.owner_type = "Organization"
        self.role = "admin"
        fake.on("repo", "view", returns={"nameWithOwner": "o/r"})
        fake.on("api", "user/memberships/orgs/o", returns={"role": self.role})
        fake.on("api", "orgs/o", returns={})
        self.shared(files={})
        fake.on("pr", "list", returns=[])
        fake.on("pr", "create", returns=f"{PROPOSED}\n")
        fake.on("api", "-X", "POST", "repos/o/.github/git/refs", returns="{}")
        fake.on("api", "-X", "PATCH", returns="{}")
        fake.on("api", "repos/o/.github/git/ref/heads/main", returns=_sha(BASE))
        fake.on(
            "api", f"repos/o/.github/git/commits/{BASE}", returns={"tree": _sha(TREE)}
        )
        fake.on(
            "api", "-X", "POST", "repos/o/.github/git/trees", returns=_sha(NEW_TREE)
        )
        fake.on("api", "-X", "POST", "repos/o/.github/git/commits", returns=_sha(MADE))
        fake_run = fake.run

        def run(args: Sequence[str], repo: str | None = None, accept: Any = ()) -> str:
            if args[:2] == ["label", "create"] and repo in self.failing:
                fake.calls.append([*args, "--repo", repo])
                raise gh.GhError(self.failing[repo])
            if args[:2] == ["label", "list"] and repo in self.labels:
                fake.calls.append([*args, "--repo", repo])
                return json.dumps(self.labels[repo])
            if args[:2] == ["label", "create"]:
                fake.calls.append([*args, *(["--repo", repo] if repo else [])])
                return ""
            if args[0] == "api" and str(args[1]).endswith(
                "/git/trees/HEAD?recursive=1"
            ):
                name = str(args[1]).split("/")[1:3]
                own = self.own.get("/".join(name), [])
                fake.calls.append(list(args))
                return json.dumps({"tree": [{"path": p, "type": "blob"} for p in own]})
            return fake_run(args, repo, accept)

        monkeypatch.setattr(gh, "run", run)

    def repo(
        self,
        name: str,
        *,
        labels: list[dict[str, str]] | None = None,
        archived: bool = False,
        fork: bool = False,
        push: bool = True,
        own: Sequence[str] = (),
    ) -> None:
        full = f"o/{name}"
        self.repos.append(
            {"full_name": full, "archived": archived, "fork": fork, "push": push}
        )
        self.labels[full] = OURS if labels is None else labels
        self.own[full] = list(own)
        self.fake.on(
            "api",
            "--paginate",
            "orgs/o/repos?per_page=100&type=all",
            returns="\n".join(json.dumps(r) for r in self.repos) + "\n",
        )

    def shared(
        self,
        *,
        files: dict[str, str] | None,
        private: bool = False,
        push: bool = True,
        empty: bool = False,
    ) -> None:
        """The organization's `.github`, holding these files; None: it is missing;
        `empty`: it has no commit yet."""
        source = "repos/o/.github"
        self.fake.on(
            "api",
            "repos/o/r",
            returns={"owner": {"login": "o", "type": self.owner_type}},
        )
        if files is None:
            self.fake.on("api", source, fails="gh: Not Found (HTTP 404)")
            created = {"default_branch": "main"}
            self.fake.on("api", "-X", "POST", "orgs/o/repos", returns=created)
            return
        about = {
            "default_branch": "main",
            "private": private,
            "permissions": {"push": push},
        }
        self.fake.on("api", source, returns=about)
        if empty:
            no_commit = "gh: Git Repository is empty. (HTTP 409)"
            self.fake.on("api", f"{source}/git/trees/main?recursive=1", fails=no_commit)
            self.fake.on("api", f"{source}/git/ref/heads/main", fails=no_commit)
            first = {"commit": {"sha": BASE}}
            self.fake.on(
                "api", "-X", "PUT", f"{source}/contents/README.md", returns=first
            )
            return
        tree = [{"path": path, "type": "blob"} for path in files]
        self.fake.on(
            "api", f"{source}/git/trees/main?recursive=1", returns={"tree": tree}
        )
        for path, text in files.items():
            contents = f"{source}/contents/{quote(path)}?ref=main"
            self.fake.on(
                "api",
                "-H",
                "Accept: application/vnd.github.raw",
                contents,
                returns=text,
            )

    def written(self) -> list[list[str]]:
        return [
            call
            for call in self.fake.calls
            if call[:2] in (["label", "create"], ["pr", "create"])
            or call[:3] in (["api", "-X", "POST"], ["api", "-X", "PATCH"])
        ]

    def labels_created(self) -> dict[str, list[str]]:
        made: dict[str, list[str]] = {}
        for call in self.fake.calls:
            if call[:2] == ["label", "create"]:
                made.setdefault(call[call.index("--repo") + 1], []).append(call[2])
        return made


def _sha(sha: str) -> dict[str, Any]:
    return {"sha": sha, "object": {"sha": sha}}


@pytest.fixture
def org(tmp_path: Path, fake_gh: FakeGh, monkeypatch: pytest.MonkeyPatch) -> Org:
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    return Org(fake_gh, monkeypatch)


def test_the_plan_lists_what_each_repository_lacks_and_changes_nothing(
    org: Org, capsys: pytest.CaptureFixture[str]
) -> None:
    org.repo("a", labels=[])
    org.repo("b")
    org.repo("old", archived=True)
    org.repo("copy", fork=True)

    assert main(["setup", "--org"]) == 0

    out = capsys.readouterr().out
    assert "Left out, archived or forks: old, copy\n" in out
    for path in current():
        assert f"+ {path}\n" in out
    labels = out.split("\nLabels\n")[1]
    assert f"o/a\n+ {LABELS[0].name}: {LABELS[0].description}\n" in labels
    assert f"o/b\n= {len(LABELS)} of pacenotes' {len(LABELS)} labels already" in labels
    assert "o/old" not in labels
    assert "o/copy" not in labels
    assert org.written() == []


def test_apply_creates_the_labels_missing_in_each_repository_chosen_alone(
    org: Org, capsys: pytest.CaptureFixture[str]
) -> None:
    org.repo("a", labels=[])
    org.repo("b")
    org.repo("c", labels=[])
    org.repo("old", archived=True, labels=[])

    assert main(["setup", "--org", "--apply", "--except", "c"]) == 0

    assert org.labels_created() == {"o/a": [x.name for x in LABELS]}


def test_apply_proposes_the_templates_by_a_pull_request_on_github(
    org: Org, capsys: pytest.CaptureFixture[str]
) -> None:
    org.repo("a")

    assert main(["setup", "--org", "--apply"]) == 0

    calls = org.fake.calls
    tree = next(
        c for c in calls if c[:4] == ["api", "-X", "POST", "repos/o/.github/git/trees"]
    )
    assert tree
    branch = next(
        c for c in calls if c[:4] == ["api", "-X", "POST", "repos/o/.github/git/refs"]
    )
    assert "ref=refs/heads/pacenotes-templates" in branch
    created = next(c for c in calls if c[:2] == ["pr", "create"])
    assert created[created.index("--repo") + 1] == "o/.github"
    assert f"Templates proposed: {PROPOSED}" in capsys.readouterr().out


def test_the_files_proposed_are_pacenotes_templates(
    org: Org, monkeypatch: pytest.MonkeyPatch
) -> None:
    org.repo("a")
    sent: list[Any] = []
    monkeypatch.setattr(
        github, "_post", lambda path, data: sent.append((path, data)) or _sha(MADE)
    )

    assert main(["setup", "--org", "--apply"]) == 0

    files = {b["path"]: b["content"] for b in sent[0][1]["tree"]}
    assert files == current()
    assert sent[1][1]["message"] == "chore: add pacenotes' templates"


def test_the_repositories_whose_own_templates_hide_the_organizations_are_named(
    org: Org, capsys: pytest.CaptureFixture[str]
) -> None:
    org.repo("a", own=[f"{ISSUES}/form.yml"])
    org.repo("b", own=[".github/pull_request_template.md"])
    org.repo("c", own=["README.md"])

    assert main(["setup", "--org"]) == 0

    assert (
        "Their own templates hide the organization's in: a (issue templates), "
        "b (pull request template)\n"
    ) in capsys.readouterr().out


def test_a_persons_repository_is_said_and_nothing_changes(
    org: Org, capsys: pytest.CaptureFixture[str]
) -> None:
    org.owner_type = "User"
    org.shared(files={})

    assert main(["setup", "--org", "--apply"]) == 1

    assert "belongs to a person, not an organization" in capsys.readouterr().err
    assert org.written() == []


@pytest.mark.parametrize(
    ("make", "said"),
    [
        (
            lambda o: o.repo("a", push=False, labels=[]),
            "o/a: pushing to it, to create its labels",
        ),
        (
            lambda o: (o.repo("a"), o.shared(files={}, push=False)),
            "o/.github: pushing to it, to propose the templates there",
        ),
        (
            lambda o: (
                o.repo("a"),
                o.shared(files=None),
                o.fake.on("api", "user/memberships/orgs/o", returns={"role": "member"}),
            ),
            "o: creating a public repository in it, o/.github",
        ),
    ],
)
def test_a_right_missing_is_named_before_any_change(
    org: Org, capsys: pytest.CaptureFixture[str], make: Any, said: str
) -> None:
    make(org)

    assert main(["setup", "--org"]) == 0
    assert f"  ! {said}\n" in capsys.readouterr().out

    assert main(["setup", "--org", "--apply"]) == 1

    out, err = capsys.readouterr()
    assert f"  ! {said}\n" in out
    assert "rights missing" in err
    assert org.written() == []


def test_run_again_changes_only_what_is_missing(
    org: Org, capsys: pytest.CaptureFixture[str]
) -> None:
    org.repo("a")
    org.shared(files=current())

    assert main(["setup", "--org", "--apply"]) == 0

    assert org.written() == []
    out = capsys.readouterr().out
    for path in current():
        assert f"= {path}\n" in out


def test_a_pull_request_still_open_is_updated_not_opened_again(
    org: Org, capsys: pytest.CaptureFixture[str]
) -> None:
    org.repo("a")
    org.fake.on("pr", "list", returns=[{"url": PROPOSED}])
    org.fake.on(
        "api", "repos/o/.github/git/ref/heads/pacenotes-templates", returns=_sha(BASE)
    )

    assert main(["setup", "--org", "--apply"]) == 0

    calls = org.fake.calls
    assert not [c for c in calls if c[:2] == ["pr", "create"]]
    assert not [
        c for c in calls if c[:4] == ["api", "-X", "POST", "repos/o/.github/git/refs"]
    ]
    moved = [c for c in calls if c[:3] == ["api", "-X", "PATCH"]]
    assert moved == [
        [
            "api",
            "-X",
            "PATCH",
            "repos/o/.github/git/refs/heads/pacenotes-templates",
            "-f",
            f"sha={MADE}",
        ]
    ]
    assert f"Templates proposed: {PROPOSED}" in capsys.readouterr().out


def test_the_same_files_again_make_no_commit(org: Org) -> None:
    org.repo("a")
    org.fake.on("api", "-X", "POST", "repos/o/.github/git/trees", returns=_sha(TREE))

    assert main(["setup", "--org", "--apply"]) == 0

    calls = org.fake.calls
    assert not [
        c
        for c in calls
        if c[:4] == ["api", "-X", "POST", "repos/o/.github/git/commits"]
    ]


def test_a_repository_failing_leaves_the_others_done_and_says_what_to_run(
    org: Org, capsys: pytest.CaptureFixture[str]
) -> None:
    org.repo("a", labels=[])
    org.repo("b", labels=[])
    org.failing["o/a"] = "HTTP 403: forbidden"

    assert main(["setup", "--org", "--apply"]) == 1

    assert set(org.labels_created()) == {"o/a", "o/b"}
    assert org.labels_created()["o/b"] == [x.name for x in LABELS]
    err = capsys.readouterr().err
    assert "o/a: HTTP 403: forbidden" in err
    assert "Run again: pacenotes setup --org --apply --only a\n" in err


def test_the_default_labels_are_given_with_the_page_to_enter_them_on(
    org: Org, capsys: pytest.CaptureFixture[str]
) -> None:
    org.repo("a")

    assert main(["setup", "--org"]) == 0

    out = capsys.readouterr().out
    assert "https://github.com/organizations/o/settings/repository-defaults" in out
    for label in LABELS:
        assert f"  {label.name} #{label.color}: {label.description}\n" in out


def test_a_private_github_repository_reaches_no_repository_and_stays_private(
    org: Org, capsys: pytest.CaptureFixture[str]
) -> None:
    org.repo("a")
    org.shared(files={}, private=True)

    assert main(["setup", "--org", "--apply"]) == 0

    assert "o/.github is private: GitHub shares none of it" in capsys.readouterr().out
    assert org.written() == []


def test_a_missing_github_repository_is_created_public_then_proposed_to(
    org: Org, capsys: pytest.CaptureFixture[str]
) -> None:
    org.repo("a")
    org.shared(files=None)

    assert main(["setup", "--org"]) == 0
    assert "+ o/.github, public" in capsys.readouterr().out
    assert org.written() == []

    assert main(["setup", "--org", "--apply"]) == 0

    created = next(
        c for c in org.fake.calls if c[:4] == ["api", "-X", "POST", "orgs/o/repos"]
    )
    assert "name=.github" in created
    assert "private=false" in created
    assert any(c[:2] == ["pr", "create"] for c in org.fake.calls)


@pytest.mark.parametrize(
    "extra", [["--adopt"], ["--map", "bug=type:bug"], ["--no-commit"], ["--files"]]
)
def test_what_is_done_one_repository_at_a_time_is_refused_with_org(
    org: Org, capsys: pytest.CaptureFixture[str], extra: list[str]
) -> None:
    assert main(["setup", "--org", "--apply", *extra]) == 1

    assert "in each repository's checkout, not with --org" in capsys.readouterr().err
    assert org.fake.calls == []


def test_a_repository_not_to_take_is_refused_by_name(
    org: Org, capsys: pytest.CaptureFixture[str]
) -> None:
    org.repo("a")
    org.repo("old", archived=True)

    assert main(["setup", "--org", "--only", "old", "zz"]) == 1

    assert "o has no repository to take named old, zz" in capsys.readouterr().err


def test_setup_org_on_gitlab_is_refused_before_anything_is_read(
    tmp_path: Path,
    fake_glab: FakeGlab,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(hosts, "find", lambda repo: gitlab.GitLab("o/r", "gitlab.com"))

    assert main(["setup", "--org"]) == 1

    assert "GitLab has no organizations, which setup --org needs" in (
        capsys.readouterr().err
    )
    assert fake_glab.calls == []


def test_the_templates_language_is_github_s_before_the_checkout_s(
    org: Org, capsys: pytest.CaptureFixture[str]
) -> None:
    org.repo("a")
    org.shared(files=current())
    own = Path(ISSUES) / "feature.md"
    own.parent.mkdir(parents=True)
    own.write_text(render("feature", "fr", GITHUB_LAYOUT))

    assert main(["setup", "--org"]) == 0

    out = capsys.readouterr().out
    assert "Templates, in English (en), in o/.github\n" in out
    assert "~ " not in out


def test_without_templates_in_github_the_configured_language_is_taken(
    org: Org, capsys: pytest.CaptureFixture[str]
) -> None:
    org.repo("a")
    Path(".pacenotes").mkdir()
    Path(".pacenotes/config.yaml").write_text("language: fr\n")

    assert main(["setup", "--org"]) == 0

    assert "Templates, in Français (fr), in o/.github\n" in capsys.readouterr().out


def test_a_read_only_repository_with_nothing_to_change_needs_no_right(
    org: Org, capsys: pytest.CaptureFixture[str]
) -> None:
    org.repo("a", push=False)
    org.repo("b", labels=[])
    org.shared(files=current())

    assert main(["setup", "--org", "--apply"]) == 0

    assert "Rights missing" not in capsys.readouterr().out
    assert org.labels_created() == {"o/b": [x.name for x in LABELS]}


def test_a_github_repository_out_of_reach_is_told_apart_from_a_missing_one(
    org: Org, capsys: pytest.CaptureFixture[str]
) -> None:
    org.repo("a")
    org.shared(files=None)
    org.fake.on("api", "user/memberships/orgs/o", returns={"role": "member"})
    org.fake.on(
        "api", "orgs/o", returns={"members_can_create_public_repositories": True}
    )
    org.fake.on(
        "api", "-X", "POST", "orgs/o/repos", fails="name already exists (HTTP 422)"
    )

    assert main(["setup", "--org"]) == 0
    assert "unless it exists, private and out of your reach" in capsys.readouterr().out

    assert main(["setup", "--org", "--apply"]) == 1

    err = capsys.readouterr().err
    assert "o/.github exists, private and out of your reach: its templates" in err
    assert not any(c[:2] == ["pr", "create"] for c in org.fake.calls)


def test_an_owner_is_told_a_missing_github_repository_without_doubt(
    org: Org, capsys: pytest.CaptureFixture[str]
) -> None:
    org.repo("a")
    org.shared(files=None)

    assert main(["setup", "--org"]) == 0

    assert "out of your reach" not in capsys.readouterr().out


def test_an_empty_github_repository_holds_no_template_and_gets_a_first_commit(
    org: Org, capsys: pytest.CaptureFixture[str]
) -> None:
    org.repo("a")
    org.shared(files={}, empty=True)

    assert main(["setup", "--org"]) == 0
    out = capsys.readouterr().out
    for path in current():
        assert f"+ {path}\n" in out

    assert main(["setup", "--org", "--apply"]) == 0

    puts = [c for c in org.fake.calls if c[:3] == ["api", "-X", "PUT"]]
    assert [c[3] for c in puts] == ["repos/o/.github/contents/README.md"]
    branched = [
        c
        for c in org.fake.calls
        if c[:4] == ["api", "-X", "POST", "repos/o/.github/git/refs"]
    ]
    assert f"sha={BASE}" in branched[0]
    assert f"Templates proposed: {PROPOSED}" in capsys.readouterr().out


def test_a_pull_request_template_not_pacenotes_is_kept_even_with_force(
    org: Org, capsys: pytest.CaptureFixture[str]
) -> None:
    org.repo("a")
    named = ".github/PULL_REQUEST_TEMPLATE/feature.md"
    issues = {p: t for p, t in current().items() if p != PR_TEMPLATE}
    org.shared(files={**issues, named: "## What\n"})

    assert main(["setup", "--org", "--apply", "--force"]) == 0

    out = capsys.readouterr().out
    assert f"Pull request template kept: {named} (not pacenotes')\n" in out
    assert "Templates proposed" not in out
    trees = [
        c
        for c in org.fake.calls
        if c[:4] == ["api", "-X", "POST", "repos/o/.github/git/trees"]
    ]
    assert trees == []


def test_pacenotes_pull_request_template_is_compared_where_it_is(
    org: Org, capsys: pytest.CaptureFixture[str]
) -> None:
    org.repo("a")
    moved = "docs/pull_request_template.md"
    issues = {p: t for p, t in current().items() if p != PR_TEMPLATE}
    org.shared(files={**issues, moved: current()[PR_TEMPLATE]})

    assert main(["setup", "--org"]) == 0

    out = capsys.readouterr().out
    assert f"= {moved}\n" in out
    assert PR_TEMPLATE not in out


def test_the_command_to_run_again_keeps_the_language_and_force(
    org: Org, capsys: pytest.CaptureFixture[str]
) -> None:
    org.repo("a", labels=[])
    org.failing["o/a"] = "HTTP 403: forbidden"

    assert main(["setup", "--org", "--apply", "--lang", "fr", "--force"]) == 1

    err = capsys.readouterr().err
    assert (
        "Run again: pacenotes setup --org --apply --lang fr --force --only a\n" in err
    )


def test_the_host_named_is_the_adapter_s(
    org: Org, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    org.repo("a")
    org.shared(files={}, private=True)
    monkeypatch.setattr(github.GitHub, "name", "Forge")

    assert main(["setup", "--org"]) == 0

    out = capsys.readouterr().out
    assert "o/.github is private: Forge shares none of it" in out
    assert "Forge has no API for an organization's default labels" in out


def test_the_default_labels_page_is_on_the_organization_s_own_host(
    org: Org, capsys: pytest.CaptureFixture[str]
) -> None:
    org.repo("a")
    owner = {"login": "o", "type": "Organization", "html_url": "https://ghe.test/o"}
    org.fake.on("api", "repos/o/r", returns={"owner": owner})

    assert main(["setup", "--org"]) == 0

    page = "https://ghe.test/organizations/o/settings/repository-defaults"
    assert page in capsys.readouterr().out


@pytest.mark.parametrize(
    ("chosen", "again"),
    [
        (["--only", "a"], " --only a\n"),
        (["--except", "b"], " --except b\n"),
        ([], "\n"),
    ],
)
def test_the_templates_failing_alone_run_again_on_the_repositories_chosen(
    org: Org, capsys: pytest.CaptureFixture[str], chosen: list[str], again: str
) -> None:
    org.repo("a")
    org.repo("b")
    org.fake.on(
        "api", "-X", "POST", "repos/o/.github/git/trees", fails="HTTP 502: bad gateway"
    )

    assert main(["setup", "--org", "--apply", *chosen]) == 1

    err = capsys.readouterr().err
    assert f"Run again: pacenotes setup --org --apply{again}" in err


@pytest.mark.parametrize(
    ("told", "again"),
    [(["--repo", "o/r"], " --repo o/r --only a\n"), ([], " --only a\n")],
)
def test_the_command_to_run_again_keeps_the_repository_that_chose_the_organization(
    org: Org,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    told: list[str],
    again: str,
) -> None:
    fake_git.on("remote", "-v", returns="origin\tgit@github.com:o/r.git (fetch)\n")
    org.repo("a", labels=[])
    org.failing["o/a"] = "HTTP 403: forbidden"
    org.fake.on("repo", "view", "o/r", returns={"nameWithOwner": "o/r"})

    assert main(["setup", "--org", "--apply", *told]) == 1

    assert f"Run again: pacenotes setup --org --apply{again}" in capsys.readouterr().err
