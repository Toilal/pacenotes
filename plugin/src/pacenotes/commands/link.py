"""`pacenotes link`: the links to the code put in what an issue and its review already
say, and nothing else changed."""

from __future__ import annotations

import argparse
from pathlib import Path

from pacenotes import comments, git, local, review_place
from pacenotes.host import Host
from pacenotes.links import UNLINKED_SECTIONS, for_issue, review_links
from pacenotes.numbers import named_issue
from pacenotes.review_comment import MARKER, render
from pacenotes.sections import fill, parse
from pacenotes.templates import language_of


def run(args: argparse.Namespace, host: Host) -> int:
    number, repo, cwd = args.number, args.repo, Path.cwd()
    item = host.issue(number, comments=True)
    addresses = host.links(item.url)
    body = item.body
    _, sections = parse(body)
    links, commit = for_issue(addresses, local.text_host(host, item), repo, cwd)
    if not commit:
        raise git.GitError(
            f"no link without a checkout of {repo or 'the repository'} and a commit "
            f"{host.name} has: run it there, after `git fetch`"
        )
    pr = review_place.pull_request(number, item, host)
    place = pr if pr is not None and review_place.kept_in(pr) else item
    text = ""
    if review_place.kept_in(place) is not None:
        review = review_place.load(item, pr, repo)
        text = render(
            review,
            local.addresses(host, item),
            language_of(body),
            review_links(local.addresses(host, item), repo, cwd),
            host.comment_limit,
        )
    changed = {
        section.id: linked
        for section in sections
        if section.id not in UNLINKED_SECTIONS
        and (linked := links.text(section.content, commit)) != section.content
    }
    if changed:
        host.edit_body(number, fill(body, changed))
        print(f"{named_issue(number)}: links in {', '.join(changed)}")
    else:
        print(f"{named_issue(number)}: no link to add in the issue")
    if not text:
        return 0
    existing = comments.own(review_place.comments_of(place), MARKER)
    if existing and existing.body.rstrip("\n") == text.rstrip("\n"):
        print(f"{named_issue(number)}: no link to add in the review")
        return 0
    print(
        f"{named_issue(number)}: review comment "
        f"{review_place.write(place, MARKER, text, host)}"
    )
    return 0
