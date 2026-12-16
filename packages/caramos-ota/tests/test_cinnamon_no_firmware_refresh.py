"""Migration 20261215150000_cinnamon_no_firmware_refresh: Cinnamon computers no longer start fwupd twice a day to
download the firmware list, as the Xfce edition does since migration 20261119100200."""

from __future__ import annotations

import importlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MIGRATION_ID = "20261215150000_cinnamon_no_firmware_refresh"
FOLDER = ROOT / "usr/lib/python3/dist-packages/caramos_ota_update/migrations" / MIGRATION_ID
migration = importlib.import_module(f"caramos_ota_update.migrations.{MIGRATION_ID}.migration")


class CinnamonNoFirmwareRefreshTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.units = self.root / "usr/lib/systemd/system"
        self.units.mkdir(parents=True)
        self.context = mock.Mock(dry_run=False)

    def tearDown(self) -> None:
        shutil.rmtree(self.root)

    def commands(self) -> list[list[str]]:
        return [list(call.args[0]) for call in self.context.run_command.call_args_list]

    def test_only_on_cinnamon_and_while_people_work(self) -> None:
        manifest = json.loads((FOLDER / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(["cinnamon"], manifest["desktops"])
        self.assertEqual("anytime", manifest["unattended"])

    def test_timer_disabled_and_stopped(self) -> None:
        (self.units / "fwupd-refresh.timer").write_text("[Unit]\n", encoding="utf-8")
        migration.run(self.context, unit_dirs=(self.units,), running=True)
        self.context.ensure_service_disabled.assert_called_once_with("fwupd-refresh.timer")
        self.assertEqual([["systemctl", "stop", "--no-block", "fwupd-refresh.timer"]], self.commands())

    def test_iso_build_only_disables(self) -> None:
        # In the ISO build's chroot (no systemd running), nothing is stopped.
        (self.units / "fwupd-refresh.timer").write_text("[Unit]\n", encoding="utf-8")
        migration.run(self.context, unit_dirs=(self.units,), running=False)
        self.context.ensure_service_disabled.assert_called_once_with("fwupd-refresh.timer")
        self.assertEqual([], self.commands())

    def test_not_installed(self) -> None:
        migration.run(self.context, unit_dirs=(self.units,), running=True)
        self.context.ensure_service_disabled.assert_not_called()
        self.assertEqual([], self.commands())
        self.context.log.assert_called_once_with("fwupd-refresh.timer is not installed")


if __name__ == "__main__":
    unittest.main()
