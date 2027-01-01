"""GitHub, the first host: the only code that knows `gh`, its arguments, its JSON fields
and GitHub's links."""

from __future__ import annotations

import base64
import contextlib
import json
import re
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from datetime import date, timedelta
from functools import cached_property
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import quote, urlsplit

from pacenotes import gh, git
from pacenotes.host import (
    CLOSED,
    COMMENT,
    FAILED,
    OPEN,
    PASSED,
    PENDING,
    REVIEW,
    SKIPPED,
    THREAD,
    ChangeRequest,
    Check,
    Discussion,
    HostError,
    IncompleteRead,
    Inheritance,
    InheritedTemplate,
    Organization,
    OutdatedBranch,
    Remark,
    Repository,
    Settings,
    Shared,
    Thread,
    Words,
)
from pacenotes.issues import Comment, Issue
from pacenotes.schema import Label
from pacenotes.templates import GITHUB_LAYOUT, PR_FOLDERS

CLOSED_BY = "closedByPullRequestsReferences"
VIEW_FIELDS = (
    f"number,title,state,stateReason,closedAt,url,labels,body,createdAt,blockedBy,"
    f"{CLOSED_BY}"
)
LIST_FIELDS = (
    "number,title,state,stateReason,closedAt,labels,body,createdAt,url,blockedBy"
)
LABEL_FIELDS = "name,color,description"
PULL_FIELDS = (
    "number,url,state,isDraft,mergedAt,baseRefName,headRefName,headRefOid,isCrossRepository,body,"
    "comments,closingIssuesReferences"
)
MERGED_FIELDS = (
    "number,url,state,isDraft,mergedAt,baseRefName,headRefName,isCrossRepository,body,"
    "closingIssuesReferences,mergeCommit"
)
MERGED_LIMIT = 1000
MERGEABLE_WAIT = (1, 2, 3)
EDITABLE_ISSUE = """
query($owner:String!, $name:String!, $number:Int!) {
  repository(owner:$owner, name:$name) {
    issue(number:$number) { body viewerCanUpdate }
  }
}
"""
ISSUE_PAGE = """
query($owner:String!, $name:String!, $after:String, $states:[IssueState!]) {
  repository(owner:$owner, name:$name) {
    issues(first:100, after:$after, states:$states,
           orderBy:{field:CREATED_AT,direction:DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number title state stateReason closedAt body createdAt url
        labels(first:100) { nodes { name color description } }
        blockedBy(first:100) { nodes { number state url } }
      }
    }
  }
}
"""
BRANCH_FIELDS = (
    "number,url,state,isDraft,baseRefName,headRefName,isCrossRepository,body,title"
)
METHODS = {
    "squash": "allow_squash_merge",
    "rebase": "allow_rebase_merge",
    "merge": "allow_merge_commit",
}
MESSAGES = {"squash": "squash_merge_commit_message", "merge": "merge_commit_message"}
MERGE_TEXT = (
    "query($id:ID!,$method:PullRequestMergeMethod!){node(id:$id){"
    "... on PullRequest{viewerMergeBodyText(mergeType:$method)}}}"
)
EARLIER_CHECKS = (
    "query($owner:String!,$name:String!,$number:Int!,$before:String){repository(owner:$owner,"
    "name:$name){pullRequest(number:$number){headRefOid "
    "commits(last:100,before:$before){"
    "totalCount pageInfo{hasPreviousPage startCursor} nodes{commit{oid "
    "statusCheckRollup{state}}}}}}}"
)
TOOK_PART_IN_TOPIC = ("author:@me", "commenter:@me")
TOOK_PART = (*TOOK_PART_IN_TOPIC, "reviewed-by:@me")
SEARCHED = 1000
UPSTREAM_NOW = """
query($owner:String!, $name:String!) {
  repository(owner:$owner, name:$name) { nameWithOwner }
}
"""
SEARCH = """
query($search:String!, $after:String) {
  search(query:$search, type:ISSUE, first:100, after:$after) {
    count: issueCount
    pageInfo { hasNextPage endCursor }
    nodes {
      __typename
      ... on Issue { number }
      ... on PullRequest { number }
    }
  }
}
"""
SEARCH_TOPICS = """
query($search:String!, $after:String) {
  search(query:$search, type:DISCUSSION, first:100, after:$after) {
    count: discussionCount
    pageInfo { hasNextPage endCursor }
    nodes { __typename ... on Discussion { number } }
  }
}
"""
"""Apart from SEARCH, which a server without Discussions would refuse with it."""
SAID = """
  id url body createdAt publishedAt viewerDidAuthor authorAssociation
  author { __typename login }
  reactionGroups { viewerHasReacted }
"""
DISCUSSION = f"""
query($owner:String!, $name:String!, $number:Int!, $comments:String,
      $reviews:String, $reviewThreads:String) {{
  viewer {{ login }}
  repository(owner:$owner, name:$name) {{
    issueOrPullRequest(number:$number) {{
      __typename
      ... on Issue {{
        title url state closedAt viewerDidAuthor
        comments(first:100, after:$comments) {{
          pageInfo {{ hasNextPage endCursor }}
          nodes {{ {SAID} }}
        }}
      }}
      ... on PullRequest {{
        title url state closedAt viewerDidAuthor mergeable
        comments(first:100, after:$comments) {{
          pageInfo {{ hasNextPage endCursor }}
          nodes {{ {SAID} }}
        }}
        reviews(first:100, after:$reviews) {{
          pageInfo {{ hasNextPage endCursor }}
          nodes {{ {SAID} state submittedAt authorCanPushToRepository }}
        }}
        reviewThreads(first:50, after:$reviewThreads) {{
          pageInfo {{ hasNextPage endCursor }}
          nodes {{ id isResolved comments(last:50) {{ nodes {{ {SAID} state }} }} }}
        }}
        timelineItems(last:50, itemTypes:[HEAD_REF_FORCE_PUSHED_EVENT]) {{
          nodes {{
            ... on HeadRefForcePushedEvent {{ createdAt actor {{ login }} }}
          }}
        }}
        commits(last:100) {{
          nodes {{
            commit {{
              committedDate
              author {{ user {{ login }} }}
              committer {{ user {{ login }} }}
            }}
          }}
        }}
      }}
    }}
  }}
}}
"""
MERGEABLE = """
query($owner:String!, $name:String!, $number:Int!) {
  repository(owner:$owner, name:$name) { pullRequest(number:$number) { mergeable } }
}
"""
CONFLICTS = {"CONFLICTING": True, "MERGEABLE": False}
THREAD_OF = """
query($thread:ID!) {
  node(id:$thread) {
    ... on PullRequestReviewThread {
      pullRequest { number repository { nameWithOwner } }
    }
  }
}
"""
REPLY = """
mutation($thread:ID!, $body:String!) {
  addPullRequestReviewThreadReply(
    input:{pullRequestReviewThreadId:$thread, body:$body}
  ) { comment { url state } }
}
"""
TOPIC = f"""
query($owner:String!, $name:String!, $number:Int!, $after:String) {{
  repository(owner:$owner, name:$name) {{
    discussion(number:$number) {{
      title url closed closedAt viewerDidAuthor
      comments(first:50, after:$after) {{
        pageInfo {{ hasNextPage endCursor }}
        nodes {{
          {SAID} deletedAt
          replies(first:100) {{
            pageInfo {{ hasNextPage endCursor }}
            nodes {{ {SAID} deletedAt }}
          }}
        }}
      }}
    }}
  }}
}}
"""
REPLIES = f"""
query($comment:ID!, $after:String) {{
  node(id:$comment) {{
    ... on DiscussionComment {{
      replies(first:100, after:$after) {{
        pageInfo {{ hasNextPage endCursor }}
        nodes {{ {SAID} deletedAt }}
      }}
    }}
  }}
}}
"""
TOPIC_ID = """
query($owner:String!, $name:String!, $number:Int!) {
  repository(owner:$owner, name:$name) { discussion(number:$number) { id } }
}
"""
TOPIC_OF = """
query($thread:ID!) {
  node(id:$thread) {
    ... on DiscussionComment { id replyTo { id } discussion { id } }
  }
}
"""
REPLY_IN_TOPIC = """
mutation($topic:ID!, $thread:ID, $body:String!) {
  addDiscussionComment(
    input:{discussionId:$topic, replyToId:$thread, body:$body}
  ) { comment { url } }
}
"""
SITE = "web-flow"
"""The committer of a commit made on GitHub's site."""
MAINTAINERS = {"OWNER", "MEMBER", "COLLABORATOR"}
VERDICTS = {"APPROVED": "approved", "CHANGES_REQUESTED": "changes requested"}
CLOSED_AS = {"NOT_PLANNED": "turned down", "DUPLICATE": "duplicate"}
RUN = re.compile(r"https://\S+/actions/runs/\d+")
BUCKETS = {"pass": PASSED, "fail": FAILED, "cancel": FAILED, "skipping": SKIPPED}
CHECKS_FAILING, CHECKS_PENDING = 1, 8
OWNERS_REPOSITORY = ".github"
RAW = "Accept: application/vnd.github.raw"
PR_TEMPLATE = "pull_request_template"
TEMPLATES_BRANCH = "pacenotes-templates"
REPOSITORY_FIELDS = (
    ".[] | {full_name, archived, fork, push: (.permissions.push // false)}"
)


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


