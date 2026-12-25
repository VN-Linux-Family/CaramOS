"""After a purge of caramos-settings-common no account keeps an icon on its desktop that starts nothing (S4 of gate 14's
review of 1.7.0): debian/caramos-settings-common.d/60-launcher.postrm. The accounts and runuser are the test's own, as
in test_xfce_removal.py.
"""

from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

import test_xfce_removal
from harness import debs, ota_deb, require_tools

PACKAGE = "caramos-settings-common"
NAME = "caramos-app-center.desktop"
SHIPPED = (Path(__file__).resolve().parents[1] / f"payload/{PACKAGE}/etc/skel/Desktop/{NAME}").read_text(encoding="utf-8")
STATUS = """
Package: caramos-app-center
Status: {}
Maintainer: test
Architecture: all
Version: 1.4.3
Description: test
"""


class LauncherRemovalTests(test_xfce_removal.RemovalCase):
    @classmethod
    def setUpClass(cls) -> None:
        require_tools("dpkg-deb", "fakeroot")
        cls.deb = next(deb for deb in debs() if deb.name.startswith(f"{PACKAGE}_"))

    def setUp(self) -> None:
        super().setUp()
        self.root.extract(ota_deb())  # its helper, which the postinst runs

    def purge(self, app_center: str = "") -> subprocess.CompletedProcess[str]:
        self.root.install(self.deb)
        if app_center:
            with (self.root.admindir / "status").open("a", encoding="utf-8") as status:
                status.write(STATUS.format(app_center if " " in app_center else f"{app_center} ok installed"))
        result = self.root.purge(PACKAGE)
        self.assertEqual(self.root.status(PACKAGE), "")
        return result

    def test_the_icon_goes_from_every_desktop(self) -> None:
        lan = self.account("lan", 1001, {f"Desktop/{NAME}": SHIPPED, "Desktop/bai tap.txt": "1\n"})
        folders = 'XDG_DESKTOP_DIR="$HOME/Màn hình nền"\nXDG_MUSIC_DIR="$HOME/Nhạc"\n'
        mai = self.account("mai", 1002, {".config/user-dirs.dirs": folders, f"Màn hình nền/{NAME}": SHIPPED})
        tam = self.account("tam", 1003, {})
        result = self.purge()
        self.assertEqual(self.files(lan), {"Desktop/bai tap.txt": "1\n"})
        self.assertEqual(self.files(mai), {".config/user-dirs.dirs": folders})
        self.assertEqual(self.files(tam), {})
        self.assertEqual(self.asked_for(), ["lan", "mai", "tam"])
        self.assertIn("launcher: the App Center's icon is off the desktop of lan", result.stdout)
        self.assertNotIn("desktop of tam", result.stdout)

    def test_a_launcher_of_the_persons_own_stays(self) -> None:
        own = "[Desktop Entry]\nName=Kho\nExec=/home/lan/kho.sh\n[Desktop Action a]\nExec=/usr/bin/caramos-app-center\n"
        home = self.account("lan", 1001, {f"Desktop/{NAME}": own})
        self.purge()
        self.assertEqual(self.files(home), {f"Desktop/{NAME}": own})

    def test_a_program_of_the_persons_own_with_that_name_stays(self) -> None:
        own = "[Desktop Entry]\nName=App Center\nExec=/home/lan/bin/caramos-app-center\n"
        home = self.account("lan", 1001, {f"Desktop/{NAME}": own})
        self.purge()
        self.assertEqual(self.files(home), {f"Desktop/{NAME}": own})

    def test_with_the_app_center_it_stays_unless_that_goes_too(self) -> None:
        for want, stays in (("install", True), ("hold", True), ("purge", False), ("deinstall", False),
                            ("install ok unpacked", True), ("install ok half-configured", True)):
            with self.subTest(want=want):
                self.setUp()
                home = self.account("lan", 1001, {f"Desktop/{NAME}": SHIPPED})
                self.purge(want)
                self.assertEqual((home / "Desktop" / NAME).exists(), stays)

    def test_a_removal_keeps_it(self) -> None:
        home = self.account("lan", 1001, {f"Desktop/{NAME}": SHIPPED})
        self.root.install(self.deb)
        self.assertEqual(self.root.dpkg("--remove", PACKAGE).returncode, 0)
        self.assertTrue((home / "Desktop" / NAME).exists())

    def test_nothing_makes_the_purge_fail(self) -> None:
        for flag in ("getent-fails", "runuser-fails"):
            with self.subTest(flag):
                self.setUp()
                home = self.account("lan", 1001, {f"Desktop/{NAME}": SHIPPED})
                (self.tmp / flag).touch()
                self.assertIn("launcher: ", self.purge().stdout)
                self.assertTrue((home / "Desktop" / NAME).exists())


if __name__ == "__main__":
    unittest.main()
