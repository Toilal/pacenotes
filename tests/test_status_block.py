from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from pacenotes import status_block
from pacenotes.cli import main
from pacenotes.locales import read
from pacenotes.status_block import has_block, labels
from pacenotes.templates import LAYOUTS

ROOT = Path(__file__).resolve().parents[1]
HOOKS = ROOT / "plugin" / "hooks" / "hooks.json"
BLOCK = "In progress: nothing\nNext: merge #48\nWaiting on you: nothing"
INTERACTIVE: dict[str, str] = {}


@pytest.fixture(autouse=True)
def interactive_session(monkeypatch: pytest.MonkeyPatch) -> None:
    """The hooks run as in a session a person drives, whatever the CI running the
    tests sets."""
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_ENTRYPOINT", raising=False)


def _repository(root: Path, how: str = "config") -> Path:
    (root / ".git").mkdir(parents=True)
    if how == "config":
        (root / ".pacenotes").mkdir()
        (root / ".pacenotes" / "config.yaml").write_text("next:\n  limit: 3\n")
    elif how == "template":
        folder = root / ".github" / "ISSUE_TEMPLATE"
        folder.mkdir(parents=True)
        (folder / "bug.md").write_text("<!-- pacenotes:template bug -->\n\nText.\n")
    elif how.split(",")[0] in status_block.INSTRUCTIONS:
        path = root / how.split(",")[0]
        path.parent.mkdir(exist_ok=True)
        line = "" if "no marker" in how else " <!-- pacenotes:decisions -->"
        path.write_text(f"# Rules\n\nDecisions are in .pacenotes/.{line}\n")
    return root


def _transcript(path: Path, *entries: dict[str, Any]) -> str:
    path.write_text("".join(json.dumps(entry) + "\n" for entry in entries))
    return str(path)


def _prompt(text: str = "fix it") -> dict[str, Any]:
    return {"type": "user", "message": {"role": "user", "content": text}}


def _tool_use() -> dict[str, Any]:
    return {
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {}}]},
    }


def _tool_result() -> dict[str, Any]:
    return {
        "type": "user",
        "message": {"content": [{"type": "tool_result", "content": "ok"}]},
    }


def _text(text: str = "Done.") -> dict[str, Any]:
    return {
        "type": "assistant",
        "message": {"content": [{"type": "text", "text": text}]},
    }


def _stop_event(tmp_path: Path, message: str = "Done.", **more: Any) -> dict[str, Any]:
    root = _repository(tmp_path / "repo")
    transcript = _transcript(
        tmp_path / "t.jsonl", _prompt(), _tool_use(), _tool_result(), _text(message)
    )
    return {
        "cwd": str(root),
        "transcript_path": transcript,
        "last_assistant_message": message,
        "stop_hook_active": False,
        **more,
    }


