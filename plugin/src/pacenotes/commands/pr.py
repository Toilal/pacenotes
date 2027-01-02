from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path

from pacenotes import (
    contribution,
    description,
    git,
    inputs,
    integration,
    local,
    numbers,
)
from pacenotes.commands import integrate
from pacenotes.contribution import ORIGIN, UPSTREAM
from pacenotes.description import with_closes
from pacenotes.host import CHANGE_REQUESTS, OPEN, ChangeRequest, Host, HostError, need
from pacenotes.issues import Issue
from pacenotes.numbers import named_issue, typed
from pacenotes.sections import SectionError, read_fills
from pacenotes.templates import (
    PR,
    Inherits,
    Layout,
    blank_description,
    body_for,
    foreign_pr_template,
    repo_root,
)


def _own_requests(
    host: Host, branch: str, *, closed: bool = False
) -> list[ChangeRequest]:
    return [p for p in host.change_requests(branch, closed=closed) if not p.from_fork]


def of_branch(host: Host) -> ChangeRequest | None:
    """The change request of the repository's branch that has the current one's name:
    the open one, else the newest. A fork's is another branch, and the default branch
    outlives those merged from it."""
    branch = git.branch(Path.cwd())
    own = _own_requests(host, branch, closed=True)
    if not own:
        return None
    found = max(own, key=lambda p: (p.state == OPEN, p.number))
    if found.state != OPEN and branch == host.settings().default_branch:
        return None
    return host.change_request(found.number)


def pull_request(number: int | None, host: Host) -> ChangeRequest:
    """The change request given, else the current branch's."""
    if number:
        return host.change_request(number)
    found = of_branch(host)
    if found is None:
        branch = git.branch(Path.cwd())
        raise HostError(f'no {host.words.change_request}s found for branch "{branch}"')
    return found


def fork_default(host: Host) -> str:
    """The default branch of the fork, '' for no fork or none named."""
    return integration.default_and_held([], Path.cwd())[0] if host.fork else ""


def _mine(number: int, host: Host) -> set[int]:
    """The user's open change requests of the repository that has that one."""
    if number > 0:
        return {pull.number for pull in host.my_change_requests()}
    return {-pull.number for pull in _own_fork(host, "--pr").my_change_requests()}


def own_request(number: int, host: Host) -> ChangeRequest:
    """The user's open change request of that number, refused when pacenotes may not
    push to its branch."""
    need(host, CHANGE_REQUESTS, "--pr")
    pull = host.change_request(number)
    if pull.state != OPEN:
        why = f"it is {pull.state}"
    elif pull.from_fork:
        why = "its branch is in another repository than the one yours are pushed to"
    elif number not in _mine(number, host):
        why = "it is someone else's"
    elif pull.head == host.settings().default_branch:
        why = f"it comes from {pull.head}, a default branch"
    elif pull.head == fork_default(host):
        why = f"it comes from {pull.head}, the fork's default branch"
    else:
        return pull
    raise HostError(f"{host.words.of(number)} is left as it is: {why}")


def _push_alone(args: argparse.Namespace, host: Host) -> int:
    """Pushes the change request of that number, its title and description as they
    are."""
    if args.number is None:
        raise SectionError("--pr pushes the one whose number is given")
    if any((args.title, args.body, args.fill, args.ready, args.local, args.publish)):
        raise SectionError("--pr pushes alone, with no other option")
    root = Path.cwd()
    pull = own_request(args.number, host)
    named, branch = host.words.of(pull.number), git.branch(root)
    if branch != pull.head:
        raise git.GitError(f"on {branch}, not on {pull.head}, the branch of {named}")
    mode = contribution.at(root) if host.fork else None
    if mode:
        contribution.refuse(mode, branch, pull.base, host, root)
    if not git.has_remote(root):
        print(f"{branch}: not pushed, the repository has no remote")
        return 0
    git.push(branch, integration.may_go_over(branch, root), root)
    print(f"{named} pushed: {pull.url}")
    if mode and (behind := contribution.left_behind(mode, pull.number, root)):
        print(behind)
    return 0


def _own_fork(host: Host, option: str) -> Host:
    fork = host.own_fork()
    if fork is None:
        raise HostError(
            f"{option}: no fork whose repository takes {host.words.change_request}s, "
            f"this is not contribution mode or the fork has them turned off"
        )
    return fork


def _local_one(host: Host, branch: str) -> ChangeRequest:
    """The local change request to publish, or, closed already, the one of a
    publication cut short before its issue was no longer kept on the fork."""
    opened = local.of_branch(_own_fork(host, "--publish"), branch)
    if opened:
        return replace(host.change_request(-opened.number), title=opened.title)
    if _own_requests(host, branch):
        for request in local.noted(host).local_requests():
            kept = host.change_request(-request)
            if kept.head == branch:
                return kept
    raise HostError(f"--publish: {branch} has no local {host.words.change_request}")


