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
apply.CINNAMON_SCHEMA = pathlib.Path(sys.argv[2]).parents[1] / "schema"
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

    def test_what_cinnamon_wrote_by_itself_is_not_the_persons(self) -> None:
        """The first login on Mint's desktop leaves its bars, with numbers, and copies of its themes for GNOME's programs
        (seen on a machine). They give way; a theme that the person picked then has both keys, and stays."""
        bars = ["panel1:left:0:menu@cinnamon.org", "panel1:right:10:calendar@cinnamon.org"]
        (self.tmp / "schema").write_text('<key name="next-applet-id" type="i"><default>0</default></key>\n'
                                         f'<key name="enabled-applets" type="as">\n<default>{bars}</default></key>\n',
                                         encoding="utf-8")
        gnome = "[org/gnome/desktop/interface]\nfont-name='Be Vietnam Pro 10'\nicon-theme='Tela-circle-dark'\n"
        self.removed.write_text(REMOVED + gnome, encoding="utf-8")
        since = """\
[org/cinnamon]
enabled-applets=['panel1:left:0:menu@cinnamon.org:25', 'panel1:right:10:calendar@cinnamon.org:26']
next-applet-id=27
[org/cinnamon/desktop/interface]
icon-theme='Mint-Y'
[org/gnome/desktop/interface]
font-name='Ubuntu 10'
icon-theme='Mint-Y'
"""
        self.assertEqual(self.login(since), """\
[org/cinnamon]
enabled-applets=['panel1:left:0:Cinnamenu@json:0']
enabled-extensions=['mine@me', 'caramos-look@caramos', 'gone@away']
next-applet-id=27
panels-height=['1:52']
[org/cinnamon/desktop/interface]
gtk-theme='caramos-dark'
icon-theme='Mint-Y'
[org/gnome/desktop/interface]
font-name='Be Vietnam Pro 10'
icon-theme='Mint-Y'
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
        """At a Cinnamon login with CaramOS's settings there, as long as the file is: also when the account was refreshed
        since, by an Xfce login or one that failed, and when it never chose a look (no active.json)."""
        hook = (ROOT / "etc/X11/Xsession.d/97caramos-look-refresh").read_text(encoding="utf-8")
        menu, called = self.system / "applets/Cinnamenu@json", self.tmp / "called"
        self.assertIn("/usr/share/cinnamon/applets/Cinnamenu@json", hook)
        hook = hook.replace("/usr/share/cinnamon/applets/Cinnamenu@json", str(menu))
        script = f'set -e\ntimeout() {{ echo "$*" >> {called}; }}\n{hook}'

        def asks(desktop: str | None) -> bool:
            called.write_text("", encoding="utf-8")
            env = {"PATH": os.environ["PATH"], "HOME": str(self.home)}
            subprocess.run(["sh", "-c", script], check=True,
                           env=env if desktop is None else {**env, "XDG_CURRENT_DESKTOP": desktop})
            return "engine.py refresh" in called.read_text(encoding="utf-8")

        done = self.home / ".local/share/caramos/look/refreshed"
        done.parent.mkdir(parents=True)
        done.touch()
        self.assertEqual([asks(desktop) for desktop in ("X-Cinnamon", "XFCE", None)], [True, False, False])
        menu.rmdir()
        self.assertFalse(asks("X-Cinnamon"))
        menu.mkdir()
        self.removed.unlink()
        self.assertFalse(asks("X-Cinnamon"))


if __name__ == "__main__":
    unittest.main()
