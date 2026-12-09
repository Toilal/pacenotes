from __future__ import annotations

import argparse

from pacenotes import gh
from pacenotes.issues import Issue
from pacenotes.schema import STATUS_PREFIX, status_label


def run(args: argparse.Namespace) -> int:
    item = gh.run_json(
        ["issue", "view", str(args.number), "--json", "number,title,labels,url"],
        args.repo,
    )
    issue = Issue.from_gh(item)
    wanted = None if args.status == "none" else status_label(args.status)
    current = [label for label in issue.labels if label.startswith(STATUS_PREFIX)]
    remove = [label for label in current if label != wanted]
    add = wanted if wanted and wanted not in current else None
    if not add and not remove:
        print(f"#{issue.number} already {wanted or 'has no status'}.")
        return 0
    edit = ["issue", "edit", str(issue.number)]
    if add:
        edit += ["--add-label", add]
    if remove:
        edit += ["--remove-label", ",".join(remove)]
    try:
        gh.run(edit, args.repo)
    except gh.GhError as error:
        if add and "not found" in str(error).lower():
            raise gh.GhError(
                f"{error}\nThe repository lacks the label {add}: "
                "`pacenotes labels --apply` creates pacenotes' labels."
            ) from None
        raise
    was = ", ".join(current) if current else "no status"
    print(f"#{issue.number}: {wanted or 'no status'} (was {was})")
    return 0
