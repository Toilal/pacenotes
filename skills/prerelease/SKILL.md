---
name: prerelease
description: "Review what the next release ships before releasing it: the production risks of everything merged since the last release, the criteria to check once deployed, the changelog. 'review before release', 'what is about to ship'."
argument-hint: "[--since REF]"
allowed-tools: ["Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes prerelease:*)", "Bash(uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes search:*)"]
---

# Review what a release ships

The CLI is `uv run -q --script ${CLAUDE_PLUGIN_ROOT}/scripts/pacenotes` (written `pacenotes` below).
<!-- assistant:codex -->
`<plugin>` is the folder that holds `codex-skills/`, two levels above this skill's own folder.
<!-- /assistant:codex -->
With no uv (`uv: command not found`), show the user how to install it
(https://docs.astral.sh/uv/getting-started/installation/), and stop.
uv failing on its folders or its downloads, as in <!-- assistant:claude -->Claude Code's<!-- /assistant:claude --><!-- assistant:codex -->Codex's<!-- /assistant:codex --> sandbox: show the user
https://github.com/Toilal/pacenotes/blob/main/plugin/README.md#<!-- assistant:claude -->in-claude-codes-sandbox<!-- /assistant:claude --><!-- assistant:codex -->in-codexs-sandbox<!-- /assistant:codex -->,
and stop.
Talk to the user in their language; ask them <!-- assistant:claude -->through `AskUserQuestion`<!-- /assistant:claude --><!-- assistant:codex -->with a numbered list of choices<!-- /assistant:codex -->, the recommended
option first.

Arguments: `$ARGUMENTS`: `--since REF` to start the range there, for a repository that
releases by merging into a branch rather than by tags; by default, the last release tag.

Each change request of the range was reviewed before its merge: this review reads what
they do together, once released. It reviews and opens issues; it changes neither the
code nor the changelog, and the release itself stays the repository's. Nothing is
written to the host before the user has chosen, and no `autonomy` skips that choice.

1. **Range**: on the default branch, up to date with origin, `pacenotes prerelease`
   with the arguments given: the commits the next release ships, the change requests
   merged, the issues they close and their criteria, the native review to run. Nothing
   to review: say so, and stop.
2. **Production risk**: <!-- assistant:claude -->run the `code-review` skill with exactly the args the command
   gives. When it names a model for it, give that instead to a fresh general-purpose
   agent (`Agent` tool, never a fork) on that model: it runs the skill with those args,
   waits for its result, which comes in the background, and answers with all its
   findings.<!-- /assistant:claude --><!-- assistant:codex -->run the `codex review` command it gives, and read its findings.<!-- /assistant:codex --> It takes no instruction: keep, of its findings, only
   those a user would meet once this release is deployed, and drop code quality:
   - a regression: what worked before the release and no longer does;
   - a breaking change of a public contract (API, CLI, schema, configuration, file
     format) that nothing announces;
   - an unintended change: debug code left, a default flipped, a change its change
     request does not mean;
   - change requests merged one after the other that undo, duplicate or contradict each
     other, or a conflict resolved wrongly: read the commits of the range for them too.

   Grade each one kept: `critical` (data lost or damaged, a security hole, the main use
   broken), `major` (a wrong result or a failure in the documented use), `minor`
   (anything else). An empty result is the expected one.
3. **Acceptance criteria**: of the issues the range closes, list the deferred ones, with
   where and when to check each once deployed, and the pending ones, to look at. Neither
   is a finding.
4. **Changelog**: find how the repository writes it, from its <!-- assistant:codex -->`AGENTS.md`, <!-- /assistant:codex -->`CLAUDE.md`,
   `CONTRIBUTING.md`, history and files: changelog fragments, a `CHANGELOG.md` section
   for what is unreleased, or one derived from the commit messages. Compare it with the
   commits and the code, and give each mismatch with its correction:
   - a change users would notice, with no entry;
   - an entry for what does not ship;
   - a wrong type: a `feat` that is a fix, a breaking change not marked as one, which
     changes the version a changelog derived from the commits computes;
   - a wording that would mislead whoever reads the release notes.

   Tests, refactors, CI and docs need no entry. No changelog at all: say so, once.
5. **Sort**: `pacenotes search WORDS` on each finding: drop it if an issue covers it,
   and say so. Show them, the most critical first, one short block each: what breaks and
   where, the commit that brought it, who meets it, the remedy. Ask which to open; the
   user keeps, drops or merges them.
6. **Open** each one kept with the `pacenotes:new` skill and `autonomy`: the finding, where it is, the
   commit, the remedy.

Report the range, the findings opened and those set aside, each with its reason, the
criteria to check once deployed, the changelog's corrections, and the verdict:
**ready to release** with no finding kept, **changes required** with a major one or a
changelog that would mislead users, **blocked** with a critical one.
