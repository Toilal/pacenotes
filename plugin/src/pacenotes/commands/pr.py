from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from pacenotes import gh, git

NO_PR = "no pull requests found"
OPEN_FIELDS = "number,url,body"
FIELDS = (
    "number,url,state,isDraft,mergedAt,baseRefName,headRefName,isCrossRepository,body,"
    "comments,closingIssuesReferences"
)


def closes(body: str, number: int) -> bool:
    keyword = r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)"
    return re.search(rf"\b{keyword}:?\s+#{number}\b", body, re.I) is not None


def with_closes(body: str, number: int) -> str:
    body = body.strip("\n")
    if closes(body, number):
        return body + "\n"
    return (f"{body}\n\n" if body else "") + f"Closes #{number}\n"


def repository(repo: str | None) -> dict[str, Any]:
    """The repository's settings: default branch, merge methods allowed."""
    return dict(json.loads(gh.api("", repo)))


def _view(target: list[str], repo: str | None) -> dict[str, Any]:
    return dict(gh.run_json(["pr", "view", *target, "--json", FIELDS], repo))


def pull_request(number: int | None, repo: str | None) -> dict[str, Any]:
    """The pull request given, else the current branch's: the one of its name, or of
    the branch it tracks when it was renamed here."""
    if number:
        return _view([str(number)], repo)
    branch = git.branch(Path.cwd())
    try:
        return _view([branch] if repo else [], repo)
    except gh.GhError as error:
        there = git.tracked(branch, Path.cwd())
        if NO_PR not in str(error) or there in ("", branch):
            raise
        return _view([there], repo)


def run(args: argparse.Namespace) -> int:
    root = Path.cwd()
    branch = git.branch(root)
    default = str(repository(args.repo)["default_branch"])
    if branch == default:
        raise git.GitError(
            f"on {default}, the default branch: a pull request needs its own branch"
        )
    git.run(["push", "--force-with-lease", "-u", "origin", branch], root)
    found = gh.run_json(
        ["pr", "list", "--head", branch, "--state", "open", "--json", OPEN_FIELDS],
        args.repo,
    )
    given = Path(args.body).read_text(encoding="utf-8") if args.body else None
    if not found:
        title = args.title or str(
            gh.run_json(
                ["issue", "view", str(args.number), "--json", "title"], args.repo
            )["title"]
        )
        with gh.body_file(with_closes(given or "", args.number)) as path:
            create = ["pr", "create", "--draft", "--base", default, "--head", branch]
            url = (
                gh.run([*create, "--title", title, "--body-file", path], args.repo)
                .strip()
                .splitlines()[-1]
            )
        opened = url.rstrip("/").rsplit("/", 1)[-1]
        print(f"PR #{opened} opened as a draft, closing #{args.number}: {url}")
        return 0
    number, url = int(found[0]["number"]), str(found[0]["url"])
    current = str(found[0].get("body") or "")
    if given is None and not closes(current, args.number):
        given = current
    edit = ["pr", "edit", str(number)]
    changed = []
    if args.title:
        edit += ["--title", args.title]
        changed.append("title")
    with gh.body_file(with_closes(given or "", args.number)) as path:
        if given is not None:
            edit += ["--body-file", path]
            changed.append("body")
        if changed:
            gh.run(edit, args.repo)
    tail = f", {' and '.join(changed)} updated" if changed else ""
    print(f"PR #{number} pushed{tail}: {url}")
    return 0
