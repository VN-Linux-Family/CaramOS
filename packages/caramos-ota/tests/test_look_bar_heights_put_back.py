"""CaramOS Looks on Cinnamon: an account whose second bar got Cinnamon's height from 1.6.0 gets the look's back, once,
at the first login after the update (G1-1 of the review of 24/12; test_look_bar_heights.py has the fault itself).

Everything else stays as it is: what a person set by hand, another desktop, an account without a look. The dconf here is
the real one, on a D-Bus of its own."""

from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_customize_packaging import APP, vendored
from test_look_bar_heights import ONE_BAR, Cinnamon

KEYS = ("panels-height", "panels-autohide", "panels-enabled")
APPLETS = "enabled-applets"
# The engine's own refresh, without the parts that need a Cinnamon or make pictures.
RUN = """
import pathlib, sys
from unittest import mock
sys.path.insert(0, sys.argv[1])
import apply, engine
with mock.patch.object(engine, "desktop", return_value=sys.argv[2]), mock.patch.object(engine, "extension_files"), \\
        mock.patch.object(engine, "refresh_glass"), mock.patch.object(engine, "refresh_layer"), \\
        mock.patch("xfce.parts_here", return_value=True), \\
        mock.patch.multiple(apply, refresh_copies=lambda: [], drop_mac_app_tiles=mock.DEFAULT,
                            mac_solid_tray=mock.DEFAULT, round_app_icons=mock.DEFAULT):
    engine.refresh()
"""
# The engine's own run() back to CaramOS's look, without what it changes on a desktop.
CHOOSE = """
import sys
from unittest import mock
sys.path.insert(0, sys.argv[1])
import apply, engine
with mock.patch.object(engine, "desktop", return_value=sys.argv[2]), mock.patch("autodark.off"), \\
        mock.patch("xfce.save_orig", return_value={}), mock.patch("xfce.caramos_look", return_value={}), \\
        mock.patch("download.prune"), mock.patch.multiple(engine, compose=lambda *a, **k: ("", ""),
            wallpaper_path=lambda *a: None, apply_xfce=mock.DEFAULT, ensure_extension=mock.DEFAULT, write_css=mock.DEFAULT), \\
        mock.patch.multiple(apply, save_orig=lambda: {}, caramos=mock.DEFAULT, apply=mock.DEFAULT):
    engine.run({}, "light", restore=True)
"""


