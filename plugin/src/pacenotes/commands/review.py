from __future__ import annotations

import argparse
import json
import re
import secrets
import shlex
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from string import Template

from pacenotes import git, hosts, inputs, local, proof, review_place
from pacenotes.config import FULL, NATIVE, REVIEW_MODE, TURNED_OFF, for_checkout
from pacenotes.host import CHANGE_REQUESTS, MERGED, ChangeRequest, Host, HostError, need
from pacenotes.issues import Issue
from pacenotes.links import review_links
from pacenotes.models import CLAUDE, check, model, native_review, unresolved
from pacenotes.numbers import named_issue, slug, typed
from pacenotes.review import (
    CAP,
    CLEAN,
    DISMISSED,
    FILED,
    FIXED,
    MINOR,
    OFF,
    OPEN,
    REVIEWING,
    SETTLE,
    SKIPPED,
    Finding,
    Opened,
    Review,
    ReviewError,
    loads,
    verdict,
)
from pacenotes.review_comment import MARKER, render
from pacenotes.schema import SIZE_PREFIX
from pacenotes.templates import language_of, said

NATIVE_OPTIONS = "--include-nits --include-pre-existing"
MODEL_KEYS = (
    "review.native.model",
    "review.analysis.first.model",
    "review.analysis.next.model",
)
OR_DISMISS = "or dismiss ID --reason PROOF"
_LEFT = "the review on the issue is left there, the one on {} is another review"
# What the reviewer keeps and looks for: the first pass finds the defects of the branch,
# the later ones check its fixes.
KEEPS = """\
   - it holds: in the `native` of one of your `findings`, told and graded by you; those
     that are the same defect go together in one finding;"""
LOOKS = """\
Look yourself for defects in what is to review now: correctness bugs it adds, rules
   it breaks. Report only a defect you can show with a concrete scenario."""
LATER_KEEPS = """\
   - it holds, and is critical or major and added by this branch: in the `native` of one
     of your `findings`, told and graded by you; those that are the same defect go
     together in one finding;
   - it holds, but is minor or was there before the branch: in `dismissed`, saying
     so;"""
LATER_LOOKS = """\
Look yourself, in what is to review now, for a critical or major defect it adds, that
   you can show with a concrete scenario. Report no other one: the first pass read the
   branch whole, this one checks its fixes."""
BRIEF = Template(
    """\
You review, read-only, the branch `$branch` of $issues, in the checkout
`$root`. Never edit, commit or push anything, nor write to the host of its issues:
the one thing you run that writes is the command that records your answer, at the end.
You did not write this change and know
nothing of how it was made: judge it from the code.

- The spec: $specs (the body; not the comments).
- The whole change: `git diff $base...$head`.
- To review now: `git diff $start...$head`.
- The rules: the repository's `CLAUDE.md` and `AGENTS.md` files, those of the folders
  the change touches included.$decisions

1. The assistant's native review has just read what is to review now and gave the
   findings below, numbered `N1`, `N2`… Its reviewer knew nothing of the earlier passes,
   and may be wrong. Check each one against the code, by running it whenever you can,
   then give it one place in your answer, and only one:
$keeps
   - it asks for what the issue leaves out of its scope: in `dismissed`, quoting the
     issue;
   - it is one of the earlier findings listed in 3: in `known`, with that one's id. When
     it shows that a fix listed in 2 does not hold, that one is in `reopened` too; when
     it shows so of an older fix, it is a finding of its own instead;
   - it does not hold: in `dismissed`, with the proof; one dismissed in an earlier pass
     is listed in 3 with its proof, to take again if it still stands.
$native
2. Each finding below was fixed since the last review. Check that the fix holds, that
   it does not just move the defect, and that its test fails without it.
$fixed
3. The findings of the earlier passes, and what became of each:
$earlier
4. $looks

Each finding says, in $language:
- `criticality`: `critical` (data lost or damaged, a security hole, the main use
  broken), `major` (a wrong result or a failure when the documented use is followed) or
  `minor` (no wrong result for the user, or one that takes a misuse, such as a wrong
  file, branch or option, and loses no data);
- `pre_existing`: true when it was there before the change and is no worse since;
- `title`: the defect in a few words, whole;
- `problem`: what the code does wrong; `scenario`: the steps and the values that run
  into it; `consequence`: what it costs whoever does. Each for a reader who does not
  know the code, without repeating the others;
- `native`: the numbers it answers to, left out for a finding of your own.

Your answer is this JSON, its texts in $language, `reopened` naming the fixes that do
not hold, `brief` as it is here:
{"brief": "$brief",
"findings": [{"native": ["N1", "N3"], "criticality": "major", "pre_existing": false,
"file": "path/to/file.py", "line": 12, "title": "…", "problem": "…", "scenario": "…",
"consequence": "…"}], "dismissed": {"N2": {"title": "the defect it claims, in a few
words", "reason": "the proof that it does not hold, or why it is not kept"}},
"known": {"N4": "F3"},
"reopened": {"F1": "why the fix does not hold"}}
Each part is left empty when it has nothing:
{"brief": "$brief", "findings": [], "dismissed": {}, "known": {}, "reopened": {}}

Write it to `$file`, then run:
$record
When the command refuses it, it says each entry at fault: correct the file and run the
same command again, until it is recorded. Your last message is one line: the pass
recorded, or why it is not.
"""
)


