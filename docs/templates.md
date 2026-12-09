# Issue templates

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

`pacenotes section NUMBER` lists an issue's sections and how far each is filled;
`pacenotes section NUMBER --fill ID=FILE` replaces sections' content and nothing else.
The readiness boxes carry anchors too (`<!-- pacenotes:check ID -->`):
`pacenotes check NUMBER ID…` ticks them, and `pacenotes set NUMBER --status ready`
waits for all of them. Issues written before: `pacenotes adopt` rewrites them on their
template, their text kept in the context.

## Languages

pacenotes' templates exist in English (the default), French, German, Spanish, Italian,
Portuguese, Dutch, Polish, Russian, Ukrainian, Turkish, Japanese, Chinese and Korean:
one file per language in `plugin/src/pacenotes/locales/`. A new language is one more
file with the same keys as `en.json` (the tests check it).

## Customizing them

```sh
pacenotes templates --lang fr                    # what is missing from .github/ISSUE_TEMPLATE/
pacenotes templates --lang fr --apply --commit   # write and commit the missing ones
```

(`pacenotes setup` does it too, with the labels.) Then change them as you like: a repository's template carrying
`<!-- pacenotes:template KIND -->` is used before pacenotes' own, whatever its file
name, and GitHub offers it in its *New issue* page. Keep the anchors of the sections
you keep; the skills fill the ones they find. `--force` overwrites templates that
differ from pacenotes' (customized, or in another language); other templates of the
repository are never touched.
