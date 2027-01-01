"""The port to the git host: its tests, written once against the port and run against
each adapter, and what keeps the rest of pacenotes out of any host's own words."""

from __future__ import annotations

import inspect
import json
import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import parse_qs, quote, unquote, urlsplit

import pytest

from pacenotes import git, github, gitlab, host, hosts, proof, store
from pacenotes.cli import main
from pacenotes.host import (
    CHANGE_REQUESTS,
    COMMENT,
    DISCUSSIONS,
    THREAD,
    TOPICS,
    WAITS_ON,
    Check,
    Host,
    HostError,
    Inheritance,
    InheritedTemplate,
    OutdatedBranch,
    Remark,
    Settings,
)
from pacenotes.issues import Comment
from pacenotes.links import unlinked
from pacenotes.schema import Label
from tests import files_repo
from tests.conftest import FakeGh, FakeGit, FakeGlab

SOURCE = Path(github.__file__).parent
ADAPTERS = {"github.py", "gh.py", "gitlab.py", "glab.py", "files.py"}
HOST_WORDS = re.compile(
    r"\bgh\.|from pacenotes import [^\n]*\bgh\b|pacenotes\.gh\b|`gh "
    r"|blockedBy|closedBy|stateReason|createdAt|closedAt|viewerDidAuthor"
    r"|nameWithOwner|headRefName|baseRefName|isCrossRepository|isDraft|mergedAt"
    r"|closingIssuesReferences|viewerMergeBodyText|graphql|\"default_branch\""
    r"|allow_\w+_merge|merge_commit_message|delete_branch_on_merge|PR_BODY"
    r"|/blob/|/issues/|work_items|/pull/|/commit/|#L\d|actions/runs|issuecomment"
    r"|\bglab\b|/-/|merge_requests|source_branch|target_branch|squash_option"
    r"|merge_method|closes_issues|web_url|\biid\b|#note_|head_pipeline"
)
# A closing line names an issue by its link, in the forms the hosts write it.
CLOSING_LINK = "https?://[^\\s,]+/(?:issues|-/work_items)/\\d+"
SHA = "a" * 40
HEAD_SHA = "c" * 40


SINCE = "2026-02-01"


class World(Protocol):
    """What a host holds, set in the port's words, and what was written to it."""

    def host(self) -> Host: ...

    def issue(
        self,
        number: int,
        *,
        title: str = "",
        labels: Sequence[Label] = (),
        body: str = "",
        state: str = "open",
        waits_on: Sequence[tuple[int, str]] = (),
        closed_by: Sequence[int] = (),
        comments: Sequence[Comment] = (),
    ) -> None: ...

    def labels(self, *labels: Label) -> None: ...

    def number_opened(self) -> int:
        """The number the next issue opened gets."""
        ...

    def owner_labels(self, *labels: Label) -> list[Label]:
        """The owner has these labels: those the repository inherits of them."""
        ...

    def inherits(self, issue: str, change_request: str) -> Inheritance:
        """The owner has a feature template and a change request template of these
        texts, the repository one of its own: what it inherits."""
        ...

    def inherits_unreadable(self) -> None: ...

    def carrying(self, name: str, *issues: tuple[int, list[str]]) -> None: ...

    def commit(self, sha: str, there: bool) -> None: ...

    def file(self, path: str, branch: str, text: str) -> None:
        """The repository has that file on that branch, and no other one there."""
        ...

    def run_link(self) -> str: ...

    def settings(self, settings: Settings) -> None: ...

    def change_request(
        self,
        number: int,
        *,
        head: str,
        state: str = "open",
        draft: bool = False,
        merged_at: str = "",
        from_fork: bool = False,
        body: str = "",
        closes: Sequence[int] = (),
        comments: Sequence[tuple[str, str, bool]] = (),
        base: str = "develop",
        merge_commit: str = "",
    ) -> None:
        """The change request, closing these issues of the repository and one of
        another, with these comments: author, body, whether the user's. Merged, the
        host lists it among those merged into its base since `SINCE` when it was merged
        then, with that commit of its merge."""
        ...

    def merge_text(self, text: str) -> str:
        """Has the host write that text in a merge commit: what it gives of it."""
        ...

    def checks(self, number: int, *checks: Check) -> None:
        """The checks of the change request's last commit."""
        ...

    def behind(self, number: int, lacking: int) -> None:
        """The change request's branch lacks that many commits of its base."""
        ...

    def discussion(self, number: int, *remarks: Remark) -> None:
        """The user's own open change request, the only thing they follow, with what
        was said there: each remark of a review thread in one of its own, unresolved."""
        ...

    def replies(self, number: int) -> Callable[[], list[str]]:
        """Takes replies on the change request: gives those sent, in their order."""
        ...

    def ran_before(self, number: int) -> None:
        """A CI ran on an earlier commit of the change request, none on its last."""
        ...

    def written(self) -> list[tuple[Any, ...]]: ...


