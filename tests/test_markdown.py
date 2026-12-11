"""Code and comments where GitHub reads them. The expected values are those of its own
parser, `cmark-gfm`."""

from __future__ import annotations

import time

import pytest

from pacenotes import markdown


def _code(text: str) -> list[str]:
    return [text[s.start : s.end] for s in markdown.spans(text) if s.code]


def _comments(text: str) -> list[str]:
    return [text[s.start : s.end] for s in markdown.spans(text) if not s.code]


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("- ```sh\n  ls\n  ```\nText.", ["```sh\n  ls\n  ```"]),
        ("* ~~~\n  ls\n  ~~~\nText.", ["~~~\n  ls\n  ~~~"]),
        ("1. ```sh\n   ls\n   ```\nText.", ["```sh\n   ls\n   ```"]),
        ("2) ```\n   ls\n   ```\nText.", ["```\n   ls\n   ```"]),
        ("- - ```\n    ls\n    ```\nText.", ["```\n    ls\n    ```"]),
        ("-\t```\n\tls\n\t```\nText.", ["```\n\tls\n\t```"]),
        ("> ```\n> ls\n> ```\nText.", ["```\n> ls\n> ```"]),
        ("> - ```\n>   ls\n>   ```\nText.", ["```\n>   ls\n>   ```"]),
        ("- Run:\n\n  ```\n  ls\n  ```\n- Text.", ["```\n  ls\n  ```"]),
        ("- Run:\n  ```\n  a\n\n  b\n  ```", ["```\n  a\n\n  b\n  ```"]),
    ],
)
def test_a_code_block_may_open_in_a_list_or_a_quote(text: str, code: list[str]) -> None:
    assert _code(text) == code
    assert not markdown.left_open(text)


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("- ```sh\n  ls\nText.", ["```sh\n  ls"]),
        ("> ```\n> ls\nText.\n```\nls\n```", ["```\n> ls", "```\nls\n```"]),
        ("- ```\n  ls", ["```\n  ls"]),
        ("-\n\n  ```\n  ls\n  ```", ["```\n  ls\n  ```"]),
        ("-\n\n    ls", ["ls"]),
        ("-   ```\n  ls", ["```"]),
    ],
)
def test_a_code_block_ends_with_what_holds_it(text: str, code: list[str]) -> None:
    assert _code(text) == code
    assert not markdown.left_open(text)


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("Text.\n\n    ```\n\nText.", ["```"]),
        ("Text.\n    ```\nText.", []),
        ("```\nls\n    ```\n```", ["```\nls\n    ```\n```"]),
        ("Text.\n2. ```\nText.", []),
        ("- Text.\n2. ```\n   ls\n   ```", ["```\n   ls\n   ```"]),
        ("- Text.\nstill.\n  ```\n  ls\nText.", ["```\n  ls"]),
        ("Title\n===\n    ls", ["ls"]),
        ("* * *\n    ls", ["ls"]),
        ("``` a`b\nls", []),
        ("\x0c```\nls", []),
    ],
)
def test_a_fence_is_one_where_github_takes_it_for_one(
    text: str, code: list[str]
) -> None:
    assert _code(text) == code
    assert not markdown.left_open(text)


@pytest.mark.parametrize(
    ("text", "comments"),
    [
        ("<!-- a\n\nb --> c", ["<!-- a\n\nb -->"]),
        ("- <!-- a\n  b -->\nText.", ["<!-- a\n  b -->"]),
        ("A <!-- b --> and <!-- c -->.", ["<!-- b -->", "<!-- c -->"]),
        ("```\n<!-- a -->\n```", []),
        ("<!--> a\n<!-- b -->", ["<!-->", "<!-- b -->"]),
        ("<!---> a\n<!-- b -->", ["<!--->", "<!-- b -->"]),
        ("<!----> a", ["<!---->"]),
        ("x <!--> y <!---> z", ["<!-->", "<!--->"]),
        ("x <!-- a ---> y", []),
        ("x <!-- a ---> b --> y", ["<!-- a --->"]),
        ("x <!-- a ---> y <!--> z", ["<!-- a --->", "<!-->"]),
        ("x <!-- a\ny <!---> z\n\nw <!--> v", ["<!-->"]),
    ],
)
def test_the_comments(text: str, comments: list[str]) -> None:
    assert _comments(text) == comments
    assert not markdown.left_open(text)


@pytest.mark.parametrize(
    "opened", ["```", "~~~ sh", "<!-- a", "- a\n\n```", "````\n```", "```\na\n```\n~~~"]
)
def test_what_nothing_closes_hides_nothing(opened: str) -> None:
    text = f"{opened}\n\n<!-- note -->"

    assert markdown.left_open(text.replace("<!-- note -->", "Text."))
    assert "<!-- note -->" in _comments(text) or opened.startswith("<!--")


def test_many_blocks_never_closed_are_read_at_once() -> None:
    start = time.perf_counter()

    assert markdown.spans("```a\n" * 20000) == []
    assert time.perf_counter() - start < 10
