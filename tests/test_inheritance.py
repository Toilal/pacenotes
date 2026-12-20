"""What a repository inherits of its owner, an organization, a person or a group: its
templates, read before pacenotes' own, and on GitLab its labels."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import quote

import pytest

from pacenotes import description, github, gitlab, hosts, status_block
from pacenotes.cli import main
from pacenotes.commands import labels, merge
from pacenotes.description import with_closes
from pacenotes.host import (
    ChangeRequest,
    HostError,
    Inheritance,
    InheritedTemplate,
    Settings,
)
from pacenotes.schema import LABELS, Label
from pacenotes.templates import (
    GITHUB_LAYOUT,
    GITLAB_LAYOUT,
    KINDS,
    PR,
    Inherits,
    body_for,
    render,
    sections_of,
)
from tests.conftest import FakeGh, FakeGit, FakeGlab, gitignore_as_committed, issue

pytestmark = pytest.mark.inherits

ISSUES = Path(".github") / "ISSUE_TEMPLATE"
FEATURE = f"{ISSUES.as_posix()}/feature.md"
PR_TEMPLATE = ".github/pull_request_template.md"
CREATED = "https://github.com/o/r/issues/12\n"


def owner_gives(
    fake_gh: FakeGh, files: dict[str, str], owner: str = "o", private: bool = False
) -> None:
    """The owner's `.github` repository, holding these files."""
    source = f"repos/{owner}/.github"
    fake_gh.on("api", source, returns={"default_branch": "main", "private": private})
    tree = [{"path": path, "type": "blob"} for path in [*files, "README.md"]]
    tree.append({"path": ".github", "type": "tree"})
    fake_gh.on("api", f"{source}/git/trees/main?recursive=1", returns={"tree": tree})
    for path, text in files.items():
        contents = f"{source}/contents/{quote(path)}?ref=main"
        fake_gh.on("api", "-H", github.RAW, contents, returns=text)


def current(lang: str = "en") -> dict[str, str]:
    """pacenotes' templates in that language, as this version writes them."""
    files = {
        f"{ISSUES.as_posix()}/{kind}.md": render(kind, lang, GITHUB_LAYOUT)
        for kind in KINDS
    }
    return {**files, PR_TEMPLATE: render(PR, lang, GITHUB_LAYOUT)}