def change_request_of(
    item: Mapping[str, Any],
    number: int = 0,
    is_fork: Callable[[str], bool] | None = None,
) -> ChangeRequest:
    """The change request gh gives, `number` when it was asked for by it, `is_fork`
    whether a repository is the one the branches are pushed to, when that is another."""
    source = str((item.get("headRepository") or {}).get("nameWithOwner") or "")
    another = bool(item.get("isCrossRepository"))
    url = str(item.get("url", ""))
    issues = f"{url.rsplit('/pull/', 1)[0]}/issues/"
    return ChangeRequest(
        number=int(item.get("number") or number),
        url=url,
        state=str(item.get("state") or "").lower(),
        draft=bool(item.get("isDraft")),
        merged_at=str(item.get("mergedAt") or ""),
        base=str(item.get("baseRefName") or ""),
        head=str(item.get("headRefName") or ""),
        head_commit=str(item.get("headRefOid") or ""),
        from_fork=another if is_fork is None else not is_fork(source),
        body=str(item.get("body") or "").replace("\r\n", "\n"),
        closes=tuple(
            int(reference["number"])
            for reference in item.get("closingIssuesReferences") or []
            if str(reference["url"]).startswith(issues)
        ),
        comments=tuple(comment_of(comment) for comment in item.get("comments") or []),
        merge_commit=str((item.get("mergeCommit") or {}).get("oid") or ""),
        title=str(item.get("title") or ""),
    )


def remark_of(item: Mapping[str, Any], kind: str) -> Remark:
    author = item.get("author") or {}
    return Remark(
        kind,
        str(author.get("login") or "ghost"),
        # Of a review, only `submittedAt` is when it was sent; of its comments,
        # `publishedAt`; `createdAt` is when either was drafted.
        str(item.get("submittedAt") or item.get("publishedAt") or item["createdAt"]),
        str(item.get("body") or "").replace("\r\n", "\n"),
        str(item["url"]),
        own=bool(item.get("viewerDidAuthor")),
        bot=author.get("__typename") == "Bot",
        maintainer=item.get("authorAssociation") in MAINTAINERS
        or bool(item.get("authorCanPushToRepository")),
        verdict=VERDICTS.get(str(item.get("state")), "") if kind == REVIEW else "",
        reacted=any(
            group.get("viewerHasReacted") for group in item.get("reactionGroups") or []
        ),
    )


def _said_in_reviews(reviews: Iterable[Mapping[str, Any]]) -> Iterator[Remark]:
    """The reviews that say something by themselves: one that only opens threads is told
    by them, one not submitted yet is nobody's word."""
    for item in reviews:
        remark = remark_of(item, REVIEW)
        if item.get("state") != "PENDING" and (remark.verdict or remark.body.strip()):
            yield remark


def _thread_of(item: Mapping[str, Any]) -> Thread:
    said = [x for x in item["comments"]["nodes"] if x.get("state") != "PENDING"]
    remarks = tuple(remark_of(x, THREAD) for x in said)
    return Thread(str(item["id"]), bool(item["isResolved"]), remarks)


def _under(comment: Mapping[str, Any], replies: Iterable[Mapping[str, Any]]) -> Thread:
    """A comment of a Discussion with its replies: GitHub keeps a deleted one, emptied,
    while it has replies."""
    said = [(comment, COMMENT), *((reply, THREAD) for reply in replies)]
    remarks = tuple(remark_of(x, kind) for x, kind in said if not x["deletedAt"])
    return Thread(str(comment["id"]), False, remarks)