def _language(item: Issue) -> str:
    return said(item.body, "the language the issue is in")


def _range(host: Host, root: Path, pr: ChangeRequest | None) -> tuple[str, str]:
    target = pr.base if pr and pr.base else host.settings().default_branch
    return git.merge_base(target, root), git.head(root)


def _to_review(host: Host, root: Path, pr: ChangeRequest) -> tuple[str, str]:
    base, head = _range(host, root, pr)
    if base == head:
        raise ReviewError(
            "this checkout has no commit to review: run it in the checkout on the "
            "issue's branch"
        )
    return base, head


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


def _size(item: Issue) -> str | None:
    names = [label.name for label in item.host_labels]
    sizes = [n.removeprefix(SIZE_PREFIX) for n in names if n.startswith(SIZE_PREFIX)]
    return sizes[0] if sizes else None


def _first(review: Review, *, alone: bool) -> bool:
    return not review.counting(alone=alone)


def _when(first: bool) -> str:
    return "first" if first else "next"


def _level(
    number: int,
    first: bool,
    item: Issue,
    pr: ChangeRequest | None,
    repo: str | None,
    host: Host,
) -> str:
    """The native review's effort, as configured for the largest issue it is for, at
    pass 1 or after."""
    others = review_place.issues(number, pr)[1:]
    sizes = [_size(item), *(_size(host.issue(other)) for other in others)]
    return for_checkout(repo).level(_when(first), sizes)


def _agent(first: bool, repo: str | None, assistant: str) -> str:
    """The model and effort configured for the reviewer's agent, as `next:` says it."""
    config = for_checkout(repo)
    when = _when(first)
    chosen = model(config, f"review.analysis.{when}.model", assistant)
    effort = config.get(f"review.analysis.{when}.effort")
    parts = [
        *([f"model {chosen.name}"] if chosen.name else []),
        *([f"effort {effort}"] if effort else []),
    ]
    told = f", to an agent with {' and '.join(parts)}" if parts else ""
    return told + unresolved(chosen)


def _start(
    review: Review, base: str, head: str, root: Path, *, alone: bool = False
) -> str:
    """The commit the next pass reads from: the last one reviewed, or the base when the
    commits since are not all the branch's own. `alone`: that pass is the native review
    alone; one with a reviewer after it reads all that none has read."""
    passes = review.counting(alone=alone)
    if not passes or passes[-1].base != base:
        return base
    last = passes[-1].head
    return last if last != head and git.is_ancestor(last, root) else base


