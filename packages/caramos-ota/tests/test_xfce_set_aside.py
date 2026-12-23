"""The look comes back when CaramOS comes back after a purge (I2 of the first Xfce trial of 1.7.0).

The purge of caramos-settings-xfce moves an account's xfce4-panel.xml that needs CaramOS's files to
xfce4-panel.xml.caramos-removed (caramos-desktop, debian/caramos-settings-xfce.d/50-accounts.postrm), and the look's
theme layer with it. Installed again, the account has CaramOS's default bars, which are not broken; the login step
(customize/session.py) must still build the look's bars again, and the engine must put on every part of the look,
also those it leaves alone when somebody changed them by hand: Mint's theme and icons are not a person's choice.

Between the two the account may have logged in on Mint's bars. xfce4-panel then writes a panel file by itself
(tests/data/xfconfd/mint-first-login.xml: xfconfd 4.18 over the defaults of mint-artwork 1.9.3, in a container). That
file is nobody's choice and the look comes back over it; a file with anything a person changed stays as it is.
"""

from __future__ import annotations

import os
import runpy
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from test_customize_packaging import APP, vendored

CHANNELS = "xfce4/xfconf/xfce-perchannel-xml"
FIRST_LOGIN = (Path(__file__).parent / "data/xfconfd/mint-first-login.xml").read_text(encoding="utf-8")
# Mint's bar, as far as it counts here: the plugins and their order, and the three launchers' programs.
MINT_IDS = (1, 2, 14, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13)
MINT_PLUGINS = {1: "whiskermenu", 2: "showdesktop", 3: "launcher", 4: "launcher", 5: "launcher", 6: "tasklist",
                7: "separator", 8: "systray", 9: "notification-plugin", 10: "xapp-status-plugin",
                11: "power-manager-plugin", 12: "pulseaudio", 13: "clock", 14: "separator"}
MINT_LAUNCHERS = {3: "firefox", 4: "xfce4-terminal", 5: "thunar"}


def ids(numbers) -> str:
    return "".join(f'<value type="int" value="{n}"/>' for n in numbers)


def mint_panel() -> str:
    plugins = "".join(
        f'<property name="plugin-{n}" type="string" value="{kind}">' + (
            f'<property name="items" type="array"><value type="string" value="{MINT_LAUNCHERS[n]}.desktop"/></property>'
            if n in MINT_LAUNCHERS else "") + "</property>" for n, kind in MINT_PLUGINS.items())
    return (f'<channel name="xfce4-panel" version="1.0"><property name="panels" type="array">{ids([1])}'
            f'<property name="panel-1" type="empty"><property name="size" type="uint" value="32"/>'
            f'<property name="plugin-ids" type="array">{ids(MINT_IDS)}</property></property></property>'
            f'<property name="plugins" type="empty">{plugins}</property></channel>')


# CaramOS's default bars as the system folder has them: a Start menu and a dock, nothing broken.
DEFAULT_PANEL = """<?xml version="1.0" encoding="UTF-8"?>
<channel name="xfce4-panel" version="1.0">
  <property name="panels" type="array">
    <value type="int" value="1"/>
    <property name="panel-1" type="empty">
      <property name="plugin-ids" type="array">
        <value type="int" value="1"/>
        <value type="int" value="2"/>
      </property>
    </property>
  </property>
  <property name="plugins" type="empty">
    <property name="plugin-1" type="string" value="whiskermenu"/>
    <property name="plugin-2" type="string" value="docklike"/>
  </property>
</channel>
"""


class SetAsideCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-set-aside-")))
        self.home = self.tmp / "home"
        self.config = self.home / ".config"
        self.system = self.tmp / "xdg"
        (self.system / CHANNELS).mkdir(parents=True)
        (self.system / CHANNELS / "xfce4-panel.xml").write_text(DEFAULT_PANEL, encoding="utf-8")
        mint = self.tmp / "mint"
        (mint / CHANNELS).mkdir(parents=True)
        (mint / CHANNELS / "xfce4-panel.xml").write_text(mint_panel(), encoding="utf-8")
        self.plugins, self.apps = self.tmp / "plugins", self.tmp / "applications"
        self.plugins.mkdir()
        self.apps.mkdir()
        for name in {"docklike", *MINT_PLUGINS.values()}:
            (self.plugins / f"{name}.desktop").write_text("[Xfce Panel]\n", encoding="utf-8")
        for name in MINT_LAUNCHERS.values():
            (self.apps / f"{name}.desktop").write_text("[Desktop Entry]\n", encoding="utf-8")
        (self.config / CHANNELS).mkdir(parents=True)
        (self.config / "caramos/look").mkdir(parents=True)
        self.active = self.config / "caramos/look/active.json"
        self.active.write_text('{"modules": {}, "variant": "dark"}\n', encoding="utf-8")
        self.xfce = vendored("xfce")
        for name, value in (("HOME", self.home), ("PLUGINS", self.plugins), ("APPS", self.apps), ("MINT_XDG", str(mint))):
            patch = mock.patch.object(self.xfce, name, value, create=True)
            patch.start()
            self.addCleanup(patch.stop)
        environment = mock.patch.dict(os.environ, {"HOME": str(self.home), "XDG_CONFIG_DIRS": f"{self.system}:{mint}"})
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop("XDG_CONFIG_HOME", None)

    def set_aside(self, name: str = "xfce4-panel.xml.caramos-removed") -> None:
        """What the purge did: the account's file renamed, after the look was put on."""
        own = self.config / CHANNELS / "xfce4-panel.xml"
        own.write_text(DEFAULT_PANEL.replace("whiskermenu", "caramos-launcher"), encoding="utf-8")
        past = time.time() - 60
        os.utime(self.active, (past, past))
        own.rename(own.with_name(name))

    def panel(self, text: str) -> None:
        (self.config / CHANNELS / "xfce4-panel.xml").write_text(text, encoding="utf-8")

    def mint_login(self, *changes: tuple[str, str]) -> None:
        """What a login on Mint's bars wrote: the panel file, and the launchers' copies of their programs' entries."""
        text = FIRST_LOGIN
        for old, new in changes:
            self.assertEqual(text.count(old), 1, old)
            text = text.replace(old, new)
        self.panel(text)
        for n, name in ((3, "17980150811"), (4, "17980150812"), (5, "17980150813")):
            folder = self.config / f"xfce4/panel/launcher-{n}"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{name}.desktop").write_text(
                "[Desktop Entry]\nExec=true\n"
                f"X-XFCE-Source=file:///usr/share/applications/{MINT_LAUNCHERS[n]}.desktop\n", encoding="utf-8")

    def reason(self) -> str | None:
        return self.xfce.bars_broken(self.xfce.xml_channel(self.xfce.PANEL))[0]


