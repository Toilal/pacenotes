# Templates

pacenotes writes issues from templates of three kinds, after those of the team behind
it: `feature` (a new behaviour), `bug` (a defect) and `tech` (migration, dependencies,
infrastructure, refactoring).

| Kind | Sections |
|---|---|
| `feature` | In short, Context, Specifications, Screens and states, Useful links, Acceptance criteria, Files and entry points, Out of scope, Open questions, Ready for development |
| `bug` | In short, Context, Diagnosis, Steps to reproduce, Expected result, Actual result, Acceptance criteria, Technical information |
| `tech` | In short, Context, Technical description, Acceptance criteria, Files and entry points, Out of scope, Open questions, Ready for development |

Each one sets its labels: its kind (`type:feature`, `type:bug` or `type:tech`) and `status:refine`.

## Invisible anchors

A section starts with a comment GitHub does not show, then its heading, then a hint,
also a comment:

```markdown
<!-- pacenotes:section acceptance -->
### ✅ Acceptance criteria

<!-- One checkable statement per criterion, numbered AC-1, AC-2…, as When / Then. -->
```

The skills find a section by its anchor, whatever its heading, its emoji or its
language: rename or translate a heading freely, keep the anchor. A hint left in place
stays invisible on GitHub. Anyone editing the issue sees the comments: they are hidden,
not secret.

What a code block shows is text, as GitHub shows it: an anchor, a criterion, a box or a
comment in one is none, and writing the issue leaves the block as it is. This is how an
issue quotes pacenotes' own format, as above. A block nothing closes hides nothing, so
that the sections after it are still found; `--fill` refuses a text holding one. A
block a later one closes hides the sections between them, as on GitHub: filling the
section it opens in is refused until it is closed, since that would erase them.
Nothing tells them for sure from an example quoting them, so a shown anchor counts as a
hidden section when the issue has it nowhere else and it follows the rule (`---`)
written before each section, or is a section of the issue's template (the repository's
own, else pacenotes'). An example quoting such an anchor is refused too: edit that
section on GitHub.

`pacenotes section NUMBER` lists an issue's sections and how far each is filled;
`pacenotes section NUMBER --fill ID=FILE` replaces sections' content and nothing else,
and adds one the issue lacks that pacenotes' template of its kind has.
The readiness boxes carry anchors too (`<!-- pacenotes:check ID -->`):
`pacenotes check NUMBER ID…` ticks them, and `pacenotes set NUMBER --status ready`
waits for all of them. Issues written before: `pacenotes adopt` rewrites them on their
template, their text kept in the context.

## The pull request

Every pull request has one template, whatever its issue: In short, Root cause (a bug
only), Changes, Decisions, To know. Its sections have the anchors of an issue's, and its
end one of its own, above the lines that close the issues:

```markdown
<!-- pacenotes:template pr -->
<!-- pacenotes:lang en -->

<!-- pacenotes:section changes -->
### 🔧 Changes

<!-- What behaves differently, by subject, not file by file. -->

---

<!-- pacenotes:closes -->
Closes #
```

`pacenotes pr NUMBER --fill ID=FILE` writes its sections (`brief`, `cause`, `changes`,
`decisions`, `to_know`) and completes `Closes #`. A description it wrote starts with
`<!-- pacenotes:written COMMIT -->`, the commit it was written at: `pacenotes pr NUMBER`
gives those made since. `pacenotes template pr` prints the template in use.

GitHub also offers the one `setup` writes, `.github/pull_request_template.md`, for a pull
request opened by hand; GitLab, `.gitlab/merge_request_templates/Default.md`, for a merge
request. A repository with a pull request template of its own, where GitHub reads one
(`.github/`, the root or `docs/`) or GitLab (`.gitlab/merge_request_templates/`), keeps
it: the skills fill it whole, with `pr --body FILE`.

## Acceptance criteria

The acceptance section holds the criteria in one format, one line each, that the CLI
writes and the merge reads:

```markdown
- [ ] <!-- pacenotes:ac AC-1 --> **AC-1** When the inbox is empty, then it says “No message”.
- [x] <!-- pacenotes:ac AC-2 --> **AC-2** When a message arrives, then it shows within a second.
  🧪 [`test_new_message`](https://github.com/OWNER/NAME/blob/COMMIT/tests/test_inbox.py#L42)
- [ ] <!-- pacenotes:ac AC-3 deferred --> **AC-3** When it runs a day, then no error is logged.
  🚀 production, a day after, the error rate under 1%
```

Each criterion is **pending** (an empty box), **verified** (ticked, with its proof) or
**deferred** to after deployment (with where, when and what to measure). On GitHub
it reads as a checklist; the anchor keeps its id whatever the words.

- Written: `new` and `section --fill acceptance=FILE` take one criterion a line
  (`When …, then …`; `AC-n` prefixes, list marks and boxes optional), number them
  after the highest id known and write them in format; a criterion rewritten with the
  same words keeps its id and status. A code block among them is kept as it is, where
  it is; one that would show something else under a criterion's item is refused: indent
  it under the criterion above, as under `- `, or fence it at the margin.
- Read: `pacenotes ac NUMBER` lists them and where each stands, and reports the lines
  out of format (written by hand on GitHub): `pacenotes ac NUMBER --format` puts them
  in format.
