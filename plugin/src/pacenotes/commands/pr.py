from __future__ import annotations

import argparse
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


def own_request(number: int, host: Host) -> ChangeRequest:
    """The user's open change request of that number, refused when pacenotes may not
    push to its branch."""
    need(host, CHANGE_REQUESTS, "--pr")
    pull = host.change_request(number)
    if pull.state != OPEN:
        why = f"it is {pull.state}"
    elif pull.from_fork:
        why = "its branch is in another repository than the one yours are pushed to"
    elif number not in {mine.number for mine in host.my_change_requests()}:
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
    kept = local.of_branch(_own_fork(host, "--publish"), branch)
    if kept is None:
        raise HostError(f"--publish: {branch} has no local {host.words.change_request}")
    return kept


def _keep_on_fork(args: argparse.Namespace, host: Host, root: Path) -> int:
    """Opens the branch's change request in the fork's own repository, or updates it,
    with nothing written upstream."""
    if args.fill:
        raise SectionError("--local takes its description whole, with --body FILE")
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
    title = args.title or ""
    if not (title or found) and args.number is not None:
        title = host.issue(args.number).title
    if not (title or found):
        raise SectionError("--local needs --title, or the issue that gives it")
    body = None
    if args.body:
        body = description.whole(inputs.read(args.body, "--body"), "--body")
    if named := host.mentioned(f"{title}\n{body or ''}"):
        raise SectionError(
            f"the text names {', '.join(dict.fromkeys(named))}, where upstream would "
            f"show it: a local {host.words.change_request} names nothing of upstream"
        )
    new = ["log", "--no-show-signature", "--format=%h %B%x00", "HEAD", "--not", start]
    for told in git.run([*new, f"--remotes={ORIGIN}"], root).split("\0"):
        sha, _, message = told.strip().partition(" ")
        if named := host.mentioned(message):
            raise git.GitError(
                f"the message of {sha} names {', '.join(dict.fromkeys(named))}, where "
                f"upstream may show it once pushed: reword it first"
            )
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
    if behind := contribution.left_behind(mode, number, root):
        print(behind)
    return 0


def _closable(host: Host, number: int, pull: ChangeRequest) -> Issue:
    """The issue a line of the change request is about to close, refused unread."""
    try:
        return host.issue(number)
    except HostError as error:
        raise HostError(
            f"#{number} cannot be read, {host.words.of(pull.number)} is left without "
            f"`Closes #{number}`: {error}"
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
    if args.local:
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
    if mode:
        contribution.refuse(mode, branch, base, host, root, publishing=args.publish)
    if kept and not (found or contents or given is not None) and kept.body.strip():
        given = description.whole(kept.body, f"{numbers.written(-kept.number)}")
    if not host.uses_pacenotes() and (contents or (given is None and not found)):
        raise SectionError(
            "upstream does not use pacenotes: `--body FILE` gives the whole "
            "description, on upstream's own template when it has one"
        )
    pull = found[0] if found else None
    issue = None
    bodies = [pull.body if pull else "", *([] if given is None else [given])]
    if number is None:
        pass
    elif pull is not None and not all(description.closes(b, number) for b in bodies):
        issue = _closable(host, number, pull)
    elif contents or pull is None:
        issue = host.issue(number)
    addresses = issue.addresses if issue else ()
    inherits = Inherits(host.inherited)

    def written(current: str) -> str:
        body = current.replace("\r\n", "\n") if given is None else given
        if contents or (given is None and not found):
            body = _filled(body, contents, issue, root, host.layout, inherits)
        if number is not None:
            body = with_closes(body, number, *addresses)
        writes = contents or given is not None
        return description.signed(body, git.head(root)) if writes else body

    body = written(found[0].body if found else kept.body if kept else "")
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
            and number is not None
            and not description.closes(current, number, *addresses)
        ):
            print(f"{host.words.of(pull.number)} now also closes #{number}")
    else:
        title = args.title or (kept.title if kept else issue.title if issue else "")
        made = host.open_change_request(default, branch, title, body)
        closing = f", closing #{number}" if number is not None else ""
        print(f"{host.words.of(made.number)} opened as a draft{closing}: {made.url}")
        pull = made
    if kept and (fork := host.own_fork()):
        fork.close_change_request(kept.number)
        print(f"{numbers.written(-kept.number)} closed: {kept.url}")
    if mode and (behind := contribution.left_behind(mode, pull.number, root)):
        print(behind)
    if not pushed:
        print(f"{branch}: not pushed, the repository has no remote")
    print(_standing(body, base, root, host.layout, inherits))
    return 0
