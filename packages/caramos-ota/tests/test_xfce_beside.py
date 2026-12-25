"""Xfce installed beside CaramOS Cinnamon (`apt install xfce4`): CaramOS Looks leaves its bar alone.

A look names the plugins of the bar by the numbers they have in CaramOS's own Xfce (customize/xfce.py, CARAMOS_PANELS).
On a CaramOS Cinnamon those numbers are other plugins of Linux Mint's bar, or none at all: the first Xfce login of an
account got a bar without a Start button, tray or clock (1.6.0, 1.6.0.1). Now nothing of CaramOS Looks changes anything
in such a session, and the bar that those versions left is Xfce's own again at the next login.

The engine runs here as at a login, in a process of its own; xfconf is a small model of it (XFCONF) that reads and writes
its files. tests/data/xfce-beside has the real ones: the bars as xfce4-panel 4.18.4 and mint-artwork 1.9.3 have them, and
what 1.6.0.1 left of each at an account's first login (xfconfd's own file, from a container with that Xfce).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree

from test_customize_packaging import APP, ROOT

DATA = Path(__file__).parent / "data/xfce-beside"
CHANNELS = "xfce4/xfconf/xfce-perchannel-xml"
CARAMOS_PANEL = ROOT / "tests/data/iso-1x/xfce/etc/xdg/caramos-xfce" / CHANNELS / "xfce4-panel.xml"
# The plugins of the package xfce4-panel, as on a computer with Xfce beside Cinnamon; CaramOS Xfce has these too.
XFCE_PLUGINS = ("actions", "applicationsmenu", "clock", "directorymenu", "launcher", "pager", "separator", "showdesktop",
                "systray", "tasklist", "windowmenu")
CARAMOS_PLUGINS = ("whiskermenu", "docklike", "caramos-control-center", "caramos-show-desktop")
# Xfconf as far as xfce.py uses it: the account's channel files over those of XDG_CONFIG_DIRS. Every change is a line of
# the file `writes`.
XFCONF = r'''
import collections, json, os, pathlib, subprocess, sys
import xml.etree.ElementTree as ET
sys.dont_write_bytecode = True
app, given = sys.argv.pop(1), json.loads(sys.argv.pop(1))
sys.path.insert(0, app)
import download, engine, xfce
download.ensure = lambda *_: None  # no network
xfce.CARAMOS_XDG, xfce.PLUGINS = tuple(given["caramos"]), pathlib.Path(given["plugins"])
xfce.screen_width = lambda: 1280
engine.SYSTEM_LOOK = pathlib.Path(given["system"])
engine.MINT_INFO = pathlib.Path(given["mint"])
CHANNELS = "xfce4/xfconf/xfce-perchannel-xml"
OWN = pathlib.Path(os.environ["HOME"], ".config", CHANNELS)
Done = collections.namedtuple("Done", "returncode stdout stderr")

def read(folder, channel):
    out = {}
    def walk(node, path):
        for prop in node.findall("property"):
            at, kind = f"{path}/{prop.get('name')}", prop.get("type")
            if kind == "array":
                values = prop.findall("value")
                out[at] = (values[0].get("type") if values else "string", [v.get("value") for v in values])
            elif kind != "empty":
                out[at] = (kind, prop.get("value"))
            walk(prop, at)
    file = pathlib.Path(folder) / f"{channel}.xml"
    if file.is_file():
        walk(ET.parse(file).getroot(), "")
    return out

def save(channel, values):
    root = ET.Element("channel", name=channel, version="1.0")
    nodes = {"": root}
    def node(path):
        if path not in nodes:
            up, _, name = path.rpartition("/")
            nodes[path] = ET.SubElement(node(up), "property", name=name, type="empty")
        return nodes[path]
    for path, (kind, value) in values.items():
        here = node(path)
        here.set("type", "array" if isinstance(value, list) else kind)
        if isinstance(value, list):
            for n, v in enumerate(value):
                here.insert(n, ET.Element("value", type=kind, value=v))
        else:
            here.set("value", value)
    OWN.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(root).write(OWN / f"{channel}.xml", encoding="UTF-8", xml_declaration=True)

def query(*args):
    args = list(args)
    options = {o: args[args.index(o) + 1] for o in ("-c", "-p") if o in args}
    channel, prop = options["-c"], options.get("-p", "/")
    own = read(OWN, channel)
    if "-s" in args or "-r" in args:
        with open(given["writes"], "a") as f:
            f.write(f"{channel} {prop}\n")
        if "-r" in args:
            gone = [p for p in own if p == prop or "-R" in args and p.startswith(prop.rstrip("/") + "/")]
            for p in gone:
                del own[p]
        else:
            values = [args[n + 1] for n, a in enumerate(args) if a == "-s"]
            own[prop] = (args[args.index("-t") + 1], values if "-a" in args else values[0])
        save(channel, own)
        return Done(0, "", "")
    both = {}
    for folder in reversed(os.environ["XDG_CONFIG_DIRS"].split(":")):
        both.update(read(pathlib.Path(folder) / CHANNELS, channel))
    both.update(own)
    if "-l" in args:
        found = {p: v for p, (_, v) in both.items() if p == prop or p.startswith(prop.rstrip("/") + "/")}
        text = "".join(f"{p}  {'<<UNSUPPORTED>>' if isinstance(v, list) else v}\n" if "-v" in args else f"{p}\n"
                       for p, v in sorted(found.items()))
        return Done(0 if found else 1, text, "")
    if prop not in both:
        return Done(1, "", "no such property")
    value = both[prop][1]
    return Done(0, f"Value is an array with {len(value)} items:\n\n" + "".join(f"{v}\n" for v in value)
                if isinstance(value, list) else f"{value}\n", "")

xfce.query = query
'''
MAIN = "engine.main(sys.argv[1:])\n"


class BesideCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-xfce-beside-")))
        self.home, self.system, self.writes = self.tmp / "home", self.tmp / "xdg", self.tmp / "writes"
        self.look = self.home / ".config/caramos/look"
        self.look.mkdir(parents=True)
        self.mark = self.home / ".local/share/caramos/look/xfce-panels"
        self.own_bars = self.home / ".config" / CHANNELS / "xfce4-panel.xml"
        self.plugins = self.tmp / "plugins"
        self.plugins.mkdir()
        self.install(*XFCE_PLUGINS)
        (self.system / CHANNELS).mkdir(parents=True)
        self.caramos = self.tmp / "caramos"
        (self.tmp / "mint-info").write_text('RELEASE=22.3\nEDITION="Cinnamon"\n', encoding="utf-8")
        self.tools = self.tmp / "bin"  # nothing of the computer that runs the test: no dconf, no session bus
        self.tools.mkdir()
        for name in ("dconf", "gsettings", "pgrep", "pkill"):
            (self.tools / name).write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
            (self.tools / name).chmod(0o755)

    def install(self, *plugins: str) -> None:
        for name in plugins:
            (self.plugins / f"{name}.desktop").write_text("[Xfce Panel]\n", encoding="utf-8")

    def on_mint(self) -> None:
        shutil.copy(DATA / "mint-artwork-1.9.3-xfce4-panel.xml", self.system / CHANNELS / "xfce4-panel.xml")

    def caramos_xfce(self) -> None:
        """CaramOS's own Xfce: its default bars and its plugins."""
        (self.caramos / CHANNELS).mkdir(parents=True)
        shutil.copy(CARAMOS_PANEL, self.caramos / CHANNELS)
        self.install(*CARAMOS_PLUGINS)

    def account(self, preset: str = "caramos-dark", **more: object) -> None:
        """An account with a look of CaramOS Looks in use."""
        look = json.loads((APP / "presets" / f"{preset}.json").read_text(encoding="utf-8"))
        (self.look / "active.json").write_text(json.dumps({"schema": 1, "preset": preset, "restore": False, "pins":
                                                           look.get("pins"), "variant": look["variant"],
                                                           "modules": look["modules"], **more}), encoding="utf-8")

    def python(self, code: str, *args: str, desktop: str = "XFCE", **run: object) -> subprocess.CompletedProcess[str]:
        given = {"caramos": [str(self.tmp / "none"), str(self.caramos)], "plugins": str(self.plugins),
                 "writes": str(self.writes), "system": str(self.tmp / "system.json"),
                 "mint": str(self.tmp / "mint-info")}
        dirs = [self.caramos] * self.caramos.is_dir() + [self.system]
        return subprocess.run(
            [sys.executable, "-c", XFCONF + code, str(APP), json.dumps(given), *args], capture_output=True, text=True,
            env={"HOME": str(self.home), "PATH": str(self.tools), "XDG_CURRENT_DESKTOP": desktop, "LANG": "vi_VN.UTF-8",
                 "XDG_CONFIG_DIRS": ":".join(map(str, dirs)), "XDG_RUNTIME_DIR": str(self.tmp),
                 "XDG_DATA_DIRS": str(self.tmp / "share"), "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent"}, **run)

    def engine(self, *args: str, **run: object) -> subprocess.CompletedProcess[str]:
        return self.python(MAIN, *args, **run)

    def changed(self) -> list[str]:
        return self.writes.read_text(encoding="utf-8").splitlines() if self.writes.exists() else []

    def assert_as_before(self, before: dict[str, bytes]) -> None:
        now = self.files()
        self.assertEqual([], sorted(name for name in {*before, *now} if before.get(name) != now.get(name)))

    def files(self) -> dict[str, bytes]:
        """The account's files, but for the engine's lock, which is empty."""
        return {str(f.relative_to(self.home)): f.read_bytes() for f in self.home.rglob("*")
                if f.is_file() and f.name != "lock"}


