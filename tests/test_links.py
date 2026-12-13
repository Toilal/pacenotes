"""References to the code, in code spans, made links to the commit they are about, and
read back as they were written."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pacenotes import git
from pacenotes.cli import main
from pacenotes.github import GitHub, GitHubAddresses
from pacenotes.links import Links, for_issue, review_links, unlinked
from pacenotes.review import Review
from pacenotes.review_comment import of_comment, render
from pacenotes.sections import fill
from pacenotes.templates import render as template
from tests.conftest import FakeGh, issue

URL = "https://github.com/o/r"
AUTHOR = ["-c", "user.name=t", "-c", "user.email=t@example.org"]
SOURCE = "".join(f"line {n}\n" for n in range(1, 31))
TESTS = "def test_a():\n    pass\n\n\ndef test_b():\n    pass\n"


def _commit(root: Path, message: str) -> str:
    git.run(["add", "-A"], root)
    git.run([*AUTHOR, "commit", "--quiet", "--no-verify", "-m", message], root)
    return git.head(root)


@pytest.fixture
def checkout(tmp_path: Path) -> tuple[Path, str, str]:
    """A checkout with two commits: the first, then the one the links are at."""
    git.run(["init", "--quiet"], tmp_path)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text(SOURCE)
    first = _commit(tmp_path, "first")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_app.py").write_text(TESTS)
    second = _commit(tmp_path, "second")
    return tmp_path, first, second


def _links(checkout: tuple[Path, str, str]) -> tuple[Links, str, str]:
    root, first, second = checkout
    return Links(GitHubAddresses(URL), root), first, second


@pytest.mark.spawns
@pytest.mark.parametrize(
    ("written", "anchor"),
    [
        ("src/app.py:12", "src/app.py#L12"),
        ("src/app.py:12-20", "src/app.py#L12-L20"),
        ("src/app.py", "src/app.py"),
        ("./src/app.py:3", "src/app.py#L3"),
        ("tests/test_app.py::test_b", "tests/test_app.py#L5"),
    ],
)
def test_a_reference_in_a_code_span_is_a_link_at_the_commit(
    checkout: tuple[Path, str, str], written: str, anchor: str
) -> None:
    links, _, commit = _links(checkout)

    text = links.text(f"See `{written}` there.", commit)

    assert text == f"See [`{written}`]({URL}/blob/{commit}/{anchor}) there."
    assert unlinked(text, URL) == f"See `{written}` there."


@pytest.mark.spawns
def test_a_commit_is_a_link_when_it_is_the_one_or_before_it(
    checkout: tuple[Path, str, str],
) -> None:
    links, first, second = _links(checkout)

    shown = links.text(f"Since `{first[:7]}`.", second)
    assert shown == f"Since [`{first[:7]}`]({URL}/commit/{first}).", shown
    assert unlinked(shown, URL) == f"Since `{first[:7]}`."
    assert links.text(f"Since `{second[:7]}`.", first) == f"Since `{second[:7]}`."
    assert links.text("Since `deadbeef`.", second) == "Since `deadbeef`."


@pytest.mark.spawns
@pytest.mark.parametrize(
    "text",
    [
        "Not there: `tests/test_app.py:2`.",
        "Not a file: `src/nope.py:2`.",
        "Not a reference: `x = 2` and `a b.py`.",
        "Not in a code span: src/app.py:12.",
        "Linked already: [`src/app.py:3`](https://example.org).",
        "In a link: [see `src/app.py:3`](https://example.org).",
        "By reference: [`src/app.py:3`][1] and [`src/app.py:4`][].",
        "A shortcut: [`src/app.py:3`].\n\n[`src/app.py:3`]: https://example.org",
        'With a title: [`src/app.py:3`](https://example.org "t").',
        "Its destination in angles: [`src/app.py:3`](<https://example.org/a b>).",
        "An image: ![`src/app.py:3`](https://example.org/a.png).",
        "In a block:\n\n```\n`src/app.py:3`\n```\n",
        "In a block:\n\n    `src/app.py:3`\n",
    ],
)
def test_what_is_no_reference_at_the_commit_stays_as_written(
    checkout: tuple[Path, str, str], text: str
) -> None:
    links, first, _ = _links(checkout)

    assert links.text(text, first) == text


def test_without_a_checkout_nothing_is_linked() -> None:
    assert (
        Links(GitHubAddresses(URL), None).text("`src/app.py:3`", "a" * 40)
        == "`src/app.py:3`"
    )


def test_reading_leaves_other_links_and_code_as_they_are() -> None:
    sha = "a" * 40
    ours = f"{URL}/blob/{sha}/src/app.py#L3"
    text = (
        f"[`src/app.py:3`]({ours}), [`src/app.py`]({URL}/commit/{sha}), "
        f"[`x.py`](https://github.com/other/lib/blob/{sha}/x.py#L3), "
        f"[`not a ref`]({ours}), [docs](https://example.org)"
        f"\n\n```\n[`src/app.py:3`]({ours})\n```\n"
    )

    assert unlinked(text, URL) == (
        f"`src/app.py:3`, `src/app.py`, "
        f"[`x.py`](https://github.com/other/lib/blob/{sha}/x.py#L3), "
        f"[`not a ref`]({ours}), [docs](https://example.org)"
        f"\n\n```\n[`src/app.py:3`]({ours})\n```\n"
    )
    assert unlinked(text, "") == text


@pytest.mark.spawns
def test_a_preview_takes_the_line_with_two_around(
    checkout: tuple[Path, str, str],
) -> None:
    links, first, _ = _links(checkout)

    assert (
        links.preview(first, "src/app.py", 10)
        == f"{URL}/blob/{first}/src/app.py#L8-L12"
    )
    assert links.preview(first, "src/app.py", 1).endswith("#L1-L3")
    assert links.preview(first, "src/app.py", 30).endswith("#L28-L30")
    assert links.preview(first, "src/nope.py", 3) == ""
    assert links.preview(first, "src/app.py", 0) == ""
    assert links.preview(first, "src/app.py", 31) == ""


def _review(head: str, base: str) -> Review:
    review = Review()
    review.record(
        head,
        base,
        "2026-12-12 10:00",
        [
            {
                "criticality": "major",
                "title": "Off by one in `src/app.py:10`",
                "file": "src/app.py",
                "line": 10,
                "problem": "It reads `src/app.py:11` too.",
                "scenario": "s",
                "consequence": "c",
            }
        ],
    )
    return review


@pytest.mark.spawns
def test_the_review_links_its_places_texts_and_commits(
    checkout: tuple[Path, str, str],
) -> None:
    links, first, second = _links(checkout)

    text = render(_review(second, first), GitHubAddresses(URL), links=links)

    blob = f"{URL}/blob/{second}/src/app.py"
    assert f"📍 [`src/app.py:10`]({blob}#L10)\n{blob}#L8-L12\n" in text
    assert f"[`src/app.py:11`]({blob}#L11)" in text
    assert f"[`src/app.py:10`]({blob}#L10)" in text.split("· Major ·")[1]
    assert f"[`{second[:7]}`]({URL}/commit/{second})" in text
    assert f"[`{first[:7]}` → `{second[:7]}`]({URL}/compare/{first}...{second})" in text


def test_a_review_without_links_says_its_places_in_code() -> None:
    text = render(_review("b" * 40, "a" * 40), GitHubAddresses(URL))

    assert "📍 `src/app.py:10`\n" in text
    assert "https://" not in text.split("pacenotes:review-state")[0]


@pytest.mark.spawns
def test_a_section_filled_is_linked_and_shown_as_written(
    checkout: tuple[Path, str, str],
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root, _, second = checkout
    monkeypatch.chdir(root)
    body = template("feature", "en")
    fake_gh.on("issue", "view", returns={**issue(7, "type:feature"), "body": body})
    fake_gh.on("issue", "edit")
    fake_gh.on("api", returns="{}")
    fake_gh.on("repo", "view", returns={"nameWithOwner": "o/r"})
    written = root / "specs.md"
    written.write_text("Read `src/app.py:3` and `tests/test_app.py::test_a`.\n")
    criteria = root / "acceptance.md"
    criteria.write_text("When `src/app.py:3` changes, then it shows.\n")

    args = [
        "section",
        "7",
        "--fill",
        f"specs={written}",
        "--fill",
        f"acceptance={criteria}",
    ]
    assert main(args) == 0

    posted = fake_gh.body_files[-1]
    assert f"[`src/app.py:3`]({URL}/blob/{second}/src/app.py#L3)" in posted
    assert (
        f"[`tests/test_app.py::test_a`]({URL}/blob/{second}/tests/test_app.py#L1)"
        in posted
    )
    assert "When `src/app.py:3` changes" in posted

    fake_gh.on(
        "issue",
        "view",
        returns={
            **issue(7, "type:feature"),
            "body": posted,
            "state": "OPEN",
            "comments": [],
        },
    )
    capsys.readouterr()
    assert main(["section", "7", "specs"]) == 0
    assert capsys.readouterr().out == (
        "Read `src/app.py:3` and `tests/test_app.py::test_a`.\n"
    )


def _posted_issue(body: str, comments: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        **issue(7, "type:feature"),
        "body": body,
        "state": "OPEN",
        "comments": comments,
        "closedByPullRequestsReferences": [],
    }


@pytest.mark.spawns
def test_link_puts_the_links_in_the_issue_and_its_review_alone(
    checkout: tuple[Path, str, str],
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root, first, second = checkout
    monkeypatch.chdir(root)
    body = fill(
        template("feature", "en"),
        {"specs": "Read `src/app.py:3`.", "brief": "Nothing to link."},
    )
    review = render(_review(second, first), GitHubAddresses(URL))
    comment = {
        "body": review,
        "viewerDidAuthor": True,
        "url": f"{URL}/issues/7#issuecomment-5",
    }
    fake_gh.on("issue", "view", returns=_posted_issue(body, [comment]))
    fake_gh.on("issue", "edit")
    fake_gh.on("pr", "list", returns=[])
    fake_gh.on("api", returns="{}")
    fake_gh.on("repo", "view", returns={"nameWithOwner": "o/r"})

    assert main(["link", "7"]) == 0

    out = capsys.readouterr().out
    assert out.splitlines()[0] == "#7: links in specs"
    posted, comment_body = fake_gh.body_files[-2:]
    assert posted == body.replace(
        "`src/app.py:3`", f"[`src/app.py:3`]({URL}/blob/{second}/src/app.py#L3)"
    )
    assert f"[`src/app.py:10`]({URL}/blob/{second}/src/app.py#L10)" in comment_body
    assert (
        comment_body.split("pacenotes:review-state")[1]
        == review.split("pacenotes:review-state")[1]
    )


def _linking_a_long_review(
    root: Path,
    first: str,
    second: str,
    fake_gh: FakeGh,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[str, Review]:
    """`link 7` set up on an issue whose review has F1 fixed: the issue's body."""
    monkeypatch.chdir(root)
    body = fill(template("feature", "en"), {"specs": "Read `src/app.py:3`."})
    review = _review(second, first)
    review.fix("F1", "c" * 40, test="tests/t.py::test_a")
    comment = {
        "body": render(review, GitHubAddresses(URL)),
        "viewerDidAuthor": True,
        "url": f"{URL}/issues/7#issuecomment-5",
    }
    fake_gh.on("issue", "view", returns=_posted_issue(body, [comment]))
    fake_gh.on("issue", "edit")
    fake_gh.on("pr", "list", returns=[])
    fake_gh.on("api", returns="{}")
    fake_gh.on("repo", "view", returns={"nameWithOwner": "o/r"})
    return body, review


