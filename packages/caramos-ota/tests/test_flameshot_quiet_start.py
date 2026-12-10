"""Flameshot starts without its English greeting (migration 20261210110000_flameshot_quiet_start)."""

from __future__ import annotations

import configparser
import importlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

migration = importlib.import_module("caramos_ota_update.migrations.20261210110000_flameshot_quiet_start.migration")


class RunTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "etc/xdg/flameshot/flameshot.ini"

    def context(self, dry_run: bool = False) -> mock.Mock:
        return mock.Mock(dry_run=dry_run)

    def test_writes_the_default_that_qt_reads(self) -> None:
        migration.run(self.context(), self.path)
        ini = configparser.ConfigParser()
        ini.read(self.path, encoding="utf-8")
        self.assertEqual("false", ini["General"]["showStartupLaunchMessage"])
        self.assertEqual(0o644, self.path.stat().st_mode & 0o777)

    def test_a_file_already_there_stays(self) -> None:
        self.path.parent.mkdir(parents=True)
        self.path.write_text("[General]\nshowStartupLaunchMessage=true\n", encoding="utf-8")
        migration.run(self.context(), self.path)
        self.assertIn("=true", self.path.read_text(encoding="utf-8"))

    def test_dry_run_writes_nothing(self) -> None:
        migration.run(self.context(dry_run=True), self.path)
        self.assertFalse(self.path.exists())

    def test_again_changes_nothing(self) -> None:
        migration.run(self.context(), self.path)
        first = self.path.read_text(encoding="utf-8")
        migration.run(self.context(), self.path)
        self.assertEqual(first, self.path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
