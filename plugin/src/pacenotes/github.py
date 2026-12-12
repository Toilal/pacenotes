"""GitHub, the first host: the only code that knows `gh`, its arguments, its JSON fields
and GitHub's links."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import quote

from pacenotes import gh
from pacenotes.issues import Comment, Issue
from pacenotes.schema import Label

CLOSED_BY = "closedByPullRequestsReferences"
VIEW_FIELDS = (
    f"number,title,state,stateReason,closedAt,url,labels,body,createdAt,blockedBy,"
    f"{CLOSED_BY}"
)
LIST_FIELDS = (
    "number,title,state,stateReason,closedAt,labels,body,createdAt,url,blockedBy"
)
LABEL_FIELDS = "name,color,description"
CLOSED_AS = {"NOT_PLANNED": "turned down", "DUPLICATE": "duplicate"}
RUN = re.compile(r"https://\S+/actions/runs/\d+")


def repository(url: str) -> str:
    """OWNER/NAME of an issue's address."""
    parts = url.split("/")
    return "/".join(parts[3:5]) if len(parts) > 4 else ""


def home_of(issue_url: str) -> str:
    return issue_url.rsplit("/issues/", 1)[0]


def label_of(item: Mapping[str, Any]) -> Label:
    return Label(
        str(item["name"]),
        str(item.get("color") or ""),
        str(item.get("description") or ""),
    )


def comment_of(item: Mapping[str, Any]) -> Comment:
    return Comment(
        author=str((item.get("author") or {}).get("login", "")),
        created_at=str(item.get("createdAt", "")),
        body=str(item.get("body") or ""),
        url=str(item.get("url", "")),
        own=bool(item.get("viewerDidAuthor")),
    )


def issue_of(item: Mapping[str, Any], number: int = 0) -> Issue:
    """The issue gh gives, `number` when it was asked for by it."""
    url = str(item.get("url", ""))
    own = repository(url)
    waits, blockers = [], []
    for blocker in (item.get("blockedBy") or {}).get("nodes") or []:
        where = repository(str(blocker.get("url", "")))
        if where == own:
            blockers.append(int(blocker["number"]))
        if str(blocker.get("state", "")).upper() == "OPEN":
            prefix = "" if not where or where == own else where
            waits.append(f"{prefix}#{blocker['number']}")
    pulls = f"{home_of(url)}/pull/"
    state = str(item.get("state") or "").lower()
    return Issue(
        number=int(item.get("number") or number),
        title=str(item.get("title", "")),
        host_labels=tuple(label_of(label) for label in item.get("labels") or []),
        created_at=str(item.get("createdAt", "")),
        url=url,
        waits_on=tuple(waits),
        body=str(item.get("body") or "").replace("\r\n", "\n"),
        state=state,
        closed_as=""
        if state == "open"
        else CLOSED_AS.get(str(item.get("stateReason") or "").upper(), "done"),
        closed_at=str(item.get("closedAt") or ""),
        blockers=tuple(blockers),
        closed_by=tuple(
            int(reference["number"])
            for reference in item.get(CLOSED_BY) or []
            if str(reference["url"]).startswith(pulls)
        ),
        comments=tuple(comment_of(comment) for comment in item.get("comments") or []),
    )


class GitHubAddresses:
    def __init__(self, home: str) -> None:
        self.home = home

    def file(self, commit: str, path: str, line: int = 0, last: int = 0) -> str:
        anchor = f"#L{line}" if line else ""
        if line and last > line:
            anchor += f"-L{last}"
        return f"{self.home}/blob/{commit}/{quote(path)}{anchor}"

    def commit(self, sha: str) -> str:
        return f"{self.home}/commit/{sha}" if self.home and sha else ""

    def compare(self, start: str, end: str) -> str:
        if not (self.home and start and end) or start == end:
            return ""
        return f"{self.home}/compare/{start}...{end}"

    def is_run(self, text: str) -> bool:
        return bool(RUN.search(text))


