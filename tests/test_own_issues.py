"""An issue that only the fork has, `local#1`: opened in its notes, built, reviewed and
proved on the fork, closed once its change is ready, published without it."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pacenotes import decisions, git, glab, hosts, notes, numbers, store
from pacenotes.cli import main
from pacenotes.github import GitHub
from pacenotes.host import Addresses, HostError

from . import test_contribution as contributing
from .test_contribution import FORK, UP
from .test_kept import Both, Capsys, GitLab, _brief, _finds, _plain, _told
from .test_kept import both as both
from .test_notes import HOME, _clone, _file, _noted, _passed

pytestmark = [pytest.mark.spawns, pytest.mark.real_host]
fork = contributing.fork
BRANCH = "feat-local-1-trips"


def _new(root: Path, capsys: Capsys, *args: str, title: str = "Trips") -> str:
    given = ("new", "feature", "--local", "--title", title, *args)
    return _told(capsys, *given)


def _ready(root: Path, capsys: Capsys) -> None:
    """Issue local#1, refined."""
    _new(root, capsys, "--size", "S")
    text = _file(root, "ac.md", "When a trip ends, then it is listed.\n")
    _told(capsys, "section", "local#1", "--fill", f"acceptance={text}")
    _told(capsys, "check", "local#1", "--all", "--ready")


def _built(root: Path, capsys: Capsys, *args: str) -> None:
    _ready(root, capsys)
    _told(capsys, "set", "local#1", "--status", "doing")
    _told(capsys, "start", BRANCH)
    contributing._commit(root, "trips.txt")
    _told(capsys, "pr", "local#1", *(args or _brief(root)))


def _delivered(root: Path, capsys: Capsys, *args: str) -> None:
    _built(root, capsys, *args)
    _reviewed(root, capsys)
    _told(capsys, "ac", "local#1", "AC-1", "--proof", "seen")
    _told(capsys, "pr", "local#1", "--ready")


def _reviewed(root: Path, capsys: Capsys) -> None:
    _passed(root, capsys, "local#1")


def _own(root: Path, number: int = 1) -> notes.OwnIssue:
    return notes.Notes.at(root).own(-number)


# Its number


@pytest.mark.parametrize(
    ("text", "number"),
    [
        *(("3", 3), ("#3", 3), ("local#3", -3)),
        *((text, None) for text in ("local-3", "-3", "local#0", "!3", "local#")),
    ],
)
def test_the_number_of_an_issue_is_read(text: str, number: int | None) -> None:
    assert numbers.issue_given(text) == number


@pytest.mark.parametrize(
    "args",
    [
        ("show", "local-1"),
        ("next", "local-1"),
        ("set", "7", "--blocked-by", "local-1"),
        ("review", "7", "file", "F1", "--issue", "local-1"),
    ],
)
def test_a_pull_request_is_no_issue(capsys: Capsys, args: tuple[str, ...]) -> None:
    with pytest.raises(SystemExit):
        main([*args])

    told = capsys.readouterr().err
    assert "local-1 is a change request of the fork, not local#1" in told


@pytest.mark.parametrize("command", ["branch", "checks", "pr"])
def test_the_two_are_told_apart_by_pr(
    fork: Path, both: Both, capsys: Capsys, command: str
) -> None:
    told = _told(capsys, command, "local-1", code=1)
    assert "local-1 is a change request of the fork, not local#1" in told

    told = _told(capsys, command, "local#1", "--pr", code=1)
    assert "local#1 is an issue that only the fork has, not local-1" in told
    assert both.writes == both.here == []


# Opened


@pytest.mark.parametrize("uses", [True, False])
def test_it_is_opened_in_the_notes_alone(
    fork: Path, both: Both, capsys: Capsys, uses: bool
) -> None:
    if not uses:
        _plain(both)
    why = _file(fork, "context.md", "Trips are lost.")
    text = _file(fork, "ac.md", "When a trip ends, then it is listed.\n")
    fills = ("--fill", f"context={why}", "--fill", f"acceptance={text}")
    labels = ("--priority", "high", "--size", "S", "--label", "of-mine")

    told = _new(fork, capsys, *labels, *fills)

    assert told == "local#1 .pacenotes/store/issues/local-1.md\n"
    own = _own(fork)
    assert (own.title, own.state) == ("Trips", "open")
    assert {"priority:high", "size:S", "of-mine"} <= {*own.labels}
    assert both.writes == both.here == []
    shown = _told(capsys, "show", "local#1")
    assert "local#1 Trips (open)" in shown
    assert "an issue of the fork alone" in shown
    assert "upstream's" not in shown
    assert "kept on the fork: not opened yet" in shown
    assert "Trips are lost." in shown
    assert "AC-1 [pending] When a trip ends" in shown
    assert "next: refine" in shown
    found = json.loads(_told(capsys, "show", "local#1", "--json"))
    assert (found["number"], found["name"]) == (-1, "local#1")