def _steps(
    number: int,
    review: Review,
    item: Issue,
    pr: ChangeRequest | None,
    repo: str | None,
    host: Host,
    assistant: str,
    extra: str = "",
) -> str:
    root = Path.cwd()
    if git.dirty(root):
        return " commit the changes of the checkout first: a pass reviews a commit"
    base, head = _range(host, root, pr)
    if base == head:
        return (
            " run it in the checkout on the issue's branch, here is nothing to review"
        )
    if pr:
        try:
            _source(host, pr, root, head, brief=True)
        except ReviewError as error:
            return f" {error}"
    alone = review.mode == NATIVE
    first = _first(review, alone=alone)
    start = _start(review, base, head, root, alone=alone)
    cli = f"pacenotes review {typed(number)}"
    level = _level(number, first, item, pr, repo, host)
    native = native_review(
        for_checkout(repo),
        assistant,
        level,
        f"{NATIVE_OPTIONS + ' ' if first else ''}{start}...{head}",
    )
    if alone:
        return f"""
  1. the native review: {native}
  2. its findings, all and as they are, as a JSON list to FILE, then \
`{cli} native FILE --commit {start}...{head}{extra}`: it records the pass, no reviewer \
after it (review.mode), then says what comes next"""
    return f"""
  1. the native review: {native}
  2. its findings, all and as they are, as a JSON list to FILE, then \
`{cli} brief FILE --commit {start}...{head}{extra}`: the task of a reviewer with \
a fresh context{_agent(first, repo, assistant)}
  3. that reviewer records its answer, with the command its task ends with; \
then `{cli}` says what comes next"""


def _moved(opened: Opened) -> bool:
    """Whether the branch under review is the one here, with commits since."""
    root = Path.cwd()
    try:
        return opened.branch == git.branch(root) and opened.head != git.head(root)
    except git.GitError:
        return False


def _steps_if_told(
    number: int,
    review: Review,
    item: Issue,
    pr: ChangeRequest | None,
    repo: str | None,
    host: Host,
    assistant: str,
    extra: str = "",
) -> str:
    """The steps of a pass that may not be needed, or why they cannot be told."""
    try:
        return _steps(number, review, item, pr, repo, host, assistant, extra)
    except (HostError, git.GitError) as error:
        return (
            f" `pacenotes review {typed(number)}` gives it once this is solved: {error}"
        )


def _behind(last: str, pr: ChangeRequest, root: Path) -> bool:
    """Whether the checkout lacks both the commit last reviewed and the branch's
    published tip: it was not updated since."""
    try:
        git.resolve(last, root)
    except git.GitError:
        return bool(pr.head_commit) and not git.is_ancestor(pr.head_commit or "", root)
    return False


def _added(review: Review, pr: ChangeRequest | None, host: Host) -> bool:
    """Whether the branch under review is the one here, with commits its last pass has
    not read."""
    root, last = Path.cwd(), review.passes[-1].head
    try:
        if pr is None or pr.state == MERGED or git.branch(root) != pr.head:
            return False
        if git.is_ancestor("HEAD", root, of=last) or _behind(last, pr, root):
            return False
        head = git.head(root)
    except git.GitError:
        return False
    try:
        _source(host, pr, root, head, brief=True)
    except ReviewError:
        return False
    except (HostError, git.GitError):
        pass
    return True


def _next(
    number: int,
    review: Review,
    item: Issue,
    pr: ChangeRequest | None,
    repo: str | None,
    host: Host,
    assistant: str,
) -> str:
    step = review.next_step()
    cli = f"pacenotes review {typed(number)}"
    if step == OFF:
        return f"none, the review is {TURNED_OFF}"
    if step == CLEAN:
        if not _added(review, pr, host):
            return "none, the review is clean"
        passes = len(review.passes)
        extra = passes >= review.max_passes
        call = f", the user's call after {passes} passes" if extra else ""
        steps = _steps_if_told(
            number,
            review,
            item,
            pr,
            repo,
            host,
            assistant,
            " --extra" if extra else "",
        )
        return (
            f"none, the review is clean at `{review.passes[-1].head[:7]}`. Commits "
            f"were made since: a rebase without conflict and the fixes recorded need "
            f"no pass; for other code among them, one more pass{call}:{steps}"
        )
    if step == SETTLE:
        return "; ".join(map(_settle_hint, review.open()))
    if step == REVIEWING:
        told = (
            f"pass {len(review.passes) + 1} is under way until its reviewer records "
            f"an answer: `{cli} brief` is its task, for a reviewer with a fresh "
            f"context who has none recorded yet"
        )
        if review.mode == NATIVE:
            return (
                f"{told}. Or, with no reviewer (review.mode), the native review alone:"
                f"{_steps_if_told(number, review, item, pr, repo, host, assistant)}"
            )
        if review.opened and not _moved(review.opened):
            return told
        return (
            f"{told}. To start it over on `{git.head(Path.cwd())[:7]}`, where the "
            f"branch is now:"
            f"{_steps_if_told(number, review, item, pr, repo, host, assistant)}"
        )
    if step == CAP:
        ids = " ".join(f.id for f in review.unreviewed())
        steps = _steps_if_told(
            number, review, item, pr, repo, host, assistant, " --extra"
        )
        if not ids:
            return (
                f"the user decides, as {review.blocking()}: "
                f"`pacenotes merge {typed(number)} --force`, or one more pass:{steps}"
            )
        return (
            f"the user decides on the fixes not reviewed again, {ids}: "
            f"`{cli} dismiss ID --reason WHY`, `pacenotes merge {typed(number)} "
            "--force`, or "
            f"one more pass:{steps}"
        )
    return (
        f"pass {len(review.passes) + 1} of {review.max_passes} at most:"
        f"{_steps(number, review, item, pr, repo, host, assistant)}"
    )