def _hook(
    event: str, payload: str, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> tuple[int, str]:
    monkeypatch.setattr("sys.stdin", io.StringIO(payload))
    code = main(["hook", event])
    return code, capsys.readouterr().out


@pytest.mark.parametrize("how", ["config", "template", *status_block.INSTRUCTIONS])
def test_the_instruction_is_given_at_session_start_in_a_pacenotes_repository(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any, how: str
) -> None:
    root = _repository(tmp_path / "repo", how)

    code, out = _hook(
        "session-start", json.dumps({"cwd": str(root)}), monkeypatch, capsys
    )

    told = json.loads(out)["hookSpecificOutput"]
    assert (code, told["hookEventName"]) == (0, "SessionStart")
    assert (
        "In progress: <what is still running, or nothing>" in told["additionalContext"]
    )
    for lang, words in labels().items():
        if lang != "en":
            assert f"- {lang}: {' / '.join(words)}" in told["additionalContext"]
    assert "- fr: En cours / Suite / Attendu de toi / rien" in told["additionalContext"]


@pytest.mark.parametrize(
    ("how", "env"),
    [
        ("none", {}),
        ("shown in code", {}),
        ("CLAUDE.md, no marker", {}),
        ("AGENTS.md, no marker", {}),
        ("config", {"CI": "true"}),
        ("config", {"CLAUDE_CODE_ENTRYPOINT": "sdk-py"}),
    ],
)
def test_no_instruction_outside_a_pacenotes_repository_or_an_interactive_session(
    tmp_path: Path, how: str, env: dict[str, str]
) -> None:
    root = _repository(tmp_path / "repo", "none" if how == "shown in code" else how)
    if how == "shown in code":
        folder = root / ".github" / "ISSUE_TEMPLATE"
        folder.mkdir(parents=True)
        (folder / "bug.md").write_text("```\n<!-- pacenotes:template bug -->\n```\n")

    assert status_block.session_start({"cwd": str(root)}, env) == {}


def test_a_folder_in_no_checkout_is_no_pacenotes_repository(tmp_path: Path) -> None:
    (tmp_path / "loose" / ".pacenotes").mkdir(parents=True)
    (tmp_path / "loose" / ".pacenotes" / "config.yaml").write_text("{}\n")

    assert status_block.session_start({"cwd": str(tmp_path / "loose")}, {}) == {}


def test_a_turn_with_tools_ending_without_the_block_is_asked_for_it_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    event = _stop_event(tmp_path)

    code, out = _hook("stop", json.dumps(event), monkeypatch, capsys)

    answer = json.loads(out)
    assert (code, answer["decision"]) == (0, "block")
    assert "Add only this block" in answer["reason"]
    assert "- fr: En cours / Suite / Attendu de toi / rien" in answer["reason"]
    again = {**event, "stop_hook_active": True}
    assert status_block.stop(again, INTERACTIVE) == {}


@pytest.mark.parametrize(
    "ending",
    [
        BLOCK,
        "En cours : rien\nSuite : le merge\nAttendu de toi : rien",
        "**En cours** : rien\n- *Suite*:la review\n> `Attendu de toi` :   ta réponse",
        "IN PROGRESS: tests\nnext : merge\n  Waiting   on you: nothing\n\n",
        "進行中\uff1aなし\n次\uff1aマージ\nあなたへの依頼\uff1aなし",
        "• In progress: x\n• Next: y\n• Waiting on you: z",
    ],
)
def test_a_turn_ending_with_the_block_stops(tmp_path: Path, ending: str) -> None:
    message = f"Report.\n\n{ending}"

    assert has_block(message)
    assert status_block.stop(_stop_event(tmp_path, message), INTERACTIVE) == {}


@pytest.mark.parametrize(
    "ending",
    [
        "En cours : rien\nNext: merge\nAttendu de toi : rien",
        "Next: merge\nIn progress: nothing\nWaiting on you: nothing",
        "In progress:\nNext: merge\nWaiting on you: nothing",
        "In progress: nothing\nNext: merge",
        "In progress: nothing\nNext: merge\nWaiting on you: nothing\nThanks.",
        "In progress nothing\nNext merge\nWaiting on you nothing",
    ],
)
def test_a_block_out_of_shape_is_asked_for_again(tmp_path: Path, ending: str) -> None:
    message = f"Report.\n\n{ending}"

    assert not has_block(message)
    assert status_block.stop(_stop_event(tmp_path, message), INTERACTIVE)["decision"]


def test_a_turn_without_tools_stops(tmp_path: Path) -> None:
    event = _stop_event(tmp_path)
    _transcript(Path(event["transcript_path"]), _tool_use(), _prompt(), _text())

    assert status_block.stop(event, INTERACTIVE) == {}


@pytest.mark.parametrize(
    "injected",
    [
        {**_prompt("skill text"), "isMeta": True},
        {**_prompt("subagent prompt"), "isSidechain": True},
        {**_prompt("This session is being continued"), "isCompactSummary": True},
        _tool_result(),
    ],
)
def test_what_opens_no_turn_leaves_its_tool_calls_counted(
    tmp_path: Path, injected: dict[str, Any]
) -> None:
    event = _stop_event(tmp_path)
    _transcript(
        Path(event["transcript_path"]), _prompt(), _tool_use(), injected, _text()
    )

    assert status_block.stop(event, INTERACTIVE)["decision"] == "block"


def test_a_subagents_tool_calls_are_not_the_turns(tmp_path: Path) -> None:
    event = _stop_event(tmp_path)
    subagent = {**_tool_use(), "isSidechain": True}
    _transcript(Path(event["transcript_path"]), _prompt(), subagent, _text())

    assert status_block.stop(event, INTERACTIVE) == {}


@pytest.mark.parametrize(
    "change",
    [
        {"stop_hook_active": True},
        {"cwd": "outside"},
        {"env": {"CI": "1"}},
        {"env": {"CLAUDE_CODE_ENTRYPOINT": "sdk-ts"}},
        {"last_assistant_message": "  "},
    ],
)
def test_the_stop_goes_through_when_not_asked(
    tmp_path: Path, change: dict[str, Any]
) -> None:
    event = _stop_event(tmp_path)
    env = change.pop("env", INTERACTIVE)
    if change.get("cwd") == "outside":
        (tmp_path / "outside").mkdir()
        change["cwd"] = str(tmp_path / "outside")

    assert status_block.stop({**event, **change}, env) == {}


@pytest.mark.parametrize("where", ["repository", "personal"])
def test_the_configuration_turns_both_hooks_off(tmp_path: Path, where: str) -> None:
    event = _stop_event(tmp_path)
    if where == "repository":
        Path(event["cwd"], ".pacenotes", "config.yaml").write_text(
            "status_block: false\n"
        )
    else:
        home = Path(os.environ["HOME"], ".pacenotes")
        home.mkdir(parents=True)
        (home / "config.yaml").write_text("status_block: false\n")

    assert status_block.stop(event, INTERACTIVE) == {}
    assert status_block.session_start(event, INTERACTIVE) == {}


@pytest.mark.parametrize("event", ["session-start", "stop"])
@pytest.mark.parametrize(
    "payload", ["", "not json", "[]", '{"cwd": 3, "transcript_path": "/nowhere"}']
)
def test_an_input_that_cannot_be_read_prints_nothing(
    event: str, payload: str, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    assert _hook(event, payload, monkeypatch, capsys) == (0, "")


@pytest.mark.parametrize("problem", ["missing", "unreadable", "invalid config"])
def test_a_transcript_or_configuration_that_cannot_be_read_prints_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: Any,
    problem: str,
) -> None:
    event = _stop_event(tmp_path)
    if problem == "missing":
        event["transcript_path"] = str(tmp_path / "gone.jsonl")
    elif problem == "unreadable":
        Path(event["transcript_path"]).unlink()
        Path(event["transcript_path"]).mkdir()
    else:
        Path(event["cwd"], ".pacenotes", "config.yaml").write_text("status_block: 3\n")

    assert _hook("stop", json.dumps(event), monkeypatch, capsys) == (0, "")


def test_the_transcript_is_read_from_its_tail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(status_block, "TAIL_BYTES", 400)
    event = _stop_event(tmp_path)
    filler = [_text("x" * 100) for _ in range(20)]
    _transcript(
        Path(event["transcript_path"]), _prompt(), *filler, _tool_use(), _text()
    )

    assert status_block.stop(event, INTERACTIVE)["decision"] == "block"


def _hook_commands() -> list[str]:
    hooks = json.loads(HOOKS.read_text())["hooks"]
    return [
        hook["command"]
        for event in ("SessionStart", "Stop")
        for group in hooks[event]
        for hook in group["hooks"]
    ]


def test_the_hooks_run_the_plugins_script() -> None:
    assert _hook_commands() == [
        "command -v uv >/dev/null 2>&1 || exit 0; uv run -q --script "
        f'"${{CLAUDE_PLUGIN_ROOT}}/scripts/pacenotes" hook {event} || exit 0'
        for event in ("session-start", "stop")
    ]


@pytest.mark.spawns
@pytest.mark.parametrize("command", _hook_commands())
def test_without_uv_the_hooks_print_nothing(tmp_path: Path, command: str) -> None:
    root = _repository(tmp_path / "repo")
    done = subprocess.run(
        ["/bin/sh", "-c", command],
        input=json.dumps({"cwd": str(root)}),
        capture_output=True,
        text=True,
        env={
            "PATH": str(tmp_path / "empty"),
            "CLAUDE_PLUGIN_ROOT": str(ROOT / "plugin"),
        },
        check=False,
    )

    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


@pytest.mark.spawns
@pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv")
def test_the_session_start_hook_runs_through_uv(tmp_path: Path) -> None:
    root = _repository(tmp_path / "repo")
    env = {**os.environ, "CLAUDE_PLUGIN_ROOT": str(ROOT / "plugin")}
    env.pop("CI", None)
    env.pop("CLAUDE_CODE_ENTRYPOINT", None)
    done = subprocess.run(
        ["/bin/sh", "-c", _hook_commands()[0]],
        input=json.dumps({"cwd": str(root)}),
        capture_output=True,
        text=True,
        env=env,
        check=True,
        cwd=root,
    )

    assert (
        "status block"
        in json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"]
    )


@pytest.mark.spawns
@pytest.mark.parametrize("command", _hook_commands())
def test_a_failing_uv_never_blocks_the_stop(tmp_path: Path, command: str) -> None:
    folder = tmp_path / "bin"
    folder.mkdir()
    uv = folder / "uv"
    uv.write_text("#!/bin/sh\necho 'error: No interpreter found' >&2\nexit 2\n")
    uv.chmod(0o755)
    done = subprocess.run(
        ["/bin/sh", "-c", command],
        input="{}",
        capture_output=True,
        text=True,
        env={"PATH": str(folder), "CLAUDE_PLUGIN_ROOT": str(ROOT / "plugin")},
        check=False,
    )

    assert (done.returncode, done.stdout) == (0, "")


@pytest.mark.parametrize("event", ["session-start", "stop"])
def test_the_hooks_answer_whatever_the_encoding_of_stdout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, event: str
) -> None:
    payload = _stop_event(tmp_path)
    raw = io.BytesIO()
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))
    monkeypatch.setattr("sys.stdout", io.TextIOWrapper(raw, encoding="cp1252"))

    assert main(["hook", event]) == 0
    sys.stdout.flush()
    answer = json.loads(raw.getvalue().decode("cp1252"))
    assert "進行中" in json.dumps(answer, ensure_ascii=False)


