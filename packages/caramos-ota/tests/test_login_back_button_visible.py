"""Migration 20261215100100_login_back_button_visible: the back button beside the login screen's list of desktop
sessions gets a dark square, so its white arrow shows on CaramOS's light wallpaper (ticket H-1269)."""

from __future__ import annotations

import importlib
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update.context import MigrationContext

migration = importlib.import_module("caramos_ota_update.migrations.20261215100100_login_back_button_visible.migration")
names = importlib.import_module("caramos_ota_update.migrations.20261210190000_login_names_readable.migration")
names_list = importlib.import_module("caramos_ota_update.migrations.20261213200100_login_list_readable.migration")

SELECTOR = "widget:not(.lightdm) > button.lightdm:not(.option-button):not(.toggle-button)"


class BackButtonTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "var/lib/lightdm"
        self.home.mkdir(parents=True)
        self.target = self.home / ".config/gtk-3.0/gtk.css"
        account = types.SimpleNamespace(pw_dir=str(self.home), pw_uid=os.getuid(), pw_gid=os.getgid())
        patcher = mock.patch.object(names, "pwd", types.SimpleNamespace(getpwnam=lambda name: account))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_replaces_the_file_of_the_earlier_login_migrations(self) -> None:
        names.run(MigrationContext())  # 1.5.4
        names_list.run(MigrationContext())  # 1.5.4.10
        migration.run(MigrationContext())
        self.assertEqual(migration.CSS, self.target.read_text(encoding="utf-8"))
        self.assertEqual(0o644, self.target.stat().st_mode & 0o777)
        context = MigrationContext()
        with mock.patch.object(context, "log") as log:
            migration.run(context)
        log.assert_called_once_with(f"{self.target} is already there")

    def test_a_new_install_runs_all_three_in_order(self) -> None:
        for step in (names, names_list, migration):
            step.run(MigrationContext())
        self.assertEqual(migration.CSS, self.target.read_text(encoding="utf-8"))

    def test_keeps_a_file_someone_else_wrote(self) -> None:
        self.target.parent.mkdir(parents=True)
        self.target.write_text("label { color: red; }\n", encoding="utf-8")
        migration.run(MigrationContext())
        self.assertEqual("label { color: red; }\n", self.target.read_text(encoding="utf-8"))

    def test_the_css(self) -> None:
        css = migration.CSS
        self.assertTrue(css.startswith(names.MARK), "recognised as CaramOS's by every login migration")
        self.assertTrue(css.startswith(names_list.CSS), "the readable names of 20261213200100 stay")
        rule = css[css.index(SELECTOR + " {"):]
        self.assertIn("background-image: none;", rule[:rule.index("}")])  # the theme's button gradient would cover it
        self.assertIn("background-color: rgba(0, 0, 0, 0.4);", rule[:rule.index("}")])
        self.assertIn(SELECTOR + ":hover {", css)
        self.assertEqual(css.count("{"), css.count("}"))
        self.assertNotIn("#main-window", css)  # slick-greeter 2.2.6 does not name its window yet

    def test_runs_on_both_editions_at_any_time(self) -> None:
        manifest = (Path(migration.__file__).parent / "manifest.json").read_text(encoding="utf-8")
        self.assertNotIn('"desktops"', manifest)
        self.assertIn('"unattended": "anytime"', manifest)


if __name__ == "__main__":
    unittest.main()