- Marked: `pacenotes ac NUMBER AC-1 --proof TEXT`, `--defer HOW`, `--reset`. An emoji
  says the kind of proof, recognised from its text:

  | Proof | Shown |
  |---|---|
  | tests, `path/to/file.ext::name`, separated by commas | 🧪 a link to each, at its line, in the commit it was given on |
  | a text with a link to a GitHub Actions run | 🤖 the text |
  | a text with a command, in a code span | 💻 the text |
  | anything else | 👁️ the text |
  | `--defer` | 🚀 how to check it |

  A test that is not found once in the file links to the file; a name with a comma in it
  goes between backticks with its file. A proof written `proof: …` (or
  `after deployment: …`) is read too; `--format` puts it in this form.
- Sealed: when the issue first becomes ready (`check --ready`, `set --status ready`),
  the section gets the seal of its criteria, one fingerprint of each one's text, after
  them:

  ```markdown
  <!-- pacenotes:ac-sealed AC-1=3f2a1b9c AC-2=9c0d4e7a AC-3=05e2d7b1 -->
  ```

  Marking a criterion keeps it, as does `section --fill`, whatever the file holds. A
  criterion reworded, added or removed since no longer matches it, and `ac` and `show`
  say so; `pacenotes seal NUMBER` takes the criteria in as they are.
- Gates: `set --status ready` waits for the section and criteria in format; `merge`
  waits for every criterion verified or deferred, and for the criteria to match their
  seal when the issue has one. A repository can do without them:
  [`acceptance: false`](configuration.md#the-gates), and pacenotes' templates have neither
  the section nor its box.

## Languages

A template says its language under its kind, in a comment GitHub does not show, and so
does every issue opened from it:

```markdown
<!-- pacenotes:template feature -->
<!-- pacenotes:lang fr -->
```

`LANG` is the language's code, with a region if it matters: `fr`, `pt-BR`.

The skills write everything they put on an issue in that language, and the review's
comment and its findings too; commits and pull requests follow the repository. The
comment counts above the first section only. Without it, an issue's language is known by
its section titles, unless several languages share them: pacenotes then says
`language: not said`. It may be a language pacenotes has no words for. In both cases,
only the fixed words of the review's comment are in English.

pacenotes' templates exist in English (the default), French, German, Spanish, Italian,
Portuguese, Dutch, Polish, Russian, Ukrainian, Turkish, Japanese, Chinese and Korean:
one file per language in `plugin/src/pacenotes/locales/`. `--lang` takes their codes, with a
region or not (`pt-BR` has the words of `pt`). Except in
`setup`, it takes any other language's code too: the issue is written in that language,
under pacenotes' titles in English. A new language is one more file with the same keys as
`en.json` (the tests check it).

## Inherited from an organization or a group

A repository gets templates from its owner: on GitHub from the owner's public `.github`
repository, an organization's or a person's (`.github/ISSUE_TEMPLATE/`, and for the pull
request template `.github/`, the root or `docs/`), on GitLab from its group's template
project, or its closest ancestor's. Wherever pacenotes reads a template (`template`,
`new`, `pr`, `adopt`, `section`, `ac`, and what `setup` compares), it takes the
repository's own, then the inherited one carrying pacenotes' marker for that kind, then
pacenotes' own. On GitHub, any issue template of the repository's own hides every one it
inherits, as GitHub does, and so does any pull request template of its own.

What is inherited is read from the host once per command, when needed, without cloning
anything. When it cannot be read (no rights, the host unreachable, the `.github`
repository private or missing), pacenotes' own is used and one line on stderr says why.

`setup` in such a repository writes none of its own, which would hide the inherited
ones from then on, even when they are not the current version (`setup --org` updates
them), unless `--lang` asks for another language than theirs, or on GitHub, where one
of its own would hide them all, one of their family is not inherited. An inherited pull
request template counts only when the host fills new pull requests with it: the first
`pull_request_template` of `.github/`, the root and `docs/` on GitHub, `Default` on
GitLab, carrying pacenotes' marker. On GitLab, the
group's labels count as the project's: `setup` creates in the project only those the
group lacks, and leaves the group's as they are.

## Customizing them

```sh
pacenotes setup --lang fr           # what is missing: labels, templates in .github/ (.gitlab/)
pacenotes setup --lang fr --apply   # create the labels, write and commit the templates
```

Without `--lang`, the language is that of the repository's own templates, else English.
Then change them as you like: a repository's template carrying
`<!-- pacenotes:template KIND -->` is used before pacenotes' own, whatever its file
name, and GitHub offers it in its *New issue* page. Its front matter is YAML, as GitHub
reads it: `labels` is a list, flow (`['type:bug', 'area:api']`) or block, or a
comma-separated string. A front matter that is not a YAML mapping is refused, naming the
template, by every command that writes from the template (`new`, `template`, `adopt`,
`pr`, and `setup` when it brings open issues to it); finding the template's language
reads its body all the same.

On GitLab, the issue templates are in `.gitlab/issue_templates/`, with the same file
names. GitLab reads no front matter: a template sets its labels by a last line,
`/label ~"type:feature" ~"status:refine"`, which pacenotes reads as the labels of the
issues it opens from it and leaves out of their body. pacenotes reads only the templates
of the repository's host: on GitHub, those in `.gitlab/` are not the repository's, nor
those in `.github/` on GitLab. Keep the anchors of the sections
you keep; the skills fill the ones they find. An issue opened from a template without
the acceptance section cannot go `status:ready` nor be merged, unless the repository
[turned acceptance off](configuration.md#the-gates):
`pacenotes section NUMBER --fill acceptance=FILE` adds the section to it, as pacenotes'
template places it. `setup --apply` adds the language comment
to a template that lacks only that; add the line yourself to one you customized.
`--force` overwrites templates that differ from pacenotes' (customized, or in another
language); other templates of the repository are never touched.