class BarsTests(SetAsideCase):
    def test_bars_set_aside_are_broken(self) -> None:
        self.assertIsNone(self.reason())  # the default bars alone
        self.set_aside()
        self.assertEqual(self.reason(), self.xfce.SET_ASIDE)

    def test_a_later_copy_counts_too(self) -> None:
        self.set_aside("xfce4-panel.xml.caramos-removed.2")
        self.assertEqual(self.reason(), self.xfce.SET_ASIDE)

    def test_once_the_look_is_back(self) -> None:
        self.set_aside()
        self.active.write_text('{"modules": {}, "variant": "light"}\n', encoding="utf-8")  # engine.run wrote it
        os.utime(self.active, (time.time() + 5, time.time() + 5))
        self.assertIsNone(self.reason())

    def test_after_a_login_on_mints_bars(self) -> None:
        self.set_aside()
        self.mint_login()
        self.assertEqual(self.reason(), self.xfce.SET_ASIDE)
        self.active.write_text('{"modules": {}, "variant": "light"}\n', encoding="utf-8")  # the look is on again
        os.utime(self.active, (time.time() + 5, time.time() + 5))
        self.assertIsNone(self.reason())

    def test_what_the_panel_writes_by_itself(self) -> None:
        """The tray's list of icons it saw, the players, the programs opened last, a plugin or a program that is not
        installed, a value equal to the default."""
        tray = '<property name="show-frame" type="empty"/>'
        ids_empty = '<property name="plugin-ids" type="empty"/>'
        (self.plugins / "xapp-status-plugin.desktop").unlink()
        without = [n for n in MINT_IDS if n != 10]
        for name, change in (
            ("tray", (tray, tray + '<property name="known-legacy-items" type="array">'
                                   '<value type="string" value="networkmanager applet"/></property>')),
            ("menu", ('<property name="plugin-1" type="empty"/>',
                      '<property name="plugin-1" type="empty"><property name="recent" type="array">'
                      '<value type="string" value="nemo.desktop"/></property></property>')),
            ("plugin gone", (ids_empty, f'<property name="plugin-ids" type="array">{ids(without)}</property>')),
            ("same size", ('<property name="size" type="empty"/>', '<property name="size" type="uint" value="32"/>')),
        ):
            with self.subTest(name):
                self.set_aside()
                self.mint_login(change)
                self.assertEqual(self.reason(), self.xfce.SET_ASIDE)
        with self.subTest("program gone"):
            self.set_aside()
            self.mint_login(('<value type="string" value="17980150811.desktop"/>', ""))
            (self.apps / "firefox.desktop").unlink()
            self.assertEqual(self.reason(), self.xfce.SET_ASIDE)
        with self.subTest("program hidden again by CaramOS"):
            self.mint_login()
            (self.apps / "thunar.desktop").unlink()
            self.assertEqual(self.reason(), self.xfce.SET_ASIDE)

    def test_what_the_panel_writes_on_caramos_bars(self) -> None:
        """xfconfd writes five seconds after a change, so on a slow computer the login step may find what the panel
        wrote on CaramOS's default bars: its copy of the Feedback & Help button's entry (seen in a container)."""
        entry = self.tmp / "caramos-help-panel.desktop"
        entry.write_text("[Desktop Entry]\n", encoding="utf-8")
        system = self.system / CHANNELS / "xfce4-panel.xml"
        system.write_text(DEFAULT_PANEL.replace(
            '    <property name="plugin-2"', f'''    <property name="plugin-6" type="string" value="launcher">
      <property name="items" type="array"><value type="string" value="{entry}"/></property>
    </property>
    <property name="plugin-2"'''), encoding="utf-8")
        self.set_aside()
        self.mint_login(('<property name="plugin-14" type="empty"/>',
                         '<property name="plugin-14" type="empty"/><property name="plugin-6" type="empty">'
                         '<property name="items" type="array"><value type="string" value="17980162131.desktop"/>'
                         '</property></property>'))
        copy = self.config / "xfce4/panel/launcher-6/17980162131.desktop"
        copy.parent.mkdir(parents=True)
        copy.write_text(f"[Desktop Entry]\nX-XFCE-Source=file://{entry}\n", encoding="utf-8")
        self.assertEqual(self.reason(), self.xfce.SET_ASIDE)
        copy.write_text("[Desktop Entry]\nX-XFCE-Source=file:///usr/share/applications/gimp.desktop\n", encoding="utf-8")
        self.assertIsNone(self.reason())

    def test_a_persons_own_bars_stay(self) -> None:
        """Anything a person changed on Mint's bar, or that may be a person's: no part of the panel is touched."""
        ids_empty = '<property name="plugin-ids" type="empty"/>'
        order = [2, 1, *MINT_IDS[2:]]
        for name, change in (
            ("height", ('<property name="size" type="empty"/>', '<property name="size" type="uint" value="40"/>')),
            ("a plugin taken out", (ids_empty, f'<property name="plugin-ids" type="array">{ids(MINT_IDS[:-1])}</property>')),
            ("another order", (ids_empty, f'<property name="plugin-ids" type="array">{ids(order)}</property>')),
            ("a plugin added", (ids_empty, f'<property name="plugin-ids" type="array">{ids([*MINT_IDS, 15])}</property>')),
            ("pinned in the menu", ('<property name="plugin-1" type="empty"/>',
                                    '<property name="plugin-1" type="empty"><property name="favorites" type="array">'
                                    '<value type="string" value="nemo.desktop"/></property></property>')),
            ("a launcher emptied", ('<value type="string" value="17980150811.desktop"/>', "")),
            ("a launcher of another program", ("17980150811", "17980150812")),
        ):
            with self.subTest(name):
                self.set_aside()
                self.mint_login(change)
                self.assertIsNone(self.reason())

    def test_bars_that_cannot_be_told_apart_stay(self) -> None:
        self.set_aside()
        self.panel("<channel")  # half a file
        self.assertIsNone(self.reason())
        self.mint_login()
        mint = Path(self.xfce.MINT_XDG) / CHANNELS / "xfce4-panel.xml"
        mint.unlink()  # another edition of Mint's defaults, or none: nothing to compare with
        self.assertIsNone(self.reason())
        mint.write_text(mint_panel(), encoding="utf-8")
        self.assertEqual(self.reason(), self.xfce.SET_ASIDE)
        file = self.config / CHANNELS / "xfce4-panel.xml"
        file.rename(self.home / "panel.xml")
        file.symlink_to(self.home / "panel.xml")  # kept elsewhere by the person
        self.assertIsNone(self.reason())

    def test_no_bar_at_all_is_still_broken(self) -> None:
        self.set_aside()
        self.panel('<channel name="xfce4-panel" version="1.0"><property name="panels" type="array"></property></channel>')
        self.assertEqual(self.reason(), "no bar")

    def test_the_looks_bars_written_at_the_logout_stay(self) -> None:
        """Purged and installed again in one session: xfconfd writes the look's own bars again when it ends."""
        self.set_aside()
        self.panel(DEFAULT_PANEL.replace("whiskermenu", "caramos-launcher"))
        (self.plugins / "caramos-launcher.desktop").write_text("[Xfce Panel]\n", encoding="utf-8")
        self.assertIsNone(self.reason())

    def test_without_a_look(self) -> None:
        """No active.json: nothing says which bars the account had; it gets CaramOS's, the copy stays."""
        self.set_aside()
        self.active.unlink()
        self.assertIsNone(self.reason())
        self.assertTrue((self.config / CHANNELS / "xfce4-panel.xml.caramos-removed").exists())


