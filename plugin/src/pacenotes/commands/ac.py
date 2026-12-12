from __future__ import annotations

import argparse
import functools
import json
from pathlib import Path
from typing import Any

from pacenotes import gh, git, proof
from pacenotes.acceptance import (
    ACCEPTANCE,
    DEFERRED,
    PENDING,
    VERIFIED,
    AcceptanceError,
    blocking,
    mark,
    normalize,
    of_issue,
    read,
    render,
    shown,
    summary,
)
from pacenotes.schema import current_names
from pacenotes.sections import find, parse, replace, without_hints
from pacenotes.templates import repo_root, said, sections_of


class NotPushedError(AcceptanceError):
    pass


def _locate(number: int, item: dict[str, Any], repo: str | None) -> proof.Locate:
    """Links to the tests of this checkout's commit, which must be on GitHub."""
    root = repo_root(Path.cwd())
    if root is None or (repo and not git.is_checkout_of(repo, root)):
        return proof.nowhere
    commit = git.head(root)
    at = proof.at_commit(str(item["url"]).rsplit("/issues/", 1)[0], commit, root)

    @functools.cache
    def pushed() -> bool:
        return gh.has_commit(commit, repo)

    def locate(path: str, name: str) -> str:
        url = at(path, name)
        if url and not pushed():
            raise NotPushedError(
                f"{commit[:7]} is not on GitHub yet, the link to {name} would be dead: "
                f"`pacenotes pr {number}` pushes it"
            )
        return url

    return locate


def run(args: argparse.Namespace) -> int:
    marks = {
        VERIFIED: args.proof,
        DEFERRED: args.defer,
        PENDING: "" if args.reset else None,
    }
    given = {status: note for status, note in marks.items() if note is not None}
    if args.ids and len(given) != 1:
        raise AcceptanceError(
            "say how the criteria stand: --proof TEXT, --defer HOW or --reset"
        )
    if given and not args.ids:
        raise AcceptanceError("name the criteria: AC-1 AC-2…")
    if args.format and given:
        raise AcceptanceError(
            "--format rewrites the section alone: mark criteria after"
        )
    item = gh.run_json(
        ["issue", "view", str(args.number), "--json", "body,url,labels"], args.repo
    )
    body = str(item["body"] or "").replace("\r\n", "\n")
    names = current_names(item.get("labels") or [])
    template = sections_of(body, names, Path.cwd(), args.repo)
    present, criteria, malformed = of_issue(body)
    if not present:
        raise AcceptanceError(
            f"#{args.number} has no acceptance section: "
            f"`pacenotes adopt {args.number} --lang LANG --apply` puts it on a template"
        )
    if args.format and (malformed or any(c.note and not c.shown for c in criteria)):
        _, sections = parse(body)
        content = without_hints(find(sections, ACCEPTANCE).content)
        by_hand = malformed
        criteria, malformed = read(normalize(content, criteria))
        try:
            criteria = shown(criteria, _locate(args.number, item, args.repo))
        except NotPushedError:
            if not by_hand:
                raise
        gh.edit_body(
            args.number,
            replace(body, ACCEPTANCE, render(criteria), template),
            args.repo,
        )
    if args.ids and malformed:
        raise AcceptanceError(
            f"{len(malformed)} line(s) out of format would be lost: "
            f"`pacenotes ac {args.number} --format` first"
        )
    if args.ids:
        [(status, note)] = given.items()
        locate: proof.Locate = proof.nowhere
        if status == VERIFIED:
            locate = _locate(args.number, item, args.repo)
        criteria = mark(criteria, args.ids, status, note, locate)
        gh.edit_body(
            args.number,
            replace(body, ACCEPTANCE, render(criteria), template),
            args.repo,
        )
    if args.json:
        print(
            json.dumps(
                {
                    "criteria": [c.as_json() for c in criteria],
                    "malformed": malformed,
                    "blocking": blocking(present, criteria, malformed),
                },
                ensure_ascii=False,
            )
        )
        return 0
    print(f"#{args.number} {summary(criteria)}")
    print(f"language: {said(body)}")
    width = max((len(c.id) for c in criteria), default=0)
    for c in criteria:
        note = f"\n    {c.note}" if c.note else ""
        print(f"{c.id.ljust(width)}  {c.status:<8}  {c.text}{note}")
    for line in malformed:
        print(f"out of format: {line}")
    if malformed:
        print(
            f"pacenotes ac {args.number} --format puts each line in format, "
            "one criterion a line"
        )
    return 0