class GitHub:
    """The host through `gh`, with the user's login: `repo`, OWNER/NAME, else the
    repository gh finds from the current directory."""

    name = "GitHub"
    lacks: frozenset[str] = frozenset()

    def __init__(self, repo: str | None) -> None:
        self.repo = repo

    def issue(self, number: int, *, comments: bool = False) -> Issue:
        fields = VIEW_FIELDS + (",comments" if comments else "")
        view = ["issue", "view", str(number), "--json", fields]
        return issue_of(gh.run_json(view, self.repo), number)

    def issues(
        self, *, closed: bool = False, words: str = "", limit: int = 500
    ) -> list[Issue]:
        listed = [
            "issue",
            "list",
            "--state",
            "all" if closed else "open",
            *(["--search", words] if words else []),
            "--limit",
            str(limit),
            "--json",
            LIST_FIELDS,
        ]
        return [issue_of(item) for item in gh.run_json(listed, self.repo)]

    def open_issue(self, title: str, body: str, labels: Sequence[str]) -> Issue:
        with gh.body_file(body) as path:
            create = ["issue", "create", "--title", title, "--body-file", path]
            if labels:
                create += ["--label", ",".join(labels)]
            try:
                url = gh.run(create, self.repo).strip().splitlines()[-1]
            except gh.GhError as error:
                raise gh.missing_label_hint(error) from None
        number = int(url.rstrip("/").rsplit("/", 1)[-1])
        return Issue(number=number, title=title, host_labels=(), created_at="", url=url)

    def edit_body(self, number: int, body: str) -> None:
        gh.edit_body(number, body, self.repo)

    def label(
        self, number: int, *, add: Sequence[str] = (), remove: Sequence[str] = ()
    ) -> None:
        # One edit would remove even when it fails to add.
        for option, names in (("--add-label", add), ("--remove-label", remove)):
            if names:
                edit = ["issue", "edit", str(number), option, ",".join(names)]
                try:
                    gh.run(edit, self.repo)
                except gh.GhError as error:
                    raise gh.missing_label_hint(error) from None

    def wait_on(
        self, number: int, *, add: Sequence[int] = (), remove: Sequence[int] = ()
    ) -> None:
        for option, numbers in (
            ("--add-blocked-by", add),
            ("--remove-blocked-by", remove),
        ):
            if numbers:
                joined = ",".join(map(str, numbers))
                gh.run(["issue", "edit", str(number), option, joined], self.repo)

    def labels(self) -> list[Label]:
        listed = ["label", "list", "--limit", "10000", "--json", LABEL_FIELDS]
        return [label_of(label) for label in gh.run_json(listed, self.repo)]

    def put_label(self, label: Label) -> None:
        look = ["--color", label.color, "--description", label.description]
        gh.run(["label", "create", label.name, *look, "--force"], self.repo)

    def rename_label(self, old: str, label: Label) -> None:
        look = ["--color", label.color, "--description", label.description]
        gh.run(["label", "edit", old, "--name", label.name, *look], self.repo)

    def delete_label(self, name: str) -> None:
        gh.run(["label", "delete", name, "--yes"], self.repo)

    def carrying(
        self, name: str, *, closed: bool, change_requests: bool
    ) -> list[tuple[int, list[str]]]:
        # `gh issue list --label` is a search, which stops at 1000 results.
        state = "all" if closed else "open"
        kept = "" if change_requests else " | select(.pull_request == null)"
        every = gh.api(
            f"issues?labels={quote(name)}&state={state}&per_page=100",
            self.repo,
            "--paginate",
            "--jq",
            f".[]{kept} | {{number, labels: [.labels[].name]}}",
        )
        found = map(json.loads, every.splitlines())
        return [(int(issue["number"]), list(issue["labels"])) for issue in found]

    def give_label(self, number: int, name: str) -> None:
        added = ["-f", f"labels[]={name}", "--silent"]
        gh.api(f"issues/{number}/labels", self.repo, *added)

    def has_commit(self, sha: str) -> bool:
        return gh.has_commit(sha, self.repo)

    def links(self, issue_url: str | None = None) -> GitHubAddresses:
        if issue_url is None:
            return GitHubAddresses(gh.repo_url(self.repo))
        return GitHubAddresses(home_of(issue_url))
