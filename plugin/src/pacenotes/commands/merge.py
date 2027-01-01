from __future__ import annotations

import argparse
import json
import re
import shlex
import time
from collections import Counter
from pathlib import Path

from pacenotes import comments, config, git, local, review_place
from pacenotes.acceptance import (
    PENDING,
    AcceptanceError,
    Criterion,
    Seal,
    adding_it,
    blocking,
    changed,
    of_issue,
    seal_of,
    summary,
)
from pacenotes.commands import prototype
from pacenotes.commands.pr import pull_request
from pacenotes.commands.set import relabel
from pacenotes.config import (
    ACCEPTANCE,
    FULL,
    NONE,
    REVIEW_MODE,
    TURNED_OFF,
    UP_TO_DATE,
    for_checkout,
)
from pacenotes.description import closes, commit_message
from pacenotes.host import (
    CHANGE_REQUESTS,
    CLOSED,
    MERGE_METHOD_OVERRIDE,
    MERGED,
    OPEN,
    ChangeRequest,
    Host,
    HostError,
    OutdatedBranch,
    Settings,
    need,
)
from pacenotes.issues import Issue
from pacenotes.numbers import named_issue, typed
from pacenotes.review import Review, ReviewError, verdict
from pacenotes.review_comment import MARKER
from pacenotes.templates import Inherits, blank_description, repo_root

METHODS = ("squash", "rebase", "merge")
TRAILERS = re.compile(r"(?:[A-Za-z][\w-]*: \S.*(?:\n|\Z))+")
SQUASHED = re.compile(r"\((?:#|change request )\d+\)$")
CLOSE_WAIT = (1, 2, 3, 4)
FORCE = "; --force to merge anyway"


