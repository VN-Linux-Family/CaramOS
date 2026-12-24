"""What a person met on CaramOS 2.0 and 1.7.0 did not have, in the files of the packages for resolute
(plan-m27/use-xfce-report.md, use-cinnamon-report.md; plan-m27/cures-report.md has each finding)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

from fakepkg import PACKAGE_DIR

sys.path.insert(0, str(PACKAGE_DIR / "tools"))
import series  # noqa: E402


def lines(binary: str, kind: str) -> list[str]:
    """The lines of every <NN>-<area>.<kind> of debian/<binary>.d/ in a build for resolute."""
    found = series.entries(PACKAGE_DIR, f"debian/{binary}.d", "resolute")
    return [line.strip() for name, path in sorted(found.items()) if name.endswith(f".{kind}")
            for line in path.read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")]


def hidden(binary: str) -> dict[str, str]:
    """Target -> owner of the .hide lines."""
    return {line.split()[0]: line.split()[1] for line in lines(binary, "hide")}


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
