"""The first login after an update on Xfce: the stylesheet of the look is made for the bar as it stands. The panel's own
settings and docklike's keep what the last change of look wrote, and that can be another size than the one picked: up to
CaramOS 1.7.0.3 a bar drew its apps no bigger than 32, 40 or 48 px, whatever was picked (seen on 26/12/2026: 44 picked,
the bar for 32, the stylesheet for 44, so the Start button and the pills shrank)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_customize_packaging import vendored

LOOKS = ("caramos", "win-light", "mac-light", "unity-light", "hypr-light")


class BarAsItStands(unittest.TestCase):
    def setUp(self) -> None:
        self.engine, self.xfce = vendored("engine"), vendored("xfce")
        home = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-sizes-")))
        self.enterContext(mock.patch.object(self.xfce, "DOCKLIKE", home / "docklike-2.rc"))
        # The marks under the apps are drawn here, not in the home of whoever runs this: Launchpad's build has none.
        self.enterContext(mock.patch.object(vendored("wallimg"), "CACHE", home / "wall"))
        self.width = self.enterContext(mock.patch.object(self.xfce, "screen_width", return_value=1920))
        self.mods = self.engine.load_modules()

    def look(self, name: str, **bar) -> tuple[dict, dict]:
        preset = json.loads(json.dumps(self.engine.load_preset(name)))
        a = {"modules": preset["modules"], "variant": preset["variant"], "pins": preset.get("pins")}
        a["modules"]["taskbar"].update(bar)
        a["modules"] = self.engine.resolve(self.mods, a["modules"], a["variant"])
        return a["modules"], a

    def written(self, sel: dict, a: dict) -> dict:
        """What a change to this look leaves in the panel's file (the values) and in docklike's."""
        near = self.engine.legacy_sel(self.mods, sel, a["variant"])
        dock = {"icon": int(near["taskbar"]["icon"]), "gap": int(near["taskbar"].get("gap", 16)),
                "pins": self.engine.xfce_pins(a["pins"])}
        panels = self.engine.xfce_layout(self.mods, near, a["pins"], self.engine.xfce_trays(self.mods, sel))
        panels, dock = self.xfce.fitted(panels, dock)
        self.xfce.write_rc(self.xfce.DOCKLIKE, self.xfce.docklike_values(dock))
        return {f"/panels/panel-{n}/{key}": str(p[at]) for n, p in enumerate(panels, start=1)
                for key, at in (("size", "size"), ("icon-size", "icon"))}

    def css(self, sel: dict, a: dict, fit: bool = True) -> str:
        self.engine.compose(self.mods, sel, a["variant"], build=False)
        return self.engine.compose_xfce(self.mods, sel, a["variant"], pins=a["pins"], fit=fit)

    def at_login(self, sel: dict, a: dict, values: dict) -> str:
        with mock.patch.object(self.xfce, "xml_channel", return_value=values):
            shown, fit = self.engine.bar_as_it_stands(self.mods, sel, a)
        return self.css(shown, a, fit)

    def test_a_size_that_was_never_drawn_gets_the_stylesheet_of_the_bar_that_is_there(self) -> None:
        for name in LOOKS:
            drawn, a = self.look(name, apps_icon=32)
            picked, b = self.look(name, apps_icon=64)
            values = self.written(drawn, a)
            self.assertNotEqual(self.css(drawn, a), self.css(picked, b), name)
            self.assertEqual(self.css(drawn, a), self.at_login(picked, b, values), name)
            self.assertEqual(64, picked["taskbar"]["apps_icon"], "what the person picked stays")

    def test_a_bar_made_higher_by_hand_does_not_hide_that(self) -> None:
        drawn, a = self.look("caramos", apps_icon=32)
        picked, b = self.look("caramos", apps_icon=44)
        values = {key: "70" if key.endswith("/size") else v for key, v in self.written(drawn, a).items()}
        self.assertEqual(self.css(drawn, a), self.at_login(picked, b, values))

    def test_nothing_moves_where_the_bar_has_the_size_picked(self) -> None:
        for name in LOOKS:
            for bar in ({}, {"apps_icon": 48}):
                sel, a = self.look(name, **bar)
                self.assertEqual(self.css(sel, a), self.at_login(sel, a, self.written(sel, a)), (name, bar))

    def test_icons_of_the_dock_or_bars_changed_by_hand_change_no_stylesheet(self) -> None:
        sel, a = self.look("caramos")
        values = self.written(sel, a)
        self.xfce.write_rc(self.xfce.DOCKLIKE, {"iconSize": "24"})
        self.assertEqual(self.css(sel, a), self.at_login(sel, a, values))
        for broken in ("", "x", "-4", "99999"):
            self.xfce.write_rc(self.xfce.DOCKLIKE, {"iconSize": broken})
            self.assertEqual(self.css(sel, a), self.at_login(sel, a, {}))
        self.xfce.DOCKLIKE.unlink()
        self.assertEqual(self.css(sel, a), self.at_login(sel, a, {}))

    def test_a_dock_made_smaller_for_its_screen_is_not_measured_again(self) -> None:
        """The macOS look without its top bar: more apps pinned since, or another screen at the login."""
        preset = self.engine.load_preset("mac-light")
        sel, a = self.look("mac-light", apps_icon=64)
        a["modules"]["topbar"] = {"use": "none"}
        sel = a["modules"] = self.engine.resolve(self.mods, a["modules"], preset["variant"])
        self.width.return_value = 1366
        values = self.written(sel, a)
        self.assertLess(int(self.xfce.read_rc(self.xfce.DOCKLIKE)["iconSize"]), 64, "the case needs a dock made smaller")
        then = self.css(sel, a)
        for width in (1024, 1366, 3840):
            self.width.return_value = width
            self.assertEqual(then, self.at_login(sel, a, values), width)


class TheLogin(unittest.TestCase):
    def test_refresh_makes_the_theme_layer_for_the_bar_as_it_stands(self) -> None:
        engine, xfce = vendored("engine"), vendored("xfce")
        shown = {"taskbar": {"apps_icon": 32}}
        with mock.patch.object(engine, "bar_as_it_stands", return_value=(shown, False)) as stands, \
                mock.patch.object(engine, "compose_xfce", return_value="css") as made, \
                mock.patch.object(engine, "compose", return_value=("", "gtk")), \
                mock.patch.object(engine, "xfce_look", return_value={"theme": "t", "css": "css"}), \
                mock.patch.object(xfce, "write_layer") as layer, \
                mock.patch.object(xfce, "xml_channel", return_value={"/Net/ThemeName": xfce.LAYERS[0]}):
            gtk = engine.refresh_layer({}, {"taskbar": {"apps_icon": 44}}, {"variant": "light"})
        stands.assert_called_once()
        self.assertEqual((shown, False), (made.call_args.args[1], made.call_args.kwargs["fit"]))
        layer.assert_called_once()
        self.assertEqual("gtk", gtk)


if __name__ == "__main__":
    unittest.main()