class NothingIsTouchedTests(BesideCase):
    def test_the_first_login_leaves_the_bar_alone(self) -> None:
        (self.look / "first-run").write_text("# a new account\n", encoding="utf-8")
        before = self.files()
        for defaults in ("Xfce's own", "Linux Mint's"):
            with self.subTest(defaults=defaults):
                self.engine("first-login")
                self.assertEqual([], self.changed())
                # Its first Cinnamon login is still the first one, with the new look and the question.
                self.assert_as_before(before)
            self.on_mint()

    def test_the_first_login_of_caramos_xfce_opens_in_the_look(self) -> None:
        """Also where the parts come later: nothing of the logins before stands in the way."""
        (self.look / "first-run").write_text("# a new account\n", encoding="utf-8")
        self.engine("first-login")
        self.assertFalse((self.look / "active.json").exists())
        self.caramos_xfce()
        done = self.engine("first-login")
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual("caramos-dark", json.loads((self.look / "active.json").read_text(encoding="utf-8"))["preset"])
        self.assertEqual({"1": ["1", "100", "3", "5", "6"], "2": ["2"]}, self.bars())

    def bars(self) -> dict[str, list[str]]:
        root = ElementTree.parse(self.own_bars).getroot()
        panels = root.find("property[@name='panels']")
        return {n.get("value"): [v.get("value") for v in panels.findall(
            f"property[@name='panel-{n.get('value')}']/property[@name='plugin-ids']/value")]
            for n in panels.findall("value")}

    def test_no_command_changes_the_look_of_cinnamon_or_the_bar(self) -> None:
        """An account with a look on Cinnamon opens Xfce: a login, the Control Center's and CaramOS Looks's commands.
        Its bar is Xfce's own, which xfce4-panel copies into the account at the first start."""
        self.own_bars.parent.mkdir(parents=True)
        shutil.copy(DATA / "xfce4-panel-4.18-default.xml", self.own_bars)
        self.account("mac-dark")
        (self.look / "history").mkdir()
        shutil.copy(self.look / "active.json", self.look / "history/000001.json")
        (self.look / "pending").write_text('{"since": 0}', encoding="utf-8")  # still asks at the next Cinnamon login
        look = (self.look / "active.json").read_text(encoding="utf-8")
        (self.tmp / "system.json").write_text(look, encoding="utf-8")  # a look for every account
        before = self.files()
        for args in (["session"], ["repair"], ["refresh"], ["system", "login"], ["active"], ["undo"], ["variant", "light"],
                     ["preset", "win-light", "--partial"], ["apply"], ["set", "taskbar.icon=40"], ["auto-dark"],
                     ["daily-photo"], ["panel-above"], ["repair-undo"]):
            with self.subTest(args):
                done = self.engine(*args, input=look, timeout=60)
                self.assertNotIn("Traceback", done.stderr)
                self.assertEqual([], self.changed())
                self.assert_as_before(before)
        done = self.engine("preset", "win-light")
        self.assertEqual((10, "CaramOS Looks chưa dùng được trong Xfce\n"), (done.returncode, done.stderr))

    def test_what_changes_nothing_still_answers(self) -> None:
        self.assertIn("presets", json.loads(self.engine("list").stdout))
        self.assertEqual(0, self.engine("css", "win-dark").returncode)

    def test_only_in_an_xfce_session_without_caramos_xfce(self) -> None:
        ask = "print(engine.xfce_beside())\n"
        self.assertEqual("True\n", self.python(ask).stdout)
        for desktop in ("X-Cinnamon", ""):  # its Cinnamon session; root, from pkexec
            self.assertEqual("False\n", self.python(ask, desktop=desktop).stdout)
        self.caramos_xfce()
        self.assertEqual("False\n", self.python(ask).stdout)
        for name in CARAMOS_PLUGINS:  # CaramOS Xfce without one of its plugins stays with what it had
            (self.plugins / f"{name}.desktop").unlink()
        self.assertEqual("False\n", self.python(ask).stdout)

    def test_cinnamon_beside_caramos_xfce(self) -> None:
        """The other way round: without CaramOS's Start menu a look's bar had no Start button."""
        ask = "print(engine.cinnamon_beside(), engine.beside())\n"
        self.assertEqual("False False\n", self.python(ask, desktop="X-Cinnamon").stdout)
        self.caramos_xfce()
        self.assertEqual("True True\n", self.python(ask, desktop="X-Cinnamon").stdout)
        for desktop in ("XFCE", ""):
            self.assertEqual("False False\n", self.python(ask, desktop=desktop).stdout)
        self.account()
        (self.look / "first-run").write_text("# a new account\n", encoding="utf-8")
        before = self.files()
        for args in (["first-login"], ["repair"], ["refresh"], ["system", "login"], ["variant", "light"]):
            with self.subTest(args):
                done = self.engine(*args, desktop="X-Cinnamon")
                self.assertNotIn("Traceback", done.stderr)
                self.assert_as_before(before)
        done = self.engine("preset", "win-light", desktop="X-Cinnamon")
        self.assertEqual((10, "CaramOS Looks chưa dùng được trong Cinnamon\n"), (done.returncode, done.stderr))
        (self.tmp / "share/cinnamon/applets/Cinnamenu@json").mkdir(parents=True)  # CaramOS's Cinnamon came too
        self.assertEqual("False False\n", self.python(ask, desktop="X-Cinnamon").stdout)

    def test_the_login_script_starts_nothing(self) -> None:
        """caramos-look-login: no animations, look for every account or repair, unless CaramOS's Xfce is here: 1.x has
        its bars in /etc/xdg, the package caramos-settings-xfce in /usr/share."""
        script = (ROOT / "usr/share/caramos-ota/look-system/caramos-look-login").read_text(encoding="utf-8")
        ran, copy = self.tmp / "ran", self.tmp / "login"
        for name in ("motion", "engine", "session"):
            (self.tmp / f"{name}.py").write_text(f"open({str(ran)!r}, 'a').write('{name} ')", encoding="utf-8")
        script = script.replace("look=/usr/share/caramos-ota/customize", f"look={self.tmp}", 1).replace(
            "/usr/bin/python3", sys.executable)
        folders = [self.tmp / "1x", self.tmp / "package"]
        for folder, path in zip(folders, ("/etc/xdg/caramos-xfce", "/usr/share/caramos/xfce")):
            file = f"{path}/{CHANNELS}/xfce4-panel.xml"
            self.assertEqual(1, script.count(file), file)
            script = script.replace(file, str(folder))
        copy.write_text(script, encoding="utf-8")
        self.account()

        def login(desktop: str) -> str:
            ran.unlink(missing_ok=True)
            (self.look / "motion-machine").unlink(missing_ok=True)
            subprocess.run(["sh", str(copy)], env={"HOME": str(self.home), "PATH": "/usr/bin:/bin",
                                                   "XDG_CURRENT_DESKTOP": desktop}, check=True)
            return ran.read_text(encoding="utf-8") if ran.exists() else ""

        self.assertEqual("", login("XFCE"))
        self.assertEqual("motion ", login("X-Cinnamon"))
        for folder in folders:
            folder.touch()
            self.assertEqual("motion session ", login("XFCE"))
            folder.unlink()

    def test_light_or_dark_by_the_hour_starts_no_python_every_five_minutes(self) -> None:
        """auto-dark.sh, which the account's timer runs: a switch that is due waits for the account's next Cinnamon
        session. The engine would refuse it, and the switch would be due again five minutes later, all day."""
        script = (ROOT / "usr/share/caramos-ota/customize/auto-dark.sh").read_text(encoding="utf-8")
        ran, copy = self.tmp / "ran", self.tmp / "auto-dark.sh"
        folders = [self.tmp / "1x", self.tmp / "package"]
        for folder, path in zip(folders, ("/etc/xdg/caramos-xfce", "/usr/share/caramos/xfce")):
            file = f"{path}/{CHANNELS}/xfce4-panel.xml"
            self.assertEqual(1, script.count(file), file)
            script = script.replace(file, str(folder))
        copy.write_text(script, encoding="utf-8")
        (self.tmp / "engine.py").write_text(f"import sys\nopen({str(ran)!r}, 'a').write(sys.argv[1])", encoding="utf-8")
        self.look.mkdir(parents=True, exist_ok=True)
        due = self.look / "auto-dark.next"

        def switched(desktop: str, when: str = "1") -> bool:
            ran.unlink(missing_ok=True)
            due.write_text(when + "\n", encoding="utf-8")
            subprocess.run(["sh", str(copy)], check=True, env={
                "HOME": str(self.home), "PATH": "/usr/bin:/bin", "DISPLAY": ":7", "XDG_CURRENT_DESKTOP": desktop})
            self.assertEqual(when + "\n", due.read_text(encoding="utf-8"))   # still due for Cinnamon
            return ran.exists()

        self.assertFalse(switched("XFCE"))
        self.assertTrue(switched("X-Cinnamon"))
        self.assertFalse(switched("X-Cinnamon", "99999999999"))
        for folder in folders:
            folder.touch()
            self.assertTrue(switched("XFCE"))
            folder.unlink()


