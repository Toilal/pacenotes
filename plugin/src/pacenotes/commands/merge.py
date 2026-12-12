from __future__ import annotations

import argparse
import json
import re
import time
from collections import Counter
from pathlib import Path
from typing import Any

from pacenotes import gh, git, review_place
from pacenotes.acceptance import AcceptanceError, blocking, of_issue, summary
from pacenotes.commands.pr import pull_request, repository
from pacenotes.commands.set import relabel
from pacenotes.config import for_checkout
from pacenotes.description import closes, commit_message
from pacenotes.review import ReviewError, verdict
from pacenotes.templates import blank_description

METHODS = {
    "squash": "allow_squash_merge",
    "rebase": "allow_rebase_merge",
    "merge": "allow_merge_commit",
}
MESSAGES = {
    "squash": "squash_merge_commit_message",
    "merge": "merge_commit_message",
}
TRAILERS = re.compile(r"(?:[A-Za-z][\w-]*: \S.*(?:\n|\Z))+")
SQUASHED = re.compile(r"\(#\d+\)$")
CLOSE_WAIT = (1, 2, 3, 4)


def method(settings: dict[str, Any], base: str, root: Path) -> str:
    """The merge method the repository allows that its history uses most."""
    allowed = [name for name, key in METHODS.items() if settings.get(key)]
    if not allowed:
        raise gh.GhError("the repository allows no merge method")
    git.run(["fetch", "--quiet", "origin", base], root)
    log = git.run(
        ["log", "--first-parent", "--format=%P%x09%s", "-n", "30", f"origin/{base}"],
        root,
    )
    used: Counter[str] = Counter()
    for line in log.splitlines():
        parents, _, subject = line.partition("\t")
        if len(parents.split()) > 1:
            used["merge"] += 1
        elif SQUASHED.search(subject):
            used["squash"] += 1
        else:
            used["rebase"] += 1
    return max(allowed, key=lambda name: used[name])


def _issue_closed(number: int, repo: str | None) -> bool:
    for delay in (0, *CLOSE_WAIT):
        time.sleep(delay)
        state = gh.run_json(["issue", "view", str(number), "--json", "state"], repo)
        if str(state["state"]).upper() == "CLOSED":
            return True
    return False


def _credits(number: int, chosen: str, repo: str | None) -> str:
    """The co-authors GitHub names at the end of the message it would write itself."""
    query = (
        "query($id:ID!,$method:PullRequestMergeMethod!){node(id:$id){"
        "... on PullRequest{viewerMergeBodyText(mergeType:$method)}}}"
    )
    node = gh.run_json(["pr", "view", str(number), "--json", "id"], repo)["id"]
    asked = {"query": query, "id": node, "method": chosen.upper()}
    fields = [arg for name, value in asked.items() for arg in ("-f", f"{name}={value}")]
    answer = json.loads(gh.run(["api", "graphql", *fields]))
    text = str(answer["data"]["node"]["viewerMergeBodyText"]).replace("\r\n", "\n")
    last = text.strip().split("\n\n")[-1]
    named = TRAILERS.fullmatch(last) and "co-authored-by:" in last.lower()
    return last if named else ""


def _merge(
    number: int, chosen: str, settings: dict[str, Any], body: str, repo: str | None
) -> None:
    """Merges it. When the repository has GitHub write the description in the commit,
    gives it without what only pacenotes reads, and with the co-authors GitHub adds."""
    merge = ["pr", "merge", str(number), f"--{chosen}"]
    if settings.get(MESSAGES.get(chosen, "")) != "PR_BODY":
        gh.run(merge, repo)
        return
    blank = blank_description(Path.cwd())
    message = commit_message(body.replace("\r\n", "\n"), blank)
    credits = _credits(number, chosen, repo)
    if credits and not message.rstrip().endswith(credits):
        message = f"{message.rstrip()}\n\n{credits}\n"
    with gh.body_file(message) as path:
        gh.run([*merge, "--body-file", path], repo)


def run(args: argparse.Namespace) -> int:
    root = Path.cwd()
    pr = pull_request(args.pr, args.repo)
    number, url, state = int(pr["number"]), str(pr["url"]), str(pr["state"]).upper()
    base, head = str(pr["baseRefName"]), str(pr["headRefName"])
    if state == "CLOSED":
        raise gh.GhError(f"PR #{number} is closed without being merged: {url}")
    if not closes(str(pr.get("body") or ""), args.number):
        raise gh.GhError(
            f"PR #{number} does not close #{args.number}: "
            f"`pacenotes pr {args.number}` adds `Closes #{args.number}`"
        )
    issue = gh.run_json(
        ["issue", "view", str(args.number), "--json", "body,comments"], args.repo
    )
    reviewed = review_place.load(issue, pr, args.repo)
    unclean = reviewed.blocking()
    if unclean and state != "MERGED" and not args.force:
        raise ReviewError(
            f"#{args.number} is not reviewed clean: {unclean}, on PR #{number} "
            f"(pacenotes review {args.number}, run on its branch {head}; --force to "
            f"merge anyway)"
        )
    print(f"#{args.number} review: {verdict(reviewed).replace('**', '')}")
    present, criteria, malformed = of_issue(str(issue.get("body") or ""))
    held = blocking(present, criteria, malformed)
    if held and state != "MERGED" and not args.force:
        raise AcceptanceError(
            f"#{args.number} is not accepted: {held} "
            f"(pacenotes ac {args.number}; AC-… --proof TEXT once verified, "
            f"--defer HOW for one checkable only once deployed; --force to merge "
            f"anyway)"
        )
    if criteria:
        print(f"#{args.number} {summary(criteria)}{' (forced)' if held else ''}")
    elif held:
        print(f"#{args.number}: {held} (forced)")
    settings = repository(args.repo)
    if state != "MERGED":
        configured = str(for_checkout(args.repo).get("merge.method"))
        chosen = args.method or (
            method(settings, base, root) if configured == "auto" else configured
        )
        if pr.get("isDraft"):
            gh.run(["pr", "ready", str(number)], args.repo)
        try:
            body = str(pr.get("body") or "")
            _merge(number, chosen, settings, body, args.repo)
        except gh.GhError as error:
            raise gh.GhError(f"PR #{number} not merged: {error}") from None
        done = gh.run_json(["pr", "view", str(number), "--json", "state"], args.repo)
        if str(done["state"]).upper() != "MERGED":
            raise gh.GhError(
                f"PR #{number} is not merged yet ({done['state']}): a merge queue "
                f"or a rule holds it: {url}"
            )
        print(f"PR #{number} merged ({chosen}): {url}")
    else:
        print(f"PR #{number} already merged: {url}")
    if _issue_closed(args.number, args.repo):
        changes = relabel(args.number, args.repo, status="none")
        print(f"#{args.number} closed{', ' + ' '.join(changes) if changes else ''}")
    else:
        print(
            f"#{args.number} is still open: `Closes #{args.number}` closes it only "
            f"once merged into the default branch; its status is kept"
        )
    if not (settings.get("delete_branch_on_merge") or pr.get("isCrossRepository")):
        try:
            git.run(["push", "--quiet", "origin", "--delete", head], root)
            print(f"{head} deleted on origin")
        except git.GitError:
            pass
    main = git.main_checkout(root)
    try:
        if git.branch(main) == base:
            git.run(["pull", "--ff-only", "--quiet"], main)
            print(f"{main}: {base} pulled")
    except git.GitError as error:
        print(f"{main}: not pulled ({error})")
    return 0
