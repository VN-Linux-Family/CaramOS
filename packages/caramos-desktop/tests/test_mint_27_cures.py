"""What a person met on CaramOS 2.0 and 1.7.0 did not have, in the files of the packages for resolute
(plan-m27/use-xfce-report.md, use-cinnamon-report.md; plan-m27/cures-report.md has each finding)."""

from __future__ import annotations

import configparser
import sys
import unittest
from pathlib import Path

from fakepkg import PACKAGE_DIR

sys.path.insert(0, str(PACKAGE_DIR / "tools"))
import series  # noqa: E402


NM_OVERRIDE = "zz_caramos_27.gschema.override"


def lines(binary: str, kind: str) -> list[str]:
    """The lines of every <NN>-<area>.<kind> of debian/<binary>.d/ in a build for resolute."""
    found = series.entries(PACKAGE_DIR, f"debian/{binary}.d", "resolute")
    return [line.strip() for name, path in sorted(found.items()) if name.endswith(f".{kind}")
            for line in path.read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")]


def hidden(binary: str) -> dict[str, str]:
    """Target -> owner of the .hide lines."""
    return {line.split()[0]: line.split()[1] for line in lines(binary, "hide")}


class FirstLoginTests(unittest.TestCase):
    def test_no_network_notice_over_the_welcome_window(self) -> None:
        """nm-applet of Mint 27 says "You are now connected" at the first login, over the welcome window's button;
        1.7.0 said nothing. Xfce only: Cinnamon tells it with its own applet, and nm-applet stays there for passwords."""
        override = PACKAGE_DIR / "series/resolute/payload/caramos-settings-xfce/usr/share/glib-2.0/schemas" / NM_OVERRIDE
        groups = configparser.ConfigParser()
        groups.read_string(override.read_text(encoding="utf-8"))
        self.assertEqual(groups["org.gnome.nm-applet:XFCE"]["disable-connected-notifications"], "true")
        self.assertGreater(NM_OVERRIDE, "zz_caramos.gschema.override")  # read after the one of every series


class PasswordWindowTests(unittest.TestCase):
    def test_xfce_asks_for_the_password_as_1_7_0_did(self) -> None:
        """Mint 27 Xfce asks with xfce-polkit, in English and without a margin; 1.7.0 asked with polkit-gnome, whose
        Vietnamese comes with language-pack-gnome-vi-base, as on 26.04. Only one agent may start."""
        self.assertIn("policykit-1-gnome", lines("caramos-desktop-xfce", "recommends"))
        self.assertEqual(hidden("caramos-settings-xfce").get("/etc/xdg/autostart/xfce-polkit.desktop"), "xfce-polkit")

    def test_cinnamon_keeps_its_own(self) -> None:
        self.assertNotIn("policykit-1-gnome", lines("caramos-desktop-cinnamon", "recommends"))


if __name__ == "__main__":
    unittest.main()
