"""The look comes back when CaramOS comes back after a purge, on Cinnamon (TC-PKG-09, F7 of
docs/caramos-1.7-packages/qa-runs/phase-4b-rest.md).

The purge of caramos-settings-cinnamon takes the values that name something of CaramOS's out of an account's dconf
database and keeps them in ~/.config/dconf/user.caramos-removed (caramos-desktop, debian/caramos-settings-cinnamon.d/
50-accounts.postrm, whose tests make the same file). The dconf here is the real one, on a D-Bus of its own.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_customize_packaging import APP, ROOT

REMOVED = """\
[org/cinnamon]
enabled-applets=['panel1:left:0:Cinnamenu@json:0']
enabled-extensions=['mine@me', 'caramos-look@caramos', 'gone@away']
panels-height=['1:52']
[org/cinnamon/desktop/interface]
gtk-theme='caramos-dark'
icon-theme='Tela-circle-dark'
"""
# Prints what is then in the database. The engine's own refresh, without the parts that need a Cinnamon.
RUN = """
import pathlib, subprocess, sys
from unittest import mock
sys.path.insert(0, sys.argv[1])
import apply, engine
apply.APPLETS = (apply.APPLETS[0], pathlib.Path(sys.argv[2]))
with mock.patch.object(engine, "desktop", return_value="cinnamon"), mock.patch.object(engine, "extension_files"), \\
        mock.patch.multiple(apply, refresh_copies=lambda: [], drop_mac_app_tiles=mock.DEFAULT,
                            mac_solid_tray=mock.DEFAULT, round_app_icons=mock.DEFAULT):
    engine.refresh()
print(subprocess.run(["dconf", "dump", "/"], capture_output=True, text=True, check=True).stdout, end="")
"""


@unittest.skipUnless(shutil.which("dconf") and shutil.which("dbus-run-session"), "needs dconf and dbus-run-session")
class PutBackTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-set-aside-")))
        self.home, self.system = self.tmp / "home", self.tmp / "cinnamon"
        self.removed = self.home / ".config/dconf/user.caramos-removed"
        self.removed.parent.mkdir(parents=True)
        self.removed.write_text(REMOVED, encoding="utf-8")
        for name in ("applets/Cinnamenu@json", "extensions/caramos-look@caramos"):
            (self.system / name).mkdir(parents=True)

    def login(self, since: str = "") -> str:
        """The values after the login, when the person had set `since` on Mint's desktop."""
        if since:
            (self.tmp / "keys").mkdir()
            (self.tmp / "keys/user").write_text(since, encoding="utf-8")
            subprocess.run(["dconf", "compile", self.home / ".config/dconf/user", self.tmp / "keys"], check=True)
        result = subprocess.run(["dbus-run-session", "--", sys.executable, "-IB", "-c", RUN, APP, self.system / "applets"],
                                check=True, capture_output=True, text=True, timeout=60,
                                env={"PATH": os.environ["PATH"], "HOME": str(self.home), "LC_ALL": "C.UTF-8"})
        self.assertNotIn("stays there", result.stderr)
        return "".join(line + "\n" for line in result.stdout.splitlines() if line)

    def test_all_of_it_comes_back_once(self) -> None:
        self.assertEqual(self.login(), REMOVED)
        self.assertFalse(self.removed.exists())

    def test_what_the_person_set_since_stays(self) -> None:
        """A theme of their own; bars of their own, with their height; CaramOS's extension joins theirs."""
        since = """\
[org/cinnamon]
enabled-applets=['panel1:left:0:menu@cinnamon.org:0']
enabled-extensions=['new@me']
[org/cinnamon/desktop/interface]
gtk-theme='Mint-Y-Dark'
"""
        self.assertEqual(self.login(since), """\
[org/cinnamon]
enabled-applets=['panel1:left:0:menu@cinnamon.org:0']
enabled-extensions=['new@me', 'caramos-look@caramos']
[org/cinnamon/desktop/interface]
gtk-theme='Mint-Y-Dark'
icon-theme='Tela-circle-dark'
""")

    def test_the_looks_files(self) -> None:
        applets = self.home / ".local/share/cinnamon/applets"
        aside = applets.with_name("applets.caramos-removed")
        for name in ("calendar@cinnamon.org", "calendar@cinnamon.org.~1~", "Cinnamenu@json"):
            (aside / name).mkdir(parents=True)
        (applets / "Cinnamenu@json").mkdir(parents=True)  # one that the person got since
        css = self.home / ".config/gtk-3.0/gtk.css"
        css.parent.mkdir()
        css.with_name("gtk.css.caramos-removed").write_text("x", encoding="utf-8")
        self.login()
        self.assertEqual(sorted(path.name for path in applets.iterdir()), ["Cinnamenu@json", "calendar@cinnamon.org"])
        self.assertEqual(sorted(path.name for path in aside.iterdir()), ["Cinnamenu@json", "calendar@cinnamon.org.~1~"])
        self.assertEqual(css.read_text(encoding="utf-8"), "x")

    def test_not_while_the_settings_are_away(self) -> None:
        (self.system / "applets/Cinnamenu@json").rmdir()
        self.assertEqual(self.login(), "")
        self.assertTrue(self.removed.exists())

    def test_the_login_hook_asks_for_it(self) -> None:
        """The packages come back with CaramOS's Start menu, which leaves the mark, and the file alone is reason enough:
        an account that never chose a look has no active.json."""
        self.assertIn("interest-noawait /usr/share/cinnamon/applets/Cinnamenu@json\n",
                      (ROOT / "debian/triggers").read_text(encoding="utf-8"))
        hook = (ROOT / "etc/X11/Xsession.d/97caramos-look-refresh").read_text(encoding="utf-8")
        mark, called = self.tmp / "mark", self.tmp / "called"
        mark.touch()
        self.assertIn("/var/lib/caramos-ota/look-sources-changed", hook)
        hook = hook.replace("/var/lib/caramos-ota/look-sources-changed", str(mark))
        script = f'set -e\ntimeout() {{ echo "$*" >> {called}; }}\n{hook}'
        for _ in ("with the file", "without it"):
            subprocess.run(["sh", "-c", script], check=True, env={"PATH": os.environ["PATH"], "HOME": str(self.home)})
            self.assertEqual(called.read_text(encoding="utf-8").count("engine.py refresh"), 1)
            self.removed.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
