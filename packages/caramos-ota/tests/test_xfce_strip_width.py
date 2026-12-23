"""A bar's strip follows the screen's width (M5 of the first Xfce trial of 1.7.0).

On Xfce a bar of a look with a strip ("Cách mép màn hình", "Một thanh nổi") has a picture as wide as the screen was
when the look was put on, full<width>-strip-<name>.png (engine.xfce_strips, wallimg.strip). After another resolution
the bar had a gap with two round ends at the old width. The login step (customize/session.py) now makes the picture
again at the screen's width when they differ, and the Control Center of xfce4-caramos-plugin runs the same step when
the screen changes in a session (`session.py strip-width`).

The package is built without Pillow (Launchpad, the ISO build), so only RestretchTests needs it; the others take a
picture of the new width that is there already. RestretchTests runs where Pillow is installed, as on a developer's
computer, and in caramos-looks (tests/test_xfce_strip_width.py), whose checks have it.
"""

from __future__ import annotations

import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    from PIL import Image
except ImportError:  # the package's build
    Image = None

from test_customize_packaging import APP, vendored

CHANNELS = "xfce4/xfconf/xfce-perchannel-xml"
NAME = "strip-0123456789ab-ba9876543210.png"
EDGE, HEIGHT = 18, 48


def strip_picture(width: int):
    """What wallimg.strip's stretched() makes: two ends of EDGE px with a pattern of their own, the middle column
    repeated between them."""
    pic = Image.new("RGBA", (width, HEIGHT), (20, 30, 40, 200))
    for x in range(EDGE):
        for y in range(HEIGHT):
            pic.putpixel((x, y), (x * 10, y * 4, 90, 255 if x > y // 3 else 0))
            pic.putpixel((width - 1 - x, y), (y * 5, x * 12, 60, 255 if x > y // 4 else 0))
    return pic


def panel_file(image: str, style: str = "2") -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<channel name="xfce4-panel" version="1.0">
  <property name="panels" type="array">
    <value type="int" value="1"/>
    <value type="int" value="2"/>
    <property name="panel-1" type="empty">
      <property name="background-style" type="uint" value="{style}"/>
      <property name="background-image" type="string" value="{image}"/>
      <property name="plugin-ids" type="array">
        <value type="int" value="1"/>
      </property>
    </property>
    <property name="panel-2" type="empty">
      <property name="background-style" type="uint" value="1"/>
    </property>
  </property>
</channel>
"""


class StripCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-strip-")))
        self.wall = self.tmp / "home/.config/caramos/look/build/wall"
        self.wall.mkdir(parents=True)
        self.old = self.wall / f"full1280-{NAME}"
        for width in (1280, 1920):  # restretch() takes a picture that is there
            (self.wall / f"full{width}-{NAME}").write_bytes(b"a picture")
        self.xfce, self.wallimg = vendored("xfce"), vendored("wallimg")
        self.put = mock.patch.object(self.xfce, "put").start()
        self.addCleanup(mock.patch.stopall)
        self.values = {"/panels": ["1", "2"], "/panels/panel-1/background-style": "2",
                       "/panels/panel-1/background-image": str(self.old), "/panels/panel-2/background-style": "1"}

    def width(self, value: int | None) -> mock.MagicMock:
        return mock.patch.object(self.xfce, "screen_width", return_value=value).start()


@unittest.skipIf(Image is None, "Pillow is not installed")
class RestretchTests(StripCase):
    def setUp(self) -> None:
        super().setUp()
        (self.wall / f"full1920-{NAME}").unlink()
        strip_picture(1280).save(self.old)

    def test_as_the_strip_would_be_made_at_that_width(self) -> None:
        for width in (1920, 1366, 800):
            with self.subTest(width=width):
                new = self.wallimg.restretch(self.old, width)
                self.assertEqual(new, self.wall / f"full{width}-{NAME}")
                with Image.open(new) as made:
                    self.assertEqual(made.convert("RGBA").tobytes(), strip_picture(width).tobytes())

    def test_what_cannot_be_made(self) -> None:
        self.assertIsNone(self.wallimg.restretch(self.old, 2 * EDGE))  # no room for the middle
        self.assertIsNone(self.wallimg.restretch(self.wall / f"full1280-{NAME}.missing", 1920))
        self.assertIsNone(self.wallimg.restretch(self.old, None))


class ScreenTests(StripCase):
    def test_another_width_gets_a_new_picture(self) -> None:
        self.width(1920)
        self.assertEqual(self.xfce.strips_to_screen(self.values), [1])
        self.put.assert_called_once_with("xfce4-panel", "/panels/panel-1/background-image", "string",
                                         str(self.wall / f"full1920-{NAME}"))

    def test_the_same_width_changes_nothing(self) -> None:
        self.width(1280)
        self.assertEqual(self.xfce.strips_to_screen(self.values), [])
        self.put.assert_not_called()

    def test_no_strip_asks_no_screen(self) -> None:
        asked = self.width(1920)
        for values in ({**self.values, "/panels/panel-1/background-style": "1"},
                       {**self.values, "/panels/panel-1/background-image": "/usr/share/backgrounds/a.png"}, {}):
            with self.subTest(values=values):
                self.assertEqual(self.xfce.strips_to_screen(values), [])
        asked.assert_not_called()
        self.put.assert_not_called()

    def test_without_a_display(self) -> None:
        self.width(None)
        self.assertEqual(self.xfce.strips_to_screen(self.values), [])
        self.put.assert_not_called()

    def test_in_a_session_it_asks_xfconfd(self) -> None:
        self.width(1920)
        with mock.patch.object(self.xfce, "get", side_effect=lambda channel, prop: self.values.get(prop)) as get:
            self.assertEqual(self.xfce.strips_to_screen(), [1])
        self.assertEqual(get.call_args_list[0].args, ("xfce4-panel", "/panels"))


class SessionTests(StripCase):
    def session(self, *args: str, files: bool = True) -> None:
        home = self.tmp / "home"
        (home / ".config/caramos/look/active.json").write_text("{}", encoding="utf-8")
        if files:
            (home / ".config" / CHANNELS).mkdir(parents=True)
            (home / ".config" / CHANNELS / "xfce4-panel.xml").write_text(panel_file(str(self.old)), encoding="utf-8")

        class Ran(Exception):
            pass

        environment = {"HOME": str(home), "XDG_CONFIG_DIRS": str(self.tmp / "none")}
        with mock.patch.dict(os.environ, environment), mock.patch.object(sys, "argv", ["session.py", *args]), \
                mock.patch.object(os, "execv", side_effect=Ran), mock.patch.object(self.xfce, "HOME", home), \
                mock.patch.object(self.xfce, "bars_broken", return_value=(None, {})), \
                mock.patch.object(self.xfce, "keep_middle_above", create=True), \
                mock.patch.object(self.xfce, "session_start", create=True):
            os.environ.pop("XDG_CONFIG_HOME", None)
            try:
                runpy.run_path(str(APP / "session.py"), run_name="__main__")
            except (Ran, SystemExit):
                pass

    def test_at_login(self) -> None:
        self.width(1920)
        self.session()
        self.put.assert_called_once_with("xfce4-panel", "/panels/panel-1/background-image", "string",
                                         str(self.wall / f"full1920-{NAME}"))

    def test_when_the_screen_changes(self) -> None:
        self.width(1920)
        with mock.patch.object(self.xfce, "get", side_effect=lambda channel, prop: self.values.get(prop)):
            self.session("strip-width", files=False)
        self.put.assert_called_once_with("xfce4-panel", "/panels/panel-1/background-image", "string",
                                         str(self.wall / f"full1920-{NAME}"))


if __name__ == "__main__":
    unittest.main()