def test_the_stop_hook_reads_its_event_as_utf8_whatever_the_locale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    payload = json.dumps(_stop_event(tmp_path, "Ý fini."), ensure_ascii=False)
    stdin = io.TextIOWrapper(io.BytesIO(payload.encode()), encoding="cp1252")
    monkeypatch.setattr("sys.stdin", stdin)

    assert main(["hook", "stop"]) == 0
    assert json.loads(capsys.readouterr().out)["decision"] == "block"


@pytest.mark.parametrize("asked", [True, False])
def test_a_checkout_at_home_may_set_the_repositorys_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, asked: bool
) -> None:
    event = _stop_event(tmp_path)
    monkeypatch.setenv("HOME", event["cwd"])
    Path(event["cwd"], ".pacenotes", "config.yaml").write_text(
        f"acceptance: false\nstatus_block: {str(asked).lower()}\n"
    )

    assert bool(status_block.stop(event, INTERACTIVE)) is asked
    assert bool(status_block.session_start(event, INTERACTIVE)) is asked


def test_a_personal_false_wins_over_the_repositorys_true(tmp_path: Path) -> None:
    event = _stop_event(tmp_path)
    Path(event["cwd"], ".pacenotes", "config.yaml").write_text("status_block: true\n")
    home = Path(os.environ["HOME"], ".pacenotes")
    home.mkdir(parents=True)
    (home / "config.yaml").write_text("status_block: false\n")

    assert status_block.stop(event, INTERACTIVE) == {}
    assert status_block.session_start(event, INTERACTIVE) == {}