def _print(
    number: int,
    review: Review,
    item: Issue,
    pr: ChangeRequest | None,
    repo: str | None,
    host: Host,
    assistant: str,
) -> None:
    print(f"{named_issue(number)} review: {verdict(review).replace('**', '')}")
    print(f"language: {said(item.body)}")
    if pr:
        print(f"{host.words.change_request}: {pr.url}")
    for f in review.findings:
        where = f" {f.where}" if f.where else ""
        print(f"{f.id} {f.grade}{where} · {f.title} → {f.outcome}")
    if pr is None and review.next_step() not in (CLEAN, OFF):
        print(
            f"next: `pacenotes pr {typed(number)}` opens the "
            f"{host.words.change_request} the "
            f"review is kept "
            f"on, or has the branch's own close the issue"
        )
        return
    print(f"next: {_next(number, review, item, pr, repo, host, assistant)}")


def _body(review: Review, item: Issue, repo: str | None, host: Host) -> str:
    addresses = local.addresses(host, item)
    links = review_links(addresses, repo, Path.cwd())
    return render(review, addresses, language_of(item.body), links, host.comment_limit)


def _saved(
    number: int,
    review: Review,
    item: Issue,
    pr: ChangeRequest,
    repo: str | None,
    host: Host,
) -> str:
    """Writes the review on the pull request, the issue's taken there first: a move that
    fails leaves the action undone, to run again."""
    body = _body(review, item, repo, host)
    left = ""
    if review_place.differ(item, pr):
        left = f"\n#{number}: {_LEFT.format(pr.url)}"
    else:
        pr = review_place.move(item, pr, host)
    return (
        f"{named_issue(number)}: review comment "
        f"{review_place.write(pr, MARKER, body, host)}{left}"
    )


def _move(number: int, item: Issue, pr: ChangeRequest, host: Host) -> None:
    if review_place.kept_in(item) is None:
        print(f"{named_issue(number)}: no review on the issue, nothing to move")
        return
    if review_place.differ(item, pr):
        raise ReviewError(f"{named_issue(number)}: {_LEFT.format(pr.url)}")
    review_place.move(item, pr, host)
    print(f"{named_issue(number)}: review moved to {pr.url}")


def _specs(numbers: list[int], assistant: str) -> str:
    return " and ".join(
        f"`{program(assistant)} show {typed(n)} --comments none`" for n in numbers
    )


def _listed(lines: list[str]) -> str:
    return "\n".join(f"   - {line}" for line in lines or ["none"])


def program(assistant: str = CLAUDE) -> str:
    """The command that runs this CLI again, as it was started: the plugin's script
    through uv, else the program installed, for the same assistant."""
    told = "" if assistant == CLAUDE else f" --assistant {assistant}"
    started = Path(sys.argv[0]).absolute()
    script = Path(__file__).resolve().parents[3] / "scripts" / "pacenotes"
    if started.resolve() == script.resolve():
        return f"uv run -q --script {shlex.quote(str(script.resolve()))}{told}"
    if started.name == "__main__.py":
        return f"{shlex.quote(sys.executable)} -m pacenotes{told}"
    return f"{shlex.quote(str(started))}{told}"


def answer_file(number: int, brief: str) -> Path:
    """Where the reviewer writes its answer: outside the checkout, a new file each time
    the task is printed, so that a fresh reviewer never finds another's answer."""
    name = f"pacenotes-review-{slug(number)}-{brief}-{secrets.token_hex(4)}.json"
    return Path(tempfile.gettempdir()) / name