def method(settings: Settings, base: str, root: Path) -> str:
    """The merge method the repository offers first, else the one it allows that its
    history uses most."""
    allowed = [name for name in METHODS if name in settings.methods]
    if not allowed:
        raise HostError("the repository allows no merge method")
    if settings.preferred in allowed:
        return settings.preferred
    log = git.run(
        [
            "log",
            "--first-parent",
            "--format=%P%x09%s",
            "-n",
            "30",
            git.upstream(base, root),
        ],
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


def _closed(host: Host, numbers: list[int]) -> set[int]:
    """Those of the issues the host closes within the wait, all waited for at once."""
    closed: set[int] = set()
    for delay in (0, *CLOSE_WAIT):
        time.sleep(delay)
        closed |= {n for n in numbers if n not in closed and _is_closed(host, n)}
        if len(closed) == len(numbers):
            break
    return closed


def _is_closed(host: Host, number: int) -> bool:
    return host.issue(number).state == "closed"


def _closer(body: str, issue: Issue) -> str:
    """What closes the issue once the merge reaches the default branch."""
    if closes(body, issue.number):
        return f"`Closes {named_issue(issue.number)}`"
    return (
        "its closing link"
        if closes(body, issue.number, *issue.addresses)
        else "the host"
    )


def _end_own(host: Host, issues: list[Issue]) -> None:
    """Closes as done those that only the fork has: no host does."""
    for issue in issues:
        if issue.number < 0 and issue.state == OPEN:
            local.noted(host).close_own(issue.number, "done")
            print(f"{named_issue(issue.number)} closed")


def _close(host: Host, issues: list[Issue], body: str) -> None:
    _end_own(host, issues)
    issues = [issue for issue in issues if issue.number > 0]
    closed = _closed(host, [issue.number for issue in issues])
    for issue in issues:
        number = issue.number
        if number in closed:
            changes = relabel(host, number, status="none")
            print(
                f"{named_issue(number)} "
                f"closed{', ' + ' '.join(changes) if changes else ''}"
            )
        else:
            closer = _closer(body, issue)
            print(
                f"{named_issue(number)} is still open: {closer} closes it only "
                f"once merged into the default branch; its status is kept"
            )


def _others(host: Host, number: int, pr: ChangeRequest) -> list[Issue]:
    """The issues the change request closes besides `number`."""
    return [host.issue(n) for n in review_place.issues(number, pr)[1:]]


def _rules(
    host: Host, branch: str, source: Host | None = None
) -> tuple[config.Config, str]:
    """The gates that branch asks for, with why when they cannot be read: the fork's
    own on an upstream that does not use pacenotes. `source`, the host that has it when
    it is another one."""
    if host.uses_pacenotes():
        return config.at_branch(source or host, branch)
    return config.of_contribution(repo_root(Path.cwd())), ""


def _reviewed(
    issue: Issue, pr: ChangeRequest, repo: str | None, mode: str, *, held: bool
) -> tuple[Review, str]:
    """The review of the change request in that mode, and where it stands. One that
    cannot be read is refused only when `held`, and not turned off."""
    try:
        review = review_place.load(issue, pr, repo)
    except ReviewError as error:
        review = Review(mode=mode)
        if mode == NONE:
            return review, f"{verdict(review)} The one it has cannot be read: {error}"
        if held:
            raise
        return review, f"cannot be read, {error}"
    review.mode = mode
    return review, verdict(review)


def _reviewing(number: int, review: Review, pr: ChangeRequest) -> str:
    """What lets the merge through, for a review that holds it."""
    unread = review.lacks_reviewer() or not review.passes
    if unread and not (review.open() or review.opened):
        capped = len(review.passes) >= review.max_passes
        extra = " --extra" if capped else ""
        return (
            f"`pacenotes review {typed(number)} brief FILE --commit "
            f"START...SHA{extra}` opens "
            f"{'one more pass, if the user wants it,' if capped else 'a pass'} "
            f"with one, whatever {REVIEW_MODE} says on {pr.head}"
        )
    return f"pacenotes review {typed(number)}, run on its branch {pr.head}"


def _unreviewed(
    number: int, review: Review, pr: ChangeRequest, host: Host
) -> tuple[str, str]:
    """Why a change request without any review pass is held, and what lets it through.
    Its own configuration may turn off the review its target asks for, or its reviewer:
    a pass made by it would hold the merge again."""
    why = "no pass"
    way = (
        f"the `pacenotes:review` skill or `pacenotes review {typed(number)}`, run "
        "on its "
        f"branch {pr.head}, makes the first pass"
    )
    source = host.own_fork() if pr.number < 0 else None
    own, unread = _rules(host, pr.head_commit or pr.head, source)
    if unread or own.get(REVIEW_MODE) == NONE:
        off = f"{pr.head} turns off the review {pr.base} asks for"
        why = f"{why}, and {unread}" if unread else f"{why}, {off}"
    if unread or own.get(REVIEW_MODE) not in (FULL, review.mode):
        way = _reviewing(number, review, pr)
    if comments.by_another(pr.comments, MARKER):
        why += ", and the review someone else left there is not read"
        way = f"its author can merge instead; {way}"
    return why, way


def _accepted(
    issues: list[Issue], *, forced: bool, needed: bool = True, way_out: str = FORCE
) -> None:
    """Refuses, unless forced, while one of the issues has a criterion that holds the
    merge, naming each; else says where the criteria of each stand. Not `needed`, none
    holds it."""
    if not needed:
        for issue in issues:
            _, criteria, _ = of_issue(issue.body)
            stand = f" ({summary(criteria)})" if criteria else ""
            print(f"{named_issue(issue.number)} acceptance: {TURNED_OFF}{stand}")
        return
    holding: list[str] = []
    for issue in issues:
        present, criteria, malformed = of_issue(issue.body)
        seal = seal_of(issue.body)
        held = blocking(present, criteria, malformed, seal)
        if held and not forced:
            way = _way(issue, present, criteria, malformed, seal)
            holding.append(
                f"{named_issue(issue.number)} is not accepted: {held} ({way}"
            )
        elif criteria:
            print(
                f"{named_issue(issue.number)} "
                f"{summary(criteria)}{' (forced)' if held else ''}"
            )
        elif held:
            print(f"{named_issue(issue.number)}: {held} (forced)")
    if holding:
        raise AcceptanceError(f"{'); '.join(holding)}{way_out})")


def _way(
    issue: Issue,
    present: bool,
    criteria: list[Criterion],
    malformed: list[str],
    seal: Seal | None,
) -> str:
    """What lets the merge through, for what holds it."""
    if not present:
        return adding_it(issue.number, issue.body, issue.labels)
    if malformed or not criteria:
        return f"pacenotes ac {typed(issue.number)} --format"
    ways = []
    if any(c.status == PENDING for c in criteria):
        ways.append(
            f"pacenotes ac {typed(issue.number)}; AC-… --proof TEXT once verified, "
            f"--defer HOW for one checkable only once deployed"
        )
    if changed(seal, criteria):
        ways.append(
            f"`pacenotes seal {typed(issue.number)}` once the criteria changed are "
            "approved"
        )
    return "; ".join(ways)


def _up_to_date(host: Host, pr: ChangeRequest, *, forced: bool, needed: bool) -> None:
    """Refuses, unless forced, a branch that lacks commits of its base. Not `needed`,
    one that does, or that cannot be counted, is only said."""
    name = host.words.of(pr.number)
    unknown = ""
    lacking = 0
    try:
        lacking = host.behind(pr.number)
    except HostError as error:
        if needed and not forced:
            raise
        unknown = f"unknown, {error}"
    commits = f"{lacking or 'no'} commit{'s' if lacking > 1 else ''} of {pr.base}"
    if not needed:
        stand = f"behind {pr.base}: {unknown}" if unknown else f"it lacks {commits}"
        print(f"{name} up-to-date check: {TURNED_OFF} ({stand})")
    elif unknown:
        print(f"{name} behind {pr.base}: {unknown} (forced)")
    elif lacking and not forced:
        raise HostError(
            f"{name} lacks {commits}: the `pacenotes:update` "
            f"skill brings it up to date (--force to merge anyway)"
        )
    elif lacking:
        print(f"{name} lacks {commits} (forced)")


def _credits(host: Host, number: int, chosen: str) -> str:
    """The co-authors the host names at the end of the message it would write itself."""
    text = host.merge_message(number, chosen)
    last = text.strip().split("\n\n")[-1]
    named = TRAILERS.fullmatch(last) and "co-authored-by:" in last.lower()
    return last if named else ""


def _merge(
    host: Host, pr: ChangeRequest, chosen: str, settings: Settings
) -> tuple[str, str] | None:
    """Merges it. When the repository has the host write the description in the
    commit, gives it without what only pacenotes reads, and with the co-authors the
    host adds."""
    number, body = pr.number, pr.body
    if chosen not in settings.describing:
        return host.merge(
            number,
            chosen,
            expected_closes=pr.closes,
            expected_head=pr.head_commit or "",
        )
    blank = blank_description(Path.cwd(), host.layout, Inherits(host.inherited))
    message = commit_message(
        body.replace("\r\n", "\n"), blank, closing=settings.closing_in_commit
    )
    credits = _credits(host, number, chosen)
    if credits and not message.rstrip().endswith(credits):
        message = f"{message.rstrip()}\n\n{credits}\n"
    return host.merge(
        number,
        chosen,
        message,
        from_description=True,
        expected_closes=pr.closes,
        expected_head=pr.head_commit or "",
    )


def _submit(
    host: Host, pr: ChangeRequest, chosen: str, settings: Settings
) -> tuple[str, str] | None:
    number = pr.number
    mark_ready = pr.draft
    if mark_ready and pr.head_commit is not None:
        # The ready transition cannot be pinned. Recheck before writing,
        # and still require the original commit on the actual merge.
        if not pr.head_commit.strip():
            raise HostError("missing head commit, check the branch and run merge again")
        current = host.change_request(number)
        if current.head_commit != pr.head_commit:
            raise HostError("head changed, check the branch and run merge again")
        if current.base != pr.base:
            raise HostError("target changed, check the base and run merge again")
        if set(current.closes) != set(pr.closes):
            raise HostError(
                "closing issues changed, check the issues and run merge again"
            )
        mark_ready = current.draft

    name = host.words.of(number)
    recovery = ""
    if mark_ready and pr.head_commit is not None:
        recovery = (
            f"\nThe draft may now be ready. Check {pr.url} for changes and any "
            "queued or automatic merge. Manually restore draft status there only "
            "if the request is still open, no merge is pending and the team still "
            "wants a draft."
        )
    phase = "marking ready"
    try:
        if mark_ready:
            host.mark_ready(number)
        phase = "requesting merge"
        source = _merge(host, pr, chosen, settings)
        phase = "checking merge status"
        done = host.state(number)
    except (HostError, json.JSONDecodeError) as error:
        way = ""
        if isinstance(error, OutdatedBranch):
            way = (
                f"\nThe `pacenotes:update` skill brings it up to date with {pr.base}, "
                "its conflicts resolved."
            )
        if recovery:
            raise HostError(
                f"{name} error while {phase}: {error}{way}{recovery}"
            ) from None
        if phase == "requesting merge":
            raise HostError(f"{name} not merged: {error}{way}") from None
        if isinstance(error, json.JSONDecodeError):
            raise HostError(f"{name} error while {phase}: {error}") from None
        raise
    if done != MERGED:
        raise HostError(
            f"{name} is not merged yet ({done.upper()}): a merge "
            f"queue, a pipeline or a rule holds it. After the request, "
            "the host controls how later pushes affect the merge"
            f"{recovery or ': ' + pr.url}"
        )
    return (pr.head, pr.head_commit) if pr.head_commit else source


def _drop_prototypes(root: Path, closing: list[Issue]) -> Path | None:
    """Removes the issues' prototypes from the main checkout, which it returns; None
    when git cannot tell it: the merge is done by then, so what is left is only said."""
    try:
        main = git.main_checkout(root)
    except git.GitError as error:
        kept = ", ".join(named_issue(issue.number) for issue in closing)
        print(f"prototype of {kept}: not looked for nor removed ({error})")
        return None
    for each in closing:
        found = prototype.folder(main, each.number)
        try:
            if prototype.remove(main, each.number):
                print(f"{found}: removed")
        except OSError as error:
            print(f"{found}: not removed ({error.strerror or error})")
    return main


def _built_in(root: Path, head: str) -> Path | None:
    """The checkout `root` is in, when the work was done there without a worktree."""
    try:
        if git.branch(root) != head or git.linked(root):
            return None
        return git.top(root)
    except git.GitError:
        return None


def _dropping(head: str) -> str:
    return f"`git branch -D {shlex.quote(head)}` once nothing on it is left to keep"


def _go_back(here: Path, head: str, default: str) -> bool:
    """Takes the checkout from the merged branch back to the default one, unless
    something there is not committed."""
    way = f"`git switch {shlex.quote(default)}`"
    if git.has_remote(here):
        way += ", then `git pull --ff-only`"
    way += f", then {_dropping(head)}"
    try:
        if git.holds_changes(here):
            print(
                f"{here}: left on {head}, changes are pending; once they are committed "
                f"or set aside: {way}"
            )
            return False
        git.switch(default, here, default)
    except git.GitError as error:
        print(f"{here}: left on {head} ({error}); once settled: {way}")
        return False
    print(f"{here}: back on {default}")
    return True


def _delete_local(here: Path, head: str, merged: str | None) -> None:
    """Deletes the branch when its last commit is the one merged: any other may be
    nowhere else."""
    try:
        if merged is None:
            why = "the commit merged is unknown"
        elif git.resolve(f"refs/heads/{head}", here) != merged:
            why = "its last commit is not the one merged"
        else:
            git.run(["branch", "--quiet", "-D", "--", head], here)
            print(f"{head} deleted here")
            return
    except git.GitError as error:
        why = str(error)
    print(f"{head} kept here: {why}; {_dropping(head)}")


def _closed_by(host: Host, number: int, pr: ChangeRequest) -> Issue:
    issue = host.issue(number, comments=True)
    told = min(pr.number, number) < 0 and number in pr.closes
    if number < 0 and not told:
        raise HostError(
            f"{host.words.of(pr.number)} is not the one of {named_issue(number)}"
        )
    if not (told or closes(pr.body, number, *issue.addresses)):
        raise HostError(
            f"{host.words.of(pr.number)} does not close {named_issue(number)}: "
            f"`pacenotes pr {typed(number)}` adds `Closes {named_issue(number)}`"
        )
    return issue


def _gates(
    args: argparse.Namespace,
    host: Host,
    pr: ChangeRequest,
    issue: Issue,
    *,
    forced: bool,
    way_out: str = FORCE,
) -> tuple[config.Config, list[Issue]]:
    """Refuses, unless forced or merged already, a change request whose review is not
    clean or that closes an issue not accepted, `way_out` ending what is said; else
    says where both stand. Returns the rules it is held to and the issues it closes."""
    merged = pr.state == MERGED
    target, unread = _rules(host, pr.base)
    if unread:
        print(f"every gate is kept: {unread}")
    mode = str(target.get(REVIEW_MODE))
    held = not merged and not forced
    reviewed, stands = _reviewed(issue, pr, args.repo, mode, held=held)
    unclean = reviewed.blocking()
    way = _reviewing(args.number, reviewed, pr) if unclean else ""
    if held and reviewed.never_run():
        unclean, way = _unreviewed(args.number, reviewed, pr, host)
    if unclean and held:
        raise ReviewError(
            f"{named_issue(args.number)} is not reviewed clean: {unclean}, "
            f"on {host.words.of(pr.number)} ({way}{way_out})"
        )
    holding = bool(unclean) or reviewed.never_run()
    print(
        f"{named_issue(args.number)} review: {stands.replace('**', '')}"
        f"{' (forced)' if forced and not merged and holding else ''}"
    )
    closing = [issue, *_others(host, args.number, pr)]
    _accepted(
        [issue, *(other for other in closing[1:] if other.state != "closed")],
        forced=forced or merged,
        needed=bool(target.get(ACCEPTANCE)),
        way_out=way_out,
    )
    return target, closing


def _kept(number: int, host: Host) -> ChangeRequest | None:
    """The local change request of an issue kept on the fork, whose branch is checked
    out here; None for an issue that is not."""
    if not local.is_kept(host, number):
        return None
    words = host.words
    found = review_place.pull_request(number, host.issue(number), host)
    if found is None:
        raise HostError(
            f"{named_issue(number)} is kept on the fork and has no open "
            f"{words.change_request} "
            f"there: `pacenotes pr {typed(number)}` opens it"
        )
    here = git.branch(Path.cwd())
    if here != found.head:
        raise HostError(f"on {here}, not on {found.head}, {words.of(found.number)}'s")
    return found


def hand_over(args: argparse.Namespace, host: Host) -> int:
    """`pr N --ready`: the branch's change request marked ready, once it passes the
    gates of a merge."""
    if args.body or args.fill or args.title:
        raise HostError(
            "--ready only marks it ready: give the title and the description first, "
            "in a `pacenotes pr` of their own"
        )
    need(host, CHANGE_REQUESTS, "pr")
    pr = _kept(args.number, host) or pull_request(None, host)
    name = host.words.of(pr.number)
    if pr.state != OPEN:
        raise HostError(f"{name} is {pr.state}: {pr.url}")
    issue = _closed_by(host, args.number, pr)
    _, closing = _gates(args, host, pr, issue, forced=False, way_out="")
    if pr.draft:
        host.mark_ready(pr.number)
    _end_own(host, closing)
    print(f"{name} {'marked' if pr.draft else 'already'} ready, not merged: {pr.url}")
    return 0


def run(args: argparse.Namespace, host: Host) -> int:
    need(host, CHANGE_REQUESTS, "merge")
    if local.is_kept(host, args.number):
        raise HostError(
            f"{named_issue(args.number)} is kept on the fork: it is not merged, "
            "`pacenotes "
            f"integrate` takes it in, `pacenotes pr {typed(args.number)} "
            "--publish` proposes "
            f"it upstream, once the user agreed; nothing was changed"
        )
    root = Path.cwd()
    pr = pull_request(args.pr, host)
    number, url, state = pr.number, pr.url, pr.state
    base, head = pr.base, pr.head
    if state == CLOSED:
        raise HostError(
            f"{host.words.of(number)} is closed without being merged: {url}"
        )
    if state != MERGED and host.fork and not host.may_merge(number):
        raise HostError(
            f"{host.words.of(number)} is upstream's to merge, and you may not merge "
            f"there: nothing was changed, {url}"
        )
    issue = _closed_by(host, args.number, pr)
    target, closing = _gates(args, host, pr, issue, forced=args.force)
    settings = host.settings()
    source = None
    if state != MERGED:
        _up_to_date(host, pr, forced=args.force, needed=bool(target.get(UP_TO_DATE)))
        configured = str(for_checkout(args.repo).get("merge.method"))
        chosen = args.method or (
            method(settings, base, root) if configured == "auto" else configured
        )
        if MERGE_METHOD_OVERRIDE in host.lacks and chosen not in settings.methods:
            allowed = ", ".join(sorted(settings.methods))
            if not allowed:
                raise HostError("the repository allows no merge method")
            raise HostError(
                f"merge method {chosen} is unavailable, choose --method from {allowed}"
            )
        source = _submit(host, pr, chosen, settings)
        print(f"{host.words.of(number)} merged ({chosen}): {url}")
    else:
        print(f"{host.words.of(number)} already merged: {url}")
    _close(host, closing, pr.body)
    main = _drop_prototypes(root, closing)
    merged = source[1] if source is not None and source[0] == head else None
    default = settings.default_branch
    here = None if pr.from_fork or head == default else _built_in(root, head)
    if not git.has_remote(root):
        print(f"{base}: nothing pushed nor pulled, the repository has no remote")
        if here and _go_back(here, head, default):
            _delete_local(here, head, merged)
        return 0
    gone = settings.deletes_merged and not pr.from_fork and head != default
    if not (settings.deletes_merged or pr.from_fork):
        # A retry cannot use the current branch tip as proof of what merged.
        if source is None or source[0] != head:
            print(f"{head} not deleted on origin: merged head unknown")
        else:
            with git.cleanup_destination(root) as address:
                if not address or not host.merged_to(pr, address):
                    print(
                        f"{head} not deleted on origin: cannot verify push destination"
                    )
                else:
                    try:
                        git.delete_merged(root, head, source[1], address)
                        print(f"{head} deleted on origin")
                        gone = True
                    except git.GitError as error:
                        print(f"{head} not deleted on origin: {error}")
    if gone:
        try:
            git.forget(head, root)
        except git.GitError as error:
            print(f"origin's {head} still known here: {error}")
    back = here is not None and _go_back(here, head, default)
    pulled, branch = (here, default) if here and back else (main, base)
    if pulled is None:
        print(f"{base}: not pulled in the main checkout")
        return 0
    try:
        if git.branch(pulled) == branch:
            if host.fork:
                git.follow_upstream(branch, pulled)
                print(f"{pulled}: {branch} brought up to upstream's")
            else:
                git.pull(pulled)
                print(f"{pulled}: {branch} pulled")
    except git.GitError as error:
        print(f"{pulled}: not pulled ({error})")
    if here and back:
        _delete_local(here, head, merged)
    return 0
