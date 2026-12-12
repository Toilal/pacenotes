"""`pacenotes link`: the links to the code put in what an issue and its review already
say, and nothing else changed."""

from __future__ import annotations

import argparse
from pathlib import Path

from pacenotes import comments, gh, git, review_place
from pacenotes.commands.review import FIELDS
from pacenotes.links import UNLINKED_SECTIONS, for_issue, review_links
from pacenotes.review_comment import MARKER, render
from pacenotes.sections import fill, parse
from pacenotes.templates import language_of


def run(args: argparse.Namespace) -> int:
    number, repo, cwd = args.number, args.repo, Path.cwd()
    item = dict(gh.run_json(["issue", "view", str(number), "--json", FIELDS], repo))
    repo_url = str(item["url"]).rsplit("/issues/", 1)[0]
    body = str(item.get("body") or "").replace("\r\n", "\n")
    _, sections = parse(body)
    links, commit = for_issue(repo_url, repo, cwd)
    if not commit:
        raise git.GitError(
            f"no link without a checkout of {repo or 'the repository'} and a commit "
            f"GitHub has: run it there, after `git fetch`"
        )
    changed = {
        section.id: linked
        for section in sections
        if section.id not in UNLINKED_SECTIONS
        and (linked := links.text(section.content, commit)) != section.content
    }
    if changed:
        gh.edit_body(number, fill(body, changed), repo)
        print(f"#{number}: links in {', '.join(changed)}")
    else:
        print(f"#{number}: no link to add in the issue")
    pr = review_place.pull_request(number, item, repo)
    place = pr if pr is not None and review_place.kept_in(pr) else item
    if review_place.kept_in(place) is None:
        return 0
    review = review_place.load(item, pr, repo)
    lang = language_of(body)
    text = render(review, repo_url, lang, review_links(repo_url, repo, cwd))
    existing = comments.own(place, MARKER) or {}
    if str(existing.get("body", "")).rstrip("\n") == text.rstrip("\n"):
        print(f"#{number}: no link to add in the review")
        return 0
    print(f"#{number}: review comment {comments.upsert(place, MARKER, text, repo)}")
    return 0
