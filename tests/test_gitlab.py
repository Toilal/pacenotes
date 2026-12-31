"""What GitLab does its own way: its links, its drafts, its merge methods and
templates, a merge a pipeline holds."""

from __future__ import annotations

import json
from argparse import Namespace

import pytest

from pacenotes.commands import checks
from pacenotes.commands.merge import _merge
from pacenotes.commands.prerelease import _shipped
from pacenotes.description import closes, with_closes
from pacenotes.gitlab import GitLab, GitLabAddresses
from pacenotes.glab import GlabError
from pacenotes.host import Check, Settings
from pacenotes.review_place import pull_request
from pacenotes.schema import Label
from tests.conftest import FakeGit, FakeGlab
from tests.test_host import HEAD_SHA, SHA, SINCE, GitLabWorld

URL = "https://gitlab.com/o/r"
SHOWN_AS = pytest.mark.parametrize("shown_as", ["issues", "work_items"])


@SHOWN_AS
def test_an_issue_and_its_merge_request_are_linked_at_either_address(
    fake_glab: FakeGlab, shown_as: str
) -> None:
    world = GitLabWorld(fake_glab, shown_as)
    world.issue(5, closed_by=[9])
    world.change_request(
        9, head="trips", closes=[5], state="merged", merged_at=f"{SINCE}T10:00:00Z"
    )
    host = world.host()

    found = host.issue(5)

    assert found.url == f"{URL}/-/{shown_as}/5"
    assert found.closed_by == (9,)
    assert host.change_request(9).closes == (5,)
    [merged] = host.merged_into("develop", SINCE)
    assert merged.closes == (5,)
    assert [shipped.number for shipped in _shipped(host, [merged])] == [5]
    assert host.links(found.url).file(SHA, "a.py", 3) == f"{URL}/-/blob/{SHA}/a.py#L3"


@SHOWN_AS
@pytest.mark.parametrize("written", ["issues", "work_items"])
def test_a_closing_line_names_the_issue_by_either_address(
    fake_glab: FakeGlab, shown_as: str, written: str
) -> None:
    world = GitLabWorld(fake_glab, shown_as)
    world.issue(5)
    addresses = world.host().issue(5).addresses
    line = f"Closes {URL}/-/{written}/5"

    assert closes(line, 5, *addresses)
    assert with_closes(line, 5, *addresses) == line


@SHOWN_AS
@pytest.mark.parametrize("written", ["issues", "work_items"])
def test_a_release_ships_the_issues_its_merge_requests_name_by_either_address(
    fake_glab: FakeGlab, shown_as: str, written: str
) -> None:
    world = GitLabWorld(fake_glab, shown_as)
    world.issue(5)
    body = f"Closes {URL}/-/{written}/5"
    world.change_request(9, head="trips", body=body)
    host = world.host()

    shipped = _shipped(host, [host.change_request(9)])

    assert [item.number for item in shipped] == [5]


@SHOWN_AS
@pytest.mark.parametrize("written", ["issues", "work_items"])
def test_the_branchs_merge_request_is_the_issues_it_names_by_either_address(
    fake_glab: FakeGlab, fake_git: FakeGit, shown_as: str, written: str
) -> None:
    world = GitLabWorld(fake_glab, shown_as)
    world.issue(5)
    world.change_request(9, head="trips", body=f"Closes {URL}/-/{written}/5")
    fake_git.on("branch", "--show-current", returns="trips\n")
    host = world.host()

    found = pull_request(5, host.issue(5), host)

    assert found
    assert found.number == 9


@SHOWN_AS
@pytest.mark.parametrize(
    "link",
    [
        "https://gitlab.com/x/y/-/issues/5",
        "https://gitlab.com/x/y/-/work_items/5",
        "https://gitlab.com/o/r/deeper/-/work_items/5",
        "https://gitlab.com/groups/o/-/work_items/5",
        "https://gitlab.com/groups/o/r/-/work_items/5",
        f"{URL}/-/work_items/50",
        f"{URL}/-/merge_requests/5",
    ],
)
def test_a_closing_line_naming_another_projects_issue_or_an_epic_is_not_the_issues(
    fake_glab: FakeGlab, shown_as: str, link: str
) -> None:
    world = GitLabWorld(fake_glab, shown_as)
    world.issue(5)

    assert not closes(f"Closes {link}", 5, *world.host().issue(5).addresses)


