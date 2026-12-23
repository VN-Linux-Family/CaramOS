"""Root's programs write no Python byte code, so one that a full drive cut short cannot stop them.

Python does not look at how much of a .pyc the drive took: a piece stays under the right name, with a right header, and
every later start ends with "marshal data too short", also when there is room again, until the package is installed again.
A limit on the size of a file does here what the full drive did. The same cure as in caramos-ota."""

from __future__ import annotations

import os
import re
import resource
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULES = "usr/lib/python3/dist-packages"
ROOM = 4096  # of a full drive


def programs_of_root() -> set[Path]:
    """The Python programs that systemd and polkit start (the agent is Rust, and is built only for the package)."""

    texts = [path.read_text(encoding="utf-8") for folder in ("lib/systemd/system", "usr/share/polkit-1/actions")
             for path in (ROOT / folder).iterdir()]
    named = {ROOT / path for text in texts for path in re.findall(r"/(usr/lib/caramos-business/[\w-]+)", text)}
    return {path for path in named if path.is_file() and path.read_bytes().startswith(b"#!/usr/bin/python3")}


class ByteCodeTests(unittest.TestCase):
    def test_a_start_on_a_full_drive_leaves_nothing_behind(self) -> None:
        programs = programs_of_root()
        self.assertEqual({"caramos-business-helper", "caramos-business-server"}, {path.name for path in programs})
        environment = {key: value for key, value in os.environ.items() if key != "PYTHONDONTWRITEBYTECODE"}
        for program in sorted(programs):
            with self.subTest(program=program.name), tempfile.TemporaryDirectory() as folder:
                modules = Path(folder) / MODULES
                shutil.copytree(ROOT / MODULES, modules, ignore=shutil.ignore_patterns("__pycache__"))
                # Loaded as the program loads itself, up to main(), which would need root.
                code = f"import runpy; runpy.run_path({str(program)!r}, run_name='loaded')"
                for room in (ROOM, None):
                    result = subprocess.run(
                        [sys.executable, "-c", code], env={**environment, "PYTHONPATH": str(modules)}, text=True,
                        capture_output=True, check=False, timeout=120,
                        preexec_fn=room and (lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (ROOM, ROOM))))
                    self.assertEqual((0, ""), (result.returncode, result.stderr), f"room: {room}")
                self.assertEqual([], list(modules.rglob("__pycache__")))


if __name__ == "__main__":
    unittest.main()
