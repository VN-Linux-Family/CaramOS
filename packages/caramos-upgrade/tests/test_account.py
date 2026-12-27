"""account.py: what is read of an account, and what counts as a loss."""

from __future__ import annotations

import os
import shutil
import tempfile
import threading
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

    def test_the_look_of_cinnamon_itself(self) -> None:
        """The desktop and the frames of its windows have a theme each, beside that of the programs."""
        self.values = account.parse("[org/cinnamon/theme]\nname='Desk'\n[org/cinnamon/desktop/wm/preferences]\ntheme='Frame'\n")
        for name in ("Desk", "Frame"):
            (self.root / "usr/share/themes" / name).mkdir()
        before = self.look()
        for name in ("Desk", "Frame"):
            (self.root / "usr/share/themes" / name).rmdir()
        self.assertEqual(account.compare(before, self.look())[1], ["look Desk", "look Frame"])

    def channel(self, name: str, text: str) -> Path:
        return self.write(f"home/lan/{account.CHANNELS}/{name}.xml",
                          f'<?xml version="1.0" encoding="UTF-8"?>\n\n<channel name="{name}" version="1.0">\n{text}</channel>\n')

    def test_xfce(self) -> None:
        self.values = self.known = {}
        self.channel("xsettings", """
            <property name="Net" type="empty">
              <property name="ThemeName" type="string" value="Mint-Y"/><property name="IconThemeName" type="string" value="Mine"/>
            </property>
            <property name="Gtk" type="empty"><property name="CursorThemeName" type="string" value="Pointer"/></property>""")
        frames = self.channel("xfwm4", """
            <property name="general" type="empty"><property name="theme" type="string" value="Frame"/></property>""")
        self.channel("xfce4-panel", """
            <property name="plugins" type="empty">
              <property name="plugin-1" type="string" value="whiskermenu">
                <property name="favorites" type="array">
                  <value type="string" value="firefox.desktop"/><value type="string" value="gone-long-ago.desktop"/>
                </property>
              </property>
              <property name="plugin-2" type="string" value="old-plugin"/>
            </property>""")
        for path in ("usr/share/themes/Frame", "usr/share/icons/Pointer"):
            (self.root / path).mkdir(parents=True)
        plugin = self.write("usr/share/xfce4/panel/plugins/whiskermenu.desktop")
        before = self.look()
        self.assertEqual(before["there"], {
            "app firefox.desktop": True, "app gone-long-ago.desktop": False, "look Mint-Y": True, "look Mine": True,
            "look Pointer": True, "look Frame": True, "plugin whiskermenu": True, "plugin old-plugin": False})
        self.assertIn("xfconf/xfce4-panel/plugins/plugin-1/favorites", before["settings"])
        self.assertEqual(account.compare(before, self.look()), ([], []))
        plugin.unlink()
        for path in ("usr/share/themes/Frame", "usr/share/icons/Pointer"):
            (self.root / path).rmdir()
        frames.write_text(frames.read_text(encoding="utf-8").replace("Frame", "Default"), encoding="utf-8")
        self.assertEqual(account.compare(before, self.look()),
                         (["xfconf/xfwm4/general/theme"], ["look Frame", "look Pointer", "plugin whiskermenu"]))

    def test_xfce_damaged(self) -> None:
        """As a file of dconf's that nobody can read. An empty one has no settings."""
        path = self.channel("xsettings", "")
        path.write_text("", encoding="utf-8")
        self.assertEqual(account.channels(self.home), {})
        for text in ("<channel><property", "\0" * 400):
            path.write_text(text, encoding="utf-8")
            with self.assertRaisesRegex(account.Unreadable, "xsettings.xml is damaged"):
                self.look()

    def test_a_pipe_among_the_files(self) -> None:
        """Nobody writes into it: whoever read it would wait for ever."""
        path = self.write("home/lan/.config/mimeapps.list")
        path.unlink()
        os.mkfifo(path)
        reader = threading.Thread(target=self.look, daemon=True)
        reader.start()
        reader.join(5)
        self.assertFalse(reader.is_alive())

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

    def test_cut_after_its_head(self) -> None:
        """dconf prints nothing then, and ends with 0."""
        path = self.home / ".config/dconf/user"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"GVariant" + bytes(4000))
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
