from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from string import Template
from typing import Any

from pacenotes import comments, gh, git, proof
from pacenotes.commands.pr import repository
from pacenotes.review import (
    AGAIN,
    CAP,
    CLEAN,
    DISMISSED,
    FILED,
    MAX_PASSES,
    MINOR,
    NATIVE,
    SKIPPED,
    Finding,
    Review,
    ReviewError,
    loads,
    verdict,
)
from pacenotes.review_comment import MARKER, of_comment, render
from pacenotes.schema import SIZE_PREFIX
from pacenotes.templates import language_of, said

LIGHT = {"XS", "S"}
OR_DISMISS = "or dismiss ID --reason PROOF"
BRIEF = Template(
    """\
You review, read-only, the branch `$branch` of issue #$number, in the checkout
`$root`. Never edit, commit or push anything. You did not write this change and know
nothing of how it was made: judge it from the code.

- The spec: `gh issue view $number` (its body; not its comments).
- The whole change: `git diff $base...$head`.
- Since the last review: `git diff $last..$head`.
- The rules: the repository's `CLAUDE.md` files, those of the folders the change
  touches included.

1. Each finding below was fixed since the last review. Check that the fix holds, that
   it does not just move the defect, and that its test fails without it.
$fixed
2. Review the changes since the last review for new defects: correctness bugs they
   add, rules they break. The rest of the change was reviewed already: read it as
   context. Report only a defect you can show with a concrete scenario.

Each finding says, in $language:
- `criticality`: `critical` (data lost or damaged, a security hole, the main use
  broken), `major` (a wrong result or a failure in a real case) or `minor` (no wrong
  result for the user);
- `pre_existing`: true when it was there before the change and is no worse since;
- `title`: the defect in a few words, whole;
- `problem`: what the code does wrong; `scenario`: the steps and the values that run
  into it; `consequence`: what it costs whoever does. Each for a reader who does not
  know the code, without repeating the others.

Your last message is this JSON and nothing else, its texts in $language, `reopened`
naming the fixes that do not hold:
{"reopened": {"F1": "why the fix does not hold"}, "findings": [{"criticality":
"major", "pre_existing": false, "file": "path/to/file.py", "line": 12, "title": "…",
"problem": "…", "scenario": "…", "consequence": "…"}]}
Everything holds and nothing new: {"reopened": {}, "findings": []}
"""
)


def _issue(number: int, repo: str | None) -> dict[str, Any]:
    return dict(
        gh.run_json(
            ["issue", "view", str(number), "--json", "body,comments,labels,url"], repo
        )
    )


def load(item: dict[str, Any]) -> Review:
    found = comments.own(item, MARKER)
    return of_comment(str(found["body"])) if found else Review()


def _language(item: dict[str, Any]) -> str:
    return said(str(item.get("body") or ""), "the language the issue is in")


def _level(item: dict[str, Any]) -> str:
    """The native review's effort: medium for an XS or S issue, else high."""
    names = {str(label.get("name", "")) for label in item.get("labels", [])}
    return "medium" if {f"{SIZE_PREFIX}{s}" for s in LIGHT} & names else "high"


def _range(repo: str | None, root: Path) -> tuple[str, str]:
    default = str(repository(repo)["default_branch"])
    return git.merge_base(default, root), git.head(root)


def _settle_hint(finding: Finding) -> str:
    """What may settle it, by its grade."""
    test = " --test TEST" if finding.blocks else ""
    ways = [f"fix ID{test} once its fix is committed and pushed"]
    if not finding.blocks:
        ways.append("file ID --issue OTHER")
    if finding.criticality == MINOR:
        ways.append("skip ID")
    hint = ", ".join([*ways, OR_DISMISS]).replace("ID", finding.id)
    return f"{finding.id} ({finding.grade}): {hint}"


def _next(number: int, review: Review, item: dict[str, Any], repo: str | None) -> str:
    step = review.next_step()
    cli = f"pacenotes review {number}"
    if step == NATIVE:
        base, head = _range(repo, Path.cwd())
        return (
            f'the native review: the `code-review` skill, args "{_level(item)} '
            f'{base}...{head}"; the findings it reports, in '
            f"{_language(item)}, as JSON, to `{cli} pass FILE`"
        )
    if step == CLEAN:
        return "none, the review is clean"
    if step == AGAIN:
        return (
            f"review again, pass {len(review.passes) + 1} of {MAX_PASSES} at most: "
            f"`{cli} brief` is the task of a reviewer with a fresh context; its "
            f"JSON answer to `{cli} pass FILE`"
        )
    if step == CAP:
        return (
            f"the user decides on the fixes not reviewed again: "
            f"{' '.join(f.id for f in review.to_verify())}"
        )
    return "; ".join(map(_settle_hint, review.open()))