CHECK = Template(
    """\
You check, read-only, a fix in the checkout `$root`, branch `$branch`. Its changes
not committed yet are their only copy: never change, stash, reset or check out anything
there, nor commit, push or write to the host of its issues. You did
not write this fix and know nothing of how it was made: judge it from the code.

The finding, $id $grade$where: $title.
$told

Its last fix did not hold: pass $pass_ reopened it, because $why

The author's rule for the new fix, and the cases it has to decide, each with its test:
$rule

The fix: all that changed since `$head`, the commit pass $pass_ read, committed or
not: `git diff $head` and `git status`, the new files it lists included; the fixes of
other findings made since may be among them. The spec:
$specs. The rules: the repository's `CLAUDE.md` and `AGENTS.md` files, those of the
folders the change touches included.

Check the rule against the cause of the finding, then each case against the code and
its test, running the tests as they are whenever you can: the author saw each fail
without the fix. Look for the cases the rule has to decide and the list leaves out, the
ones next to the finding's included.

Your last message, in $language: whether the fix holds, then each case missing or wrong,
with why, or that there is none."""
)


DECISIONS = """
- The decisions in force on the files the change touches: one that goes against one of
  them, with no decision of the branch that replaces it, is a finding.
"""


def _decisions(base: str, head: str, root: Path) -> str:
    """The decisions in force on the files the branch changes, read in the checkout."""
    from pacenotes import decisions
    from pacenotes.templates import repo_root

    top = repo_root(root)
    if top is None or not decisions.turned_on(top):
        return ""
    kept = decisions.in_force(decisions.read(top)[0])
    touched = git.changed_between(base, head, root) if kept else []
    found = [d for d in kept if any(d.covers(path) for path in touched)]
    if not found:
        return ""
    return (
        DECISIONS.rstrip("\n")
        + "\n"
        + "\n".join(
            f"  - `{decisions.FOLDER / d.name}.md` ({named_issue(d.issue)}): "
            f"{d.title}. "
            f"{' '.join(d.text.split())}"
            for d in found
        )
    )


def _told(*texts: str) -> str:
    return " ".join(filter(None, texts))


def _brief(
    numbers: list[int],
    review: Review,
    item: Issue,
    opened: Opened,
    assistant: str,
) -> str:
    root = Path.cwd()
    first = _first(review, alone=False)
    file = answer_file(numbers[0], opened.id)
    record = (
        f"{program(assistant)} review {typed(numbers[0])} pass {shlex.quote(str(file))}"
    )
    fixed = [
        f"{f.id} {f.grade}{f' `{f.where}`' if f.where else ''}: {f.title}. "
        f"{_told(f.problem, f.scenario, f.consequence)} "
        f"Fixed in {f.commit[:7]}{f', test `{f.test}`' if f.test else ''}."
        for f in review.findings
        if opened.verify.get(f.id, "") == f.commit != ""
    ]
    native = [
        f"{n.id}{f' {n.severity}' if n.severity else ''}"
        f"{f' `{n.where}`' if n.where else ''}: {_told(n.problem, n.scenario)}"
        for n in opened.native
    ]
    earlier = [
        f"{f.id} {f.grade}{f' `{f.where}`' if f.where else ''}: {f.title} → {f.outcome}"
        for f in review.findings
    ]
    earlier += [
        f"dismissed in pass {done.number}{f' `{where}`' if where else ''}: "
        f"{found['title']} → {found['reason']}"
        for done in review.passes
        for found in done.ruled_out
        for where in [found["where"]]
    ]
    return BRIEF.substitute(
        brief=opened.id,
        keeps=KEEPS if first else LATER_KEEPS,
        looks=LOOKS if first else LATER_LOOKS,
        branch=git.branch(root),
        issues=" and ".join(f"issue {named_issue(n)}" for n in numbers),
        specs=_specs(numbers, assistant),
        decisions=_decisions(opened.base, opened.head, root),
        root=root,
        base=opened.base,
        head=opened.head,
        start=opened.start,
        native=_listed(native),
        fixed=_listed(fixed),
        earlier=_listed(earlier),
        language=_language(item),
        file=file,
        record=record,
    )