@unittest.skipUnless(shutil.which("dconf") and shutil.which("dbus-run-session"), "needs dconf and dbus-run-session")
class PutBackTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = vendored("engine")
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-bars-")))
        self.conf = self.home / ".config/caramos/look"
        self.conf.mkdir(parents=True)
        self.state = self.home / ".local/share/caramos/look"

    def look(self, preset: str, **options: object) -> dict:
        """The look as active.json and history have it; options: of its taskbar."""
        look = self.engine.load_preset(preset)
        taskbar = {**look["modules"]["taskbar"], **options}
        return {"schema": 1, "preset": preset, "restore": False, "variant": look["variant"],
                "modules": {**look["modules"], "taskbar": taskbar}}

    def bars(self, look: dict) -> dict[str, list[str]]:
        mods = self.engine.load_modules()
        out = self.engine.layout(mods, self.engine.resolve(mods, look["modules"], look["variant"]))
        return {key: out[key] for key in KEYS}

    def crooked(self, look: dict, before: dict[str, list[str]]) -> dict[str, list[str]]:
        """What Cinnamon left when 1.6.0 set the look on a desktop with the bars `before`."""
        cinnamon = Cinnamon(before)
        for key in ("panels-enabled", "panels-height", "panels-autohide"):
            cinnamon.gset("org.cinnamon", key, self.bars(look)[key])
        return cinnamon.rest()

    def use(self, look: dict | str) -> None:
        text = look if isinstance(look, str) else json.dumps(look)
        (self.conf / "active.json").write_text(text, encoding="utf-8")

    def had(self, *looks: dict) -> None:
        for n, look in enumerate(looks, start=1):
            (self.conf / "history").mkdir(exist_ok=True)
            (self.conf / f"history/{n:06d}.json").write_text(json.dumps(look), encoding="utf-8")

    def session(self, *command: object) -> subprocess.CompletedProcess[str]:
        env = {"PATH": os.environ["PATH"], "HOME": str(self.home), "LC_ALL": "C.UTF-8"}
        return subprocess.run(["dbus-run-session", "--", *map(str, command)], check=True, capture_output=True, text=True,
                              timeout=60, env=env)

    def applets(self, look: dict) -> list[str]:
        mods = self.engine.load_modules()
        return self.engine.layout(mods, self.engine.resolve(mods, look["modules"], look["variant"]))[APPLETS]

    def with_applets(self, look: dict, now: dict[str, list[str]]) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
        applets = self.applets(look)
        return {**self.bars(look), APPLETS: applets}, {**now, APPLETS: applets}

    def person_sets(self, bars: dict[str, list[str]]) -> None:
        """Without a word about the applets: those of the look in active.json. None: the account has no list."""
        if APPLETS not in bars:
            try:
                bars = {**bars, APPLETS: self.applets(json.loads((self.conf / "active.json").read_text(encoding="utf-8")))}
            except (OSError, ValueError, KeyError, TypeError):  # no look, or a broken record of it
                pass
        keys = self.home / "keys"
        keys.mkdir(exist_ok=True)
        text = "[org/cinnamon]\n" + "".join(f"{k}={v}\n" for k, v in bars.items() if v is not None)
        (keys / "user").write_text(text, encoding="utf-8")
        (self.home / ".config/dconf").mkdir(exist_ok=True)
        subprocess.run(["dconf", "compile", self.home / ".config/dconf/user", keys], check=True)

    def login(self, bars: dict[str, list[str]] | None = None, desktop: str = "cinnamon") -> dict[str, list[str]]:
        """The bars after the login, when they were `bars` before it. What refresh() said is in self.said."""
        if bars is not None:
            self.person_sets(bars)
        refreshed = self.state / "refreshed"
        refreshed.unlink(missing_ok=True)
        said = self.session(sys.executable, "-IB", "-c", RUN, APP, desktop).stderr
        self.said = "".join(line + "\n" for line in said.splitlines() if not line.startswith("dbus-daemon["))
        self.assertTrue(refreshed.exists(), "the next login would try again")
        lines = self.session("dconf", "dump", "/org/cinnamon/").stdout.splitlines()
        return {k: ast.literal_eval(v) for k, _, v in (line.partition("=") for line in lines) if k in KEYS}

    def test_the_machines_own_values(self) -> None:
        mac = self.look("mac-dark")
        self.use(mac)
        crooked = {"panels-height": ["1:56", "2:40"], "panels-autohide": ["1:false", "2:false"],
                   "panels-enabled": ["1:0:bottom", "2:0:top"]}
        self.assertEqual(crooked, self.crooked(mac, ONE_BAR))
        self.assertEqual({"panels-height": ["1:84", "2:26"], "panels-autohide": ["1:intel", "2:false"],
                          "panels-enabled": ["1:0:bottom", "2:0:top"]}, self.login(crooked))
        self.assertEqual("", self.said)

    def test_every_look_that_brings_a_bar_from_every_look_with_one(self) -> None:
        """Without a login each: which pairs of lists the engine takes for Cinnamon's."""
        presets = [p.stem for p in sorted(self.engine.PRESETS.glob("*.json"))]
        looks = {p: self.look(p) for p in presets}
        two = {p for p in presets if len(self.bars(looks[p])["panels-enabled"]) == 2}
        self.assertEqual({"mac-dark", "mac-light", "unity-dark", "unity-light"}, two)
        mods = self.engine.load_modules()
        for new in sorted(two):
            for old in sorted(set(presets) - two):
                with self.subTest(old=old, new=new):
                    now = self.crooked(looks[new], self.bars(looks[old]))
                    self.assertTrue(self.engine.cinnamon_wrote(mods, *self.with_applets(looks[new], now)))
            for old in sorted(two):
                self.assertFalse(self.engine.cinnamon_wrote(mods, *self.with_applets(looks[new], self.bars(looks[old]))))

    def test_from_a_look_of_the_persons_own(self) -> None:
        """A bar with a height and a hiding no look of CaramOS has: the history knows it."""
        mac, own = self.look("mac-light"), self.look("caramos", pad=15, autohide="true")
        self.assertEqual((["1:70"], ["1:true"]), tuple(self.bars(own)[k] for k in KEYS[:2]))
        now = self.crooked(mac, self.bars(own))
        self.assertEqual((["1:70", "2:40"], ["1:true", "2:false"]), tuple(now[k] for k in KEYS[:2]))
        self.use(mac)
        self.had(own)
        self.assertEqual(self.bars(mac), self.login(now))

    def test_a_broken_record_in_the_history(self) -> None:
        """Those before the one that explains the bars: CaramOS's own looks do not (they are looked at first)."""
        mac, own = self.look("mac-light"), self.look("caramos", pad=15)
        self.use(mac)
        self.had({"modules": 5, "variant": "light"}, [], {"restore": True}, own)
        self.assertEqual(self.bars(mac), self.login(self.crooked(mac, self.bars(own))))

    def test_a_write_that_fails_is_tried_again_after_the_next_update(self) -> None:
        mac = self.look("mac-dark")
        self.use(mac)
        crooked = self.crooked(mac, ONE_BAR)
        shim = self.home / "bin/dconf"
        shim.parent.mkdir()
        shim.write_text(f'#!/bin/sh\n[ "$1" != load ] || exit 1\nexec {shutil.which("dconf")} "$@"\n', encoding="utf-8")
        shim.chmod(0o755)
        with mock.patch.dict(os.environ, PATH=f"{shim.parent}:{os.environ['PATH']}"):
            self.assertEqual(crooked, self.login(crooked))
        self.assertIn("the heights of the look's bars stay as they are", self.said)
        self.assertEqual(self.bars(mac), self.login())

    def test_bars_that_a_purge_set_aside(self) -> None:
        """Looked at once they are back (apply.put_back_set_aside), not at a login on Mint's desktop in between."""
        mac = self.look("mac-dark")
        self.use(mac)
        aside, applets = self.home / ".config/dconf/user.caramos-removed", self.home / "applets"
        aside.parent.mkdir(parents=True)
        aside.write_text("[org/cinnamon]\n" + "".join(f"{k}={v}\n" for k, v in
                                                         {**self.crooked(mac, ONE_BAR), APPLETS: self.applets(mac)}.items()),
                         encoding="utf-8")
        away = RUN.replace("    engine.refresh()", f"    apply.APPLETS = (apply.APPLETS[0], pathlib.Path({str(applets)!r}))\n"
                                                   "    engine.refresh()")
        with mock.patch.dict(globals(), RUN=away):
            self.assertEqual({"panels-height": ["1:40"]}, self.login({"panels-height": ["1:40"], APPLETS: None}))
            (applets / "Cinnamenu@json").mkdir(parents=True)
            self.assertEqual(self.bars(mac), self.login())

    def test_a_dock_whose_hiding_never_came(self) -> None:
        """1.6.0.1 left "1:false" under the macOS look, with the right heights: no choice of a person looks like that."""
        mac = self.look("mac-light")
        self.use(mac)
        for lists in (["1:false"], None):
            with self.subTest(lists):
                shutil.rmtree(self.state, ignore_errors=True)
                self.assertEqual(self.bars(mac), self.login({**self.bars(mac), "panels-autohide": lists}))

    def test_the_persons_own_stay(self) -> None:
        mac = self.look("mac-dark")
        self.use(mac)
        self.had({**self.engine.OWN})
        crooked, right = self.crooked(mac, ONE_BAR), self.bars(mac)
        for name, bars in {
            "nothing wrong": right,
            "a Dock of another height": {**right, "panels-height": ["1:72", "2:26"]},
            "a top bar of 40": {**right, "panels-height": ["1:84", "2:40"]},
            "both heights, the Dock hides as in the look": {**right, "panels-height": ["1:56", "2:40"]},
            "a Dock that stays": {**right, "panels-autohide": ["1:false", "2:false"]},
            "a height no look has": {**crooked, "panels-height": ["1:60", "2:40"]},
            "the top bar made higher": {**crooked, "panels-height": ["1:56", "2:44"]},
            "the Dock set to hide": {**crooked, "panels-autohide": ["1:true", "2:false"]},
            "a third bar": {"panels-height": ["1:56", "2:40", "3:40"], "panels-enabled":
                            [*right["panels-enabled"], "3:0:left"],
                            "panels-autohide": ["1:false", "2:false", "3:false"]},
            "a bar taken away": {**crooked, "panels-enabled": ["1:0:bottom"]},
            "the bars at other edges": {**crooked, "panels-enabled": ["1:0:left", "2:0:top"]},
        }.items():
            with self.subTest(name):
                shutil.rmtree(self.state, ignore_errors=True)
                self.assertEqual(bars, self.login(bars))
                self.assertEqual("", self.said)

    def test_a_top_bar_added_by_hand(self) -> None:
        """A look picked on Xfce is in active.json too, and Cinnamon gives a bar added by hand the same values: its
        applets are not the look's (DH-3 of the review). One applet taken off the look's own bar changes nothing."""
        for preset in ("mac-dark", "unity-dark"):
            look = self.look(preset)
            self.use(look)
            crooked, applets = self.crooked(look, ONE_BAR), self.applets(look)
            top = [entry for entry in applets if entry.startswith("panel2:")]
            own = self.applets(self.look("caramos"))
            for name, there, healed in (
                    ("an empty bar", own, False),
                    ("a bar with a clock", [*own[:-1], "panel2:right:0:calendar@cinnamon.org:31"], False),
                    ("the look's, one taken off", [entry for entry in applets if entry != top[-1]], True),
                    ("the look's, one more", [*applets, "panel2:left:9:weather@mockturtl:31"], True)):
                with self.subTest(preset=preset, name=name):
                    shutil.rmtree(self.state, ignore_errors=True)
                    self.assertEqual(self.bars(look) if healed else crooked, self.login({**crooked, APPLETS: there}))

    def test_who_has_no_such_look(self) -> None:
        crooked = self.crooked(self.look("mac-dark"), ONE_BAR)
        one_bar = self.look("caramos-dark")
        for name, look in {"no look": None, "CaramOS's own": self.engine.OWN, "one bar": one_bar}.items():
            with self.subTest(name):
                shutil.rmtree(self.state, ignore_errors=True)
                (self.conf / "active.json").unlink(missing_ok=True)
                if look:
                    self.use(look)
                self.assertEqual(crooked, self.login(crooked))
                self.assertEqual("", self.said)

    def test_not_on_xfce(self) -> None:
        """Nothing is written there, and the account's Cinnamon still gets its heights at a later refresh: the first
        login on Cinnamon after a later update, for this one has touched `refreshed`."""
        mac = self.look("mac-dark")
        self.use(mac)
        crooked = self.crooked(mac, ONE_BAR)
        self.assertEqual(crooked, self.login(crooked, "xfce"))
        self.assertEqual(self.bars(mac), self.login())

    def test_once(self) -> None:
        """Whoever sets the very same values afterwards keeps them, through every later update."""
        mac = self.look("mac-dark")
        self.use(mac)
        crooked = self.crooked(mac, ONE_BAR)
        self.assertEqual(self.bars(mac), self.login(crooked))
        self.assertEqual(self.bars(mac), self.login())
        self.assertEqual(crooked, self.login(crooked))

    def test_a_look_chosen_since_needs_no_look_at_its_heights(self) -> None:
        """apply.set_bars() writes them right: what stands there later is the person's. A look on Xfce says nothing."""
        for desktop, seen in (("xfce", False), ("cinnamon", True)):
            with self.subTest(desktop):
                self.session(sys.executable, "-IB", "-c", CHOOSE, APP, desktop)
                self.assertTrue((self.state / "refreshed").exists())
                self.assertEqual(seen, (self.state / "bar-heights-seen").exists())
        mac = self.look("mac-dark")
        self.use(mac)
        crooked = self.crooked(mac, ONE_BAR)
        self.assertEqual(crooked, self.login(crooked))

    def test_a_broken_record_of_the_look_does_not_stop_the_login(self) -> None:
        mac = self.look("mac-dark")
        crooked = self.crooked(mac, ONE_BAR)
        for text in ("{", '{"restore": false}', '{"modules": 5, "variant": "dark"}'):
            with self.subTest(text):
                self.use(text)
                self.assertEqual(crooked, self.login({**crooked, APPLETS: self.applets(mac)}))
                self.assertIn("the heights of the look's bars stay as they are", self.said)
        self.use(mac)  # mended since: the next update's refresh looks again
        self.assertEqual(self.bars(mac), self.login())


if __name__ == "__main__":
    unittest.main()