class GitHubWorld:
    URL = "https://github.com/o/r"

    def __init__(self, fake: FakeGh) -> None:
        self.fake = fake
        self.items: dict[int, dict[str, Any]] = {}
        self.pulls: dict[int, dict[str, Any]] = {}
        self.comment_urls: dict[str, str] = {}
        for prefix in (
            ("issue", "edit"),
            ("label", "create"),
            ("label", "edit"),
            ("label", "delete"),
            ("pr", "edit"),
            ("pr", "ready"),
            ("pr", "close"),
            ("pr", "merge"),
            ("api",),
        ):
            fake.on(*prefix)

    def host(self) -> Host:
        return github.GitHub("o/r")

    def issue(
        self,
        number: int,
        *,
        title: str = "",
        labels: Sequence[Label] = (),
        body: str = "",
        state: str = "open",
        waits_on: Sequence[tuple[int, str]] = (),
        closed_by: Sequence[int] = (),
        comments: Sequence[Comment] = (),
    ) -> None:
        item = {
            "number": number,
            "title": title,
            "labels": [vars(label) for label in labels],
            "body": body,
            "state": state.upper(),
            "url": f"{self.URL}/issues/{number}",
            "createdAt": "2026-01-01T00:00:00Z",
            "blockedBy": {
                "nodes": [
                    {
                        "number": other,
                        "state": other_state.upper(),
                        "url": f"{self.URL}/issues/{other}",
                    }
                    for other, other_state in waits_on
                ]
            },
            "closedByPullRequestsReferences": [
                {"number": pull, "url": f"{self.URL}/pull/{pull}"} for pull in closed_by
            ],
            "comments": [
                {
                    "author": {"login": comment.author},
                    "createdAt": comment.created_at,
                    "body": comment.body,
                    "url": comment.url,
                    "viewerDidAuthor": comment.own,
                }
                for comment in comments
            ],
        }
        self.items[number] = item
        self.fake.on("issue", "view", str(number), returns=item)
        self.fake.on(
            "issue",
            "list",
            returns=sorted(self.items.values(), key=lambda item: -int(item["number"])),
        )
        self.fake.on("issue", "create", returns=f"{self.URL}/issues/{number}\n")

    def number_opened(self) -> int:
        return max(self.items)

    def labels(self, *labels: Label) -> None:
        self.fake.on("label", "list", returns=[vars(label) for label in labels])

    def owner_labels(self, *labels: Label) -> list[Label]:
        return []

    def inherits(self, issue: str, change_request: str) -> Inheritance:
        source = "repos/o/.github"
        files = {
            ".github/ISSUE_TEMPLATE/feature.md": issue,
            "docs/PULL_REQUEST_TEMPLATE.md": change_request,
        }
        self.fake.on("api", source, returns={"default_branch": "main"})
        tree = [{"path": path, "type": "blob"} for path in [*files, "README.md"]]
        trees = f"{source}/git/trees/main?recursive=1"
        self.fake.on("api", trees, returns={"tree": tree})
        for path, text in files.items():
            contents = f"{source}/contents/{path}?ref=main"
            self.fake.on("api", "-H", github.RAW, contents, returns=text)
        return Inheritance(
            "o/.github",
            tuple(
                InheritedTemplate(path, text, path.startswith("docs"))
                for path, text in files.items()
            ),
        )

    def inherits_unreadable(self) -> None:
        self.fake.on("api", "repos/o/.github", fails="gh: Not Found (HTTP 404)")

    def carrying(self, name: str, *issues: tuple[int, list[str]]) -> None:
        lines = "".join(
            f'{{"number": {n}, "labels": {list(names)!r}, "pull": false}}\n'.replace(
                "'", '"'
            )
            for n, names in issues
        )
        for state in ("open", "all"):
            path = f"repos/o/r/issues?labels={name}&state={state}&per_page=100"
            self.fake.on("api", path, returns=lines)

    def commit(self, sha: str, there: bool) -> None:
        path = f"repos/o/r/commits/{sha}"
        if there:
            self.fake.on("api", path, returns="")
        else:
            self.fake.on("api", path, fails="gh: Not Found (HTTP 404)")

    def run_link(self) -> str:
        return f"{self.URL}/actions/runs/123"

    def settings(self, settings: Settings) -> None:
        describing = {
            key: "PR_BODY" if method in settings.describing else "COMMIT_MESSAGES"
            for method, key in (
                ("squash", "squash_merge_commit_message"),
                ("merge", "merge_commit_message"),
            )
        }
        item = {
            "default_branch": settings.default_branch,
            "allow_squash_merge": "squash" in settings.methods,
            "allow_rebase_merge": "rebase" in settings.methods,
            "allow_merge_commit": "merge" in settings.methods,
            "delete_branch_on_merge": settings.deletes_merged,
            **describing,
        }
        self.fake.on("api", "repos/o/r", returns=item)

    def change_request(
        self,
        number: int,
        *,
        head: str,
        state: str = "open",
        draft: bool = False,
        merged_at: str = "",
        from_fork: bool = False,
        body: str = "",
        closes: Sequence[int] = (),
        comments: Sequence[tuple[str, str, bool]] = (),
        base: str = "develop",
        merge_commit: str = "",
    ) -> None:
        url = f"{self.URL}/pull/{number}"
        notes = []
        for index, (author, text, own) in enumerate(comments, start=number * 100):
            self.comment_urls[str(index)] = f"{url}#issuecomment-{index}"
            notes.append(
                {
                    "author": {"login": author},
                    "createdAt": "2026-01-01T00:00:00Z",
                    "body": text,
                    "url": f"{url}#issuecomment-{index}",
                    "viewerDidAuthor": own,
                }
            )
        item = {
            "id": f"PR_{number}",
            "number": number,
            "url": url,
            "state": state.upper(),
            "isDraft": draft,
            "mergedAt": merged_at or None,
            "baseRefName": base,
            "headRefName": head,
            "headRefOid": f"{number:c>40}",
            "mergeCommit": {"oid": merge_commit} if merge_commit else None,
            "isCrossRepository": from_fork,
            "body": body,
            "comments": notes,
            "closingIssuesReferences": [
                {"number": n, "url": f"{self.URL}/issues/{n}"} for n in closes
            ]
            + [{"number": 99, "url": "https://github.com/other/r/issues/99"}],
        }
        self.pulls[number] = item
        self.fake.on("pr", "view", str(number), returns=item)
        for listed in ("open", "all"):
            found = [
                p
                for p in self.pulls.values()
                if p["headRefName"] == head
                and (listed == "all" or p["state"] == "OPEN")
            ]
            self.fake.on("pr", "list", "--head", head, "--state", listed, returns=found)
        yours = [p for p in self.pulls.values() if p["state"] == "OPEN"]
        asked = ("--author", "@me", "--state", "open")
        self.fake.on("pr", "list", *asked, returns=yours)
        merged = [
            p
            for p in self.pulls.values()
            if p["baseRefName"] == base
            and p["state"] == "MERGED"
            and (p["mergedAt"] or "") >= SINCE
        ]
        self.fake.on(
            "pr",
            "list",
            "--base",
            base,
            "--state",
            "merged",
            "--search",
            f"merged:>={SINCE}",
            returns=merged,
        )
        self.fake.on("pr", "create", returns=f"{url}\n")
        self.fake.on("pr", "comment", returns=f"{url}#issuecomment-1\n")

    def merge_text(self, text: str) -> str:
        answer = {"data": {"node": {"viewerMergeBodyText": text}}}
        self.fake.on("api", "graphql", returns=answer)
        return text.replace("\r\n", "\n")

    def checks(self, number: int, *checks: Check) -> None:
        buckets = {"passed": "pass", "failed": "fail", "skipped": "skipping"}
        found = [
            {"name": c.name, "bucket": buckets.get(c.state, "pending"), "link": c.url}
            for c in checks
        ]
        if found:
            self.fake.on("pr", "checks", str(number), returns=found)
        else:
            self.fake.on("pr", "checks", str(number), fails="no checks reported")
            self.earlier_checks(None)

    def file(self, path: str, branch: str, text: str) -> None:
        there = f"repos/o/r/contents/{path}?ref={branch.replace('/', '%2F')}"
        self.fake.on("api", there, returns=text)
        other = f"repos/o/r/contents/other.yaml?ref={branch.replace('/', '%2F')}"
        self.fake.on("api", other, fails="gh: Not Found (HTTP 404)")
        gone = f"repos/o/r/contents/{path}?ref=gone"
        no_branch = "gh: No commit found for the ref gone (HTTP 404)"
        self.fake.on("api", gone, fails=no_branch)

    def behind(self, number: int, lacking: int) -> None:
        path = f"repos/o/r/compare/develop...{self.pulls[number]['headRefOid']}"
        self.fake.on("api", path, "--jq", ".behind_by", returns=f"{lacking}\n")

    def ran_before(self, number: int) -> None:
        self.fake.on("pr", "checks", str(number), fails="no checks reported")
        self.earlier_checks("SUCCESS", None)

    def earlier_checks(
        self,
        *rollups: str | None,
        before: str = "",
        previous: str | None = None,
        total: int | None = None,
        tip: str = "tip",
    ) -> None:
        nodes = [
            {
                "commit": {
                    "oid": f"{before}-{n}",
                    "statusCheckRollup": r and {"state": r},
                }
            }
            for n, r in enumerate(rollups)
        ]
        info = {"hasPreviousPage": previous is not None, "startCursor": previous}
        pull = {
            "headRefOid": tip,
            "commits": {
                "nodes": nodes,
                "pageInfo": info,
                "totalCount": len(nodes) if total is None else total,
            },
        }
        query = ["api", "graphql", "-f", f"query={github.EARLIER_CHECKS}"]
        if before:
            query += ["-f", f"before={before}"]
        self.fake.on(*query, returns={"data": {"repository": {"pullRequest": pull}}})

    def written(self) -> list[tuple[Any, ...]]:
        found: list[tuple[Any, ...]] = []
        bodies = iter(self.fake.body_files)
        for call in self.fake.calls:
            match call:
                case ["issue", "edit", number, "--body-file", _, *_]:
                    found.append(("body", int(number), next(bodies)))
                case ["issue", "edit", number, option, names, *_]:
                    sign = "+" if option.startswith("--add") else "-"
                    what = "label" if option.endswith("label") else "wait"
                    found.append((what, int(number), sign, names.split(",")))
                case ["issue", "create", "--title", title, "--body-file", _, *rest]:
                    labels = rest[1].split(",") if rest[:1] == ["--label"] else []
                    found.append(("open", title, labels, next(bodies)))
                case ["label", "create", name, "--color", color, _, text, *_]:
                    found.append(("put", Label(name, color, text)))
                case ["label", "edit", old, "--name", name, _, color, _, text, *_]:
                    found.append(("rename", old, Label(name, color, text)))
                case ["label", "delete", name, *_]:
                    found.append(("delete", name))
                case ["api", path, "-f", given, *_] if path.endswith("/labels"):
                    number = int(path.split("/")[-2])
                    found.append(("label", number, "+", [given.split("=", 1)[1]]))
                case ["pr", "create", "--draft", "--base", base, "--head", head, *rest]:
                    title = rest[rest.index("--title") + 1]
                    found.append(("open change", base, head, title, next(bodies)))
                case ["pr", "edit", number, *rest]:
                    title = (
                        rest[rest.index("--title") + 1] if "--title" in rest else None
                    )
                    body = next(bodies) if "--body-file" in rest else None
                    found.append(("edit change", int(number), title, body))
                case ["pr", "close", number, *_]:
                    found.append(("close change", int(number)))
                case ["pr", "ready", number, *_]:
                    found.append(("ready", int(number)))
                case ["pr", "merge", number, method, *rest]:
                    message = next(bodies) if "--body-file" in rest else None
                    found.append(("merge", int(number), method[2:], message))
                case ["pr", "comment", number, *_]:
                    found.append(("comment", int(number), next(bodies)))
                case ["api", path, "-X", "PATCH", *_]:
                    where = self.comment_urls[path.rsplit("/", 1)[-1]]
                    found.append(("edit comment", where, next(bodies)))
                case ["api", path, "-X", "DELETE", *_]:
                    where = self.comment_urls[path.rsplit("/", 1)[-1]]
                    found.append(("delete comment", where))
        return found

    def _graphql(self, query: str, data: dict[str, Any]) -> None:
        asked = ("api", "graphql", "-f", f"query={query}")
        self.fake.on(*asked, returns={"data": data})

    def discussion(self, number: int, *remarks: Remark) -> None:
        def page(nodes: list[Any]) -> dict[str, Any]:
            return {"nodes": nodes, "pageInfo": {"hasNextPage": False, "endCursor": ""}}

        def node(remark: Remark) -> dict[str, Any]:
            return {
                "id": remark.url,
                "url": remark.url,
                "body": remark.body,
                "createdAt": remark.at,
                "viewerDidAuthor": remark.own,
                "author": {"login": remark.author},
                "authorAssociation": "MEMBER" if remark.maintainer else "NONE",
                "reactionGroups": [{"viewerHasReacted": remark.reacted}],
            }

        def thread(remark: Remark) -> dict[str, Any]:
            said = {"nodes": [node(remark)]}
            return {"id": f"T{remark.url}", "isResolved": False, "comments": said}

        self._graphql(github.UPSTREAM_NOW, {"repository": {"nameWithOwner": "o/r"}})
        found = [{"__typename": "PullRequest", "number": number}]
        self._graphql(github.SEARCH, {"search": {"count": 1, **page(found)}})
        item = {
            "__typename": "PullRequest",
            "title": "Trips",
            "url": f"{self.URL}/pull/{number}",
            "state": "OPEN",
            "closedAt": None,
            "viewerDidAuthor": True,
            "mergeable": "MERGEABLE",
            "comments": page([node(r) for r in remarks if r.kind == COMMENT]),
            "reviews": page([]),
            "reviewThreads": page([thread(r) for r in remarks if r.kind == THREAD]),
        }
        repository = {"issueOrPullRequest": item}
        data = {"viewer": {"login": "me"}, "repository": repository}
        self._graphql(github.DISCUSSION, data)

    def replies(self, number: int) -> Callable[[], list[str]]:
        self._graphql(github.UPSTREAM_NOW, {"repository": {"nameWithOwner": "o/r"}})
        about = {"pull_request": {"url": "x"}, "html_url": "https://h/1"}
        self.fake.on("api", f"repos/o/r/issues/{number}", returns=about)
        self.fake.on("api", f"repos/o/r/issues/{number}/comments", returns=about)
        pull = {"number": number, "repository": {"nameWithOwner": "o/r"}}
        self._graphql(github.THREAD_OF, {"node": {"pullRequest": pull}})
        comment = {"url": "https://h/2", "state": "SUBMITTED"}
        answer = {"addPullRequestReviewThreadReply": {"comment": comment}}
        self._graphql(github.REPLY, answer)
        return lambda: self.fake.body_files