def _refuse_named(host: Host, text: str) -> None:
    if named := host.mentioned(text):
        raise SectionError(
            f"the text names {', '.join(dict.fromkeys(named))}, where upstream would "
            f"show it: a local {host.words.change_request} names nothing of upstream"
        )


def _issue_to_keep(
    number: int, branch: str, found: ChangeRequest | None, host: Host
) -> Issue:
    """The issue a local change request is about, refused when its work is on another
    one."""
    issue = host.issue(number)
    request = issue.note.request if issue.note else 0
    if request and (found is None or found.number != request):
        other = host.change_request(-request)
        if other.state == OPEN:
            raise HostError(
                f"{named_issue(number)} has {host.words.of(-request)} already, on "
                f"{other.head}, "
                f"and this is {branch}: {other.url}"
            )
    return issue


def _local_body(
    args: argparse.Namespace,
    issue: Issue | None,
    opened: ChangeRequest | None,
    host: Host,
    root: Path,
) -> str | None:
    """The description a local change request is given, None to leave it as it is:
    the one upstream would be given, but that it closes no issue once about one."""
    current = opened.body if opened else None
    contents = read_fills(args.fill or [], whole=False)
    for name, text in contents.items():
        description.whole(text, f"--fill {name}")
    if contents and not host.uses_pacenotes():
        raise SectionError(
            "upstream does not use pacenotes: `--body FILE` gives the whole "
            "description, on upstream's own template when it has one"
        )
    if args.body:
        body = description.whole(inputs.read(args.body, "--body"), "--body")
    elif contents or (issue and current is None and host.uses_pacenotes()):
        inherits = Inherits(host.inherited)
        body = _filled(current or "", contents, issue, root, host.layout, inherits)
        body = description.without_blank_closing(body)
    else:
        return None
    if issue is None and not (opened and opened.closes):
        return body
    if closing := description.closed_by_a_host(body):
        raise SectionError(
            f"the description closes {named_issue(closing)}, which the fork would "
            "take for its "
            f"own: leave it out, `--publish` adds what upstream's closes"
        )
    written = contents or args.body
    return description.signed(body, git.head(root)) if written else body


def _keep_on_fork(args: argparse.Namespace, host: Host, root: Path) -> int:
    """Opens the branch's change request in the fork's own repository, or updates it,
    with nothing written upstream."""
    if args.body and args.fill:
        raise SectionError("--body gives the whole description, --fill some sections")
    fork, mode = _own_fork(host, "--local"), contribution.needed(root)
    branch, default = git.branch(root), host.settings().default_branch
    instead = f"keep a branch made from {UPSTREAM}/{default}"
    contribution.refuse_gathering(mode, branch, instead)
    start = git.upstream(default, root)
    held = integration.read_fork([], root)
    if branch in {default, held.default, mode.branch}:
        raise git.GitError(f"{branch} is no change of its own: {instead}")
    contribution.refuse_integration(mode, branch, start, f"Instead, {instead}", root)
    if shown := _own_requests(host, branch):
        raise HostError(f"{branch} is proposed upstream already: {shown[0].url}")
    found = local.of_branch(fork, branch)
    issue = None
    if args.number is not None:
        issue = _issue_to_keep(args.number, branch, found, host)
    title = args.title or (issue.title if issue and not found else "")
    if not (title or found):
        raise SectionError("--local needs --title, or the issue that gives it")
    opened = host.change_request(-found.number) if found else None
    current = opened.body if opened else None
    body = _local_body(args, issue, opened, host, root)
    if body == current:
        body = None
    _refuse_named(host, f"{title}\n{body or ''}")
    new = ["log", "--no-show-signature", "--format=%h %B%x00", "HEAD", "--not", start]
    for told in git.run([*new, f"--remotes={ORIGIN}"], root).split("\0"):
        sha, _, message = told.strip().partition(" ")
        if named := host.mentioned(message):
            raise git.GitError(
                f"the message of {sha} names {', '.join(dict.fromkeys(named))}, where "
                f"upstream may show it once pushed: reword it first"
            )
    if issue and not issue.local:
        local.keep(host, issue.number, root)
        print(f"{named_issue(issue.number)}: kept on the fork")
    for line in integrate.follow_default(held, start, ["HEAD"], root):
        print(line)
    git.push(branch, integration.may_go_over(branch, root), root)
    if found is None:
        made = fork.open_change_request(held.default, branch, title, body or "")
        number, told = -made.number, f"opened as a draft on the fork: {made.url}"
    else:
        if title or body is not None:
            fork.edit_change_request(found.number, title=title or None, body=body)
        names = ["title"] * bool(title) + ["body"] * (body is not None)
        done = ["pushed"] + [f"{' and '.join(names)} updated"] * bool(names)
        number, told = -found.number, f"{', '.join(done)}: {found.url}"
    print(f"{numbers.written(number)} {told}")
    if issue:
        local.noted(host).keep(issue.number, -number)
    if behind := contribution.left_behind(mode, number, root):
        print(behind)
    if issue:
        text = (current or "") if body is None else body
        inherits = Inherits(host.inherited)
        print(_standing(text, default, root, host.layout, inherits))
    return 0


