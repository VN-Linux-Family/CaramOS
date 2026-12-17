"""Owner (17/12): "làm lại tất cả icon của caramos để đồng bộ". Every CaramOS app in the menu has its own icon on
the same plate (assets/app-icons/make.py), installed by the package, never a theme's stock icon."""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
APPS = ROOT / "usr/share/applications"
ICONS = ROOT / "usr/share/icons/hicolor/scalable/apps"
INSTALL = (ROOT / "debian/install").read_text(encoding="utf-8")


class AppIconsTest(unittest.TestCase):
    def test_every_caramos_app_in_the_menu_has_its_own_icon_on_the_plate(self):
        shown = [d for d in sorted(APPS.glob("caramos-*.desktop")) if "NoDisplay=true" not in d.read_text(encoding="utf-8")]
        self.assertGreaterEqual(len(shown), 8)
        for d in shown:
            icon = re.search(r"^Icon=(.+)$", d.read_text(encoding="utf-8"), re.M).group(1)
            svg = ICONS / f"{icon}.svg"
            self.assertTrue(icon.startswith("caramos-") and svg.exists(), d.name)
            self.assertIn('rx="26"', svg.read_text(encoding="utf-8"), icon)  # the shared plate
            self.assertIn(f"usr/share/icons/hicolor/scalable/apps/{icon}.svg usr/share/icons/hicolor/scalable/apps/", INSTALL, icon)
