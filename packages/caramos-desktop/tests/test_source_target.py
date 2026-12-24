"""`make source` builds the source package from this folder, so it refuses while dist/ holds built .deb files.

debian/source/options has no tar-ignore pattern for dist: an unanchored one would drop every folder named dist
anywhere in the tree. Each check runs `make -n` on a copy of the Makefile, so nothing is built.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[1]


def make_dry_run(folder: Path, target: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    # A `make test` above this one passes its flags and level down; the dry run must not inherit them.
    for name in ("MAKEFLAGS", "MFLAGS", "MAKELEVEL", "MAKEOVERRIDES"):
        env.pop(name, None)
    return subprocess.run(
        ["make", "-n", "--no-print-directory", "-C", str(folder), target],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


@unittest.skipUnless(shutil.which("make"), "make is not installed")
class SourceTargetTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-desktop-make-")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        shutil.copy(PACKAGE_DIR / "Makefile", self.folder / "Makefile")

    def test_refuses_with_dist(self) -> None:
        (self.folder / "dist").mkdir()
        result = make_dry_run(self.folder, "source")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("dist/", result.stderr)
        self.assertNotIn("dpkg-buildpackage", result.stdout)

    def test_builds_without_dist(self) -> None:
        result = make_dry_run(self.folder, "source")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("dpkg-buildpackage -S", result.stdout)

    def test_no_tar_ignore_pattern(self) -> None:
        options = PACKAGE_DIR / "debian/source/options"
        text = options.read_text(encoding="utf-8") if options.exists() else ""
        self.assertNotRegex(text, r"(?m)^\s*tar-ignore\s*=")


if __name__ == "__main__":
    unittest.main()
