"""Static packaging checks for OTA launcher branding."""

from __future__ import annotations

import struct
import unittest
import xml.etree.ElementTree as ElementTree
from pathlib import Path

ROOT = Path(__file__).parents[1]
ICON = ROOT / "usr/share/pixmaps/caramos-logo.png"


class NotifierPackagingTests(unittest.TestCase):
    def test_launchers_use_the_update_center_icon(self) -> None:
        """The Update Center's own icon (owner 11/12): the CaramOS logo itself stays the Start button's."""

        for path in (
            ROOT / "usr/share/applications/caramos-update-center.desktop",
            ROOT / "etc/xdg/autostart/caramos-ota-notifier.desktop",
        ):
            with self.subTest(path=path):
                source = path.read_text(encoding="utf-8")
                self.assertIn("\nIcon=caramos-update-center\n", f"\n{source}")
                self.assertNotIn("Icon=system-software-update", source)

    def test_package_installs_the_update_center_icon(self) -> None:
        install = (ROOT / "debian/install").read_text(encoding="utf-8")
        for size in (16, 24, 32, 48, 64, 128, 256, 512):   # hicolor PNGs (test_app_icons checks the pictures)
            icon = f"usr/share/icons/hicolor/{size}x{size}/apps/caramos-update-center.png"
            self.assertIn(f"{icon} usr/share/icons/hicolor/{size}x{size}/apps/\n", install)
            self.assertTrue((ROOT / icon).is_file(), icon)

    def test_package_installs_icon_for_pixmaps_and_hicolor(self) -> None:
        install = (ROOT / "debian/install").read_text(encoding="utf-8")
        self.assertIn("usr/share/pixmaps/caramos-logo.png usr/share/pixmaps/", install)
        self.assertIn("usr/share/pixmaps/caramos-logo.png usr/share/icons/hicolor/512x512/apps/", install)

    def test_icon_is_512_pixel_png(self) -> None:
        data = ICON.read_bytes()
        self.assertEqual(b"\x89PNG\r\n\x1a\n", data[:8])
        width, height = struct.unpack(">II", data[16:24])
        self.assertEqual((512, 512), (width, height))

    def test_the_button_of_the_update_source(self) -> None:
        """Plan 4b Task 9: its own polkit action, an administrator's password, active sessions only; the helper and
        the copy of the source in the package."""

        policy = ElementTree.parse(ROOT / "usr/share/polkit-1/actions/net.vietnamlinuxfamily.caramos-ota.policy")
        action = policy.find("action[@id='net.vietnamlinuxfamily.caramos-ota.enable-source']")
        self.assertIsNotNone(action)
        self.assertEqual({"allow_any": "no", "allow_inactive": "no", "allow_active": "auth_admin"},
                         {item.tag: item.text for item in action.find("defaults")})
        annotations = {item.get("key"): item.text for item in action.findall("annotate")}
        helper = "/usr/share/caramos-ota/source/caramos-enable-source-helper"
        self.assertEqual({"org.freedesktop.policykit.exec.path": helper}, annotations)
        self.assertTrue((ROOT / helper.lstrip("/")).is_file())
        install = (ROOT / "debian/install").read_text(encoding="utf-8")
        self.assertIn("\nusr/share/caramos-ota/source usr/share/caramos-ota/\n", install)
        # Only the helper in the source tree: the copy of the source is made by debian/rules, never by hand.
        folder = (ROOT / helper.lstrip("/")).parent
        self.assertEqual(["caramos-enable-source-helper"], sorted(path.name for path in folder.iterdir()))
        rules = (ROOT / "debian/rules").read_text(encoding="utf-8")
        recipe = rules.split("override_dh_install:\n", 1)[1].split("\n\n", 1)[0]
        self.assertEqual(["\tchmod 0644 debian/install", "\tdh_install",
                          "\tinstall -D -m 0644 etc/apt/sources.list.d/caramos-ppa.sources "
                          "debian/caramos-ota/usr/share/caramos-ota/source/caramos-ppa.sources",
                          "\tsuite='$(SUITE)'; test -n \"$$suite\" && "
                          "sed -i \"s/^Suites: .*/Suites: $$suite/\" $(PPA_SOURCES)",
                          "\ttrial='$(TRIAL)'; if [ -n \"$$trial\" ]; then "
                          "sed -i 's|/caram-os/ubuntu$$|/caram-os-test/ubuntu|' $(PPA_SOURCES); \\",
                          "\t\tgrep -q '/caram-os-test/ubuntu$$' $(PPA_SOURCES) && "
                          "echo \"$$trial\" > debian/caramos-ota/usr/share/caramos-ota/trial; fi",
                          "\tif [ grub-common != '$(GRUB_UNIT)' ]; then mv $(UNITS)/grub-common.service.d "
                          "'$(UNITS)/$(GRUB_UNIT).service.d'; fi",
                          "\tif [ -d 'series/$(SUITE)' ]; then cp -r 'series/$(SUITE)/usr' debian/caramos-ota/; fi",
                          "\tif [ -d 'series/$(SUITE)/append' ]; then cd 'series/$(SUITE)/append' && find . -type f -exec "
                          "sh -c 'cat \"$$1\" >> \"$(CURDIR)/debian/caramos-ota/$$1\"' - {} \\;; fi",
                          "\t./tools/series-translations.sh 'series/$(SUITE)' debian/caramos-ota",
                          "\t! find debian/caramos-ota \\( -name __pycache__ -o -name '*.pyc' \\) -print | grep ."],
                         recipe.splitlines())


if __name__ == "__main__":
    unittest.main()
