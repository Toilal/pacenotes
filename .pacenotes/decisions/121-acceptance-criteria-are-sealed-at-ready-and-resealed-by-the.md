---
issue: 121
date: 2026-12-14
paths: ["plugin/src/pacenotes/acceptance.py", "skills/refine/SKILL.md", "skills/verify/SKILL.md", "plugin/src/pacenotes/commands/seal.py"]
---
# Acceptance criteria are sealed at ready and resealed by the assistant unless what they check changes

**Why**: From the person's validation, a criterion changed keeps the issue unmerged until resealed, so criteria cannot be fitted to the diff unnoticed. The assistant reseals a change that keeps what the criteria check, and asks when one is removed, weakened or checks something else: the person's choice, to keep the work moving.

**Ruled out**: - Sealing when the pull request opens: criteria free until then. - `seal` never pre-approved: every rewording would stop the work. - The seal at the head of the body: the person chose the acceptance section. - Resealing on `check --ready`: a pre-approved side effect.
