"""GTK 3 and GTK 4 cannot be in one process, and gi keeps the first one that a module asked for. Several test modules of
the Xfce parts take GTK 3 when they are imported, so in a whole run (`unittest discover`) GTK 3 is there before the first
test starts. A test that builds a page of the Update Center (GTK 4) in this process says so with @gtk4: it runs here when
GTK 4 can still come, and else alone, in a process of its own (`python3 -m unittest <its id>`), whose result counts."""

from __future__ import annotations

import functools
import os
import subprocess
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent


def gtk3_taken() -> bool:
    gi = sys.modules.get("gi")
    return gi is not None and gi.get_required_version("Gtk") not in (None, "4.0")


def gtk4(method):
    @functools.wraps(method)
    def run(self, *args, **kwargs):
        if not gtk3_taken():
            return method(self, *args, **kwargs)
        name = f"{type(self).__module__}.{type(self).__qualname__}.{method.__name__}"
        folders = [str(TESTS), str(TESTS.parent), *(os.path.abspath(entry) for entry in sys.path if entry)]
        path = os.pathsep.join(dict.fromkeys(folders))
        done = subprocess.run([sys.executable, "-m", "unittest", name], env=dict(os.environ, PYTHONPATH=path),
                              capture_output=True, text=True, timeout=600, check=False)
        self.assertEqual(0, done.returncode, f"{name} alone:\n{done.stderr[-4000:]}")
        return None

    return run