class GitLabWorld:
    URL = "https://gitlab.com/o/r"
    BASE = "projects/o%2Fr"
    USER = 1

    def __init__(self, fake: FakeGlab, shown_as: str = "issues") -> None:
        """`shown_as`: what the address of an issue names it, `work_items` too."""
        self.fake = fake
        self.shown_as = shown_as
        self.items: dict[int, dict[str, Any]] = {}
        self.requests: dict[int, dict[str, Any]] = {}
        self.project: dict[str, Any] = {
            "web_url": self.URL,
            "default_branch": "main",
            "merge_method": "ff",
            "squash_option": "default_off",
        }
        fake.on("GET", self.BASE, returns=self.project)
        fake.on("GET", "user", returns={"id": self.USER})
        for listed in ("issues", "merge_requests", "labels"):
            fake.on("GET", f"{self.BASE}/{listed}", returns=[])
        for method in ("PUT", "DELETE"):
            fake.on(method, self.BASE, returns={})
        fake.on("POST", f"{self.BASE}/labels", returns={})
        fake.on("POST", f"{self.BASE}/merge_requests", returns={})

    def host(self) -> Host:
        return gitlab.GitLab("o/r", "gitlab.com")

    def _notes(self, url: str, comments: Sequence[tuple[str, str, str, bool]]) -> list:
        notes = [
            {
                "id": index,
                "author": {"username": author, "id": self.USER if own else 2},
                "created_at": created_at,
                "body": body,
                "system": False,
            }
            for index, (author, created_at, body, own) in enumerate(comments, 1)
        ]
        system = {"id": 99, "author": {}, "body": "changed", "system": True}
        return [*notes, system]

    def issue(
        self,
        number: int,
        *,
        title: str = "",
        labels: Sequence[Label] = (),
        body: str = "",
        state: str = "open",
        waits_on: Sequence[tuple[int, str]] = (),
        closed_by: Sequence[int] = (),
        comments: Sequence[Comment] = (),
    ) -> None:
        url = f"{self.URL}/-/{self.shown_as}/{number}"
        item = {
            "iid": number,
            "title": title,
            "labels": [
                {"name": x.name, "color": f"#{x.color}", "description": x.description}
                for x in labels
            ],
            "description": body,
            "state": "opened" if state == "open" else "closed",
            "web_url": url,
            "created_at": "2026-01-01T00:00:00Z",
        }
        self.items[number] = item
        path = f"{self.BASE}/issues"
        self.fake.on("GET", f"{path}?iids%5B%5D={number}", returns=[item])
        closing = [
            {"iid": n, "web_url": f"{self.URL}/-/merge_requests/{n}"} for n in closed_by
        ]
        other = {"iid": 98, "web_url": "https://gitlab.com/x/y/-/merge_requests/98"}
        self.fake.on("GET", f"{path}/{number}/closed_by", returns=[*closing, other])
        shown = [(c.author, c.created_at, c.body, c.own) for c in comments]
        self.fake.on("GET", f"{path}/{number}/notes", returns=self._notes(url, shown))
        self.fake.on("GET", path, returns=self._listed)
        self.fake.on("POST", path, returns={"iid": number, "web_url": url})

    def _listed(self, path: str) -> list[dict[str, Any]]:
        query = parse_qs(urlsplit(path).query)
        found = sorted(self.items.values(), key=lambda item: -int(item["iid"]))
        if (query.get("state") or [""])[0] == "opened":
            found = [item for item in found if item["state"] == "opened"]
        page = int((query.get("page") or ["1"])[0])
        size = int((query.get("per_page") or ["20"])[0])
        return found[(page - 1) * size : page * size]

    def number_opened(self) -> int:
        return max(self.items)

    def labels(self, *labels: Label) -> None:
        listed = [
            {"name": x.name, "color": f"#{x.color}", "description": x.description}
            for x in labels
        ]
        self.fake.on("GET", f"{self.BASE}/labels", returns=listed)

    def owner_labels(self, *labels: Label) -> list[Label]:
        mine = {"name": "area:ui", "color": "#000000", "is_project_label": True}
        listed = [
            {
                "name": x.name,
                "color": f"#{x.color}",
                "description": x.description,
                "is_project_label": False,
            }
            for x in labels
        ]
        path = f"{self.BASE}/labels?per_page=100&include_ancestor_groups=true"
        self.fake.on("GET", path, returns=[mine, *listed])
        return list(labels)

    def inherits(self, issue: str, change_request: str) -> Inheritance:
        self.project["namespace"] = {"id": 5, "kind": "group", "full_path": "o"}
        self.fake.on("GET", "groups/5", returns={"parent_id": 4})
        self.fake.on("GET", "groups/4", returns={"file_template_project_id": 9})
        self.fake.on("GET", "projects/9", returns={"path_with_namespace": "o/t"})
        templates = f"{self.BASE}/templates"
        listed = [{"key": "feature"}, {"key": "bug"}]
        self.fake.on("GET", f"{templates}/issues", returns=listed)
        self.fake.on("GET", f"{templates}/merge_requests", returns=[{"key": "Default"}])
        for path, text in (
            ("issues/feature", issue),
            ("merge_requests/Default", change_request),
        ):
            self.fake.on("GET", f"{templates}/{path}", returns={"content": text})
        tree = f"{self.BASE}/repository/tree"
        self.fake.on("GET", tree, fails="404 Tree Not Found")
        own = [{"name": "bug.md", "type": "blob"}, {"name": "x", "type": "tree"}]
        issues = f"{tree}?path=.gitlab%2Fissue_templates&per_page=100"
        self.fake.on("GET", issues, returns=own)
        return Inheritance(
            "o/t",
            (
                InheritedTemplate(".gitlab/issue_templates/feature.md", issue),
                InheritedTemplate(
                    ".gitlab/merge_request_templates/Default.md", change_request, True
                ),
            ),
        )

    def inherits_unreadable(self) -> None:
        self.project["namespace"] = {"id": 5, "kind": "group"}
        self.fake.on("GET", "groups/5", fails="404 Group Not Found")

    def carrying(self, name: str, *issues: tuple[int, list[str]]) -> None:
        found = [{"iid": n, "labels": names} for n, names in issues]
        for kind, answer in (("issues", found), ("merge_requests", [])):
            path = f"{self.BASE}/{kind}?per_page=100&labels={name}"
            self.fake.on("GET", path, returns=answer)

    def commit(self, sha: str, there: bool) -> None:
        path = f"{self.BASE}/repository/commits/{sha}"
        if there:
            self.fake.on("GET", path, returns={"id": sha})
        else:
            self.fake.on("GET", path, fails="404 Not Found")

    def run_link(self) -> str:
        return f"{self.URL}/-/pipelines/123"

    def settings(self, settings: Settings) -> None:
        methods = settings.methods
        squash = (
            "always"
            if methods == {"squash"}
            else "default_off"
            if "squash" in methods
            else "never"
        )
        template = "%{title}\n\n%{description}"
        self.project.update(
            {
                "default_branch": settings.default_branch,
                "merge_method": "ff" if "rebase" in methods else "merge",
                "squash_option": squash,
                "remove_source_branch_after_merge": settings.deletes_merged,
                "squash_commit_template": template
                if "squash" in settings.describing
                else None,
                "merge_commit_template": template
                if "merge" in settings.describing
                else None,
            }
        )

    def change_request(
        self,
        number: int,
        *,
        head: str,
        state: str = "open",
        draft: bool = False,
        merged_at: str = "",
        from_fork: bool = False,
        body: str = "",
        closes: Sequence[int] = (),
        comments: Sequence[tuple[str, str, bool]] = (),
        base: str = "develop",
        merge_commit: str = "",
    ) -> None:
        url = f"{self.URL}/-/merge_requests/{number}"
        item = {
            "iid": number,
            "web_url": url,
            "title": "Draft: Trips" if draft else "Trips",
            "state": "opened" if state == "open" else state,
            "draft": draft,
            "merged_at": merged_at or None,
            "target_branch": base,
            "source_branch": head,
            "merge_commit_sha": merge_commit or None,
            "source_project_id": 2 if from_fork else 1,
            "target_project_id": 1,
            "description": body,
            "sha": HEAD_SHA,
            "head_pipeline": None,
        }
        self.requests[number] = item
        path = f"{self.BASE}/merge_requests"
        self.fake.on("GET", f"{path}/{number}", returns=item)
        issues = [
            {"iid": n, "web_url": f"{self.URL}/-/{self.shown_as}/{n}"} for n in closes
        ]
        others = [
            {"iid": 99, "web_url": f"https://gitlab.com/{home}/-/{self.shown_as}/99"}
            for home in ("x/y", "o/r/deeper", "groups/o")
        ]
        self.fake.on(
            "GET", f"{path}/{number}/closes_issues", returns=[*issues, *others]
        )
        shown = [(a, "2026-01-01T00:00:00Z", b, own) for a, b, own in comments]
        self.fake.on("GET", f"{path}/{number}/notes", returns=self._notes(url, shown))
        listed = f"{path}?per_page=100&source_branch={head}"
        mine = [r for r in self.requests.values() if r["source_branch"] == head]
        opened = [r for r in mine if r["state"] == "opened"]
        self.fake.on("GET", listed, returns=mine)
        yours = [r for r in self.requests.values() if r["state"] == "opened"]
        asked = f"{path}?per_page=100&scope=created_by_me&state=opened"
        self.fake.on("GET", asked, returns=yours)
        self.fake.on("GET", f"{listed}&state=opened", returns=opened)
        since = quote(f"{SINCE}T00:00:00Z")
        merged = f"{path}?per_page=100&target_branch={base}&state=merged"
        self.fake.on(
            "GET",
            f"{merged}&updated_after={since}",
            returns=[
                r
                for r in self.requests.values()
                if r["target_branch"] == base and r["state"] == "merged"
            ],
        )
        self.fake.on("POST", path, returns={"iid": number, "web_url": url})
        self.fake.on("POST", f"{path}/{number}/notes", returns={"id": 7})

    def merge_text(self, text: str) -> str:
        return ""

    def checks(self, number: int, *checks: Check) -> None:
        statuses = {"passed": "success", "failed": "failed", "skipped": "skipped"}
        item = self.requests[number]
        pipeline = number * 10
        item["head_pipeline"] = (
            {"id": pipeline, "status": "running", "sha": HEAD_SHA} if checks else None
        )
        jobs = [
            {
                "name": c.name,
                "status": statuses.get(c.state, "running"),
                "web_url": c.url,
            }
            for c in checks
        ]
        jobs.append(
            {"name": "lint", "status": "failed", "allow_failure": True, "web_url": ""}
        )
        self.fake.on("GET", f"{self.BASE}/merge_requests/{number}", returns=item)
        self.fake.on("GET", f"{self.BASE}/pipelines/{pipeline}/jobs", returns=jobs)
        self.fake.on("GET", f"{self.BASE}/pipelines/{pipeline}/bridges", returns=[])

    def file(self, path: str, branch: str, text: str) -> None:
        raw = f"{self.BASE}/repository/files/{path.replace('/', '%2F')}/raw"
        ref = branch.replace("/", "%2F")
        self.fake.on("GET", f"{raw}?ref={ref}", returns=text)
        other = f"{self.BASE}/repository/files/other.yaml/raw?ref={ref}"
        self.fake.on("GET", other, fails="glab: 404 File Not Found (HTTP 404)")
        no_branch = "glab: 404 Commit Not Found (HTTP 404)"
        self.fake.on("GET", f"{raw}?ref=gone", fails=no_branch)

    def behind(self, number: int, lacking: int) -> None:
        item = {**self.requests[number], "diverged_commits_count": lacking}
        asked = "include_diverged_commits_count=true"
        path = f"{self.BASE}/merge_requests/{number}?{asked}"
        self.fake.on("GET", path, returns=item)

    def ran_before(self, number: int) -> None:
        self.checks(number, Check("tests", "passed"))
        self.requests[number]["head_pipeline"]["sha"] = SHA

    def written(self) -> list[tuple[Any, ...]]:
        found: list[tuple[Any, ...]] = []
        for method, path, sent in self.fake.calls:
            if method == "GET":
                continue
            where = path.removeprefix(f"{self.BASE}/")
            parts = where.split("/")
            sent = sent or {}
            match method, parts:
                case "PUT", ["issues" | "merge_requests", number] if (
                    "add_labels" in sent or "remove_labels" in sent
                ):
                    sign = "+" if "add_labels" in sent else "-"
                    names = sent.get("add_labels") or sent["remove_labels"]
                    found.append(("label", int(number), sign, names.split(",")))
                case "PUT", ["issues", number]:
                    found.append(("body", int(number), sent["description"]))
                case "POST", ["issues"]:
                    labels = sent["labels"].split(",") if sent["labels"] else []
                    found.append(("open", sent["title"], labels, sent["description"]))
                case "POST", ["labels"]:
                    look = (sent["color"].lstrip("#"), sent["description"])
                    found.append(("put", Label(sent["name"], *look)))
                case "PUT", ["labels", old]:
                    look = (sent["color"].lstrip("#"), sent["description"])
                    found.append(
                        ("rename", unquote(old), Label(sent["new_name"], *look))
                    )
                case "DELETE", ["labels", name]:
                    found.append(("delete", unquote(name)))
                case "POST", ["merge_requests"]:
                    title = sent["title"].removeprefix("Draft: ")
                    base, head = sent["target_branch"], sent["source_branch"]
                    found.append(
                        ("open change", base, head, title, sent["description"])
                    )
                case "PUT", ["merge_requests", number, "merge"]:
                    squash = "squash" if sent["squash"] else None
                    kind = squash or self._base()
                    message = sent.get(f"{kind}_commit_message") or sent.get(
                        "merge_commit_message"
                    )
                    body = message.split("\n\n", 1)[1] if message else None
                    found.append(("merge", int(number), kind, body))
                case "PUT", ["merge_requests", number] if sent == {
                    "title": self.requests[int(number)]["title"].removeprefix("Draft: ")
                }:
                    found.append(("ready", int(number)))
                case "PUT", ["merge_requests", number] if sent == {
                    "state_event": "close"
                }:
                    found.append(("close change", int(number)))
                case "PUT", ["merge_requests", number]:
                    title = sent.get("title")
                    found.append(
                        ("edit change", int(number), title, sent.get("description"))
                    )
                case "POST", ["merge_requests", number, "notes"]:
                    found.append(("comment", int(number), sent["body"]))
                case "PUT", [kind, number, "notes", note]:
                    url = f"{self.URL}/-/{kind}/{number}#note_{note}"
                    found.append(("edit comment", url, sent["body"]))
                case "DELETE", [kind, number, "notes", note]:
                    found.append(
                        ("delete comment", f"{self.URL}/-/{kind}/{number}#note_{note}")
                    )
        return found

    def _base(self) -> str:
        return "rebase" if self.project["merge_method"] == "ff" else "merge"

    def discussion(self, number: int, *remarks: Remark) -> None:
        path = f"{self.BASE}/merge_requests/{number}"
        item = {
            "iid": number,
            "title": "Trips",
            "web_url": f"{self.URL}/-/merge_requests/{number}",
            "state": "opened",
            "author": {"id": self.USER},
            "detailed_merge_status": "mergeable",
            "has_conflicts": False,
        }
        self.fake.on("GET", path, returns=item)
        self.fake.on("GET", f"{self.BASE}/merge_requests", returns=[item])
        self.project["id"] = 50
        self.fake.on("GET", f"users/{self.USER}/events", returns=[])
        told = []
        for id, remark in enumerate(remarks, 1):
            who = self.USER if remark.own else 10 + id
            self.fake.on("GET", f"users/{who}", returns={"bot": False})
            level = 40 if remark.maintainer else 0
            member = f"{self.BASE}/members/all/{who}"
            self.fake.on("GET", member, returns={"access_level": level})
            given = [{"user": {"id": self.USER}}] if remark.reacted else []
            self.fake.on("GET", f"{path}/notes/{id}/award_emoji", returns=given)
            note = {
                "id": id,
                "author": {"id": who, "username": remark.author},
                "created_at": remark.at,
                "body": remark.body,
                "resolvable": remark.kind == THREAD,
                "resolved": False,
            }
            told.append({"id": f"d{id}", "notes": [note]})
        self.fake.on("GET", f"{path}/discussions", returns=told)

    def replies(self, number: int) -> Callable[[], list[str]]:
        path = f"{self.BASE}/merge_requests/{number}"
        self.fake.on("POST", f"{path}/notes", returns={"id": 1})
        self.fake.on("POST", f"{path}/discussions", returns={"id": 2})
        return lambda: [
            sent["body"] for method, _, sent in self.fake.calls if method == "POST"
        ]


