from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from pacenotes import decisions, inputs
from pacenotes.config import REPO_FILE, TURNED_OFF
from pacenotes.decisions import FOLDER, DecisionError
from pacenotes.host import Host
from pacenotes.numbers import named_issue
from pacenotes.templates import repo_language, repo_root

ADD_ONLY = ("issue", "title", "why", "ruled_out", "replaces")


def _text(given: str | None, option: str) -> str:
    return "" if given is None else inputs.read(given, option)


def _add(args: argparse.Namespace) -> int:
    if args.words != ["add"] or args.all or args.json:
        raise DecisionError("add takes only its options: --issue, --title, --why…")
    if args.issue is None or args.title is None or args.why is None:
        raise DecisionError("add needs --issue, --title and --why")
    cwd = Path.cwd()
    why = decisions.why_off(repo_root(cwd))
    if why:
        see = (
            f": see `decisions` in {REPO_FILE.as_posix()}" if why == TURNED_OFF else ""
        )
        raise DecisionError(f"decisions are {why}, none is added{see}")
    path = decisions.add(
        cwd,
        args.issue,
        args.title,
        _text(args.why, "--why"),
        _text(args.ruled_out, "--ruled-out"),
        args.path or [],
        args.replaces or "",
        repo_language(decisions.top(cwd)),
        date.today(),
    )
    print(f"{path.relative_to(decisions.top(cwd))}: written, not committed")
    return 0


def run(args: argparse.Namespace, host: Host) -> int:
    if args.words[:1] == ["add"]:
        return _add(args)
    given = [o for o in ADD_ONLY if getattr(args, o) is not None]
    if given:
        option = given[0].replace("_", "-")
        raise DecisionError(f"--{option} is add's: pacenotes decisions add …")
    cwd = Path.cwd()
    root = decisions.top(cwd)
    why = decisions.why_off(root)
    if why:
        said = f"no decisions: they are {why}"
        print(said, file=sys.stderr if args.json else sys.stdout)
        if args.json:
            print("[]")
        return 0
    every, wrong = decisions.read(root)
    for line in wrong:
        print(f"pacenotes: {line}", file=sys.stderr)
    shown = every if args.all else decisions.in_force(every)
    paths = [decisions.stored(p, cwd, root, existing=False) for p in args.path or []]
    shown = [
        d
        for d in shown
        if d.says(args.words) and (not paths or any(d.covers(p) for p in paths))
    ]
    if args.json:
        print(json.dumps([d.to_json() for d in shown], indent=2, ensure_ascii=False))
        return 0
    if not every:
        print(f"no decisions: {FOLDER}/ holds none")
        return 0
    for d in shown:
        print(f"{FOLDER / d.name}.md · {d.date} · {named_issue(d.issue)} · {d.title}")
    if not shown:
        print("no decision matches")
    return 0
