"""The look comes back when CaramOS comes back after a purge (I2 of the first Xfce trial of 1.7.0).

The purge of caramos-settings-xfce moves an account's xfce4-panel.xml that needs CaramOS's files to
xfce4-panel.xml.caramos-removed (caramos-desktop, debian/caramos-settings-xfce.d/50-accounts.postrm), and the look's
theme layer with it. Installed again, the account has CaramOS's default bars, which are not broken; the login step
(customize/session.py) must still build the look's bars again, and the engine must put on every part of the look,
also those it leaves alone when somebody changed them by hand: Mint's theme and icons are not a person's choice.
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
        plugins = self.tmp / "plugins"
        plugins.mkdir()
        for name in ("whiskermenu", "docklike"):
            (plugins / f"{name}.desktop").write_text("[Xfce Panel]\n", encoding="utf-8")
        (self.config / CHANNELS).mkdir(parents=True)
        (self.config / "caramos/look").mkdir(parents=True)
        self.active = self.config / "caramos/look/active.json"
        self.active.write_text('{"modules": {}, "variant": "dark"}\n', encoding="utf-8")
        self.xfce = vendored("xfce")
        for name, value in (("HOME", self.home), ("PLUGINS", plugins)):
            patch = mock.patch.object(self.xfce, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        environment = mock.patch.dict(os.environ, {"HOME": str(self.home), "XDG_CONFIG_DIRS": str(self.system)})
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

    def test_once_the_account_has_its_own_bars_again(self) -> None:
        self.set_aside()
        (self.config / CHANNELS / "xfce4-panel.xml").write_text(DEFAULT_PANEL, encoding="utf-8")
        self.assertIsNone(self.reason())


class LoginTests(SetAsideCase):
    def test_the_login_builds_the_bars_again(self) -> None:
        self.set_aside()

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
            self.assertEqual(calls[-1]["hand"], ())
            # A bar broken some other way keeps what somebody changed by hand.
            with mock.patch.object(self.xfce, "bars_broken", side_effect=[("no Start", {}), (None, {})]):
                self.assertTrue(engine.repair())
            self.assertEqual(calls[-1]["hand"], engine.HAND)


if __name__ == "__main__":
    unittest.main()
