"""The command neofetch on CaramOS 2.x: Ubuntu 26.04 dropped the package, and people still type its name. Our fastfetch for
resolute has the command and takes the old package's place; the one for noble, where neofetch is, has neither.

    python3 -B -m unittest discover -s packages/tests -p test_neofetch.py
"""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

PACKAGES = Path(__file__).resolve().parents[1]
FASTFETCH = PACKAGES / "fastfetch"
COMMAND = FASTFETCH / "debian/caramos/neofetch"
# /usr/local/bin/neofetch of CaramOS 1.0 to 1.6, byte for byte (hook 0200-caramos-debrand). A computer keeps it.
WRAPPER_1X = PACKAGES / "tests/data/neofetch-1.x.sh"


class CommandTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-neofetch-")))
        (self.root / "usr/bin").mkdir(parents=True)
        (self.root / "usr/share/caramos").mkdir(parents=True)
        self.write("usr/bin/fastfetch", '#!/bin/sh\necho "fastfetch$(printf " <%s>" "$@")"\n[ "$#" -gt 0 ] || echo plain\n')
        self.write("usr/bin/neofetch", self.here(COMMAND))

    def here(self, script: Path) -> str:
        """The script with the paths of the temporary folder in place of the computer's."""
        return script.read_text(encoding="utf-8").replace("/usr/bin/", f"{self.root}/usr/bin/").replace(
            "/usr/share/", f"{self.root}/usr/share/")

    def write(self, path: str, text: str) -> Path:
        file = self.root / path
        file.write_text(text, encoding="utf-8")
        file.chmod(0o755)
        return file

    def run_it(self, command: str, *arguments: str) -> str:
        done = subprocess.run([str(self.root / command), *arguments], capture_output=True, text=True, check=False)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout

    def test_the_plain_command_is_fastfetch(self) -> None:
        self.assertEqual(self.run_it("usr/bin/neofetch"), "fastfetch <>\nplain\n")

    def test_what_fastfetch_does_not_know_is_left_out(self) -> None:
        for arguments in (["--ascii_distro", "ubuntu"], ["--backend", "w3m", "--source", "/x.png"], ["--config", "none"], ["title", "os"]):
            with self.subTest(arguments):
                self.assertEqual(self.run_it("usr/bin/neofetch", *arguments), "fastfetch <>\nplain\n")

    def test_what_means_the_same(self) -> None:
        for arguments, wanted in ((["--off"], "<--logo> <none>"), (["--stdout"], "<--logo> <none> <--pipe> <true>"),
                                  (["--version"], "<--version>"), (["--help"], "<--help>")):
            with self.subTest(arguments):
                self.assertEqual(self.run_it("usr/bin/neofetch", *arguments), f"fastfetch {wanted}\n")

    def test_the_wrapper_of_1x_still_works(self) -> None:
        """It draws the logo itself, beside what /usr/bin/neofetch --stdout prints."""
        (self.root / "usr/share/caramos/ascii-logo.txt").write_text("LOGO\nLOGO\n", encoding="utf-8")
        self.write("wrapper", self.here(WRAPPER_1X))
        first, second = self.run_it("wrapper").splitlines()
        self.assertRegex(first, r"^LOGO +fastfetch <--logo> <none> <--pipe> <true>$")
        self.assertEqual(second.strip(), "LOGO")
        (self.root / "usr/share/caramos/ascii-logo.txt").unlink()
        self.assertEqual(self.run_it("wrapper"), "fastfetch <>\nplain\n")


class BuildTests(unittest.TestCase):
    """debian/rules asks the version, which packages/series.mk stamps."""

    def dry_run(self, version: str, target: str) -> str:
        done = subprocess.run(["make", "-s", "-n", "-C", str(FASTFETCH), "-f", "debian/rules", f"DEB_VERSION={version}", target],
                              capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_only_the_build_for_resolute_has_it(self) -> None:
        for version, there in (("2.71.0-0caramos2", False), ("2.71.0-0caramos2~test3", False), ("2.71.0-0caramos2+26.04.1", True),
                               ("2.71.0-0caramos2~test3+26.04.1", True)):
            with self.subTest(version):
                self.assertEqual("debian/fastfetch/usr/bin/neofetch" in self.dry_run(version, "execute_after_dh_auto_install"), there)
                line, = (line for line in self.dry_run(version, "override_dh_gencontrol").splitlines() if "dh_gencontrol" in line)
                self.assertEqual(line.rstrip().endswith("Neofetch=neofetch"), there, line)

    def test_it_takes_the_place_of_the_old_package(self) -> None:
        control = (FASTFETCH / "debian/control").read_text(encoding="utf-8")
        for field in ("Provides", "Conflicts", "Replaces"):
            self.assertIn(f"\n{field}: ${{caramos:Neofetch}}\n", control)


if __name__ == "__main__":
    unittest.main()
