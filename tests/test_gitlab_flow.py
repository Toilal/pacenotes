"""An issue's whole way on a GitLab project, from `new` to `merge`, every command going
through `glab` to a GitLab that keeps what it is told."""

from __future__ import annotations

import inspect
import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

from pacenotes import glab
from pacenotes.cli import main
from pacenotes.schema import LABELS
from tests.conftest import FakeGh, FakeGit

URL = "https://gitlab.example.com/team/trips"
BASE = "projects/team%2Ftrips"
SHA = "a" * 40
GATES_OFF = "acceptance: false\nreview: {mode: none}\n"
CLOSES = re.compile(rf"\bCloses (?:#|{URL}/-/(?:issues|work_items)/)(\d+)\b")


class GitLabServer:
    """The part of GitLab's REST API pacenotes uses, on one project."""

    def __init__(self) -> None:
        self.shown_as = "issues"
        self.project = {
            "web_url": URL,
            "default_branch": "main",
            "merge_method": "merge",
            "squash_option": "default_on",
            "squash_commit_template": None,
            "merge_commit_template": None,
            "remove_source_branch_after_merge": True,
        }
        self.issues: dict[int, dict[str, Any]] = {}
        self.requests: dict[int, dict[str, Any]] = {}
        self.labels: dict[str, dict[str, Any]] = {}
        self.group_labels: dict[str, dict[str, Any]] = {}
        self.notes: dict[str, list[dict[str, Any]]] = {}
        self.calls: list[tuple[str, str]] = []
        self.files: dict[tuple[str, str], str] = {}
        self.hostnames: set[str] = set()
        self.callers: set[str] = set()

    def run(self, args: Sequence[str], hostname: str) -> str:
        endpoint, *options = args
        method = options[options.index("-X") + 1] if "-X" in options else "GET"
        sent: dict[str, Any] = {}
        if "--input" in options:
            path = Path(options[options.index("--input") + 1])
            sent = json.loads(path.read_text(encoding="utf-8"))
        self.calls.append((method, endpoint))
        self.hostnames.add(hostname)
        self.callers.add(
            next(
                f.frame.f_globals["__name__"]
                for f in inspect.stack()[1:]
                if f.frame.f_globals["__name__"] != "pacenotes.glab"
            )
        )
        split = urlsplit(endpoint)
        query = {key: values[-1] for key, values in parse_qs(split.query).items()}
        answer = self.answer(method, split.path, query, sent)
        return answer if isinstance(answer, str) else json.dumps(answer)

    def answer(
        self, method: str, path: str, query: dict[str, str], sent: dict[str, Any]
    ) -> Any:
        if path == "user":
            return {"id": 1, "username": "me"}
        assert path.startswith(BASE), path
        parts = path.removeprefix(BASE).strip("/").split("/")
        match method, parts:
            case "GET", [""]:
                return self.project
            case "GET", ["repository", "files", path, "raw"]:
                if (query["ref"], unquote(path)) not in self.files:
                    raise glab.GlabError("glab: 404 File Not Found (HTTP 404)")
                return self.files[query["ref"], unquote(path)]
            case "GET", ["issues"]:
                found = self._issues(query)
                if query.get("with_labels_details") != "true":
                    return found
                return [self._issue(i) for i in found]
            case "POST", ["issues"]:
                number = len(self.issues) + 1
                self.issues[number] = {
                    "iid": number,
                    "title": sent["title"],
                    "description": sent["description"],
                    "labels": [x for x in sent["labels"].split(",") if x],
                    "state": "opened",
                    "web_url": f"{URL}/-/{self.shown_as}/{number}",
                    "created_at": "2026-12-01T00:00:00Z",
                }
                return self._issue(self.issues[number])
            case "PUT", ["issues", number]:
                item = self.issues[int(number)]
                if "description" in sent:
                    item["description"] = sent["description"]
                for name in sent.get("add_labels", "").split(","):
                    if name and name not in item["labels"]:
                        item["labels"].append(name)
                gone = sent.get("remove_labels", "").split(",")
                item["labels"] = [x for x in item["labels"] if x not in gone]
                return self._issue(item)
            case "GET", ["issues", number, "closed_by"]:
                return [
                    r
                    for r in self.requests.values()
                    if int(number) in self._closes(r) and r["state"] == "opened"
                ]
            case "GET", [kind, number, "notes"]:
                return self.notes.get(f"{kind}/{number}", [])
            case "POST", [kind, number, "notes"]:
                notes = self.notes.setdefault(f"{kind}/{number}", [])
                note = {
                    "id": 100 + len(notes),
                    "body": sent["body"],
                    "author": {"id": 1, "username": "me"},
                    "created_at": "2026-12-02T00:00:00Z",
                    "system": False,
                }
                notes.append(note)
                return note
            case "PUT", [kind, number, "notes", note]:
                found = next(
                    n for n in self.notes[f"{kind}/{number}"] if n["id"] == int(note)
                )
                found["body"] = sent["body"]
                return found
            case "GET", ["labels"]:
                # include_ancestor_groups=false still gives the project's own group's.
                own = [{**x, "is_project_label": True} for x in self.labels.values()]
                group = self.group_labels.values()
                return [*own, *({**x, "is_project_label": False} for x in group)]
            case "POST", ["labels"]:
                if sent["name"] in self.labels:
                    raise glab.GlabError("HTTP 409: Label already exists")
                if sent["name"] in self.group_labels:
                    raise glab.GlabError("HTTP 400: Title already exists at group")
                self.labels[sent["name"]] = dict(sent)
                return sent
            case "PUT", ["labels", name]:
                assert unquote(name) in self.labels, f"no project label {unquote(name)}"
                if sent.get("new_name") in self.group_labels:
                    raise glab.GlabError("HTTP 400: Title already exists at group")
                label = self.labels.pop(unquote(name))
                label.update(sent)
                label["name"] = label.pop("new_name", label["name"])
                self.labels[label["name"]] = label
                return label
            case "DELETE", ["labels", name]:
                del self.labels[unquote(name)]
                for item in self.issues.values():
                    item["labels"] = [x for x in item["labels"] if x != unquote(name)]
                return {}
            case "GET", ["merge_requests"]:
                return [
                    r
                    for r in self.requests.values()
                    if r["source_branch"] == query.get("source_branch")
                    and query.get("state", r["state"]) == r["state"]
                ]
            case "POST", ["merge_requests"]:
                number = len(self.requests) + 1
                self.requests[number] = {
                    "iid": number,
                    "web_url": f"{URL}/-/merge_requests/{number}",
                    "title": sent["title"],
                    "description": sent["description"],
                    "draft": sent["title"].startswith("Draft:"),
                    "state": "opened",
                    "source_branch": sent["source_branch"],
                    "target_branch": sent["target_branch"],
                    "source_project_id": 1,
                    "target_project_id": 1,
                    "merged_at": None,
                    "diverged_commits_count": 0,
                    "sha": "a" * 40,
                    "head_pipeline": {"id": 7, "status": "success"},
                }
                return self.requests[number]
            case "GET", ["merge_requests", number]:
                return self.requests[int(number)]
            case "PUT", ["merge_requests", number]:
                item = self.requests[int(number)]
                item.update(
                    {k: v for k, v in sent.items() if k in ("title", "description")}
                )
                item["draft"] = item["title"].startswith("Draft:")
                return item
            case "GET", ["merge_requests", number, "closes_issues"]:
                return [
                    self._issue(self.issues[n])
                    for n in self._closes(self.requests[int(number)])
                ]
            case "PUT", ["merge_requests", number, "merge"]:
                item = self.requests[int(number)]
                assert not item["draft"], "a draft is not merged"
                item.update(state="merged", merged_at="2026-12-03T00:00:00Z")
                for closed in self._closes(item):
                    self.issues[closed].update(
                        state="closed", closed_at="2026-12-03T00:00:00Z"
                    )
                return item
            case "GET", ["repository", "commits", _]:
                return {"id": SHA}
        raise AssertionError(f"GitLab has no {method} {path}")

    def _issues(self, query: dict[str, str]) -> list[dict[str, Any]]:
        found = list(self.issues.values())
        if "iids[]" in query:
            found = [i for i in found if i["iid"] == int(query["iids[]"])]
        if query.get("state") == "opened":
            found = [i for i in found if i["state"] == "opened"]
        if "labels" in query:
            found = [i for i in found if query["labels"] in i["labels"]]
        if "search" in query:
            words = query["search"].lower()
            found = [i for i in found if words in i["title"].lower()]
        return found

    def _issue(self, item: dict[str, Any]) -> dict[str, Any]:
        labels = [
            self.labels.get(name, {"name": name, "color": "#000000"})
            for name in item["labels"]
        ]
        return {**item, "labels": labels}

    def _closes(self, request: dict[str, Any]) -> list[int]:
        return [int(n) for n in CLOSES.findall(request["description"] or "")]


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> GitLabServer:
    server = GitLabServer()
    monkeypatch.setattr(glab, "run", server.run)
    monkeypatch.setattr("time.sleep", lambda _: None)
    (tmp_path / ".git").mkdir()
    return server