@pytest.mark.parametrize(
    "ending",
    [
        f"{BLOCK}\n\nShall I push commit 51bb5d2c to `origin/main`?",
        f"{BLOCK}\n\nThe three commits are ready.\nShall I push them?",
        f"{BLOCK}\n\n`main` を push しますか\uff1f",
        (
            "In progress: nothing\nNext: push\nWaiting on you: three decisions\n"
            "- push `main` once CI is green?\n- drop the suggestion?\n- keep it?"
        ),
        (
            "En cours : rien\nSuite : committer\nAttendu de toi :\n"
            "- valider le bouton ;\n- trancher la suggestion ;\n- pousser `main`."
        ),
        (
            "In progress: nothing\nNext: push\nWaiting on you: two answers\n"
            "1. push?\n2. refine #342?\n\nShall I go on?"
        ),
        "In progress: nothing\nNext: push\nWaiting on you: answers\n* one\n• two",
        f"{BLOCK}\n\n**Shall I push?**",
        (
            "In progress: nothing\nNext: push\nWaiting on you: two things\n"
            "- push `main`\n  once CI is green\n- refine #342"
        ),
        "1. In progress: nothing\n2. Next: merge\n3. Waiting on you: nothing",
    ],
    ids=[
        "question",
        "question-paragraph",
        "fullwidth-question",
        "list",
        "list-under-empty-label",
        "numbered-list-then-question",
        "other-bullets",
        "emphasised-question",
        "wrapped-list-item",
        "numbered-block",
    ],
)
def test_a_list_under_the_last_label_or_a_closing_question_keeps_the_block(
    tmp_path: Path, ending: str
) -> None:
    message = f"Report.\n\n{ending}"

    assert has_block(message)
    assert status_block.stop(_stop_event(tmp_path, message), INTERACTIVE) == {}


