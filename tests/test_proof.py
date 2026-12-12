"""A proof as GitHub shows it, and back to what was given."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

import pytest

from pacenotes import git
from pacenotes.github import GitHubAddresses
from pacenotes.proof import (
    CI,
    COMMAND,
    LATER,
    SEEN,
    TEST,
    at_commit,
    given,
    line_of,
    shown,
)

RUN = "https://github.com/o/r/actions/runs/123"


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("tests/test_a.py::test_b", TEST),
        ("`tests/test_a.py::test_b`", TEST),
        ("src/inbox.test.ts::shows nothing when empty", TEST),
        (f"green on 3.9 to 3.14: {RUN}", CI),
        (f"`uv run pytest` in {RUN}", CI),
        ("`uv build` makes the wheel", COMMAND),
        ("`uv run pytest tests/test_a.py::test_b` passes", COMMAND),
        ("seen on a phone", SEEN),
        ("https://github.com/o/r/pull/3", SEEN),
    ],
)
def test_the_kind_of_a_proof_is_told_from_its_text(text: str, kind: str) -> None:
    line = shown(text, is_run=GitHubAddresses("").is_run)

    assert line.startswith(f"{kind} ")
    assert given(line) == (kind, text if kind != TEST else text.strip("`"))


@pytest.mark.parametrize(
    "link",
    [
        f"https://code.example/o/r/-/blob/{'a' * 40}/tests/test_a.py#L3-5",
        f"https://code.example/o/r/src/{'a' * 40}/tests/test_a.py#lines-3",
        f"https://code.example/o/r/src/{'a' * 40}/tests/test_a.py",
    ],
)
def test_a_test_linked_at_a_full_commit_reads_back_whatever_its_host(
    link: str,
) -> None:
    assert given(f"{TEST} [`test_b`]({link})") == (TEST, "tests/test_a.py::test_b")


@pytest.mark.parametrize(
    "text",
    [
        "tests/test_a.py::TestB::test_c",
        "tests/test_a.py::test_b[x-1], src/a b.py",
        "src/(app)/inbox.test.ts::returns []",
        "tests/test_a.py::test_b, then by hand",
        "tests/test_a.py::test_b[1, 2]",
    ],
)
def test_a_linked_test_reads_back_as_it_was_given(text: str) -> None:
    blob = f"https://github.com/o/r/blob/{'a' * 40}"
    line = shown(text, lambda path, name: f"{blob}/{quote(path)}#L3")

    assert "](https://" in line
    assert given(line) == (TEST, text)


def test_a_line_without_an_emoji_is_no_proof() -> None:
    assert given("seen on a phone") is None
    assert given(f"{LATER} prod, a day after") == (LATER, "prod, a day after")


SOURCE = """\
# def test_full() is below
import login
class TestOther:
    def test_box(self): ...
    def test_empty(self): ...
    def test_full(self): ...

class TestInbox(
    Base
):
    def test_empty(self): ...