def test_links_open_a_file_its_lines_and_a_commit_on_gitlab() -> None:
    links = GitLabAddresses(URL)

    assert (
        links.file(SHA, "src/a b.py", 3, 5) == f"{URL}/-/blob/{SHA}/src/a%20b.py#L3-5"
    )
    assert links.file(SHA, "src/a.py", 3) == f"{URL}/-/blob/{SHA}/src/a.py#L3"
    assert links.commit(SHA) == f"{URL}/-/commit/{SHA}"
    assert links.compare(SHA, "b" * 40) == f"{URL}/-/compare/{SHA}...{'b' * 40}"
    assert links.is_run(f"{URL}/-/jobs/12")
    assert links.is_run(f"{URL}/-/pipelines/3")


def test_only_the_methods_allowed_write_the_description(fake_glab: FakeGlab) -> None:
    world = GitLabWorld(fake_glab)
    world.project.update(
        squash_option="always",
        merge_commit_template="%{description}",
        squash_commit_template="%{title}",
    )

    assert world.host().settings() == Settings(
        "main", frozenset({"squash"}), preferred="squash"
    )


@pytest.mark.parametrize(
    ("merge_method", "squash_option", "preferred"),
    [
        ("ff", "default_on", "squash"),
        ("ff", "default_off", "rebase"),
        ("merge", "default_on", "squash"),
        ("merge", "never", "merge"),
    ],
)
def test_the_method_offered_first_is_the_preferred_one(
    fake_glab: FakeGlab, merge_method: str, squash_option: str, preferred: str
) -> None:
    world = GitLabWorld(fake_glab)
    world.project.update(merge_method=merge_method, squash_option=squash_option)

    assert world.host().settings().preferred == preferred


@pytest.mark.parametrize(
    ("project_method", "chosen", "templates", "expected"),
    [
        ("merge", "squash", "both", "both"),
        ("rebase_merge", "squash", "both", "both"),
        ("merge", "squash", "merge", "merge"),
        ("merge", "squash", "squash", "squash"),
        ("merge", "squash", "none", "none"),
        ("ff", "squash", "both", "squash"),
        ("ff", "squash", "merge", "none"),
        ("merge", "merge", "both", "merge"),
        ("merge", "merge", "squash", "none"),
        ("ff", "rebase", "both", "none"),
    ],
)
def test_gitlab_cleans_only_generated_messages_that_copy_the_description(
    fake_glab: FakeGlab, project_method: str, chosen: str, templates: str, expected: str
) -> None:
    world = GitLabWorld(fake_glab)
    world.project.update(
        merge_method=project_method,
        squash_option="always" if chosen == "squash" else "default_off",
        merge_commit_template="%{description}"
        if templates in ("merge", "both")
        else "%{title}",
        squash_commit_template="%{description}"
        if templates in ("squash", "both")
        else "%{title}",
    )
    world.change_request(
        9, head="trips", body="<!-- pacenotes:template pr -->\nA trip."
    )
    host = world.host()
    _merge(host, host.change_request(9), chosen, host.settings())

    payload = {"sha": HEAD_SHA, "squash": chosen == "squash"}
    if expected in ("squash", "both"):
        payload["squash_commit_message"] = "Trips\n\nA trip.\n"
    if expected in ("merge", "both"):
        payload["merge_commit_message"] = (
            "Merge branch 'trips' into 'develop'\n\nA trip.\n"
        )
    assert [fields for verb, _, fields in fake_glab.calls if verb == "PUT"] == [payload]