@pytest.fixture
def checkout(tmp_path: Path, fake_gh: FakeGh, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A checkout of o/r, with pacenotes' labels and no open issue."""
    (tmp_path / ".git").mkdir()
    gitignore_as_committed(monkeypatch)
    fake_gh.on("repo", "view", returns={"nameWithOwner": "o/r"})
    ours = [
        {"name": x.name, "color": x.color, "description": x.description} for x in LABELS
    ]
    fake_gh.on("label", "list", returns=ours)
    fake_gh.on("issue", "list", returns=[])
    fake_gh.on("issue", "create", returns=CREATED)
    return tmp_path


def _reads_the_owner(fake_gh: FakeGh) -> bool:
    return any(".github" in " ".join(call) for call in fake_gh.calls)


def test_new_uses_the_organizations_template_when_the_repository_has_none(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    owner_gives(fake_gh, current("fr"))
    fake_gh.on("issue", "create", returns=CREATED)

    assert main(["new", "feature", "--title", "Trips", "--repo", "o/r"]) == 0

    body = fake_gh.body_files[-1]
    assert "<!-- pacenotes:lang fr -->" in body
    assert "### 🗣️ En bref" in body
    assert capsys.readouterr().err == ""


def test_new_uses_the_repositorys_own_template_not_the_organizations(
    checkout: Path, fake_gh: FakeGh
) -> None:
    owner_gives(fake_gh, current("fr"))
    own = checkout / ISSUES / "feature.md"
    own.parent.mkdir(parents=True)
    own.write_text(render("feature", "de"), encoding="utf-8")

    assert main(["new", "feature", "--title", "Trips"]) == 0

    assert "<!-- pacenotes:lang de -->" in fake_gh.body_files[-1]
    assert not _reads_the_owner(fake_gh)


def test_any_template_of_its_own_hides_the_organizations_on_github(
    checkout: Path, fake_gh: FakeGh
) -> None:
    theirs = current()
    theirs[FEATURE] = theirs[FEATURE].replace("### 🗣️ In short\n", "### 🗣️ Theirs\n")
    owner_gives(fake_gh, theirs)
    question = checkout / ISSUES / "question.md"
    question.parent.mkdir(parents=True)
    question.write_text("ask\n", encoding="utf-8")

    assert main(["new", "feature", "--title", "Trips"]) == 0

    assert fake_gh.body_files[-1].startswith("<!-- pacenotes:template feature -->")
    assert "Theirs" not in fake_gh.body_files[-1]


@pytest.mark.parametrize(
    ("answer", "why"),
    [
        ({"fails": "gh: Not Found (HTTP 404)"}, "o/.github is missing, or private"),
        ({"returns": {"private": True}}, "o/.github is private"),
        ({"fails": "error connecting to api.github.com"}, "error connecting"),
    ],
)
def test_what_cannot_be_inherited_leaves_pacenotes_own_and_says_why(
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    answer: dict[str, object],
    why: str,
) -> None:
    fake_gh.on("api", "repos/o/.github", **answer)  # type: ignore[arg-type]
    fake_gh.on("issue", "create", returns=CREATED)

    assert main(["new", "feature", "--title", "Trips", "--repo", "o/r"]) == 0

    assert fake_gh.body_files[-1].startswith(
        "<!-- pacenotes:template feature -->\n<!-- pacenotes:lang en -->"
    )
    [line] = capsys.readouterr().err.splitlines()
    assert line.startswith(
        "pacenotes' own templates are used, what the repository inherits cannot be "
        "read: "
    )
    assert why in line


def test_a_persons_github_repository_is_inherited_as_an_organizations(
    fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    owner_gives(fake_gh, current("fr"), owner="someone")
    fake_gh.on("issue", "create", returns="https://github.com/someone/r/issues/1\n")

    assert main(["new", "feature", "--title", "Trips", "--repo", "someone/r"]) == 0
    fake_gh.on("repo", "view", returns={"nameWithOwner": "someone/r"})
    assert main(["template", "feature"]) == 0

    assert "<!-- pacenotes:lang fr -->" in fake_gh.body_files[-1]
    assert f"template: {FEATURE} (from someone/.github)" in capsys.readouterr().err


def test_the_owners_github_repository_inherits_nothing_of_itself(
    fake_gh: FakeGh,
) -> None:
    assert github.GitHub("o/.github").inherited() == Inheritance()
    assert fake_gh.calls == []


def test_the_sections_of_an_issue_are_those_of_the_template_inherited(
    tmp_path: Path,
) -> None:
    text = render("tech", "en", GITHUB_LAYOUT).replace(
        "<!-- pacenotes:section files -->", "<!-- pacenotes:section notes -->"
    )
    inherits = Inherits(
        lambda: Inheritance("o/.github", (InheritedTemplate(FEATURE, text),))
    )

    found = sections_of(
        "", ["type:tech"], tmp_path, layout=GITHUB_LAYOUT, inherits=inherits
    )

    assert "notes" in found
    assert "files" not in found


def test_the_pull_request_template_inherited_comes_before_pacenotes_own(
    tmp_path: Path,
) -> None:
    text = render(PR, "fr", GITHUB_LAYOUT)
    inherits = Inherits(
        lambda: Inheritance(
            "o/.github",
            (InheritedTemplate("docs/pull_request_template.md", text, True),),
        )
    )

    body, _, source = body_for(
        PR, None, tmp_path, layout=GITHUB_LAYOUT, inherits=inherits
    )

    assert body == text
    assert source == "docs/pull_request_template.md (from o/.github)"


def test_what_is_inherited_is_read_once(tmp_path: Path) -> None:
    reads: list[int] = []

    def read() -> Inheritance:
        reads.append(1)
        raise HostError("down")

    inherits = Inherits(read)
    for kind in KINDS:
        body_for(kind, None, tmp_path, layout=GITHUB_LAYOUT, inherits=inherits)

    assert reads == [1]


def test_setup_writes_none_of_the_templates_its_organization_has(
    checkout: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    owner_gives(fake_gh, current())

    assert main(["setup", "--apply", "--no-commit"]) == 0

    assert not (checkout / ".github").exists()
    out = capsys.readouterr().out
    for path in current():
        assert f"= {path} (from o/.github)\n" in out
    assert "not the current version" not in out
    assert "Wrote" not in out.split("\nLabels")[0].replace("Wrote where", "")
    assert status_block.asked_in(str(checkout))


def test_setup_keeps_the_organizations_templates_of_an_older_version(
    checkout: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    older = current()
    older[FEATURE] = older[FEATURE].replace("<!-- pacenotes:section screens -->\n", "")
    owner_gives(fake_gh, older)

    assert main(["setup", "--apply", "--no-commit"]) == 0

    assert not (checkout / ".github").exists()
    out = capsys.readouterr().out
    assert f"= {FEATURE} (from o/.github)\n" in out
    assert (
        "The templates from o/.github are not the current version of pacenotes': a "
        "copy here would hide them from then on, none is written; "
        "`pacenotes setup --org` updates them." in out
    )


def test_setup_in_another_language_writes_the_repositorys_own_hiding_them(
    checkout: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    owner_gives(fake_gh, current("en"))

    assert main(["setup", "--apply", "--no-commit", "--lang", "fr"]) == 0

    written = checkout / ISSUES / "feature.md"
    assert written.read_text(encoding="utf-8") == render("feature", "fr")
    out = capsys.readouterr().out
    assert f"+ {FEATURE} (hides o/.github's)\n" in out
    assert "Templates, in Français (fr)" in out


def test_setup_without_a_language_takes_the_organizations(
    checkout: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    owner_gives(fake_gh, current("fr"))

    assert main(["setup"]) == 0

    out = capsys.readouterr().out
    assert "Templates, in Français (fr)" in out
    assert f"= {FEATURE} (from o/.github)\n" in out


def test_setup_with_templates_of_its_own_reads_nothing_inherited(
    checkout: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_git.on("status")
    owner_gives(fake_gh, current("fr"))
    own = checkout / ISSUES / "bug.md"
    own.parent.mkdir(parents=True)
    own.write_text(render("bug", "en"), encoding="utf-8")
    pull = checkout / PR_TEMPLATE
    pull.write_text(render(PR, "en"), encoding="utf-8")

    assert main(["setup"]) == 0

    assert "+ .github/ISSUE_TEMPLATE/feature.md\n" in capsys.readouterr().out
    assert not _reads_the_owner(fake_gh)


GROUP = 5
TEMPLATES_PROJECT = 9
BASE = "projects/o%2Fr"


def _group_gives(
    fake_glab: FakeGlab,
    issues: dict[str, str],
    own: list[str] | None = None,
    merge_requests: dict[str, str] | None = None,
) -> None:
    fake_glab.on(
        "GET",
        BASE,
        returns={
            "web_url": "https://gitlab.com/o/r",
            "namespace": {"id": GROUP, "kind": "group", "full_path": "o"},
        },
    )
    fake_glab.on(
        "GET",
        f"groups/{GROUP}",
        returns={"file_template_project_id": TEMPLATES_PROJECT, "full_path": "o"},
    )
    fake_glab.on(
        "GET",
        f"projects/{TEMPLATES_PROJECT}",
        returns={"path_with_namespace": "o/templates"},
    )
    listed = [{"key": key, "name": key} for key in [*issues, *(own or [])]]
    fake_glab.on("GET", f"{BASE}/templates/issues", returns=listed)
    changes = merge_requests or {}
    fake_glab.on(
        "GET", f"{BASE}/templates/merge_requests", returns=[{"key": k} for k in changes]
    )
    for kind, given in (("issues", issues), ("merge_requests", changes)):
        for key, text in given.items():
            fake_glab.on(
                "GET",
                f"{BASE}/templates/{kind}/{key}",
                returns={"name": key, "content": text},
            )
    tree = [{"name": f"{key}.md", "type": "blob"} for key in own or []]
    fake_glab.on("GET", f"{BASE}/repository/tree", returns=tree)


def test_a_gitlab_project_inherits_its_groups_templates_not_its_own(
    fake_glab: FakeGlab,
) -> None:
    feature = render("feature", "fr", GITLAB_LAYOUT)
    _group_gives(fake_glab, {"feature": feature}, own=["bug"])

    found = gitlab.GitLab("o/r", "gitlab.com").inherited()

    assert found == Inheritance(
        "o/templates",
        (InheritedTemplate(".gitlab/issue_templates/feature.md", feature),),
    )
    assert ("GET", f"{BASE}/templates/issues/bug", None) not in fake_glab.calls


def test_a_gitlab_project_of_a_person_inherits_nothing(fake_glab: FakeGlab) -> None:
    fake_glab.on("GET", BASE, returns={"namespace": {"id": 1, "kind": "user"}})

    assert gitlab.GitLab("o/r", "gitlab.com").inherited() == Inheritance()


def test_a_group_without_a_template_project_gives_none(fake_glab: FakeGlab) -> None:
    _group_gives(fake_glab, {})
    fake_glab.on("GET", f"groups/{GROUP}", returns={"parent_id": 3})
    fake_glab.on("GET", "groups/3", returns={})

    assert gitlab.GitLab("o/r", "gitlab.com").inherited() == Inheritance()


def test_what_a_gitlab_group_gives_that_cannot_be_read_says_why(
    fake_glab: FakeGlab,
) -> None:
    _group_gives(fake_glab, {})
    fake_glab.on("GET", f"groups/{GROUP}", fails="403 Forbidden")

    with pytest.raises(HostError, match="cannot be read: 403 Forbidden"):
        gitlab.GitLab("o/r", "gitlab.com").inherited()


def test_setup_on_gitlab_writes_none_of_its_groups_templates(
    fake_glab: FakeGlab,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / ".git").mkdir()
    gitignore_as_committed(monkeypatch)
    monkeypatch.setattr(hosts, "find", lambda repo: gitlab.GitLab("o/r", "gitlab.com"))
    _group_gives(fake_glab, {"feature": render("feature", "en", GITLAB_LAYOUT)})
    ours = [
        {"name": x.name, "color": f"#{x.color}", "description": x.description}
        for x in LABELS
    ]
    fake_glab.on("GET", f"{BASE}/labels", returns=ours)
    fake_glab.on("GET", f"{BASE}/issues", returns=[])

    assert main(["setup"]) == 0

    out = capsys.readouterr().out
    assert "= .gitlab/issue_templates/feature.md (from o/templates)\n" in out
    assert "+ .gitlab/issue_templates/bug.md\n" in out


def test_a_label_under_an_old_name_goes_into_the_one_inherited() -> None:
    high = next(x for x in LABELS if x.name == "priority:high")
    old = Label("P1", high.color, high.description)

    found = labels.plan([old], [high])

    assert [(old, x.name) for old, x in found.merge] == [("P1", "priority:high")]
    assert "priority:high" in [x.name for x in found.inherited]
    assert found.rename == []
    assert "priority:high" not in [x.name for x in found.create + found.update]


def test_a_label_in_another_case_goes_into_the_one_inherited() -> None:
    high = next(x for x in LABELS if x.name == "priority:high")
    variant = Label("Priority:High", "ffffff", "Urgent")

    found = labels.plan([variant], [high])

    assert [(old, x.name) for old, x in found.merge] == [
        ("Priority:High", "priority:high")
    ]
    assert "priority:high" in [x.name for x in found.inherited]
    assert found.rename == []


def test_a_label_held_under_the_name_of_the_one_inherited_is_still_updated() -> None:
    high = next(x for x in LABELS if x.name == "priority:high")
    own = Label(high.name, "ffffff", high.description)

    found = labels.plan([own], [high])

    assert "priority:high" in [x.name for x in found.update]
    assert found.rename == found.merge == []
    assert "priority:high" not in [x.name for x in found.inherited]


def test_setup_writes_them_all_when_github_would_hide_those_inherited(
    checkout: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    partial = current()
    del partial[f"{ISSUES.as_posix()}/tech.md"]
    owner_gives(fake_gh, partial)

    assert main(["setup", "--apply", "--no-commit"]) == 0

    assert sorted(p.name for p in (checkout / ISSUES).iterdir()) == [
        "bug.md",
        "feature.md",
        "tech.md",
    ]
    out = capsys.readouterr().out
    assert f"+ {FEATURE} (hides o/.github's)\n" in out
    assert f"+ {ISSUES.as_posix()}/tech.md\n" in out
    assert f"= {PR_TEMPLATE} (from o/.github)\n" in out


class Merging:
    """A host that merges, writing the description in the commit."""

    layout = GITHUB_LAYOUT

    def __init__(self, inheritance: Inheritance) -> None:
        self.inheritance = inheritance
        self.message: str | None = None

    def inherited(self) -> Inheritance:
        return self.inheritance

    def merge_message(self, number: int, method: str) -> str:
        return ""

    def merge(
        self,
        number: int,
        method: str,
        message: str | None = None,
        *,
        from_description: bool = False,
        expected_closes: tuple[int, ...] | None = None,
        expected_head: str = "",
    ) -> None:
        self.message = message


@pytest.mark.parametrize("where", ["inherited", "own", "none"])
def test_the_merge_commit_leaves_out_what_the_template_in_use_shows(
    tmp_path: Path, where: str
) -> None:
    template = render(PR, "en", GITHUB_LAYOUT).replace(
        "\n### ⚠️ To know\n", "\n### ⚠️ To know\n\nNothing to report.\n"
    )
    inheritance = Inheritance()
    if where == "inherited":
        inheritance = Inheritance(
            "o/.github", (InheritedTemplate(PR_TEMPLATE, template, True),)
        )
    elif where == "own":
        (tmp_path / ".git").mkdir()
        (tmp_path / PR_TEMPLATE).parent.mkdir()
        (tmp_path / PR_TEMPLATE).write_text(template, encoding="utf-8")
    else:
        template = render(PR, "en", GITHUB_LAYOUT)
    body = with_closes(
        description.fill(template, {"brief": "Trips."}, template, False), 7
    )
    host = Merging(inheritance)
    settings = Settings("develop", frozenset({"squash"}), frozenset({"squash"}))

    request = ChangeRequest(9, "", body=body)
    merge._merge(host, request, "squash", settings)  # type: ignore[arg-type]

    assert host.message == "### 🗣️ In short\n\nTrips.\n\nCloses #7\n"


def test_a_kind_not_inherited_is_in_the_language_of_those_inherited(
    fake_gh: FakeGh,
) -> None:
    french = current("fr")
    del french[f"{ISSUES.as_posix()}/tech.md"]
    owner_gives(fake_gh, french)
    fake_gh.on("issue", "create", returns=CREATED)

    assert main(["new", "tech", "--title", "Trips", "--repo", "o/r"]) == 0

    assert fake_gh.body_files[-1].startswith(
        "<!-- pacenotes:template tech -->\n<!-- pacenotes:lang fr -->"
    )


def test_setup_in_another_language_than_english_writes_over_untold_ones(
    checkout: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    untold = {
        path: re.sub(r"^### .*$", "### Ours", text, flags=re.M).replace(
            "<!-- pacenotes:lang en -->\n", ""
        )
        for path, text in current().items()
    }
    owner_gives(fake_gh, untold)

    assert main(["setup", "--lang", "fr"]) == 0

    assert f"+ {FEATURE} (hides o/.github's)\n" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("names", "kept"),
    [(["Default"], True), (["pacenotes"], False), (["A-pacenotes", "Default"], True)],
)
def test_setup_on_gitlab_keeps_a_merge_request_template_gitlab_fills_with(
    fake_glab: FakeGlab,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    names: list[str],
    kept: bool,
) -> None:
    (tmp_path / ".git").mkdir()
    gitignore_as_committed(monkeypatch)
    monkeypatch.setattr(hosts, "find", lambda repo: gitlab.GitLab("o/r", "gitlab.com"))
    ours = render(PR, "en", GITLAB_LAYOUT)
    _group_gives(fake_glab, {}, merge_requests=dict.fromkeys(names, ours))
    fake_glab.on("GET", f"{BASE}/labels", returns=[])
    fake_glab.on("GET", f"{BASE}/issues", returns=[])

    assert main(["setup"]) == 0

    out = capsys.readouterr().out
    folder = ".gitlab/merge_request_templates"
    assert (f"= {folder}/Default.md (from o/templates)\n" in out) == kept
    assert (f"+ {folder}/Default.md\n" in out) != kept


OURS = "ours"


@pytest.mark.parametrize(
    ("files", "kept"),
    [
        (
            {".github/pull_request_template.md": OURS},
            ".github/pull_request_template.md",
        ),
        ({"PULL_REQUEST_TEMPLATE.md": OURS}, "PULL_REQUEST_TEMPLATE.md"),
        ({"docs/pull_request_template.md": OURS}, "docs/pull_request_template.md"),
        ({"docs/PULL_REQUEST_TEMPLATE/pacenotes.md": OURS}, None),
        ({".github/PULL_REQUEST_TEMPLATE/pull_request_template.md": OURS}, None),
        (
            {
                ".github/PULL_REQUEST_TEMPLATE/pacenotes.md": OURS,
                ".github/pull_request_template.md": OURS,
            },
            ".github/pull_request_template.md",
        ),
        (
            {
                ".github/pull_request_template.md": "Theirs.\n",
                "docs/pull_request_template.md": OURS,
            },
            None,
        ),
    ],
)
def test_setup_keeps_a_pull_request_template_github_fills_with(
    checkout: Path,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    files: dict[str, str],
    kept: str | None,
) -> None:
    ours = render(PR, "en", GITHUB_LAYOUT)
    issues = {name: text for name, text in current().items() if name != PR_TEMPLATE}
    given = {path: ours if text == OURS else text for path, text in files.items()}
    owner_gives(fake_gh, {**issues, **given})

    assert main(["setup"]) == 0

    out = capsys.readouterr().out
    if kept:
        assert f"= {kept} (from o/.github)\n" in out
    assert (f"+ {PR_TEMPLATE}\n" in out) == (kept is None)


def test_setup_previews_the_issues_on_the_templates_it_would_write(
    checkout: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    owner_gives(fake_gh, current("en"))
    fake_gh.on("issue", "list", returns=[issue(4, "type:bug", title="Crash")])

    assert main(["setup", "--lang", "fr"]) == 0

    out = capsys.readouterr().out
    assert f"+ {ISSUES.as_posix()}/bug.md (hides o/.github's)\n" in out
    assert "+ #4 on the bug template, in Français (fr): Crash\n" in out


@pytest.mark.parametrize(
    ("given", "argv", "shown"),
    [
        ({f"{ISSUES.as_posix()}/bug.md": render("bug", "fr")}, [], "Français (fr)"),
        (current("en"), ["--lang", "fr"], "Français (fr)"),
        (current("fr"), [], "Français (fr)"),
        ({}, [], "English (en)"),
    ],
)
def test_setup_previews_the_issues_in_the_language_of_the_templates_it_shows(
    checkout: Path,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    given: dict[str, str],
    argv: list[str],
    shown: str,
) -> None:
    owner_gives(fake_gh, given)
    listed = [
        issue(4, "type:feature", title="Trips"),
        issue(5, "type:bug", title="Crash"),
    ]
    fake_gh.on("issue", "list", returns=listed)

    assert main(["setup", *argv]) == 0

    out = capsys.readouterr().out
    assert f"Templates, in {shown}\n" in out
    assert f"+ #4 on the feature template, in {shown}: Trips\n" in out
    assert f"+ #5 on the bug template, in {shown}: Crash\n" in out


def test_setup_previews_its_own_templates_in_the_language_they_tell(
    checkout: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_git.on("status")
    owner_gives(fake_gh, {})
    for kind in KINDS:
        own = checkout / ISSUES / f"{kind}.md"
        own.parent.mkdir(parents=True, exist_ok=True)
        untold = render(kind, "fr").replace("<!-- pacenotes:lang fr -->\n", "")
        own.write_text(re.sub(r"^### (.*)$", r"### \1 !", untold, flags=re.M))
    fake_gh.on("issue", "list", returns=[issue(4, "type:feature", title="Trips")])

    assert main(["setup"]) == 0

    out = capsys.readouterr().out
    assert "+ #4 on the feature template, in a language it does not say: Trips\n" in out


def test_setup_previews_a_template_it_keeps_in_its_own_language(
    checkout: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    given = current("en")
    bug = f"{ISSUES.as_posix()}/bug.md"
    given[bug] = render("bug", "fr", GITHUB_LAYOUT).replace(
        "<!-- pacenotes:lang fr -->\n", ""
    )
    owner_gives(fake_gh, given)
    fake_gh.on("issue", "list", returns=[issue(5, "type:bug", title="Crash")])

    assert main(["setup"]) == 0

    out = capsys.readouterr().out
    assert f"= {bug} (from o/.github)\n" in out
    assert "+ #5 on the bug template, in Français (fr): Crash\n" in out


def test_setup_writes_the_family_whole_when_github_would_hide_one_kept_by_language(
    checkout: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    given = current("en")
    bug = f"{ISSUES.as_posix()}/bug.md"
    given[bug] = render("bug", "fr", GITHUB_LAYOUT)
    owner_gives(fake_gh, given)
    fake_gh.on("issue", "list", returns=[issue(5, "type:bug", title="Crash")])

    assert main(["setup", "--lang", "fr", "--apply", "--no-commit"]) == 0

    out = capsys.readouterr().out
    assert f"+ {bug} (hides o/.github's)\n" in out
    assert (checkout / bug).read_text(encoding="utf-8") == render("bug", "fr")
