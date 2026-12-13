"""pacenotes reads and writes UTF-8, whatever the locale's encoding: the programs it
runs as its own standard streams."""

from __future__ import annotations

import ast
import io
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from pacenotes import gh, glab, hosts
from pacenotes.cli import main

PACKAGE = Path(__file__).parent.parent / "plugin" / "src" / "pacenotes"
NON_ASCII = "Résumé ✅ 🧪 — naïve"
LOCALE_ENCODING = "cp1252"
SSH_HOST = hosts.ssh_host


def _on_a_windows_locale(
    stdout: str,
) -> Callable[..., subprocess.CompletedProcess[Any]]:
    """`subprocess.run` as it reads a program writing `stdout` in UTF-8 where the
    locale's encoding is cp1252, Windows' default."""

    def run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[Any]:
        written = stdout.encode("utf-8")
        if not (kwargs.get("text") or kwargs.get("encoding") or kwargs.get("errors")):
            return subprocess.CompletedProcess(argv, 0, written, b"")
        encoding = kwargs.get("encoding") or LOCALE_ENCODING
        errors = kwargs.get("errors") or "strict"
        return subprocess.CompletedProcess(
            argv, 0, written.decode(encoding, errors), ""
        )

    return run


@pytest.mark.parametrize(
    "read",
    [
        lambda: gh.run(["issue", "view", "1"]),
        lambda: glab.run(["projects/1/issues/1"], "gitlab.com"),
    ],
    ids=["gh", "glab"],
)
def test_a_host_clis_non_ascii_output_is_read_as_utf8(
    monkeypatch: pytest.MonkeyPatch, read: Callable[[], str]
) -> None:
    monkeypatch.setattr(subprocess, "run", _on_a_windows_locale(NON_ASCII))

    assert read() == NON_ASCII


def test_an_ssh_config_naming_a_non_ascii_host_is_read_as_utf8(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(subprocess, "run", _on_a_windows_locale("hostname hôte.fr\n"))

    assert SSH_HOST("alias") == "hôte.fr"


def _a_windows_stream(monkeypatch: pytest.MonkeyPatch, name: str) -> io.BytesIO:
    """The bytes written to `sys.<name>`, a stream in cp1252 as a pipe is on Windows."""
    raw = io.BytesIO()
    monkeypatch.setattr(sys, name, io.TextIOWrapper(raw, encoding=LOCALE_ENCODING))
    return raw


def test_what_pacenotes_prints_is_written_in_utf8(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = _a_windows_stream(monkeypatch, "stdout")

    assert main(["template", "pr"]) == 0
    sys.stdout.flush()

    assert "### 🗣️ In short" in raw.getvalue().decode("utf-8")


def test_what_pacenotes_says_on_stderr_is_written_in_utf8(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = _a_windows_stream(monkeypatch, "stderr")

    assert main(["config", "clé"]) == 1
    sys.stderr.flush()

    assert raw.getvalue() == "pacenotes: no key clé\n".encode()


def _keyword(call: ast.Call, name: str) -> ast.expr | None:
    return next((k.value for k in call.keywords if k.arg == name), None)


def _is_constant(node: ast.expr | None, value: object) -> bool:
    return isinstance(node, ast.Constant) and node.value == value


SPAWNS = ("run", "Popen", "check_output")


def _spawned_names(tree: ast.Module) -> tuple[set[str], set[str]]:
    """The names `subprocess` goes by, and those of its `SPAWNS` imported alone."""
    modules = {"subprocess"}
    functions = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules |= {
                a.asname or a.name for a in node.names if a.name == "subprocess"
            }
        elif isinstance(node, ast.ImportFrom) and node.module == "subprocess":
            functions |= {a.asname or a.name for a in node.names if a.name in SPAWNS}
    return modules, functions


def _text_read_in_another_encoding(source: str) -> list[int]:
    """The lines of a `subprocess.run` or `Popen` that reads text other than as
    UTF-8."""
    tree = ast.parse(source)
    modules, functions = _spawned_names(tree)
    lines = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        spawns = (isinstance(func, ast.Name) and func.id in functions) or (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and func.value.id in modules
            and func.attr in SPAWNS
        )
        if not spawns:
            continue
        reads_text = any(
            _keyword(node, flag) is not None
            and not _is_constant(_keyword(node, flag), False)
            for flag in ("text", "universal_newlines", "encoding", "errors")
        )
        if reads_text and not _is_constant(_keyword(node, "encoding"), "utf-8"):
            lines.append(node.lineno)
    return lines


@pytest.mark.parametrize(
    "call",
    [
        "subprocess.run(['gh'], capture_output=True, text=True)",
        "subprocess.Popen(['gh'], universal_newlines=True)",
        "subprocess.run(['gh'], text=True, encoding='cp1252')",
        "subprocess.check_output(['gh'], errors='replace')",
    ],
)
def test_a_program_read_in_the_locales_encoding_is_found(call: str) -> None:
    assert _text_read_in_another_encoding(f"import subprocess\n{call}\n") == [2]


@pytest.mark.parametrize(
    "source",
    [
        "import subprocess as sp\nsp.run(['gh'], text=True)\n",
        "from subprocess import run\nrun(['gh'], text=True)\n",
        "from subprocess import Popen as P\nP(['gh'], text=True)\n",
    ],
)
def test_a_program_read_through_another_import_is_found(source: str) -> None:
    assert _text_read_in_another_encoding(source) == [2]


@pytest.mark.parametrize(
    "call",
    [
        "subprocess.run(['gh'], capture_output=True, encoding='utf-8')",
        "subprocess.run(['gh'], text=True, encoding='utf-8', errors='replace')",
        "subprocess.run(['gh'], capture_output=True)",
        "subprocess.Popen(['gh'], text=False)",
    ],
)
def test_a_program_read_as_utf8_or_as_bytes_is_not(call: str) -> None:
    assert _text_read_in_another_encoding(f"import subprocess\n{call}\n") == []


def test_every_program_the_package_reads_as_text_is_read_as_utf8() -> None:
    found = {
        f"{path.relative_to(PACKAGE)}:{line}"
        for path in sorted(PACKAGE.rglob("*.py"))
        for line in _text_read_in_another_encoding(path.read_text(encoding="utf-8"))
    }

    assert not found, f"pass encoding='utf-8' to the program run at {sorted(found)}"