def _git(fake_git: FakeGit, branch: str) -> None:
    fake_git.on()
    fake_git.on("remote", returns="origin\n")
    fake_git.on("remote", "get-url", "origin", returns=f"{URL}.git\n")
    fake_git.on("remote", "-v", returns=f"origin\t{URL}.git (fetch)\n")
    fake_git.on("branch", "--show-current", returns=f"{branch}\n")
    fake_git.on("merge-base", returns="b" * 40)
    fake_git.on("rev-parse", returns=f"{SHA}\n")
    never_read = f"refs/remotes/origin/{branch}^{{commit}}"
    fake_git.on("cat-file", "-e", never_read, fails="")
    fake_git.on("worktree", "list", returns=f"worktree {Path.cwd()}\0\0")


def _write(tmp_path: Path, name: str, text: str) -> str:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def _reviewed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The review of #1's merge request, its one pass finding nothing."""
    findings = _write(tmp_path, "native.json", "[]")
    assert (
        main(["review", "1", "brief", findings, "--commit", f"{'b' * 40}...{SHA}"]) == 0
    )
    capsys.readouterr()
    assert main(["review", "1", "--json"]) == 0
    opened = json.loads(capsys.readouterr().out)["opened"]["id"]
    told = _write(
        tmp_path,
        "told.json",
        json.dumps({"brief": opened, "findings": [], "reopened": {}}),
    )
    assert main(["review", "1", "pass", told]) == 0
    capsys.readouterr()


