"""The sizes on the bar in CaramOS Looks: a size picked there shows, by itself, in every look and on both editions."""

import ast
import json
import re
import types
import unittest
from pathlib import Path
from unittest import mock

from test_customize_packaging import vendored

CUSTOMIZE = Path(__file__).resolve().parents[1] / "usr/share/caramos-ota/customize"
download, engine = vendored("download"), vendored("engine")
LOOKS = ("caramos", "caramos-classic", "win-light", "mac-light", "unity-light", "hypr-light")


def of_window(*names, **known):
    """The named methods of customize.py's Window, without GTK: known is what they find beside engine and download."""
    tree = ast.parse((CUSTOMIZE / "customize.py").read_text(encoding="utf-8"))
    window = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Window")
    window.bases, window.decorator_list = [], []
    window.body = [n for n in window.body if isinstance(n, ast.FunctionDef) and n.name in names]
    scope = {"engine": engine, "download": download, "AUTO_APPLY_MS": 800, **known}
    exec(compile(ast.Module([window], []), "customize.py", "exec"), scope)
    return scope["Window"]()


class SizesOnTheBar(unittest.TestCase):
    def setUp(self):
        self.mods = engine.load_modules()

    def look(self, name, **parts):
        preset = engine.load_preset(name)
        chosen = json.loads(json.dumps(preset["modules"]))
        for slot, options in parts.items():
            chosen[slot.replace("_", "-")].update(options)
        return engine.resolve(self.mods, chosen, preset["variant"])

    def test_a_change_waits_for_the_button_only_while_a_set_is_missing(self):
        timers = []
        glib = types.SimpleNamespace(timeout_add=lambda ms, _call: timers.append(ms) or 7, source_remove=lambda _id: None)
        window = of_window("_schedule_auto", "_missing_sets", GLib=glib)
        window.mods, window._sel = self.mods, lambda: self.look("caramos", taskbar={"apps_icon": 56})
        window._auto_apply = lambda: False
        window.dirty, window.locked, window.applying = True, False, False
        window._new_since = lambda: True
        window._sync_buttons = window._waits_for_button = lambda: False
        window.status = types.SimpleNamespace(set_label=lambda _text: None)
        self.assertTrue(download.wanted(self.mods, window._sel()), "the CaramOS look has sets of its own")
        for here, timer in ((True, 7), (False, 0)):
            window.keep_timer = window.auto_timer = 0
            with mock.patch.object(download, "here", return_value=here):
                window._schedule_auto()
            self.assertEqual(timer, window.auto_timer, f"sets on the computer: {here}")
        self.assertEqual([800], timers)

    def test_the_start_button_has_one_size_and_a_bar_that_holds_it(self):
        look = self.look("caramos")
        own = look["taskbar"]["start_icon"]
        self.assertEqual(own, engine.start_room(look["taskbar"], look["start-button"]["size"], own))
        height = {}
        for size in (24, 36, 48, 64, 80):
            room = engine.start_room(look["taskbar"], size, own)
            sel = self.look("caramos", start_button={"size": size}, taskbar={"start_icon": room})
            self.assertEqual(size, engine.start_size(self.mods, sel))
            height[size] = int(engine.layout(self.mods, sel)["panels-height"][0].split(":")[1])
            strip = height[size] - 2 * sel["taskbar"]["float"]
            css = engine.compose(self.mods, sel, "light", build=False)[0]
            circle = css[css.index("a circle round the khế"):]
            margin = int(re.search(r"margin: (\d+)px 4px;", circle).group(1))
            self.assertLessEqual(size, strip - 2 * margin, f"{size} px is cut off")
        self.assertEqual((56, 56), (height[24], height[36]), "the look's own bar")
        self.assertEqual(sorted(height.values()), list(height.values()))

    def test_the_bar_holds_the_start_button_whatever_moves(self):
        window = of_window("_set", "_hold_start", "_reset_target", "_reset_part", "_unreset_part", json=json,
                           tr=lambda text: text, Adw=mock.MagicMock(), GLib=mock.MagicMock())
        preset = engine.load_preset("caramos")
        window.mods, window.toasts = self.mods, mock.MagicMock()
        window.state = {"modules": json.loads(json.dumps(preset["modules"])), "variant": "light", "edited": False}
        window._sel = lambda: engine.resolve(self.mods, window.state["modules"], "light")
        window._reset_base = lambda: (preset["modules"], "CaramOS")
        window._changed = window._rerender = lambda: None
        window._parts_changed = lambda _edited: None

        def seen():
            look = window._sel()
            height = int(engine.layout(self.mods, look)["panels-height"][0].split(":")[1])
            return engine.start_size(self.mods, look), height - 2 * look["taskbar"]["float"]
        window._set("taskbar", "apps_icon", 80)
        window._set("start-button", "size", 72)
        window._set("taskbar", "apps_icon", 28)
        self.assertEqual((72, 80), seen(), "smaller apps leave Start its room")
        window._reset_part(["taskbar"], "")
        self.assertEqual((72, 80), seen(), "the bar's page reset")
        before = json.loads(json.dumps({"start-button": window.state["modules"]["start-button"]}))
        window._reset_part(["start-button"], "")
        self.assertEqual((36, 48), seen(), "Start's page reset: the look's own bar again")
        window._unreset_part(before, True)
        self.assertEqual((72, 80), seen(), "its toast's Hoàn tác")

    def test_among_the_apps_start_is_as_big_as_they_are(self):
        sel = self.look("win-light", taskbar={"apps_icon": 48})
        self.assertTrue(engine.start_with_apps(sel))
        self.assertEqual(48, engine.start_size(self.mods, sel))
        self.assertFalse(engine.start_with_apps(self.look("caramos")))

    def test_every_look_takes_every_size_on_both_editions(self):
        slider = next(o for o in self.mods["taskbar"]["blocks"]["options"] if o["key"] == "apps_icon")
        for name in LOOKS:
            for size in (slider["min"], 32, 40, 48, 64, slider["max"]):
                sel = self.look(name, taskbar={"apps_icon": size})
                near = engine.legacy_sel(self.mods, sel, "light")
                self.assertEqual(size, near["taskbar"]["icon"], (name, size))
                panel = next(p for p in engine.xfce_layout(self.mods, near, None, engine.xfce_trays(self.mods, sel))
                             if p["slot"] == "taskbar")
                self.assertEqual(size, panel["icon"], (name, size))
                self.assertGreater(panel["size"], size, (name, size))

    def test_xfce_draws_a_start_button_of_its_own_no_bigger_than_its_place(self):
        self.assertEqual(40, engine.xfce_start_size(self.mods, self.look("caramos", start_button={"size": 80})))
        self.assertEqual(64, engine.xfce_start_size(self.mods, self.look("win-light", taskbar={"apps_icon": 64})))
        size = next(o for o in self.mods["start-button"]["khe"]["options"] if o["key"] == "size")
        self.assertEqual((80, 40), (size["max"], engine.xfce_option(size)["max"]))


if __name__ == "__main__":
    unittest.main()
