"""Print Screen copies the screen as it is, in real pixels, at 100 % and at 200 % (23/12/2026: on a 3840 x 2160 screen
at 200 % the picture was 7680 x 4320, three quarters of it black).

GDK has two ways to 200 %. With GDK_SCALE=2 the root window's size is in its own units (1920 x 1080); with the desktop's
setting (Gdk/WindowScalingFactor of XSETTINGS, on both editions) it is in real pixels, while Gdk.pixbuf_get_from_window
always takes its own units. So the pictures are taken on a virtual X server with a real settings daemon."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HELPER = Path(__file__).resolve().parents[1] / "usr/bin/caramos-print-screen"
TOOLS = ("Xvfb", "xsettingsd", "xsetroot")
# GDK's version too: with GTK 4 installed, gi takes GDK 4, which has no root window.
GTK = "import gi; gi.require_version('Gtk', '3.0'); gi.require_version('Gdk', '3.0'); from gi.repository import Gdk"
# Size, and the colour in the four corners, of what the program's capture() returns.
TAKE = """
import json, runpy, sys
picture = runpy.run_path(sys.argv[1])["capture"]()
width, height, row, step = picture.get_width(), picture.get_height(), picture.get_rowstride(), picture.get_n_channels()
data = picture.get_pixels()
corners = [list(data[y * row + x * step:][:3]) for x in (0, width - 1) for y in (0, height - 1)]
print(json.dumps([width, height, corners]))
"""
BLUE = [32, 64, 192]


def missing() -> str:
    """What this machine lacks for the pictures, or ''."""

    lacks = [tool for tool in TOOLS if shutil.which(tool) is None]
    if subprocess.run([sys.executable, "-c", GTK], capture_output=True, check=False).returncode:
        lacks.append("GTK 3 for Python")
    return ", ".join(lacks)


class SourceTests(unittest.TestCase):
    def test_the_scale_is_set_before_gdk_starts(self) -> None:
        source = HELPER.read_text(encoding="utf-8")
        self.assertLess(source.index('os.environ["GDK_SCALE"] = "1"'), source.index("\nimport gi"))


class PictureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        lacks = missing()
        # The checks of a pull request have them all (.github/workflows/pr-checks.yml); Launchpad's builder has none.
        if lacks and os.environ.get("CARAMOS_TEST_NEEDS_X") == "1":
            raise AssertionError("not installed: " + lacks)
        if lacks:
            raise unittest.SkipTest("not installed: " + lacks)

    def screen(self, size: str) -> None:
        """A virtual screen of this size, blue all over."""

        read, write = os.pipe()
        server = subprocess.Popen(["Xvfb", "-displayfd", str(write), "-screen", "0", f"{size}x24", "-nolisten", "tcp",
                                   "-noreset"], pass_fds=[write], stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        os.close(write)
        self.addCleanup(server.wait)
        self.addCleanup(server.terminate)
        with os.fdopen(read) as ready:
            number = ready.readline().strip()
        self.assertTrue(number, "Xvfb did not start")
        self.env = {name: value for name, value in os.environ.items()
                    if name not in ("GDK_SCALE", "GDK_DPI_SCALE", "WAYLAND_DISPLAY", "XAUTHORITY")}
        self.env.update(DISPLAY=f":{number}", GDK_BACKEND="x11")
        self.x("xsetroot", "-solid", "#%02x%02x%02x" % tuple(BLUE))

    def x(self, *command: str) -> str:
        return subprocess.run(command, env=self.env, check=True, capture_output=True, text=True, timeout=60).stdout

    def desktop_at_200(self) -> None:
        """The desktop's own setting, as csd-xsettings and xfsettingsd publish it."""

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        conf = Path(folder.name) / "xsettingsd.conf"
        conf.write_text("Gdk/WindowScalingFactor 2\nGdk/UnscaledDPI 98304\n", encoding="utf-8")
        daemon = subprocess.Popen(["xsettingsd", "-c", str(conf)], env=self.env, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        self.addCleanup(daemon.wait)
        self.addCleanup(daemon.terminate)
        scale = f"{GTK}; print(Gdk.get_default_root_window().get_scale_factor())"
        for _try in range(50):
            if self.x(sys.executable, "-c", scale).strip() == "2":
                return
            time.sleep(0.1)
        self.fail("the desktop is not at 200 %")

    def check(self, width: int, height: int, **env: str) -> None:
        run = subprocess.run([sys.executable, "-c", TAKE, str(HELPER)], env={**self.env, **env}, check=False,
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(0, run.returncode, run.stderr)
        self.assertEqual([width, height, [BLUE] * 4], json.loads(run.stdout))

    def test_100_and_200_percent(self) -> None:
        self.screen("1600x900")
        self.check(1600, 900)
        self.check(1600, 900, GDK_SCALE="2")
        self.desktop_at_200()
        self.check(1600, 900)
        self.check(1600, 900, GDK_SCALE="2")

    def test_a_size_that_200_percent_does_not_divide(self) -> None:
        self.screen("1367x769")
        self.desktop_at_200()
        self.check(1367, 769)


if __name__ == "__main__":
    unittest.main()
