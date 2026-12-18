from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from pacenotes import sections
from pacenotes.cli import TEMPLATE_KINDS, main
from pacenotes.schema import LABELS
from pacenotes.templates import (
    EMOJIS,
    GITHUB_LAYOUT,
    GITLAB_LAYOUT,
    KINDS,
    LOCALES,
    body_for,
    language_name,
    language_of,
    languages,
    locale_for,
    render,
    said,
    split_meta,
)
from tests.conftest import FakeGh, FakeGit, gitignore_as_committed, issue

LANGUAGES = languages()


def _shape(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _shape(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_shape(item) for item in value]
    return str


def _strings(value: Any) -> list[str]:
    if isinstance(value, dict):
        return [s for item in value.values() for s in _strings(item)]
    if isinstance(value, list):
        return [s for item in value for s in _strings(item)]
    return [value]


def _load(lang: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(
        (LOCALES / f"{lang}.json").read_text(encoding="utf-8")
    )
    return loaded


def test_english_and_french_are_among_the_languages() -> None:
    assert {"en", "fr"} <= set(LANGUAGES)


@pytest.mark.parametrize("lang", LANGUAGES)
def test_a_locale_has_every_word_english_has(lang: str) -> None:
    assert _shape(_load(lang)) == _shape(_load("en"))


@pytest.mark.parametrize("lang", LANGUAGES)
def test_no_word_breaks_the_comment_it_goes_in(lang: str) -> None:
    for text in _strings(_load(lang)):
        assert text.strip(), lang
        assert "-->" not in text
        assert "<!--" not in text


def test_the_cli_and_the_templates_know_the_same_kinds() -> None:
    assert set(TEMPLATE_KINDS) == set(KINDS)


def test_every_section_has_an_emoji_and_english_words() -> None:
    words = _load("en")["sections"]
    for kind in KINDS.values():
        for section in kind.sections:
            assert section in EMOJIS
            assert section in words


@pytest.mark.parametrize("lang", LANGUAGES)
@pytest.mark.parametrize("kind", sorted(KINDS))
def test_a_template_anchors_its_sections_and_reads_back_empty(
    kind: str, lang: str
) -> None:
    meta, body = split_meta(render(kind, lang))

    assert meta["labels"] == list(KINDS[kind].labels)
    assert meta["name"] == _load(lang)["kinds"][kind]["name"]
    assert body.startswith(
        f"<!-- pacenotes:template {kind} -->\n<!-- pacenotes:lang {lang} -->\n\n"
    )
    _, found = sections.parse(body)
    assert [section.id for section in found] == list(KINDS[kind].sections)
    for section in found:
        assert section.heading.startswith(f"### {EMOJIS[section.id]} ")
        if section.id == "readiness":
            assert section.checked == (0, len(KINDS[kind].readiness))
        elif section.id != "technical":
            assert section.empty, section.id


def test_the_french_feature_template_reads_as_pysae_writes_it() -> None:
    text = render("feature", "fr")

    assert "### 🗣️ En bref" in text
    assert "### ✅ Critères d'acceptation" in text
    assert (
        "- [ ] <!-- pacenotes:check questions --> Aucune **question ouverte**" in text
    )


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / ".git").mkdir()
    gitignore_as_committed(monkeypatch)
    (tmp_path / "src").mkdir()
    monkeypatch.chdir(tmp_path / "src")
    return tmp_path


@pytest.fixture
def labelled(fake_gh: FakeGh) -> FakeGh:
    """A repository with pacenotes' labels and no open issue."""
    ours = [
        {"name": x.name, "color": x.color, "description": x.description} for x in LABELS
    ]
    fake_gh.on("label", "list", returns=ours)
    fake_gh.on("issue", "list", returns=[])
    return fake_gh


def test_setup_writes_no_template_without_apply(
    repo: Path, labelled: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["setup"]) == 0

    assert not (repo / ".github").exists()
    out = capsys.readouterr().out
    assert "Templates, in English (en)\n" in out
    assert "+ .github/ISSUE_TEMPLATE/feature.md" in out
    assert "--apply" in out


def test_setup_writes_the_templates_in_the_language_asked(
    repo: Path, labelled: FakeGh
) -> None:
    assert main(["setup", "--apply", "--no-commit", "--lang", "fr"]) == 0

    folder = repo / ".github" / "ISSUE_TEMPLATE"
    assert sorted(p.name for p in folder.iterdir()) == [
        "bug.md",
        "feature.md",
        "tech.md",
    ]
    assert (folder / "bug.md").read_text(encoding="utf-8") == render("bug", "fr")


def test_setup_keeps_a_customized_template_unless_forced(
    repo: Path,
    labelled: FakeGh,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    fake_git: FakeGit,
) -> None:
    fake_git.on("status")
    folder = repo / ".github" / "ISSUE_TEMPLATE"
    folder.mkdir(parents=True)
    (folder / "bug.md").write_text("custom\n", encoding="utf-8")
    (folder / "question.md").write_text("ask\n", encoding="utf-8")

    assert main(["setup", "--apply", "--no-commit"]) == 0
    assert (folder / "bug.md").read_text(encoding="utf-8") == "custom\n"
    out = capsys.readouterr().out
    assert "~ .github/ISSUE_TEMPLATE/bug.md" in out
    assert "Other templates kept: question.md" in out

    committed: list[str] = []
    monkeypatch.setattr(
        "pacenotes.git.commit",
        lambda root, paths, message: committed.append(message) or True,
    )
    assert main(["setup", "--apply", "--force"]) == 0
    assert (folder / "bug.md").read_text(encoding="utf-8") == render("bug")
    assert committed == ["chore: update pacenotes' templates"]


def test_template_gives_pacenotes_one_in_english_by_default(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["template", "feature"]) == 0

    captured = capsys.readouterr()
    assert captured.out == split_meta(render("feature"))[1]
    assert (
        captured.err == "template: pacenotes (en)\nlanguage: English (en)\n"
        "labels: type:feature,status:refine\n"
    )


def test_template_prefers_the_repository_own_whatever_its_file_name(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = repo / ".github" / "ISSUE_TEMPLATE"
    folder.mkdir(parents=True)
    own = render("bug", "fr").replace("### 🧩 Contexte", "### 🧩 Où ça casse")
    (folder / "1-anomalie.md").write_text(own, encoding="utf-8")
    assert main(["template", "bug", "--lang", "en"]) == 0

    out, err = capsys.readouterr()
    assert "### 🧩 Où ça casse" in out
    assert err == (
        "template: .github/ISSUE_TEMPLATE/1-anomalie.md\n"
        "language: Français (fr)\n"
        "labels: type:bug,status:refine\n"
    )


def test_template_outside_a_repository_gives_pacenotes_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("pacenotes.templates.repo_root", lambda start: None)

    assert main(["template", "tech", "--lang", "fr"]) == 0
    assert (
        capsys.readouterr().err == "template: pacenotes (fr)\nlanguage: Français (fr)\n"
        "labels: type:tech,status:refine\n"
    )


def test_setup_outside_a_repository_says_so(
    labelled: FakeGh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("pacenotes.commands.setup.repo_root", lambda start: None)

    assert main(["setup", "--apply"]) == 1
    assert "not in a git repository" in capsys.readouterr().err
    assert labelled.calls == []


@pytest.mark.parametrize(
    "url",
    [
        "git@github.com:O/b.git",
        "https://github.com/o/b",
        "https://github.com/o/b.git/",
        "ssh://git@github.com/o/b.git",
        "git@github-perso:o/b.git",
    ],
)
def test_setup_takes_a_repository_the_checkout_has_as_a_remote(
    repo: Path, labelled: FakeGh, fake_git: FakeGit, url: str
) -> None:
    fake_git.on("remote", returns="origin\nupstream\n")
    fake_git.on("remote", "get-url", "origin", returns="https://github.com/me/b.git\n")
    fake_git.on("remote", "get-url", "upstream", returns=f"{url}\n")

    assert main(["setup", "--apply", "--no-commit", "--repo", "o/b"]) == 0
    assert (repo / ".github" / "ISSUE_TEMPLATE" / "bug.md").exists()


NESTED = "git@gitlab.com:company/mygroup/project.git"


@pytest.mark.parametrize(
    ("remote", "given"),
    [
        ("git@github.com:o/a.git", "o/b"),
        ("git@github.com:o/a.git", "evil/o/a"),
        ("git@github.com:o/a.git", "ghe.corp/o/a"),
        ("git@github.com:o/a.git", "https://ghe.corp/o/a"),
        (NESTED, "mygroup/project"),
        (NESTED, "victim/company/mygroup/project"),
    ],
)
def test_setup_changes_nothing_for_a_repository_of_another_checkout(
    repo: Path,
    labelled: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    remote: str,
    given: str,
) -> None:
    fake_git.on("remote", "-v", returns=f"origin\t{remote} (fetch)\n")
    fake_git.on("remote", "get-url", "origin", returns=f"{remote}\n")

    assert main(["setup", "--apply", "--repo", given]) == 1

    assert f"no remote {given}" in capsys.readouterr().err
    assert labelled.calls == []
    assert not (repo / ".github").exists()


def test_setup_writes_and_commits_the_templates_when_github_refuses(
    repo: Path, fake_gh: FakeGh, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_gh.on("label", "list", fails="gh: not logged in")
    committed: list[str] = []
    monkeypatch.setattr(
        "pacenotes.git.commit",
        lambda root, paths, message: committed.append(message) or True,
    )

    assert main(["setup", "--apply"]) == 1

    assert (repo / ".github" / "ISSUE_TEMPLATE" / "bug.md").exists()
    assert committed == ["chore: add pacenotes' templates"]


def _real_git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def real_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "no-global-config"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    _real_git(tmp_path, "init", "-q")
    _real_git(tmp_path, "config", "user.name", "T")
    _real_git(tmp_path, "config", "user.email", "t@example.com")
    (tmp_path / "README.md").write_text("x")
    _real_git(tmp_path, "add", "README.md")
    _real_git(tmp_path, "commit", "-q", "-m", "first")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _refuse_commits(root: Path) -> Path:
    hook = root / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    return hook


@pytest.mark.spawns
def test_setup_commits_the_templates_a_failed_commit_left(
    real_repo: Path, labelled: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    hook = _refuse_commits(real_repo)
    assert main(["setup", "--apply"]) == 1
    hook.unlink()
    capsys.readouterr()

    assert main(["setup"]) == 0
    assert "= .github/ISSUE_TEMPLATE/bug.md (not committed)" in capsys.readouterr().out

    assert main(["setup", "--apply"]) == 0

    assert "Committed: chore: add pacenotes' templates" in capsys.readouterr().out
    assert _real_git(real_repo, "status", "--porcelain", "--", ".github") == ""
    assert _real_git(real_repo, "log", "--format=%s").splitlines() == [
        "chore: add pacenotes' templates",
        "first",
    ]


@pytest.mark.spawns
def test_setup_commits_an_update_a_failed_commit_left_as_an_update(
    real_repo: Path, labelled: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    old = _own(real_repo, "bug.md", "<!-- pacenotes:template bug -->\nold\n")
    _real_git(real_repo, "add", str(old))
    _real_git(real_repo, "commit", "-q", "-m", "old template")
    hook = _refuse_commits(real_repo)
    assert main(["setup", "--apply", "--force"]) == 1
    hook.unlink()
    capsys.readouterr()

    assert main(["setup", "--apply"]) == 0

    assert "Committed: chore: update pacenotes' templates" in capsys.readouterr().out


@pytest.mark.spawns
def test_setup_commits_nothing_when_the_templates_are_committed(
    real_repo: Path, labelled: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["setup", "--apply"]) == 0
    capsys.readouterr()

    assert main(["setup", "--apply"]) == 0

    out = capsys.readouterr().out
    assert "= .github/ISSUE_TEMPLATE/bug.md\n" in out
    assert "Committed" not in out
    assert len(_real_git(real_repo, "log", "--format=%s").splitlines()) == 2


@pytest.mark.spawns
def test_setup_leaves_the_templates_a_failed_commit_left_with_no_commit(
    real_repo: Path, labelled: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    hook = _refuse_commits(real_repo)
    assert main(["setup", "--apply"]) == 1
    hook.unlink()
    capsys.readouterr()

    assert main(["setup", "--apply", "--no-commit"]) == 0

    out = capsys.readouterr().out
    assert "= .github/ISSUE_TEMPLATE/bug.md (not committed)" in out
    assert "Committed" not in out
    assert _real_git(real_repo, "log", "--format=%s").splitlines() == ["first"]


# the language


def _own(repo: Path, name: str, text: str) -> Path:
    folder = repo / ".github" / "ISSUE_TEMPLATE"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text, encoding="utf-8")
    return folder / name


def _unsaid(text: str, lang: str) -> str:
    return text.replace(f"<!-- pacenotes:lang {lang} -->\n", "")


def test_the_language_an_issue_says_wins_over_its_titles() -> None:
    body = split_meta(render("bug", "en"))[1]

    assert language_of(body.replace("lang en", "lang fr")) == "fr"
    assert language_of(body.replace("lang en", "lang pt-BR")) == "pt-BR"
    assert language_of(body.replace("lang en", "lang pt_BR")) == "pt-BR"
    assert said(body.replace("lang en", "lang FR")) == "Français (fr)"
    assert language_of(_unsaid(body, "en").replace("\n", "\r\n")) == "en"
    assert language_of(body.replace("lang en", "lang fr").replace("\n", "\r\n")) == "fr"


def test_a_language_quoted_in_a_section_is_not_the_issues() -> None:
    body = _unsaid(split_meta(render("bug", "fr"))[1], "fr")
    quoted = sections.fill(body, {"context": "```\n<!-- pacenotes:lang de -->\n```"})

    assert "\n<!-- pacenotes:lang de -->\n" in quoted
    assert language_of(quoted) == "fr"


@pytest.mark.parametrize(
    ("lang", "words", "name"),
    [
        ("fr", "fr", "Français (fr)"),
        ("pt-BR", "pt", "pt-BR"),
        ("zh-TW", "zh", "zh-TW"),
        ("sv", "en", "sv"),
        ("eng", "en", "eng"),
    ],
)
def test_a_language_without_a_locale_borrows_its_words(
    lang: str, words: str, name: str
) -> None:
    assert (locale_for(lang), language_name(lang)) == (words, name)


def test_a_repository_template_gives_its_language_to_the_issue(repo: Path) -> None:
    fr = render("bug", "fr")
    _own(repo, "bug.md", _unsaid(fr, "fr"))

    assert body_for("bug", None, repo)[0] == split_meta(fr)[1]
    assert language_of(body_for("bug", "en", repo)[0]) == "en"
    _own(repo, "bug.md", fr)
    assert body_for("bug", "en", repo)[0] == split_meta(fr)[1]


def test_a_title_several_languages_share_tells_none(repo: Path) -> None:
    for title in ("Contexto", "Context"):
        own = (
            "<!-- pacenotes:template bug -->\n\n"
            f"<!-- pacenotes:section context -->\n### 🧩 {title}\n"
        )
        _own(repo, "bug.md", own)

        assert said(own) == "not said"
        assert said(body_for("bug", "pt", repo)[0]) == "Português (pt)"


def test_a_repository_template_in_no_known_language_takes_the_one_given(
    repo: Path,
) -> None:
    own = (
        "<!-- pacenotes:template bug -->\n\n"
        "<!-- pacenotes:section context -->\n### Ici\n"
    )
    _own(repo, "bug.md", own)

    assert "pacenotes:lang" not in body_for("bug", None, repo)[0]
    assert body_for("bug", "fr", repo)[0].splitlines()[:2] == [
        "<!-- pacenotes:template bug -->",
        "<!-- pacenotes:lang fr -->",
    ]


def test_without_lang_the_repository_templates_choose(repo: Path) -> None:
    assert body_for("tech", None, repo)[2] == "pacenotes (en)"
    _own(repo, "bug.md", render("bug", "fr"))
    assert body_for("tech", None, repo)[2] == "pacenotes (fr)"
    assert body_for("tech", "de", repo)[2] == "pacenotes (de)"


def test_an_issue_opened_or_adopted_says_its_language(
    repo: Path, fake_gh: FakeGh
) -> None:
    _own(repo, "bug.md", render("bug", "fr"))
    fake_gh.on("issue", "create", returns="https://github.com/o/r/issues/9\n")
    fake_gh.on("issue", "view", returns=issue(7, "bug") | {"body": "Ça plante."})
    fake_gh.on("issue", "edit")

    assert main(["new", "feature", "--title", "Trajets"]) == 0
    assert main(["adopt", "7", "--apply"]) == 0

    assert [language_of(body) for body in fake_gh.body_files] == ["fr", "fr"]
    for body in fake_gh.body_files:
        assert body.splitlines()[1] == "<!-- pacenotes:lang fr -->"


def test_setup_adds_the_language_alone_to_a_template(
    repo: Path, labelled: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    lacking = _own(repo, "bug.md", _unsaid(render("bug", "fr"), "fr"))
    changed = _unsaid(render("tech", "fr"), "fr").replace("Contexte", "Cadre")
    customized = _own(repo, "tech.md", changed)

    assert main(["setup", "--apply", "--no-commit"]) == 0

    out = capsys.readouterr().out
    assert "+ .github/ISSUE_TEMPLATE/bug.md (its language comment)" in out
    assert "~ .github/ISSUE_TEMPLATE/tech.md" in out
    assert lacking.read_text(encoding="utf-8") == render("bug", "fr")
    assert customized.read_text(encoding="utf-8") == changed
    feature = lacking.with_name("feature.md").read_text(encoding="utf-8")
    assert feature == render("feature", "fr")


def test_a_language_nothing_tells_is_reported_so(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    own = (
        "<!-- pacenotes:template feature -->\n\n"
        "<!-- pacenotes:section context -->\n### Pourquoi\n"
    )
    _own(repo, "feature.md", own)

    assert main(["template", "feature"]) == 0
    assert "\nlanguage: not said\n" in capsys.readouterr().err
    assert (said(own), language_of(own)) == ("not said", "en")


def test_a_template_that_says_no_language_leaves_it_to_the_others(repo: Path) -> None:
    _own(repo, "feature.md", "<!-- pacenotes:template feature -->\n\nPourquoi ?\n")
    _own(repo, "bug.md", _unsaid(render("bug", "fr"), "fr"))

    assert body_for("tech", None, repo)[2] == "pacenotes (fr)"


def test_setup_adopts_in_the_language_it_found(
    repo: Path, labelled: FakeGh, fake_git: FakeGit
) -> None:
    fake_git.on("status")
    _own(repo, "feature.md", render("feature", "fr"))
    own = (
        "<!-- pacenotes:template bug -->\n\n"
        "<!-- pacenotes:section context -->\n### Le souci\n"
    )
    _own(repo, "bug.md", own)
    labelled.on("issue", "list", returns=[issue(1, "bug") | {"body": "Ça plante."}])
    labelled.on("issue", "edit")

    assert main(["setup", "--apply", "--adopt", "--no-commit"]) == 0

    assert "<!-- pacenotes:lang fr -->" in labelled.body_files[-1]


def test_the_templates_of_another_repository_are_not_used(
    repo: Path, fake_gh: FakeGh, fake_git: FakeGit
) -> None:
    _own(repo, "bug.md", render("bug", "fr"))
    fake_git.on("remote", "-v", returns="origin\tgit@github.com:o/a.git (fetch)\n")
    fake_git.on("remote", "get-url", "origin", returns="git@github.com:o/a.git\n")
    fake_gh.on("issue", "create", returns="https://github.com/o/b/issues/9\n")
    fake_gh.on("issue", "view", returns=issue(7, "bug") | {"body": "It crashes."})
    fake_gh.on("issue", "edit")

    for name in ("o/b", "o/a"):
        assert main(["new", "bug", "--title", "T", "--repo", name]) == 0
    assert main(["adopt", "7", "--apply", "--repo", "o/a"]) == 0

    languages = [language_of(body) for body in fake_gh.body_files]
    assert languages == ["en", "fr", "fr"]


def test_a_language_quoted_in_an_issue_on_no_template_is_not_its_own() -> None:
    top = "<!-- pacenotes:template bug -->\n<!-- pacenotes:lang de -->\n"

    assert said(f"It crashes with:\n\n```\n{top}```\n") == "not said"
    assert said(f"It crashes with:\n\n~~~md\n{top}~~~\n") == "not said"
    assert said(f"Danke!\n\n{top}\nEs stürzt ab.\n") == "Deutsch (de)"


def test_the_language_goes_above_the_sections_wherever_the_kind_is(repo: Path) -> None:
    own = (
        "<!-- pacenotes:section context -->\n### Ici\n\n"
        "<!-- pacenotes:template bug -->\n"
    )
    _own(repo, "bug.md", own)

    assert body_for("bug", "fr", repo)[0] == f"<!-- pacenotes:lang fr -->\n{own}"


def test_the_language_is_kept_as_given_whatever_words_it_borrows(repo: Path) -> None:
    body, _, source = body_for("bug", "pt_BR", repo)
    assert (language_of(body), source) == ("pt-BR", "pacenotes (pt-BR)")
    assert "### 🧩 Contexto" in body

    feature = render("feature")
    for lang, title in (("pt-BR", "Contexto"), ("sv", "Context")):
        _own(repo, "feature.md", feature.replace("lang en", f"lang {lang}"))
        body = body_for("bug", None, repo)[0]
        assert (language_of(body), f"### 🧩 {title}\n" in body) == (lang, True)


@pytest.mark.parametrize("lang", ["fr_FR.UTF-8", "french", "fr-", "fr -->"])
def test_lang_takes_a_language_code_only(
    repo: Path, capsys: pytest.CaptureFixture[str], lang: str
) -> None:
    _own(repo, "bug.md", "<!-- pacenotes:template bug -->\n\nLe souci :\n")

    assert main(["template", "bug", "--lang", lang]) == 1
    assert "not a language's code" in capsys.readouterr().err


def test_an_issue_can_be_in_a_language_without_words(
    repo: Path, fake_gh: FakeGh
) -> None:
    own = (
        "<!-- pacenotes:template feature -->\n\n"
        "<!-- pacenotes:section context -->\n### Varför\n"
    )
    _own(repo, "feature.md", own)
    fake_gh.on("issue", "create", returns="https://github.com/o/r/issues/9\n")
    fake_gh.on("issue", "view", returns=issue(7, "bug") | {"body": "Den kraschar."})
    fake_gh.on("issue", "edit")

    assert main(["new", "feature", "--title", "Resor", "--lang", "sv"]) == 0
    assert main(["adopt", "7", "--lang", "sv", "--apply"]) == 0

    created, adopted = fake_gh.body_files
    assert (said(created), said(adopted)) == ("sv", "sv")
    assert "### Varför" in created
    assert "### 🧩 Context\n" in adopted


def test_setup_needs_a_language_with_words(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["setup", "--lang", "sv"]) == 1
    err = capsys.readouterr().err
    assert "pick one of de, en," in err
    assert "<!-- pacenotes:lang LANG --> in a template of your own" in err


def test_adopt_says_the_language_and_how_to_give_it(
    repo: Path, fake_gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_gh.on("issue", "view", returns=issue(7, "bug") | {"body": "Ça plante."})
    fake_gh.on("issue", "edit")

    assert main(["adopt", "7"]) == 0
    assert "+ #7 on the bug template, in English (en): " in capsys.readouterr().out
    assert main(["adopt", "7", "--lang", "fr", "--apply"]) == 0
    assert "+ #7 on the bug template, in Français (fr): " in capsys.readouterr().out
    assert language_of(fake_gh.body_files[-1]) == "fr"


@pytest.mark.parametrize("kind", ["feature", "bug", "tech", "pr"])
def test_a_gitlab_template_reads_as_a_github_one(kind: str) -> None:
    from pacenotes.templates import GITLAB_LAYOUT, render, split_meta

    github_meta, github_body = split_meta(render(kind, "fr"))
    gitlab_meta, gitlab_body = split_meta(render(kind, "fr", GITLAB_LAYOUT))

    assert gitlab_body == github_body
    assert gitlab_meta.get("labels") == github_meta.get("labels")


def test_a_templates_label_lines_set_its_labels_and_leave_its_body() -> None:
    from pacenotes.templates import split_meta

    text = 'Text\n/label ~"type:bug" ~urgent\n```\n/label ~shown\n```\n/label ~two  \n'

    assert split_meta(text) == (
        {"labels": ["type:bug", "urgent", "two"]},
        "Text\n```\n/label ~shown\n```\n",
    )


OWN_BUG = (
    "<!-- pacenotes:template bug -->\n<!-- pacenotes:lang fr -->\n\n"
    "<!-- pacenotes:section context -->\n### 🧩 Contexte\n"
)


@pytest.mark.parametrize(
    "labels",
    [
        "labels: ['type:bug', 'area:api']",
        'labels: ["type:bug", "area:api"]',
        "labels:\n  - type:bug\n  - area:api",
        "labels: type:bug, area:api",
    ],
)
def test_a_template_s_labels_are_read_as_yaml(
    repo: Path, fake_gh: FakeGh, labels: str
) -> None:
    _own(repo, "bug.md", f"---\nname: Bug\n{labels}\n---\n{OWN_BUG}")
    fake_gh.on("issue", "create", returns="https://github.com/o/r/issues/9\n")

    assert main(["new", "bug", "--title", "T"]) == 0

    create = fake_gh.calls[-1]
    assert create[create.index("--label") + 1] == "type:bug,area:api"


def test_a_template_s_invalid_yaml_is_told_on_one_line_at_its_line_in_the_file(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _own(repo, "bug.md", f"---\nname: Bug\nlabels: [type:bug\n---\n{OWN_BUG}")

    assert main(["template", "bug"]) == 1

    assert capsys.readouterr().err == (
        "pacenotes: .github/ISSUE_TEMPLATE/bug.md: its front matter is not valid "
        "YAML: expected ',' or ']', but got '<stream end>' (line 3)\n"
    )


def test_an_empty_front_matter_sets_no_label_and_keeps_the_body(repo: Path) -> None:
    own = OWN_BUG + "\n---\n\n<!-- pacenotes:section expected -->\n### ✅ Attendu\n"
    _own(repo, "bug.md", f"---\n---\n{own}")

    assert body_for("bug", None, repo)[:2] == (own, ["type:bug", "status:refine"])


@pytest.mark.parametrize(
    "front",
    [
        "- type:bug\n- area:api",
        "labels: [type:bug",
        "just words",
        "labels: {a: b}",
        "labels:\n  - type:bug\n  -",
        "labels: [1.10]",
        "labels: [[a]]",
    ],
)
def test_a_template_s_front_matter_pacenotes_cannot_read_is_refused(
    repo: Path,
    fake_gh: FakeGh,
    labelled: FakeGh,
    capsys: pytest.CaptureFixture[str],
    front: str,
) -> None:
    _own(repo, "bug.md", f"---\n{front}\n---\n{OWN_BUG}")

    assert main(["new", "bug", "--title", "T"]) == 1
    assert main(["template", "bug"]) == 1
    err = capsys.readouterr().err
    assert err.count("pacenotes: .github/ISSUE_TEMPLATE/bug.md: ") == 2
    assert not any(call[:2] == ["issue", "create"] for call in fake_gh.calls)

    assert main(["setup"]) == 0
    assert "Templates, in Français (fr)\n" in capsys.readouterr().out


@pytest.mark.parametrize("lang", LANGUAGES)
@pytest.mark.parametrize("kind", sorted(KINDS))
def test_pacenotes_templates_front_matter_loads_as_yaml(kind: str, lang: str) -> None:
    from ruamel.yaml import YAML

    from pacenotes.templates import FRONTMATTER

    found = FRONTMATTER.match(render(kind, lang))
    assert found is not None
    words = _load(locale_for(lang))["kinds"][kind]

    assert YAML(typ="safe", pure=True).load(found.group(1)) == {
        "name": words["name"],
        "about": words["about"],
        "labels": list(KINDS[kind].labels),
    }


def test_a_merge_request_template_is_not_a_github_repository_s(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = repo / ".gitlab" / "merge_request_templates"
    folder.mkdir(parents=True)
    (folder / "Feature.md").write_text("## What\n", encoding="utf-8")

    assert main(["template", "pr"]) == 0

    assert capsys.readouterr().err.startswith("template: pacenotes (en)\n")


def test_a_github_repository_reads_no_gitlab_issue_template(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = repo / ".gitlab" / "issue_templates"
    folder.mkdir(parents=True)
    (folder / "bug.md").write_text(render("bug", "fr", GITLAB_LAYOUT), encoding="utf-8")

    assert main(["template", "bug"]) == 0

    assert capsys.readouterr().err.startswith("template: pacenotes (fr)\n")


def test_a_gitlab_project_reads_its_own_templates_first(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from pacenotes import hosts
    from pacenotes.gitlab import GitLab

    monkeypatch.setattr(hosts, "find", lambda repo: GitLab("o/r", "gitlab.com"))
    for layout, lang in ((GITHUB_LAYOUT, "en"), (GITLAB_LAYOUT, "fr")):
        path = repo / layout.issues / "bug.md"
        path.parent.mkdir(parents=True)
        path.write_text(render("bug", lang, layout), encoding="utf-8")

    assert main(["template", "bug"]) == 0

    assert capsys.readouterr().err.startswith(
        "template: .gitlab/issue_templates/bug.md\nlanguage: Français (fr)\n"
    )


@pytest.mark.spawns
def test_setup_keeps_the_prototypes_out_of_git_once_with_the_templates(
    real_repo: Path, labelled: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    (real_repo / ".gitignore").write_text("__pycache__/")
    _real_git(real_repo, "add", ".gitignore")
    _real_git(real_repo, "commit", "-q", "-m", "ignore")

    assert main(["setup", "--apply"]) == 0
    assert "+ .gitignore (/.pacenotes/prototype/)" in capsys.readouterr().out
    assert main(["setup", "--apply"]) == 0

    assert "= .gitignore (/.pacenotes/prototype/)\n" in capsys.readouterr().out
    ignored = (real_repo / ".gitignore").read_text().splitlines()
    assert ignored == ["__pycache__/", "/.pacenotes/prototype/"]
    assert _real_git(real_repo, "status", "--porcelain", "--", ".gitignore") == ""
    changed = _real_git(real_repo, "show", "--name-only", "--format=%s", "HEAD")
    assert changed.splitlines()[0] == "chore: add pacenotes' templates"
    assert ".gitignore" in changed.splitlines()


@pytest.mark.spawns
def test_setup_commits_the_line_a_prototype_left_uncommitted(
    real_repo: Path, labelled: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["setup", "--apply"]) == 0
    (real_repo / ".gitignore").write_text("/.pacenotes/prototype/\n")
    _real_git(real_repo, "rm", "-q", "--cached", ".gitignore")
    _real_git(real_repo, "commit", "-q", "-m", "no line")
    capsys.readouterr()

    assert main(["setup"]) == 0
    assert "= .gitignore (/.pacenotes/prototype/) (not committed)" in (
        capsys.readouterr().out
    )
    assert main(["setup", "--apply"]) == 0

    assert "Committed: chore: keep pacenotes' prototypes out of git" in (
        capsys.readouterr().out
    )
    assert _real_git(real_repo, "status", "--porcelain", "--", ".gitignore") == ""


@pytest.mark.spawns
@pytest.mark.parametrize(
    ("committed", "edits", "shown"),
    [
        ("/.pacenotes/prototype/\n", "node_modules/\nhalf-wri\n", "= .gitignore"),
        ("build/\n", "node_modules/\nhalf-wri\n", "~ .gitignore"),
        ("build/\n", "node_modules/\n/.pacenotes/prototype/\n", "~ .gitignore"),
    ],
)
def test_setup_never_commits_the_users_own_gitignore_edits(
    real_repo: Path,
    labelled: FakeGh,
    capsys: pytest.CaptureFixture[str],
    committed: str,
    edits: str,
    shown: str,
) -> None:
    ignore = real_repo / ".gitignore"
    _committed_gitignore(real_repo, committed)
    ignore.write_text(committed + edits)

    assert main(["setup", "--apply"]) == 0

    out = capsys.readouterr().out
    assert (
        ".gitignore"
        not in _real_git(real_repo, "show", "--name-only", "--format=", "HEAD").split()
    )
    assert ignore.read_text() == committed + edits
    if shown.startswith("="):
        assert "= .gitignore (/.pacenotes/prototype/)\n" in out
    else:
        assert "~ .gitignore (/.pacenotes/prototype/) (left as it is: .gitignore" in out


@pytest.mark.spawns
def test_setup_leaves_a_gitignore_the_user_deleted_deleted(
    real_repo: Path, labelled: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    (real_repo / ".gitignore").write_text("build/\n")
    _real_git(real_repo, "add", ".gitignore")
    _real_git(real_repo, "commit", "-q", "-m", "ignore")
    (real_repo / ".gitignore").unlink()

    assert main(["setup", "--apply"]) == 0

    said = (
        "(left as it is: .gitignore deleted, yours to commit; "
        "/.pacenotes/prototype/ yours to add)"
    )
    assert said in capsys.readouterr().out
    assert not (real_repo / ".gitignore").exists()
    assert _real_git(real_repo, "show", "HEAD:.gitignore") == "build/\n"


@pytest.mark.spawns
def test_setup_leaves_an_untracked_gitignore_of_the_users_alone(
    real_repo: Path, labelled: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    (real_repo / ".gitignore").write_text("mine/\n")

    assert main(["setup", "--apply"]) == 0

    assert "(left as it is: .gitignore has other changes" in capsys.readouterr().out
    assert (real_repo / ".gitignore").read_text() == "mine/\n"
    assert _real_git(real_repo, "status", "--porcelain", "--", ".gitignore") == (
        "?? .gitignore\n"
    )


@pytest.mark.spawns
def test_setup_writes_the_line_uncommitted_with_no_commit(
    real_repo: Path, labelled: FakeGh
) -> None:
    (real_repo / ".gitignore").write_text("build/\n")
    _real_git(real_repo, "add", ".gitignore")
    _real_git(real_repo, "commit", "-q", "-m", "ignore")

    assert main(["setup", "--apply", "--no-commit"]) == 0

    assert (real_repo / ".gitignore").read_text() == "build/\n/.pacenotes/prototype/\n"
    assert _real_git(real_repo, "status", "--porcelain", "--", ".gitignore") == (
        " M .gitignore\n"
    )


@pytest.mark.spawns
@pytest.mark.parametrize(("edited", "pending"), [(False, True), (True, False)])
def test_setup_counts_the_line_pending_only_when_it_would_write_it(
    real_repo: Path,
    labelled: FakeGh,
    capsys: pytest.CaptureFixture[str],
    edited: bool,
    pending: bool,
) -> None:
    assert main(["setup", "--apply", "--no-commit"]) == 0
    (real_repo / ".gitignore").write_text("build/\n")
    _real_git(real_repo, "add", "-A")
    _real_git(real_repo, "commit", "-q", "-m", "set up, no line")
    if edited:
        (real_repo / ".gitignore").write_text("build/\nmine/\n")
    capsys.readouterr()

    assert main(["setup"]) == 0

    assert ("Run again with --apply" in capsys.readouterr().out) is pending


def _committed_gitignore(root: Path, text: str) -> None:
    (root / ".gitignore").write_text(text)
    _real_git(root, "add", ".gitignore")
    _real_git(root, "commit", "-q", "-m", "ignore")


@pytest.mark.spawns
@pytest.mark.parametrize("deleted", [False, True])
def test_setup_leaves_the_line_the_user_took_out_of_the_gitignore_out(
    real_repo: Path,
    labelled: FakeGh,
    capsys: pytest.CaptureFixture[str],
    deleted: bool,
) -> None:
    _committed_gitignore(real_repo, "build/\n/.pacenotes/prototype/\n")
    if deleted:
        (real_repo / ".gitignore").unlink()
    else:
        (real_repo / ".gitignore").write_text("build/\n")

    assert main(["setup", "--apply"]) == 0

    said = "deleted" if deleted else "has other changes"
    assert (
        f"~ .gitignore (/.pacenotes/prototype/) (left as it is: .gitignore {said}"
        in (capsys.readouterr().out)
    )
    assert (real_repo / ".gitignore").exists() is not deleted
    if not deleted:
        assert (real_repo / ".gitignore").read_text() == "build/\n"
    assert _real_git(real_repo, "show", "HEAD:.gitignore") == (
        "build/\n/.pacenotes/prototype/\n"
    )


@pytest.mark.spawns
@pytest.mark.parametrize("staged", ["untracked", "edited"])
def test_setup_leaves_what_the_user_staged_of_the_gitignore(
    real_repo: Path,
    labelled: FakeGh,
    capsys: pytest.CaptureFixture[str],
    staged: str,
) -> None:
    _committed_gitignore(real_repo, "build/\n")
    if staged == "untracked":
        _real_git(real_repo, "rm", "-q", "--cached", ".gitignore")
    else:
        (real_repo / ".gitignore").write_text("build/\nstaged/\n")
        _real_git(real_repo, "add", ".gitignore")
        (real_repo / ".gitignore").write_text("build/\n")
    before = _real_git(real_repo, "status", "--porcelain", "--", ".gitignore")

    assert main(["setup", "--apply"]) == 0

    assert "(left as it is: .gitignore has staged changes" in capsys.readouterr().out
    assert (real_repo / ".gitignore").read_text() == "build/\n"
    assert _real_git(real_repo, "status", "--porcelain", "--", ".gitignore") == before
    assert _real_git(real_repo, "show", "HEAD:.gitignore") == "build/\n"


@pytest.mark.spawns
@pytest.mark.parametrize("with_line", [False, True])
def test_setup_leaves_a_gitignore_whose_mode_the_user_changed(
    real_repo: Path,
    labelled: FakeGh,
    capsys: pytest.CaptureFixture[str],
    with_line: bool,
) -> None:
    _committed_gitignore(real_repo, "build/\n")
    ignore = real_repo / ".gitignore"
    if with_line:
        ignore.write_text("build/\n/.pacenotes/prototype/\n")
    ignore.chmod(0o755)
    before = ignore.read_text()

    assert main(["setup", "--apply"]) == 0

    assert "(left as it is: .gitignore has other changes" in capsys.readouterr().out
    assert ignore.read_text() == before
    assert _real_git(real_repo, "show", "HEAD:.gitignore") == "build/\n"
    assert _real_git(real_repo, "ls-files", "-s", ".gitignore").startswith("100644")


@pytest.mark.spawns
@pytest.mark.parametrize(
    ("edit", "kept"),
    [("mine/\n", True), ("/.pacenotes/prototype/\n", False)],
)
def test_setup_reads_a_gitignore_git_diffs_as_binary(
    real_repo: Path, labelled: FakeGh, edit: str, kept: bool
) -> None:
    (real_repo / ".gitattributes").write_text(".gitignore -diff\n")
    _real_git(real_repo, "add", ".gitattributes")
    _committed_gitignore(real_repo, "build/\n")
    (real_repo / ".gitignore").write_text("build/\n" + edit)

    assert main(["setup", "--apply"]) == 0

    committed = _real_git(real_repo, "show", "HEAD:.gitignore")
    if kept:
        assert committed == "build/\n"
        assert (real_repo / ".gitignore").read_text() == "build/\nmine/\n"
    else:
        assert committed == "build/\n/.pacenotes/prototype/\n"


@pytest.mark.spawns
@pytest.mark.parametrize("committed", ["build/", "/.pacenotes/issues/\n"])
def test_setup_commits_the_line_its_run_with_no_commit_wrote(
    real_repo: Path, labelled: FakeGh, committed: str
) -> None:
    _committed_gitignore(real_repo, committed)

    assert main(["setup", "--apply", "--no-commit"]) == 0
    assert main(["setup", "--apply"]) == 0

    assert _real_git(real_repo, "show", "HEAD:.gitignore") == (
        committed.rstrip("\n") + "\n/.pacenotes/prototype/\n"
    )
    assert _real_git(real_repo, "status", "--porcelain", "--", ".gitignore") == ""


@pytest.mark.spawns
def test_setup_leaves_a_gitignore_git_would_normalize(
    real_repo: Path, labelled: FakeGh
) -> None:
    (real_repo / ".gitignore").write_bytes(b"build/\r\n")
    _real_git(real_repo, "add", ".gitignore")
    _real_git(real_repo, "commit", "-q", "-m", "crlf")
    (real_repo / ".gitattributes").write_text(".gitignore text eol=lf\n")
    _real_git(real_repo, "add", ".gitattributes")
    _real_git(real_repo, "commit", "-q", "-m", "lf")

    assert main(["setup", "--apply"]) == 0

    committed = subprocess.run(
        ["git", "cat-file", "blob", "HEAD:.gitignore"],
        cwd=real_repo,
        capture_output=True,
        check=True,
    ).stdout
    assert committed == b"build/\r\n"


@pytest.mark.spawns
@pytest.mark.parametrize("conversion", ["autocrlf", "text=auto"])
def test_setup_adds_its_line_to_a_crlf_gitignore_git_keeps_as_it_is(
    real_repo: Path, labelled: FakeGh, conversion: str
) -> None:
    (real_repo / ".gitignore").write_bytes(b"build/\r\n")
    _real_git(real_repo, "add", ".gitignore")
    _real_git(real_repo, "commit", "-q", "-m", "crlf")
    if conversion == "autocrlf":
        _real_git(real_repo, "config", "core.autocrlf", "true")
    else:
        (real_repo / ".gitattributes").write_text("* text=auto\n")
        _real_git(real_repo, "add", ".gitattributes")
        _real_git(real_repo, "commit", "-q", "-m", "attributes")

    assert main(["setup", "--apply"]) == 0

    committed = subprocess.run(
        ["git", "cat-file", "blob", "HEAD:.gitignore"],
        cwd=real_repo,
        capture_output=True,
        check=True,
    ).stdout
    assert committed == b"build/\r\n/.pacenotes/prototype/\r\n"


@pytest.mark.spawns
def test_setup_commits_its_line_under_autocrlf(
    real_repo: Path, labelled: FakeGh
) -> None:
    _committed_gitignore(real_repo, "build/\n")
    _real_git(real_repo, "config", "core.autocrlf", "true")
    (real_repo / ".gitignore").write_bytes(b"build/\r\n")

    assert main(["setup", "--apply", "--no-commit"]) == 0
    assert main(["setup", "--apply"]) == 0

    assert _real_git(real_repo, "show", "HEAD:.gitignore") == (
        "build/\n/.pacenotes/prototype/\n"
    )


@pytest.mark.spawns
def test_setup_leaves_blank_lines_added_after_a_last_line_with_no_newline(
    real_repo: Path, labelled: FakeGh
) -> None:
    _committed_gitignore(real_repo, "build/")
    (real_repo / ".gitignore").write_text("build/\n\n\n")

    assert main(["setup", "--apply"]) == 0

    assert _real_git(real_repo, "show", "HEAD:.gitignore") == "build/"


@pytest.mark.spawns
def test_setup_reads_a_gitignore_git_assumes_unchanged(
    real_repo: Path, labelled: FakeGh
) -> None:
    _committed_gitignore(real_repo, "build/\n")
    _real_git(real_repo, "update-index", "--assume-unchanged", ".gitignore")
    (real_repo / ".gitignore").write_text("build/\nmine/\n")

    assert main(["setup", "--apply"]) == 0

    assert _real_git(real_repo, "show", "HEAD:.gitignore") == "build/\n"
    assert (real_repo / ".gitignore").read_text() == "build/\nmine/\n"


@pytest.mark.spawns
def test_setup_leaves_a_gitignore_whose_line_endings_the_user_changed(
    real_repo: Path, labelled: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _committed_gitignore(real_repo, "build/\nnode/\n")
    (real_repo / ".gitignore").write_bytes(b"build/\r\nnode/\r\n")

    assert main(["setup", "--apply"]) == 0

    assert "(left as it is: .gitignore has other changes" in capsys.readouterr().out
    assert (real_repo / ".gitignore").read_bytes() == b"build/\r\nnode/\r\n"
    assert _real_git(real_repo, "show", "HEAD:.gitignore") == "build/\nnode/\n"


@pytest.mark.spawns
@pytest.mark.parametrize(
    ("committed", "current", "pending"),
    [
        (None, None, True),
        ("/.pacenotes/prototype/\n", "/.pacenotes/prototype/\n", False),
        ("build/\n", "build/\n/.pacenotes/prototype/\n", True),
        ("/.pacenotes/prototype/\n", "/.pacenotes/prototype/\nmine/\n", False),
        ("build/\n", None, False),
        (None, "mine/\n", False),
    ],
)
def test_setup_counts_the_gitignore_pending_only_when_it_would_write_it(
    real_repo: Path,
    labelled: FakeGh,
    capsys: pytest.CaptureFixture[str],
    committed: str | None,
    current: str | None,
    pending: bool,
) -> None:
    assert main(["setup", "--apply", "--no-commit"]) == 0
    (real_repo / ".gitignore").unlink()
    _real_git(real_repo, "add", "-A")
    _real_git(real_repo, "commit", "-q", "-m", "set up")
    if committed is not None:
        _committed_gitignore(real_repo, committed)
    if current is None:
        (real_repo / ".gitignore").unlink(missing_ok=True)
    else:
        (real_repo / ".gitignore").write_text(current)
    capsys.readouterr()

    assert main(["setup"]) == 0

    assert ("Run again with --apply" in capsys.readouterr().out) is pending


@pytest.mark.parametrize(
    ("target", "language", "passes"),
    [
        ("other/team/app", "en", 2),
        ("https://other.example/org/team/app", "en", 2),
        ("org/team/app", "fr", 3),
        ("https://gitlab.example/org/team/app", "fr", 3),
    ],
)
def test_project_settings_and_templates_follow_the_full_remote(
    repo: Path,
    fake_gh: FakeGh,
    fake_git: FakeGit,
    capsys: pytest.CaptureFixture[str],
    target: str,
    language: str,
    passes: int,
) -> None:
    personal = Path.home() / ".pacenotes"
    personal.mkdir(parents=True)
    (personal / "config.yaml").write_text("review: {passes: 2}\n")
    (repo / ".pacenotes").mkdir(exist_ok=True)
    (repo / ".pacenotes/config.yaml").write_text("review: {passes: 3}\n")
    _own(repo, "bug.md", render("bug", "fr"))
    remote = "https://gitlab.example/org/team/app.git"
    fake_git.on("remote", "-v", returns=f"origin\t{remote} (fetch)\n")
    fake_git.on("remote", "get-url", "origin", returns=remote)
    fake_gh.on("issue", "create", returns="https://github.com/team/app/issues/9\n")

    assert main(["new", "bug", "--title", "T", "--repo", target]) == 0
    used = language_of(fake_gh.body_files[-1])
    capsys.readouterr()
    assert main(["config", "review.passes", "--repo", target]) == 0
    assert (used, capsys.readouterr().out) == (language, f"{passes}\n")
