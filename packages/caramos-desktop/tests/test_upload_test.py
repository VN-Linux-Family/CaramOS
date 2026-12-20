"""`make upload-test` uploads to the test PPA only, never to the PPA every machine reads (PKG-08, qa 2.7).

Every check runs `make -n`: make prints the recipe without running it, so nothing is built, signed or uploaded.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import unittest
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[1]
TEST_PPA = "ppa:vietnamlinuxfamily/caram-os-test"
REAL_PPA = "ppa:vietnamlinuxfamily/caram-os"
# The real PPA's name, not followed by "-test".
REAL_PPA_RE = re.compile(re.escape(REAL_PPA) + r"(?!-test)")
NO_MAKE = "make is not installed"


def make_dry_run(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    run_env = dict(os.environ if env is None else env)
    # A `make test` above this one passes its flags and level down; the dry run must not inherit them.
    for name in ("MAKEFLAGS", "MFLAGS", "MAKELEVEL", "MAKEOVERRIDES"):
        run_env.pop(name, None)
    return subprocess.run(
        ["make", "-n", "--no-print-directory", "-C", str(PACKAGE_DIR), "upload-test", *args],
        capture_output=True,
        text=True,
        env=run_env,
        check=False,
    )


def dput_arguments(output: str) -> list[list[str]]:
    """The arguments of every dput command in the printed recipe."""
    found = []
    for line in output.splitlines():
        if "dput" not in line:
            continue
        words = shlex.split(line.rstrip("\\"))
        if "dput" in words:
            found.append(words[words.index("dput") + 1 :])
    return found


@unittest.skipUnless(shutil.which("make"), NO_MAKE)
class UploadTestTests(unittest.TestCase):
    def assert_refused(self, *args: str) -> None:
        result = make_dry_run(*args)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("N=", result.stderr)
        self.assertNotIn("dput", result.stdout)

    def assert_test_ppa_only(self, result: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual(result.returncode, 0, result.stderr)
        uploads = dput_arguments(result.stdout)
        self.assertEqual(len(uploads), 1, result.stdout)
        # dput <host> <changes>: the host is the PPA.
        self.assertEqual(len(uploads[0]), 2, uploads[0])
        self.assertEqual(uploads[0][0], TEST_PPA)
        for line in result.stdout.splitlines():
            self.assertNotIn(REAL_PPA + " ", line)
            self.assertIsNone(REAL_PPA_RE.search(line), line)

    def test_refuses_without_n(self) -> None:
        self.assert_refused()

    def test_refuses_n_not_a_positive_integer(self) -> None:
        for value in ("", "0", "abc", "-1", "1a", "1 2", "01"):
            with self.subTest(N=value):
                self.assert_refused(f"N={value}")

    def test_uploads_to_test_ppa(self) -> None:
        result = make_dry_run("N=1")
        self.assert_test_ppa_only(result)
        self.assertIn("~test1-0caramos1", result.stdout)

    def test_ppa_variable_is_ignored(self) -> None:
        env = dict(os.environ, PPA=REAL_PPA)
        self.assert_test_ppa_only(make_dry_run("N=1", env=env))
        self.assert_test_ppa_only(make_dry_run("N=1", f"PPA={REAL_PPA}", env=env))


if __name__ == "__main__":
    unittest.main()