def _pushed(item: Mapping[str, Any], viewer: str) -> str:
    """The last push the user is known to have made: a forced one, or the last commit
    of theirs. A forced push by someone else may have made again those before it."""
    forced = [
        ((event.get("actor") or {}).get("login"), str(event["createdAt"]))
        for event in (item.get("timelineItems") or {}).get("nodes") or []
    ]
    redone = max((when for who, when in forced if who != viewer), default="")
    pushes = [when for who, when in forced if who == viewer]
    for node in (item.get("commits") or {}).get("nodes") or []:
        commit, when = node["commit"], str(node["commit"]["committedDate"])
        author, committer = (
            ((commit.get(role) or {}).get("user") or {}).get("login")
            for role in ("author", "committer")
        )
        known = {author, committer} - {None}
        by_viewer = committer == viewer or (
            author == viewer and committer in (None, SITE)
        )
        if (by_viewer or not known) and when > redone:
            pushes.append(when)
    return max(pushes, default="")


def inherited_paths(paths: Iterable[str]) -> list[tuple[str, bool]]:
    """The files of an owner's `.github` repository GitHub reads as templates, each
    with whether it is a pull request's: the issue templates' folder, then the pull
    request template's places."""
    issues = PurePosixPath(GITHUB_LAYOUT.issues)
    found: list[tuple[str, bool]] = []
    for path in map(PurePosixPath, sorted(paths)):
        if path.parent == issues and path.suffix.lower() == ".md":
            found.append((str(path), False))
    for folder in map(PurePosixPath, PR_FOLDERS):
        for path in map(PurePosixPath, sorted(paths)):
            named = path.parent == folder and path.stem.lower() == PR_TEMPLATE
            inside = (
                path.parent.parent == folder and path.parent.name.lower() == PR_TEMPLATE
            )
            if (named or inside) and path.suffix.lower() in (".md", ".txt"):
                found.append((str(path), True))
    return found


def _blobs(source: str, ref: str) -> list[str]:
    """The paths of the files of a repository at that ref."""
    tree = gh.run_json(["api", f"repos/{source}/git/trees/{ref}?recursive=1"])
    return [str(x["path"]) for x in tree.get("tree") or [] if x["type"] == "blob"]


def _templates_in(
    source: str, about: Mapping[str, Any]
) -> tuple[InheritedTemplate, ...]:
    """The templates of an owner's `.github` repository, `about` its own JSON."""
    ref = quote(str(about.get("default_branch") or "HEAD"), safe="")

    def text(path: str) -> str:
        raw = ["api", "-H", RAW, f"repos/{source}/contents/{quote(path)}?ref={ref}"]
        return gh.run(raw).replace("\r\n", "\n")

    try:
        return tuple(
            InheritedTemplate(path, text(path), change_request)
            for path, change_request in inherited_paths(_blobs(source, ref))
        )
    except gh.GhError as error:
        if _empty(error):
            return ()
        raise HostError(f"{source} cannot be read: {error}") from None


def _empty(error: gh.GhError) -> bool:
    """Whether GitHub refused because the repository has no commit yet."""
    return "HTTP 409" in str(error)


def _shared(org: str, admin: bool) -> Shared:
    """The organization's `.github` repository, as the user can reach it: GitHub
    answers a private one out of reach as a missing one, but to an owner."""
    source = f"{org}/{OWNERS_REPOSITORY}"
    try:
        about = gh.run_json(["api", f"repos/{source}"])
    except gh.GhError as error:
        if "HTTP 404" in str(error):
            return Shared(source, maybe_hidden=not admin)
        raise HostError(f"{source} cannot be read: {error}") from None
    push = bool((about.get("permissions") or {}).get("push"))
    if about.get("private"):
        return Shared(source, exists=True, private=True, can_push=push)
    return Shared(source, True, False, push, _templates_in(source, about))


def _ref(source: str, branch: str) -> str:
    found = gh.run_json(["api", f"repos/{source}/git/ref/heads/{quote(branch)}"])
    return str(found["object"]["sha"])


def _head(source: str, branch: str) -> str:
    """The commit `branch` is at, an empty repository given its first one, the README
    GitHub gives a repository it creates: a branch starts only from a commit."""
    try:
        return _ref(source, branch)
    except gh.GhError as error:
        if not _empty(error):
            raise
    readme = base64.b64encode(f"# {source.split('/')[1]}\n".encode()).decode()
    put = ["api", "-X", "PUT", f"repos/{source}/contents/README.md"]
    made = gh.run_json(
        [*put, "-f", "message=Initial commit", "-f", f"content={readme}"]
    )
    return str(made["commit"]["sha"])


def _post(path: str, data: Mapping[str, Any]) -> Any:
    with gh.body_file(json.dumps(data)) as given:
        return gh.run_json(["api", "-X", "POST", path, "--input", given])


