"""Static checks for fresh ISO taskbar pins and Desktop cleanup."""

from __future__ import annotations

import json
import unittest

import iso_1x

# CaramOS 1.3.0 preinstalls no Chrome, WPS or Zalo (the App Center installs them): new users get the
# preinstalled browser, Files, the App Center and Settings. Cinnamon reads the schema default; the dconf
# copy is kept in step with it. These are the last 1.x ISO's files; since 1.7.0 caramos-settings-cinnamon
# ships the defaults (its own tests).
TARGET_IDS = (
    "firefox.desktop",
    "nemo.desktop",
    "caramos-app-center.desktop",
    "cinnamon-settings.desktop",
)


class TaskbarDesktopDefaultsStaticTests(unittest.TestCase):
    def test_fresh_iso_defaults_include_required_taskbar_pins(self) -> None:
        source = (iso_1x.COMMON / "etc/dconf/db/local.d/00-caramos-theme").read_text(encoding="utf-8")
        for desktop_id in TARGET_IDS:
            self.assertIn(desktop_id, source)

    def test_grouped_window_list_schema_has_required_pins(self) -> None:
        schema_path = iso_1x.COMMON / "usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/settings-schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        self.assertEqual(list(TARGET_IDS), schema["pinned-apps"]["default"])

    def test_fresh_iso_does_not_seed_stock_desktop_shortcuts(self) -> None:
        desktop = iso_1x.COMMON / "etc/skel/Desktop"
        for filename in (
            "wps-office-prometheus.desktop",
            "zalo.desktop",
            "mintinstall.desktop",
        ):
            self.assertFalse((desktop / filename).exists())

    def test_fresh_iso_installs_no_zalo(self) -> None:
        # Without hook 0300's launcher, migration 20261005110000 finds no Zalo and downloads none.
        for path in (
            iso_1x.COMMON / "etc/dconf/db/local.d/00-caramos-theme",
            iso_1x.COMMON / "etc/dconf/db/local.d/01-caramos-task17-panel",
        ):
            self.assertNotIn("zalo.desktop", path.read_text(encoding="utf-8"))

if __name__ == "__main__":
    unittest.main()
