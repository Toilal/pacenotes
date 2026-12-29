---
name: refine
description: "Refine an issue before building it: read the code it touches, settle what it leaves open, fill its sections and have the user validate it. 'refine #12', 'clarify this ticket', 'is #12 ready to build'."
---

# Refine an issue

Make the issue a spec that can be built without guessing.

The CLI is `uv run -q --script <plugin>/scripts/pacenotes --assistant codex` (written `pacenotes` below).
`<plugin>` is the folder that holds `codex-skills/`, two levels above this skill's own folder.
With no uv (`uv: command not found`), show the user how to install it
(https://docs.astral.sh/uv/getting-started/installation/), and stop.
uv failing on its folders or its downloads, as in Codex's sandbox: show the user
https://github.com/Toilal/pacenotes/blob/main/plugin/README.md#in-codexs-sandbox,
and stop.
Talk to the user in their language; ask them with a numbered list of choices, the recommended
option first. What goes to git and to the host is in the repository's language, without
personal data, credentials or internal names.
An issue is written wholly in its own language (`language:` in what pacenotes prints;
`not said`: the one its text is in): title, sections, criteria, findings and notes; only
code, commands and names stay as they are.

Arguments: what it was given: the args of the skill that runs it, else the user's request: the issue number, then `autonomy` to take the recommended
answers and ask only about a decision that blocks.
`pacenotes config autonomy` printing `true` counts as `autonomy` given.

In contribution mode (pacenotes prints a `contribution mode:` line), read upstream's `CONTRIBUTING.md`, its templates
and what it says of AI-assisted contributions, and follow them. A rule that forbids or
restricts these is told to the user, quoted, before anything is proposed there; one that
forbids them is a decision that blocks, under `autonomy` too.

Before going against a decision `pacenotes decisions` lists, say when it was taken, on
which issue and why, then ask whether to keep it, the recommended answer, or go back on
it; under `autonomy`, it is kept.

1. **Read** `pacenotes show <N>`, its comments included, the issues it links
   (`pacenotes show OTHER --comments none`), the code it touches, the repository's
   `AGENTS.md`, `CLAUDE.md` files and `CONTRIBUTING.md`, and `pacenotes decisions --path PATH` on the
   files it touches. An issue on no template:
   `pacenotes adopt <N> --lang LANG --apply` first, `LANG` the code of the language it
   is written in. When `show` says that upstream's text changed since the note was
   taken, read it at its link, and take what changed into the sections.
2. **Settle** each point it leaves open: a behaviour, a migration, a compatibility, the
   edge of the scope. For a bug, find the root cause.
   A technical point reading the code does not settle (whether an approach works, how a
   library or an API really behaves, what a query costs, a bug to reproduce) goes to
   the `pacenotes:prototype` skill (its `SKILL.md` in `<plugin>/codex-skills/prototype/`), with args
   `<N>` and the point, plus `autonomy` when given, before it becomes a question; its
   finding is written at step 3 like any point settled.
3. **Write** it all into the issue's description, and nowhere else: never a comment.
   One temporary file outside the checkout for each section that changes, all in one call:
   `pacenotes section <N> --fill ID=FILE --fill ID=FILE`.
   - Each point settled goes to the section it is about, with why in a few words: the
     behaviour and the approach to `specs` or `description`, a bug's root cause and its
     fix to `diagnosis`, what is left out to `out_of_scope`. `questions` keeps only the
     decisions still open (`context`, in a bug), each with the finding behind it and the
     recommended answer.
   - `acceptance`, unless `show` says it is turned off by the configuration, holds one
     criterion a line, "When …, then …", checkable by a test, a
     command or an observation, and nothing else; one only a deployment can check says
     where, when and what is measured. In contribution mode, they are written in
     upstream's issue when the user may edit it: in its language, for maintainers who
     know nothing of pacenotes. Lines `show` reports out of format:
     `pacenotes ac <N> --format`.
   - Criteria changed on an issue whose criteria are sealed (a `seal:` line in what
     `pacenotes ac <N>` prints): when the change keeps what they check, a rewording, a
     criterion split in two or one added for a case the issue already says,
     `pacenotes seal <N>` takes it in; when a criterion is removed or weakened, or checks
     something else, show the person what changed and seal only once they approve it:
     under `autonomy`, a decision that blocks, and with `pacenotes config autonomy`
     printing `true`, left unsealed for the merge to refuse. Report each seal with the
     criteria it took in.
   - Labels wrong or missing: `pacenotes set <N> --kind feature --priority medium --size M`,
     from what `pacenotes labels` says each means. The size is the largest of the
     change's scope, uncertainty and risk; `XL`: offer to split it.
   - An open issue it needs first, as its text or the code shows:
     `pacenotes set <N> --blocked-by OTHER`, and tell the user which.
4. **Show** its card: the `pacenotes:card` skill (its `SKILL.md` in `<plugin>/codex-skills/card/`), with args `<N>`.
5. **Validate**: one question per decision, each standing on its own; with none, one
   question on the issue as a whole. Under `autonomy`, a decision that is not evident
   blocks, and only it is asked: one that goes against what the issue writes, its
   recommended answer or its scope, or one with several reasonable answers, none of them
   clearly better; nothing is asked on the issue as a whole. With
   `pacenotes config autonomy` printing `true`, which only the user sets, no decision
   blocks: none is asked.
   The answers, and the recommended ones taken without asking, with why, go into the
   description.
   - Nothing left open: `pacenotes check <N> --all --ready`.
   - Otherwise tick only the boxes that hold (`pacenotes check <N> context acceptance`),
     and the issue stays `status:refine`.

Once ready, offer the `pacenotes:deliver` skill.
