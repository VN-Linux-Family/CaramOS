"""Migration 20261210190000_login_names_readable: a dark shadow under the login screen's names (slick-greeter draws
them white, and the accounts not selected stand on CaramOS's light wallpaper), in the greeter account's GTK user CSS."""

from __future__ import annotations

import importlib
import os
import re
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update.context import MigrationContext

MIGRATION_ID = "20261210190000_login_names_readable"
migration = importlib.import_module(f"caramos_ota_update.migrations.{MIGRATION_ID}.migration")
ROOT = Path(__file__).resolve().parents[1]
XFCE_DESKTOP_CSS = ROOT / "usr/share/caramos-ota/xfce/panel-islands.css"


class LoginNamesTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "var/lib/lightdm"
        self.home.mkdir(parents=True)
        self.target = self.home / ".config/gtk-3.0/gtk.css"
        account = types.SimpleNamespace(pw_dir=str(self.home), pw_uid=os.getuid(), pw_gid=os.getgid())
        self.accounts = {"lightdm": account}

        def getpwnam(name: str):
            if name not in self.accounts:
                raise KeyError(name)
            return self.accounts[name]

        patcher = mock.patch.object(migration, "pwd", types.SimpleNamespace(getpwnam=getpwnam))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_writes_the_shadow_for_the_greeter(self) -> None:
        migration.run(MigrationContext())
        self.assertEqual(migration.CSS, self.target.read_text(encoding="utf-8"))
        self.assertEqual(0o644, self.target.stat().st_mode & 0o777)
        self.assertEqual(0o700, (self.home / ".config").stat().st_mode & 0o777)
        self.assertEqual([], list(self.target.parent.glob(".gtk.css.*")))

    def test_only_slick_greeters_widgets_and_a_shadow_within_2_px(self) -> None:
        rule = migration.CSS[migration.CSS.index(".lightdm label {"):]
        self.assertIn("text-shadow:", rule)
        blurs = [int(b) for b in re.findall(r"(\d+)px", rule[rule.index("text-shadow:"):rule.index(";")])]
        self.assertLessEqual(max(blurs), 2)  # a wider shadow is cut off in a box around each name
        self.assertNotIn("color:", rule.replace("text-shadow", ""))

    def test_keeps_a_file_someone_else_wrote_and_links(self) -> None:
        self.target.parent.mkdir(parents=True)
        self.target.write_text("label { color: red; }\n", encoding="utf-8")
        migration.run(MigrationContext())
        self.assertEqual("label { color: red; }\n", self.target.read_text(encoding="utf-8"))
        self.target.unlink()
        elsewhere = self.home.parent / "elsewhere.css"
        elsewhere.write_text("x", encoding="utf-8")
        self.target.symlink_to(elsewhere)
        migration.run(MigrationContext())
        self.assertEqual("x", elsewhere.read_text(encoding="utf-8"))

    def test_an_older_caramos_file_is_replaced_and_a_second_run_is_quiet(self) -> None:
        self.target.parent.mkdir(parents=True)
        self.target.write_text(migration.MARK + " older */\n.lightdm label { text-shadow: none; }\n", encoding="utf-8")
        migration.run(MigrationContext())
        self.assertEqual(migration.CSS, self.target.read_text(encoding="utf-8"))
        context = MigrationContext()
        with mock.patch.object(context, "log") as log:
            migration.run(context)
        log.assert_called_once_with(f"{self.target} is already there")

    def test_no_greeter_account_or_a_linked_config_folder(self) -> None:
        del self.accounts["lightdm"]
        migration.run(MigrationContext())
        self.assertFalse(self.target.exists())
        self.accounts["lightdm"] = types.SimpleNamespace(pw_dir=str(self.home), pw_uid=os.getuid(), pw_gid=os.getgid())
        outside = self.home.parent / "outside"
        outside.mkdir()
        (self.home / ".config").symlink_to(outside)
        migration.run(MigrationContext())
        self.assertEqual([], list(outside.iterdir()))

    def test_a_dry_run_writes_nothing(self) -> None:
        migration.run(MigrationContext(dry_run=True))
        self.assertFalse((self.home / ".config").exists())

    def test_runs_on_both_editions_at_any_time(self) -> None:
        manifest = (Path(migration.__file__).parent / "manifest.json").read_text(encoding="utf-8")
        self.assertNotIn('"desktops"', manifest)
        self.assertIn('"unattended": "anytime"', manifest)


if __name__ == "__main__":
    unittest.main()
