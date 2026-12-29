from __future__ import annotations

import argparse
from pathlib import Path

from pacenotes import git
from pacenotes.host import Host


def run(args: argparse.Namespace, host: Host) -> int:
    print(git.fetched_base(host.settings().default_branch, Path.cwd()))
    return 0