def _closes(body: str, number: int, host: Host) -> bool:
    """Whether the description closes that issue of upstream, by its number or its
    link: one into another repository may be to a number upstream lacks."""
    if description.closes(body, number):
        return True
    try:
        return description.closes(body, number, *host.issue(number).addresses)
    except HostError:
        return False


def _end_local(
    kept: ChangeRequest, pull: ChangeRequest, body: str, number: int | None, host: Host
) -> None:
    """Ends a local change request that upstream now has as `pull`: its review goes
    there, it is closed, then its issues are kept on the fork no more, each step left
    alone once done. Those of the fork alone go on with `pull`, or are closed when it is
    for an issue of upstream that the local one did not hold, told by its `body` or by
    `number`."""
    # review_place imports this module.
    from pacenotes import review_place

    named = numbers.written(kept.number)
    if review_place.carry(kept, pull, host):
        print(f"{named}: its review is taken to {host.words.of(pull.number)}")
    if kept.state == OPEN:
        host.close_change_request(kept.number)
        print(f"{named} closed: {kept.url}")
    told = {*description.closing_numbers(body)} - {*kept.closes, number}
    added = {n for n in told if _closes(body, n, host)}
    if number is not None and number > 0 and number not in kept.closes:
        added.add(number)
    marked = [n for n in added if local.is_kept(host, n)]
    # A publication cut short goes on by what the local one still holds: those added are
    # first, and those of the fork alone before upstream's, which tell what is added.
    for each in [*marked, *sorted(kept.closes)]:
        named = named_issue(each)
        if each > 0:
            local.noted(host).show_again(each)
            print(f"{named}: no longer kept on the fork")
        elif added:
            local.noted(host).close_own(each, "done", replaced=min(added))
            print(f"{named} closed, upstream's issue takes its place")
        else:
            local.noted(host).published_as(each, pull.number)
            print(f"{named}: its work goes on with {host.words.of(pull.number)}")


def _refuse_ended(number: int, pull: ChangeRequest | None, host: Host) -> None:
    """Refuses to propose upstream by itself a change of the fork alone that was
    published once, its change request there closed or another one's branch."""
    if pull and number in host.change_request(pull.number).closes:
        return
    raise HostError(
        f"{named_issue(number)} has no open {host.words.change_request} upstream from "
        f"this branch any more: `pacenotes pr {typed(number)} --local` keeps its "
        f"change on the fork again"
    )


def _closable(host: Host, number: int, pull: ChangeRequest) -> Issue:
    """The issue a line of the change request is about to close, refused unread."""
    try:
        return host.issue(number)
    except HostError as error:
        raise HostError(
            f"{named_issue(number)} cannot be read, {host.words.of(pull.number)} "
            "is left without "
            f"`Closes {named_issue(number)}`: {error}"
        ) from None


def _filled(
    current: str,
    contents: dict[str, str],
    issue: Issue | None,
    root: Path,
    layout: Layout,
    inherits: Inherits,
) -> str:
    """The description with these sections, on the template in use when it says nothing
    yet."""
    foreign = foreign_pr_template(repo_root(root), layout)
    bug = issue is not None and issue.kind == "bug"
    template = (
        "" if foreign else body_for(PR, None, root, layout=layout, inherits=inherits)[0]
    )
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


def _standing(
    body: str, base: str, root: Path, layout: Layout, inherits: Inherits
) -> str:
    """Where the description stands: what was done since, what it leaves empty."""
    blank = blank_description(root, layout, inherits)
    told, since = _since(body, blank, base, root)
    empty = ", ".join(description.empty(body, blank))
    lines = [f"description: {told}", *(f"  {subject}" for subject in since)]
    return "\n".join([*lines, *([f"empty: {empty}"] if empty else [])])