@pytest.mark.real_host
@pytest.mark.parametrize("configured", [False, True])
def test_an_issue_goes_from_new_to_merge_on_gitlab(
    configured: bool,
    server: GitLabServer,
    fake_git: FakeGit,
    fake_gh: FakeGh,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    if configured:
        folder = tmp_path / ".pacenotes"
        folder.mkdir(exist_ok=True)
        _write(folder, "config.yaml", "merge: {method: rebase}\n")
    _git(fake_git, "main")
    server.labels.update(
        {x.name: {"name": x.name, "color": f"#{x.color}"} for x in LABELS}
    )
    acceptance = _write(tmp_path, "acceptance.md", "When x, then y.\n")

    assert main(["new", "feature", "--title", "Trips", "--size", "S"]) == 0
    assert (
        "#1 https://gitlab.example.com/team/trips/-/issues/1" in capsys.readouterr().out
    )
    assert main(["section", "1", "--fill", f"acceptance={acceptance}"]) == 0
    assert main(["check", "1", "--all", "--ready"]) == 0
    assert "status:ready" in server.issues[1]["labels"]
    assert main(["set", "1", "--status", "doing"]) == 0
    assert main(["branch", "1", "--desc", "trips"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "feat-1-trips"

    _git(fake_git, "feat-1-trips")
    assert main(["pr", "1"]) == 0
    assert "MR !1 opened as a draft, closing #1" in capsys.readouterr().out
    assert server.requests[1]["title"] == "Draft: Trips"
    assert main(["ac", "1", "AC-1", "--proof", "tests/test_x.py::test_y"]) == 0

    _reviewed(tmp_path, capsys)
    [review] = server.notes["merge_requests/1"]
    assert "<!-- pacenotes:review -->" in review["body"]

    unsupported = [] if configured else ["--method", "rebase"]
    assert main(["merge", "1", *unsupported]) == 1
    assert "rebase is unavailable" in capsys.readouterr().err
    assert server.requests[1]["draft"]
    assert server.requests[1]["state"] == "opened"

    allowed = ["--method", "merge"] if configured else []
    assert main(["merge", "1", *allowed]) == 0

    out = capsys.readouterr().out
    chosen = "merge" if configured else "squash"
    assert f"MR !1 merged ({chosen})" in out
    assert "#1 closed, -status:doing" in out
    assert server.requests[1]["state"] == "merged"
    assert not server.requests[1]["draft"]
    assert server.issues[1]["state"] == "closed"
    assert "status:doing" not in server.issues[1]["labels"]
    assert server.hostnames == {"gitlab.example.com"}
    assert server.callers == {"pacenotes.gitlab"}
    assert fake_gh.calls == []


@pytest.mark.real_host
@pytest.mark.parametrize("shown_as", ["issues", "work_items"])
@pytest.mark.parametrize("written", ["issues", "work_items"])
def test_a_merge_request_closing_an_issue_by_its_link_is_merged_on_gitlab(
    shown_as: str,
    written: str,
    server: GitLabServer,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    server.shown_as = shown_as
    folder = tmp_path / ".pacenotes"
    folder.mkdir()
    _write(folder, "config.yaml", "acceptance: false\n")
    server.files["main", ".pacenotes/config.yaml"] = "acceptance: false\n"
    _git(fake_git, "main")
    server.labels.update(
        {x.name: {"name": x.name, "color": f"#{x.color}"} for x in LABELS}
    )
    assert main(["new", "feature", "--title", "Trips", "--size", "S"]) == 0
    assert main(["check", "1", "--all", "--ready"]) == 0
    _git(fake_git, "feat-1-trips")
    text = f"What and why.\n\nCloses {URL}/-/{written}/1\n"

    assert main(["pr", "1", "--body", _write(tmp_path, "body.md", text)]) == 0

    assert server.requests[1]["description"].endswith(text)
    _reviewed(tmp_path, capsys)
    assert len(server.notes["merge_requests/1"]) == 1
    assert main(["merge", "1"]) == 0
    assert "#1 closed" in capsys.readouterr().out


@pytest.mark.real_host
@pytest.mark.parametrize("target", ["", GATES_OFF], ids=["branch alone", "target"])
def test_the_gates_a_gitlab_project_turned_off_on_its_target_branch_hold_nothing(
    target: str,
    server: GitLabServer,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = tmp_path / ".pacenotes"
    folder.mkdir()
    _write(folder, "config.yaml", GATES_OFF)
    server.files["a" * 40, ".pacenotes/config.yaml"] = GATES_OFF
    if target:
        server.files["main", ".pacenotes/config.yaml"] = target
    _git(fake_git, "main")
    server.labels.update(
        {x.name: {"name": x.name, "color": f"#{x.color}"} for x in LABELS}
    )
    assert main(["new", "feature", "--title", "Trips", "--size", "S"]) == 0
    assert "acceptance" not in server.issues[1]["description"]
    assert main(["check", "1", "--all", "--ready"]) == 0
    assert main(["set", "1", "--status", "doing"]) == 0
    _git(fake_git, "feat-1-trips")
    assert main(["pr", "1"]) == 0
    capsys.readouterr()
    assert main(["show", "1"]) == 0
    assert "next: merge, review turned off" in capsys.readouterr().out

    assert main(["merge", "1"]) == (0 if target else 1)

    said = capsys.readouterr()
    if target:
        assert "#1 review: Turned off by the configuration." in said.out
        assert "#1 acceptance: turned off by the configuration" in said.out
        assert server.requests[1]["state"] == "merged"
    else:
        assert "turns off the review main asks for" in said.err
        assert server.requests[1]["state"] == "opened"


@pytest.mark.real_host
def test_setup_gives_a_gitlab_project_its_labels_and_templates(
    server: GitLabServer,
    fake_git: FakeGit,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _git(fake_git, "main")

    assert main(["setup", "--apply"]) == 0

    assert sorted(server.labels) == sorted(x.name for x in LABELS)
    assert all(x["color"].startswith("#") for x in server.labels.values())
    folder = tmp_path / ".gitlab" / "issue_templates"
    assert sorted(p.name for p in folder.iterdir()) == [
        "bug.md",
        "feature.md",
        "tech.md",
    ]
    feature = (folder / "feature.md").read_text()
    assert not feature.startswith("---")
    assert feature.endswith('\n/label ~"type:feature" ~"status:refine"\n')
    assert (tmp_path / ".gitlab" / "merge_request_templates" / "Default.md").exists()
    assert not (tmp_path / ".github").exists()

    assert main(["template", "feature"]) == 0

    shown = capsys.readouterr()
    assert "/label" not in shown.out
    assert "labels: type:feature,status:refine" in shown.err
    assert "template: .gitlab/issue_templates/feature.md" in shown.err


@pytest.mark.real_host
def test_setup_creates_in_a_gitlab_project_none_of_its_groups_labels(
    server: GitLabServer,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _git(fake_git, "main")
    group = [x for x in LABELS if x.name.startswith("size:")]
    server.group_labels = {
        x.name: {"name": x.name, "color": f"#{x.color}", "description": x.description}
        for x in group
    }

    assert main(["setup", "--apply"]) == 0

    assert sorted(server.labels) == sorted(x.name for x in LABELS if x not in group)
    out = capsys.readouterr().out
    assert all(f"= {x.name}: {x.description} (inherited)\n" in out for x in group)


def _label_writes(server: GitLabServer) -> list[tuple[str, str]]:
    return [
        (method, unquote(endpoint.removeprefix(f"{BASE}/")))
        for method, endpoint in server.calls
        if method != "GET" and "/labels" in endpoint
    ]


@pytest.mark.real_host
def test_setup_leaves_a_label_a_gitlab_project_inherits_as_it_is(
    server: GitLabServer,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _git(fake_git, "main")
    high = next(x for x in LABELS if x.name == "priority:high")
    server.group_labels = {
        high.name: {"name": high.name, "color": "#000000", "description": "Urgent"}
    }

    assert main(["setup"]) == 0
    assert f"= {high.name}: {high.description} (inherited)\n" in capsys.readouterr().out

    assert main(["setup", "--apply"]) == 0

    assert server.group_labels[high.name]["color"] == "#000000"
    assert high.name not in server.labels
    assert [x for x in _label_writes(server) if high.name in x[1]] == []


@pytest.mark.real_host
def test_setup_neither_renames_nor_merges_an_old_name_a_gitlab_group_holds(
    server: GitLabServer, fake_git: FakeGit
) -> None:
    _git(fake_git, "main")
    high = next(x for x in LABELS if x.name == "priority:high")
    server.group_labels = {
        "P1": {"name": "P1", "color": f"#{high.color}", "description": high.description}
    }

    assert main(["setup", "--apply"]) == 0

    assert "P1" in server.group_labels
    assert [x for x in _label_writes(server) if "P1" in x[1]] == []


@pytest.mark.real_host
def test_setup_maps_no_priority_onto_an_issue_with_a_gitlab_group_s_old_one(
    server: GitLabServer, fake_git: FakeGit, capsys: pytest.CaptureFixture[str]
) -> None:
    _git(fake_git, "main")
    high = next(x for x in LABELS if x.name == "priority:high")
    server.group_labels = {
        "P1": {"name": "P1", "color": f"#{high.color}", "description": high.description}
    }
    server.labels = {"urgent": {"name": "urgent", "color": "#ff0000"}}
    server.issues[1] = {
        "iid": 1,
        "title": "Late trips",
        "description": "",
        "labels": ["P1", "urgent"],
        "state": "opened",
        "web_url": f"{URL}/-/issues/1",
        "created_at": "2026-12-01T00:00:00Z",
    }

    assert main(["setup", "--apply", "--map", "urgent=priority:medium"]) == 0

    assert "+ urgent → priority:medium: 0 open issue(s) get it, 1 keep" in (
        capsys.readouterr().out
    )
    assert server.issues[1]["labels"] == ["P1", "urgent"]


@pytest.mark.real_host
def test_setup_updates_a_label_a_gitlab_project_holds_itself(
    server: GitLabServer, fake_git: FakeGit
) -> None:
    _git(fake_git, "main")
    high = next(x for x in LABELS if x.name == "priority:high")
    server.labels = {
        high.name: {"name": high.name, "color": "#000000", "description": "Urgent"}
    }

    assert main(["setup", "--apply"]) == 0

    assert server.labels[high.name]["color"] == f"#{high.color}"
    assert server.labels[high.name]["description"] == high.description
    assert ("PUT", f"labels/{high.name}") in _label_writes(server)


@pytest.mark.real_host
def test_setup_on_gitlab_writes_its_own_merge_request_template(
    server: GitLabServer, fake_git: FakeGit, tmp_path: Path
) -> None:
    from pacenotes.templates import render

    _git(fake_git, "main")
    github = tmp_path / ".github" / "pull_request_template.md"
    github.parent.mkdir()
    github.write_text(render("pr"))

    assert main(["setup", "--apply"]) == 0

    assert (tmp_path / ".gitlab" / "merge_request_templates" / "Default.md").exists()
    assert github.read_text() == render("pr")


@pytest.mark.real_host
def test_setup_merges_a_project_s_label_in_another_case_into_its_group_s(
    server: GitLabServer, fake_git: FakeGit
) -> None:
    _git(fake_git, "main")
    bug = next(x for x in LABELS if x.name == "type:bug")
    server.group_labels = {
        bug.name: {"name": bug.name, "color": f"#{bug.color}", "description": ""}
    }
    server.labels = {"Type:Bug": {"name": "Type:Bug", "color": "#ff0000"}}
    server.issues[1] = {
        "iid": 1,
        "title": "Late trips",
        "description": "",
        "labels": ["Type:Bug", "priority:high"],
        "state": "opened",
        "web_url": f"{URL}/-/issues/1",
        "created_at": "2026-12-01T00:00:00Z",
    }

    assert main(["setup", "--apply"]) == 0

    assert "Type:Bug" not in server.labels
    assert bug.name not in server.labels
    assert server.issues[1]["labels"] == ["priority:high", "type:bug"]


@pytest.mark.real_host
@pytest.mark.parametrize("count", ["missing", None, False, -1, "bad", 2])
def test_gitlab_merge_requires_a_known_zero_or_an_explicit_override(
    server: GitLabServer,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    count: str | int | None,
) -> None:
    _git(fake_git, "feat-1-trips")
    assert main(["new", "feature", "--title", "Trips", "--size", "S"]) == 0
    acceptance = _write(tmp_path, "acceptance.md", "When x, then y.\n")
    assert main(["section", "1", "--fill", f"acceptance={acceptance}"]) == 0
    assert main(["check", "1", "--all", "--ready"]) == 0
    assert main(["ac", "1", "AC-1", "--proof", "tests/test_x.py::test_y"]) == 0
    assert main(["pr", "1"]) == 0
    request = server.requests[1]
    assert main(["merge", "1"]) == 1
    assert "not reviewed clean: no pass, on MR !1" in capsys.readouterr().err
    assert request["draft"]
    _reviewed(tmp_path, capsys)
    if count == "missing":
        del request["diverged_commits_count"]
    else:
        request["diverged_commits_count"] = count

    assert main(["merge", "1"]) == 1
    assert request["draft"]
    assert request["state"] == "opened"
    message = "lacks 2 commits" if count == 2 else "diverged_commits_count"
    assert message in capsys.readouterr().err

    assert main(["merge", "1", "--force"]) == 0
    out = capsys.readouterr().out
    assert ("lacks 2 commits" if count == 2 else "unknown") in out
    assert "(forced)" in out
    assert request["state"] == "merged"
