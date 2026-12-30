from __future__ import annotations

import argparse
from pathlib import Path

from pacenotes import contribution, description, git, inputs, integration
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
    elif host.fork and pull.head == integration.default_and_held([], Path.cwd())[0]:
        why = f"it comes from {pull.head}, the fork's default branch"
    else:
        return pull
    raise HostError(f"{host.words.of(number)} is left as it is: {why}")


def _push_alone(args: argparse.Namespace, host: Host) -> int:
    """Pushes the change request of that number, its title and description as they
    are, over the commit last read from origin: one this branch held, since any worktree
    of the clone may have fetched another."""
    if args.title or args.body or args.fill or args.ready:
        raise SectionError("--pr pushes alone, with no other option")
    root = Path.cwd()
    pull = own_request(args.number, host)
    named, branch = host.words.of(pull.number), git.branch(root)
    if branch != pull.head:
        raise git.GitError(f"on {branch}, not on {pull.head}, the branch of {named}")
    mode = contribution.at(root) if host.fork else None
    if mode:
        contribution.refuse_integration(mode, branch, pull.base, root)
    if not git.has_remote(root):
        print(f"{branch}: not pushed, the repository has no remote")
        return 0
    read = git.tip(f"refs/remotes/origin/{branch}", root)
    if not read:
        raise git.GitError(
            f"{branch} was never read from origin here: `pacenotes branch "
            f"{pull.number} --pr` reads it"
        )
    here = git.head(root)
    held = integration.was_at(f"refs/heads/{branch}", root)
    if integration.lacking(read, [here, *held], root):
        if not held:
            raise git.GitError(
                f"git keeps no reflog of {branch}, which would tell whether it ever "
                f"held the commits of origin, at {read}: left as it is. `git -c "
                f"core.logAllRefUpdates=true reset --keep {read}` starts one there, "
                f"and drops what was committed here since: start again from it"
            )
        raise git.GitError(
            f"{branch} has commits on origin that this one never held, at {read}: "
            f"left as it is, start again from them"
        )
    integration.push_over(branch, here, read, root)
    print(f"{named} pushed: {pull.url}")
    if mode and (behind := contribution.left_behind(mode, pull.number, root)):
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
        # merge imports this module.
        from pacenotes.commands import merge

        return merge.hand_over(args, host)
    root = Path.cwd()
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
    if mode:
        contribution.refuse_integration(mode, branch, base, root)
    if not host.uses_pacenotes() and (contents or (given is None and not found)):
        raise SectionError(
            "upstream does not use pacenotes: `--body FILE` gives the whole "
            "description, on upstream's own template when it has one"
        )
    pull = found[0] if found else None
    issue = None
    bodies = [pull.body if pull else "", *([] if given is None else [given])]
    if pull is not None and not all(description.closes(b, number) for b in bodies):
        issue = _closable(host, number, pull)
    elif contents or pull is None:
        issue = host.issue(number)
    addresses = issue.addresses if issue else ()
    inherits = Inherits(host.inherited)

    def written(current: str) -> str:
        body = current.replace("\r\n", "\n") if given is None else given
        if contents or (given is None and not found):
            body = _filled(body, contents, issue, root, host.layout, inherits)
        body = with_closes(body, number, *addresses)
        writes = contents or given is not None
        return description.signed(body, git.head(root)) if writes else body

    body = written(found[0].body if found else "")
    pushed = git.has_remote(root)
    if pushed:
        git.push(branch, root)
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
        if changed and not description.closes(current, number, *addresses):
            print(f"{host.words.of(pull.number)} now also closes #{number}")
    else:
        title = args.title or (issue.title if issue else "")
        made = host.open_change_request(default, branch, title, body)
        print(
            f"{host.words.of(made.number)} opened as a draft, closing #{number}: "
            f"{made.url}"
        )
        pull = made
    if mode and (behind := contribution.left_behind(mode, pull.number, root)):
        print(behind)
    if not pushed:
        print(f"{branch}: not pushed, the repository has no remote")
    print(_standing(body, base, root, host.layout, inherits))
    return 0