def run(args: argparse.Namespace, host: Host) -> int:
    if args.change_request:
        return _push_alone(args, host)
    if args.ready:
        if args.number is None or args.local or args.publish:
            raise SectionError("--ready takes the issue's number, no other option")
        # merge imports this module.
        from pacenotes.commands import merge

        return merge.hand_over(args, host)
    root = Path.cwd()
    kept_there = args.number is not None and local.is_kept(host, args.number)
    if args.local or (kept_there and not args.publish):
        return _keep_on_fork(args, host, root)
    if args.number is None and not args.publish:
        raise SectionError("pr needs the number of the issue it closes")
    if args.body and args.fill:
        raise SectionError("--body gives the whole description, --fill some sections")
    given = None
    if args.body:
        given = description.whole(inputs.read(args.body, "--body"), "--body")
    contents = read_fills(args.fill or [], whole=False)
    for name, text in contents.items():
        description.whole(text, f"--fill {name}")
    need(host, CHANGE_REQUESTS, "pr")
    branch = git.branch(root)
    default = host.settings().default_branch
    if branch == default:
        raise git.GitError(
            f"on {default}, the default branch: a {host.words.change_request} "
            f"needs its own branch"
        )
    found = _own_requests(host, branch)
    number = args.number
    base = found[0].base if found else default
    mode = contribution.at(root) if host.fork else None
    kept = _local_one(host, branch) if args.publish else None
    if kept and number is not None:
        _issue_to_keep(number, branch, replace(kept, number=-kept.number), host)
    if mode:
        contribution.refuse(mode, branch, base, host, root, publishing=args.publish)
    others: list[int] = []
    if kept:
        number = number or min(kept.closes, key=numbers.place, default=None)
        others = [n for n in kept.closes if n != number]
    signs = True
    if kept and not (found or contents or given is not None) and kept.body.strip():
        given = description.whole(kept.body, numbers.written(kept.number))
        signs = not description.written_at(given)
    if not host.uses_pacenotes() and (contents or (given is None and not found)):
        raise SectionError(
            "upstream does not use pacenotes: `--body FILE` gives the whole "
            "description, on upstream's own template when it has one"
        )
    pull = found[0] if found else None
    if number is not None and number < 0 and not kept:
        _refuse_ended(number, pull, host)
    upstreams = [n for n in (number, *others) if n is not None and n > 0]
    issue = None
    bodies = [pull.body if pull else "", *([] if given is None else [given])]
    if number is None:
        pass
    elif number > 0 and pull and not all(description.closes(b, number) for b in bodies):
        issue = _closable(host, number, pull)
    elif contents or pull is None:
        issue = host.issue(number)
    addresses = issue.addresses if issue else ()
    inherits = Inherits(host.inherited)

    def written(current: str) -> str:
        body = current.replace("\r\n", "\n") if given is None else given
        if contents or (given is None and not found):
            body = _filled(body, contents, issue, root, host.layout, inherits)
        for each in upstreams:
            body = with_closes(body, each, *(addresses if each == number else ()))
        writes = contents or (given is not None and signs)
        return description.signed(body, git.head(root)) if writes else body

    body = written(found[0].body if found else kept.body if kept else "")
    if kept and number is not None and kept_there and not kept.closes:
        local.noted(host).keep(number, -kept.number)
        kept = replace(kept, closes=(number,))
    pushed = git.has_remote(root)
    if pushed:
        git.push(branch, integration.may_go_over(branch, root), root)
    if found:
        pull = found[0]
        current = host.change_request(pull.number).body
        body = written(current)
        changed = body != current
        if args.title or changed:
            host.edit_change_request(
                pull.number, title=args.title or None, body=body if changed else None
            )
        names = ["title"] * bool(args.title) + ["body"] * changed
        done = ["pushed"] * pushed + [f"{' and '.join(names)} updated"] * bool(names)
        print(
            f"{host.words.of(pull.number)} {', '.join(done) or 'as it was'}: {pull.url}"
        )
        if (
            changed
            and number in upstreams
            and number is not None
            and not description.closes(current, number, *addresses)
        ):
            print(f"{host.words.of(pull.number)} now also closes {named_issue(number)}")
    else:
        title = args.title or (kept.title if kept else issue.title if issue else "")
        made = host.open_change_request(default, branch, title, body)
        closing = (
            f", closing {named_issue(number)}" if number in upstreams and number else ""
        )
        print(f"{host.words.of(made.number)} opened as a draft{closing}: {made.url}")
        pull = made
    if kept:
        _end_local(kept, pull, body, number, host)
    if mode and (behind := contribution.left_behind(mode, pull.number, root)):
        print(behind)
    if not pushed:
        print(f"{branch}: not pushed, the repository has no remote")
    print(_standing(body, base, root, host.layout, inherits))
    return 0
