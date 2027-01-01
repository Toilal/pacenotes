from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pacenotes import acceptance, git
from pacenotes.acceptance import DEFERRED, PENDING, VERIFIED, Criterion
from pacenotes.config import for_checkout
from pacenotes.contribution import base_remote
from pacenotes.description import closes, closing_numbers
from pacenotes.host import CHANGE_REQUESTS, ChangeRequest, Host, HostError
from pacenotes.models import native_review

LEVEL, MODEL = "prerelease.native.level", "prerelease.native.model"


@dataclass(frozen=True)
class Range:
    """What the next release ships: the commits `end` holds and `start` does not, all
    of them when `start` is None."""

    base: str
    start: str | None
    end: str
    since: str
    commits: list[tuple[str, str]]
    first: str
    """The date anchor for finding merged requests."""


@dataclass
class Shipped:
    number: int
    title: str = ""
    url: str = ""
    state: str = ""
    criteria: list[Criterion] = field(default_factory=list)
    unread: str = ""


def _range(host: Host, root: Path, since: str | None) -> Range:
    base = host.settings().default_branch
    if git.has_remote(root):
        try:
            git.fetch_tags(root)
        except git.GitError as error:
            print(
                f"pacenotes: {base_remote(root)}'s tags were not fetched ({error}): "
                "the local ones are read.",
                file=sys.stderr,
            )
    end = git.resolve(git.upstream(base, root), root)
    start = git.resolve(since, root) if since else None
    # Automatic selection needs all ancestors to find the highest release tag.
    if git.truncated(start, end, root):
        raise HostError(
            "Cannot establish the release range from shallow history. "
            "Fetch the full history or use --since with a reachable baseline."
        )
    if start:
        # Unlike the commit list, both native reviews need a merge base.
        try:
            git.run(["merge-base", start, end], root)
        except git.GitError as error:
            raise HostError(
                f"Cannot establish a common ancestor of {since} and {base}. "
                "Use --since with a related commit or fetch the full history "
                f"if the clone is shallow. {error}"
            ) from None
        told = f"--since {since}"
    elif tag := git.last_release(end, root):
        start, told = git.resolve(tag, root), f"the release {tag}"
    else:
        start, told = None, "the first commit: no release tag"
    return Range(base, start, end, told, [], start or git.first_commit(end, root))


def _merged(host: Host, shipped: Range, root: Path) -> list[ChangeRequest]:
    """The change requests merged into the base in the range: by the commit of their
    merge when the host gives one this checkout has, else by when they were merged."""
    started = _when(git.date_of(shipped.first, root))
    search_from = started
    divergent = shipped.start is not None and not git.holds(
        shipped.end, shipped.start, root
    )
    if shipped.start:
        if (
            divergent
            and git.run(["rev-parse", "--is-shallow-repository"], root).strip()
            == "true"
        ):
            raise HostError(
                "Cannot compare divergent branches in a shallow checkout. "
                "Fetch the full history and retry prerelease."
            )
        # A release commit can postdate shipped work even after the
        # release branch has merged back. A fast-forward to a merge can
        # bring in the old default branch through either parent.
        oldest = git.oldest_in_range(
            shipped.start, shipped.end, root, divergent=divergent
        )
        search_from = min(started, datetime.fromtimestamp(oldest, UTC))
    found = host.merged_into(
        shipped.base,
        search_from.astimezone(UTC).date().isoformat(),
        split=None if divergent else started.astimezone(UTC).date().isoformat(),
    )
    kept = []
    for request in found:
        commit = request.merge_commit
        if commit and git.holds(shipped.end, commit, root):
            if not (shipped.start and git.holds(shipped.start, commit, root)):
                kept.append(request)
        elif not (commit and git.known(commit, root)):
            # Without a traceable merge (always the case for files), keep
            # the explicit date fallback independent of the search window.
            included = _when(request.merged_at) > started
            if divergent:
                verdict = "included" if included else "excluded"
                print(
                    f"pacenotes: {host.words.of(request.number)} {verdict} by date "
                    f"({request.merged_at}). No known merge commit on divergent "
                    "branches. Verify this request manually.",
                    file=sys.stderr,
                )
            if included:
                kept.append(request)
    shown = [replace(r, closes=tuple(n for n in r.closes if n > 0)) for r in kept]
    return sorted(shown, key=lambda r: r.number)


