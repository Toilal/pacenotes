---
issue: 71
date: 2026-12-13
paths: ["plugin/src/pacenotes/gitlab.py", "plugin/src/pacenotes/commands/organization.py"]
---
# setup --org on GitLab: labels in the group, templates to its template project, else to each project

**Why**: A GitLab group shares its labels with all its projects, those to come included: created once there, nothing is to enter by hand for a new project. The templates go where GitLab shares them, the template project of the group or its closest ancestor; without one, each project gets a merge request, as decision #70 proposes templates rather than pushing them.

**Ruled out**: - Labels in each project: duplicated, and missing from projects created later. - Creating or setting a template project: a group setting, its owner's call. - Promoting a project's own label: it rewrites its issues' labels.
