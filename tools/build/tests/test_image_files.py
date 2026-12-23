"""How the ISO is made from the packages (TC-ISO-01, TC-ISO-06): what config/ still has, the four hooks, and the order of
the build's steps.

No test needs root or the network. The scripts run in bash as build.sh sources them, with shell functions in place of
chroot, mount and the package builds.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
HOOKS = REPO / "config/hooks/live"
# The installer of Linux Mint 22.3 (package ubiquity 24.04.3+mint19, GPL-2+, copyright beside them): both editions have the
# same three files.
UBIQUITY = Path(__file__).resolve().parent / "data/ubiquity-22.3"


def hook(number: str) -> str:
    """The text of the hook with this number."""
    (path,) = HOOKS.glob(f"{number}-*.hook.chroot")
    return path.read_text(encoding="utf-8")


class InstallerHookTests(unittest.TestCase):
    """Hook 0250 on the installer of Mint, in a folder of its own."""

    PLACES = {"misc.py": "ubiquity/misc.py", "gtkwidgets.py": "ubiquity/gtkwidgets.py",
              "ubi-partman.py": "plugins/ubi-partman.py"}

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="caramos-ubiquity-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for name, place in self.PLACES.items():
            (self.root / place).parent.mkdir(exist_ok=True)
            shutil.copy(UBIQUITY / name, self.root / place)

    def run_hook(self) -> subprocess.CompletedProcess[str]:
        script = hook("0250").replace("/usr/lib/ubiquity", str(self.root))
        return subprocess.run(["bash", "-c", script], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                              check=False, stdin=subprocess.DEVNULL, env={"PATH": os.environ["PATH"], "LC_ALL": "C.UTF-8"})

    def files(self) -> dict[str, str]:
        return {name: (self.root / place).read_text(encoding="utf-8") for name, place in self.PLACES.items()}

    def test_every_patch_goes_in_once(self) -> None:
        before = self.files()
        result = self.run_hook()
        self.assertEqual(result.returncode, 0, result.stdout)
        patched = self.files()
        for name, marker in (("misc.py", "# CaramOS H-1040"), ("gtkwidgets.py", "# CaramOS: too little free space"),
                             ("ubi-partman.py", "# CaramOS: too little free space")):
            self.assertNotIn("CaramOS", before[name])
            self.assertEqual(patched[name].count(marker), 1)
            compile(patched[name], name, "exec")
        result = self.run_hook()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.files(), patched)

    def test_unknown_ubiquity_source_stops(self) -> None:
        # An installer that a newer Mint changed there: without the patch it would close with an error on some computers
        # (ticket H-1040), or let Windows shrink and then fail.
        for name, line in (("misc.py", '"ActiveState"'), ("gtkwidgets.py", "self.max_size) / self.part_size)"),
                           ("ubi-partman.py", "self.part_auto_allocate_label.set_text(allocate)")):
            for change in ("changed", "missing"):
                with self.subTest(name=name, change=change):
                    self.setUp()
                    path = self.root / self.PLACES[name]
                    text = path.read_text(encoding="utf-8")
                    self.assertIn(line, text)
                    path.write_text(text.replace(line, f"{line}  # newer"), encoding="utf-8")
                    if change == "missing":
                        path.unlink()
                    result = self.run_hook()
                    self.assertEqual(result.returncode, 1, result.stdout)
                    self.assertIn(name, result.stdout)
                    if change == "changed":
                        self.assertNotIn("CaramOS", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