@pytest.mark.parametrize(
    "ending",
    [
        f"{BLOCK}\n\nThanks for your patience.",
        f"{BLOCK}\nShall I push?",
        f"{BLOCK}\n\nShall I push?\n\nOr wait?",
        f"{BLOCK}\n\nShall I push?\n\nThat is all.",
        "In progress: nothing\n- a test\nNext: merge\nWaiting on you: nothing",
        "In progress: nothing\nNext: merge\nWaiting on you:",
        "In progress: nothing\nNext: merge\nWaiting on you:\n\nShall I push?",
        "Shall I push?\n\nIn progress: nothing\nNext: merge",
        f"{BLOCK}\n\n- Note: I also deleted the old branch.",
        f"{BLOCK}\n  an indented remark",
    ],
    ids=[
        "remark",
        "question-without-blank-line",
        "two-questions",
        "question-then-remark",
        "list-under-first-label",
        "empty-last-label",
        "empty-last-label-then-question",
        "question-before-half-a-block",
        "list-after-a-blank-line",
        "indented-remark",
    ],
)
def test_anything_else_after_the_block_is_asked_for_again(
    tmp_path: Path, ending: str
) -> None:
    message = f"Report.\n\n{ending}"

    assert not has_block(message)
    assert status_block.stop(_stop_event(tmp_path, message), INTERACTIVE)["decision"]


def _said(text: str) -> str:
    return " ".join(text.split())


@pytest.mark.parametrize("told", [status_block.instruction, status_block.reason])
def test_the_hooks_say_where_a_list_and_a_closing_question_go(told: Any) -> None:
    text = _said(told())

    assert (
        "Several things expected from the user go under its last label, one list "
        "item each." in text
    )
    assert (
        "A closing question, such as one asking to approve an action, may follow the "
        "block, in a paragraph of its own; nothing else does." in text
    )


def test_the_instruction_says_a_message_that_waits_hands_control_back() -> None:
    assert (
        "A message that only waits on work running in the background hands control "
        "back too: it ends with the block." in _said(status_block.instruction())
    )


def test_the_docs_say_where_a_list_and_a_closing_question_go() -> None:
    cli = _said((ROOT / "docs" / "cli.md").read_text())

    assert "Several things expected from you are listed under its last label" in cli
    assert "a closing question may follow it, in a paragraph of its own" in cli


