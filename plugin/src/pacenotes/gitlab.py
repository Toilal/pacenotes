"""GitLab, the second host: the only code that knows GitLab's REST API, its fields and
its links. It goes through `glab api`, with the user's login and host."""

from __future__ import annotations

import contextlib
import json
import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import replace
from functools import cached_property
from typing import Any
from urllib.parse import quote, urlencode

from pacenotes import git, glab
from pacenotes.host import (
    BLOCKED,
    CLOSED,
    FAILED,
    MERGE_METHOD_OVERRIDE,
    MERGED,
    OPEN,
    PASSED,
    PENDING,
    SKIPPED,
    WAITS_ON,
    ChangeRequest,
    Check,
    HostError,
    IncompleteRead,
    Inheritance,
    InheritedTemplate,
    Organization,
    OutdatedBranch,
    Repository,
    Settings,
    Shared,
    Words,
)
from pacenotes.issues import Comment, Issue
from pacenotes.schema import Label
from pacenotes.templates import GITLAB_LAYOUT, KINDS, MR_FOLDER

STATES = {"opened": OPEN, "closed": CLOSED, "merged": MERGED, "locked": OPEN}
JOBS = {
    "success": PASSED,
    "failed": FAILED,
    "canceled": FAILED,
    "skipped": SKIPPED,
}
RUNNING = {"created", "pending", "running", "preparing", "waiting_for_resource"}
COMPUTING = {"unchecked", "checking", "preparing"}
OUTDATED = {"conflict", "need_rebase"}
MERGEABLE_WAIT = (1, 2, 3)
DRAFT = re.compile(r"^\s*(?:\[draft\]|\(draft\)|draft:)\s*", re.I)
NOTE = re.compile(r"/-/(issues|merge_requests)/(\d+)#note_(\d+)$")
RUN = re.compile(r"https://\S+/-/(?:pipelines|jobs)/\d+")
DESCRIPTION = "%{description}"
TEMPLATES_BRANCH = "pacenotes-templates"
EDITABLE_ISSUE = """
query($path: ID!, $iid: String!) {
  project(fullPath: $path) {
    issue(iid: $iid) { description userPermissions { updateIssue } }
  }
}
"""
REPORTER, DEVELOPER = 20, 30
TEMPLATES = (
    ("issues", GITLAB_LAYOUT.issues.as_posix(), False),
    ("merge_requests", MR_FOLDER.as_posix(), True),
)


def label_of(item: Mapping[str, Any] | str) -> Label:
    if isinstance(item, str):
        return Label(item, "", "")
    return Label(
        str(item["name"]),
        str(item.get("color") or "").lstrip("#"),
        str(item.get("description") or ""),
    )


def _text(value: Any) -> str:
    return str(value or "").replace("\r\n", "\n")


def home_of(url: str) -> str:
    return re.split(r"/-/(?:issues|merge_requests)/", url, maxsplit=1)[0]


def _state(job: dict[str, Any], held: bool) -> str:
    status, optional = job.get("status"), job.get("allow_failure")
    if status in ("failed", "manual") and optional:
        return SKIPPED
    if status == "manual" or (status == "created" and held):
        return BLOCKED
    return JOBS.get(str(status), PENDING)


def _downstream(bridge: dict[str, Any]) -> dict[str, Any]:
    """A trigger job as its downstream pipeline stands, once it has one: its own status
    is `success` as soon as that pipeline is created."""
    downstream = bridge.get("downstream_pipeline") or {}
    return {**bridge, "status": downstream["status"]} if downstream else bridge


def _numbers(items: Sequence[Mapping[str, Any]], within: str) -> tuple[int, ...]:
    """The numbers of the items whose address is under `within`."""
    return tuple(
        int(item["iid"])
        for item in items
        if str(item.get("web_url", "")).startswith(within)
    )


def change_request_of(
    item: Mapping[str, Any], number: int = 0, own: int | None = None
) -> ChangeRequest:
    """`own`, the project the branches are pushed to when it is not the target."""
    pushed_to = item.get("target_project_id") if own is None else own
    return ChangeRequest(
        number=int(item.get("iid") or number),
        url=str(item.get("web_url", "")),
        state=STATES.get(str(item.get("state")), OPEN),
        draft=bool(item.get("draft") or item.get("work_in_progress")),
        merged_at=str(item.get("merged_at") or ""),
        base=str(item.get("target_branch") or ""),
        head=str(item.get("source_branch") or ""),
        head_commit=str(item.get("sha") or ""),
        from_fork=item.get("source_project_id") != pushed_to,
        body=_text(item.get("description")),
        merge_commit=_merge_commit(item),
    )


