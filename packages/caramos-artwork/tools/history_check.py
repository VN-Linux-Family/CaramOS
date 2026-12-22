#!/usr/bin/env python3
"""A line of debian/content-history that is on the base branch stays as it is: its version may be on a PPA already, and
the same number with another content would reach only the machines that do not have the first one.

  history_check.py REF   exit 1 when a line of REF's debian/content-history changed, moved or went away

New lines go at the end. REF is a commit: artwork.yml gives the base branch before the change, HEAD^1 on a pull
request and the commit before the push on a push. Only REF's tree is read, so a shallow fetch of it is enough.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[1]
HISTORY = "debian/content-history"


def changed_lines(package: Path, ref: str) -> list[str]:
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=package, check=True, capture_output=True, text=True).stdout

    if not git("ls-tree", "--name-only", ref, "--", HISTORY):
        return []
    before = git("show", f"{ref}:./{HISTORY}").splitlines()
    now = (package / HISTORY).read_text(encoding="utf-8").splitlines()
    return [line for number, line in enumerate(before) if now[number : number + 1] != [line]]


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1].startswith("-"):
        print(__doc__, file=sys.stderr)
        return 2
    try:
        changed = changed_lines(PACKAGE_DIR, sys.argv[1])
    except subprocess.CalledProcessError as error:
        print(f"history_check.py: {error.stderr.strip()}", file=sys.stderr)
        return 2
    for line in changed:
        print(f"{HISTORY}: `{line}` is on {sys.argv[1]} and must stay; give changed content the next number")
    return 1 if changed else 0


if __name__ == "__main__":
    raise SystemExit(main())