def _print(number: int, review: Review, item: dict[str, Any], repo: str | None) -> None:
    print(f"#{number} review: {verdict(review).replace('**', '')}")
    print(f"language: {said(str(item.get('body') or ''))}")
    for f in review.findings:
        where = f" {f.where}" if f.where else ""
        print(f"{f.id} {f.grade}{where} · {f.title} → {f.outcome}")
    print(f"next: {_next(number, review, item, repo)}")


def _save(number: int, review: Review, item: dict[str, Any], repo: str | None) -> None:
    repo_url = str(item["url"]).rsplit("/issues/", 1)[0]
    body = render(review, repo_url, language_of(str(item.get("body") or "")))
    url, _ = comments.upsert(number, repo, MARKER, body, item)
    print(f"#{number}: review comment {url}")


def _brief(number: int, review: Review, item: dict[str, Any], repo: str | None) -> str:
    if not review.passes:
        raise ReviewError("no pass yet: the native review comes first")
    if review.open():
        raise ReviewError(f"settle {' '.join(f.id for f in review.open())} first")
    if len(review.passes) >= MAX_PASSES:
        raise ReviewError(f"{MAX_PASSES} passes run already: the user decides")
    root = Path.cwd()
    base, head = _range(repo, root)
    last = review.passes[-1].head
    fixed = [
        f"   - {f.id} {f.grade}{f' `{f.where}`' if f.where else ''}: {f.title}. "
        f"{' '.join(filter(None, (f.problem, f.scenario, f.consequence)))} "
        f"Fixed in {f.commit[:7]}{f', test `{f.test}`' if f.test else ''}."
        for f in review.to_verify()
    ] or ["   - none"]
    return BRIEF.substitute(
        branch=git.branch(root),
        number=number,
        root=root,
        base=base,
        head=head,
        last=last,
        fixed="\n".join(fixed),
        language=_language(item),
    )


def run(args: argparse.Namespace) -> int:
    number, repo, action = args.number, args.repo, args.action
    item = _issue(number, repo)
    review = load(item)
    if action == "brief":
        print(_brief(number, review, item, repo))
        return 0
    if action is None:
        if args.json:
            print(
                json.dumps(
                    {
                        **review.to_json(),
                        "next": review.next_step(),
                        "blocking": review.blocking(),
                    },
                    indent=2,
                )
            )
        else:
            _print(number, review, item, repo)
        return 0
    root = Path.cwd()
    if action == "pass":
        if git.dirty(root):
            raise ReviewError(
                "the checkout has changes not committed: a pass reviews a commit"
            )
        data = loads(Path(args.file).read_text(encoding="utf-8"))
        base, head = _range(repo, root)
        at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
        review.record(head, base, at, data)
    elif action == "fix":
        if args.same_as:
            fixed = review.fix_same(args.id, args.same_as, args.test or "")
        else:
            commit = git.resolve(args.commit, root)
            if not gh.has_commit(commit, repo):
                raise ReviewError(
                    f"{commit[:7]} is not on GitHub yet, its link would be dead: "
                    f"`pacenotes pr {number}` pushes it"
                )
            subject = git.subject(commit, root)
            fixed = review.fix(args.id, commit, subject, args.test or "")
        repo_url = str(item["url"]).rsplit("/issues/", 1)[0]
        locate = proof.at_commit(repo_url, fixed.commit, root)
        fixed.test_links = proof.linked_tests(fixed.test, locate)
    elif action == "dismiss":
        review.settle(args.ids, DISMISSED, note=args.reason)
    elif action == "file":
        review.settle(args.ids, FILED, note=f"#{args.issue}")
    elif action == "skip":
        review.settle(args.ids, SKIPPED, note=args.reason or "")
    _save(number, review, item, repo)
    _print(number, review, item, repo)
    return 0