def _when(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def _shipped(host: Host, requests: list[ChangeRequest]) -> list[Shipped]:
    """The issues the change requests close, each read once."""
    found: dict[int, Shipped] = {}
    for request in requests:
        named = set(request.closes) | set(closing_numbers(request.body))
        for number in sorted(named):
            if number in found:
                continue
            try:
                item = host.issue(number)
            except HostError as error:
                if number in request.closes:
                    found[number] = Shipped(number, unread=str(error))
                continue
            if number in request.closes or closes(
                request.body, number, *item.addresses
            ):
                _, criteria, _ = acceptance.of_issue(item.body)
                found[number] = Shipped(
                    number, item.title, item.url, item.state, criteria
                )
    return [found[n] for n in sorted(found)]


def _counts(criteria: list[Criterion]) -> str:
    counted = {
        status: sum(c.status == status for c in criteria)
        for status in (VERIFIED, DEFERRED, PENDING)
    }
    return ", ".join(f"{n} {status}" for status, n in counted.items())


def _criterion(found: Criterion) -> str:
    note = f" ({found.note})" if found.note else ""
    return f"  {found.id} {found.status}: {found.text}{note}"


def run(args: argparse.Namespace, host: Host) -> int:
    root = Path.cwd()
    config = for_checkout()
    level = str(config.get(LEVEL))
    shipped = _range(host, root, args.since)
    shipped.commits.extend(git.commits(shipped.start, shipped.end, root))
    if not shipped.commits:
        print(f"Nothing to review: {shipped.base} has no commit since {shipped.since}.")
        return 0
    lacks = CHANGE_REQUESTS in host.lacks
    requests = [] if lacks else _merged(host, shipped, root)
    issues = _shipped(host, requests)
    span = (
        f"{shipped.start}...{shipped.end}"
        if shipped.start
        else f"{git.empty_tree(root)}..{shipped.end}"
    )
    native = native_review(
        config, args.assistant, level, span, MODEL, whole_tree=shipped.start is None
    )
    at_head = git.head(root) == shipped.end
    if args.json:
        print(json.dumps(_json(shipped, requests, issues, native, at_head), indent=2))
        return 0
    _print(host, shipped, requests, issues, native, at_head, lacks)
    return 0


def _json(
    shipped: Range,
    requests: list[ChangeRequest],
    issues: list[Shipped],
    native: str,
    at_head: bool,
) -> dict[str, Any]:
    return {
        "base": shipped.base,
        "start": shipped.start,
        "end": shipped.end,
        "since": shipped.since,
        "commits": [{"sha": sha, "subject": told} for sha, told in shipped.commits],
        "change_requests": [
            {
                "number": r.number,
                "url": r.url,
                "head": r.head,
                "merged_at": r.merged_at,
                "merge_commit": r.merge_commit,
                "closes": list(r.closes),
            }
            for r in requests
        ],
        "issues": [
            {
                "number": i.number,
                "title": i.title,
                "url": i.url,
                "state": i.state,
                "unread": i.unread,
                "criteria": [c.as_json() for c in i.criteria],
            }
            for i in issues
        ],
        "native_review": native,
        "at_head": at_head,
    }


def _print(
    host: Host,
    shipped: Range,
    requests: list[ChangeRequest],
    issues: list[Shipped],
    native: str,
    at_head: bool,
    lacks: bool,
) -> None:
    whole = "" if shipped.start else ", the whole history"
    span = f"{shipped.start}...{shipped.end}" if shipped.start else shipped.end
    print(
        f"The next release ships {len(shipped.commits)} commit(s) of {shipped.base}, "
        f"since {shipped.since}{whole}: `{span}`"
    )
    for sha, told in shipped.commits:
        print(f"  {sha[:12]} {told}")
    words = host.words
    if lacks:
        print(f"{host.name} has no {CHANGE_REQUESTS}: no issue is read")
    else:
        print(f"{words.change_request.capitalize()}s merged: {len(requests)}")
        for request in requests:
            closed = ", ".join(f"#{n}" for n in request.closes)
            closing = f", closes {closed}" if closed else ""
            print(f"  {words.of(request.number)} {request.head}{closing}")
        print(f"Issues shipped: {len(issues)}")
    for item in issues:
        if item.unread:
            print(f"#{item.number}: cannot be read: {item.unread}")
            continue
        print(f"#{item.number} {item.title} ({item.state}): {_counts(item.criteria)}")
        for found in item.criteria:
            if found.status != VERIFIED:
                print(_criterion(found))
    print(f"native review: {native}")
    if not at_head:
        print(
            f"this checkout is not at {shipped.base}'s head, `{shipped.end[:12]}`: a "
            f"review that reads the checkout needs it there"
        )
