"""CaramOS Looks on Xfce: a look writes its wallpaper for every screen that is plugged in, one that came later too, which
has no property of its own yet and showed another picture; what a screen has besides the picture stays as it is."""

from __future__ import annotations

import subprocess
import sys
import unittest
from unittest import mock

from test_customize_packaging import APP, vendored

XRANDR = """Screen 0: minimum 320 x 200, current 3840 x 1080, maximum 16384 x 16384
eDP-1 connected primary 1920x1080+0+0 (normal left inverted right x axis y axis) 344mm x 194mm
HDMI-1 connected 1920x1080+1920+0 (normal left inverted right x axis y axis) 527mm x 296mm
DP-1 disconnected (normal left inverted right x axis y axis)
"""
LAPTOP, SECOND = (f"/backdrop/screen0/monitor{name}/workspace0" for name in ("eDP-1", "HDMI-1"))


@vendored(APP / "xfce.py")
class ScreensTests(unittest.TestCase):
    def written(self, live: bool) -> dict:
        with mock.patch.object(sys, "path", [str(APP), *sys.path]):
            import xfce
        written = {}
        with mock.patch.object(xfce, "live", lambda: live), \
                mock.patch.object(xfce, "props", lambda channel, base="/": [f"{LAPTOP}/image-style", f"{LAPTOP}/last-image"]), \
                mock.patch.object(xfce, "get", lambda channel, prop: "1"), \
                mock.patch.object(xfce, "put", lambda channel, prop, kind, value: written.update({prop: value})), \
                mock.patch.object(xfce.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, XRANDR, "")):
            xfce.set_wallpaper("/new.jpg")
        return written

    def test_a_screen_that_came_later_gets_the_picture(self) -> None:
        for live in (True, False):
            with self.subTest(live=live):
                self.assertEqual({f"{LAPTOP}/last-image": "/new.jpg", f"{SECOND}/last-image": "/new.jpg",
                                  f"{SECOND}/color-style": 0, f"{SECOND}/image-style": 5}, self.written(live))


if __name__ == "__main__":
    unittest.main()