def test_its_json_gives_both_names(fork: Path, both: Both, capsys: Capsys) -> None:
    opened = json.loads(_new(fork, capsys, "--json"))

    assert (opened["number"], opened["name"]) == (-1, "local#1")


@pytest.mark.parametrize("case", ["no fork", "takes none"])
def test_it_is_refused_without_a_fork_to_keep_it(
    fork: Path, both: Both, capsys: Capsys, case: str
) -> None:
    if case == "no fork":
        git.run(["remote", "remove", "upstream"], fork)
        why = "not in contribution mode"
    else:
        turned_off = {"full_name": FORK, "has_pull_requests": False}
        both.fake.on("api", f"repos/{FORK}", returns=turned_off)
        why = "takes no pull request"

    told = _told(capsys, "new", "bug", "--local", "--title", "Trips", code=1)

    assert why in told
    assert both.writes == both.here == []
    assert "pacenotes" not in git.run(["branch", "--list", "pacenotes"], fork)


def test_it_is_read_in_contribution_mode_alone(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    git.run(["remote", "remove", "upstream"], fork)

    for args in (("show", "local#1"), ("set", "7", "--blocked-by", "local#1")):
        told = _told(capsys, *args, code=1)
        assert "local#1 is an issue of a fork alone" in told


def test_one_that_does_not_exist_is_said(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    for args in (("show", "local#4"), ("set", "local#4", "--status", "doing")):
        told = _told(capsys, *args, code=1)
        assert "the fork has no issue local#4" in told


def test_its_links_go_to_the_fork(fork: Path, both: Both, capsys: Capsys) -> None:
    text = _file(fork, "context.md", "See `code.txt`.")

    _new(fork, capsys, "--fill", f"context={text}")

    assert f"https://github.com/{FORK}/blob/" in _own(fork).body
    assert HOME not in _own(fork).body
    assert "See `code.txt`." in _told(capsys, "show", "local#1")
    _told(capsys, "section", "local#1", "--fill", f"specs={text}")
    _told(capsys, "link", "local#1")
    assert HOME not in _own(fork).body


@pytest.mark.parametrize("gone", ["closed", "deleted"])
def test_a_number_is_never_given_twice(
    fork: Path, both: Both, capsys: Capsys, gone: str
) -> None:
    _new(fork, capsys)
    _new(fork, capsys)
    if gone == "closed":
        _told(capsys, "set", "local#2", "--close", "done")
    else:
        folder = fork / store.PLACE
        git.run(["rm", "--quiet", "issues/local-2.md"], folder)
        git.run(["commit", "--quiet", "-m", "gone"], folder)

    assert _new(fork, capsys).startswith("local#3 ")


def _last(root: Path) -> list[str]:
    """The issues of the fork alone that origin has, by their titles."""
    listed = git.run(["ls-tree", "--name-only", "origin/pacenotes", "issues/"], root)
    names = [name for name in listed.split() if "local-" in name]
    texts = [git.file_at("origin/pacenotes", name, root) or "" for name in names]
    return [text.partition("title: ")[2].partition("\n")[0] for text in texts]


@pytest.mark.parametrize("first", [True, False])
def test_two_machines_at_once_lose_no_issue(
    fork: Path,
    both: Both,
    capsys: Capsys,
    monkeypatch: pytest.MonkeyPatch,
    first: bool,
) -> None:
    if not first:
        _new(fork, capsys, title="Before")
    other = _clone(fork)
    there = notes.Notes.at(other)
    sent = notes.Notes._sent
    raced = False

    def late(mine: notes.Notes) -> str:
        nonlocal raced
        if mine.checkout == Path.cwd() and not raced:
            raced = True
            there.open_own("Theirs", "", [])
        return sent(mine)

    monkeypatch.setattr(notes.Notes, "_sent", late)

    told = _new(fork, capsys, title="Mine")

    at = 2 if first else 3
    assert raced
    assert told == f"local#{at} .pacenotes/store/issues/local-{at}.md\n"
    assert _own(fork, at).title == "Mine"
    assert _own(fork, at - 1).title == "Theirs"
    git.run(["fetch", "--quiet", "origin"], fork)
    assert _last(fork) == [*([] if first else ["Before"]), "Theirs", "Mine"]


def test_out_of_reach_it_is_kept_here(fork: Path, both: Both, capsys: Capsys) -> None:
    _new(fork, capsys)
    origin, away = fork.parent / "me/r", fork.parent / "me/away"
    other = _clone(fork)
    origin.rename(away)

    told = _new(fork, capsys, title="Mine")

    assert "local#2" in told
    assert "not pushed to origin" in told
    away.rename(origin)
    notes.Notes.at(other).open_own("Theirs", "", [])
    told = _told(capsys, "show", "local#2")
    assert "issues/local-2.md of the notes changed on another machine too" in told
    assert "Mine" in told


def test_a_note_named_by_a_number_is_left_alone(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    _told(capsys, "set", "7", "--local")
    _new(fork, capsys)

    found = notes.Notes.at(fork)
    assert [*found.issues()] == [7]
    assert [own.number for own in found.owns()] == [-1]


# Listed


def test_it_is_listed_with_upstream_s(fork: Path, both: Both, capsys: Capsys) -> None:
    listed = [contributing._item(state="OPEN", comments=[])]
    both.fake.on("issue", "list", returns=listed)
    _new(fork, capsys, "--priority", "high")
    _new(fork, capsys, title="Other")
    _told(capsys, "set", "local#2", "--close", "turned-down")

    told = _told(capsys, "issues")
    assert told.index("#7 ") < told.index("local#1 ") < told.index("local#2 ")
    assert "local#2 turned down" in told
    rows = json.loads(_told(capsys, "issues", "--json"))
    assert [row.get("name") for row in rows] == [None, "local#1", "local#2"]
    assert "may be more" not in _told(capsys, "issues", "--limit", "2")
    told = _told(capsys, "next")
    assert told.index("local#1") < told.index("#7")
    assert "local#2" not in told
    both.fake.on("issue", "list", returns=[])
    assert _told(capsys, "search", "TRIPS") == "local#1 open refine Trips\n"
    assert _told(capsys, "search", "nowhere") == "no issue found\n"


# Changed


def test_only_its_file_changes(fork: Path, both: Both, capsys: Capsys) -> None:
    _told(capsys, "set", "7", "--local")
    _ready(fork, capsys)
    before = _noted(fork)
    told = _told(capsys, "set", "local#1", "--status", "doing", "--kind", "bug")
    _told(capsys, "ac", "local#1", "AC-1", "--proof", "seen")
    text = _file(fork, "ac.md", "When a trip ends, then it is mailed.\n")
    _told(capsys, "section", "local#1", "--fill", f"acceptance={text}")
    _told(capsys, "seal", "local#1")

    assert told == "local#1: +type:bug +status:doing -type:feature -status:ready\n"
    added = _noted(fork)[: -len(before)]
    assert len(added) == 4
    assert all(subject.startswith("issue local-1: ") for subject in added)
    assert "it is mailed" in _own(fork).body
    assert both.writes == both.here == []


def test_its_title_and_its_state_change(fork: Path, both: Both, capsys: Capsys) -> None:
    _new(fork, capsys)
    _told(capsys, "set", "local#1", "--status", "doing")

    told = _told(capsys, "set", "local#1", "--title", "Trips, sorted")
    assert told == "local#1: title\n"
    told = _told(capsys, "set", "local#1", "--close", "turned-down")
    assert "closed, turned down" in told
    own = _own(fork)
    assert (own.title, own.state, own.closed_as) == (
        "Trips, sorted",
        "closed",
        "turned down",
    )
    assert own.closed
    assert "status:doing" not in own.labels
    assert "nothing, the issue is closed" in _told(capsys, "show", "local#1")
    _told(capsys, "set", "local#1", "--reopen", "--status", "refine")
    own = _own(fork)
    assert (own.state, own.closed, own.closed_as) == ("open", "", "")
    assert "status:refine" in own.labels
    assert "one line" in _told(capsys, "set", "local#1", "--title", " ", code=1)


@pytest.mark.parametrize(
    "args", [("--title", "New"), ("--close", "done"), ("--reopen",)]
)
def test_upstream_s_issues_have_their_host_for_that(
    fork: Path, both: Both, capsys: Capsys, args: tuple[str, ...]
) -> None:
    told = _told(capsys, "set", "7", *args, code=1)

    assert "#7 is an issue of the host" in told
    assert both.writes == both.here == []


def test_it_is_always_kept_on_the_fork(fork: Path, both: Both, capsys: Capsys) -> None:
    _new(fork, capsys)
    before = _noted(fork)

    told = _told(capsys, "set", "local#1", "--no-local", code=1)

    assert "always kept there" in told
    _told(capsys, "set", "local#1", "--local")
    assert _noted(fork) == before


@pytest.mark.parametrize(
    ("waiting", "on"), [("7", "local#1"), ("local#1", "8"), ("local#1", "local#2")]
)
def test_an_issue_waits_on_one_of_the_other_kind(
    fork: Path, both: Both, capsys: Capsys, waiting: str, on: str
) -> None:
    both.fake.on("issue", "list", returns=[both.issue])
    _new(fork, capsys)
    _new(fork, capsys, title="Other")
    named = on if on.startswith("local") else f"#{on}"

    told = _told(capsys, "set", waiting, "--blocked-by", on)

    assert f"+blocked-by:{named}" in told
    assert f"waits on {named}" in _told(capsys, "show", waiting)
    assert f"(waits on {named})" in _told(capsys, "next").partition("Blocked:")[2]
    assert f"left, waits on {named}" in _told(capsys, "next", waiting)
    if on != "8":
        assert f"after {named}" in _told(capsys, "next", on, waiting)
        _told(capsys, "set", on, "--close", "done")
        assert "waits on" not in _told(capsys, "show", waiting)
    _told(capsys, "set", waiting, "--not-blocked-by", on)
    assert "waits on" not in _told(capsys, "show", waiting)
    assert both.writes == both.here == []


def test_it_cannot_wait_on_itself_nor_on_none(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    _new(fork, capsys)

    for on, why in (("local#1", "cannot wait on itself"), ("local#9", "has no issue")):
        assert why in _told(capsys, "set", "local#1", "--blocked-by", on, code=1)
    assert _own(fork).waits_on == []


def test_its_names_in_files_take_a_dash(fork: Path, both: Both, capsys: Capsys) -> None:
    _new(fork, capsys)

    assert _told(capsys, "branch", "local#1") == f"{BRANCH}\n"
    told = _told(capsys, "prototype", "local#1")
    assert ".pacenotes/prototype/local-1\n" in told
    kept = fork / ".pacenotes/decisions/7-trips-are-kept.md"
    kept.parent.mkdir(parents=True)
    kept.write_text("---\nissue: 7\n---\n# Trips are kept\n\n**Why**: So.\n")
    git.run(["add", "."], fork)
    git.run(["commit", "--quiet", "-m", "A decision"], fork)
    why = _file(fork, "why.md", "Because.")
    given = ("--issue", "local#1", "--title", "Trips are sorted", "--why", why)
    told = _told(capsys, "decisions", "add", *given)
    assert ".pacenotes/decisions/local-1-trips-are-sorted.md" in told
    assert "· local#1 · Trips are sorted" in _told(capsys, "decisions")
    found, wrong = decisions.read(fork)
    assert ({d.issue for d in found}, wrong) == ({7, -1}, [])


def test_a_branch_of_its_number_is_not_upstream_s(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    _new(fork, capsys)
    git.run(["branch", "feat-local-7-other"], fork)
    git.run(["branch", "feat-1-other"], fork)

    assert _told(capsys, "branch", "7", "--kind", "feature") == "feat-7-trips\n"
    assert _told(capsys, "branch", "local#1") == f"{BRANCH}\n"


def test_commands_about_upstream_refuse_it(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    _new(fork, capsys)
    text = _file(fork, "reply.md", "Done.")

    with pytest.raises(SystemExit):
        main(["reply", "local#1", "--body", text])
    told = _told(capsys, "adopt", "local#1", "--lang", "en", "--apply")
    assert "= local#1 already on a template" in told
    assert both.writes == both.here == []


# Delivered


@pytest.mark.parametrize("uses", [True, False])
def test_it_goes_to_ready_with_nothing_upstream(
    fork: Path, both: Both, capsys: Capsys, uses: bool
) -> None:
    if not uses:
        _plain(both)
    _built(fork, capsys, "--body", _file(fork, "b.md", "What it does.\n"))
    assert _own(fork).request == 3
    assert "kept on the fork: local-3" in _told(capsys, "show", "local#1")
    told = _told(capsys, "branch", "local#1")
    assert told.startswith(f"{BRANCH}\n")
    told = _told(capsys, "branch", "local-3", "--pr")
    assert "its work goes on by that issue" in told
    assert "not reviewed clean" in _told(capsys, "pr", "local#1", "--ready", code=1)
    _reviewed(fork, capsys)
    assert "AC-1" in _told(capsys, "pr", "local#1", "--ready", code=1)
    assert _own(fork).state == "open"
    _told(capsys, "ac", "local#1", "AC-1", "--proof", "seen")
    assert "next: merge" in _told(capsys, "show", "local#1")

    told = _told(capsys, "pr", "local#1", "--ready")

    assert "PR local-3 marked ready" in told
    assert "local#1 closed" in told
    pull = both.mine[3]
    assert (pull["state"], pull["isDraft"]) == ("OPEN", False)
    assert "local#1" not in pull["body"] + pull["comments"][0]["body"]
    own = _own(fork)
    assert (own.state, own.closed_as) == ("closed", "done")
    assert "status:doing" not in own.labels
    assert both.writes == []
    assert "already ready" in _told(capsys, "pr", "local#1", "--ready")
    contributing._commit(fork, "more.txt")
    assert "local-3 pushed" in _told(capsys, "pr", "local#1")
    told = _told(capsys, "branch", "local-3", "--pr")
    assert "its work goes on by that issue" in told


def test_it_takes_the_pull_request_opened_by_hand(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    _told(capsys, "start", BRANCH)
    contributing._commit(fork, "trips.txt")
    _told(capsys, "pr", "--local", "--title", "By hand")
    _new(fork, capsys)

    told = _told(capsys, "pr", "local#1")

    assert "local-3 pushed" in told
    assert [*both.mine] == [3]
    assert both.mine[3]["title"] == "By hand"
    assert _own(fork).request == 3


def test_a_finding_is_filed_as_one_in_a_code_span(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    _told(capsys, "set", "7", "--local")
    _told(capsys, "start", "feat-7-trips")
    contributing._commit(fork, "trips.txt")
    _told(capsys, "pr", "7", *_brief(fork))
    _finds(fork, capsys, "It skips one")
    _new(fork, capsys)

    _told(capsys, "review", "7", "file", "F1", "--issue", "local#1")

    [comment] = both.mine[3]["comments"]
    shown = comment["body"].partition("pacenotes:review-state")[0]
    spans = shown.count("`local#1`") + shown.count("<code>local#1</code>")
    assert shown.count("local#1") == spans > 0


def test_it_is_not_merged(fork: Path, both: Both, capsys: Capsys) -> None:
    _built(fork, capsys)

    told = _told(capsys, "merge", "local#1", "--force", code=1)

    assert "local#1 is kept on the fork: it is not merged" in told
    assert "`pacenotes pr local#1 --publish`" in told
    assert both.writes == []


# Published


@pytest.mark.parametrize("numbered", [True, False])
@pytest.mark.parametrize("uses", [True, False])
def test_published_alone_it_goes_on_with_upstream_s(
    fork: Path, both: Both, capsys: Capsys, uses: bool, numbered: bool
) -> None:
    if not uses:
        _plain(both)
    _delivered(fork, capsys, "--body", _file(fork, "b.md", "What it does.\n"))

    told = _told(capsys, "pr", *(["local#1"] if numbered else []), "--publish")

    assert "PR #9 opened as a draft: " in told
    assert "local#1: its work goes on with PR #9" in told
    both.pull["headRefName"] = BRANCH
    assert both.mine[3]["state"] == "CLOSED"
    sent = both.pull["body"] + "".join(both.texts)
    assert "What it does." in sent
    assert "Closes" not in sent
    assert "local#" not in sent
    own = _own(fork)
    assert (own.request, own.published) == (0, 9)
    assert "AC-1 [verified]" in _told(capsys, "show", "local#1")
    told = _told(capsys, "review", "local#1")
    assert "next: none, the review is clean" in told
    told = _told(capsys, "branch", "local#1")
    assert told.startswith(f"{BRANCH}\n")
    assert "PR #9 marked ready" in _told(capsys, "pr", "local#1", "--ready")
    assert not both.pull["isDraft"]
    contributing._commit(fork, "more.txt")
    told = _told(capsys, "pr", "local#1")
    assert "PR #9 pushed" in told
    assert "closes" not in told
    assert "local#" not in both.pull["body"] + "".join(both.texts)
    assert "has no local pull request" in _told(
        capsys, "pr", "local#1", "--publish", code=1
    )
    told = _told(capsys, "set", "local#1", "--status", "doing", "--size", "M")
    assert all("labels" not in " ".join(call) for call in both.writes)


@pytest.mark.parametrize("cut", ["opened", "closed", "marked"])
def test_a_publication_cut_short_goes_on(
    fork: Path, both: Both, capsys: Capsys, cut: str
) -> None:
    _delivered(fork, capsys)
    both.opens, both.closes = cut != "opened", cut != "closed"
    with pytest.MonkeyPatch.context() as fails:
        if cut == "marked":
            fails.setattr("pacenotes.upstream.Upstream.published_as", _fails)
        _told(capsys, "pr", "--publish", code=1)
    assert _own(fork).request == 3
    both.opens = both.closes = True

    _told(capsys, "pr", "--publish")

    assert len([c for c in both.writes if f"repos/{UP}/pulls" in c]) == 1
    assert _own(fork).published == 9
    assert both.mine[3]["state"] == "CLOSED"


def _fails(*_: object, **__: object) -> None:
    raise HostError("the notes cannot be written")


@pytest.mark.parametrize("cut", [True, False])
def test_published_with_an_issue_upstream_it_ends(
    fork: Path, both: Both, capsys: Capsys, cut: bool
) -> None:
    _built(fork, capsys)
    if cut:
        both.closes = False
        _told(capsys, "pr", "7", "--publish", code=1)
        both.closes = True

    told = _told(capsys, "pr", "7", "--publish")

    assert "local#1 closed, upstream's issue takes its place" in told
    assert "Closes #7" in both.pull["body"]
    assert "local#" not in both.pull["body"]
    own = _own(fork)
    assert (own.state, own.closed_as, own.published) == ("closed", "done", 0)
    assert both.mine[3]["state"] == "CLOSED"
    assert "PR #9 pushed" in _told(capsys, "pr", "7")


def test_one_upstream_closed_is_not_proposed_again_by_itself(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    _delivered(fork, capsys)
    _told(capsys, "pr", "--publish")
    both.pull["state"] = "CLOSED"
    writes = len(both.writes)
    both.fake.on("pr", "list", returns=[])
    pull, both.pull = both.pull, {}

    told = _told(capsys, "pr", "local#1", code=1)

    both.pull = pull
    assert "has no open pull request upstream from this branch any more" in told
    assert len(both.writes) == writes


def test_once_upstream_merged_it_is_cleaned_up(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    _delivered(fork, capsys)
    _told(capsys, "pr", "--publish")
    _told(capsys, "set", "local#1", "--reopen")
    both.pull |= {"state": "MERGED", "mergeCommit": {"oid": git.head(fork)}}

    told = _told(capsys, "merge", "local#1")

    assert "PR #9 already merged" in told
    assert "local#1 closed" in told
    assert _own(fork).state == "closed"


def test_gitlab_s_goes_from_its_opening_to_its_publication(
    fork: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    lab = GitLab()

    def reached(address: str) -> tuple[tuple[str, ...], str]:
        return ("gitlab.com",), "/".join(Path(address).parts[-2:])

    monkeypatch.setattr(hosts, "reached", reached)
    monkeypatch.setattr(hosts, "matches_remote", lambda repo, address: True)
    monkeypatch.setattr(glab, "run", lab.run)
    for number, server in ((1, lab.up), (2, lab.me)):
        rights = {"project_access": {"access_level": 40}}
        server.project |= {
            "id": number,
            "path_with_namespace": UP if number == 1 else FORK,
            "permissions": rights,
        }
    lab.up.files["main", ".pacenotes/config.yaml"] = "review: {passes: 3}\n"

    _delivered(fork, capsys)

    assert {name for name, _ in lab.written} == {FORK}
    assert _own(fork).state == "closed"
    told = _told(capsys, "pr", "--publish")
    assert "MR !1 opened as a draft" in told
    assert "local#" not in lab.up.requests[1]["description"]
    assert "the review is clean" in _told(capsys, "review", "local#1")


# What its publication leaves


@pytest.mark.parametrize("kept_too", [True, False])
@pytest.mark.parametrize("cut", ["no", "closed", "marked"])
def test_once_replaced_it_is_no_longer_kept(
    fork: Path, both: Both, capsys: Capsys, cut: str, kept_too: bool
) -> None:
    _built(fork, capsys)
    if kept_too:
        _told(capsys, "set", "7", "--local")
    if cut != "no":
        both.closes = cut != "closed"
        with pytest.MonkeyPatch.context() as fails:
            if cut == "marked":
                fails.setattr("pacenotes.upstream.Upstream.close_own", _fails)
            _told(capsys, "pr", "7", "--publish", code=1)
        both.closes = True

    _told(capsys, "pr", *(["7"] if cut != "closed" else []), "--publish")

    own = _own(fork)
    assert (own.state, own.request, own.published) == ("closed", 0, 0)
    assert "kept on the fork" not in _told(capsys, "show", "local#1")
    assert "kept on the fork" not in _told(capsys, "show", "7")
    told = _told(capsys, "pr", "--publish", code=1)
    assert "has no local pull request" in told
    assert _own(fork) == own
    _told(capsys, "set", "local#1", "--reopen")
    assert "kept on the fork: not opened yet" in _told(capsys, "show", "local#1")


@pytest.mark.parametrize("numbered", [True, False])
@pytest.mark.parametrize(
    ("line", "replaced"),
    [
        ("Closes #7", True),
        (f"Closes {HOME}/issues/7", True),
        ("Closes https://github.com/other/r/issues/7", False),
        ("Closes https://github.com/other/r/issues/99", False),
        ("See #7", False),
    ],
)
def test_one_is_replaced_by_the_issue_the_text_closes(
    fork: Path, both: Both, capsys: Capsys, line: str, replaced: bool, numbered: bool
) -> None:
    both.fake.on("issue", "view", "99", fails="not found")
    _built(fork, capsys)
    text = _file(fork, "up.md", f"What it does.\n\n{line}\n")
    if numbered:
        both.closes = False
        _told(capsys, "pr", "7", "--publish", "--body", text, code=1)
        both.closes = True
        _told(capsys, "pr", "--publish")
    else:
        _told(capsys, "pr", "--publish", "--body", text)

    state = "closed" if replaced or numbered else "open"
    assert _own(fork).state == state


def test_one_held_with_an_upstream_issue_is_replaced_by_another(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    both.fake.on("issue", "view", "8", returns=both.issue | {"number": 8})
    _told(capsys, "set", "7", "--local")
    _told(capsys, "start", "feat-7-trips")
    contributing._commit(fork, "trips.txt")
    _told(capsys, "pr", "7", *_brief(fork))
    _new(fork, capsys)
    _told(capsys, "pr", "local#1")

    _told(capsys, "pr", "8", "--publish")

    assert _own(fork).state == "closed"
    assert "kept on the fork" not in _told(capsys, "show", "7")


@pytest.mark.parametrize("cut", ["", "published_as", "show_again"])
@pytest.mark.parametrize("given", [["7"], ["local#1"], []])
def test_one_held_with_an_upstream_issue_is_not_replaced_by_it(
    fork: Path, both: Both, capsys: Capsys, given: list[str], cut: str
) -> None:
    _told(capsys, "set", "7", "--local")
    _told(capsys, "start", "feat-7-trips")
    contributing._commit(fork, "trips.txt")
    _told(capsys, "pr", "7", *_brief(fork))
    _new(fork, capsys)
    _told(capsys, "pr", "local#1")
    if cut:
        with pytest.MonkeyPatch.context() as fails:
            fails.setattr(f"pacenotes.upstream.Upstream.{cut}", _fails)
            _told(capsys, "pr", *given, "--publish", code=1)
        given = [name for name in given if name != "local#1"]

    _told(capsys, "pr", *given, "--publish")

    own = _own(fork)
    assert (own.state, own.request, own.published) == ("open", 0, 9)
    assert "Closes #7" in both.pull["body"]
    assert "kept on the fork" not in _told(capsys, "show", "7")


def test_the_lowest_issue_of_upstream_is_the_main_one(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    both.fake.on("issue", "view", "8", returns=both.issue | {"number": 8})
    _told(capsys, "set", "7", "--local")
    _told(capsys, "set", "8", "--local")
    _told(capsys, "start", "feat-7-trips")
    contributing._commit(fork, "trips.txt")
    _told(capsys, "pr", "7", *_brief(fork))
    _told(capsys, "pr", "8")

    told = _told(capsys, "pr", "--publish")

    assert "closing #7" in told
    body = both.pull["body"]
    assert body.index("Closes #7") < body.index("Closes #8")


@pytest.mark.parametrize("before", [True, False])
def test_the_review_shown_upstream_names_no_issue_of_the_fork(
    fork: Path, both: Both, capsys: Capsys, before: bool
) -> None:
    _built(fork, capsys)
    _new(fork, capsys, title="Other")
    _finds(fork, capsys, "It skips one", number="local#1")
    file = ("review", "local#1", "file", "F1", "--issue", "local#2")
    if before:
        _told(capsys, *file)
        assert "local#2" in both.mine[3]["comments"][0]["body"]
    _told(capsys, "pr", "--publish")
    if not before:
        _told(capsys, *file)

    [comment] = both.pull["comments"]
    assert "local#" not in comment["body"] + "".join(both.texts)
    assert "`fork`" in _told(capsys, "review", "local#1")


def test_its_decisions_are_not_proposed_upstream(
    fork: Path, both: Both, capsys: Capsys
) -> None:
    _built(fork, capsys)
    kept = fork / ".pacenotes/decisions/local-1-trips.md"
    kept.parent.mkdir(parents=True)
    kept.write_text("---\nissue: local#1\n---\n# Trips\n\n**Why**: So.\n")
    git.run(["add", "."], fork)
    git.run(["commit", "--quiet", "-m", "A decision"], fork)
    assert "local-3 pushed" in _told(capsys, "pr", "local#1")

    told = _told(capsys, "pr", "--publish", code=1)

    assert ".pacenotes/decisions/local-1-trips.md" in told
    assert both.writes == []
    git.run(["rm", "--quiet", str(kept)], fork)
    git.run(["commit", "--quiet", "-m", "Without it"], fork)
    assert "PR #9 opened" in _told(capsys, "pr", "--publish")


# What it says


@pytest.mark.parametrize("at", ["_fetched", "_on_origin"])
def test_opened_it_is_named_whatever_the_push_does(
    fork: Path, both: Both, capsys: Capsys, monkeypatch: pytest.MonkeyPatch, at: str
) -> None:
    _new(fork, capsys)
    there = notes.Notes.at(_clone(fork))
    sent = notes.Notes._sent

    def refused(mine: notes.Notes) -> str:
        monkeypatch.setattr(notes.Notes, "_sent", sent)
        there.open_own("Theirs", "", [])
        monkeypatch.setattr(notes.Notes, at, _fails)
        return sent(mine)

    monkeypatch.setattr(notes.Notes, "_sent", refused)

    told = _new(fork, capsys, title="Mine")

    assert told.startswith("local#2 ")
    assert "not pushed to origin" in told


def test_one_that_cannot_be_written_again_is_not_said_opened(
    fork: Path, both: Both, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    there = notes.Notes.at(_clone(fork))
    _new(fork, capsys)
    sent = notes.Notes._sent

    def raced(mine: notes.Notes) -> str:
        monkeypatch.setattr(notes.Notes, "_sent", sent)
        there.open_own("Theirs", "", [])
        monkeypatch.setattr(notes.Notes, "_write_own", _fails)
        return sent(mine)

    monkeypatch.setattr(notes.Notes, "_sent", raced)

    given = ("new", "feature", "--local", "--title", "Mine")
    told = _told(capsys, *given, code=1)

    assert "the notes cannot be written" in told
    assert "local#2" not in told
    assert _own(fork, 2).title == "Theirs"


def test_its_links_are_asked_of_the_host_once(
    fork: Path, both: Both, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    for _ in range(3):
        _new(fork, capsys)
    asked = []
    links = GitHub.links

    def counted(host: GitHub, url: str | None = None) -> Addresses:
        asked.append(url)
        return links(host, url)

    monkeypatch.setattr(GitHub, "links", counted)
    both.fake.on("issue", "list", returns=[])

    _told(capsys, "issues")
    assert asked == [None]
    asked.clear()
    _told(capsys, "show", "local#1")
    assert len(asked) == 1


@pytest.mark.parametrize("title", ["", "  ", "Two\nlines"])
def test_its_title_is_one_line(
    fork: Path, both: Both, capsys: Capsys, title: str
) -> None:
    told = _told(capsys, "new", "bug", "--local", "--title", title, code=1)

    assert "the title is one line" in told
    assert notes.Notes.at(fork).owns() == []


def test_a_change_refused_midway_says_what_was_done(
    fork: Path, both: Both, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    _new(fork, capsys)
    given = ("set", "local#1", "--title", "Other")

    told = _told(capsys, *given, "--no-local", code=1)
    assert "always kept there" in told
    assert "(done on local#1: title)" in told
    monkeypatch.setattr("pacenotes.upstream.Upstream.close_own", _fails)
    told = _told(capsys, *given, "--close", "done", code=1)
    assert "(done on local#1: title)" in told