class LoginTests(SetAsideCase):
    def test_the_login_builds_the_bars_again(self) -> None:
        for login_between in (False, True):
            with self.subTest(login_between=login_between):
                self.set_aside()
                if login_between:
                    self.mint_login()
                self.login()

    def login(self) -> None:

        class Ran(Exception):
            pass

        with mock.patch.object(os, "execv", side_effect=Ran) as execv, self.assertRaises(Ran):
            runpy.run_path(str(APP / "session.py"), run_name="__main__")
        self.assertEqual(execv.call_args.args[1][-2:], [str(APP / "engine.py"), "session"])

    def test_the_engine_puts_on_every_part(self) -> None:
        engine = vendored("engine")
        calls = []
        with mock.patch.object(engine, "ACTIVE", self.active), \
                mock.patch.object(engine, "REPAIR_OFF", self.tmp / "repair-off"), \
                mock.patch.object(engine, "REPAIRED", self.tmp / "repaired.json"), \
                mock.patch.object(engine, "desktop", return_value="xfce"), \
                mock.patch.dict("sys.modules", {"xfce": self.xfce}), \
                mock.patch.object(engine.subprocess, "Popen"), \
                mock.patch.object(engine, "run", side_effect=lambda *a, **k: calls.append(k)):
            # xfconfd is not asked here: the first answer is the login's, the second the one after the repair.
            with mock.patch.object(self.xfce, "bars_broken", side_effect=[(self.xfce.SET_ASIDE, {}), (None, {})]):
                self.assertTrue(engine.repair())
            # The wallpaper was not set aside: another one now is somebody's choice.
            self.assertEqual(calls[-1]["hand"], ("wallpaper",))
            # Icons picked on Mint's desktop since the removal: the account's file has them.
            (self.config / CHANNELS / "xsettings.xml").write_text(
                '<channel name="xsettings" version="1.0"><property name="Net" type="empty">'
                '<property name="IconThemeName" type="string" value="Papirus"/></property>'
                '<property name="Gtk" type="empty"><property name="CursorThemeName" type="empty"/></property></channel>',
                encoding="utf-8")
            with mock.patch.object(self.xfce, "bars_broken", side_effect=[(self.xfce.SET_ASIDE, {}), (None, {})]):
                self.assertTrue(engine.repair())
            self.assertEqual(calls[-1]["hand"], ("wallpaper", "icons"))
            # A bar broken some other way keeps what somebody changed by hand.
            with mock.patch.object(self.xfce, "bars_broken", side_effect=[("no Start", {}), (None, {})]):
                self.assertTrue(engine.repair())
            self.assertEqual(calls[-1]["hand"], engine.HAND)


if __name__ == "__main__":
    unittest.main()
