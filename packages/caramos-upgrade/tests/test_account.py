"""account.py: what is read of an account, and what counts as a loss."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_upgrade import account

DUMP = """\
[org/cinnamon]
enabled-applets=['panel1:left:0:menu@cinnamon.org:0', 'panel1:right:1:weather@mine:3']
favorite-apps=['firefox.desktop', 'gone-long-ago.desktop']

[org/cinnamon/desktop/interface]
gtk-theme='Mint-Y'
icon-theme='Mine'

[/]
top=1
"""


class AccountTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-account-")))
        self.home = self.root / "home/lan"
        self.environ = {"PATH": "/usr/local/bin:/usr/bin", "XDG_RUNTIME_DIR": str(self.root), "HOME": str(self.home)}
        self.values = account.parse(DUMP)
        self.enterContext(mock.patch.object(account, "dump", lambda *_: self.values))
        self.known = dict.fromkeys(self.values, True)
        self.enterContext(mock.patch.object(account, "_known", lambda values: self.known))
        for path in ("usr/share/applications/firefox.desktop", "usr/bin/tool", "usr/bin/env"):
            self.write(path)
        for path in ("usr/share/themes/Mint-Y", "home/lan/.icons/Mine", "usr/share/cinnamon/applets/menu@cinnamon.org",
                     "home/lan/.local/share/cinnamon/applets/weather@mine"):
            (self.root / path).mkdir(parents=True)

    def write(self, path: str, text: str = "") -> Path:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return target

    def look(self) -> dict:
        return account.look(self.home, self.environ, self.root)

    def test_parse(self) -> None:
        self.assertEqual(self.values["/org/cinnamon/desktop/interface/gtk-theme"], "'Mint-Y'")
        self.assertEqual(self.values["/top"], "1")

    def test_the_same(self) -> None:
        self.assertEqual(account.compare(self.look(), self.look()), ([], []))

    def test_what_is_lost(self) -> None:
        self.write("home/lan/.config/mimeapps.list", "[Default Applications]\ntext/plain=editor.desktop;\n")
        self.write("usr/share/applications/editor.desktop")
        self.write("home/lan/.config/autostart/tool.desktop", "[Desktop Entry]\nExec=env A=b tool --quiet %U\n")
        self.write("home/lan/.config/autostart/off.desktop", "[Desktop Entry]\nHidden=true\nExec=tool2\n")
        self.write("home/lan/.local/share/applications/own.desktop", '[Desktop Entry]\nExec="/opt/my app/run" x\n')
        self.write("opt/my app/run")
        self.write("home/lan/.config/xfce4/panel/launcher-1/1.desktop", "no entry at all")
        before = self.look()
        self.assertFalse(before["there"]["app gone-long-ago.desktop"])
        self.assertNotIn("program tool2", before["there"])
        for path in ("usr/share/applications", "usr/share/themes", "opt", "usr/share/cinnamon"):
            shutil.rmtree(self.root / path)
        (self.root / "usr/bin/tool").unlink()
        self.known = self.known | {"/top": False}
        self.assertEqual(account.compare(before, self.look()), ([], [
            "app editor.desktop", "app firefox.desktop", "applet menu@cinnamon.org", "look Mint-Y", "program /opt/my app/run",
            "program tool", "setting /top"]))

    def test_settings_that_change(self) -> None:
        before = self.look()
        self.values = self.values | {"/top": "2", "/new": "1"}
        self.assertEqual(account.compare(before, self.look())[0], ["/new", "/top"])
        self.assertNotIn("Mint-Y", str(before["settings"]), "no value leaves the account")


class DumpTests(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-dump-")))
        self.environ = {"PATH": "/usr/bin:/bin", "HOME": str(self.home), "XDG_RUNTIME_DIR": str(self.home)}

    def test_no_settings(self) -> None:
        self.assertEqual(account.dump(self.home, self.environ), {})

    def test_damaged(self) -> None:
        path = self.home / ".config/dconf/user"
        path.parent.mkdir(parents=True)
        path.write_text("no database", encoding="utf-8")
        with self.assertRaisesRegex(account.Unreadable, "damaged"):
            account.dump(self.home, self.environ)

    def test_dconf_fails(self) -> None:
        path = self.home / ".config/dconf/user"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"GVariant")
        tool = self.home / "bin/dconf"
        tool.parent.mkdir()
        tool.write_text("#!/bin/sh\ncat $DCONF_PROFILE >&2; exit 1\n", encoding="utf-8")
        tool.chmod(0o755)
        with self.assertRaisesRegex(account.Unreadable, "user-db:user"):
            account.dump(self.home, self.environ | {"PATH": f"{tool.parent}:/usr/bin:/bin"})


if __name__ == "__main__":
    unittest.main()
