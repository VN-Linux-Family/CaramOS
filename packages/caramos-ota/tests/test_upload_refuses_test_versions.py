"""`make upload` never sends a test build (a ~ in the version) to the main PPA (round-5 review B1).

A test build such as 1.7.0~test1 sorts above every 1.5.x/1.6.x version, so once it is on the main PPA almost every
machine takes it at the daily check and it cannot be taken back. The recipe refuses before it signs or uploads.

The tests run the real recipe on a temporary copy of the Makefile. dput, debsign and gpg are stand-ins that only
record their arguments: nothing is signed, uploaded or sent to Launchpad.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

MAKEFILE = Path(__file__).resolve().parents[1] / "Makefile"
MAIN_PPA = "ppa:vietnamlinuxfamily/caram-os"
TEST_VERSION = "1.6.0.1~test1-0caramos1"
RELEASED = "1.6.0.1-0caramos1"


def changes_text(version: str) -> str:
    return f"Format: 1.8\nSource: caramos-ota\nVersion: {version}\nDistribution: noble\n"


@unittest.skipUnless(shutil.which("make"), "make is not installed")
@unittest.skipUnless(shutil.which("dpkg-parsechangelog"), "dpkg-parsechangelog is not installed (dpkg-dev)")
class UploadRefusesTestVersionsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="caramos-ota-upload-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.pkg = self.tmp / "pkg"
        (self.pkg / "debian").mkdir(parents=True)
        shutil.copy(MAKEFILE, self.pkg / "Makefile")
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.calls = self.tmp / "calls.log"
        self.calls.touch()
        for name in ("dput", "debsign", "gpg"):
            stub = self.bin / name
            stub.write_text(f'#!/bin/sh\necho "{name} $*" >> "{self.calls}"\nexit 1\n' if name == "gpg"
                            else f'#!/bin/sh\necho "{name} $*" >> "{self.calls}"\n')
            stub.chmod(stub.stat().st_mode | stat.S_IXUSR)

    def upload(self, changelog_version: str, changes_version: str, *args: str) -> subprocess.CompletedProcess[str]:
        (self.pkg / "debian" / "changelog").write_text(
            f"caramos-ota ({changelog_version}) noble; urgency=medium\n\n  * Test.\n\n"
            " -- Test <test@example.invalid>  Mon, 21 Dec 2026 10:00:00 +0000\n"
        )
        changes = self.tmp / f"caramos-ota_{changelog_version}_source.changes"
        changes.write_text(changes_text(changes_version))
        env = {
            "PATH": f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}",
            "HOME": "/sbuild-nonexistent",
            "LC_ALL": "C.UTF-8",
        }
        return subprocess.run(
            ["make", "--no-print-directory", "-C", str(self.pkg), "upload", *args],
            capture_output=True, text=True, env=env, check=False,
        )

    def assert_refused(self, result: subprocess.CompletedProcess[str]) -> None:
        # The recipe exits 1; make itself then exits 2 and prints "Error 1".
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("upload] Error 1", result.stderr)

    def recorded(self) -> list[str]:
        return self.calls.read_text().splitlines()

    def test_tilde_in_changelog_is_refused(self) -> None:
        result = self.upload(TEST_VERSION, TEST_VERSION)
        self.assert_refused(result)
        self.assertIn(
            f"Error: caramos-ota {TEST_VERSION} is a test build (it has a ~): test builds never go to {MAIN_PPA}.",
            result.stderr,
        )
        self.assertEqual(self.recorded(), [])

    def test_changes_file_that_differs_is_refused(self) -> None:
        result = self.upload(RELEASED, TEST_VERSION)
        self.assert_refused(result)
        self.assertIn(
            f"Error: the .changes file says Version: {TEST_VERSION}, the changelog says {RELEASED}. Run: make source",
            result.stderr,
        )
        self.assertEqual(self.recorded(), [])

    def test_changes_file_with_tilde_alone_is_refused(self) -> None:
        # Same name, so the file is found, but its own Version: field has a ~.
        result = self.upload(RELEASED, "1.6.0.1~rc1-0caramos1")
        self.assert_refused(result)
        self.assertEqual(self.recorded(), [])

    def test_release_version_is_uploaded(self) -> None:
        result = self.upload(RELEASED, RELEASED)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        changes = f"../caramos-ota_{RELEASED}_source.changes"
        uploads = [line for line in self.recorded() if line.startswith("dput ")]
        self.assertEqual(uploads, [f"dput {MAIN_PPA} {changes}"])

    def test_other_ppa_is_refused_and_named(self) -> None:
        result = self.upload(TEST_VERSION, TEST_VERSION, "PPA=ppa:someone/other")
        self.assert_refused(result)
        self.assertIn("test builds never go to ppa:someone/other.", result.stderr)
        self.assertEqual(self.recorded(), [])


if __name__ == "__main__":
    unittest.main()
