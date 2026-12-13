---
issue: 70
date: 2026-12-13
paths: ["plugin/src/pacenotes/commands/organization.py", "plugin/src/pacenotes/github.py"]
---
# setup --org proposes the templates by a pull request on the organization's .github, created public when missing

**Why**: GitHub shares an organization's templates only from its public `.github`, which is not the checkout: they are proposed there by a pull request, its merge left to the organization. A missing `.github` is shown in the plan, public, and `--apply` after it creates it.

**Ruled out**: - Pushing to `.github`'s default branch: the organization reviews what every repository gets. - Telling the user to create `.github` by hand. - Making a private `.github` public.
