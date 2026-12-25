"""Linux Mint's own upgrade tool stays shut on CaramOS 1.x (70-mintupgrade; docs/caramos-1.7-packages/design.md 4.6): Mint
22.3 offers it for Mint 27, and there it takes away Lotus, caramos-desktop-<edition> and caramos-ky-so. apt does not
install it, and the command says so instead.

Everything here installs the built .deb files ($CARAMOS_DESKTOP_DEBS; `make test` sets it).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from fakepkg import make_deb
from harness import FakeRoot, debs, ota_deb, require_tools

PACKAGE = "caramos-settings-common"
TOOL = "/usr/bin/mintupgrade"
MINTS = f"{TOOL}.distrib"
OWN = "/usr/libexec/caramos/mintupgrade"
PIN = "/etc/apt/preferences.d/caramos-mintupgrade"
STARTED = "/var/lib/linuxmint/mintupgrade-adrien.started"
MINTS_PROGRAM = '#!/bin/sh\necho "Mint upgrades: $*"\n'


class MintupgradeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-mintupgrade-")))
        self.deb = next(deb for deb in debs() if deb.name.startswith(f"{PACKAGE}_"))
        self.root = FakeRoot(self.folder / "root")
        self.addCleanup(self.root.close)
        self.root.mint()
        self.root.extract(ota_deb())

    def tool(self, version: str = "2026.12.22.1") -> Path:
        return make_deb(self.folder, "mintupgrade", {TOOL: (MINTS_PROGRAM, 0o755)}, version=version)

    def run_tool(self, **language: str) -> subprocess.CompletedProcess[str]:
        """What `mintupgrade --x` does. The paths it names are those of the fake root."""

        program = self.folder / "program"
        text = self.root.read(TOOL)
        for path in ("/usr/bin/", "/var/lib/"):
            text = text.replace(path, f"{self.root.base}{path}")
        program.write_text(text, encoding="utf-8")
        return subprocess.run(["sh", str(program), "--x"], capture_output=True, text=True, check=False,
                              env={"PATH": os.environ["PATH"], **language})

    def test_the_command_says_why_not(self) -> None:
        """Installed before CaramOS's package, after it, and updated since."""

        for first in (True, False):
            with self.subTest(installed_first=first):
                for deb in (self.tool(), self.deb) if first else (self.deb, self.tool()):
                    self.root.install(deb)
                self.root.install(self.tool("2027.1.1"))
                self.assertEqual(self.root.read(OWN), self.root.read(TOOL))
                self.assertEqual(MINTS_PROGRAM, self.root.read(MINTS))
                for language, words in (({"LANG": "vi_VN.UTF-8"}, "Trung tâm cập nhật"),
                                        ({"LANG": "en_US.UTF-8", "LANGUAGE": "vi:en"}, "Trung tâm cập nhật"),
                                        ({"LANG": "vi_VN.UTF-8", "LC_ALL": "C.UTF-8"}, "Update Center"),
                                        ({"LANG": "en_US.UTF-8"}, "Update Center"), ({}, "Update Center")):
                    said = self.run_tool(**language)
                    self.assertEqual(1, said.returncode, said.stderr)
                    self.assertIn(words, said.stdout)
                    self.assertNotIn("Mint upgrades", said.stdout)
            self.root.dpkg("--purge", PACKAGE)
            self.assertEqual(MINTS_PROGRAM, self.root.read(TOOL))
            self.assertFalse(os.path.lexists(self.root.base / MINTS[1:]))
            self.root.dpkg("--purge", "mintupgrade")

    def test_an_upgrade_that_has_begun_may_end(self) -> None:
        """Its package sources say Mint 27 already: stopping it there leaves the computer between two systems."""

        self.root.install(self.tool())
        self.root.install(self.deb)
        self.root.write(STARTED, "")
        said = self.run_tool(LANG="vi_VN.UTF-8")
        self.assertEqual((0, "Mint upgrades: --x\n"), (said.returncode, said.stdout))
        # The mark alone, without the tool: the message, no error of the shell.
        self.root.dpkg("--purge", "mintupgrade")
        program = self.root.base / OWN[1:]
        said = subprocess.run(["sh", str(program)], capture_output=True, text=True, check=False)
        self.assertEqual((1, ""), (said.returncode, said.stderr))

    def test_not_installed_it_says_so_too(self) -> None:
        """To a person who follows a guide for Linux Mint; and nothing is left when CaramOS's package goes."""

        self.root.install(self.deb)
        said = self.run_tool(LANG="vi_VN.UTF-8")
        self.assertEqual(1, said.returncode, said.stderr)
        self.assertIn("Trung tâm cập nhật", said.stdout)
        self.root.dpkg("--purge", PACKAGE)
        self.assertFalse(os.path.lexists(self.root.base / TOOL[1:]))

    def apt(self, tool: str, *command: str) -> subprocess.CompletedProcess[str]:
        base = self.root.base
        for folder in ("etc/apt/apt.conf.d", "var/lib/apt/lists/partial", "var/cache/apt/archives/partial"):
            (base / folder).mkdir(parents=True, exist_ok=True)
        return subprocess.run(
            [tool, "-o", f"Dir={base}", "-o", f"Dir::State::status={self.root.admindir}/status",
             "-o", "Dir::Etc::sourcelist=/dev/null", "-o", f"Dir::Etc::sourceparts={self.folder}/sources",
             "-o", "APT::Architecture=amd64", "-o", "APT::Get::List-Cleanup=0", "-o", "Debug::NoLocking=1",
             "-o", "APT::Sandbox::User=", *command],
            capture_output=True, text=True, check=False, cwd=self.folder,
            env={**self.root.env(), "APT_CONFIG": "/dev/null", "LC_ALL": "C.UTF-8"})

    def test_apt_does_not_offer_it(self) -> None:
        """Neither to a computer without it nor as an update; the program of CaramOS 2.0 can still fetch it by its
        version, to read what Mint knows about the upgrade."""

        require_tools("apt-get", "apt-cache", "dpkg-scanpackages")
        repo = self.folder / "repo"
        repo.mkdir()
        shutil.move(self.tool("2027.1.1"), repo / "mintupgrade.deb")
        shutil.move(make_deb(self.folder, "mint-upgrade-info", {"/usr/share/x": ("x", 0o644)}), repo / "info.deb")
        listed = subprocess.run(["dpkg-scanpackages", "-m", "."], cwd=repo, capture_output=True, check=True)
        (repo / "Packages").write_bytes(listed.stdout)
        (self.folder / "sources").mkdir()
        (self.folder / "sources/mint.list").write_text(f"deb [trusted=yes] file:{repo} ./\n", encoding="utf-8")
        self.assertEqual(0, self.apt("apt-get", "update").returncode)
        self.assertIn("Inst mintupgrade", self.apt("apt-get", "-s", "install", "mintupgrade").stdout)

        self.root.write(PIN, self.shipped(PIN))
        said = self.apt("apt-get", "-s", "install", "mintupgrade")
        self.assertNotEqual(0, said.returncode)
        self.assertIn("has no installation candidate", said.stderr)
        self.assertIn("Inst mint-upgrade-info", self.apt("apt-get", "-s", "install", "mint-upgrade-info").stdout)
        self.assertIn("mintupgrade.deb", self.apt("apt-get", "--print-uris", "download", "mintupgrade=2027.1.1").stdout)

        self.root.install(self.tool())
        said = self.apt("apt-get", "-s", "dist-upgrade")
        self.assertEqual(0, said.returncode, said.stderr)
        self.assertNotIn("mintupgrade", said.stdout)

    def shipped(self, path: str) -> str:
        tree = self.folder / "tree"
        subprocess.run(["dpkg-deb", "-x", str(self.deb), str(tree)], check=True)
        return (tree / path[1:]).read_text(encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
