"""Migration 20261213200100_login_list_readable: the login screen's names that are not selected become dark text
(slick-greeter fades them on CaramOS's light wallpaper), in the greeter account's GTK user CSS."""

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

migration = importlib.import_module("caramos_ota_update.migrations.20261213200100_login_list_readable.migration")
names = importlib.import_module("caramos_ota_update.migrations.20261210190000_login_names_readable.migration")


class LoginListTests(unittest.TestCase):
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

    def test_replaces_the_shadow_only_file_of_1_5_4(self) -> None:
        names.run(MigrationContext())  # what 20261210190000 left on a 1.5.4 computer
        migration.run(MigrationContext())
        self.assertEqual(migration.CSS, self.target.read_text(encoding="utf-8"))
        self.assertEqual(0o644, self.target.stat().st_mode & 0o777)
        context = MigrationContext()
        with mock.patch.object(context, "log") as log:
            migration.run(context)
        log.assert_called_once_with(f"{self.target} is already there")

    def test_a_new_install_runs_both_in_order(self) -> None:
        names.run(MigrationContext())
        migration.run(MigrationContext())
        self.assertEqual(migration.CSS, self.target.read_text(encoding="utf-8"))

    def test_keeps_a_file_someone_else_wrote(self) -> None:
        self.target.parent.mkdir(parents=True)
        self.target.write_text("label { color: red; }\n", encoding="utf-8")
        migration.run(MigrationContext())
        self.assertEqual("label { color: red; }\n", self.target.read_text(encoding="utf-8"))

    def test_the_css(self) -> None:
        css = migration.CSS
        self.assertTrue(css.startswith(names.MARK), "recognised as CaramOS's by both migrations")
        self.assertIn(names.CSS[names.CSS.index(".lightdm label {"):], css, "the shadow of 20261210190000 stays")
        # Rows not selected: PromptBox > fixed > event box > grid > grid > label. The selected row has no event box.
        rule = css[css.index(".lightdm > widget > widget > grid > grid > label {"):]
        self.assertIn("color: rgba(0, 0, 0, 0.8);", rule)
        self.assertNotIn(".lightdm > widget > grid > grid > label", css)
        blurs = [int(b) for b in re.findall(r"(\d+)px", rule[rule.index("text-shadow:"):rule.index(";", rule.index("text-shadow:"))])]
        self.assertLessEqual(max(blurs), 2)  # a wider shadow is cut off in a box around each name
        self.assertEqual(css.count("{"), css.count("}"))

    def test_runs_on_both_editions_at_any_time(self) -> None:
        manifest = (Path(migration.__file__).parent / "manifest.json").read_text(encoding="utf-8")
        self.assertNotIn('"desktops"', manifest)
        self.assertIn('"unattended": "anytime"', manifest)


if __name__ == "__main__":
    unittest.main()
