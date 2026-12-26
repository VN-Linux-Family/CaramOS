"""Opening the Update Center again raises the window that is open (caramos_ota_notifier.one_window)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "usr/lib/python3/dist-packages"

# On a session bus of its own: nobody there, then a window that answers, then nobody again.
TWO_STARTS = """
import subprocess
import sys

from gi.repository import GLib
from caramos_ota_notifier import one_window

class Window:
    def set_startup_id(self, value): print("id", value)
    def present(self): print("present"); GLib.idle_add(loop.quit)

assert one_window.raise_open_window() is False
loop = GLib.MainLoop()
one_window.answer_for(Window(), lambda: print("raised"))
second = subprocess.Popen([sys.executable, "-c",
    "import sys; from caramos_ota_notifier import one_window; sys.exit(0 if one_window.raise_open_window('launch_TIME7') else 1)"])
GLib.timeout_add_seconds(20, loop.quit)
loop.run()
print("second", second.wait(20))
"""


def has_gi() -> bool:
    return subprocess.run([sys.executable, "-c", "from gi.repository import Gio"], capture_output=True).returncode == 0


class OneWindowTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("dbus-run-session") and has_gi(), "needs dbus-run-session and python3-gi")
    def test_the_second_start_raises_the_first_window(self) -> None:
        done = subprocess.run(["dbus-run-session", "--", sys.executable, "-c", TWO_STARTS],
                              env={**os.environ, "PYTHONPATH": str(PACKAGES), "PYTHONDONTWRITEBYTECODE": "1"},
                              capture_output=True, text=True, timeout=60)
        self.assertEqual("id launch_TIME7\npresent\nraised\nsecond 0\n", done.stdout, done.stderr)

    @unittest.skipUnless(has_gi(), "needs python3-gi")
    def test_without_a_session_bus_the_window_opens(self) -> None:
        code = ("from caramos_ota_notifier import one_window\n"
                "assert one_window.raise_open_window() is False\none_window.answer_for(None)")
        environment = {**os.environ, "PYTHONPATH": str(PACKAGES), "PYTHONDONTWRITEBYTECODE": "1",
                       "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent/bus"}
        done = subprocess.run([sys.executable, "-c", code], env=environment, capture_output=True, text=True, timeout=60)
        self.assertEqual(0, done.returncode, done.stderr)


if __name__ == "__main__":
    unittest.main()
