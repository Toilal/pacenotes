from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from pacenotes import config, decisions, git
from pacenotes.cli import main

pytestmark = pytest.mark.spawns

TITLE = "An old priority label is recognised by its name and its description"
NAME = "21-an-old-priority-label-is-recognised-by-its-name-and-its"


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "repo"
    (root / "src" / "lib").mkdir(parents=True)
    (root / "src" / "lib" / "a.py").write_text("a\n")
    (root / "docs").mkdir()
    (root / "docs" / "b.md").write_text("b\n")
    git.run(["init", "--quiet"], root)
    git.run(["add", "."], root)
    author = ["-c", "user.name=t", "-c", "user.email=t@example.org"]
    git.run([*author, "commit", "--quiet", "--no-verify", "-m", "a"], root)
    monkeypatch.chdir(root)
    return root


def _file(tmp_path: Path, name: str, text: str) -> str:
    path = tmp_path / name
    path.write_text(text)
    return str(path)


def _add(tmp_path: Path, *more: str, title: str = TITLE, issue: str = "21") -> int:
    why = _file(tmp_path, "why.md", "a repository may have its own P1 label.")
    return main(
        ["decisions", "add", "--issue", issue, "--title", title, "--why", why, *more]
    )


def test_add_writes_the_decision_and_commits_nothing(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _file(tmp_path, "out.md", "the name alone.")

    assert _add(tmp_path, "--ruled-out", out, "--path", "src/lib/a.py") == 0

    path = repo / ".pacenotes" / "decisions" / f"{NAME}.md"
    assert path.read_text() == (
        "---\n"
        "issue: 21\n"
        f"date: {date.today().isoformat()}\n"
        'paths: ["src/lib/a.py"]\n'
        "---\n"
        f"# {TITLE}\n"
        "\n"
        "**Why**: a repository may have its own P1 label.\n"
        "\n"
        "**Ruled out**: the name alone.\n"
    )
    assert "written, not committed" in capsys.readouterr().out
    assert git.run(["status", "--porcelain"], repo) == "?? .pacenotes/\n"
    assert git.run(["rev-list", "--count", "HEAD"], repo).strip() == "1"


def test_its_labels_are_in_the_repository_language(repo: Path, tmp_path: Path) -> None:
    (repo / ".pacenotes").mkdir()
    (repo / ".pacenotes" / "config.yaml").write_text("language: fr\n")
    out = _file(tmp_path, "out.md", "le nom seul.")

    assert _add(tmp_path, "--ruled-out", out) == 0

    text = (repo / ".pacenotes" / "decisions" / f"{NAME}.md").read_text()
    assert "**Pourquoi**: a repository" in text
    assert "**Écarté**: le nom seul." in text


def test_more_than_100_words_are_refused_and_counted(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _file(tmp_path, "out.md", " ".join(["word"] * 94))

    assert _add(tmp_path, "--ruled-out", out) == 1

    assert "102 words under the title, at most 100" in capsys.readouterr().err
    assert not (repo / ".pacenotes").exists()


def test_100_words_are_kept(repo: Path, tmp_path: Path) -> None:
    out = _file(tmp_path, "out.md", " ".join(["word"] * 92))

    assert _add(tmp_path, "--ruled-out", out) == 0


@pytest.mark.parametrize(
    ("path", "said"),
    [("src/nowhere.py", "is not in the checkout"), ("../x", "outside the repository")],
)
def test_a_path_not_in_the_checkout_is_refused(
    repo: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    path: str,
    said: str,
) -> None:
    assert _add(tmp_path, "--path", path) == 1

    assert said in capsys.readouterr().err
    assert not (repo / ".pacenotes").exists()


def test_a_name_taken_is_refused(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _add(tmp_path) == 0
    path = repo / ".pacenotes" / "decisions" / f"{NAME}.md"
    before = path.read_text()

    assert _add(tmp_path, "--path", "docs") == 1

    assert "exists already" in capsys.readouterr().err
    assert path.read_text() == before


def test_a_path_is_stored_from_the_top_wherever_it_runs(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(repo / "src")

    assert _add(tmp_path, "--path", "lib") == 0

    found = decisions.read(repo)[0]
    assert [d.paths for d in found] == [("src/lib",)]


def test_decisions_lists_those_in_force(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _add(tmp_path, "--path", "src/lib")
    capsys.readouterr()

    assert main(["decisions"]) == 0

    day = date.today().isoformat()
    assert capsys.readouterr().out == (
        f".pacenotes/decisions/{NAME}.md · {day} · #21 · {TITLE}\n"
    )


@pytest.mark.parametrize(
    ("given", "shown"),
    [
        (["--path", "src/lib/a.py"], ["21"]),
        (["--path", "src/lib"], ["21"]),
        (["--path", "src"], []),
        (["--path", "src/libs"], []),
        (["--path", "src/lib/new.py"], ["21"]),
        (["--path", "src/lib/a.py", "--path", "docs/b.md"], ["21", "22"]),
        (["--path", "docs/b.md"], ["22"]),
        (["label", "PRIORITY"], ["21"]),
        (["label", "docs"], []),
        (["readme"], ["22"]),
        ([], ["21", "22", "23"]),
    ],
)
def test_words_and_paths_keep_those_that_match(
    repo: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    given: list[str],
    shown: list[str],
) -> None:
    _add(tmp_path, "--path", "src/lib")
    _add(
        tmp_path, "--path", "docs", title="The readme is written for users", issue="22"
    )
    _add(tmp_path, title="Nothing is stored on the machine", issue="23")
    (repo / "src" / "libs").mkdir()
    capsys.readouterr()

    assert main(["decisions", *given, "--json"]) == 0

    assert [str(d["issue"]) for d in json.loads(capsys.readouterr().out)] == shown


def test_a_decision_replaced_is_listed_only_with_all(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _add(tmp_path)
    old = repo / ".pacenotes" / "decisions" / f"{NAME}.md"
    before = old.read_text()
    title = "An old priority label is recognised by its description alone"

    assert _add(tmp_path, "--replaces", f"{NAME}.md", title=title, issue="30") == 0
    capsys.readouterr()

    assert old.read_text() == before
    assert main(["decisions", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert [(d["issue"], d["replaces"]) for d in listed] == [(30, NAME)]
    assert main(["decisions", "--all", "--json"]) == 0
    assert [d["issue"] for d in json.loads(capsys.readouterr().out)] == [21, 30]


@pytest.mark.parametrize("replaced", ["21-nothing-like-it", "replaced-already"])
def test_replaces_names_a_decision_in_force_or_writes_nothing(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], replaced: str
) -> None:
    _add(tmp_path)
    title = "An old priority label is recognised by its description alone"
    if replaced == "replaced-already":
        _add(tmp_path, "--replaces", NAME, title=title, issue="30")
        replaced = NAME
    folder = repo / ".pacenotes" / "decisions"
    before = sorted(folder.iterdir())
    capsys.readouterr()

    assert _add(tmp_path, "--replaces", replaced, title="Another", issue="31") == 1

    assert f"{replaced} is no decision in force" in capsys.readouterr().err
    assert sorted(folder.iterdir()) == before


def test_without_decisions_it_says_so_and_ends_well(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["decisions"]) == 0

    assert capsys.readouterr().out == "no decisions: .pacenotes/decisions/ holds none\n"


def test_a_file_that_cannot_be_read_is_named_and_the_rest_listed(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _add(tmp_path)
    (repo / ".pacenotes" / "decisions" / "9-broken.md").write_text("# no front matter")
    capsys.readouterr()

    assert main(["decisions"]) == 0

    out, err = capsys.readouterr()
    assert f"#21 · {TITLE}" in out
    assert "9-broken.md: no front matter" in err


def test_add_options_are_add_s_alone(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["decisions", "--issue", "3"]) == 1

    assert "--issue is add's" in capsys.readouterr().err


def test_outside_a_repository_it_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)

    assert main(["decisions"]) == 1

    assert "not in a git repository" in capsys.readouterr().err


def test_the_name_is_cut_between_two_words() -> None:
    name = decisions.file_name(1234, "Électricité " + "word " * 30)

    assert name.startswith("1234-electricite-word-")
    assert len(name) <= 64
    assert not name.endswith("-")


def test_they_are_listed_by_date_then_name(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = repo / ".pacenotes" / "decisions"
    folder.mkdir(parents=True)
    for name, day in [
        ("1-a", "2026-03-01"),
        ("2-b", "2026-01-01"),
        ("3-c", "2026-01-01"),
    ]:
        (folder / f"{name}.md").write_text(
            f"---\nissue: {name[0]}\ndate: {day}\n---\n# {name}\n\n**Why**: w.\n"
        )

    assert main(["decisions", "--json"]) == 0

    assert [d["name"] for d in json.loads(capsys.readouterr().out)] == [
        "2-b",
        "3-c",
        "1-a",
    ]


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("Хранить решения в репозитории", "Другое решение"),
        ("決定はリポジトリに置く", "別の決定"),
    ],
)
def test_titles_without_ascii_words_get_names_of_their_own(
    repo: Path, tmp_path: Path, first: str, second: str
) -> None:
    assert _add(tmp_path, title=first) == 0
    assert _add(tmp_path, title=second) == 0

    names = sorted(p.stem for p in (repo / ".pacenotes" / "decisions").iterdir())
    assert len(names) == 2
    assert all(name.startswith("21-") for name in names)


def test_the_same_title_twice_is_still_refused(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _add(tmp_path, title="Другое решение") == 0

    assert _add(tmp_path, title="Другое решение") == 1

    assert "exists already" in capsys.readouterr().err


def test_a_language_with_no_locale_writes_the_labels_in_english(
    repo: Path, tmp_path: Path
) -> None:
    folder = repo / ".github" / "ISSUE_TEMPLATE"
    folder.mkdir(parents=True)
    (folder / "feature.md").write_text(
        "<!-- pacenotes:template feature -->\n<!-- pacenotes:lang eo -->\n"
    )

    assert _add(tmp_path) == 0

    text = (repo / ".pacenotes" / "decisions" / f"{NAME}.md").read_text()
    assert "**Why**: a repository" in text


@pytest.mark.parametrize(
    ("given", "shown"),
    [
        (["--path", "src/lib/a.py"], ["21", "40"]),
        (["--path", "docs/b.md"], ["40"]),
        (["--path", "."], ["40"]),
        ([], ["21", "40"]),
    ],
)
def test_a_decision_on_the_top_covers_every_file(
    repo: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    given: list[str],
    shown: list[str],
) -> None:
    _add(tmp_path, "--path", "src/lib")
    _add(tmp_path, "--path", ".", title="Nothing is stored outside git", issue="40")
    capsys.readouterr()

    assert main(["decisions", *given, "--json"]) == 0

    assert [str(d["issue"]) for d in json.loads(capsys.readouterr().out)] == shown


def test_a_file_renamed_is_changed_under_both_its_names(repo: Path) -> None:
    base = git.head(repo)
    git.run(["mv", "src/lib/a.py", "src/b.py"], repo)
    author = ["-c", "user.name=t", "-c", "user.email=t@example.org"]
    git.run([*author, "commit", "--quiet", "--no-verify", "-m", "mv"], repo)

    changed = git.changed_between(base, git.head(repo), repo)

    assert sorted(changed) == ["src/b.py", "src/lib/a.py"]


def test_the_decisions_module_imports_no_command() -> None:
    import subprocess
    import sys

    code = (
        "import sys, pacenotes.decisions; "
        "print(sorted(m for m in sys.modules if m.startswith('pacenotes.commands.')))"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )

    assert out.stdout.strip() == "[]"


@pytest.mark.parametrize("linked", [".pacenotes", ".pacenotes/decisions"])
def test_decision_refuses_linked_parents(
    repo: Path, tmp_path: Path, linked: str
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    link = repo / linked
    link.parent.mkdir(exist_ok=True)
    link.symlink_to(outside, target_is_directory=True)
    assert _add(tmp_path) == 1
    assert not list(outside.iterdir())


def test_decision_refuses_dangling_link(repo: Path, tmp_path: Path) -> None:
    path = repo / ".pacenotes" / "decisions" / f"{NAME}.md"
    path.parent.mkdir(parents=True)
    target = tmp_path / "outside"
    path.symlink_to(target)
    assert _add(tmp_path) == 1
    assert not target.exists()


def test_decision_reports_a_conflicting_parent(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parent = repo / ".pacenotes" / "decisions"
    parent.parent.mkdir()
    parent.write_text("keep")
    assert _add(tmp_path) == 1
    error = capsys.readouterr().err
    assert str(parent) in error
    assert "reword" not in error
    assert parent.read_text() == "keep"


OFF = "they are turned off by the configuration"


def _turned_off(repo: Path) -> None:
    (repo / ".pacenotes").mkdir(exist_ok=True)
    (repo / ".pacenotes" / "config.yaml").write_text("decisions: false\n")
    config._loaded.clear()


@pytest.mark.parametrize("more", [[], ["--all"], ["label"], ["--path", "src"]])
def test_turned_off_it_lists_none_says_so_and_leaves_the_files(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], more: list[str]
) -> None:
    assert _add(tmp_path) == 0
    folder = repo / ".pacenotes" / "decisions"
    (folder / "9-broken.md").write_text("# no front matter")
    before = {path.name: path.read_text() for path in folder.iterdir()}
    _turned_off(repo)
    capsys.readouterr()

    assert main(["decisions", *more]) == 0

    assert capsys.readouterr() == (f"no decisions: {OFF}\n", "")
    assert {path.name: path.read_text() for path in folder.iterdir()} == before


def test_turned_off_its_json_is_an_empty_list(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _add(tmp_path) == 0
    _turned_off(repo)
    capsys.readouterr()

    assert main(["decisions", "--json"]) == 0

    out, err = capsys.readouterr()
    assert (json.loads(out), err) == ([], f"no decisions: {OFF}\n")


def test_turned_off_add_refuses_and_writes_nothing(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _turned_off(repo)

    assert _add(tmp_path) == 1

    err = capsys.readouterr().err
    assert "decisions are turned off by the configuration, none is added" in err
    assert ".pacenotes/config.yaml" in err
    assert not (repo / ".pacenotes" / "decisions").exists()


def test_a_personal_file_never_turns_them_off(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    personal = Path.home() / ".pacenotes" / "config.yaml"
    personal.parent.mkdir(parents=True)
    personal.write_text("decisions: false\n")

    assert main(["decisions"]) == 1
    assert _add(tmp_path) == 1

    told = "decisions: false is the repository's to choose: set it in its "
    assert capsys.readouterr().err.count(f"{told}.pacenotes/config.yaml") == 2


def test_this_repository_s_decisions_are_about_files_that_exist() -> None:
    root = Path(__file__).resolve().parents[1]
    kept = decisions.in_force(decisions.read(root)[0])

    assert kept
    assert [(d.name, p) for d in kept for p in d.paths if not (root / p).exists()] == []
