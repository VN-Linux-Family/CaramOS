"""The apps a person pinned to the bar are theirs: no change in CaramOS Looks writes over them, not of a size nor of the
whole look. Pins nobody touched are the look's and go with it (seen on 27/12/2026: the calculator, pinned by the person,
was gone after a change of the icons' size).

engine.run() is the real one. What it hands to the desktop is taken here, and the desktop's own files are kept as
Cinnamon and docklike keep them: Cinnamon deletes the window list's settings when a look has none on its bars."""

from __future__ import annotations

import importlib.util
import json
import os
import pathlib
import tempfile
import unittest
from unittest import mock

from test_customize_packaging import vendored

CALC, TEXT = "org.gnome.Calculator.desktop", "org.x.editor.desktop"
FIRST = ["firefox.desktop", "nemo.desktop", "caramos-app-center.desktop"]


class Bar:
    """What both desktops need for engine.run(): an own home, and nothing of the computer that runs the tests."""
    kind = ""

    def setUp(self) -> None:
        self.apply, self.engine, self.xfce = vendored("apply"), vendored("engine"), vendored("xfce")
        self.home = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-pins-")))
        home = pathlib.Path.home()
        for module in (self.engine, self.apply, self.xfce, vendored("wallimg"), vendored("autodark")):
            for name, value in list(vars(module).items()):
                if isinstance(value, pathlib.Path) and value.is_relative_to(home) and not value.is_relative_to(
                        self.engine.HERE):
                    self.put(module, name, self.home / value.relative_to(home))
        self.apps = self.home / "apps"
        self.apps.mkdir()
        for app in (*FIRST, CALC, TEXT, "cinnamon-settings.desktop", "xfce-settings-manager.desktop",
                    "xviewer.desktop", "org.gnome.Terminal.desktop", "xfce4-terminal.desktop"):
            (self.apps / app).touch()  # no Zalo and no ONLYOFFICE, which the CaramOS look pins too
        nothing, download = (lambda *_a, **_k: None), vendored("download")
        for module, names in ((download, ("ensure", "prune")),
                              (self.apply, ("drop_mac_app_tiles", "mac_solid_tray", "round_app_icons",
                                            "solid_flameshot_tray")),
                              (self.engine, ("wallpaper_path", "menu_glass", "ensure_extension", "write_css",
                                             "own_half_uri", "xfce_tray_icons", "xfce_user_gtk"))):
            for name in names:
                self.put(module, name, nothing)
        for name, value in (("desktop", lambda: self.kind), ("by_hand", dict), ("keep_own_wallpaper", lambda o: o),
                            ("compose", lambda *_a, **_k: ("", "")), ("compose_xfce", lambda *_a, **_k: ""),
                            ("types_with_ibus", lambda: False), ("plugin_features", set), ("APP_DIRS", (self.apps,)),
                            ("is_admin", lambda: False), ("SYSTEM_LOOK", self.home / "system.json"),
                            ("SYSTEM_LOCK", self.home / "lock"), ("live_keys", dict), ("OPEN_MARK", self.home / "open")):
            self.put(self.engine, name, value)
        self.put(download, "wanted", lambda *_a: [])
        self.put(self.xfce, "screen_width", lambda: 1920)
        self.engine.CONF.mkdir(parents=True)
        self.mods = self.engine.load_modules()
        self.orig = self.first_orig()

    def put(self, module, name, value) -> None:
        self.enterContext(mock.patch.object(module, name, value))

    # what the person does
    def pick(self, look: str) -> None:
        p = self.engine.load_preset(look)
        self.engine.run(json.loads(json.dumps(p["modules"])), p["variant"], p.get("pins"), p.get("restore", False),
                        preset_id=look)

    def change(self, slot: str, **options) -> None:
        a = json.loads(self.engine.ACTIVE.read_text(encoding="utf-8"))
        a["modules"][slot].update(options)
        self.engine.run(a["modules"], a["variant"], a.get("pins"), preset_id=a["preset"])

    def older_record(self) -> None:
        """active.json as CaramOS Looks left it before it kept track of the pins."""
        a = json.loads(self.engine.ACTIVE.read_text(encoding="utf-8"))
        self.engine.ACTIVE.write_text(json.dumps({k: v for k, v in a.items() if not k.startswith("pins-")}),
                                      encoding="utf-8")

    def cut_off(self, look: str) -> None:
        """A change that ends before the bar has the look's apps: the computer was switched off."""
        module, name = (self.engine, "apply_xfce") if self.kind == "xfce" else (self.apply, "apply")
        with mock.patch.object(module, name, side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.pick(look)

    def look_has(self, look: str) -> list[str]:
        """The pins of a look, as an account that never touched them sees them."""
        pins = self.engine.load_preset(look).get("pins")
        return [p for p in (self.engine.xfce_pins(pins) if self.kind == "xfce" else pins) if (self.apps / p).exists()]

    def seen(self) -> list[str]:
        return [p for p in self.pins() if (self.apps / p).exists()]

    # -------------------------------------------------------------------------------- the same on both desktops

    def test_a_size_keeps_the_pins_as_the_person_left_them(self) -> None:
        self.pick("caramos")
        mine = [CALC, *[p for p in self.pins() if p != "nemo.desktop"]]  # one more, one away, another order
        self.pin(mine)
        for size in (48, 56):
            self.change("taskbar", apps_icon=size)
            self.assertEqual(mine, self.pins())
        self.change("windows", buttons="mac")
        self.assertEqual(mine, self.pins())

    def test_every_app_taken_away_stays_away(self) -> None:
        self.pick("caramos")
        self.pin([])
        self.change("taskbar", apps_icon=48)
        self.assertEqual([], self.pins())
        self.pick("mac-light")
        self.assertEqual([], self.pins())

    def test_another_look_and_back(self) -> None:
        self.pick("caramos")
        mine = [CALC, *FIRST[1:]]
        self.pin(mine)
        for look in ("win-light", "mac-dark", "unity-light", "hypr-light", "caramos-classic", "win-dark", "caramos"):
            self.pick(look)
            if look != "hypr-light" or self.kind == "xfce":
                self.assertEqual(mine, self.pins(), look)
        while self.engine.history():  # Hoàn tác, all the way
            self.engine.back(False)
        self.assertEqual(mine, self.pins())

    def test_undo_with_the_person_s_own_picture(self) -> None:
        self.pick("caramos")
        mine = [CALC, "nemo.desktop"]
        self.pin(mine)
        self.put(self.engine, "wallpaper_path", lambda *_a: self.home / "own.jpg")
        self.put(self.engine, "wallpaper_tone", lambda _pic: None)
        self.put(self.engine, "wallpaper_top_tone", lambda _pic: None)
        self.put(self.engine, "wallpaper_with_effects", lambda _sel, pic: pic)
        for look in ("hypr-light", "win-light"):  # the first has no window list on Cinnamon
            p = self.engine.load_preset(look)
            self.engine.run(p["modules"], p["variant"], p.get("pins"), preset_id=look, own_wallpaper=True)
        self.assertEqual(mine, self.pins())

    def test_pins_nobody_touched_go_with_the_look(self) -> None:
        for look in ("caramos", "win-light", "mac-light", "hypr-light", "mac-dark", "unity-dark", "caramos"):
            self.pick(look)
            if look != "hypr-light":
                self.assertEqual(self.look_has(look), self.seen(), look)
        self.pick("caramos-classic")
        self.assertEqual(self.default, self.pins())
        self.pick("mac-light")
        self.assertEqual(self.look_has("mac-light"), self.seen())
        self.engine.back(False)
        self.assertEqual(self.default, self.pins())

    def test_pins_from_before_the_first_look(self) -> None:
        mine = [TEXT, "firefox.desktop"]
        self.pin(mine)
        self.orig = self.first_orig()
        for look in ("mac-light", "caramos-classic", "win-light"):
            self.pick(look)
            self.assertEqual(mine, self.pins(), look)

    def test_the_record_of_an_older_caramos_looks(self) -> None:
        for touched in (False, True):
            self.pick("win-light")
            if touched:
                self.pin([*self.pins(), "xviewer.desktop"])
            now = self.pins()
            self.older_record()
            self.pick("mac-light")
            self.assertEqual(now if touched else self.look_has("mac-light"), self.seen())

    def test_an_app_removed_or_installed_is_no_change_by_the_person(self) -> None:
        self.pick("win-light")
        (self.apps / CALC).unlink()
        self.pick("caramos")
        self.assertEqual(self.look_has("caramos"), self.seen())
        (self.apps / "zalo.desktop").touch()  # the CaramOS look pins it: it was not there when the look came
        self.pick("mac-light")
        self.assertEqual(self.look_has("mac-light"), self.seen())

    def test_an_older_record_and_an_app_installed_since(self) -> None:
        for app in ("zalo.desktop", "onlyoffice-desktopeditors.desktop"):
            self.pick("caramos")
            if self.kind == "cinnamon":  # its window list drops an app that is not there
                self.pin(self.seen())
            self.older_record()
            (self.apps / app).touch()
            self.pick("mac-light")
            self.assertEqual(self.look_has("mac-light"), self.seen(), app)

    def test_an_older_record_and_an_app_taken_away(self) -> None:
        (self.apps / "zalo.desktop").touch()
        self.pick("caramos")
        self.pin([p for p in self.seen() if p != "zalo.desktop"])  # as many as CaramOS itself pins
        mine = self.pins()
        self.assertEqual(self.default, mine)
        self.older_record()
        later = (self.apps / "zalo.desktop").lstat().st_ctime + 60
        os.utime(self.engine.ACTIVE, (later, later))
        self.pick("mac-light")
        self.assertEqual(mine, self.pins())

    def test_an_app_taken_away_that_was_updated_since(self) -> None:
        self.pick("win-light")
        mine = [p for p in self.pins() if p != CALC]
        self.pin(mine)
        (self.apps / CALC).unlink()
        (self.apps / CALC).touch()
        self.change("taskbar", apps_icon=48)
        self.assertEqual(mine, self.pins())

    def test_an_app_the_bar_dropped_and_that_came_since(self) -> None:
        self.pick("caramos")
        self.pin(self.seen())
        (self.apps / "zalo.desktop").touch()
        self.pick("mac-light")
        self.assertEqual(self.look_has("mac-light"), self.seen())

    def test_a_change_cut_off(self) -> None:
        for mine in (None, [CALC, "nemo.desktop"], []):
            for before in ("caramos", "hypr-light"):
                self.pick("caramos")
                if mine is not None:
                    self.pin(mine)
                self.pick(before)
                self.cut_off("win-light")
                self.cut_off("mac-light")
                self.pick("win-light")
                self.assertEqual(self.look_has("win-light") if mine is None else mine, self.seen(), before)
                self.pick("mac-light")
                self.assertEqual(self.look_has("mac-light") if mine is None else mine, self.seen(), before)

    def test_pins_changed_after_a_change_that_was_cut_off(self) -> None:
        self.pick("caramos")
        self.cut_off("win-light")
        self.pin([CALC, TEXT])
        self.pick("win-light")
        self.assertEqual([CALC, TEXT], self.pins())

    def test_restore_brings_the_look_s_own_pins(self) -> None:
        """"Khôi phục giao diện CaramOS" (caramos-restore-look): the one place where the person asks for ours."""
        self.pick("caramos")
        self.pin([])
        self.engine.commands(["preset", "caramos", "--look-pins"])
        self.assertEqual(self.look_has("caramos"), self.seen())
        self.pick("mac-light")  # and the list is nobody's again
        self.assertEqual(self.look_has("mac-light"), self.seen())
        self.pin([CALC])
        self.engine.commands(["preset", "caramos-classic", "--look-pins"])
        self.assertEqual(self.default, self.pins())

    def test_restore_of_an_account_whose_bar_was_empty_before_its_first_look(self) -> None:
        self.pin([])
        self.orig = self.first_orig()
        self.pick("win-light")
        self.engine.commands(["preset", "caramos-classic", "--look-pins"])
        self.assertEqual(self.default, self.pins())
        self.pick("win-light")
        self.assertEqual(self.look_has("win-light"), self.seen())

    def test_a_look_for_every_account(self) -> None:
        look = self.engine.load_preset("win-light")
        mine = [CALC, "firefox.desktop"]
        for lock in (False, True):
            self.pick("caramos")
            self.pin(mine)
            self.engine.SYSTEM_LOOK.write_text(f"set by the administrator, {lock}", encoding="utf-8")
            if lock:
                self.engine.SYSTEM_LOCK.touch()
            with mock.patch.object(self.engine, "read_look_json", lambda *_a: (
                    {"preset": "win-light", "restore": False, "variant": "light", "modules": look["modules"],
                     "pins": look["pins"]}, [])):
                self.assertTrue(self.engine.system_login())
            self.assertEqual(self.look_has("win-light") if lock else mine, self.seen())


@unittest.skipUnless(importlib.util.find_spec("gi"), "no GLib here, which writes Cinnamon's settings")
class CinnamonPins(Bar, unittest.TestCase):
    kind = "cinnamon"
    default = [*FIRST, "cinnamon-settings.desktop"]

    def setUp(self) -> None:
        super().setUp()
        self.put(self.apply, "save_orig", lambda: json.loads(json.dumps(self.orig)))
        self.put(self.apply, "apply", self.applied)
        self.applets = [f"panel1:center:0:{':'.join(self.apply.GWL)}"]
        self.put(self.apply, "gs_shown", lambda _schema, key: str(self.applets) if key == "enabled-applets" else "")

    def first_orig(self) -> dict:
        applet = self.home / "applet"
        applet.mkdir(exist_ok=True)
        (applet / "settings-schema.json").write_text(json.dumps(
            {"pinned-apps": {"type": "generic", "default": ["firefox.desktop"]}}), encoding="utf-8")
        (applet / "settings-override.json").write_text(json.dumps(
            {"pinned-apps": {"default": self.default, "override-props": True}}), encoding="utf-8")
        self.put(self.apply, "xlet_dir", lambda _uuid: applet)
        return {"gs": {}, "menu": {}, "calendar": {}, "pins": self.pins()}

    def pins(self) -> list[str]:
        return self.apply.applet_value(*self.apply.GWL, "pinned-apps")

    def pin(self, pins: list[str]) -> None:
        file = self.apply.spice_file(*self.apply.GWL)
        data = json.loads(file.read_text(encoding="utf-8"))
        data["pinned-apps"]["value"] = pins
        file.write_text(json.dumps(data), encoding="utf-8")

    def applied(self, look: dict) -> None:
        self.applets = look["enabled-applets"]
        if any(f":{self.apply.GWL[0]}:" in a for a in look["enabled-applets"]):
            self.pin(look["pins"])
        else:
            self.apply.spice_file(*self.apply.GWL).unlink()

    def test_the_window_list_off_and_on_again(self) -> None:
        for mine in (None, [CALC, "nemo.desktop"], []):
            self.pick("caramos")
            if mine is not None:
                self.pin(mine)
            self.change("taskbar", tasks=False)
            self.assertNotIn("pinned-apps", "".join(f.read_text() for f in self.apply.SPICES.rglob("1.json")))
            self.change("taskbar", apps_icon=48)
            self.change("taskbar", tasks=True)
            self.assertEqual(self.look_has("caramos") if mine is None else mine, self.seen())


    def test_an_older_record_of_a_look_without_the_window_list(self) -> None:
        mine = [CALC, "nemo.desktop"]
        self.pin(mine)
        self.orig = self.first_orig()
        self.pick("hypr-light")
        self.older_record()
        for look in ("win-light", "mac-light"):
            self.pick(look)
            self.assertEqual(self.look_has(look), self.seen(), look)
        self.pick("caramos-classic")
        self.assertEqual(mine, self.pins())  # as before the first look

    def test_the_window_list_taken_off_by_hand_and_the_bars_repaired(self) -> None:
        self.pick("win-light")
        self.applets = [a for a in self.applets if self.apply.GWL[0] not in a]
        self.apply.spice_file(*self.apply.GWL).unlink()
        self.change("taskbar", apps_icon=48)  # repair() runs the look in use again, as this does
        self.assertEqual(self.look_has("win-light"), self.seen())
        self.pick("mac-light")
        self.assertEqual(self.look_has("mac-light"), self.seen())

    def test_the_same_account_on_xfce(self) -> None:
        mine = [CALC, "nemo.desktop"]
        self.pick("caramos")
        self.pin(mine)
        self.pick("hypr-light")
        with mock.patch.object(self.engine, "desktop", lambda: "xfce"), \
                mock.patch.object(self.xfce, "docklike_defaults", lambda: {"pinned": "firefox;nemo;"}), \
                mock.patch.object(self.xfce, "save_orig", lambda: {"pins": "firefox;nemo;"}), \
                mock.patch.object(self.xfce, "xml_channel", lambda _name: {}), \
                mock.patch.object(self.engine, "apply_xfce") as applied:
            self.assertNotEqual(mine, self.engine.pins_by_hand({"pins": "firefox;nemo;"}))
            self.pick("win-light")
        applied.assert_called_once()
        self.pick("win-light")
        self.assertEqual(mine, self.pins())


class XfcePins(Bar, unittest.TestCase):
    kind = "xfce"
    default = [*FIRST, "xfce-settings-manager.desktop"]

    def setUp(self) -> None:
        super().setUp()
        self.put(self.xfce, "save_orig", lambda: dict(self.orig))
        self.put(self.engine, "apply_xfce", self.applied)
        self.put(self.xfce, "xml_channel", lambda _name: {})

    def first_orig(self) -> dict:
        self.put(self.xfce, "docklike_defaults", lambda: {"pinned": self.text(self.default), "iconSize": "32"})
        return {"pins": (self.xfce.read_rc(self.xfce.DOCKLIKE) or self.xfce.docklike_defaults())["pinned"]}

    @staticmethod
    def text(pins: list[str]) -> str:
        return "".join(p.removesuffix(".desktop") + ";" for p in pins)

    def pins(self) -> list[str]:
        rc = self.xfce.read_rc(self.xfce.DOCKLIKE) or self.xfce.docklike_defaults()
        return [f"{p}.desktop" for p in rc["pinned"].split(";") if p]

    def pin(self, pins: list[str]) -> None:
        rc = self.xfce.read_rc(self.xfce.DOCKLIKE) or self.xfce.docklike_defaults()
        self.xfce.write_rc(self.xfce.DOCKLIKE, {**rc, "pinned": self.text(pins)})

    def applied(self, look: dict, orig: dict, _gtk: str | None) -> None:
        """As write_panels() and caramos_panels() leave docklike's file."""
        rc = self.xfce.docklike_values(self.xfce.fitted(look["panels"], look["dock"])[1] if look.get("panels") else None)
        if not look.get("panels") and orig.get("pins"):
            rc["pinned"] = orig["pins"]
        self.xfce.write_rc(self.xfce.DOCKLIKE, rc)

    def test_the_apps_before_the_names_of_the_windows_are_the_person_s(self) -> None:
        self.pick("win-light")
        self.pin([CALC, "nemo.desktop"])
        layouts = []
        real = self.engine.xfce_layout
        with mock.patch.object(self.engine, "xfce_layout", lambda *a, **k: layouts.append(real(*a, **k)) or layouts[-1]):
            self.change("taskbar", apps_labels=True)
        own = json.dumps([p.get("own") for p in layouts[-1]])
        self.assertIn(CALC, own)
        self.assertNotIn("firefox", own)
        self.assertEqual([CALC, "nemo.desktop"], self.pins())


if __name__ == "__main__":
    unittest.main()