def test_an_explicit_squash_message_stays_on_the_squash_commit(
    fake_glab: FakeGlab,
) -> None:
    world = GitLabWorld(fake_glab)
    world.project.update(
        merge_method="merge",
        squash_commit_template="%{title}",
        merge_commit_template="%{description}",
    )
    world.change_request(9, head="trips")
    world.host().merge(9, "squash", "Summary", expected_head=HEAD_SHA)
    assert [fields for verb, _, fields in fake_glab.calls if verb == "PUT"] == [
        {"sha": HEAD_SHA, "squash": True, "squash_commit_message": "Trips\n\nSummary"}
    ]


def test_a_draft_keeps_its_mark_when_retitled(fake_glab: FakeGlab) -> None:
    world = GitLabWorld(fake_glab)
    world.change_request(9, head="trips", draft=True)
    world.change_request(10, head="other")
    host = world.host()

    host.edit_change_request(9, title="New")
    host.edit_change_request(10, title="New")

    sent = [fields for method, _, fields in fake_glab.calls if method == "PUT"]
    assert sent == [{"title": "Draft: New"}, {"title": "New"}]


def test_a_running_pipeline_has_the_merge_wait_for_it(fake_glab: FakeGlab) -> None:
    world = GitLabWorld(fake_glab)
    world.change_request(9, head="trips")
    world.change_request(10, head="other")
    world.requests[9]["head_pipeline"] = {"id": 1, "status": "running"}
    world.requests[10]["head_pipeline"] = {"id": 2, "status": "success"}
    host = world.host()

    host.merge(9, "squash", "Message", expected_head=HEAD_SHA)
    host.merge(10, "merge", expected_head=HEAD_SHA)

    sent = [fields for method, _, fields in fake_glab.calls if method == "PUT"]
    assert sent == [
        {
            "sha": HEAD_SHA,
            "squash": True,
            "squash_commit_message": "Trips\n\nMessage",
            "merge_when_pipeline_succeeds": True,
        },
        {"sha": HEAD_SHA, "squash": False},
    ]


@pytest.mark.parametrize(
    ("method", "key", "subject"),
    [
        ("squash", "squash_commit_message", "Trips"),
        ("merge", "merge_commit_message", "Merge branch 'trips' into 'develop'"),
    ],
)
def test_the_message_given_is_the_body_under_the_hosts_subject(
    fake_glab: FakeGlab, method: str, key: str, subject: str
) -> None:
    world = GitLabWorld(fake_glab)
    world.change_request(9, head="trips", draft=True)

    world.host().merge(9, method, "Why\n\nIt does.", expected_head=HEAD_SHA)

    sent = [fields for verb, _, fields in fake_glab.calls if verb == "PUT"]
    assert sent == [
        {
            "sha": HEAD_SHA,
            "squash": method == "squash",
            key: f"{subject}\n\nWhy\n\nIt does.",
        }
    ]


def test_a_label_there_already_is_updated(fake_glab: FakeGlab) -> None:
    GitLabWorld(fake_glab)
    fake_glab.on("POST", "projects/o%2Fr/labels", fails="409 Label already exists")
    label = Label("size:S", "c2e0c6", "One module")

    GitLab("o/r", "gitlab.com").put_label(label)

    assert fake_glab.calls[-1] == (
        "PUT",
        "projects/o%2Fr/labels/size%3AS",
        {"color": "#c2e0c6", "description": "One module"},
    )


def test_another_refusal_of_a_label_is_said(fake_glab: FakeGlab) -> None:
    GitLabWorld(fake_glab)
    fake_glab.on("POST", "projects/o%2Fr/labels", fails="403 Forbidden")

    with pytest.raises(GlabError, match="403"):
        GitLab("o/r", "gitlab.com").put_label(Label("size:S", "c2e0c6", ""))