def _merge_commit(item: Mapping[str, Any]) -> str:
    """The commit of the merge request's merge on its target: its merge commit, else
    its squash, else, merged by a fast-forward, its own last commit."""
    if STATES.get(str(item.get("state"))) != MERGED:
        return ""
    found = (
        item.get("merge_commit_sha") or item.get("squash_commit_sha") or item.get("sha")
    )
    return str(found or "")


class GitLabAddresses:
    def __init__(self, home: str) -> None:
        self.home = home

    def file(self, commit: str, path: str, line: int = 0, last: int = 0) -> str:
        anchor = f"#L{line}" if line else ""
        if line and last > line:
            anchor += f"-{last}"
        return f"{self.home}/-/blob/{commit}/{quote(path)}{anchor}"

    def commit(self, sha: str) -> str:
        return f"{self.home}/-/commit/{sha}" if self.home and sha else ""

    def compare(self, start: str, end: str) -> str:
        if not (self.home and start and end) or start == end:
            return ""
        return f"{self.home}/-/compare/{start}...{end}"

    def is_run(self, text: str) -> bool:
        return bool(RUN.search(text))


class GitLab:
    """The host through `glab api`: `project`, its full path, on `hostname`; `fork`,
    the project the branches are pushed to when it is another."""

    name = "GitLab"
    comment_limit = 1_000_000
    lacks = frozenset({WAITS_ON, MERGE_METHOD_OVERRIDE})
    words = Words("merge request", "MR", "!")
    layout = GITLAB_LAYOUT

    def __init__(self, project: str, hostname: str, fork: str = "") -> None:
        self.project = project
        self.hostname = hostname
        self.fork = fork
        self.base = f"projects/{quote(project, safe='')}"

    def _get(self, path: str = "", **query: Any) -> Any:
        return glab.get(self._path(path, query), self.hostname)

    def _pages(self, path: str, **query: Any) -> list[Any]:
        return glab.pages(self._path(path, {"per_page": 100, **query}), self.hostname)

    def _send(
        self, method: str, path: str, fields: Mapping[str, Any] | None = None
    ) -> Any:
        return glab.send(method, self._path(path, {}), self.hostname, fields)

    def _path(self, path: str, query: Mapping[str, Any]) -> str:
        where = f"{self.base}/{path}".rstrip("/")
        given = {key: value for key, value in query.items() if value is not None}
        return f"{where}?{urlencode(given)}" if given else where

    @cached_property
    def _project(self) -> Mapping[str, Any]:
        return dict(self._get())

    @cached_property
    def _source(self) -> int | None:
        """The fork's id, None out of contribution mode."""
        return int(self._forked._project["id"]) if self.fork else None

    @property
    def _forked(self) -> GitLab:
        return GitLab(self.fork, self.hostname)

    def may_label(self) -> bool:
        return self._may(REPORTER)

    def may_push(self) -> bool:
        return self._may(DEVELOPER)

    def uses_pacenotes(self) -> bool:
        return True

    def _may(self, role: int) -> bool:
        given = self._project.get("permissions") or {}
        levels = [
            int((given.get(access) or {}).get("access_level") or 0)
            for access in ("project_access", "group_access")
        ]
        # A role given by sharing the project with a group is in neither.
        return max(levels) >= role or self._level_on(int(self._project["id"])) >= role

    def may_merge(self, number: int) -> bool:
        user = self._get(f"merge_requests/{number}").get("user") or {}
        return bool(user.get("can_merge"))

    @cached_property
    def _user(self) -> int:
        return int(glab.get("user", self.hostname)["id"])

    def _comments(self, path: str, url: str) -> tuple[Comment, ...]:
        return tuple(
            Comment(
                author=str((note.get("author") or {}).get("username", "")),
                created_at=str(note.get("created_at", "")),
                body=_text(note.get("body")),
                url=f"{url}#note_{note['id']}",
                own=(note.get("author") or {}).get("id") == self._user,
            )
            for note in self._pages(f"{path}/notes", sort="asc", order_by="created_at")
            if not note.get("system")
        )

    def _issue_of(self, item: Mapping[str, Any], number: int = 0) -> Issue:
        state = OPEN if item.get("state") == "opened" else CLOSED
        return Issue(
            number=int(item.get("iid") or number),
            title=str(item.get("title", "")),
            host_labels=tuple(label_of(label) for label in item.get("labels") or []),
            created_at=str(item.get("created_at", "")),
            url=str(item.get("web_url", "")),
            body=_text(item.get("description")),
            state=state,
            closed_as="" if state == OPEN else "done",
            closed_at=str(item.get("closed_at") or ""),
        )

    @staticmethod
    def logged_in(hostname: str) -> bool:
        return glab.logged_in(hostname)

    def issue(self, number: int, *, comments: bool = False) -> Issue:
        asked = {"iids[]": number, "with_labels_details": "true"}
        items = self._get("issues", **asked)
        if not items:
            raise HostError(f"no issue #{number} in {self.project}")
        found = self._issue_of(items[0], number)
        within = f"{home_of(found.url)}/-/merge_requests/"
        closing = self._pages(f"issues/{number}/closed_by")
        notes = self._comments(f"issues/{number}", found.url) if comments else ()
        return replace(found, closed_by=_numbers(closing, within), comments=notes)

    def issues(
        self, *, closed: bool = False, words: str = "", limit: int | None = 500
    ) -> list[Issue]:
        size = 100 if limit is None else max(1, min(limit, 100))
        found: list[Issue] = []
        page = 1
        while limit is None or len(found) < limit:
            try:
                listed = self._get(
                    "issues",
                    state=None if closed else "opened",
                    search=words or None,
                    order_by="created_at",
                    sort="desc",
                    with_labels_details="true",
                    per_page=size,
                    page=page,
                )
                if not isinstance(listed, list) or not all(
                    isinstance(item, dict) and item.get("iid") for item in listed
                ):
                    raise glab.GlabError(f"invalid GitLab issue page {page}")
                batch = [self._issue_of(item) for item in listed]
            except (
                glab.GlabError,
                ValueError,
                TypeError,
                KeyError,
                AttributeError,
            ) as error:
                if page == 1:
                    raise glab.GlabError(str(error)) from None
                raise IncompleteRead(str(error), found) from None
            found.extend(batch)
            if len(listed) < size:
                break
            page += 1
        return found if limit is None else found[:limit]

    def open_issue(self, title: str, body: str, labels: Sequence[str]) -> Issue:
        fields = {"title": title, "description": body, "labels": ",".join(labels)}
        item = self._send("POST", "issues", fields)
        return Issue(
            number=int(item["iid"]),
            title=title,
            host_labels=(),
            created_at="",
            url=str(item["web_url"]),
        )

    def editable_body(self, number: int) -> tuple[str, bool]:
        fields = {"path": self._project["path_with_namespace"], "iid": str(number)}
        asked = {"query": EDITABLE_ISSUE, "variables": fields}
        found = glab.send("POST", "graphql", self.hostname, asked) or {}
        issue = ((found.get("data") or {}).get("project") or {}).get("issue")
        if not issue:
            raise HostError(f"#{number} cannot be read to be edited")
        may = (issue.get("userPermissions") or {}).get("updateIssue")
        return str(issue["description"] or ""), bool(may)

    def edit_body(self, number: int, body: str) -> None:
        self._send("PUT", f"issues/{number}", {"description": body})

    def label(
        self, number: int, *, add: Sequence[str] = (), remove: Sequence[str] = ()
    ) -> None:
        for field, names in (("add_labels", add), ("remove_labels", remove)):
            if names:
                self._send("PUT", f"issues/{number}", {field: ",".join(names)})

    def wait_on(
        self, number: int, *, add: Sequence[int] = (), remove: Sequence[int] = ()
    ) -> None:
        raise HostError(f"{self.name} has no {WAITS_ON}")

    def organization(self) -> Organization | None:
        namespace = self._project.get("namespace") or {}
        if namespace.get("kind") != "group":
            return None
        group = str(namespace["full_path"])
        try:
            projects = self._group_projects(group)
            pushing = {
                str(item["path_with_namespace"])
                for item in self._group_projects(group, min_access_level=DEVELOPER)
            }
            level = self._level_in(group)
            shared = self._shared(int(namespace["id"]))
        except glab.GlabError as error:
            raise HostError(f"{group}'s projects cannot be read: {error}") from None
        repositories = tuple(
            Repository(
                str(item["path_with_namespace"]),
                bool(item.get("archived")),
                bool(item.get("forked_from_project")),
                str(item["path_with_namespace"]) in pushing,
                f"{item['web_url']}/-/labels",
            )
            for item in projects
        )
        return Organization(
            group,
            repositories,
            shared,
            labels=GitLabGroup(group, self.hostname),
            can_label=level >= REPORTER,
            kind="group",
        )

    def _group_projects(self, group: str, **query: Any) -> list[Any]:
        asked = {"include_subgroups": "true", "with_shared": "false", "per_page": 100}
        asked |= query
        found = f"groups/{quote(group, safe='')}/projects?{urlencode(asked)}"
        return glab.pages(found, self.hostname)

    def _level_on(self, project: int) -> int:
        """The user's role on the project, its inherited memberships and those given
        by sharing a group with it included, 0 for none."""
        member = f"projects/{project}/members/all/{self._user}"
        try:
            return int(glab.get(member, self.hostname).get("access_level") or 0)
        except glab.GlabError as error:
            if "404" in str(error):
                return 0
            raise

    def _level_in(self, group: str) -> int:
        """The user's role in the group, as GitLab numbers it, 0 for none."""
        member = f"groups/{quote(group, safe='')}/members/all/{self._user}"
        try:
            return int(glab.get(member, self.hostname).get("access_level") or 0)
        except glab.GlabError as error:
            if "404" in str(error):
                return 0
            raise

    def _shared(self, group: int) -> Shared:
        """The template project the group's projects get their templates from, else
        none: the templates go to each project."""
        project, where = self._template_item(group)
        if not where:
            return Shared("", made_when_missing=False)
        if project is None:
            return Shared(
                f"the template project of {where}",
                exists=True,
                made_when_missing=False,
                readable=False,
            )
        access = project.get("permissions") or {}
        level = max(
            int((access.get(kind) or {}).get("access_level") or 0)
            for kind in ("project_access", "group_access")
        )
        if level < DEVELOPER:
            level = self._level_on(int(project["id"]))
        name = str(project["path_with_namespace"])
        return Shared(
            name,
            exists=True,
            can_push=level >= DEVELOPER and not project.get("archived"),
            templates=GitLab(name, self.hostname).templates(),
            made_when_missing=False,
        )

    def sibling(self, repository: str) -> GitLab:
        return GitLab(repository, self.hostname)

    def own_templates(self) -> tuple[bool, bool]:
        try:
            issues = self._own_templates(GITLAB_LAYOUT.issues.as_posix())
            requests = self._own_templates(MR_FOLDER.as_posix())
        except glab.GlabError as error:
            raise HostError(f"its templates cannot be read: {error}") from None
        return (
            any(kind in issues for kind in KINDS),
            GITLAB_LAYOUT.change_request.stem.lower() in {x.lower() for x in requests},
        )

    def share_templates(
        self, files: Mapping[str, str], message: str, title: str, body: str
    ) -> str:
        namespace = self._project.get("namespace") or {}
        project, _ = self._template_item(int(namespace.get("id") or 0))
        if project is None:
            raise HostError(
                f"{self.project}'s group has no template project you can reach"
            )
        source = GitLab(str(project["path_with_namespace"]), self.hostname)
        return source.propose_templates(files, message, title, body)

    def templates(self) -> tuple[InheritedTemplate, ...]:
        ref = str(self._project.get("default_branch") or "")
        return self._templates_at(ref) if ref else ()

    def _templates_at(self, ref: str) -> tuple[InheritedTemplate, ...]:
        """The templates of the project on that branch."""
        found = []
        for _, folder, change_request in TEMPLATES:
            asked = {"path": folder, "ref": ref, "per_page": 100}
            try:
                tree = glab.pages(self._path("repository/tree", asked), self.hostname)
            except glab.GlabError as error:
                if "404" in str(error):
                    continue
                raise
            for item in tree:
                name = str(item["name"])
                if item.get("type") != "blob" or not name.endswith(".md"):
                    continue
                path = f"{folder}/{name}"
                raw = f"repository/files/{quote(path, safe='')}/raw"
                text = glab.run([self._path(raw, {"ref": ref})], self.hostname)
                found.append(
                    InheritedTemplate(path, text.replace("\r\n", "\n"), change_request)
                )
        return tuple(found)

    def propose_templates(
        self, files: Mapping[str, str], message: str, title: str, body: str
    ) -> str:
        project = self._project
        default = str(project.get("default_branch") or "main")
        opened = self._pages(
            "merge_requests", state="opened", source_branch=TEMPLATES_BRANCH
        )
        if not opened:
            if project.get("empty_repo"):
                first = {"action": "create", "file_path": "README.md"}
                first["content"] = f"# {project.get('name') or self.project}\n"
                self._send(
                    "POST",
                    "repository/commits",
                    {
                        "branch": default,
                        "commit_message": "Initial commit",
                        "actions": [first],
                    },
                )
            try:
                self._send("DELETE", f"repository/branches/{TEMPLATES_BRANCH}")
            except glab.GlabError as error:
                if "404" not in str(error):
                    raise
            self._send(
                "POST",
                "repository/branches",
                {"branch": TEMPLATES_BRANCH, "ref": default},
            )
        there = {t.name: t.text for t in self._templates_at(TEMPLATES_BRANCH)}
        actions = [
            {
                "action": "update" if path in there else "create",
                "file_path": path,
                "content": text,
            }
            for path, text in files.items()
            if there.get(path) != text
        ]
        if actions:
            self._send(
                "POST",
                "repository/commits",
                {
                    "branch": TEMPLATES_BRANCH,
                    "commit_message": message,
                    "actions": actions,
                },
            )
        if opened:
            return str(opened[0]["web_url"])
        made = self._send(
            "POST",
            "merge_requests",
            {
                "source_branch": TEMPLATES_BRANCH,
                "target_branch": default,
                "title": title,
                "description": body,
                "remove_source_branch": True,
            },
        )
        return str(made["web_url"])

    def labels(self) -> list[Label]:
        found = self._pages("labels", include_ancestor_groups="false")
        return [label_of(item) for item in found]

    def own_labels(self) -> list[Label]:
        found = self._pages("labels", include_ancestor_groups="false")
        return [label_of(item) for item in found if item.get("is_project_label", True)]

    def inherited_labels(self) -> list[Label]:
        found = self._pages("labels", include_ancestor_groups="true")
        return [
            label_of(item) for item in found if not item.get("is_project_label", True)
        ]

    def inherited(self) -> Inheritance:
        try:
            return self._inherited()
        except glab.GlabError as error:
            raise HostError(
                f"the templates {self.project} has from its group cannot be read: "
                f"{error}"
            ) from None

    def _inherited(self) -> Inheritance:
        namespace = self._project.get("namespace") or {}
        if namespace.get("kind") != "group":
            return Inheritance()
        source = self._template_project(int(namespace["id"]))
        if not source:
            return Inheritance()
        templates = []
        for kind, folder, change_request in TEMPLATES:
            own = self._own_templates(folder)
            for item in self._pages(f"templates/{kind}"):
                key = str(item["key"])
                if key in own:
                    continue
                found = self._get(f"templates/{kind}/{quote(key, safe='')}")
                text = _text(found.get("content"))
                templates.append(
                    InheritedTemplate(f"{folder}/{key}.md", text, change_request)
                )
        return Inheritance(source, tuple(templates))

    def _template_project(self, group: int) -> str:
        """The path of the template project of the group, else of its closest
        ancestor's, '' when none has one: the group's own path when the user cannot
        read that project, which still gives its templates."""
        project, where = self._template_item(group)
        if project is None:
            return f"the template project of {where}" if where else ""
        return str(project["path_with_namespace"])

    def _template_item(self, group: int) -> tuple[Mapping[str, Any] | None, str]:
        """The template project of the group, else of its closest ancestor's, with
        the path of the group that has it: None for a project the user cannot read,
        and '' as the path when no group has one."""
        while group:
            item = glab.get(f"groups/{group}?with_projects=false", self.hostname)
            project = item.get("file_template_project_id")
            if project:
                try:
                    found = glab.get(f"projects/{project}", self.hostname)
                except glab.GlabError:
                    return None, str(item.get("full_path"))
                return dict(found), str(item.get("full_path"))
            group = int(item.get("parent_id") or 0)
        return None, ""

    def _own_templates(self, folder: str) -> set[str]:
        """The names of the project's own templates in that folder."""
        try:
            asked = {"path": folder, "per_page": 100}
            found = glab.pages(self._path("repository/tree", asked), self.hostname)
        except glab.GlabError as error:
            if "404" in str(error):
                return set()
            raise
        return {
            str(item["name"]).removesuffix(".md")
            for item in found
            if item.get("type") == "blob" and str(item["name"]).endswith(".md")
        }

    def _label_fields(self, label: Label) -> dict[str, str]:
        return {"color": f"#{label.color}", "description": label.description}

    def put_label(self, label: Label) -> None:
        try:
            self._send(
                "POST", "labels", {"name": label.name, **self._label_fields(label)}
            )
        except glab.GlabError as error:
            if "409" not in str(error):
                raise
            self._send(
                "PUT", f"labels/{quote(label.name, safe='')}", self._label_fields(label)
            )

    def rename_label(self, old: str, label: Label) -> None:
        fields = {"new_name": label.name, **self._label_fields(label)}
        self._send("PUT", f"labels/{quote(old, safe='')}", fields)

    def delete_label(self, name: str) -> None:
        self._send("DELETE", f"labels/{quote(name, safe='')}")

    def carrying(
        self, name: str, *, closed: bool, change_requests: bool
    ) -> list[tuple[int, list[str], bool]]:
        state = None if closed else "opened"
        found = [
            (int(item["iid"]), [str(x) for x in item.get("labels") or []], False)
            for item in self._pages("issues", labels=name, state=state)
        ]
        if change_requests:
            found += [
                (int(item["iid"]), [str(x) for x in item.get("labels") or []], True)
                for item in self._pages("merge_requests", labels=name, state=state)
            ]
        return found

    def give_label(self, number: int, name: str, *, change_request: bool) -> None:
        kind = "merge_requests" if change_request else "issues"
        self._send("PUT", f"{kind}/{number}", {"add_labels": name})

    def has_commit(self, sha: str) -> bool:
        try:
            self._get(f"repository/commits/{sha}")
        except glab.GlabError as error:
            if "404" in str(error):
                return False
            raise
        return True

    def file(self, path: str, branch: str) -> str | None:
        raw = f"repository/files/{quote(path, safe='')}/raw"
        try:
            return glab.run([self._path(raw, {"ref": branch})], self.hostname)
        except glab.GlabError as error:
            if "404" in str(error) and "Commit Not Found" not in str(error):
                return None
            raise

    def links(self, issue_url: str | None = None) -> GitLabAddresses:
        if issue_url is None:
            return GitLabAddresses(str(self._project["web_url"]))
        return GitLabAddresses(home_of(issue_url))

    def _description_commits(self, method: str) -> set[str]:
        """A squash can also generate a merge commit, even for mandatory squashes."""
        project = self._project
        commits = set()
        if method == "squash" and DESCRIPTION in str(
            project.get("squash_commit_template")
        ):
            commits.add("squash")
        if (
            method in ("squash", "merge")
            and project.get("merge_method") != "ff"
            and DESCRIPTION in str(project.get("merge_commit_template"))
        ):
            commits.add("merge")
        return commits

    def settings(self) -> Settings:
        item = self._project
        base = "rebase" if item.get("merge_method") == "ff" else "merge"
        squash = str(item.get("squash_option") or "default_off")
        methods = {"squash"} if squash == "always" else {base}
        if squash not in ("always", "never"):
            methods.add("squash")
        return Settings(
            default_branch=str(item.get("default_branch") or ""),
            methods=frozenset(methods),
            describing=frozenset(
                name for name in methods if self._description_commits(name)
            ),
            deletes_merged=not self.fork
            and bool(item.get("remove_source_branch_after_merge")),
            preferred="squash" if squash in ("always", "default_on") else base,
        )

    def change_requests(
        self, branch: str, *, closed: bool = False
    ) -> list[ChangeRequest]:
        state = None if closed else "opened"
        found = self._pages("merge_requests", source_branch=branch, state=state)
        return [change_request_of(item, own=self._source) for item in found]

    def my_change_requests(self) -> list[ChangeRequest]:
        found = self._pages("merge_requests", scope="created_by_me", state="opened")
        return [change_request_of(item, own=self._source) for item in found]

    def head_ref(self, number: int) -> str:
        return f"refs/merge-requests/{number}/head"

    def source_url(self, request: ChangeRequest, *, ssh: bool = False) -> str:
        source = self
        if request.from_fork:
            item = self._get(f"merge_requests/{request.number}")
            project = item.get("source_project_id")
            if not project:
                return ""
            source = GitLab(str(project), self.hostname)
        elif self.fork:
            source = self._forked
        elif not ssh:
            return home_of(request.url)
        return str(source._project.get("ssh_url_to_repo" if ssh else "web_url") or "")

    def change_request(self, number: int) -> ChangeRequest:
        item = self._get(f"merge_requests/{number}")
        found = change_request_of(item, number, self._source)
        within = f"{home_of(found.url)}/-/issues/"
        closing = self._pages(f"merge_requests/{number}/closes_issues")
        notes = self._comments(f"merge_requests/{number}", found.url)
        return replace(found, closes=_numbers(closing, within), comments=notes)

    def merged_into(
        self, base: str, since: str, *, split: str | None = None
    ) -> list[ChangeRequest]:
        found = self._pages(
            "merge_requests",
            target_branch=base,
            state="merged",
            updated_after=f"{since}T00:00:00Z",
        )
        merged = []
        for item in found:
            request = change_request_of(item, own=self._source)
            if request.merged_at[:10] < since:
                continue
            within = f"{home_of(request.url)}/-/issues/"
            closing = self._pages(f"merge_requests/{request.number}/closes_issues")
            merged.append(replace(request, closes=_numbers(closing, within)))
        return merged

    def state(self, number: int) -> str:
        item = self._get(f"merge_requests/{number}")
        if not isinstance(item, dict) or str(item.get("state")) not in STATES:
            raise HostError("missing or unreadable merge request state")
        return STATES[str(item["state"])]

    def open_change_request(
        self, base: str, head: str, title: str, body: str
    ) -> ChangeRequest:
        fields: dict[str, Any] = {
            "source_branch": head,
            "target_branch": base,
            "title": f"Draft: {title}",
            "description": body,
        }
        source = self
        if self.fork:
            source = self._forked
            fields["target_project_id"] = self._project["id"]
        item = source._send("POST", "merge_requests", fields)
        return ChangeRequest(
            int(item["iid"]),
            str(item["web_url"]),
            draft=True,
            base=base,
            head=head,
            body=body,
        )

    def edit_change_request(
        self, number: int, *, title: str | None = None, body: str | None = None
    ) -> None:
        fields: dict[str, str] = {}
        if title is not None:
            draft = self._get(f"merge_requests/{number}").get("draft")
            fields["title"] = f"Draft: {title}" if draft else title
        if body is not None:
            fields["description"] = body
        if fields:
            self._send("PUT", f"merge_requests/{number}", fields)

    def mark_ready(self, number: int) -> None:
        title = str(self._get(f"merge_requests/{number}")["title"])
        self._send("PUT", f"merge_requests/{number}", {"title": DRAFT.sub("", title)})

    def behind(self, number: int) -> int:
        asked = {"include_diverged_commits_count": "true"}
        item = self._get(f"merge_requests/{number}", **asked)
        count = item.get("diverged_commits_count") if isinstance(item, dict) else None
        if type(count) is not int or count < 0:
            raise HostError(f"MR !{number}: missing or invalid diverged_commits_count")
        return count

    def merge_message(self, number: int, method: str) -> str:
        return ""

    def merged_to(self, request: ChangeRequest, address: str) -> bool:
        place = f"/-/merge_requests/{request.number}"
        url = f"{self.source_url(request)}{place}" if self.fork else request.url
        return git.hosted_destination(address, url, place)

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
        if not expected_head.strip():
            raise HostError("missing head commit, check the branch and run merge again")
        item = self._get(f"merge_requests/{number}")
        if not isinstance(item, dict):
            raise HostError("missing or unreadable merge request")
        fields: dict[str, Any] = {"squash": method == "squash", "sha": expected_head}
        if message is not None:
            commits = (
                self._description_commits(method) if from_description else {method}
            )
            if "squash" in commits:
                subject = DRAFT.sub("", str(item.get("title") or ""))
                fields["squash_commit_message"] = f"{subject}\n\n{message}"
            if "merge" in commits:
                source, target = item.get("source_branch"), item.get("target_branch")
                subject = f"Merge branch '{source}' into '{target}'"
                fields["merge_commit_message"] = f"{subject}\n\n{message}"
        pipeline = item.get("head_pipeline") or {}
        if pipeline.get("status") in RUNNING:
            fields["merge_when_pipeline_succeeds"] = True
        try:
            self._send("PUT", f"merge_requests/{number}/merge", fields)
        except glab.GlabError as error:
            if self._outdated(number):
                raise OutdatedBranch(str(error)) from None
            raise

    def _outdated(self, number: int) -> bool:
        """Whether bringing its branch up to date is what a refused merge waits for,
        asked again while GitLab computes whether the merge request can be merged."""
        item: Any = None
        with contextlib.suppress(HostError, json.JSONDecodeError):
            for delay in (0, *MERGEABLE_WAIT):
                time.sleep(delay)
                item = self._get(f"merge_requests/{number}")
                status = isinstance(item, dict) and item.get("detailed_merge_status")
                if status not in COMPUTING:
                    break
        return isinstance(item, dict) and (
            item.get("has_conflicts") is True
            or item.get("detailed_merge_status") in OUTDATED
        )

    def comment(self, number: int, body: str) -> str:
        url = f"{self._project['web_url']}/-/merge_requests/{number}"
        note = self._send("POST", f"merge_requests/{number}/notes", {"body": body})
        return f"{url}#note_{note['id']}"

    def _note(self, comment: Comment) -> str:
        found = NOTE.search(comment.url)
        if not found:
            raise HostError(f"{comment.url} is no comment of {self.name}")
        kind, number, note = found.groups()
        return f"{kind}/{number}/notes/{note}"

    def edit_comment(self, comment: Comment, body: str) -> None:
        self._send("PUT", self._note(comment), {"body": body})

    def delete_comment(self, comment: Comment) -> None:
        self._send("DELETE", self._note(comment))

    def _on_last_commit(
        self, number: int, item: dict[str, Any], pipeline: dict[str, Any]
    ) -> bool:
        """Whether the pipeline ran on the merge request's last commit, or on a merge
        commit of it (merged results, merge trains that keep the commit): one whose
        parents it is among. A train that rebases or squashes it, or a merge commit
        that cannot be read, is not that commit's."""
        head = item.get("sha")
        if not head or pipeline.get("sha") == head:
            return bool(head)
        merged = (
            f"refs/merge-requests/{number}/merge",
            f"refs/merge-requests/{number}/train",
        )
        if pipeline.get("ref") not in merged:
            return False
        try:
            commit = self._get(f"repository/commits/{pipeline.get('sha')}")
        except glab.GlabError:
            return False
        return head in (commit.get("parent_ids") or [])

    def checks(self, number: int) -> list[Check] | None:
        item = self._get(f"merge_requests/{number}")
        pipeline = item.get("head_pipeline") or {}
        if not pipeline:
            return []
        project = pipeline.get("project_id")
        owner = GitLab(str(project), self.hostname) if project else self
        if not owner._on_last_commit(number, item, pipeline):
            return None
        held = pipeline.get("status") == "manual"
        path = f"pipelines/{pipeline['id']}"
        jobs = owner._pages(f"{path}/jobs")
        bridges = owner._pages(f"{path}/bridges")
        checks = [
            Check(
                str(job["name"]),
                _state(_downstream(job), held and not job.get("downstream_pipeline")),
                str(job.get("web_url") or ""),
            )
            for job in [*jobs, *bridges]
        ]
        state = _state(pipeline, held=False)
        if not checks or (state == FAILED and all(c.state != FAILED for c in checks)):
            url = str(pipeline.get("web_url") or "")
            checks.append(Check("pipeline", state, url))
        return checks


