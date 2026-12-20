"""Every path in a maintainer script goes through $DPKG_ROOT (MS-19, design 4.2)."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

from dpkg_root_lint import find_unrooted_paths

TESTS = Path(__file__).resolve().parent
LINT = TESTS / "dpkg_root_lint.py"
DEBIAN = TESTS.parent / "debian"


class FindUnrootedPathsTests(unittest.TestCase):
    def test_plain_paths_are_found(self) -> None:
        self.assertEqual(find_unrooted_paths("cp /etc/a /etc/b\n"), [(1, "/etc/a"), (1, "/etc/b")])

    def test_rooted_paths_pass(self) -> None:
        self.assertEqual(find_unrooted_paths('cp "$DPKG_ROOT/etc/a" "${DPKG_ROOT}/etc/b"\n'), [])

    def test_comments_are_ignored(self) -> None:
        self.assertEqual(find_unrooted_paths("# see /etc/a\n"), [])

    def test_dpkg_divert_arguments_are_ignored(self) -> None:
        script = (
            "dpkg-divert --package caramos-branding --rename --divert /usr/lib/os-release.distrib "
            "--add /usr/lib/os-release\n"
        )
        self.assertEqual(find_unrooted_paths(script), [])


class PackageScriptsTests(unittest.TestCase):
    def test_package_scripts_are_clean(self) -> None:
        result = subprocess.run(
            [sys.executable, str(LINT), str(DEBIAN)], capture_output=True, text=True, check=False
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
