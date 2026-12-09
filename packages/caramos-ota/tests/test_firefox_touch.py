"""Firefox scrolls when a finger swipes a touchscreen (ticket H-1264).

Firefox on X11 reads touches only with MOZ_USE_XINPUT2=1; /etc/X11/Xsession.d/85caramos-firefox-touch sets it for
every graphical session, before 95dbus_update-activation-env hands the session's variables to D-Bus and systemd.
"""

from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SNIPPET = ROOT / "etc/X11/Xsession.d/85caramos-firefox-touch"


def sourced(**environ: str) -> str:
    """MOZ_USE_XINPUT2 after Xsession(5) sources the snippet with `set -e`, as it does, and whether it is exported."""

    script = f'. "{SNIPPET}"; printf "%s|" "${{MOZ_USE_XINPUT2-unset}}"; sh -c \'printf %s "${{MOZ_USE_XINPUT2-unset}}"\''
    return subprocess.run(["sh", "-ec", script], env={"PATH": "/usr/bin:/bin", **environ},
                          capture_output=True, text=True, check=True).stdout


class SnippetTests(unittest.TestCase):
    def test_a_session_gets_it_and_hands_it_to_firefox(self) -> None:
        self.assertEqual("1|1", sourced())

    def test_a_value_set_before_stays(self) -> None:
        self.assertEqual("0|0", sourced(MOZ_USE_XINPUT2="0"))
        self.assertEqual("|", sourced(MOZ_USE_XINPUT2=""))

    def test_it_runs_before_the_session_variables_go_to_dbus(self) -> None:
        self.assertLess(SNIPPET.name, "95dbus_update-activation-env")


class PackagingTests(unittest.TestCase):
    def test_the_package_ships_it(self) -> None:
        self.assertIn("etc/X11/Xsession.d/85caramos-firefox-touch etc/X11/Xsession.d/\n",
                      (ROOT / "debian/install").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
