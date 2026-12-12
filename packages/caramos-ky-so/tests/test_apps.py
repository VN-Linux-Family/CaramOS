"""Each app's windows carry its .desktop file's icon and program name, so taskbars show the right icon (Xfce's showed
a blank one: GTK named the program "apps.py" and the windows had no icon)."""

from __future__ import annotations

import ast
import configparser
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APPS = ROOT / "usr/lib/python3/dist-packages/caramos_ky_so/ui/apps.py"


def constant(name: str) -> dict:
    """A module-level dict of apps.py, read without importing GTK."""

    for node in ast.parse(APPS.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(getattr(target, "id", "") == name for target in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} is not in apps.py")


class AppIconTests(unittest.TestCase):
    def test_icons_are_those_of_the_desktop_files(self):
        app_ids, icons = constant("APP_IDS"), constant("ICONS")
        self.assertEqual(set(app_ids), set(icons))
        for mode, app_id in app_ids.items():
            entry = configparser.ConfigParser(interpolation=None)
            entry.read(ROOT / f"usr/share/applications/{app_id}.desktop", encoding="utf-8")
            self.assertEqual(icons[mode], entry["Desktop Entry"]["Icon"], mode)

    def test_program_and_icon_are_set_before_the_app_runs(self):
        source = APPS.read_text(encoding="utf-8")
        main = source[source.index("def main("):]
        self.assertLess(main.index("GLib.set_prgname(APP_IDS[mode])"), main.index("App(mode).run("))
        self.assertLess(main.index("Gtk.Window.set_default_icon_name(ICONS[mode])"), main.index("App(mode).run("))


if __name__ == "__main__":
    unittest.main()