def _check(
    numbers: list[int],
    review: Review,
    item: Issue,
    key: str,
    rule_file: Path,
    rule: str,
    assistant: str,
) -> str:
    """The task of whoever checks a reopened finding's new fix before its commit."""
    finding = review.get([key])[0]
    if finding.status not in (OPEN, FIXED):
        raise ReviewError(
            f"{finding.id} is {finding.outcome}: only a fix a pass reopened is checked"
        )
    read = [done for done in review.passes if finding.id in done.checked]
    if not read and finding.status == OPEN:
        raise ReviewError(
            f"{finding.id} was never fixed: there is no fix that did not hold to "
            f"check, the next pass reads its first one"
        )
    if not read:
        raise ReviewError(
            f"{finding.id} was never reopened: the next pass reads its fix"
        )
    last = read[-1]
    if not last.checked[finding.id]:
        raise ReviewError(
            f"pass {last.number} found {finding.id}'s fix to hold: there is nothing "
            f"left to check"
        )
    root = Path.cwd()
    if not git.is_ancestor(last.head, root):
        raise ReviewError(
            f"this checkout does not hold `{last.head[:7]}`, which pass {last.number} "
            f"read: run it in the checkout on the issue's branch"
        )
    if not git.changed(root, leaving=rule_file):
        raise ReviewError(
            "nothing is changed since the last commit: the fix to check is the one not "
            "committed yet"
        )
    if not rule.strip():
        raise ReviewError(
            "the rule's file is empty: the rule in one sentence, then each case with "
            "its test"
        )
    return CHECK.substitute(
        root=root,
        branch=git.branch(root),
        id=finding.id,
        grade=finding.grade,
        where=f" `{finding.where}`" if finding.where else "",
        title=finding.title,
        told=_told(finding.problem, finding.scenario, finding.consequence),
        pass_=last.number,
        head=last.head,
        why=str(last.checked[finding.id]),
        rule=rule.strip(),
        specs=_specs(numbers, assistant),
        language=_language(item),
    )


def _source(
    host: Host, pr: ChangeRequest, root: Path, head: str, *, brief: bool = False
) -> str:
    """A tracking branch identifies the source even after a local rewrite.
    Without tracking, rely on the published tip or the files' branch name."""
    branch = git.run(["branch", "--show-current"], root).strip()
    tip = pr.head_commit
    if branch and branch == pr.head:
        if tip is None:
            return branch
        # Git hides the upstream when its remote or fetch refspec is missing.
        config = ["config", "--default", "", "--get"]
        remote = git.run([*config, f"branch.{branch}.remote"], root).strip()
        ref = git.first_merge_ref(branch, root)
        if ref is not None:
            if remote and ref == f"refs/heads/{branch}":
                address = git.run(["remote", "get-url", remote], root).strip()
                source = host.source_url(pr, ssh=address.startswith(("ssh://", "git@")))
                if hosts.matches_remote(source, address):
                    return branch
        elif head == tip or (tip and git.is_ancestor(tip, root)):
            return branch
    elif not branch and not brief and head == tip:
        return branch
    raise ReviewError(f"run the review on the source branch `{pr.head}` of {pr.url}")


def _read_range(
    args: argparse.Namespace,
    host: Host,
    review: Review,
    pr: ChangeRequest,
    *,
    alone: bool = False,
) -> tuple[str, str, str, str]:
    """The base and the head of the branch, where the native review was to start and
    the branch's name, once `--commit` is checked to be the range it had to read."""
    number, root = args.number, Path.cwd()
    if git.dirty(root):
        raise ReviewError(
            "the checkout has changes not committed: a pass reviews a commit"
        )
    if not args.commit:
        raise ReviewError("give --commit, the one the native review read")
    oid = r"([0-9a-fA-F]{40}(?:[0-9a-fA-F]{24})?)"
    span = re.fullmatch(rf"{oid}\.\.\.{oid}", args.commit)
    if not span:
        raise ReviewError(
            f"{args.commit!r} is no review range: give --commit START...SHA "
            f"from `pacenotes review {typed(number)}` and rerun the native review"
        )
    base, head = _to_review(host, root, pr)
    read = span[2].lower()
    if read != head:
        raise ReviewError(
            f"the native review read `{read[:7]}`, and the branch is at "
            f"`{head[:7]}`: run it again, `pacenotes review {typed(number)}` gives "
            f"its args"
        )
    start = _start(review, base, head, root, alone=alone)
    if span[1].lower() != start:
        gives = f"`pacenotes review {typed(number)}` gives its args"
        if not alone and review.mode != FULL:
            gives = f"on `{start}...{head}`"
        raise ReviewError(
            f"the review range changed: run the native review again, {gives}"
        )
    return base, head, start, _source(host, pr, root, head, brief=True)


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M")