class FilesWorld:
    """The issues in files of a real git repository: what was written is read back
    from the commits of the issues' branch, one a change."""

    USER = "me"

    def __init__(self, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.files = files_repo.made(root, monkeypatch)
        monkeypatch.setenv("GIT_AUTHOR_NAME", self.USER)
        self.root = root
        self.folder = self.files.folder
        self.start = self._log()

    def _log(self) -> list[str]:
        try:
            listed = git.run(["log", "--reverse", "--format=%H %s"], self.folder)
        except git.GitError:
            return []
        return listed.splitlines()

    def host(self) -> Host:
        return self.files

    def issue(
        self,
        number: int,
        *,
        title: str = "",
        labels: Sequence[Label] = (),
        body: str = "",
        state: str = "open",
        waits_on: Sequence[tuple[int, str]] = (),
        closed_by: Sequence[int] = (),
        comments: Sequence[Comment] = (),
    ) -> None:
        for other, other_state in waits_on:
            files_repo.write(self.folder, other, title="other", state=other_state)
        known = self.files._definitions()
        if labels and any(label.name not in known for label in labels):
            self.labels(*known.values(), *labels)
        files_repo.write(
            self.folder,
            number,
            title=title,
            labels=[label.name for label in labels],
            body=body,
            state=state,
            waits_on=[other for other, _ in waits_on],
        )
        for change in closed_by:
            files_repo.change(
                self.folder,
                change,
                head=f"b{change}",
                body=f"Closes #{number}",
                closes=[number],
            )

    def number_opened(self) -> int:
        return self.files._highest() + 1

    def labels(self, *labels: Label) -> None:
        self.files._put_labels(labels, "labels: set")
        self.start = self._log()

    def owner_labels(self, *labels: Label) -> list[Label]:
        return []

    def inherits(self, issue: str, change_request: str) -> Inheritance:
        return Inheritance()

    def inherits_unreadable(self) -> None:
        pytest.skip("the files inherit nothing")

    def carrying(self, name: str, *issues: tuple[int, list[str]]) -> None:
        for number, names in issues:
            files_repo.write(self.folder, number, labels=names)

    def commit(self, sha: str, there: bool) -> None:
        pytest.skip(
            "a commit of a real repository has its own sha: tests/test_files.py"
        )

    def run_link(self) -> str:
        pytest.skip("the files link nothing: tests/test_files.py")

    def settings(self, settings: Settings) -> None:
        pytest.skip("the files' settings are git's: tests/test_files.py")

    def change_request(
        self,
        number: int,
        *,
        head: str,
        from_fork: bool = False,
        comments: Sequence[tuple[str, str, bool]] = (),
        closes: Sequence[int] = (),
        merge_commit: str = "",
        **given: Any,
    ) -> None:
        if from_fork:
            pytest.skip("the files have no forks")
        files_repo.change(
            self.folder,
            number,
            head=head,
            closes=list(closes),
            comments=[(author, body) for author, body, _ in comments],
            **given,
        )
        self.start = self._log()

    def merge_text(self, text: str) -> str:
        pytest.skip("the files merge by git: tests/test_files.py")

    def checks(self, number: int, *checks: Check) -> None:
        pytest.skip("the files run no checks")

    def file(self, path: str, branch: str, text: str) -> None:
        git.run(["switch", "--quiet", "-c", branch], self.root)
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_text(text, encoding="utf-8")
        git.run(["add", "--force", path], self.root)
        git.run(["commit", "--quiet", "-m", "file"], self.root)
        git.run(["switch", "--quiet", "-"], self.root)

    def behind(self, number: int, lacking: int) -> None:
        head = self.files._one_change(number).branch
        if not files_repo.has(self.root, "develop"):
            git.run(["branch", "develop"], self.root)
        for index in range(lacking):
            git.run(
                ["commit", "--quiet", "--allow-empty", "-m", f"base {index}"],
                self.root,
            )
            git.run(["branch", "-f", "develop", "HEAD"], self.root)
        start = f"develop~{lacking}"
        own = git.run(
            ["commit-tree", f"{start}^{{tree}}", "-p", start, "-m", "own"], self.root
        ).strip()
        git.run(["branch", "-f", head, own], self.root)

    def ran_before(self, number: int) -> None:
        pytest.skip("the files run no checks")

    def discussion(self, number: int, *remarks: Remark) -> None:
        pass

    def replies(self, number: int) -> Callable[[], list[str]]:
        return list

    def _at(self, sha: str, path: str) -> str:
        return git.run(["show", f"{sha}:{path}"], self.folder)

    def _changed(
        self, sha: str, number: int, what: str, paths: list[str]
    ) -> list[tuple[Any, ...]]:
        text = self._at(sha, paths[0]) if what != "comment deleted" else ""
        after = text.split("---\n", 2)[2] if text else ""
        url = (store.PLACE / paths[0]).as_posix()
        if what.startswith("opened, "):
            change = self.files._read_change(self.folder / paths[0])
            return [("open change", change.base, change.branch, change.title, after)]
        if what == "title":
            return [("edit change", number, self.files._one_change(number).title, None)]
        return {
            "body": [("edit change", number, None, after)],
            "ready": [("ready", number)],
            "closed": [("close change", number)],
            "comment": [("comment", number, after)],
            "comment edited": [("edit comment", url, after)],
            "comment deleted": [("delete comment", url)],
        }[what]

    def written(self) -> list[tuple[Any, ...]]:
        found: list[tuple[Any, ...]] = []
        for line in self._log()[len(self.start) :]:
            sha, subject = line.split(" ", 1)
            changed = git.run(
                ["show", "--format=", "--name-only", sha], self.folder
            ).split()
            if subject.endswith(" on issues"):
                continue
            if match := re.fullmatch(r"change request (\d+): (.*)", subject):
                found.extend(self._changed(sha, int(match[1]), match[2], changed))
            elif match := re.fullmatch(r"issue (\d+): opened, (.*)", subject):
                stored = self.files._read(self.folder / changed[0])
                found.append(("open", match[2], stored.labels, stored.body))
            elif match := re.fullmatch(r"issue (\d+): body", subject):
                text = self._at(sha, changed[0])
                found.append(("body", int(match[1]), text.split("---\n", 2)[2]))
            elif match := re.fullmatch(r"issue (\d+): (labels|waits on) (.*)", subject):
                what = "label" if match[2] == "labels" else "wait"
                for sign in "+-":
                    names = [w[1:] for w in match[3].split() if w[0] == sign]
                    if names:
                        found.append((what, int(match[1]), sign, names))
            elif match := re.fullmatch(r"labels: -(\S+)", subject):
                found.append(("delete", match[1]))
            elif match := re.fullmatch(r"labels: (\S+) to (\S+)", subject):
                known = self.files._definitions()
                found.append(("rename", match[1], known[match[2]]))
            elif match := re.fullmatch(r"labels: (\S+)", subject):
                known = self.files._definitions()
                found.append(("put", known[match[1]]))
        return found


@pytest.fixture(
    params=["github", "gitlab", pytest.param("files", marks=pytest.mark.spawns)]
)
def world(
    request: pytest.FixtureRequest,
    fake_gh: FakeGh,
    fake_glab: FakeGlab,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> World:
    if request.param == "files":
        return FilesWorld(tmp_path / "repo", monkeypatch)
    if request.param == "gitlab":
        return GitLabWorld(fake_glab)
    return GitHubWorld(fake_gh)


def test_an_issue_is_read_in_pacenotes_words(world: World) -> None:
    old = Label("P1", "b60205", "Priority: now")
    mine = Comment("me", "2026-02-03T04:05:06Z", "said", "https://h/c/1", True)
    theirs = Comment("you", "2026-02-04T04:05:06Z", "too", "https://h/c/2", False)
    world.issue(
        7,
        title="Inbox",
        labels=[Label("type:bug", "", ""), old],
        body="text\r\nmore",
        waits_on=[(2, "open"), (3, "closed")],
        closed_by=[9],
        comments=[mine, theirs],
    )

    host = world.host()

    found = host.issue(7, comments=True)

    assert (found.number, found.title, found.state) == (7, "Inbox", "open")
    assert found.labels == ("type:bug", "priority:high")
    assert [label.name for label in found.host_labels] == ["type:bug", "P1"]
    assert found.body == "text\nmore"
    waits = ((), ()) if WAITS_ON in host.lacks else (("#2",), (2, 3))
    assert (found.waits_on, found.blockers) == waits
    assert found.closed_by == (() if CHANGE_REQUESTS in host.lacks else (9,))
    told = () if DISCUSSIONS in host.lacks else (mine, theirs)
    assert [(c.author, c.created_at, c.body, c.own) for c in found.comments] == [
        (c.author, c.created_at, c.body, c.own) for c in told
    ]
    assert all(c.url for c in found.comments)


REMARKS = (
    Remark(COMMENT, "ann", "2026-02-03T04:05:06Z", "a\nb", "u1", maintainer=True),
    Remark(COMMENT, "me", "2026-02-04T04:05:06Z", "c", "u2", own=True),
    Remark(COMMENT, "bob", "2026-02-05T04:05:06Z", "d", "u3", reacted=True),
    Remark(THREAD, "bob", "2026-02-05T04:05:06Z", "e", "u4"),
)


def test_a_discussion_is_read_in_pacenotes_words(world: World) -> None:
    world.discussion(9, *REMARKS)
    host = world.host()
    if DISCUSSIONS in host.lacks:
        for asked in (host.followed, lambda: host.discussion(9, True)):
            with pytest.raises(HostError, match=DISCUSSIONS):
                asked()
        return

    found = host.discussion(9, True)

    assert host.followed() == [(9, True)]
    assert (found.title, found.state, found.ended) == ("Trips", "open", "")
    assert (found.own, found.change_request, found.conflicts) == (True, True, False)
    assert [thread.resolved for thread in found.threads] == [False]
    read = [*found.remarks, *found.threads[0].remarks]
    assert [replace(r, url="", reacted=False) for r in read] == [
        replace(r, url="", reacted=False) for r in REMARKS
    ]
    assert [host.has_reacted(r) for r in read] == [r.reacted for r in REMARKS]


def test_a_reply_is_posted_where_it_is_said(world: World) -> None:
    sent = world.replies(9)
    host = world.host()
    if DISCUSSIONS in host.lacks:
        with pytest.raises(HostError, match=DISCUSSIONS):
            host.reply(9, "Done.", change_request=True)
        return

    with pytest.raises(HostError, match="not on an issue"):
        host.reply(9, "Done.", change_request=False, thread="d1")
    assert sent() == []
    assert host.reply(9, "Done.", change_request=True)
    assert host.reply(9, "There.", thread="d1")
    assert sent() == ["Done.", "There."]


def test_a_host_without_topics_says_so_by_name(world: World) -> None:
    host = world.host()
    if TOPICS not in host.lacks:
        return

    for asked in (
        host.topics,
        lambda: host.topic(3),
        lambda: host.reply_in_topic(3, "Done."),
    ):
        with pytest.raises(HostError, match=f"has no {TOPICS}"):
            asked()


def test_a_closed_issue_says_so(world: World) -> None:
    world.issue(4, state="closed")

    found = world.host().issue(4)

    assert (found.state, found.closed_as) == ("closed", "done")


def test_issues_are_listed_in_pacenotes_words(world: World) -> None:
    world.issue(1, title="One", labels=[Label("status:ready", "", "")])
    world.issue(2, title="Two", state="closed")

    found = sorted(world.host().issues(closed=True), key=lambda i: i.number)

    assert [(i.number, i.title, i.state, i.status) for i in found] == [
        (1, "One", "open", "ready"),
        (2, "Two", "closed", None),
    ]


def test_next_returns_the_only_issue_to_take_after_five_hundred_unavailable(
    world: World,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    blocked, ready = Label("status:blocked", "", ""), Label("status:ready", "", "")
    world.labels(blocked, ready)
    for number in range(2, 502):
        world.issue(number, labels=[blocked])
    world.issue(1, title="Late", labels=[ready])
    monkeypatch.setattr(hosts, "find", lambda repo: world.host())

    assert main(["next", "--json"]) == 0

    found = json.loads(capsys.readouterr().out)
    assert [row["number"] for row in found["next"]] == [1]


def test_an_issue_opened_gives_its_number_and_address(world: World) -> None:
    world.issue(12)
    number = world.number_opened()

    opened = world.host().open_issue("Title", "Body", ["type:bug", "size:S"])

    assert opened.number == number
    assert str(number) in opened.url.rsplit("/", 1)[-1]
    assert world.written() == [("open", "Title", ["type:bug", "size:S"], "Body")]


def test_an_issue_is_written_label_wait_and_body(world: World) -> None:
    for number in (2, 3, 5):
        world.issue(number)
    host = world.host()

    waits = WAITS_ON not in host.lacks

    host.label(5, add=["size:S"], remove=["size:M"])
    if waits:
        host.wait_on(5, add=[2, 3])
        host.wait_on(5, remove=[2])
    host.edit_body(5, "new text")

    assert world.written() == [
        ("label", 5, "+", ["size:S"]),
        ("label", 5, "-", ["size:M"]),
        *([("wait", 5, "+", ["2", "3"]), ("wait", 5, "-", ["2"])] if waits else []),
        ("body", 5, "new text"),
    ]


def test_the_repositorys_labels_are_read_and_written(world: World) -> None:
    ours = Label("size:S", "c2e0c6", "One module")
    small, old = Label("small", "eeeeee", ""), Label("old", "dddddd", "")
    world.labels(ours, Label("area:ui", "000000", ""), small, old)
    world.carrying("old", (3, ["old", "bug"]))
    host = world.host()
    medium = Label("size:M", "fbca04", "Several modules")
    tiny = Label("size:XS", "c5def5", "One spot")

    assert host.labels() == [ours, Label("area:ui", "000000", ""), small, old]
    assert host.carrying("old", closed=True, change_requests=True) == [
        (3, ["old", "bug"], False)
    ]
    host.put_label(medium)
    host.rename_label("small", tiny)
    host.give_label(3, "size:S", change_request=False)
    host.delete_label("old")

    assert world.written() == [
        ("put", medium),
        ("rename", "small", tiny),
        ("label", 3, "+", ["size:S"]),
        ("delete", "old"),
    ]


def test_the_labels_a_repository_inherits_are_read(world: World) -> None:
    group = Label("size:S", "c2e0c6", "One module")
    expected = world.owner_labels(group)

    assert world.host().inherited_labels() == expected


@pytest.mark.inherits
def test_the_templates_a_repository_inherits_are_read(world: World) -> None:
    expected = world.inherits("issue\r\ntext", "change request")

    found = world.host().inherited()

    assert found == replace(
        expected,
        templates=tuple(
            replace(t, text=t.text.replace("\r\n", "\n")) for t in expected.templates
        ),
    )


@pytest.mark.inherits
def test_what_a_repository_inherits_that_cannot_be_read_is_a_host_error(
    world: World,
) -> None:
    world.inherits_unreadable()

    with pytest.raises(host.HostError, match=r"cannot be read|missing"):
        world.host().inherited()


def test_whether_a_commit_is_on_the_host(world: World) -> None:
    world.commit("b" * 40, there=True)
    world.commit("c" * 40, there=False)
    host = world.host()

    assert host.has_commit("b" * 40)
    assert not host.has_commit("c" * 40)


def test_a_link_into_the_code_reads_back_as_it_was_given(world: World) -> None:
    run = world.run_link()
    world.issue(1)
    host = world.host()
    addresses = host.links(host.issue(1).url)

    test = addresses.file(SHA, "tests/test_a.py", 3)
    line = proof.shown("tests/test_a.py::test_b", lambda path, name: test)
    code = f"[`src/app.py:3`]({addresses.file(SHA, 'src/app.py', 3)})"
    commit = f"[`{SHA[:7]}`]({addresses.commit(SHA)})"

    assert proof.given(line) == (proof.TEST, "tests/test_a.py::test_b")
    assert unlinked(f"{code} and {commit}", addresses.home) == (
        f"`src/app.py:3` and `{SHA[:7]}`"
    )
    assert addresses.compare(SHA, SHA) == ""
    assert addresses.compare(SHA, "b" * 40)
    assert addresses.is_run(run)
    assert not addresses.is_run(addresses.commit(SHA))


def test_review_source_of_a_fork_on_gitlab(fake_glab: FakeGlab) -> None:
    project = gitlab.GitLab("o/r", "gitlab.example.org")
    url = "https://gitlab.example.org/o/r/-/merge_requests/9"
    request = host.ChangeRequest(9, url)
    assert project.source_url(request) == "https://gitlab.example.org/o/r"
    fake_glab.on(
        "GET", "projects/o%2Fr/merge_requests/9", returns={"source_project_id": 12}
    )
    source = "https://gitlab.example.org/contributor/r"
    fake_glab.on("GET", "projects/12", returns={"web_url": source})
    assert project.source_url(replace(request, from_fork=True)) == source
    clone = "ssh://git@gitlab.example.org:2222/o/r.git"
    fake_glab.on("GET", "projects/o%2Fr", returns={"ssh_url_to_repo": clone})
    assert project.source_url(request, ssh=True) == clone
    fork = clone.replace("/o/", "/contributor/")
    fake_glab.on("GET", "projects/12", returns={"ssh_url_to_repo": fork})
    assert project.source_url(replace(request, from_fork=True), ssh=True) == fork


def test_the_repositorys_settings_are_read(world: World) -> None:
    merging = Settings(
        "develop",
        methods=frozenset({"squash", "merge"}),
        describing=frozenset({"squash", "merge"}),
        deletes_merged=True,
    )
    rebasing = Settings("main", methods=frozenset({"rebase"}))
    squashing = Settings("main", frozenset({"squash"}), frozenset({"squash"}))

    for settings in (merging, rebasing, squashing):
        world.settings(settings)
        assert replace(world.host().settings(), preferred="") == settings


def test_a_change_request_is_read_in_pacenotes_words(world: World) -> None:
    world.change_request(
        9,
        head="trips",
        state="merged",
        draft=True,
        merged_at="2026-02-02T00:00:00Z",
        body="text\r\nmore",
        closes=[7, 8],
        comments=[("me", "ours", True), ("you", "theirs", False)],
    )
    host = world.host()

    found = host.change_request(9)

    assert (found.number, found.state, found.draft, found.from_fork) == (
        9,
        "merged",
        True,
        False,
    )
    assert (found.merged_at, found.base, found.head) == (
        "2026-02-02T00:00:00Z",
        "develop",
        "trips",
    )
    assert found.url.endswith("9")
    assert found.body == "text\nmore"
    assert found.closes == (7, 8)
    assert [(c.author, c.body, c.own) for c in found.comments] == [
        ("me", "ours", True),
        ("you", "theirs", False),
    ]
    assert host.state(9) == "merged"


def test_the_change_requests_of_a_branch_fork_told_apart(world: World) -> None:
    world.change_request(9, head="trips", state="closed")
    world.change_request(12, head="trips")
    world.change_request(14, head="trips", from_fork=True)
    world.change_request(20, head="other")
    host = world.host()

    every = host.change_requests("trips", closed=True)
    opened = host.change_requests("trips")

    assert sorted((p.number, p.state, p.from_fork) for p in every) == [
        (9, "closed", False),
        (12, "open", False),
        (14, "open", True),
    ]
    assert sorted(p.number for p in opened) == [12, 14]


def test_the_user_s_own_open_change_requests(world: World) -> None:
    world.change_request(9, head="trips", state="closed")
    world.change_request(12, head="trips", draft=True)
    world.change_request(20, head="other", base="trips")
    host = world.host()

    found = host.my_change_requests()

    assert sorted((p.number, p.head, p.base) for p in found) == [
        (12, "trips", "develop"),
        (20, "other", "trips"),
    ]
    assert "20" in host.head_ref(20) or host.head_ref(20) == "refs/heads/other"


def test_the_change_requests_merged_into_a_branch_since_a_day(world: World) -> None:
    world.change_request(
        9,
        head="trips",
        state="merged",
        merged_at=f"{SINCE}T10:00:00Z",
        closes=[7],
        merge_commit="a" * 40,
    )
    world.change_request(
        10, head="maps", state="merged", merged_at="2026-01-15T00:00:00Z"
    )
    world.change_request(
        11, head="bins", state="merged", merged_at=f"{SINCE}T11:00:00Z", base="main"
    )
    world.change_request(12, head="open")
    host = world.host()

    [found] = host.merged_into("develop", SINCE)

    assert (found.number, found.state, found.base) == (9, "merged", "develop")
    assert found.closes == (7,)
    given = "" if isinstance(world, FilesWorld) else "a" * 40
    assert found.merge_commit == given


def test_a_change_request_is_opened_edited_made_ready_and_merged(
    world: World,
) -> None:
    world.change_request(9, head="trips")
    written = world.merge_text("Body.\r\n\r\nCo-authored-by: A <a@b.c>")
    host = world.host()

    opened = host.open_change_request("develop", "trips", "Title", "Body")
    host.edit_change_request(9, title="New")
    host.edit_change_request(9, body="Text")
    host.edit_change_request(9)
    host.mark_ready(9)
    message = host.merge_message(9, "squash")
    host.merge(9, "rebase", expected_head=HEAD_SHA)
    host.merge(9, "squash", "Message", expected_head=HEAD_SHA)

    assert (opened.number, opened.draft) == (9, True)
    assert opened.url.endswith("9")
    assert message == written
    assert world.written() == [
        ("open change", "develop", "trips", "Title", "Body"),
        ("edit change", 9, "New", None),
        ("edit change", 9, None, "Text"),
        ("ready", 9),
        ("merge", 9, "rebase", None),
        ("merge", 9, "squash", "Message"),
    ]


def test_a_change_request_is_closed(world: World) -> None:
    world.change_request(9, head="trips")
    host = world.host()

    host.close_change_request(9)

    assert world.written() == [("close change", 9)]


def test_a_repository_that_is_no_fork_has_none(world: World) -> None:
    assert world.host().own_fork() is None


def test_the_users_comments_on_a_change_request(world: World) -> None:
    world.change_request(9, head="trips", comments=[("me", "ours", True)])
    host = world.host()
    [mine] = host.change_request(9).comments

    posted = host.comment(9, "New")
    host.edit_comment(mine, "Changed")
    host.delete_comment(mine)

    assert posted.startswith(host.change_request(9).url)
    assert world.written() == [
        ("comment", 9, "New"),
        ("edit comment", mine.url, "Changed"),
        ("delete comment", mine.url),
    ]


def test_the_checks_of_a_change_request(world: World) -> None:
    every = [
        Check("tests", "passed", "https://h/1"),
        Check("build", "failed", "https://h/2"),
        Check("docs", "pending", "https://h/3"),
        Check("deploy", "skipped", "https://h/4"),
    ]
    world.change_request(9, head="trips")
    world.change_request(10, head="other")
    world.checks(9, *every)
    world.checks(10)
    host = world.host()

    found = host.checks(9)

    assert [c for c in found if c.name != "lint"] == every
    assert all(c.state == "skipped" for c in found if c.name == "lint")
    assert host.checks(10) == []


def test_how_far_a_change_requests_branch_is_behind_its_base(world: World) -> None:
    world.change_request(9, head="trips")
    world.change_request(10, head="other")
    world.behind(9, 3)
    world.behind(10, 0)
    host = world.host()

    assert (host.behind(9), host.behind(10)) == (3, 0)


@pytest.mark.parametrize(
    ("method", "answers", "outdated"),
    [
        ("squash", [{"mergeable": False, "mergeable_state": "dirty"}], True),
        ("squash", [{"mergeable": True, "mergeable_state": "behind"}], True),
        ("squash", [{"mergeable": True, "mergeable_state": "blocked"}], False),
        ("squash", [{"mergeable": True, "rebaseable": False}], False),
        ("rebase", [{"mergeable": True, "rebaseable": False}], True),
        ("squash", [{"mergeable": None}, {"mergeable": False}], True),
        ("squash", [{"mergeable": None}] * 4, False),
        ("squash", ["not JSON"], False),
    ],
)
def test_github_tells_a_merge_refused_for_an_outdated_branch(
    fake_gh: FakeGh,
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    answers: list[Any],
    outdated: bool,
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    fake_gh.on("pr", "merge", fails="refused")
    read = iter(answers)

    def api(path: str, repo: str | None, *_: str) -> str:
        assert path == "pulls/9"
        answer = next(read)
        return answer if isinstance(answer, str) else json.dumps(answer)

    monkeypatch.setattr(github.gh, "api", api)

    with pytest.raises(HostError, match="refused") as raised:
        github.GitHub("o/r").merge(9, method, expected_head=HEAD_SHA)

    assert isinstance(raised.value, OutdatedBranch) == outdated
    assert next(read, None) is None


@pytest.mark.parametrize(
    ("answers", "outdated"),
    [
        ([{"has_conflicts": True, "detailed_merge_status": "not_approved"}], True),
        ([{"detailed_merge_status": "conflict"}], True),
        ([{"detailed_merge_status": "need_rebase"}], True),
        ([{"detailed_merge_status": "not_approved"}], False),
        ([{"detailed_merge_status": "checking"}, {"has_conflicts": True}], True),
        ([{"detailed_merge_status": "checking"}] * 4, False),
    ],
)
def test_gitlab_tells_a_merge_refused_for_an_outdated_branch(
    fake_glab: FakeGlab,
    monkeypatch: pytest.MonkeyPatch,
    answers: list[dict[str, Any]],
    outdated: bool,
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    request = f"{GitLabWorld.BASE}/merge_requests/9"
    read = iter([{"title": "Trips"}, *answers])
    fake_glab.on("GET", request, returns=lambda _: next(read))
    fake_glab.on("PUT", f"{request}/merge", fails="refused")

    with pytest.raises(HostError, match="refused") as raised:
        gitlab.GitLab("o/r", "gitlab.com").merge(9, "merge", expected_head=HEAD_SHA)

    assert isinstance(raised.value, OutdatedBranch) == outdated
    assert next(read, None) is None


def test_a_file_is_read_on_the_branch_named(world: World) -> None:
    world.file("conf/a.yaml", "release/1", "é: 1\n")
    host = world.host()

    assert host.file("conf/a.yaml", "release/1") == "é: 1\n"
    assert host.file("other.yaml", "release/1") is None
    with pytest.raises(HostError):
        host.file("conf/a.yaml", "gone")


def _sources() -> Iterator[tuple[str, str]]:
    for path in sorted(SOURCE.rglob("*.py")):
        name = path.relative_to(SOURCE).as_posix()
        if name not in ADAPTERS:
            text = path.read_text(encoding="utf-8")
            yield (
                name,
                text.replace(CLOSING_LINK, "") if name == "description.py" else text,
            )


def test_no_code_outside_the_adapters_names_a_hosts_own_words() -> None:
    found = [
        f"{name}: {hit[0]}"
        for name, text in _sources()
        for hit in HOST_WORDS.finditer(text)
    ]

    assert found == []
    assert len(list(_sources())) > 30


def test_the_closing_link_is_the_one_host_word_left_out() -> None:
    assert CLOSING_LINK in (SOURCE / "description.py").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("lacking", "argv"),
    [
        (WAITS_ON, ["set", "5", "--blocked-by", "2"]),
        (WAITS_ON, ["set", "5", "--not-blocked-by", "2", "--kind", "bug"]),
        (WAITS_ON, ["new", "feature", "--title", "T", "--blocked-by", "2"]),
        (CHANGE_REQUESTS, ["pr", "5"]),
        (CHANGE_REQUESTS, ["review", "5"]),
        (CHANGE_REQUESTS, ["review", "5", "fix", "F1", "--commit", "abc1234"]),
        (CHANGE_REQUESTS, ["merge", "5"]),
    ],
)
def test_what_the_host_lacks_is_named_and_nothing_changes(
    fake_gh: FakeGh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    lacking: str,
    argv: list[str],
) -> None:
    class Lacking(github.GitHub):
        lacks = frozenset({lacking})

    monkeypatch.setattr(github, "GitHub", Lacking)

    assert main(argv) == 1

    assert f"GitHub has no {lacking}, which " in capsys.readouterr().err
    assert fake_gh.calls == []


@pytest.mark.parametrize(
    "argv",
    [
        ["set", "5", "--blocked-by", "2"],
        ["new", "feature", "--title", "T", "--blocked-by", "2"],
    ],
)
def test_what_gitlab_lacks_is_named_and_nothing_changes(
    fake_glab: FakeGlab,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
) -> None:
    monkeypatch.setattr(hosts, "find", lambda repo: gitlab.GitLab("o/r", "gitlab.com"))

    assert main(argv) == 1

    assert (
        f"GitLab has no {WAITS_ON}, which --blocked-by needs" in capsys.readouterr().err
    )
    assert fake_glab.calls == []


def test_the_commands_reach_the_host_through_the_adapter_alone(
    fake_gh: FakeGh, fake_git: FakeGit, monkeypatch: pytest.MonkeyPatch
) -> None:
    callers: set[str] = set()
    answer = fake_gh.run

    def run(args: Sequence[str], repo: str | None = None) -> str:
        frame = next(
            f
            for f in inspect.stack()[1:]
            if f.frame.f_globals["__name__"] != "pacenotes.gh"
        )
        callers.add(frame.frame.f_globals["__name__"])
        return answer(args, repo)

    monkeypatch.setattr(github.gh, "run", run)
    world = GitHubWorld(fake_gh)
    world.issue(
        5, title="T", labels=[Label("type:bug", "", "")], body="b", closed_by=[9]
    )
    world.labels(Label("type:bug", "", ""))
    world.settings(Settings("develop", frozenset({"squash"}), frozenset({"squash"})))
    world.change_request(9, head="trips", body="Closes #5", closes=[5])
    world.behind(9, 1)
    world.merge_text("Body.")
    fake_gh.on("repo", "view", returns={"nameWithOwner": "o/r", "url": world.URL})
    fake_git.on()
    fake_git.on("branch", "--show-current", returns="trips\n")
    fake_git.on("rev-parse", returns=f"{SHA}\n")

    for argv in (
        ["next"],
        ["search", "inbox"],
        ["issues"],
        ["set", "5", "--size", "S", "--blocked-by", "2"],
        ["check", "5", "--all"],
        ["labels"],
        ["new", "bug", "--title", "T"],
        ["pr", "5", "--title", "T"],
        ["review", "5"],
        ["merge", "5", "--force"],
    ):
        main(argv)

    made = {tuple(call[:2]) for call in fake_gh.calls}
    assert {("pr", "list"), ("pr", "edit"), ("pr", "merge"), ("api", "graphql")} <= made
    assert callers == {"pacenotes.github"}


def test_a_host_error_is_said_by_the_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def failing(self: github.GitHub, number: int, *, comments: bool = False) -> None:
        raise host.HostError("the host is down")

    monkeypatch.setattr(github.GitHub, "issue", failing)

    assert main(["check", "5", "--all"]) == 1

    assert capsys.readouterr().err == "pacenotes: the host is down\n"


def test_a_ci_seen_on_the_change_request_but_not_on_its_last_commit_is_no_answer(
    world: World,
) -> None:
    world.change_request(9, head="trips")
    world.ran_before(9)

    assert world.host().checks(9) is None


@pytest.mark.parametrize("world", ["github", "gitlab"], indirect=True)
@pytest.mark.parametrize(
    ("target", "closing", "error"),
    [
        ("develop", [5, 6, 7], "closing issues changed"),
        ("develop", [5], "closing issues changed"),
        ("release", [5, 6], "target changed"),
        ("develop", [6, 5], ""),
    ],
)
@pytest.mark.parametrize("draft", [True, False])
def test_recheck_draft_scope(
    world: World,
    target: str,
    closing: list[int],
    error: str,
    draft: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pacenotes.commands.merge import _submit

    adapter = world.host()
    world.change_request(9, head="trips", draft=True, closes=[5, 6])
    checked = adapter.change_request(9)
    world.change_request(9, head="trips", draft=draft, base=target, closes=closing)
    monkeypatch.setattr(adapter, "state", lambda number: host.MERGED)
    settings = Settings("develop", frozenset({"merge"}))
    if error:
        with pytest.raises(host.HostError, match=error):
            _submit(adapter, checked, "merge", settings)
    else:
        _submit(adapter, checked, "merge", settings)

    if isinstance(world, GitHubWorld):
        writes = [
            a[1]
            for a in world.fake.calls
            if a[:2] in (["pr", "ready"], ["pr", "merge"])
        ]
    else:
        assert isinstance(world, GitLabWorld)
        writes = [
            "merge" if path.endswith("/merge") else "ready"
            for verb, path, _ in world.fake.calls
            if verb == "PUT"
        ]
    assert writes == ([] if error else (["ready"] if draft else []) + ["merge"])


@pytest.mark.parametrize("world", ["github", "gitlab"], indirect=True)
@pytest.mark.parametrize("missing", [False, True])
@pytest.mark.parametrize("draft", [False, True])
def test_merge_refuses_a_changed_or_missing_head(
    world: World,
    missing: bool,
    draft: bool,
    fake_git: FakeGit,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    world.issue(5, body="pending")
    world.settings(Settings("develop", frozenset({"merge"})))
    world.change_request(9, head="trips", body="Closes #5", draft=draft)
    adapter = world.host()
    monkeypatch.setattr(hosts, "find", lambda repo: adapter)
    fake_git.on()
    if isinstance(world, GitHubWorld):
        item, key = world.pulls[9], "headRefOid"
        world.fake.on("pr", "merge", fails="head changed")
    else:
        assert isinstance(world, GitLabWorld)
        item, key = world.requests[9], "sha"
        world.fake.on(
            "PUT", f"{world.BASE}/merge_requests/9/merge", fails="head changed"
        )
    original = item[key]
    if missing:
        item[key] = None

    def push(number: int) -> int:
        item[key] = SHA
        return 0

    monkeypatch.setattr(adapter, "behind", push)
    assert main(["merge", "5", "--pr", "9", "--method", "merge", "--force"]) == 1
    assert ("missing" if missing else "head changed") in capsys.readouterr().err
    if isinstance(world, GitHubWorld):
        calls = world.fake.calls
        assert not any(args[:2] == ["pr", "ready"] for args in calls)
        view = next(args for args in calls if args[:2] == ["pr", "view"])
        assert "headRefOid" in view[view.index("--json") + 1].split(",")
        sent = [args for args in calls if args[:2] == ["pr", "merge"]]
        expected = ["pr", "merge", "9", "--merge", "--match-head-commit", original]
        assert sent == ([] if missing or draft else [[*expected, "--repo", "o/r"]])
    else:
        sent = [fields for verb, _, fields in world.fake.calls if verb == "PUT"]
        assert sent == (
            [] if missing or draft else [{"squash": False, "sha": original}]
        )


@pytest.mark.parametrize("world", ["github", "gitlab"], indirect=True)
@pytest.mark.parametrize(
    "scenario",
    ["refused", "already_ready", "ready_lost", "merge_lost", "state_lost", "queued"],
)
def test_remote_draft_recovery(
    world: World,
    scenario: str,
    fake_git: FakeGit,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    world.issue(5, body="pending")
    world.settings(Settings("develop", frozenset({"merge"})))
    world.change_request(9, head="trips", body="Closes #5", draft=True)
    adapter = world.host()
    monkeypatch.setattr(hosts, "find", lambda repo: adapter)
    fake_git.on()
    ready = scenario == "already_ready"
    refused = scenario in ("refused", "already_ready")
    reason = "review required" if refused else "connection lost"
    if isinstance(world, GitHubWorld):
        item, key = world.pulls[9], "isDraft"
        if scenario == "ready_lost":
            world.fake.on("pr", "ready", fails=reason)
        if refused or scenario == "merge_lost":
            world.fake.on("pr", "merge", fails=reason)
    else:
        assert isinstance(world, GitLabWorld)
        item, key = world.requests[9], "draft"
        path = f"{world.BASE}/merge_requests/9"
        if scenario == "ready_lost":
            world.fake.on("PUT", path, fails=reason)
        if refused or scenario == "merge_lost":
            world.fake.on("PUT", f"{path}/merge", fails=reason)

    def edit(number: int) -> int:
        item[key] = not ready
        item["title"] = "New title" if ready else "Draft: New title"
        return 0

    def state(number: int) -> str:
        if scenario == "state_lost":
            raise host.HostError(reason)
        return "open"

    monkeypatch.setattr(adapter, "behind", edit)
    monkeypatch.setattr(adapter, "state", state)
    assert main(["merge", "5", "--pr", "9", "--method", "merge", "--force"]) == 1
    err = capsys.readouterr().err
    if isinstance(world, GitHubWorld):
        writes = [
            args[1]
            for args in world.fake.calls
            if args[0] == "pr" and args[1] != "view"
        ]
        assert writes == ([] if ready else ["ready"]) + (
            [] if scenario == "ready_lost" else ["merge"]
        )
    else:
        sent = [fields for verb, _, fields in world.fake.calls if verb == "PUT"]
        expected = [] if ready else [{"title": "New title"}]
        if scenario != "ready_lost":
            expected.append({"squash": False, "sha": HEAD_SHA})
        assert sent == expected
    assert ("queue" if scenario == "queued" else reason) in err
    if ready:
        assert "restore" not in err
    else:
        assert world.URL in err
        assert "restore" in err
        assert "draft" in err
        assert "no merge is pending" in err
        assert "not merged:" not in err


@pytest.mark.parametrize(
    "stage", ["ready", "merge", "state", "empty_state", "empty_request"]
)
def test_unreadable_draft_reply(
    fake_glab: FakeGlab,
    fake_git: FakeGit,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    stage: str,
) -> None:
    world = GitLabWorld(fake_glab)
    world.issue(5, body="pending")
    world.settings(Settings("develop", frozenset({"merge"})))
    world.change_request(9, head="trips", body="Closes #5", draft=True)
    world.behind(9, 0)
    adapter = world.host()
    monkeypatch.setattr(hosts, "find", lambda repo: adapter)
    fake_git.on()
    path = f"{world.BASE}/merge_requests/9"
    broken = "null" if stage.startswith("empty") else '{"state":'

    def marked(_: str) -> str:
        if stage == "empty_request":
            fake_glab.on("GET", path, returns=broken)
        return "{}"

    def merged(_: str) -> str:
        fake_glab.on("GET", path, returns=broken)
        return "{}"

    fake_glab.on("PUT", path, returns=broken if stage == "ready" else marked)
    fake_glab.on("PUT", f"{path}/merge", returns=broken if stage == "merge" else merged)
    assert main(["merge", "5", "--pr", "9", "--method", "merge", "--force"]) == 1
    err = capsys.readouterr().err
    assert "MR !9" in err
    assert ("unreadable" if stage.startswith("empty") else "Expecting value") in err
    assert "restore draft" in err
    assert [url for method, url, _ in fake_glab.calls if method == "PUT"] == (
        [path] if stage in ("ready", "empty_request") else [path, f"{path}/merge"]
    )


@pytest.mark.parametrize("world", ["github", "gitlab"], indirect=True)
@pytest.mark.parametrize("scenario", ["fork_first", "fork_only", "own_only"])
def test_pr_selects_only_the_repository_branch(
    world: World, scenario: str, fake_git: FakeGit, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.issue(5, title="Trips")
    world.settings(Settings("develop", frozenset({"merge"})))
    if scenario != "own_only":
        world.change_request(9, head="trips", from_fork=True, body="Fork", base="other")
    if scenario != "fork_only":
        world.change_request(10, head="trips", body="Own")
    adapter = world.host()
    monkeypatch.setattr(hosts, "find", lambda repo: adapter)
    fake_git.on()
    fake_git.on("branch", "--show-current", returns="trips\n")
    fake_git.on("rev-parse", "HEAD", returns=f"{SHA}\n")

    assert main(["pr", "5", "--title", "Updated"]) == 0
    [write] = world.written()
    if scenario == "fork_only":
        assert write[:-1] == ("open change", "develop", "trips", "Updated")
    else:
        assert write[:-1] == ("edit change", 10, "Updated")
        assert "Own" in write[-1]
    assert "Fork" not in write[-1]
    assert write[-1].endswith("Closes #5\n")


@pytest.mark.parametrize("closed", [False, True])
@pytest.mark.parametrize(
    ("forks", "local"), [(0, False), (1, True), (100, False), (200, True)]
)
def test_github_lists_every_branch_match(
    fake_gh: FakeGh, closed: bool, forks: int, local: bool
) -> None:
    world = GitHubWorld(fake_gh)
    fake_gh.on(
        "pr",
        "list",
        "--head",
        "trips",
        "--state",
        "all" if closed else "open",
        returns=[],
    )
    for number in range(1, forks + 1):
        world.change_request(number, head="trips", from_fork=True)
    if local:
        world.change_request(500, head="trips", state="closed" if closed else "open")

    matches = world.host().change_requests("trips", closed=closed)

    assert len(matches) == forks + int(local)
    assert [p.number for p in matches if not p.from_fork] == ([500] if local else [])


def test_cleanup_respects_the_web_port_of_nested_projects() -> None:
    repo = "https://gitlab.example.org:8443/group/sub/project"
    adapter = gitlab.GitLab("group/sub/project", "gitlab.example.org")
    request = host.ChangeRequest(9, repo + "/-/merge_requests/9")

    assert adapter.merged_to(request, repo + ".git")
    assert not adapter.merged_to(request, repo.replace(":8443", ":9443"))
    assert not adapter.merged_to(request, repo.replace(":8443", ""))


@pytest.mark.parametrize(
    ("target", "port", "user", "route", "safe"),
    [
        ("github.com", 22, "git", "", True),
        ("elsewhere.example", 22, "git", "", False),
        ("", 22, "git", "", False),
        ("github.com", 2222, "git", "", False),
        ("github.com", 22, "other", "", False),
        ("github.com", 22, "git", "proxycommand nc mirror.example 22", False),
        ("github.com", 22, "git", "proxyjump gateway", False),
        ("github.com", 22, "git", "hostkeyalias mirror", False),
        ("github.com", 22, "git", "controlpath /tmp/other-socket", False),
    ],
)
def test_cleanup_checks_the_effective_ssh_server(
    fake_git: FakeGit,
    target: str,
    port: int,
    user: str,
    route: str,
    safe: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import subprocess

    def inspect_ssh(
        args: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        assert args == ["ssh", "-G", "git@github.com", "git-receive-pack 'o/r.git'"]
        assert kwargs["cwd"] == Path.cwd()
        shown = f"hostname {target}\nport {port}\nuser {user}\n{route}\n"
        return subprocess.CompletedProcess(args, 0, shown, "")

    monkeypatch.setattr(subprocess, "run", inspect_ssh)
    for key in ("GIT_SSH", "GIT_SSH_COMMAND", "GIT_CONFIG"):
        monkeypatch.delenv(key, raising=False)
    fake_git.on("config", "--name-only", "--list", "-z")
    fake_git.on(
        "remote",
        "get-url",
        "--push",
        "--all",
        "origin",
        returns="git@github.com:o/r.git",
    )
    assert bool(git.origin_destination(Path.cwd())) == safe
