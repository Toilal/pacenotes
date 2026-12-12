from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from pacenotes import description, gh, git
from pacenotes.description import with_closes
from pacenotes.schema import current_names, kind_of
from pacenotes.sections import SectionError, read_fills
from pacenotes.templates import (
    PR,
    blank_description,
    body_for,
    foreign_pr_template,
    repo_root,
)

OPEN_FIELDS = "number,url,body,baseRefName"
FIELDS = (
    "number,url,state,isDraft,mergedAt,baseRefName,headRefName,isCrossRepository,body,"
    "comments,closingIssuesReferences"
)


def repository(repo: str | None) -> dict[str, Any]:
    """The repository's settings: default branch, merge methods allowed."""
    return dict(json.loads(gh.api("", repo)))


def of_branch(repo: str | None) -> dict[str, Any] | None:
    """The pull request of the repository's branch that has the current one's name: the
    open one, else the newest, as `gh pr view` picks it without taking a name made of
    digits for a number. A fork's is another branch, and the default branch outlives
    those merged from it."""
    branch = git.branch(Path.cwd())
    fields = "number,state,isCrossRepository"
    listed = ["pr", "list", "--head", branch, "--state", "all", "--json", fields]
    own = [pr for pr in gh.run_json(listed, repo) if not pr["isCrossRepository"]]
    if not own:
        return None
    found = max(own, key=lambda pr: (pr["state"] == "OPEN", int(pr["number"])))
    if found["state"] != "OPEN" and branch == repository(repo)["default_branch"]:
        return None
    return pull_request(int(found["number"]), repo)


def pull_request(number: int | None, repo: str | None) -> dict[str, Any]:
    """The pull request given, else the current branch's."""
    if number:
        view = ["pr", "view", str(number), "--json", FIELDS]
        return dict(gh.run_json(view, repo))
    found = of_branch(repo)
    if found is None:
        branch = git.branch(Path.cwd())
        raise gh.GhError(f'no pull requests found for branch "{branch}"')
    return found


def _filled(
    current: str, contents: dict[str, str], issue: dict[str, Any], root: Path
) -> str:
    """The description with these sections, on the template in use when it says nothing
    yet."""
    foreign = foreign_pr_template(repo_root(root))
    bug = kind_of(current_names(issue.get("labels", []))) == "bug"
    template = "" if foreign else body_for(PR, None, root)[0]
    if not description.sections(current):
        if foreign and contents:
            raise SectionError(
                f"{foreign.name}, the repository's pull request template, is not "
                f"pacenotes': `--body FILE` gives the whole description"
            )
        if contents and description.says(current, template):
            raise SectionError(
                "the pull request's description has no section: `--body FILE` gives "
                "it whole"
            )
        if foreign:
            return current
        current = description.laid_on(template, current)
    if contents:
        description.whole(current, "the pull request's description")
    return description.fill(current, contents, template, bug)


def _since(body: str, blank: str, base: str, root: Path) -> tuple[str, list[str]]:
    """Where the description stands, and the commits its reader may have to look at."""
    if not description.says(body, blank):
        return "none yet", []
    commit = description.written_at(body)
    if commit and commit == git.head(root):
        return "up to date", []
    known = bool(commit) and git.is_ancestor(commit, root)
    try:
        since = git.own_subjects(commit if known else "", base, root)
    except git.GitError as error:
        return f"the commits since are not known ({error})", []
    if known:
        told = f"{len(since)} commit(s) since it was written" if since else "up to date"
    elif commit:
        told = (
            f"the branch no longer has the commit it was written at, "
            f"here are all its {len(since)} commit(s)"
        )
    else:
        told = f"written by hand, the branch has {len(since)} commit(s)"
    return told, since


def _standing(body: str, base: str, root: Path) -> str:
    """Where the description stands: what was done since, what it leaves empty."""
    blank = blank_description(root)
    told, since = _since(body, blank, base, root)
    empty = ", ".join(description.empty(body, blank))
    lines = [f"description: {told}", *(f"  {subject}" for subject in since)]
    return "\n".join([*lines, *([f"empty: {empty}"] if empty else [])])


def run(args: argparse.Namespace) -> int:
    root = Path.cwd()
    if args.body and args.fill:
        raise SectionError("--body gives the whole description, --fill some sections")
    branch = git.branch(root)
    default = str(repository(args.repo)["default_branch"])
    if branch == default:
        raise git.GitError(
            f"on {default}, the default branch: a pull request needs its own branch"
        )
    found = gh.run_json(
        ["pr", "list", "--head", branch, "--state", "open", "--json", OPEN_FIELDS],
        args.repo,
    )
    number = args.number
    base = str(found[0]["baseRefName"]) if found else default
    given = None
    if args.body:
        given = description.whole(Path(args.body).read_text("utf-8"), "--body")
    contents = read_fills(args.fill or [], whole=False)
    for name, text in contents.items():
        description.whole(text, f"--fill {name}")
    issue = {}
    if contents or not found:
        view = ["issue", "view", str(number), "--json", "title,labels"]
        issue = gh.run_json(view, args.repo)

    def written(current: str) -> str:
        body = current.replace("\r\n", "\n") if given is None else given
        if contents or (given is None and not found):
            body = _filled(body, contents, issue, root)
        body = with_closes(body, number)
        writes = contents or given is not None
        return description.signed(body, git.head(root)) if writes else body

    body = written(str(found[0].get("body") or "") if found else "")
    git.run(["push", "--force-with-lease", "-u", "origin", branch], root)
    if found:
        view = ["pr", "view", str(found[0]["number"]), "--json", "body"]
        current = str(gh.run_json(view, args.repo).get("body") or "")
        body = written(current)
    with gh.body_file(body) as path:
        if found:
            changed = body != current.replace("\r\n", "\n")
            edit = [
                *(["--title", args.title] if args.title else []),
                *(["--body-file", path] if changed else []),
            ]
            if edit:
                gh.run(["pr", "edit", str(found[0]["number"]), *edit], args.repo)
            names = ["title"] * bool(args.title) + ["body"] * changed
            tail = f", {' and '.join(names)} updated" if names else ""
            print(f"PR #{found[0]['number']} pushed{tail}: {found[0]['url']}")
        else:
            create = ["pr", "create", "--draft", "--base", default, "--head", branch]
            title = args.title or str(issue["title"])
            made = gh.run([*create, "--title", title, "--body-file", path], args.repo)
            url = made.strip().splitlines()[-1]
            opened = url.rstrip("/").rsplit("/", 1)[-1]
            print(f"PR #{opened} opened as a draft, closing #{number}: {url}")
    print(_standing(body, base, root))
    return 0
