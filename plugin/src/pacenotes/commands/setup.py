from __future__ import annotations

import argparse

from pacenotes.commands import adopt, labels, templates


def run(args: argparse.Namespace) -> int:
    print("Labels")
    pending = labels.step(args.repo, args.apply)
    print("\nIssue templates")
    pending += templates.step(args.lang, args.apply, args.force, args.commit)
    if not args.apply or args.adopt:
        print("\nOpen issues")
        pending += adopt.step(args.repo, args.lang, None, [], args.apply)
    if not args.apply and pending:
        print(
            "\nRun again with --apply to create the labels and write the templates, "
            "and --adopt to rewrite the open issues (+) on their template too."
        )
    return 0
