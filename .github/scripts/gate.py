#!/usr/bin/env python3
"""The `gate` job: fails unless each job it needs succeeded, or was skipped as its
`if` says it is.

GitHub counts a skipped job as successful, a required one too, and skips a job
whose needs failed: requiring this one requires them all.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Mapping
from typing import Any


def runs(job: str, event: str, base_ref: str, from_fork: bool) -> bool:
    """Whether the job's `if` lets it run for this event."""
    release = event == "pull_request" and base_ref == "main"
    if job == "main-guard":
        return release
    # A branch of this repository is checked by its pushes, not again by its pull
    # request, the release's aside.
    return event == "push" or release or (event == "pull_request" and from_fork)


def failures(
    needs: Mapping[str, Mapping[str, Any]], event: str, base_ref: str, from_fork: bool
) -> list[str]:
    found = []
    for job, outcome in sorted(needs.items()):
        result = outcome["result"]
        if result == "success":
            continue
        if result == "skipped" and not runs(job, event, base_ref, from_fork):
            continue
        found.append(f"{job}: {result}")
    return found


def main() -> int:
    found = failures(
        json.loads(os.environ["NEEDS"]),
        os.environ["EVENT_NAME"],
        os.environ.get("BASE_REF", ""),
        os.environ.get("FROM_FORK") == "true",
    )
    for failure in found:
        print(f"::error::{failure}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
