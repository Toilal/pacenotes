"""References to the code, written in code spans, as links to the commit they are
about, and back to what was written."""

from __future__ import annotations

import functools
import re
from collections.abc import Callable
from pathlib import Path

from pacenotes import git, markdown, proof
from pacenotes.host import Addresses, Host, HostError
from pacenotes.templates import repo_root

PATH = r"(?:[^\s:`]+/[^\s:`]+|[^\s:`/]+\.\w+)"
REFERENCE = re.compile(
    rf"(?P<path>{PATH})(?::(?P<line>\d+)(?:-(?P<last>\d+))?|::(?P<test>\S.*))?"
)
HASH = re.compile(r"[0-9a-f]{7,40}")
TICKS = re.compile(r"^(`+) ?(.*?) ?\1$", re.S)
# A link pacenotes put: into the repository, at a full commit.
LINKED = (
    r"\[(?P<code>(?P<tick>`+) ?(?P<written>[^`]+?) ?(?P=tick))\]"
    r"\({}/(?:[^)\s]*/)?[0-9a-f]{{40}}(?:/[^)\s]*)?\)"
)
AROUND = 2
UNLINKED_SECTIONS = ("acceptance", "readiness")


class Links:
    """Links to the code of one repository, as it is at the commits asked for: none
    without a checkout of it."""

    def __init__(self, addresses: Addresses | None, root: Path | None) -> None:
        self.addresses, self.root = addresses, root

    @functools.cache  # noqa: B019
    def _source(self, commit: str, path: str) -> str | None:
        if self.root is None or not commit:
            return None
        try:
            return git.file_at(commit, path, self.root)
        except git.GitError:
            return None

    def file(self, commit: str, path: str, line: int = 0, last: int = 0) -> str:
        """The link to a file, at these lines, '' when the commit does not have it."""
        path = path.removeprefix("./")
        if self.addresses is None or self._source(commit, path) is None:
            return ""
        return self.addresses.file(commit, path, line, last)

    def preview(self, commit: str, path: str, line: int) -> str:
        """The link the host shows as the code itself: the line, with a few around."""
        source = self._source(commit, path.removeprefix("./"))
        lines = _lines(source) if source is not None else 0
        if not 0 < line <= lines:
            return ""
        last = min(line + AROUND, lines)
        return self.file(commit, path, max(line - AROUND, 1), last)

    def commit(self, sha: str) -> str:
        return self.addresses.commit(sha) if self.addresses else ""

    def compare(self, start: str, end: str) -> str:
        return self.addresses.compare(start, end) if self.addresses else ""

    @functools.cache  # noqa: B019
    def _before(self, sha: str, commit: str) -> str:
        """The full sha of `sha` when it is `commit` or a commit before it, else ''."""
        if self.root is None or not commit:
            return ""
        try:
            full = git.resolve(sha, self.root)
            git.run(["merge-base", "--is-ancestor", full, commit], self.root)
        except git.GitError:
            return ""
        return full

    def _url(self, reference: str, commit: str) -> str:
        if HASH.fullmatch(reference):
            full = self._before(reference, commit)
            return self.commit(full) if full else ""
        found = REFERENCE.fullmatch(reference)
        if not found:
            return ""
        if found["test"]:
            source = self._source(commit, found["path"].removeprefix("./"))
            line = proof.line_of(source, found["test"]) if source else 0
            return self.file(commit, found["path"], line)
        line, last = int(found["line"] or 0), int(found["last"] or 0)
        return self.file(commit, found["path"], line, last)

    def text(self, text: str, commit: str) -> str:
        """The text with each code span that is a reference made a link, but between
        brackets, which may be a link already: its text stays what was written."""
        if not (self.addresses and self.addresses.home and commit):
            return text
        bracketed = _bracketed(text)
        out, at = [], 0
        for span in markdown.inline_code(text):
            code = text[span.start : span.end]
            inner = TICKS.match(code)
            if not inner or any(s < span.start < e for s, e in bracketed):
                continue
            url = self._url(inner[2], commit)
            if url:
                out += [text[at : span.start], f"[{code}]({url})"]
                at = span.end
        return "".join([*out, text[at:]])


def _lines(source: str) -> int:
    """How many lines a host numbers in a file: it ends them at a newline alone."""
    return source.count("\n") + (not source.endswith("\n") and bool(source))


def _bracketed(text: str) -> list[tuple[int, int]]:
    """Where the text is between brackets, outside code: the text of a link, inline,
    by reference or a shortcut, is."""
    code = {span.start: span.end for span in markdown.spans(text) if span.code}
    found, opened, at = [], [], 0
    while at < len(text):
        if at in code:
            at = code[at]
            continue
        char = text[at]
        if char == "\\":
            at += 2
            continue
        if char == "[":
            opened.append(at)
        elif char == "]" and opened:
            found.append((opened.pop(), at))
        at += 1
    return found


NONE = Links(None, None)


def is_reference(text: str) -> bool:
    return bool(HASH.fullmatch(text) or REFERENCE.fullmatch(text))


def unlinked(text: str, home: str) -> str:
    """The text as it was written, without the links pacenotes put on its references:
    to this repository's code, on a code span that is a reference. Any other link is
    the author's."""
    if not home:
        return text
    pattern = re.compile(LINKED.format(re.escape(home)))

    def written(found: re.Match[str]) -> str:
        return found["code"] if is_reference(found["written"]) else found[0]

    return markdown.sub_outside_code(pattern, written, text)


def names_code(text: str) -> bool:
    """Whether a code span of the text may be a reference: only then is a commit
    looked for."""
    for span in markdown.inline_code(text):
        inner = TICKS.match(text[span.start : span.end])
        if inner and is_reference(inner[2]):
            return True
    return False


def for_issue(
    addresses: Addresses, host: Host, repo: str | None, cwd: Path
) -> tuple[Links, str]:
    """The links of an issue, and the commit they are at: the checkout's HEAD when
    the host has it, else the default branch as last fetched; none outside a checkout
    of the issue's repository."""
    root = repo_root(cwd)
    try:
        if root is None or (repo and not git.is_checkout_of(repo, root)):
            return NONE, ""
        head = git.head(root)
        if host.has_commit(head):
            return Links(addresses, root), head
        return Links(addresses, root), git.resolve("origin/HEAD", root)
    except (git.GitError, HostError):
        return NONE, ""


def review_links(addresses: Addresses, repo: str | None, cwd: Path) -> Links:
    """The links of a review: its commits always, its code from a checkout of its
    repository alone."""
    root = repo_root(cwd)
    try:
        if root is not None and repo and not git.is_checkout_of(repo, root):
            root = None
    except git.GitError:
        root = None
    return Links(addresses, root)


def link_sections(
    contents: dict[str, str],
    addresses: Callable[[], Addresses],
    host: Host,
    repo: str | None,
    cwd: Path,
) -> dict[str, str]:
    """Sections about to be written, each linked but those whose lines pacenotes
    reads: the acceptance criteria link their proofs, the readiness is boxes."""
    linked = {k: v for k, v in contents.items() if k not in UNLINKED_SECTIONS}
    if not any(names_code(text) for text in linked.values()):
        return contents
    links, commit = for_issue(addresses(), host, repo, cwd)
    return {
        key: links.text(text, commit) if key in linked else text
        for key, text in contents.items()
    }