def test_box(): ...
it("returns nothing", () => {})
it("returns", () => {})
test.only('returns []', () => {})
func (s *Suite) TestGo(t *testing.T) {
    @Test void opens() {}
"""


PYTHON = '''\
import pytest
QUOTES = '"""'
class TestA(Base):
    def test_x(self):
        assert x == """\\
hello
def test_z():
class TestZ:
""".strip()
# more
    @pytest.mark.slow
    async def test_y(self): ...

    if pytest:
        class TestInner:
            def test_x(self): ...

def test_z(): ...
def test_twice(): ...
def test_twice(): ...
'''


@pytest.mark.parametrize(
    ("name", "line"),
    [
        ("TestA::test_x", 4),
        ("TestA::test_y", 12),
        ("TestA::TestInner::test_x", 16),
        ("test_z", 18),
        ("test_y[1]", 12),
        ("test_twice", 0),
        ("TestZ", 0),
        ("TestA::test_z", 0),
        ("TestA::", 0),
    ],
)
def test_the_line_of_a_python_test_is_read_from_its_syntax(
    name: str, line: int
) -> None:
    assert line_of(PYTHON, name) == line


GO = """\
package a

/* was:
func TestOld(t *testing.T) {
}
*/
func TestOld(t *testing.T) {
}
/* new */ func TestNew(t *testing.T) {
}
"""
RUST = """\
mod tests {
    fn parses() { let s = r#"
hello
"#; }
// more
    fn adds() {}
}
pub(crate) mod others {
    fn adds() {}
    fn other() {}
}
"""
TYPESCRIPT = """\
describe("Inbox", () => {
  it("renders", () => { expect(html).toBe(`
hello
`) })
  it("is empty", () => {})
})
describe("Outbox", () => {
  it("is empty", () => {})
  it("sends", () => {})
})
"""


def test_a_comment_before_a_suite_leaves_it_as_deep() -> None:
    source = """\
describe("Inbox", () => {
  describe("list", () => {
    /* slow */ describe("pages", () => {
      it("turns", () => {})
    })
    /* both
       mailboxes */ describe("search", () => {
      it("finds", () => {})
    })
    it("is empty", () => {})
  })
})
"""
    assert line_of(source, "Inbox::list::pages::turns") == 4
    assert line_of(source, "Inbox::list::search::finds") == 8
    assert line_of(source, "Inbox::list::is empty") == 10


@pytest.mark.parametrize(
    "opening",
    [
        'test.describe("Outbox", () => {',
        'test.describe.serial("Outbox", () => {',
        'describe.each([1, 2])("Outbox %i", () => {',
        'describe.skipIf(cond)("Outbox", () => {',
        "describe.each`",
        'describe "Outbox" do',
        'xdescribe("Outbox", () => {',
        'fdescribe.each([1, 2])("Outbox %i", () => {',
        'xcontext "Outbox" do',
    ],
)
def test_a_suite_ends_at_the_next_one_however_it_opens(opening: str) -> None:
    source = f"""\
test.describe("Inbox", () => {{
  test("is empty", () => {{}})
}})
{opening}
  test("is empty", () => {{}})
  test("sends", () => {{}})
}})
"""
    assert line_of(source, "Inbox::is empty") == 2
    assert line_of(source, "Inbox::sends") == 0


@pytest.mark.parametrize(
    ("source", "name", "line"),
    [
        (GO, "TestOld", 7),
        (GO, "TestNew", 9),
        (RUST, "tests::adds", 6),
        (RUST, "others::adds", 9),
        (RUST, "tests::other", 0),
        (TYPESCRIPT, "Inbox::is empty", 5),
        (TYPESCRIPT, "Outbox::is empty", 8),
        (TYPESCRIPT, "Inbox::sends", 0),
        (TYPESCRIPT, "is empty", 0),
    ],
)
def test_the_text_of_a_string_never_ends_a_block(
    source: str, name: str, line: int
) -> None:
    assert line_of(source, name) == line


@pytest.mark.parametrize(
    ("name", "line"),
    [
        ("test_full", 6),
        ("test_full[fr-1]", 6),
        ("test_box", 13),
        ("test_empty", 0),
        ("TestOther::test_empty", 5),
        ("TestInbox::test_empty", 11),
        ("TestOther::test_gone", 0),
        ("TestInbox::test_full", 0),
        ("TestInbox::test_box", 0),
        ("returns", 15),
        ("returns []", 16),
        ("TestGo", 17),
        ("opens", 18),
        ("login", 0),
    ],
)
def test_the_line_of_a_test_is_where_it_is_defined(name: str, line: int) -> None:
    assert line_of(SOURCE, name) == line


@pytest.mark.spawns
def test_a_test_is_found_in_a_file_that_is_not_utf_8(tmp_path: Path) -> None:
    (tmp_path / "test_a.py").write_bytes("# é\ndef test_b(): ...\n".encode("latin-1"))
    author = ["-c", "user.name=t", "-c", "user.email=t@example.org"]
    git.run(["init", "--quiet"], tmp_path)
    git.run(["add", "test_a.py"], tmp_path)
    git.run([*author, "commit", "--quiet", "--no-verify", "-m", "t"], tmp_path)

    link = at_commit(
        GitHubAddresses("https://github.com/o/r"), git.head(tmp_path), tmp_path
    )

    assert link("test_a.py", "test_b").endswith("/test_a.py#L2")


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("tests/a.py::t1,tests/b.py::t2", ["t1", "t2"]),
        ("tests/a.py::t1, tests/b.py::t2", ["t1", "t2"]),
        ("tests/a.py::t[1, 2], tests/b.py::t2", ["t[1, 2]", "t2"]),
        ("`a.ts::shows a, b`, then by hand", ["shows a, b"]),
        ("seen by hand, tests/a.py::t1", ["t1"]),
    ],
)
def test_each_test_is_linked_under_its_whole_name(text: str, names: list[str]) -> None:
    asked = []

    def locate(path: str, name: str) -> str:
        asked.append(name)
        return f"https://github.com/o/r/blob/{'a' * 40}/{path}"

    line = shown(text, locate)

    assert asked == names
    assert all(f"[`{name}`](https://" in line for name in names)
