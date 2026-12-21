"""caramos-ota's prerm removes the Python byte code next to its modules (piuparts, tools/build/README.md).

Python writes __pycache__ next to caramos-ota's modules when it runs them as root, and no package owns it, so a purge
left it behind. The prerm block runs here in a fake root (DPKG_ROOT), as tests/test_conffile_questions.py runs the
other maintainer scripts: the block alone for each argument, and the whole prerm for `upgrade`, whose other lines do
nothing, since `remove` and `deconfigure` would also run the absolute nemo-menu helper on this computer.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRERM = ROOT / "debian/prerm"
DIST_PACKAGES = "usr/lib/python3/dist-packages"
FIRST = "# Python byte code:"


def block() -> str:
    """The prerm lines from the comment that starts the block to the `esac` that ends it."""
    lines = PRERM.read_text(encoding="utf-8").splitlines()
    start = next(index for index, line in enumerate(lines) if line.startswith(FIRST))
    end = next(index for index in range(start + 1, len(lines)) if lines[index] == "esac")
    return "\n".join(lines[start:end + 1]) + "\n"


def installed_modules() -> list[str]:
    """The module folders debian/install puts under dist-packages."""
    modules = []
    for line in (ROOT / "debian/install").read_text(encoding="utf-8").splitlines():
        words = line.split()
        if len(words) == 2 and words[1].rstrip("/") == DIST_PACKAGES:
            modules.append(Path(words[0]).name)
    return sorted(modules)


class PrermPycacheTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="caramos-prerm-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.modules = self.root / DIST_PACKAGES

    def module_file(self, relative: str) -> Path:
        path = self.modules / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
        return path

    def run_prerm(self, *arguments: str, whole: bool = False) -> None:
        command = ["sh", str(PRERM)] if whole else ["sh", "-c", block(), "sh"]
        result = subprocess.run([*command, *arguments], env={"PATH": "/usr/bin:/bin", "DPKG_ROOT": str(self.root)},
                                capture_output=True, text=True, check=False)
        self.assertEqual(0, result.returncode, result.stderr)

    def test_removes_the_byte_code_and_keeps_the_modules(self) -> None:
        for argument in ("remove", "upgrade", "deconfigure"):
            with self.subTest(argument=argument):
                module = self.module_file("caramos_ota/state.py")
                pyc = self.module_file("caramos_ota/__pycache__/x.pyc")
                nested = self.module_file("caramos_ota_update/migrations/v1_0_3/__pycache__/x.pyc")
                self.run_prerm(argument, "1.7.0-0caramos1")
                self.assertFalse(pyc.parent.exists())
                self.assertFalse(nested.parent.exists())
                self.assertTrue(module.is_file())

    def test_the_whole_prerm_removes_it_on_upgrade(self) -> None:
        pyc = self.module_file("caramos_ota_update/__pycache__/x.pyc")
        self.run_prerm("upgrade", "1.7.0-0caramos1", whole=True)
        self.assertFalse(pyc.exists())

    def test_other_arguments_leave_it(self) -> None:
        pyc = self.module_file("caramos_ota/__pycache__/x.pyc")
        self.run_prerm("failed-upgrade", "1.7.0-0caramos1")
        self.assertTrue(pyc.is_file())

    def test_missing_folders_are_fine(self) -> None:
        self.run_prerm("remove")
        self.assertFalse(self.modules.exists())

    def test_byte_code_elsewhere_is_left(self) -> None:
        other = self.module_file("someone_else/__pycache__/x.pyc")
        self.run_prerm("remove")
        self.assertTrue(other.is_file())

    def test_every_installed_module_folder_is_listed(self) -> None:
        listed = re.search(r"for module in ([^;]+);", block())
        self.assertIsNotNone(listed)
        self.assertEqual(installed_modules(), sorted(listed.group(1).split()))


if __name__ == "__main__":
    unittest.main()