@pytest.mark.spawns
def test_link_keeps_the_review_within_its_host_limit(
    checkout: tuple[Path, str, str],
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
) -> None:
    root, first, second = checkout
    _, review = _linking_a_long_review(root, first, second, fake_gh, monkeypatch)
    links = review_links(GitHubAddresses(URL), None, root)
    whole = render(review, GitHubAddresses(URL), links=links)
    monkeypatch.setattr(GitHub, "comment_limit", len(whole.encode("utf-8")) - 1)

    assert main(["link", "7"]) == 0

    comment_body = fake_gh.body_files[-1]
    assert len(comment_body.encode("utf-8")) < len(whole.encode("utf-8"))
    assert "It reads" not in comment_body.split("pacenotes:review-state")[0]
    assert of_comment(comment_body).to_json() == review.to_json()


@pytest.mark.spawns
def test_link_writes_nothing_when_the_review_is_too_long_for_its_host(
    checkout: tuple[Path, str, str],
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root, first, second = checkout
    _linking_a_long_review(root, first, second, fake_gh, monkeypatch)
    monkeypatch.setattr(GitHub, "comment_limit", 1_000)

    assert main(["link", "7"]) == 1

    assert fake_gh.body_files == []
    assert "over the 1,000 its host keeps" in capsys.readouterr().err


@pytest.mark.spawns
def test_show_prints_a_section_as_it_was_written(
    checkout: tuple[Path, str, str],
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root, _, second = checkout
    monkeypatch.chdir(root)
    linked = f"Read [`src/app.py:3`]({URL}/blob/{second}/src/app.py#L3)."
    body = fill(template("feature", "en"), {"specs": linked})
    fake_gh.on("issue", "view", returns=_posted_issue(body, []))
    fake_gh.on("pr", "list", returns=[])

    assert main(["show", "7", "--json"]) == 0

    specs = [
        s for s in json.loads(capsys.readouterr().out)["sections"] if s["id"] == "specs"
    ]
    assert specs[0]["content"] == "Read `src/app.py:3`."


@pytest.mark.spawns
def test_new_links_what_it_writes(
    checkout: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch, fake_gh: FakeGh
) -> None:
    root, _, second = checkout
    monkeypatch.chdir(root)
    specs = root / "specs.md"
    specs.write_text("In `src/app.py:3`.\n")
    fake_gh.on("issue", "create", returns=f"{URL}/issues/12\n")
    fake_gh.on("repo", "view", returns={"url": URL, "nameWithOwner": "o/r"})
    fake_gh.on("api", returns="{}")

    assert main(["new", "feature", "--title", "T", "--fill", f"specs={specs}"]) == 0

    assert (
        f"[`src/app.py:3`]({URL}/blob/{second}/src/app.py#L3)" in fake_gh.body_files[-1]
    )


@pytest.mark.spawns
def test_a_commit_github_lacks_gives_the_default_branch_or_no_link(
    checkout: tuple[Path, str, str],
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
) -> None:
    root, first, _ = checkout
    monkeypatch.chdir(root)
    fake_gh.on("repo", "view", returns={"nameWithOwner": "o/r"})
    fake_gh.on("api", fails="HTTP 404: Not Found")

    assert for_issue(GitHubAddresses(URL), GitHub(None), None, root)[1] == ""
    git.run(["update-ref", "refs/remotes/origin/HEAD", first], root)
    links, commit = for_issue(GitHubAddresses(URL), GitHub(None), None, root)
    assert commit == first
    assert links.text("`src/app.py:3`", commit).endswith(
        f"/blob/{first}/src/app.py#L3)"
    )


@pytest.mark.spawns
def test_link_run_again_changes_nothing(
    checkout: tuple[Path, str, str],
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root, first, second = checkout
    monkeypatch.chdir(root)
    links = Links(GitHubAddresses(URL), root)
    body = fill(
        template("feature", "en"),
        {"specs": links.text("Read `src/app.py:3`.", second)},
    )
    review = render(_review(second, first), GitHubAddresses(URL), links=links)
    comment = {"body": review, "viewerDidAuthor": True, "url": f"{URL}/issues/7#c-5"}
    fake_gh.on("issue", "view", returns=_posted_issue(body, [comment]))
    fake_gh.on("pr", "list", returns=[])
    fake_gh.on("api", returns="{}")
    fake_gh.on("repo", "view", returns={"nameWithOwner": "o/r"})

    assert main(["link", "7"]) == 0

    assert capsys.readouterr().out == (
        "#7: no link to add in the issue\n#7: no link to add in the review\n"
    )
    assert not [call for call in fake_gh.calls if "edit" in call or "PATCH" in call]


@pytest.mark.spawns
def test_brackets_in_code_or_escaped_open_no_link(
    checkout: tuple[Path, str, str],
) -> None:
    links, first, _ = _links(checkout)
    blob = f"{URL}/blob/{first}/src/app.py#L3"

    assert links.text("`a[` then `src/app.py:3` then `]`", first) == (
        f"`a[` then [`src/app.py:3`]({blob}) then `]`"
    )
    assert links.text("\\[ `src/app.py:3` \\]", first) == (
        f"\\[ [`src/app.py:3`]({blob}) \\]"
    )


@pytest.mark.spawns
def test_link_reads_the_review_with_the_passes_configured(
    checkout: tuple[Path, str, str],
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root, first, second = checkout
    monkeypatch.chdir(root)
    (root / ".pacenotes").mkdir()
    (root / ".pacenotes" / "config.yaml").write_text("review:\n  passes: 1\n")
    review = _review(second, first)
    review.max_passes = 1
    review.fix("F1", second, "fix", "tests/test_app.py::test_a")
    links = Links(GitHubAddresses(URL), root)
    posted = render(review, GitHubAddresses(URL), links=links)
    comment = {"body": posted, "viewerDidAuthor": True, "url": f"{URL}/issues/7#c-5"}
    body = template("feature", "en")
    fake_gh.on("issue", "view", returns=_posted_issue(body, [comment]))
    fake_gh.on("pr", "list", returns=[])
    fake_gh.on("api", returns="{}")
    fake_gh.on("repo", "view", returns={"nameWithOwner": "o/r"})

    assert main(["link", "7"]) == 0

    assert capsys.readouterr().out.endswith("#7: no link to add in the review\n")


@pytest.mark.spawns
def test_a_reason_stays_linked_at_the_pass_it_was_given_after(
    checkout: tuple[Path, str, str],
) -> None:
    links, first, second = _links(checkout)
    review = _review(first, first)
    review.settle(["F1"], "dismissed", note="`src/app.py:3` rules it out.")
    review.record(second, first, "2026-12-12 11:00", [])

    text = render(review, GitHubAddresses(URL), links=links)

    assert f"[`src/app.py:3`]({URL}/blob/{first}/src/app.py#L3) rules it out." in text


def test_link_without_a_checkout_writes_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    review = render(_review("b" * 40, "a" * 40), GitHubAddresses(URL))
    comment = {"body": review, "viewerDidAuthor": True, "url": f"{URL}/issues/7#c-5"}
    body = fill(template("feature", "en"), {"specs": "Read `src/app.py:3`."})
    fake_gh.on("issue", "view", returns=_posted_issue(body, [comment]))

    assert main(["link", "7"]) == 1

    assert "no link without a checkout" in capsys.readouterr().err
    assert [call[:2] for call in fake_gh.calls] == [["issue", "view"]]


@pytest.mark.spawns
@pytest.mark.parametrize(
    ("content", "line", "expected"),
    [
        ("a\n\x0c\nb\n", 3, "#L1-L3"),
        ("a\n\x0c\nb\n", 4, ""),
        ("a\u2028b\nc\n", 2, "#L1-L2"),
        ("a\u2028b\nc\n", 3, ""),
        ("a\nb", 2, "#L1-L2"),
        ("a\nb", 3, ""),
    ],
)
def test_a_preview_counts_the_lines_as_github_does(
    tmp_path: Path, content: str, line: int, expected: str
) -> None:
    git.run(["init", "--quiet"], tmp_path)
    (tmp_path / "a.txt").write_text(content, newline="")
    commit = _commit(tmp_path, "a")

    found = Links(GitHubAddresses(URL), tmp_path).preview(commit, "a.txt", line)

    assert found == (f"{URL}/blob/{commit}/a.txt{expected}" if expected else "")