class GitLabGroup(GitLab):
    """The labels of a GitLab group, which its projects and subgroups get."""

    def __init__(self, group: str, hostname: str) -> None:
        super().__init__(group, hostname)
        self.base = f"groups/{quote(group, safe='')}"
        self._carried: dict[tuple[int, bool], tuple[int, int]] = {}

    def labels(self) -> list[Label]:
        found = self._pages("labels", include_ancestor_groups="false")
        return [label_of(item) for item in found]

    def inherited_labels(self) -> list[Label]:
        own = {
            item["id"]
            for item in self._pages("labels", include_ancestor_groups="false")
        }
        found = self._pages("labels", include_ancestor_groups="true")
        return [label_of(item) for item in found if item["id"] not in own]

    def carrying(
        self, name: str, *, closed: bool, change_requests: bool
    ) -> list[tuple[int, list[str], bool]]:
        """The issues and merge requests of the group's projects that carry the label,
        each by its id across the instance, as `give_label` takes it. Refused when an
        archived project has some: they could not get another label, and deleting this
        one would leave them without either."""
        state = None if closed else "opened"
        kinds = [("issues", False)] + (
            [("merge_requests", True)] if change_requests else []
        )
        archived = {
            int(x["id"]) for x in self._group_projects(self.project, archived="true")
        }
        found = []
        frozen = 0
        for kind, change_request in kinds:
            listed = self._pages(
                kind, labels=name, state=state, scope="all", non_archived="false"
            )
            for item in listed:
                if int(item["project_id"]) in archived:
                    frozen += 1
                    continue
                where = (int(item["project_id"]), int(item["iid"]))
                self._carried[(int(item["id"]), change_request)] = where
                labels = [str(x) for x in item.get("labels") or []]
                found.append((int(item["id"]), labels, change_request))
        if frozen:
            raise HostError(
                f"{self.project}'s label {name} is on {frozen} issue(s) or merge "
                f"request(s) of archived projects, which cannot get another label: "
                f"unarchive them, or merge {name} by hand on the group's labels page"
            )
        return found

    def give_label(self, number: int, name: str, *, change_request: bool) -> None:
        project, iid = self._carried[(number, change_request)]
        kind = "merge_requests" if change_request else "issues"
        glab.send(
            "PUT",
            f"projects/{project}/{kind}/{iid}",
            self.hostname,
            {"add_labels": name},
        )