SLOW = ("ruamel", "subprocess", "dataclasses", "pacenotes.config", "pacenotes.host")


@pytest.mark.spawns
@pytest.mark.parametrize(
    "case", ["block given", "no tool called", "another repository", "session start"]
)
def test_the_hooks_import_nothing_slow_before_the_answer_depends_on_it(
    tmp_path: Path, case: str
) -> None:
    message = f"Report.\n\n{BLOCK}" if case == "block given" else "Done."
    event = _stop_event(tmp_path, message)
    if case == "no tool called":
        _transcript(Path(event["transcript_path"]), _prompt(), _text())
    elif case in ("another repository", "session start"):
        event["cwd"] = str(_repository(tmp_path / "other", "CLAUDE.md, no marker"))
    name = "session-start" if case == "session start" else "stop"
    code = (
        "import sys; from pacenotes.cli import main; "
        f"code = main(['hook', '{name}']); "
        f"print(code, [m for m in {SLOW} if m in sys.modules])"
    )
    env = {k: v for k, v in os.environ.items() if k != "CI"}

    done = subprocess.run(
        [sys.executable, "-c", code],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )

    assert done.stdout.strip() == "0 []"


def test_every_hosts_issue_templates_are_looked_at() -> None:
    looked_at = (*status_block.ISSUE_TEMPLATES, ".pacenotes/templates")

    assert {layout.issues.as_posix() for layout in LAYOUTS} == set(looked_at)


@pytest.mark.parametrize("block", [1, 7, 64, 100_000])
@pytest.mark.parametrize("tail", [50, 100_000])
@pytest.mark.parametrize("ending", ["", "\n"])
def test_the_lines_are_read_from_the_last_whatever_the_blocks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, block: int, tail: int, ending: str
) -> None:
    monkeypatch.setattr(status_block, "BLOCK_BYTES", block)
    monkeypatch.setattr(status_block, "TAIL_BYTES", tail)
    path = tmp_path / "lines"
    path.write_text("\n".join(f"line {n} é" for n in range(40)) + ending)

    lines = list(status_block._reversed_lines(path))

    assert lines == path.read_bytes()[-tail:].split(b"\n")[::-1]


@pytest.mark.parametrize("args", [["hook"], ["hook", "end"], ["hook", "stop", "now"]])
def test_a_hook_called_wrongly_is_refused_with_its_usage(
    args: list[str], capsys: Any
) -> None:
    with pytest.raises(SystemExit) as refused:
        main(args)

    assert refused.value.code == 2
    assert "usage: pacenotes" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("ending", "block"),
    [
        ("Done.", False),
        (BLOCK, True),
        ("\n".join(f"- item {n}" for n in range(50)), False),
        (f"{BLOCK}\n" + "\n".join(f"- item {n}" for n in range(50)), True),
        ("\n".join(f"- item {n}" for n in range(50)) + "\n\nShall I go on?", False),
    ],
)
def test_the_locale_files_are_read_once_whatever_ends_the_message(
    monkeypatch: pytest.MonkeyPatch, ending: str, block: bool
) -> None:
    labels.cache_clear()
    files: list[str] = []

    def counted(lang: str) -> dict[str, Any]:
        files.append(lang)
        return read(lang)

    monkeypatch.setattr(status_block, "read", counted)

    assert has_block(f"Report.\n\n{ending}") is block
    assert len(files) == len(set(files))


@pytest.mark.parametrize(
    ("how", "opened"), [("config", True), ("none", False), ("no checkout", False)]
)
def test_the_transcript_is_opened_only_where_pacenotes_may_be_set_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, how: str, opened: bool
) -> None:
    event = _stop_event(tmp_path)
    if how == "none":
        event["cwd"] = str(_repository(tmp_path / "other", "none"))
    elif how == "no checkout":
        event["cwd"] = str(tmp_path)
    read_: list[Path] = []
    monkeypatch.setattr(
        status_block, "turn_used_tools", lambda path: bool(read_.append(path)) or True
    )

    assert bool(status_block.stop(event, INTERACTIVE)) is opened
    assert bool(read_) is opened