class WhatThePersonSeesTests(BesideCase):
    def test_no_question_at_the_first_login_and_cinnamon_still_asks(self) -> None:
        """The welcome (caramos_ota.welcome) and CaramOS Looks's own chooser both ask engine.first_run_wanted()."""
        mark = self.look / "first-run"
        mark.write_text("# a new account\n", encoding="utf-8")
        ask = "print(engine.first_run_wanted())\n"
        for more in ("", "a look for every account"):
            if more:
                (self.tmp / "system.json").write_text("{}", encoding="utf-8")
            self.assertEqual("False\n", self.python(ask).stdout, more)
            self.assertTrue(mark.exists(), more)
        (self.tmp / "system.json").unlink()
        self.assertEqual("True\n", self.python(ask, desktop="X-Cinnamon").stdout)
        self.caramos_xfce()
        self.assertEqual("True\n", self.python(ask).stdout)

    def test_the_words_are_there_in_both_languages(self) -> None:
        english = json.loads((APP / "en.json").read_text(encoding="utf-8"))
        words = self.python("print(*engine.beside_words(), sep='\\n')\n").stdout.splitlines()
        self.assertEqual(3, len(words))
        for text in words:
            self.assertIn(text, english)

    def test_caramos_looks_opens_its_notice_there(self) -> None:
        """The window needs GTK 4, which the package's build does not have: what do_activate() opens."""
        source = (APP / "customize.py").read_text(encoding="utf-8")
        self.assertIn("            win = Beside(self) if engine.beside() else firstrun.Chooser(self) if self.first_run "
                      "else Window(self)\n", source)
        self.assertIn("        if files and files[0].get_path() and isinstance(self.props.active_window, Window):\n", source)


