"""Root's programs write no Python byte code of caramos-ota, and one that a full drive cut short stops nothing.

Python writes a .pyc in one go and does not look at how much of it the drive took: on a full one a piece stays under the
right name, with a right header, and every later run that imports the module ends with "marshal data too short". On a
computer whose handover was cut that stopped the repair for ever, also when there was room again
(docs/caramos-1.7-packages/qa-runs/phase-4b-rest.md, F5). A limit on the size of a file does here what the full drive
did there: write() takes a part and says so, and Python goes on.
"""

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
LAUNCHERS = ("caramos-ota", "caramos-ota-update")
GUARD = "sys.dont_write_bytecode = True"
OWN_IMPORT = re.compile(r"^\s*(?:from|import) (?:caramos_|engine\b|words\b)", re.MULTILINE)
ROOM = 4096  # of a full drive


def programs_of_root() -> set[Path]:
    """What systemd, polkit and dpkg run as root, and CaramOS Looks' engine (pkexec in customize.py, the daily check)."""

    texts = [path.read_text(encoding="utf-8")
             for folder in ("lib/systemd/system", "usr/lib/systemd/system", "usr/share/polkit-1/actions")
             for path in (ROOT / folder).iterdir() if path.is_file()]
    texts += [(ROOT / "debian" / name).read_text(encoding="utf-8") for name in ("preinst", "postinst", "prerm", "postrm")]
    named = {ROOT / path for text in texts for path in re.findall(r"(?<![\w.])/(usr/(?:bin|lib|share)/[\w./-]+)", text)}
    return {path for path in named if path.is_file()} | {
        ROOT / "usr/bin/caramos-ota-update", ROOT / "usr/share/caramos-ota/customize/engine.py"}


class ProgramsOfRootTests(unittest.TestCase):
    def test_none_writes_byte_code(self) -> None:
        looked_at = set()
        for path in sorted(programs_of_root()):
            text = path.read_bytes().decode("utf-8", "replace")
            first = OWN_IMPORT.search(text)
            if not re.match(r"#!.*python", text) or first is None:
                continue
            looked_at.add(path.name)
            with self.subTest(program=path.name):
                self.assertTrue(re.match(r"#!\S+python3 -\w*B", text) or -1 < text.find(f"\n{GUARD}") < first.start(),
                                f"{path} imports its modules before `{GUARD}`")
        self.assertLessEqual({*LAUNCHERS, "engine.py", "caramos-driver-check-helper", "caramos-lab-helper",
                              "caramos-lab-veyon-check", "caramos-look-system-helper", "caramos-auto-update-helper",
                              "caramos-enable-source-helper"}, looked_at)

    def test_programs_take_modules_from_the_system_alone(self) -> None:
        """-I: not from the folder they are started in, nor from what a person has installed for their own programs."""

        looks = ROOT / "usr/share/caramos-ota/customize"   # its files are started with `python3 -I`, or by the programs here
        found = 0
        for path in (ROOT / "usr").rglob("*"):
            if path.is_file() and looks not in path.parents:
                with path.open("rb") as program:
                    first = program.readline(200)
                if first.startswith(b"#!") and b"python" in first:
                    found += 1
                    with self.subTest(program=str(path.relative_to(ROOT))):
                        self.assertRegex(first, rb"^#!/usr/bin/python3 -I[BSu]*\n$")
        self.assertGreaterEqual(found, 35)

    def test_modules_run_by_name(self) -> None:
        """`python3 -m caramos_...`: the package itself is imported before the module could say anything."""

        found = 0
        for path in [*(ROOT / "debian").iterdir(), *(ROOT / "usr").rglob("*")]:
            if path.suffix in ("", ".py", ".sh") and path.is_file():
                text = path.read_bytes().decode("utf-8", "replace")
                for options in re.findall(r'python3"?,? "?(-\w+)"?,? "?-m"?,? "?caramos_ota', text):
                    found += 1
                    self.assertIn("B", options, path)
        self.assertGreaterEqual(found, 5)


class CutShortTests(unittest.TestCase):
    """The two programs that every update goes through, in a copy of their folders."""

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="caramos-byte-code-"))
        self.addCleanup(shutil.rmtree, self.root)
        (self.root / "usr/bin").mkdir(parents=True)
        for name in LAUNCHERS:
            shutil.copy2(ROOT / "usr/bin" / name, self.root / "usr/bin" / name)
        for package in (ROOT / MODULES).glob("caramos_ota*"):
            shutil.copytree(package, self.root / MODULES / package.name,
                            ignore=shutil.ignore_patterns("__pycache__", "payload"))

    def run_program(self, *command: str, room: int | None = None) -> subprocess.CompletedProcess[str]:
        environment = {key: value for key, value in os.environ.items() if key != "PYTHONDONTWRITEBYTECODE"}
        return subprocess.run([sys.executable, *command], capture_output=True, text=True, check=False, timeout=120,
                              env={**environment, "PYTHONPATH": str(self.root / MODULES)},
                              preexec_fn=room and (lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (room, room))))

    def launcher(self, name: str, room: int | None = None) -> subprocess.CompletedProcess[str]:
        return self.run_program(str(self.root / "usr/bin" / name), "--help", room=room)

    def test_a_start_on_a_full_drive_leaves_nothing_behind(self) -> None:
        for name in LAUNCHERS:
            with self.subTest(program=name):
                self.assertEqual(0, self.launcher(name, room=ROOM).returncode)
                self.assertEqual([], list(self.root.rglob("__pycache__")))
                self.assertEqual("", self.launcher(name).stderr)

    def test_what_is_there_already_stops_nothing(self) -> None:
        for name in LAUNCHERS:
            with self.subTest(program=name):
                # An older caramos-ota on the full drive: modules that the program imports at once, and one of later.
                code = "import caramos_ota.cli, caramos_ota_update.cli, caramos_ota_update.leftovers"
                # Cut here by hand, as Python 3.12 leaves them; Python 3.14 deletes what it could not write whole.
                self.assertEqual(0, self.run_program("-c", code).returncode)
                for written in self.root.rglob("*.pyc"):
                    os.truncate(written, min(ROOM, written.stat().st_size))
                cut = self.root / MODULES / "caramos_ota_update/__pycache__"
                self.assertEqual(ROOM, (cut / f"leftovers.{sys.implementation.cache_tag}.pyc").stat().st_size)
                self.assertIn("marshal data too short", self.run_program("-c", code).stderr)
                program = self.launcher(name)
                self.assertEqual((0, ""), (program.returncode, program.stderr))
                self.assertEqual([], list(self.root.rglob("__pycache__")))
                self.assertEqual(0, self.run_program("-B", "-c", code).returncode)

    def test_both_have_the_same_lines(self) -> None:
        first, second = ((ROOT / "usr/bin" / name).read_text(encoding="utf-8").split("import shutil", 1)[1]
                         .split("\nfrom caramos_", 1)[0] for name in LAUNCHERS)
        self.assertEqual(first, second)
        self.assertIn(GUARD, first)


if __name__ == "__main__":
    unittest.main()
