"""`setup --org` on GitLab: pacenotes' labels once in the group, its templates in the
group's template project, else in each project, by merge requests."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from pacenotes import gitlab, hosts
from pacenotes.cli import main
from pacenotes.schema import LABELS
from pacenotes.templates import GITLAB_LAYOUT, KINDS, PR, render
from tests.conftest import FakeGlab

pytestmark = pytest.mark.inherits

OURS = [
    {"id": n, "name": x.name, "color": f"#{x.color}", "description": x.description}
    for n, x in enumerate(LABELS)
]
BRANCH = "pacenotes-templates"
NO_TREE = "404 Tree Not Found"
ARCHIVED = (
    "groups/g/projects?include_subgroups=true&with_shared=false&per_page=100"
    "&archived=true"
)


def current() -> dict[str, str]:
    issues = GITLAB_LAYOUT.issues.as_posix()
    files = {f"{issues}/{kind}.md": render(kind, "en", GITLAB_LAYOUT) for kind in KINDS}
    pr = GITLAB_LAYOUT.change_request.as_posix()
    return {**files, pr: render(PR, "en", GITLAB_LAYOUT)}


def _project(name: str) -> str:
    return f"projects/{quote(name, safe='')}"


class Group:
    """A GitLab group `g` owning the checkout's project `g/r`, its projects, its
    labels and its template project, answered through the fake `glab`."""

    def __init__(self, fake: FakeGlab) -> None:
        self.fake = fake
        self.projects: list[dict[str, Any]] = []
        self.pushing: list[dict[str, Any]] = []
        fake.on("GET", "user", returns={"id": 1})
        fake.on(
            "GET",
            _project("g/r"),
            returns={
                "namespace": {"kind": "group", "full_path": "g", "id": 7},
                "default_branch": "main",
            },
        )
        fake.on("GET", "groups/g/members/all/1", returns={"access_level": 30})
        fake.on("GET", "groups/7?with_projects=false", returns={"full_path": "g"})
        self.labels([])

    def labels(self, there: list[dict[str, Any]]) -> None:
        for ancestors in ("false", "true"):
            self.fake.on(
                "GET",
                f"groups/g/labels?per_page=100&include_ancestor_groups={ancestors}",
                returns=there,
            )
        self.fake.on("POST", "groups/g/labels", returns={})

    def project(
        self,
        name: str,
        *,
        archived: bool = False,
        fork: bool = False,
        push: bool = True,
        own_labels: list[str] | None = None,
        templates: dict[str, str] | None = None,
        opened: bool = False,
        owner: str = "g",
    ) -> None:
        full = f"{owner}/{name}"
        item: dict[str, Any] = {
            "path_with_namespace": full,
            "archived": archived,
            "web_url": f"https://gitlab.com/{full}",
        }
        if fork:
            item["forked_from_project"] = {"id": 1}
        if owner == "g":
            self.projects.append(item)
        if owner == "g" and push:
            self.pushing.append(item)
        listed = (
            "groups/g/projects?include_subgroups=true&with_shared=false&per_page=100"
        )
        self.fake.on("GET", listed, returns=self.projects)
        self.fake.on("GET", f"{listed}&min_access_level=30", returns=self.pushing)
        base = _project(full)
        self.fake.on("GET", base, returns={"default_branch": "main", "name": name})
        labels = [{"name": x} for x in own_labels or []]
        self.fake.on(
            "GET",
            f"{base}/labels?per_page=100&include_ancestor_groups=false",
            returns=labels,
        )
        self.tree(full, templates)
        merge_requests = [{"web_url": f"https://gitlab.com/{full}/-/merge_requests/1"}]
        self.fake.on(
            "GET",
            f"{base}/merge_requests?per_page=100&state=opened&source_branch={BRANCH}",
            returns=merge_requests if opened else [],
        )
        self.fake.on(
            "DELETE",
            f"{base}/repository/branches/{BRANCH}",
            fails="404 Branch Not Found",
        )
        self.fake.on("POST", f"{base}/repository/branches", returns={})
        self.fake.on("POST", f"{base}/repository/commits", returns={})
        made = {"web_url": f"https://gitlab.com/{full}/-/merge_requests/2"}
        self.fake.on("POST", f"{base}/merge_requests", returns=made)

    def tree(self, full: str, templates: dict[str, str] | None) -> None:
        base = _project(full)
        if not templates:
            self.fake.on("GET", f"{base}/repository/tree", fails=NO_TREE)
            return
        for folder in (
            GITLAB_LAYOUT.issues.as_posix(),
            ".gitlab/merge_request_templates",
        ):
            inside = [
                {"name": path.rsplit("/", 1)[1], "type": "blob"}
                for path in templates
                if path.rsplit("/", 1)[0] == folder
            ]
            for ref in ("main", BRANCH):
                asked = f"path={quote(folder, safe='')}&ref={ref}&per_page=100"
                self.fake.on("GET", f"{base}/repository/tree?{asked}", returns=inside)
        for path, text in templates.items():
            for ref in ("main", BRANCH):
                raw = f"{base}/repository/files/{quote(path, safe='')}/raw?ref={ref}"
                self.fake.on("GET", raw, returns=text)

    def template_project(
        self,
        templates: dict[str, str] | None = None,
        push: bool = True,
        *,
        path: str = "g/templates",
        given: dict[str, Any] | None = None,
    ) -> None:
        """The group's template project: the user's level on it is Developer, or
        Reporter without `push`, as membership counts it; `given` the levels its own
        `permissions` say, the same by default."""
        level = 30 if push else 20
        self.fake.on(
            "GET",
            "groups/7?with_projects=false",
            returns={"full_path": "g", "file_template_project_id": 9},
        )
        self.fake.on(
            "GET",
            "projects/9",
            returns={
                "id": 9,
                "path_with_namespace": path,
                "permissions": (
                    {"project_access": {"access_level": level}}
                    if given is None
                    else given
                ),
            },
        )
        self.fake.on("GET", "projects/9/members/all/1", returns={"access_level": level})
        owner, name = path.split("/", 1)
        self.project(name, templates=templates, push=push, owner=owner)

    def writes(self) -> list[tuple[str, str, Any]]:
        return [call for call in self.fake.calls if call[0] != "GET"]

    def posted(self, path: str) -> list[Any]:
        return [
            sent for method, p, sent in self.fake.calls if (method, p) == ("POST", path)
        ]


@pytest.fixture
def group(
    tmp_path: Path, fake_glab: FakeGlab, monkeypatch: pytest.MonkeyPatch
) -> Group:
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(hosts, "find", lambda repo: gitlab.GitLab("g/r", "gitlab.com"))
    return Group(fake_glab)


def test_the_plan_lists_what_the_group_and_each_project_lack_and_changes_nothing(
    group: Group, capsys: pytest.CaptureFixture[str]
) -> None:
    group.project("a")
    group.project("sub/b")

    assert main(["setup", "--org"]) == 0

    out = capsys.readouterr().out
    assert out.startswith("Group g\n")
    assert "in each repository: the group shares none" in out
    for path in current():
        assert f"+ {path}\n" in out
    labels = out.split("\nLabels, in g, for all its repositories\n")[1]
    assert f"+ {LABELS[0].name}: {LABELS[0].description}\n" in labels
    assert "Repositories to come" not in out
    assert group.writes() == []


def test_apply_creates_the_labels_once_in_the_group_and_none_in_its_projects(
    group: Group,
) -> None:
    group.project("a")
    group.project("sub/b")

    assert main(["setup", "--org", "--apply"]) == 0

    assert [x["name"] for x in group.posted("groups/g/labels")] == [
        x.name for x in LABELS
    ]
    assert not [
        p
        for _, p, _ in group.writes()
        if p.endswith("/labels") and p.startswith("projects/")
    ]


def test_a_project_keeps_its_own_label_and_is_told_where_to_promote_it(
    group: Group, capsys: pytest.CaptureFixture[str]
) -> None:
    group.project("a", own_labels=[LABELS[0].name, "wontfix"])

    assert main(["setup", "--org"]) == 0

    assert (
        f"~ a keeps its own {LABELS[0].name}: promote them to the group's on "
        f"https://gitlab.com/g/a/-/labels, their issues keep them\n"
    ) in capsys.readouterr().out


def test_the_templates_go_to_the_template_project_by_a_merge_request(
    group: Group, capsys: pytest.CaptureFixture[str]
) -> None:
    group.template_project()
    group.project("a")

    assert main(["setup", "--org", "--apply"]) == 0

    out = capsys.readouterr().out
    assert "Templates, in English (en), in g/templates\n" in out
    assert (
        "Templates proposed: https://gitlab.com/g/templates/-/merge_requests/2"
    ) in out
    [commit] = group.posted(f"{_project('g/templates')}/repository/commits")
    assert commit["branch"] == BRANCH
    assert {a["file_path"] for a in commit["actions"]} == set(current())
    assert group.posted(f"{_project('g/a')}/merge_requests") == []


def test_without_a_template_project_each_project_gets_a_merge_request(
    group: Group,
) -> None:
    group.project("a")
    group.project("sub/b")

    assert main(["setup", "--org", "--apply"]) == 0

    for full in ("g/a", "g/sub/b"):
        [made] = group.posted(f"{_project(full)}/merge_requests")
        assert made["source_branch"] == BRANCH
        assert made["target_branch"] == "main"
        assert "merge requests" in made["description"]


def test_a_merge_request_still_open_is_updated_not_opened_again(
    group: Group, capsys: pytest.CaptureFixture[str]
) -> None:
    group.project("a", opened=True)

    assert main(["setup", "--org", "--apply"]) == 0

    base = _project("g/a")
    assert group.posted(f"{base}/merge_requests") == []
    assert group.posted(f"{base}/repository/branches") == []
    assert len(group.posted(f"{base}/repository/commits")) == 1
    assert "https://gitlab.com/g/a/-/merge_requests/1" in capsys.readouterr().out


def test_a_project_of_a_user_is_said_and_nothing_changes(
    group: Group, capsys: pytest.CaptureFixture[str]
) -> None:
    group.fake.on(
        "GET",
        _project("g/r"),
        returns={"namespace": {"kind": "user", "full_path": "g", "id": 7}},
    )

    assert main(["setup", "--org", "--apply"]) == 1

    assert "belongs to a person, not an organization" in capsys.readouterr().err
    assert group.writes() == []


@pytest.mark.parametrize(
    ("given", "missing"),
    [
        (
            lambda g: g.fake.on(
                "GET", "groups/g/members/all/1", returns={"access_level": 10}
            ),
            "g: managing its labels",
        ),
        (
            lambda g: g.project("a", push=False),
            "g/a: pushing to it, to propose its templates",
        ),
        (
            lambda g: g.template_project(push=False),
            "g/templates: pushing to it, to propose the templates there",
        ),
    ],
)
def test_a_right_missing_on_the_group_or_where_the_templates_go_is_named_first(
    group: Group, capsys: pytest.CaptureFixture[str], given: Any, missing: str
) -> None:
    group.project("c")
    given(group)

    assert main(["setup", "--org"]) == 0
    assert f"  ! {missing}\n" in capsys.readouterr().out

    assert main(["setup", "--org", "--apply"]) == 1
    assert "rights missing, listed above: nothing changed" in capsys.readouterr().err
    assert group.writes() == []


def test_run_again_changes_nothing_once_all_is_there(
    group: Group, capsys: pytest.CaptureFixture[str]
) -> None:
    group.labels(OURS)
    group.template_project(templates=current())
    group.project("a")

    assert main(["setup", "--org", "--apply"]) == 0

    out = capsys.readouterr().out
    assert f"= {len(LABELS)} of pacenotes' {len(LABELS)} labels already there" in out
    assert group.writes() == []


def test_subgroups_are_taken_archived_and_forks_left_out_and_named_by_path(
    group: Group, capsys: pytest.CaptureFixture[str]
) -> None:
    group.project("a")
    group.project("sub/b")
    group.project("old", archived=True)
    group.project("copy", fork=True)

    assert main(["setup", "--org", "--apply", "--only", "sub/b"]) == 0

    assert "Left out, archived or forks: old, copy\n" in capsys.readouterr().out
    assert len(group.posted(f"{_project('g/sub/b')}/merge_requests")) == 1
    assert group.posted(f"{_project('g/a')}/merge_requests") == []


def test_the_template_project_of_the_closest_ancestor_takes_the_templates(
    group: Group, capsys: pytest.CaptureFixture[str]
) -> None:
    group.template_project()
    group.fake.on(
        "GET",
        "groups/7?with_projects=false",
        returns={"full_path": "g", "parent_id": 3},
    )
    group.fake.on(
        "GET",
        "groups/3?with_projects=false",
        returns={"full_path": "top", "file_template_project_id": 9},
    )
    group.project("a")

    assert main(["setup", "--org", "--apply"]) == 0

    assert "Templates, in English (en), in g/templates\n" in capsys.readouterr().out
    assert len(group.posted(f"{_project('g/templates')}/repository/commits")) == 1
    assert group.posted(f"{_project('g/a')}/merge_requests") == []


def test_run_again_leaves_out_the_template_project_when_proposing_there_fails(
    group: Group, capsys: pytest.CaptureFixture[str]
) -> None:
    group.template_project()
    group.project("a")
    group.fake.on(
        "POST", f"{_project('g/templates')}/repository/commits", fails="502 Bad Gateway"
    )

    assert main(["setup", "--org", "--apply", "--except", "a"]) == 1

    err = capsys.readouterr().err
    assert "  g/templates: 502 Bad Gateway" in err
    assert err.endswith("Run again: pacenotes setup --org --apply --except a\n")


def test_a_project_only_shared_with_the_group_is_not_taken(
    group: Group, capsys: pytest.CaptureFixture[str]
) -> None:
    group.project("a")
    shared = {"path_with_namespace": "other/x", "web_url": "https://gitlab.com/other/x"}
    group.fake.on(
        "GET",
        "groups/g/projects?include_subgroups=true&per_page=100",
        returns=[*group.projects, shared],
    )

    assert main(["setup", "--org"]) == 0

    out = capsys.readouterr().out
    assert "\na\n" in out
    assert "other/x" not in out


def test_the_group_s_labels_are_not_taken_for_a_project_s_own(
    group: Group, capsys: pytest.CaptureFixture[str]
) -> None:
    group.labels(OURS)
    group.project("a")
    given = [{"name": x.name, "is_project_label": False} for x in LABELS]
    group.fake.on(
        "GET",
        f"{_project('g/a')}/labels?per_page=100&include_ancestor_groups=false",
        returns=[*given, {"name": LABELS[1].name, "is_project_label": True}],
    )

    assert main(["setup", "--org"]) == 0

    assert f"~ a keeps its own {LABELS[1].name}: promote" in capsys.readouterr().out


def test_a_template_project_out_of_reach_gets_nothing_and_the_labels_still_apply(
    group: Group, capsys: pytest.CaptureFixture[str]
) -> None:
    group.fake.on(
        "GET",
        "groups/7?with_projects=false",
        returns={"full_path": "g", "file_template_project_id": 9},
    )
    group.fake.on("GET", "projects/9", fails="404 Project Not Found")
    group.project("a")

    assert main(["setup", "--org", "--apply"]) == 0

    out = capsys.readouterr().out
    assert "the template project of g is out of your reach" in out
    assert "Rights missing" not in out
    assert len(group.posted("groups/g/labels")) == len(LABELS)
    assert not [p for _, p, _ in group.writes() if "/repository/" in p]


def test_an_old_group_label_is_merged_into_its_new_name_on_the_group_s_issues(
    group: Group,
) -> None:
    high = next(x for x in OURS if x["name"] == "priority:high")
    group.labels([*OURS, {**high, "id": 99, "name": "P1"}])
    group.template_project(templates=current())
    group.fake.on(
        "GET",
        "groups/g/issues?per_page=100&labels=P1&scope=all&non_archived=false",
        returns=[
            {"id": 501, "project_id": 4, "iid": 2, "labels": ["P1"]},
            {"id": 502, "project_id": 5, "iid": 7, "labels": ["P1", "priority:low"]},
        ],
    )
    group.fake.on(
        "GET",
        "groups/g/merge_requests?per_page=100&labels=P1&scope=all&non_archived=false",
        returns=[{"id": 601, "project_id": 4, "iid": 3, "labels": ["P1"]}],
    )
    group.fake.on("GET", ARCHIVED, returns=[])
    for path in ("projects/4/issues/2", "projects/4/merge_requests/3"):
        group.fake.on("PUT", path, returns={})
    group.fake.on("DELETE", "groups/g/labels/P1", returns={})

    assert main(["setup", "--org", "--apply"]) == 0

    assert [(m, p, sent) for m, p, sent in group.writes()] == [
        ("PUT", "projects/4/issues/2", {"add_labels": "priority:high"}),
        ("PUT", "projects/4/merge_requests/3", {"add_labels": "priority:high"}),
        ("DELETE", "groups/g/labels/P1", {}),
    ]


def test_a_project_whose_templates_cannot_be_read_fails_and_is_run_again(
    group: Group, capsys: pytest.CaptureFixture[str]
) -> None:
    group.project("a")
    group.project("b")
    group.fake.on(
        "GET", f"{_project('g/a')}/repository/tree", fails="500 Internal Server Error"
    )

    assert main(["setup", "--org", "--apply"]) == 1

    err = capsys.readouterr().err
    assert "  g/a: its templates cannot be read: 500 Internal Server Error" in err
    assert err.endswith("Run again: pacenotes setup --org --apply --only a\n")
    assert len(group.posted(f"{_project('g/b')}/merge_requests")) == 1


def test_a_template_project_pushed_to_through_a_shared_group_asks_no_right(
    group: Group, capsys: pytest.CaptureFixture[str]
) -> None:
    group.template_project(given={})
    group.pushing.clear()
    group.project("a")

    assert main(["setup", "--org", "--apply"]) == 0

    assert "Rights missing" not in capsys.readouterr().out
    assert len(group.posted(f"{_project('g/templates')}/merge_requests")) == 1


def test_an_ancestor_s_template_project_pushed_to_through_a_share_asks_no_right(
    group: Group, capsys: pytest.CaptureFixture[str]
) -> None:
    group.template_project(path="top/templates", given={})
    group.fake.on(
        "GET",
        "groups/7?with_projects=false",
        returns={"full_path": "g", "parent_id": 3},
    )
    group.fake.on(
        "GET",
        "groups/3?with_projects=false",
        returns={"full_path": "top", "file_template_project_id": 9},
    )
    group.project("a")

    assert main(["setup", "--org", "--apply"]) == 0

    assert "Rights missing" not in capsys.readouterr().out
    assert len(group.posted(f"{_project('top/templates')}/merge_requests")) == 1


def test_a_template_project_the_user_is_no_member_of_is_a_right_missing(
    group: Group, capsys: pytest.CaptureFixture[str]
) -> None:
    group.template_project(given={})
    group.fake.on("GET", "projects/9/members/all/1", fails="404 Not found")
    group.project("a")

    assert main(["setup", "--org", "--apply"]) == 1

    assert (
        "  ! g/templates: pushing to it, to propose the templates there"
        in capsys.readouterr().out
    )
    assert group.writes() == []


def test_a_project_with_only_a_foreign_template_gets_its_first_templates_added(
    group: Group,
) -> None:
    release = ".gitlab/merge_request_templates/Release.md"
    group.project("a", templates={release: "## Release\n"})

    assert main(["setup", "--org", "--apply"]) == 0

    [made] = group.posted(f"{_project('g/a')}/merge_requests")
    assert made["title"] == "Add pacenotes' templates"


def test_a_project_s_own_lowercase_default_template_is_named_as_hiding_the_group_s(
    group: Group, capsys: pytest.CaptureFixture[str]
) -> None:
    group.template_project(templates=current())
    group.project("a")
    folder = quote(".gitlab/merge_request_templates", safe="")
    group.fake.on(
        "GET",
        f"{_project('g/a')}/repository/tree?path={folder}&per_page=100",
        returns=[{"name": "default.md", "type": "blob"}],
    )

    assert main(["setup", "--org"]) == 0

    assert (
        "Their own templates hide the group's in: a (merge request template)"
    ) in capsys.readouterr().out


def test_an_old_group_label_on_an_archived_project_s_issue_is_not_merged(
    group: Group, capsys: pytest.CaptureFixture[str]
) -> None:
    high = next(x for x in OURS if x["name"] == "priority:high")
    group.labels([*OURS, {**high, "id": 99, "name": "P1"}])
    group.template_project(templates=current())
    group.fake.on("GET", ARCHIVED, returns=[{"id": 5}])
    group.fake.on(
        "GET",
        "groups/g/issues?per_page=100&labels=P1&scope=all&non_archived=false",
        returns=[
            {"id": 501, "project_id": 4, "iid": 2, "labels": ["P1"]},
            {"id": 502, "project_id": 5, "iid": 7, "labels": ["P1"]},
        ],
    )
    group.fake.on(
        "GET",
        "groups/g/merge_requests?per_page=100&labels=P1&scope=all&non_archived=false",
        returns=[],
    )
    for archived_left_out in ("issues", "merge_requests"):
        group.fake.on(
            "GET",
            f"groups/g/{archived_left_out}?per_page=100&labels=P1&scope=all",
            returns=[{"id": 501, "project_id": 4, "iid": 2, "labels": ["P1"]}],
        )
    group.fake.on("PUT", "projects/4/issues/2", returns={})
    group.fake.on("DELETE", "groups/g/labels/P1", returns={})

    assert main(["setup", "--org", "--apply"]) == 1

    assert "P1 is on 1 issue(s) or merge request(s) of archived projects" in (
        capsys.readouterr().err
    )
    assert group.writes() == []


def test_a_project_s_labels_keep_its_group_s_and_its_own_labels_leave_them_out(
    fake_glab: FakeGlab,
) -> None:
    fake_glab.on(
        "GET",
        f"{_project('g/a')}/labels?per_page=100&include_ancestor_groups=false",
        returns=[
            {"name": "P1", "is_project_label": False},
            {"name": "mine", "is_project_label": True},
        ],
    )
    project = gitlab.GitLab("g/a", "gitlab.com")

    assert [x.name for x in project.labels()] == ["P1", "mine"]
    assert [x.name for x in project.own_labels()] == ["mine"]


def test_an_archived_template_project_is_a_right_missing(
    group: Group, capsys: pytest.CaptureFixture[str]
) -> None:
    group.template_project()
    group.fake.on(
        "GET",
        "projects/9",
        returns={
            "id": 9,
            "path_with_namespace": "g/templates",
            "archived": True,
            "permissions": {"project_access": {"access_level": 40}},
        },
    )
    group.project("a")

    assert main(["setup", "--org", "--apply"]) == 1

    assert (
        "  ! g/templates: pushing to it, to propose the templates there"
        in capsys.readouterr().out
    )
    assert group.writes() == []


def test_a_developer_by_permissions_needs_no_membership_lookup(group: Group) -> None:
    group.template_project()
    group.fake.on("GET", "projects/9/members/all/1", fails="500 Internal Server Error")
    group.project("a")

    assert main(["setup", "--org", "--apply"]) == 0

    assert len(group.posted(f"{_project('g/templates')}/merge_requests")) == 1