class BrokenBarTests(BesideCase):
    """The bar that 1.6.0 and 1.6.0.1 left is Xfce's own again, once, when nothing of it is anybody else's."""

    def left_by(self, name: str, preset: str = "caramos-dark") -> None:
        self.own_bars.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(DATA / name, self.own_bars)
        self.account(preset)
        self.mark.parent.mkdir(parents=True, exist_ok=True)
        self.mark.touch()
        (self.mark.parent / "whisker-before.json").write_text('{"view-mode": null}', encoding="utf-8")  # there was none

    def change(self, *changes: tuple[str, str]) -> None:
        text = self.own_bars.read_text(encoding="utf-8")
        for old, new in changes:
            self.assertEqual(1, text.count(old), old)
            text = text.replace(old, new)
        self.own_bars.write_text(text, encoding="utf-8")

    def refresh(self) -> dict[str, object]:
        """The login step, and the account's panel file after it: {property: value}."""
        done = self.engine("refresh")
        self.assertEqual((0, ""), (done.returncode, done.stderr))
        with mock.patch.dict(os.environ, {"XDG_CONFIG_DIRS": str(self.tmp / "none")}):
            from test_customize_packaging import vendored
            return vendored("xfce").xml_values(self.home / ".config", "xfce4-panel")

    def test_on_linux_mints_bar(self) -> None:
        self.on_mint()
        self.left_by("1.6.0.1-on-mint.xml")
        values = self.refresh()
        self.assertEqual([], [p for p in values if p.startswith("/panels") or p == "/configver"])
        self.assertEqual({"/plugins/plugin-3/items", "/plugins/plugin-5/items"}, set(values))  # xfce4-panel's own
        self.assertFalse(self.mark.exists())
        self.assertEqual("caramos-dark", json.loads((self.look / "active.json").read_text(encoding="utf-8"))["preset"])

    def test_on_xfces_own_bar(self) -> None:
        """Without a bar of its own and a version of the settings, xfce4-panel starts from its default.xml."""
        self.left_by("1.6.0.1-on-plain-xfce.xml")
        self.assertEqual({}, self.refresh())

    def test_a_look_that_cinnamon_has_replaced_since(self) -> None:
        """The account's look is that of Cinnamon too: the one on this bar is in the looks before it."""
        self.on_mint()
        self.left_by("1.6.0.1-on-mint.xml")
        (self.look / "history").mkdir()
        shutil.copy(self.look / "active.json", self.look / "history/000001.json")
        self.account("mac-dark")
        self.assertNotIn("/panels", self.refresh())

    def test_anything_of_the_person_stays(self) -> None:
        size = '<property name="position" type="string" value="p=12;x=0;y=0"/>\n      <property name="length" type="empty"/>'
        for what, changes in (
            ("a plugin added", [('<value type="int" value="6"/>', '<value type="int" value="6"/><value type="int" value="23"/>')]),
            ("a plugin taken away", [('        <value type="int" value="6"/>\n', "")]),
            ("the plugins in another order", [('<value type="int" value="3"/>', '<value type="int" value="5"/>'),
                                              ('<value type="int" value="5"/>\n        <value type="int" value="5"/>',
                                               '<value type="int" value="5"/>\n        <value type="int" value="3"/>')]),
            ("the bar at the top", [(size, size.replace("p=12", "p=11"))]),
            ("a third bar", [('<value type="int" value="2"/>\n    <property name="panel-1"',
                              '<value type="int" value="2"/><value type="int" value="3"/><property name="panel-1"')]),
            ("hides by itself", [('name="autohide-behavior" type="uint" value="0"/>\n      <property name="background-image"',
                                  'name="autohide-behavior" type="uint" value="2"/>\n      <property name="background-image"')]),
            ("a setting no look has", [('<property name="enter-opacity" type="empty"/>',
                                        '<property name="enter-opacity" type="uint" value="60"/>')]),
        ):
            with self.subTest(what):
                self.on_mint()
                self.left_by("1.6.0.1-on-mint.xml")
                self.change(*changes)
                before = self.own_bars.read_text(encoding="utf-8")
                self.refresh()
                self.assertEqual(before, self.own_bars.read_text(encoding="utf-8"))
                self.assertFalse(self.mark.exists())  # looked at once

    def test_not_a_bar_of_a_look_that_this_account_never_had(self) -> None:
        self.on_mint()
        self.left_by("1.6.0.1-on-mint.xml", preset="mac-dark")
        self.assertIn("/panels", self.refresh())

    def test_not_on_caramos_xfce(self) -> None:
        self.caramos_xfce()
        self.left_by("1.6.0.1-on-mint.xml")
        self.assertIn("/panels", self.refresh())
        self.assertTrue(self.mark.exists())

    def test_not_while_the_settings_of_caramos_xfce_are_away(self) -> None:
        """caramos-settings-xfce removed, a login, installed again: the bars of the look are there as before."""
        (self.tmp / "mint-info").write_text('EDITION="Xfce"\n', encoding="utf-8")
        self.on_mint()
        self.caramos_xfce()
        (self.look / "first-run").write_text("# a new account\n", encoding="utf-8")
        self.assertEqual(0, self.engine("first-login").returncode)
        before = self.own_bars.read_text(encoding="utf-8")
        shutil.rmtree(self.caramos)
        self.refresh()
        self.assertEqual(before, self.own_bars.read_text(encoding="utf-8"))
        self.assertTrue(self.mark.exists())

    def test_the_login_hook_runs_it_whatever_was_refreshed_before(self) -> None:
        """A Cinnamon login after the update came first and did the refresh: the bar of Xfce is still broken."""
        hook = (ROOT / "etc/X11/Xsession.d/97caramos-look-refresh").read_text(encoding="utf-8")
        ran, engine = self.tmp / "ran", self.tmp / "engine.py"
        engine.write_text(f"import sys; open({str(ran)!r}, 'a').write(sys.argv[1])", encoding="utf-8")
        folders = [self.tmp / "1x", self.tmp / "package"]
        # The mark of an update is this test's own too: one that a test before it left on the computer (as root) made
        # the first login refresh.
        for real, copy in ((f"/etc/xdg/caramos-xfce/{CHANNELS}/xfce4-panel.xml", folders[0]),
                           (f"/usr/share/caramos/xfce/{CHANNELS}/xfce4-panel.xml", folders[1]),
                           ("/usr/share/caramos-ota/customize/engine.py", engine),
                           ("/var/lib/caramos-ota/look-sources-changed", self.tmp / "look-sources-changed")):
            self.assertEqual(1, hook.count(real), real)
            hook = hook.replace(real, str(copy))
        script = self.tmp / "hook"
        script.write_text(hook, encoding="utf-8")
        self.account()

        def login(desktop: str) -> str:
            ran.unlink(missing_ok=True)
            done = subprocess.run(["sh", "-c", 'set -e; . "$1"; echo on', "sh", str(script)], capture_output=True, text=True,
                                  env={"HOME": str(self.home), "PATH": "/usr/bin:/bin", "XDG_CURRENT_DESKTOP": desktop})
            self.assertEqual("on\n", done.stdout, done.stderr)
            return ran.read_text(encoding="utf-8") if ran.exists() else ""

        self.assertEqual("", login("XFCE"))
        self.mark.parent.mkdir(parents=True)
        self.mark.touch()
        self.assertEqual("refresh", login("XFCE"))
        self.assertEqual("", login("X-Cinnamon"))
        for folder in folders:
            folder.touch()
            self.assertEqual("", login("XFCE"))
            folder.unlink()


if __name__ == "__main__":
    unittest.main()
