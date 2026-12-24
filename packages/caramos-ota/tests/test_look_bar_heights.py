"""CaramOS Looks on Cinnamon: a look's bars keep the look's heights when the look brings a bar more.

The macOS look has two bars. Picked on a desktop with one, its Dock had a third of it below the edge of the screen, at
that login and at every later one (1.6.0 in a virtual machine, 24/12): the look wrote "panels-enabled" first and
"panels-height" right after it, and Cinnamon, building the second bar, found no height for it. It then takes its own
default and writes the whole list as it had read it (js/ui/panel.js, _getProperty), over the look's.

Cinnamon here is a few lines that do the same: at "panels-enabled" it reads both lists, and what it lacked is written
after everything the look writes without a pause."""

from __future__ import annotations

import unittest
from unittest import mock

from test_customize_packaging import vendored

DEFAULTS = {"panels-height": "40", "panels-autohide": "false"}  # panel.js, DEFAULT_PANEL_VALUES
ONE_BAR = {"panels-enabled": ["1:0:bottom"], "panels-height": ["1:56"], "panels-autohide": ["1:false"]}


class Cinnamon:
    """The three settings, and what Cinnamon does with them while it runs."""

    def __init__(self, settings: dict[str, list[str]]) -> None:
        self.settings = {key: list(value) for key, value in settings.items()}
        self.late: dict[str, list[str]] = {}

    def gset(self, schema: str, key: str, value: list[str]) -> None:
        assert schema == "org.cinnamon", schema
        old, self.settings[key] = self.settings[key], list(value)
        if key == "panels-enabled":
            for bar in {v.split(":")[0] for v in value} - {v.split(":")[0] for v in old}:
                for name, default in DEFAULTS.items():
                    now = self.late.get(name, self.settings[name])
                    if bar not in {v.split(":")[0] for v in now}:
                        self.late[name] = [*now, f"{bar}:{default}"]

    def rest(self) -> dict[str, list[str]]:
        """The settings once Cinnamon has done its work."""
        self.settings.update(self.late)
        self.late = {}
        return self.settings


class BarHeightTests(unittest.TestCase):
    def setUp(self) -> None:
        self.apply, self.engine = vendored("apply"), vendored("engine")

    def bars_of(self, preset: str) -> dict[str, list[str]]:
        mods = self.engine.load_modules()
        look = self.engine.load_preset(preset)
        out = self.engine.layout(mods, self.engine.resolve(mods, look["modules"], look["variant"]))
        return {key: out[key] for key in ONE_BAR}

    def after(self, look: dict[str, list[str]], before: dict[str, list[str]]) -> dict[str, list[str]]:
        cinnamon = Cinnamon(before)
        with mock.patch.object(self.apply, "gset", cinnamon.gset):
            self.apply.set_bars(look)
        return cinnamon.rest()

    def test_the_cinnamon_here_takes_the_heights_back(self) -> None:
        """The fault itself, with the order the look had."""
        look = self.bars_of("mac-light")
        cinnamon = Cinnamon(ONE_BAR)
        for key in ("panels-enabled", "panels-height", "panels-autohide"):
            cinnamon.gset("org.cinnamon", key, look[key])
        self.assertEqual(["1:56", "2:40"], cinnamon.rest()["panels-height"])  # as the virtual machine had it

    def test_a_look_with_a_bar_more_keeps_its_heights(self) -> None:
        for preset in ("mac-light", "mac-dark", "unity-dark"):
            with self.subTest(preset=preset):
                look = self.bars_of(preset)
                self.assertEqual(2, len(look["panels-enabled"]))
                self.assertEqual(look, self.after(look, ONE_BAR))

    def test_back_to_one_bar(self) -> None:
        look = self.bars_of("caramos-dark")
        self.assertEqual(look, self.after(look, self.bars_of("mac-light")))

    def test_the_bars_from_before_a_repair_go_back_the_same_way(self) -> None:
        keys = self.engine.PANEL_KEYS
        for name in DEFAULTS:
            self.assertLess(keys.index(name), keys.index("panels-enabled"))


if __name__ == "__main__":
    unittest.main()