def _comment_path(comment: Comment) -> str:
    return f"issues/comments/{comment.url.rsplit('issuecomment-', 1)[-1]}"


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
    repository gh finds from the current directory; `fork`, the one the branches are
    pushed to when it is another, both on `hostname`."""

    name = "GitHub"
    comment_limit = 262_144
    lacks: frozenset[str] = frozenset()
    words = Words("pull request", "PR", "#")
    layout = GITHUB_LAYOUT

    def __init__(self, repo: str | None, fork: str = "", hostname: str = "") -> None:
        gh.hostname = hostname or gh.hostname
        self.repo = repo
        self.fork = fork

    @cached_property
    def _itself(self) -> Mapping[str, Any]:
        return dict(json.loads(gh.api("", self.repo)))

    @cached_property
    def _permissions(self) -> Mapping[str, Any]:
        return dict(self._itself.get("permissions") or {})

    def may_label(self) -> bool:
        return bool(self._permissions.get("triage"))

    def may_push(self) -> bool:
        return bool(self._permissions.get("push"))

    def uses_pacenotes(self) -> bool:
        return True

    def may_merge(self, number: int) -> bool:
        return self.may_push()

    @cached_property
    def _forked(self) -> Mapping[str, Any]:
        return dict(json.loads(gh.api("", self.fork)))

    @cached_property
    def _fork_now(self) -> str:
        """The fork's present name: GitHub sends the one it had to it, so the address
        of `origin` may still say that one."""
        return str(self._forked.get("full_name") or self.fork)

    def own_fork(self) -> GitHub | None:
        if not self.fork or self._forked.get("has_pull_requests") is False:
            return None
        return GitHub(self._fork_now)

    def mentioned(self, text: str) -> list[str]:
        names = {gh.repo_name(self.repo), str(self._itself.get("full_name") or "")}
        name = f"(?:{'|'.join(re.escape(n) for n in sorted(names) if n)})"
        named = rf"(?<![\w./-]){name}#\d+|/{name}/(?:issues|pull|discussions)/\d+"
        return [told.lstrip("/") for told in re.findall(named, text, re.I)]

    def close_change_request(self, number: int) -> None:
        gh.run(["pr", "close", str(number)], self.repo)

    def _is_fork(self, name: str) -> bool:
        lowered = name.lower()
        return bool(name) and (
            lowered == self.fork.lower() or lowered == self._fork_now.lower()
        )

    def _request_of(self, item: Mapping[str, Any], number: int = 0) -> ChangeRequest:
        return change_request_of(item, number, self._is_fork if self.fork else None)

    def _fields(self, fields: str) -> str:
        return f"{fields},headRepository" if self.fork else fields

    @staticmethod
    def logged_in(hostname: str) -> bool:
        return gh.logged_in(hostname)

    def issue(self, number: int, *, comments: bool = False) -> Issue:
        fields = VIEW_FIELDS + (",comments" if comments else "")
        view = ["issue", "view", str(number), "--json", fields]
        return issue_of(gh.run_json(view, self.repo), number)

    def issues(
        self, *, closed: bool = False, words: str = "", limit: int | None = 500
    ) -> list[Issue]:
        if limit is None and not words:
            return self._pages_of_issues(closed)
        if limit is None:
            raise gh.GhError("GitHub issue search needs a result limit")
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

    def _pages_of_issues(self, closed: bool) -> list[Issue]:
        # gh issue list drops every page it read if any later page fails.
        target = urlsplit(gh.repo_url(self.repo))
        owner, name = target.path.strip("/").split("/")
        args = [
            "api",
            "graphql",
            "--hostname",
            target.netloc,
            "-f",
            f"query={ISSUE_PAGE}",
            "-f",
            f"owner={owner}",
            "-f",
            f"name={name}",
        ]
        if not closed:
            args += ["-f", "states[]=OPEN"]
        read: list[Issue] = []
        cursor = ""
        while True:
            try:
                after = ["-f", f"after={cursor}"] if cursor else []
                response = gh.run_json([*args, *after])
                page = response["data"]["repository"]["issues"]
                info = page["pageInfo"]
                batch = [
                    issue_of({**node, "labels": node["labels"]["nodes"]})
                    for node in page["nodes"]
                ]
                if not info["hasNextPage"]:
                    return read + batch
                following = info["endCursor"]
                if not following or following == cursor:
                    raise gh.GhError("missing or repeated issue cursor")
            except (
                gh.GhError,
                KeyError,
                TypeError,
                ValueError,
                AttributeError,
            ) as error:
                if not cursor:
                    raise gh.GhError(str(error)) from None
                raise IncompleteRead(str(error), read) from None
            read.extend(batch)
            cursor = following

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

    def editable_body(self, number: int) -> tuple[str, bool]:
        target = urlsplit(gh.repo_url(self.repo))
        owner, name = target.path.strip("/").split("/")
        asked = ["api", "graphql", "--hostname", target.netloc]
        asked += ["-f", f"query={EDITABLE_ISSUE}", "-f", f"owner={owner}"]
        found = gh.run_json([*asked, "-f", f"name={name}", "-F", f"number={number}"])
        issue = ((found.get("data") or {}).get("repository") or {}).get("issue")
        if not issue:
            raise HostError(f"#{number} cannot be read to be edited")
        return str(issue["body"] or ""), bool(issue["viewerCanUpdate"])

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

    def own_labels(self) -> list[Label]:
        return self.labels()

    def inherited_labels(self) -> list[Label]:
        return []

    def inherited(self) -> Inheritance:
        owner, name = gh.repo_name(self.repo).split("/", 1)
        source = f"{owner}/{OWNERS_REPOSITORY}"
        if name.lower() == OWNERS_REPOSITORY:
            return Inheritance()
        try:
            about = gh.run_json(["api", f"repos/{source}"])
        except gh.GhError as error:
            if "HTTP 404" in str(error):
                raise HostError(f"{source} is missing, or private") from None
            raise HostError(f"{source} cannot be read: {error}") from None
        if about.get("private"):
            raise HostError(f"{source} is private: GitHub shares none of it")
        return Inheritance(source, _templates_in(source, about))

    def organization(self) -> Organization | None:
        owner = json.loads(gh.api("", self.repo)).get("owner") or {}
        if owner.get("type") != "Organization":
            return None
        org = str(owner["login"])
        try:
            paged = ["api", "--paginate", f"orgs/{org}/repos?per_page=100&type=all"]
            listed = gh.run([*paged, "--jq", REPOSITORY_FIELDS])
            about = gh.run_json(["api", f"orgs/{org}"])
        except gh.GhError as error:
            raise HostError(f"{org}'s repositories cannot be read: {error}") from None
        repositories = tuple(
            Repository(
                str(item["full_name"]),
                bool(item.get("archived")),
                bool(item.get("fork")),
                bool(item.get("push")),
            )
            for item in map(json.loads, listed.splitlines())
        )
        try:
            role = gh.run_json(["api", f"user/memberships/orgs/{org}"]).get("role")
        except gh.GhError:
            role = ""
        public = about.get("members_can_create_public_repositories") is True
        site = str(owner.get("html_url") or f"https://github.com/{org}")
        settings = f"{site.rsplit('/', 1)[0]}/organizations/{org}/settings"
        return Organization(
            org,
            repositories,
            _shared(org, role == "admin"),
            role == "admin" or (role == "member" and public),
            f"{settings}/repository-defaults",
        )

    def sibling(self, repository: str) -> GitHub:
        return GitHub(repository)

    def own_templates(self) -> tuple[bool, bool]:
        try:
            blobs = _blobs(gh.repo_name(self.repo), "HEAD")
        except gh.GhError as error:
            if "HTTP 409" in str(error) or "HTTP 404" in str(error):
                return False, False
            raise HostError(f"its templates cannot be read: {error}") from None
        issues = PurePosixPath(GITHUB_LAYOUT.issues)
        return (
            any(PurePosixPath(path).parent == issues for path in blobs),
            any(change_request for _, change_request in inherited_paths(blobs)),
        )

    def share_templates(
        self, files: Mapping[str, str], message: str, title: str, body: str
    ) -> str:
        org = gh.repo_name(self.repo).split("/", 1)[0]
        source = f"{org}/{OWNERS_REPOSITORY}"
        try:
            about = gh.run_json(["api", f"repos/{source}"])
        except gh.GhError as error:
            if "HTTP 404" not in str(error):
                raise
            created = ["api", "-X", "POST", f"orgs/{org}/repos"]
            created += ["-f", f"name={OWNERS_REPOSITORY}", "-F", "private=false"]
            try:
                about = gh.run_json([*created, "-F", "auto_init=true"])
            except gh.GhError as refused:
                if "HTTP 422" not in str(refused):
                    raise
                raise HostError(
                    f"{source} exists, private and out of your reach: its templates "
                    f"reach no repository, and none is written there"
                ) from None
        return GitHub(source)._propose(about, files, message, title, body)

    def templates(self) -> tuple[InheritedTemplate, ...]:
        source = gh.repo_name(self.repo)
        return _templates_in(source, gh.run_json(["api", f"repos/{source}"]))

    def propose_templates(
        self, files: Mapping[str, str], message: str, title: str, body: str
    ) -> str:
        about = gh.run_json(["api", f"repos/{gh.repo_name(self.repo)}"])
        return self._propose(about, files, message, title, body)

    def _propose(
        self,
        about: Mapping[str, Any],
        files: Mapping[str, str],
        message: str,
        title: str,
        body: str,
    ) -> str:
        """`propose_templates`, `about` the repository's own JSON."""
        source = gh.repo_name(self.repo)
        default = str(about["default_branch"])
        refs = f"repos/{source}/git/refs"
        moved = ["api", "-X", "PATCH", f"{refs}/heads/{TEMPLATES_BRANCH}"]
        listed = ["pr", "list", "--head", TEMPLATES_BRANCH, "--state", "open"]
        still_open = gh.run_json([*listed, "--json", "url"], source)
        if still_open:
            parent = _ref(source, TEMPLATES_BRANCH)
        else:
            parent = _head(source, default)
            try:
                made_ref = ["api", "-X", "POST", refs]
                made_ref += ["-f", f"ref=refs/heads/{TEMPLATES_BRANCH}"]
                gh.run([*made_ref, "-f", f"sha={parent}"])
            except gh.GhError as error:
                if "HTTP 422" not in str(error):
                    raise
                gh.run([*moved, "-f", f"sha={parent}", "-F", "force=true"])
        base = gh.run_json(["api", f"repos/{source}/git/commits/{parent}"])
        blobs = [
            {"path": path, "mode": "100644", "type": "blob", "content": text}
            for path, text in files.items()
        ]
        tree = _post(
            f"repos/{source}/git/trees",
            {"base_tree": base["tree"]["sha"], "tree": blobs},
        )
        if tree["sha"] != base["tree"]["sha"]:
            made = _post(
                f"repos/{source}/git/commits",
                {"message": message, "tree": tree["sha"], "parents": [parent]},
            )
            gh.run([*moved, "-f", f"sha={made['sha']}"])
        if still_open:
            return str(still_open[0]["url"])
        create = ["pr", "create", "--head", TEMPLATES_BRANCH, "--base", default]
        with gh.body_file(body) as path:
            made_pr = gh.run([*create, "--title", title, "--body-file", path], source)
        return made_pr.strip().splitlines()[-1]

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
    ) -> list[tuple[int, list[str], bool]]:
        # `gh issue list --label` is a search, which stops at 1000 results.
        state = "all" if closed else "open"
        kept = "" if change_requests else " | select(.pull_request == null)"
        every = gh.api(
            f"issues?labels={quote(name)}&state={state}&per_page=100",
            self.repo,
            "--paginate",
            "--jq",
            f".[]{kept} | {{number, labels: [.labels[].name], "
            f"pull: (.pull_request != null)}}",
        )
        found = map(json.loads, every.splitlines())
        return [
            (int(item["number"]), list(item["labels"]), bool(item.get("pull")))
            for item in found
        ]

    def give_label(self, number: int, name: str, *, change_request: bool) -> None:
        added = ["-f", f"labels[]={name}", "--silent"]
        gh.api(f"issues/{number}/labels", self.repo, *added)

    def has_commit(self, sha: str) -> bool:
        return gh.has_commit(sha, self.repo)

    def file(self, path: str, branch: str) -> str | None:
        there = f"contents/{quote(path)}?ref={quote(branch, safe='')}"
        try:
            return gh.api(there, self.repo, "-H", RAW)
        except gh.GhError as error:
            if "HTTP 404" in str(error) and "No commit found" not in str(error):
                return None
            raise

    def links(self, issue_url: str | None = None) -> GitHubAddresses:
        if issue_url is None:
            return GitHubAddresses(gh.repo_url(self.repo))
        return GitHubAddresses(home_of(issue_url))

    def settings(self) -> Settings:
        item = json.loads(gh.api("", self.repo))
        return Settings(
            default_branch=str(item.get("default_branch") or ""),
            methods=frozenset(name for name, key in METHODS.items() if item.get(key)),
            describing=frozenset(
                name for name, key in MESSAGES.items() if item.get(key) == "PR_BODY"
            ),
            deletes_merged=not self.fork and bool(item.get("delete_branch_on_merge")),
        )

    def change_requests(
        self, branch: str, *, closed: bool = False
    ) -> list[ChangeRequest]:
        # Forks can fill the entire result before the repository's own branch.
        return self._listed("--head", branch, "--state", "all" if closed else "open")

    def my_change_requests(self) -> list[ChangeRequest]:
        return self._listed("--author", "@me", "--state", "open")

    def head_ref(self, number: int) -> str:
        return f"refs/pull/{number}/head"

    def _listed(self, *asked: str) -> list[ChangeRequest]:
        limit = 100
        fields = self._fields(BRANCH_FIELDS)
        while True:
            args = ["pr", "list", *asked, "--limit", str(limit), "--json", fields]
            found = gh.run_json(args, self.repo)
            if len(found) < limit:
                return [self._request_of(item) for item in found]
            limit *= 2

    def source_url(self, request: ChangeRequest, *, ssh: bool = False) -> str:
        home = request.url.rsplit("/pull/", 1)[0]
        root = home.rsplit("/", 2)[0]
        if not request.from_fork:
            return f"{root}/{self.fork}" if self.fork else home
        view = ["pr", "view", str(request.number), "--json", "headRepository"]
        source = gh.run_json(view, self.repo).get("headRepository") or {}
        path = source.get("nameWithOwner")
        return f"{root}/{path}" if path else ""

    def change_request(self, number: int) -> ChangeRequest:
        view = ["pr", "view", str(number), "--json", self._fields(PULL_FIELDS)]
        return self._request_of(gh.run_json(view, self.repo), number)

    def merged_into(
        self, base: str, since: str, *, split: str | None = None
    ) -> list[ChangeRequest]:
        if split and since < split:
            previous = date.fromisoformat(split) - timedelta(days=1)
            return self._merged(base, f"{since}..{previous}") + self._merged(
                base, f">={split}"
            )
        return self._merged(base, f">={since}")

    def _merged(self, base: str, dates: str) -> list[ChangeRequest]:
        listed = ["pr", "list", "--base", base, "--state", "merged"]
        searched = ["--search", f"merged:{dates}", "--limit", str(MERGED_LIMIT)]
        fields = self._fields(MERGED_FIELDS)
        found = gh.run_json([*listed, *searched, "--json", fields], self.repo)
        if len(found) >= MERGED_LIMIT:
            raise HostError(
                f"GitHub search reached the limit of {MERGED_LIMIT} merged PRs. "
                "Results may be incomplete. Use --since REF to review a shorter range."
            )
        return [self._request_of(item) for item in found]

    def state(self, number: int) -> str:
        view = ["pr", "view", str(number), "--json", "state"]
        item = gh.run_json(view, self.repo)
        if not isinstance(item, dict) or item.get("state") not in (
            "OPEN",
            "CLOSED",
            "MERGED",
        ):
            raise HostError("missing or unreadable pull request state")
        return str(item["state"]).lower()

    def open_change_request(
        self, base: str, head: str, title: str, body: str
    ) -> ChangeRequest:
        if self.fork:
            return self._open_from_fork(base, head, title, body)
        create = ["pr", "create", "--draft", "--base", base, "--head", head]
        with gh.body_file(body) as path:
            made = gh.run([*create, "--title", title, "--body-file", path], self.repo)
        url = made.strip().splitlines()[-1]
        number = int(url.rstrip("/").rsplit("/", 1)[-1])
        return ChangeRequest(number, url, draft=True, base=base, head=head, body=body)

    def _open_from_fork(
        self, base: str, head: str, title: str, body: str
    ) -> ChangeRequest:
        """Opens it from the fork through the API: `gh pr create` takes no fork an
        organization owns. Such a fork cannot let the maintainers push to the branch,
        which any other does, as `gh pr create` has it."""
        owner, name = self._fork_now.split("/", 1)
        fields = ["title", title], ["head", f"{owner}:{head}"], ["base", base]
        sent = [arg for key, value in fields for arg in ("-f", f"{key}={value}")]
        if gh.repo_name(self.repo).split("/", 1)[0].lower() == owner.lower():
            sent += ["-f", f"head_repo={name}"]
        with gh.body_file(body) as path:
            post = ["-X", "POST", *sent, "-F", f"body=@{path}", "-F", "draft=true"]
            try:
                shared = [*post, "-F", "maintainer_can_modify=true"]
                made = gh.api("pulls", self.repo, *shared)
            except gh.GhError as error:
                if "fork collab" not in str(error).lower():
                    raise
                made = gh.api("pulls", self.repo, *post)
        item = json.loads(made)
        number, url = int(item["number"]), str(item["html_url"])
        return ChangeRequest(number, url, draft=True, base=base, head=head, body=body)

    def edit_change_request(
        self, number: int, *, title: str | None = None, body: str | None = None
    ) -> None:
        with gh.body_file(body or "") as path:
            edit = [
                *(["--title", title] if title is not None else []),
                *(["--body-file", path] if body is not None else []),
            ]
            if edit:
                gh.run(["pr", "edit", str(number), *edit], self.repo)

    def mark_ready(self, number: int) -> None:
        gh.run(["pr", "ready", str(number)], self.repo)

    def behind(self, number: int) -> int:
        view = ["pr", "view", str(number), "--json", "baseRefName,headRefOid"]
        pull = gh.run_json(view, self.repo)
        compared = f"compare/{quote(pull['baseRefName'])}...{pull['headRefOid']}"
        return int(gh.api(compared, self.repo, "--jq", ".behind_by"))

    def merge_message(self, number: int, method: str) -> str:
        node = gh.run_json(["pr", "view", str(number), "--json", "id"], self.repo)
        asked = {"query": MERGE_TEXT, "id": node["id"], "method": method.upper()}
        fields = [a for name, value in asked.items() for a in ("-f", f"{name}={value}")]
        answer = json.loads(gh.run(["api", "graphql", *fields]))
        text = str(answer["data"]["node"]["viewerMergeBodyText"])
        return text.replace("\r\n", "\n")

    def merged_to(self, request: ChangeRequest, address: str) -> bool:
        url = request.url
        if self.fork:
            url = f"{self.source_url(request)}/pull/{request.number}"
        return git.hosted_destination(address, url, f"/pull/{request.number}")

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
        merge = [
            "pr",
            "merge",
            str(number),
            f"--{method}",
            "--match-head-commit",
            expected_head,
        ]
        try:
            if message is None:
                gh.run(merge, self.repo)
                return
            with gh.body_file(message) as path:
                gh.run([*merge, "--body-file", path], self.repo)
        except gh.GhError as error:
            if self._outdated(number, method):
                raise OutdatedBranch(str(error)) from None
            raise

    def _outdated(self, number: int, method: str) -> bool:
        """Whether bringing its branch up to date is what a refused merge waits for,
        asked again while GitHub computes whether the pull request can be merged."""
        item: Any = None
        with contextlib.suppress(HostError, json.JSONDecodeError):
            for delay in (0, *MERGEABLE_WAIT):
                time.sleep(delay)
                item = json.loads(gh.api(f"pulls/{number}", self.repo))
                if not isinstance(item, dict) or item.get("mergeable", "") is not None:
                    break
        if not isinstance(item, dict):
            return False
        return (
            item.get("mergeable") is False
            or item.get("mergeable_state") == "behind"
            or (method == "rebase" and item.get("rebaseable") is False)
        )

    def comment(self, number: int, body: str) -> str:
        with gh.body_file(body) as path:
            post = ["pr", "comment", str(number), "--body-file", path]
            return gh.run(post, self.repo).strip()

    def edit_comment(self, comment: Comment, body: str) -> None:
        with gh.body_file(body) as path:
            patch = ["-X", "PATCH", "-F", f"body=@{path}", "--silent"]
            gh.api(_comment_path(comment), self.repo, *patch)

    def delete_comment(self, comment: Comment) -> None:
        gh.api(_comment_path(comment), self.repo, "-X", "DELETE", "--silent")

    def _ci_seen(self, number: int) -> bool:
        """Whether a check or a status was reported on one of the pull request's
        commits."""
        owner, name = gh.repo_name(self.repo).split("/", 1)
        args = ["api", "graphql", "-f", f"query={EARLIER_CHECKS}"]
        fields = [
            "-f",
            f"owner={owner}",
            "-f",
            f"name={name}",
            "-F",
            f"number={number}",
        ]
        before: list[str] = []
        seen: set[str] = set()
        commits: set[str] = set()
        snapshot: tuple[str, int] | None = None
        incomplete = f"cannot read the full check history of PR #{number}"
        while True:
            try:
                answer = gh.run_json([*args, *before, *fields])
                if answer.get("errors"):
                    raise HostError(incomplete)
                pull = answer["data"]["repository"]["pullRequest"]
                page = pull["commits"]
                nodes = page["nodes"]
                if not isinstance(nodes, list) or not nodes:
                    raise HostError(incomplete)
                if any(
                    node["commit"]["statusCheckRollup"] is not None for node in nodes
                ):
                    return True
                # GitHub can end the connection before totalCount commits.
                # Only a complete snapshot proves the absence of earlier CI.
                tip, total = pull["headRefOid"], page["totalCount"]
                if not isinstance(tip, str) or not tip or type(total) is not int:
                    raise HostError(incomplete)
                if snapshot is None:
                    snapshot = tip, total
                elif snapshot != (tip, total):
                    raise HostError(incomplete)
                for node in nodes:
                    oid = node["commit"]["oid"]
                    if not isinstance(oid, str) or not oid or oid in commits:
                        raise HostError(incomplete)
                    commits.add(oid)
                info = page["pageInfo"]
                if info["hasPreviousPage"] is False:
                    if len(commits) != total:
                        raise HostError(incomplete)
                    return False
                cursor = info["startCursor"]
                if (
                    info["hasPreviousPage"] is not True
                    or not isinstance(cursor, str)
                    or not cursor
                    or cursor in seen
                ):
                    raise HostError(incomplete)
            except (TypeError, KeyError, AttributeError, ValueError):
                raise HostError(incomplete) from None
            seen.add(cursor)
            before = ["-f", f"before={cursor}"]

    def checks(self, number: int) -> list[Check] | None:
        listed = ["pr", "checks", str(number), "--json", "name,bucket,link,completedAt"]
        try:
            found = gh.run(listed, self.repo, accept={CHECKS_FAILING, CHECKS_PENDING})
        except gh.GhError as error:
            if "no checks reported" in str(error):
                return None if self._ci_seen(number) else []
            raise
        return [
            Check(
                str(item["name"]),
                BUCKETS.get(str(item.get("bucket")), PENDING),
                str(item.get("link") or ""),
                _ended(str(item.get("completedAt") or "")),
            )
            for item in json.loads(found)
        ]

    def _ask(self, query: str, *sent: str, **given: str | int) -> Any:
        """GraphQL's answer, whole or refused; `sent` arguments as gh takes them."""
        fields = [
            arg
            for key, value in given.items()
            if value != ""
            for arg in ("-F" if isinstance(value, int) else "-f", f"{key}={value}")
        ]
        answer = gh.run_json(["api", "graphql", "-f", f"query={query}", *sent, *fields])
        if answer.get("errors") or not answer.get("data"):
            raise HostError(f"GitHub did not answer whole: {answer.get('errors')}")
        return answer["data"]

    @cached_property
    def _named(self) -> tuple[str, str]:
        """The repository's present owner and name: a search by a former one finds
        nothing, without a word."""
        owner, name = gh.repo_name(self.repo).split("/", 1)
        found = self._ask(UPSTREAM_NOW, owner=owner, name=name)["repository"]
        owner, name = str(found["nameWithOwner"]).split("/", 1)
        return owner, name

    def followed(self, since: str = "") -> list[tuple[int, bool]]:
        return self._took_part(SEARCH, TOOK_PART, since)

    def topics(self, since: str = "") -> list[int]:
        found = self._took_part(SEARCH_TOPICS, TOOK_PART_IN_TOPIC, since)
        return [number for number, _ in found]

    def _took_part(
        self, query: str, parts: Iterable[str], since: str
    ) -> list[tuple[int, bool]]:
        states = ["is:open", *([f"is:closed closed:>={since}"] if since else [])]
        found: dict[tuple[int, bool], None] = {}
        with _as_asked():
            for state in states:
                for part in parts:
                    searched = f"repo:{'/'.join(self._named)} {state} {part}"
                    found |= dict.fromkeys(self._search(searched, query))
        return list(found)

    def _search(self, searched: str, query: str) -> Iterator[tuple[int, bool]]:
        after = ""
        while True:
            page = self._ask(query, search=searched, after=after)["search"]
            if page["count"] > SEARCHED:
                raise HostError(
                    f"GitHub's search stops at {SEARCHED} results and "
                    f"`{searched}` has {page['count']}"
                )
            for node in page["nodes"]:
                yield int(node["number"]), node["__typename"] == "PullRequest"
            info = page["pageInfo"]
            if not info["hasNextPage"]:
                return
            after = _following(info, after)

    def discussion(self, number: int, change_request: bool) -> Discussion:
        with _as_asked():
            return self._discussion(number)

    def _discussion(self, number: int) -> Discussion:
        owner, name = self._named
        parts = ("comments", "reviews", "reviewThreads")
        read: dict[str, dict[str, Any]] = {part: {} for part in parts}
        after = dict.fromkeys(parts, "")
        more = True
        while more:
            data = self._ask(DISCUSSION, owner=owner, name=name, number=number, **after)
            item, more = data["repository"]["issueOrPullRequest"], False
            pull = item["__typename"] == "PullRequest"
            for part in parts if pull else parts[:1]:
                page = item[part]
                read[part] |= {node["id"]: node for node in page["nodes"]}
                info = page["pageInfo"]
                if info["hasNextPage"]:
                    after[part], more = _following(info, after[part]), True
                else:
                    after[part] = info["endCursor"] or after[part]
        own, state = bool(item["viewerDidAuthor"]), str(item["state"]).lower()
        comments = [remark_of(x, COMMENT) for x in read["comments"].values()]
        return Discussion(
            number,
            pull,
            str(item["title"]),
            str(item["url"]),
            own=own,
            state=state,
            ended=str(item["closedAt"] or ""),
            remarks=(*comments, *_said_in_reviews(read["reviews"].values())),
            threads=tuple(map(_thread_of, read["reviewThreads"].values())),
            pushed=_pushed(item, str(data["viewer"]["login"])),
            conflicts=pull
            and own
            and state == OPEN
            and self._conflicts(number, str(item["mergeable"])),
        )

    def _conflicts(self, number: int, mergeable: str) -> bool | None:
        """Whether the pull request conflicts, asked again while GitHub computes it."""
        owner, name = self._named
        for delay in MERGEABLE_WAIT:
            if mergeable in CONFLICTS:
                break
            time.sleep(delay)
            asked = self._ask(MERGEABLE, owner=owner, name=name, number=number)
            mergeable = str(asked["repository"]["pullRequest"]["mergeable"])
        return CONFLICTS.get(mergeable)

    def has_reacted(self, remark: Remark) -> bool:
        return remark.reacted

    def reply(
        self,
        number: int,
        body: str,
        *,
        change_request: bool | None = None,
        thread: str = "",
    ) -> str:
        if thread and change_request is False:
            raise HostError("a review thread is on a pull request, not on an issue")
        if thread:
            return self._reply_in(number, thread, body)
        if change_request is not None:
            about = json.loads(gh.api(f"issues/{number}", self.repo))
            if bool(about.get("pull_request")) is not change_request:
                kind = "an issue" if change_request else "a pull request"
                raise HostError(f"{number} is {kind}: nothing is posted")
        with gh.body_file(body) as path:
            post = ["-X", "POST", "-F", f"body=@{path}"]
            made = gh.api(f"issues/{number}/comments", self.repo, *post)
        return str(json.loads(made)["html_url"])

    def _reply_in(self, number: int, thread: str, body: str) -> str:
        pull = (self._ask(THREAD_OF, thread=thread)["node"] or {}).get("pullRequest")
        where = "/".join(self._named).lower()
        if (
            not pull
            or pull["number"] != number
            or pull["repository"]["nameWithOwner"].lower() != where
        ):
            raise HostError(f"{thread} is no review thread of {self.words.of(number)}")
        with gh.body_file(body) as path:
            made = self._ask(REPLY, "-F", f"body=@{path}", thread=thread)
        comment = made["addPullRequestReviewThreadReply"]["comment"]
        if comment["state"] == "PENDING":
            raise HostError(
                f"the reply is in the review you have not submitted, where only you "
                f"see it: submit that review on {comment['url']}"
            )
        return str(comment["url"])

    def topic(self, number: int) -> Discussion:
        owner, name = self._named

        def read(after: str = "") -> Any:
            asked = self._ask(TOPIC, owner=owner, name=name, number=number, after=after)
            return asked["repository"]["discussion"]

        with _as_asked():
            item = read()
            comments = _each(item["comments"], lambda after: read(after)["comments"])
            return Discussion(
                number,
                False,
                str(item["title"]),
                str(item["url"]),
                own=bool(item["viewerDidAuthor"]),
                state=CLOSED if item["closed"] else OPEN,
                ended=str(item["closedAt"] or ""),
                threads=tuple(_under(x, self._replies(x)) for x in comments),
                topic=True,
            )

    def _replies(self, comment: Mapping[str, Any]) -> Iterator[Any]:
        def read(after: str) -> Any:
            asked = self._ask(REPLIES, comment=str(comment["id"]), after=after)
            return asked["node"]["replies"]

        return _each(comment["replies"], read)

    def reply_in_topic(self, number: int, body: str, *, thread: str = "") -> str:
        owner, name = self._named
        with _as_asked():
            asked = self._ask(TOPIC_ID, owner=owner, name=name, number=number)
            topic = asked["repository"]["discussion"]
            if not topic:
                raise HostError(f"{number} is no Discussion: nothing is posted")
            if thread:
                comment = self._ask(TOPIC_OF, thread=thread)["node"]
                if not comment or comment.get("discussion") != topic:
                    raise HostError(f"{thread} is no comment of discussion #{number}")
                thread = str((comment["replyTo"] or comment)["id"])
            with gh.body_file(body) as path:
                given = {"topic": str(topic["id"]), "thread": thread}
                made = self._ask(REPLY_IN_TOPIC, "-F", f"body=@{path}", **given)
            return str(made["addDiscussionComment"]["comment"]["url"])


def _each(
    page: Mapping[str, Any], following: Callable[[str], Mapping[str, Any]]
) -> Iterator[Any]:
    """The nodes of a list, from its first page on."""
    after = ""
    while True:
        yield from page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            return
        after = _following(page["pageInfo"], after)
        page = following(after)


def _ended(at: str) -> str:
    """When a check ended, '' for the date gh gives one that has none."""
    return "" if at.startswith("0001-") else at


@contextlib.contextmanager
def _as_asked() -> Iterator[None]:
    """Refuses an answer that lacks what was asked."""
    try:
        yield
    except (KeyError, TypeError, AttributeError, ValueError) as error:
        raise HostError(f"GitHub's answer is not as asked: {error!r}") from None


def _following(info: Mapping[str, Any], after: str) -> str:
    """The cursor of the page after the one read from `after`."""
    cursor = str(info["endCursor"] or "")
    if not cursor or cursor == after:
        raise HostError("GitHub gives no next page of a list it says goes on")
    return cursor
