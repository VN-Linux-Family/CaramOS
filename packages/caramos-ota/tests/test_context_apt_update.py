"""MigrationContext.apt_update: one software source that does not work must not stop the migrations.

Seen on a computer installed from the 1.0.12 ISO with a third-party PPA that answers 404: apt-get update ended with 100,
migration 20260808090000 failed there, and the computer stayed at 1.0.12 at every later try.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "usr/lib/python3/dist-packages"))

from caramos_ota_update.context import MigrationContext, MigrationContextError  # noqa: E402

APT_GET = """#!/bin/sh
echo "$*" >> "$APT_CALLS"
case "$*" in
  update) echo "E: Failed to fetch https://ppa.example/dists/noble/Packages  404  Not Found" >&2; exit "$UPDATE" ;;
  *) exit "$INSTALL" ;;
esac
"""


class AptUpdateTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.calls = Path(folder.name) / "calls"
        program = Path(folder.name) / "apt-get"
        program.write_text(APT_GET, encoding="utf-8")
        program.chmod(0o755)
        self.environ = {"PATH": f"{folder.name}:{os.environ['PATH']}", "APT_CALLS": str(self.calls)}
        self.said: list[str] = []

    def replace(self, update: int, install: int) -> None:
        context = MigrationContext()
        environ = self.environ | {"UPDATE": str(update), "INSTALL": str(install)}
        with mock.patch.dict(os.environ, environ), mock.patch.object(MigrationContext, "log",
                                                                     lambda _self, message: self.said.append(message)):
            context.apt_update()
            context.apt_replace(install=["power-profiles-daemon"], remove=["tlp"])

    def test_a_broken_source_does_not_stop_the_migration(self) -> None:
        self.replace(update=100, install=0)
        self.assertEqual(len(self.calls.read_text(encoding="utf-8").splitlines()), 2)
        self.assertIn("404", "\n".join(self.said))

    def test_a_package_that_is_not_to_be_had_still_does(self) -> None:
        with self.assertRaises(MigrationContextError):
            self.replace(update=100, install=100)

    def test_nothing_said_when_all_is_well(self) -> None:
        self.replace(update=0, install=0)
        self.assertNotIn("going on", "\n".join(self.said))


if __name__ == "__main__":
    unittest.main()