def run(args: argparse.Namespace, host: Host) -> int:
    number, repo, action = args.number, args.repo, args.action
    check(for_checkout(repo), args.assistant, *MODEL_KEYS)
    rule = inputs.read(args.rule, "--rule") if action == "check" else ""
    given = args.file if action in ("pass", "brief", "native") else None
    text = inputs.read(given, f"{action} FILE") if given else ""
    need(host, CHANGE_REQUESTS, "review")
    item = host.issue(number, comments=True)
    found = review_place.pull_request(number, item, host)
    review = review_place.load(item, found, repo)
    if action == "check":
        numbers = review_place.issues(number, found)
        print(
            _check(
                numbers, review, item, args.id, Path(args.rule), rule, args.assistant
            )
        )
        return 0
    if action == "brief":
        if args.file:
            pr = review_place.needed(number, found, host)
            base, head, start, branch = _read_range(args, host, review, pr)
            review.open_pass(
                head, base, start, loads(text), branch=branch, extra=args.extra
            )
            print(_saved(number, review, item, pr, repo, host), file=sys.stderr)
        elif args.extra or args.commit:
            raise ReviewError(
                f"--{'extra' if args.extra else 'commit'} opens a pass: give it FILE, "
                f"what the native review found"
            )
        if review.opened is None:
            raise ReviewError(
                f"no pass is under way: `pacenotes review {typed(number)}` says "
                "what comes "
                f"next"
            )
        here = git.branch(Path.cwd())
        if here != review.opened.branch:
            raise ReviewError(
                f"the pass under way is on `{review.opened.branch}`, and this checkout "
                f"on `{here}`: run it in the checkout on that branch"
            )
        numbers = review_place.issues(number, found)
        print(_brief(numbers, review, item, review.opened, args.assistant))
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
            _print(number, review, item, found, repo, host, args.assistant)
        return 0
    pr = review_place.needed(number, found, host)
    if action == "move":
        _move(number, item, pr, host)
        return 0
    root = Path.cwd()
    if action == "pass":
        data = loads(text)
        base, head = ("", "") if review.opened else _to_review(host, root, pr)
        if not review.opened:
            _source(host, pr, root, head)
        review.record(head, base, _now(), data)
    elif action == "native":
        if review.mode != NATIVE:
            raise ReviewError(
                f"{REVIEW_MODE} is {review.mode}: a pass is recorded from the native "
                f"review alone only when it is {NATIVE}, `pacenotes review "
                f"{typed(number)}` "
                f"says what comes next"
            )
        base, head, start, _ = _read_range(args, host, review, pr, alone=True)
        review.record_native(head, base, start, _now(), loads(text), extra=args.extra)
    elif action == "fix":
        if args.same_as:
            fixed = review.fix_same(args.id, args.same_as, args.test or "")
        else:
            commit = git.resolve(args.commit, root)
            if not local.code_host(host, item).has_commit(commit):
                raise ReviewError(
                    f"{commit[:7]} is not on {host.name} yet, its link would be dead: "
                    f"`pacenotes pr {typed(number)}` pushes it"
                )
            subject = git.subject(commit, root)
            fixed = review.fix(args.id, commit, subject, args.test or "")
        locate = proof.at_commit(local.addresses(host, item), fixed.commit, root)
        fixed.test_links = proof.linked_tests(fixed.test, locate)
    elif action == "dismiss":
        review.settle(args.ids, DISMISSED, note=args.reason)
    elif action == "file":
        # A bare number would link to the fork's own in a comment there.
        other = (
            f"`{named_issue(args.issue)}`"
            if item.local or args.issue < 0
            else named_issue(args.issue)
        )
        review.settle(args.ids, FILED, note=other)
    elif action == "skip":
        review.settle(args.ids, SKIPPED, note=args.reason or "")
    print(_saved(number, review, item, pr, repo, host))
    try:
        _print(number, review, item, pr, repo, host, args.assistant)
    except (HostError, git.GitError) as error:
        print(f"next: `pacenotes review {typed(number)}`, once this is solved: {error}")
    return 0