@pytest.mark.parametrize("project", [1, 2])
def test_checks_read_jobs_and_bridges_in_the_pipeline_project(
    fake_glab: FakeGlab, project: int
) -> None:
    world = GitLabWorld(fake_glab)
    world.change_request(9, head="trips", from_fork=True)
    world.checks(9, Check("wrong project", "failed"))
    world.requests[9]["head_pipeline"]["project_id"] = project
    if project == 1:
        world.requests[9]["head_pipeline"].update(
            sha=MERGED, ref="refs/merge-requests/9/merge"
        )
        fake_glab.on(
            "GET",
            f"projects/1/repository/commits/{MERGED}",
            returns={"parent_ids": [HEAD_SHA]},
        )
    path = f"projects/{project}/pipelines/90"
    fake_glab.on(
        "GET", f"{path}/jobs", returns=[{"name": "tests", "status": "success"}]
    )
    fake_glab.on(
        "GET", f"{path}/bridges", returns=[{"name": "child", "status": "failed"}]
    )

    assert world.host().checks(9) == [
        Check("tests", "passed"),
        Check("child", "failed"),
    ]
    assert len(fake_glab.hostnames) == 1


def test_watch_reports_a_canceled_pipeline_with_only_passed_and_skipped_jobs(
    fake_glab: FakeGlab, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    world = GitLabWorld(fake_glab)
    world.issue(5, closed_by=[9])
    world.change_request(9, head="trips", closes=[5])
    fake_git.on("branch", "--show-current", returns="trips\n")
    world.checks(9, Check("tests", "passed"), Check("docs", "skipped"))
    world.requests[9]["head_pipeline"].update(
        status="canceled", web_url="https://h/p/90"
    )

    assert (
        checks.run(Namespace(number=5, change_request=False, watch=True), world.host())
        == 1
    )
    assert "failed   pipeline  https://h/p/90" in capsys.readouterr().out


def test_a_failed_pipeline_with_only_a_successful_bridge_still_fails(
    fake_glab: FakeGlab,
) -> None:
    world = GitLabWorld(fake_glab)
    world.change_request(9, head="trips")
    world.checks(9, Check("tests", "passed"))
    world.requests[9]["head_pipeline"]["status"] = "failed"
    path = f"{world.BASE}/pipelines/90"
    fake_glab.on("GET", f"{path}/jobs", returns=[])
    fake_glab.on(
        "GET", f"{path}/bridges", returns=[{"name": "child", "status": "success"}]
    )

    assert world.host().checks(9) == [
        Check("child", "passed"),
        Check("pipeline", "failed"),
    ]


@pytest.mark.parametrize(
    ("status", "state"),
    [("failed", "failed"), ("canceled", "failed"), ("success", "passed")],
)
def test_pipeline_adds_no_redundant_check(
    fake_glab: FakeGlab, status: str, state: str
) -> None:
    world = GitLabWorld(fake_glab)
    world.change_request(9, head="trips")
    world.checks(9, Check("tests", state))
    world.requests[9]["head_pipeline"]["status"] = status

    assert world.host().checks(9) == [Check("tests", state), Check("lint", "skipped")]


def test_a_pipeline_of_an_older_commit_is_no_check(fake_glab: FakeGlab) -> None:
    world = GitLabWorld(fake_glab)
    world.change_request(9, head="trips")
    world.checks(9, Check("tests", "passed"))
    world.requests[9]["head_pipeline"].update(sha=SHA, project_id=2)

    assert world.host().checks(9) is None
    assert all("/pipelines/" not in path for _, path, _ in fake_glab.calls)


@pytest.mark.parametrize(
    ("job", "pipeline", "state"),
    [
        ({"status": "manual", "allow_failure": False}, "manual", "blocked"),
        ({"status": "created"}, "manual", "blocked"),
        ({"status": "manual", "allow_failure": True}, "running", "skipped"),
        ({"status": "created"}, "running", "pending"),
        ({"status": "failed", "allow_failure": True}, "running", "skipped"),
        ({"status": "success"}, "success", "passed"),
    ],
)
def test_a_job_that_waits_on_someone_is_blocked(
    fake_glab: FakeGlab, job: dict[str, object], pipeline: str, state: str
) -> None:
    world = GitLabWorld(fake_glab)
    world.change_request(9, head="trips")
    world.checks(9, Check("tests", "passed"))
    world.requests[9]["head_pipeline"]["status"] = pipeline
    fake_glab.on(
        "GET",
        f"{world.BASE}/pipelines/90/jobs",
        returns=[{"name": "deploy", "web_url": "", **job}],
    )

    assert world.host().checks(9) == [Check("deploy", state)]


@pytest.mark.parametrize(
    ("bridge", "downstream", "state"),
    [
        ({"status": "success"}, "failed", "failed"),
        ({"status": "success"}, "running", "pending"),
        ({"status": "success"}, "success", "passed"),
        ({"status": "success"}, "manual", "blocked"),
        ({"status": "success", "allow_failure": True}, "failed", "skipped"),
        ({"status": "created"}, None, "pending"),
        ({"status": "success"}, "created", "pending"),
        ({"status": "failed"}, None, "failed"),
    ],
)
@pytest.mark.parametrize("pipeline", ["running", "manual"])
def test_a_trigger_job_stands_as_its_downstream_pipeline(
    fake_glab: FakeGlab,
    bridge: dict[str, object],
    downstream: str | None,
    state: str,
    pipeline: str,
) -> None:
    if pipeline == "manual" and bridge["status"] == "created":
        state = "blocked"
    world = GitLabWorld(fake_glab)
    world.change_request(9, head="trips")
    world.checks(9, Check("tests", "passed"))
    world.requests[9]["head_pipeline"]["status"] = pipeline
    given = {"name": "child", "web_url": "https://h/5", **bridge}
    if downstream:
        given["downstream_pipeline"] = {"id": 5, "status": downstream}
    fake_glab.on("GET", f"{world.BASE}/pipelines/90/bridges", returns=[given])

    assert Check("child", state, "https://h/5") in world.host().checks(9)


def test_issues_listed_are_the_newest_read_up_to_the_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from urllib.parse import parse_qs, urlsplit

    from pacenotes import glab

    asked: list[dict[str, list[str]]] = []
    newest = list(range(250, 0, -1))

    def run(args: list[str], hostname: str) -> str:
        query = parse_qs(urlsplit(args[0]).query)
        asked.append(query)
        size, page = int(query["per_page"][0]), int(query["page"][0])
        items = newest[(page - 1) * size : page * size]
        return json.dumps(
            [{"iid": n, "title": "", "labels": [], "web_url": ""} for n in items]
        )

    monkeypatch.setattr(glab, "run", run)

    found = GitLab("o/r", "gitlab.com").issues(limit=150)

    assert [issue.number for issue in found] == newest[:150]
    assert [q["page"] for q in asked] == [["1"], ["2"]]
    assert all(q["sort"] == ["desc"] for q in asked)


def test_every_issue_is_read_when_no_limit_is_given(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from urllib.parse import parse_qs, urlsplit

    from pacenotes import glab

    asked: list[dict[str, list[str]]] = []
    newest = list(range(501, 0, -1))

    def run(args: list[str], hostname: str) -> str:
        query = parse_qs(urlsplit(args[0]).query)
        asked.append(query)
        size, page = int(query["per_page"][0]), int(query["page"][0])
        items = newest[(page - 1) * size : page * size]
        return json.dumps(
            [{"iid": n, "title": "", "labels": [], "web_url": ""} for n in items]
        )

    monkeypatch.setattr(glab, "run", run)

    found = GitLab("o/r", "gitlab.com").issues(limit=None)

    assert [issue.number for issue in found] == newest
    assert [q["page"] for q in asked] == [["1"], ["2"], ["3"], ["4"], ["5"], ["6"]]


def test_a_later_page_that_cannot_be_read_gives_those_read_before_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from urllib.parse import parse_qs, urlsplit

    from pacenotes import glab
    from pacenotes.host import IncompleteRead

    def run(args: list[str], hostname: str) -> str:
        query = parse_qs(urlsplit(args[0]).query)
        if query["page"][0] != "1":
            raise GlabError("HTTP 502: Bad Gateway")
        pages = [
            {"iid": n, "title": "", "labels": [], "web_url": ""}
            for n in range(100, 0, -1)
        ]
        return json.dumps(pages)

    monkeypatch.setattr(glab, "run", run)

    with pytest.raises(IncompleteRead) as told:
        GitLab("o/r", "gitlab.com").issues(limit=None)

    assert [issue.number for issue in told.value.issues] == list(range(100, 0, -1))
    assert "HTTP 502: Bad Gateway" in str(told.value)


MERGED = "d" * 40


@pytest.mark.parametrize(
    ("sha", "ref", "parents", "found"),
    [
        (HEAD_SHA, "trips", None, True),
        (MERGED, "refs/merge-requests/9/merge", [SHA, HEAD_SHA], True),
        (MERGED, "refs/merge-requests/9/train", [MERGED, HEAD_SHA], True),
        (MERGED, "refs/merge-requests/9/merge", [SHA, "e" * 40], False),
        (MERGED, "trips", None, False),
        (MERGED, "refs/merge-requests/8/merge", None, False),
    ],
)
def test_a_pipeline_on_the_last_commit_or_its_merge_is_its_checks(
    fake_glab: FakeGlab, sha: str, ref: str, parents: list[str] | None, found: bool
) -> None:
    world = GitLabWorld(fake_glab)
    world.change_request(9, head="trips")
    world.checks(9, Check("tests", "passed"))
    world.requests[9]["head_pipeline"].update(sha=sha, ref=ref)
    if parents is not None:
        commit = f"{world.BASE}/repository/commits/{sha}"
        fake_glab.on("GET", commit, returns={"id": sha, "parent_ids": parents})

    found_checks = world.host().checks(9)

    assert (
        found_checks == [Check("tests", "passed"), Check("lint", "skipped")]
        if found
        else found_checks is None
    )


def test_a_merge_request_without_a_last_commit_has_no_check(
    fake_glab: FakeGlab,
) -> None:
    world = GitLabWorld(fake_glab)
    world.change_request(9, head="trips")
    world.checks(9, Check("tests", "passed"))
    world.requests[9]["sha"] = None
    world.requests[9]["head_pipeline"]["sha"] = None

    assert world.host().checks(9) is None


def test_a_merge_commit_that_cannot_be_read_is_not_the_last_commits(
    fake_glab: FakeGlab,
) -> None:
    world = GitLabWorld(fake_glab)
    world.change_request(9, head="trips")
    world.checks(9, Check("tests", "passed"))
    world.requests[9]["head_pipeline"].update(
        sha=MERGED, ref="refs/merge-requests/9/merge"
    )
    commit = f"{world.BASE}/repository/commits/{MERGED}"
    fake_glab.on("GET", commit, fails="404 Commit Not Found")

    assert world.host().checks(9) is None


@pytest.mark.parametrize(
    ("status", "state"), [("failed", "failed"), ("success", "passed")]
)
def test_a_pipeline_without_a_job_is_one_check(
    fake_glab: FakeGlab, status: str, state: str
) -> None:
    world = GitLabWorld(fake_glab)
    world.change_request(9, head="trips")
    world.checks(9, Check("tests", "passed"))
    world.requests[9]["head_pipeline"].update(status=status, web_url="https://h/p/90")
    fake_glab.on("GET", f"{world.BASE}/pipelines/90/jobs", returns=[])

    assert world.host().checks(9) == [Check("pipeline", state, "https://h/p/90")]


@pytest.mark.parametrize(
    "reply", ["", "not JSON", "null", "{}", "[null]", "[{}]", "[]"]
)
def test_only_an_empty_array_ends_issue_pagination(
    monkeypatch: pytest.MonkeyPatch, reply: str
) -> None:
    from pacenotes import glab
    from pacenotes.host import IncompleteRead

    first = json.dumps([{"iid": n} for n in range(1, 101)])
    pages = iter([first, reply])
    monkeypatch.setattr(glab, "run", lambda args, hostname: next(pages))
    host = GitLab("o/r", "gitlab.com")
    if reply == "[]":
        assert len(host.issues(limit=None)) == 100
    else:
        with pytest.raises(IncompleteRead) as caught:
            host.issues(limit=None)
        assert len(caught.value.issues) == 100
