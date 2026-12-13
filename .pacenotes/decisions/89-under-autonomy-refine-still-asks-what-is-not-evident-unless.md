---
issue: 89
date: 2026-12-13
paths: ["skills/refine/SKILL.md", "skills/autopilot/SKILL.md"]
---
# Under autonomy, refine still asks what is not evident, unless the user's configuration says autonomy

**Why**: Under the autopilot, `refine` took every recommended answer: on #82 it went against the issue's own recommendation without asking. So the `autonomy` argument the autopilot gives still asks a decision that is not evident, and the user's own `autonomy: true`, read only from the personal files, asks nothing, for a run left unattended.

**Ruled out**: - The autopilot deciding what to ask: a refinement would ask differently by where it runs. - `autonomy` asking nothing in `refine`, as before. - A new key to turn the questions off: `autonomy: true` says it already.
