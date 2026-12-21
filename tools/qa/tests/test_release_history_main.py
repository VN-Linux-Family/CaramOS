"""Every RELEASE_HISTORY entry of main is still in the branch's generated release_history.py (branch only).

On caramos-1.7-packages, caramos-ota's RELEASE_HISTORY is generated from the release notes blocks of its changelog
(tools/release-history.py, TC-REL-05), while main keeps writing it by hand in release_metadata.py until 1.7.0. A merge
of main must turn each new hand-written entry into a notes block (docs/caramos-1.7-packages/README.md, "Nhánh"); this
test fails when an entry of main is missing or differs.

It reads main at the commit the branch last merged (git merge-base HEAD origin/main), not main's tip: a hotfix released
on main would otherwise turn every branch pull request red until the next merge. In the merge pull request itself the
base is the newly merged main, so a dropped entry fails there. Skipped without origin/main, failed in CI (the qa-tools
job checks out with fetch-depth 0). Removed in the 1.7.0 merge, with caramos-ota's
tests/test_release_history_hand_written.py and tests/data/release_history_hand_written.py.
"""

from __future__ import annotations

import ast
import os
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
DIST = "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota"
METADATA = f"{DIST}/release_metadata.py"
GENERATED = REPO / DIST / "release_history.py"


def git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, check=False)


def release_history(source: str, where: str) -> tuple:
    """The literal tuple assigned to RELEASE_HISTORY in a module's source."""

    for node in ast.parse(source).body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            target, value = node.target.id, node.value
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            target, value = node.targets[0].id, node.value
        else:
            continue
        if target == "RELEASE_HISTORY" and value is not None:
            return ast.literal_eval(value)
    raise AssertionError(f"{where} assigns no RELEASE_HISTORY tuple")


class MainEntriesKeptTests(unittest.TestCase):
    def test_main_entries_kept(self) -> None:
        if git("rev-parse", "--verify", "--quiet", "origin/main^{commit}").returncode != 0:
            message = "origin/main is not fetched (git fetch origin main)"
            if os.environ.get("CI"):
                raise AssertionError(f"{message}: the qa-tools job must check out with fetch-depth: 0")
            self.skipTest(message)
        base = git("merge-base", "HEAD", "origin/main")
        self.assertEqual(0, base.returncode, base.stderr)
        base_sha = base.stdout.strip()
        shown = git("show", f"{base_sha}:{METADATA}")
        self.assertEqual(0, shown.returncode, shown.stderr)
        main_entries = release_history(shown.stdout, f"{METADATA} at {base_sha[:8]}")
        branch_entries = release_history(GENERATED.read_text(encoding="utf-8"), str(GENERATED.relative_to(REPO)))
        self.assertTrue(main_entries)
        by_version = {entry[0]: entry for entry in branch_entries}
        for entry in main_entries:
            with self.subTest(version=entry[0]):
                hint = (f"main's RELEASE_HISTORY entry {entry[0]} (at {base_sha[:8]}) has no notes block in "
                        "packages/caramos-ota/debian/changelog")
                self.assertTrue(entry[0] in by_version, hint)
                self.assertEqual(entry, by_version[entry[0]], f"{entry[0]} differs from main's entry")


if __name__ == "__main__":
    unittest.main()
