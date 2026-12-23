"""The caramos-desktop packages install and purge in a fake root, without root (MS-19, qa.md 3.2), and depend on
caramos-ota at the floor (PKG-06).

Every dpkg call here runs under strace (FakeRoot(traced=True)) and fails when anything was written outside the fake
root: the install, the purge, and the upgrade and abort tests phase 2 adds. caramos-ota is unpacked into the fake root
first (FakeRoot.extract), because caramos-settings-common's postinst runs its caramos-package-helper.

The six packages go into two fake roots, one per Mint edition: no machine has the packages of both, and each package's
preinst refuses the edition it is not for (caramos_edition_guard).
"""

from __future__ import annotations

import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from fakepkg import maintscripts
from harness import NEEDRESTART_HOOK, FakeRoot, debs, ota_deb, written_paths

# Each edition's packages: its own two and the two that both share.
BINARIES = {
    "Cinnamon": (
        "caramos-branding",
        "caramos-desktop-cinnamon",
        "caramos-settings-cinnamon",
        "caramos-settings-common",
    ),
    "Xfce": ("caramos-branding", "caramos-desktop-xfce", "caramos-settings-common", "caramos-settings-xfce"),
}
# The floor of design 4.8: caramos-ota with the seed helper (H_seed), ending in ~ so that test builds reach it too.
FLOOR = "caramos-ota (>= 1.7.0~)"
FLOORED = ("caramos-desktop-cinnamon", "caramos-desktop-xfce", "caramos-settings-common", "caramos-branding")
# What caramos-settings-common's postinst leaves when it seeds (caramos-package-helper seed): caramos-ota's files, not
# the package's, so a purge keeps them.
SEED_OUTPUTS = ("etc/caramos-release", "var/lib/caramos-ota", "var/lib/caramos-ota/migrations.json")
# For caramos-ota too: a package with files in /etc/dconf/db/ asks for `dconf update` at the next start when it goes.
DCONF_FLAG = "var/lib/caramos-ota/dconf-update-pending"
# update-alternatives keeps its folder and its log, whoever used it (the boot screen of caramos-branding).
ALTERNATIVES = ("etc/alternatives", "var/log/alternatives.log")
# Folders of the systemd package, which every real system has: deb-systemd-helper makes them here, and leaves them.
SYSTEMD_FOLDERS = ("etc/systemd", "etc/systemd/system", "var/lib/systemd")
# Mint's file that tells the edition, written by FakeRoot.mint.
MINT_FILES = ("etc/linuxmint", "etc/linuxmint/info")
CONFIG = Path(__file__).resolve().parents[3] / "config"
APP_LISTS = (CONFIG / "packages.txt", CONFIG / "packages-xfce.txt")
# One relation of a Depends field, or one alternative of it: its package name, before any version or architecture.
RELATION_NAME_RE = re.compile(r"\s*([a-z0-9][a-z0-9.+-]*)")


def dpkg_ge(left: str, right: str) -> bool:
    return subprocess.run(["dpkg", "--compare-versions", left, "ge", right], check=False).returncode == 0


def depends(deb: Path) -> str:
    result = subprocess.run(["dpkg-deb", "-f", str(deb), "Depends"], capture_output=True, text=True, check=True)
    return " ".join(result.stdout.split())


def app_names() -> set[str]:
    """The packages of config/packages.txt and config/packages-xfce.txt: apps, which go to Recommends (2c)."""
    names: set[str] = set()
    for path in APP_LISTS:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            if line:
                names.add(line)
    return names


class FakeRootInstallTests(unittest.TestCase):
    def setUp(self) -> None:
        self.debs = {deb.name.split("_", 1)[0]: deb for deb in debs()}

    def fake_root(self, edition: str) -> FakeRoot:
        """An empty Mint of that edition, with the files of caramos-ota: caramos-settings-common's postinst runs its
        caramos-package-helper."""
        tmp = tempfile.TemporaryDirectory(prefix="caramos-desktop-root-")
        self.addCleanup(tmp.cleanup)
        root = FakeRoot(Path(tmp.name), traced=True)
        self.addCleanup(root.close)
        self.ota_files = root.extract(ota_deb())
        # As dpkg ships it. Without it update-alternatives makes every folder of the path, also those above the root.
        (root.base / "etc/alternatives").mkdir(parents=True)
        root.mint(edition)
        return root

    def install(self, root: FakeRoot, edition: str) -> None:
        root.install(*(self.debs[package] for package in BINARIES[edition]))

    def test_every_binary_is_in_an_edition(self) -> None:
        self.assertEqual(sorted({package for packages in BINARIES.values() for package in packages}), sorted(self.debs))
        for edition, packages in BINARIES.items():
            for package in packages:
                self.assertIn(edition, maintscripts.EDITIONS[package].split(), package)

    def test_all_binaries_install(self) -> None:
        for edition, packages in BINARIES.items():
            root = self.fake_root(edition)
            self.install(root, edition)
            for package in packages:
                with self.subTest(edition=edition, package=package):
                    self.assertEqual(root.status(package), "ii")

    def test_install_writes_only_inside_root(self) -> None:
        # FakeRoot(traced=True) already fails the install otherwise; this shows what it saw.
        for edition in BINARIES:
            with self.subTest(edition=edition):
                root = self.fake_root(edition)
                self.install(root, edition)
                self.assertTrue(root.writes, "strace saw no writing call: the trace is not working")
                self.assertEqual(root.outside(root.writes), [], "dpkg wrote outside the fake root")

    def test_host_hook_writes_are_set_apart(self) -> None:
        # A dpkg hook that writes outside the fake root, like needrestart's, is seen and set apart, and only it.
        outside = tempfile.TemporaryDirectory(prefix="caramos-desktop-hook-")
        self.addCleanup(outside.cleanup)
        unpacked = f"{outside.name}/run/unpacked"
        # A stand-in for needrestart's dpkg-status, run the way its hook runs it: it writes outside the fake root.
        status = Path(outside.name, "dpkg-status")
        status.write_text(f'#!/bin/sh\nmkdir -p "{outside.name}/run"\ntouch "{unpacked}"\ncat > /dev/null\n')
        status.chmod(0o755)
        hook = NEEDRESTART_HOOK.replace("/usr/lib/needrestart/dpkg-status", str(status))
        # ~/.dpkg.cfg is one of the files dpkg reads its hooks from: the one in the harness's own HOME.
        root = self.fake_root("Cinnamon")
        (root.home / ".dpkg.cfg").write_text(f"status-logger={hook}\n", encoding="utf-8")
        self.install(root, "Cinnamon")
        self.assertIn(unpacked, written_paths(root.trace), "the hook did not run, or strace did not see it")
        self.assertNotIn(unpacked, root.writes)
        self.assertTrue(root.writes, "the package's own writes were set apart too")

    def test_purge_leaves_only_dpkg_records(self) -> None:
        for edition, packages in BINARIES.items():
            root = self.fake_root(edition)
            self.install(root, edition)
            root.purge(*packages)
            for package in packages:
                with self.subTest(edition=edition, package=package):
                    self.assertEqual(root.status(package), "")
            # Files, symlinks and directories alike, in the fake root and in HOME: only the caramos-ota that was
            # unpacked, what the seed wrote, both caramos-ota's, systemd's folders, Mint's own file and
            # update-alternatives'.
            self.assertTrue(self.ota_files, "dpkg-deb -x unpacked nothing")
            with self.subTest(edition=edition):
                left = [path for path in root.leftovers() if path != DCONF_FLAG]
                self.assertEqual(left, sorted({*self.ota_files, *SEED_OUTPUTS, *SYSTEMD_FOLDERS, *MINT_FILES,
                                               *ALTERNATIVES}))


class FloorTests(unittest.TestCase):
    """TC-PKG-06, static part: the floor, and no app in Depends."""

    def setUp(self) -> None:
        self.debs = {deb.name.split("_", 1)[0]: deb for deb in debs()}

    def test_pkg06_floor(self) -> None:
        for package in FLOORED:
            with self.subTest(package=package):
                self.assertIn(FLOOR, depends(self.debs[package]).split(", "))
        self.assertTrue(dpkg_ge("1.7.0~test1", "1.7.0~"))
        self.assertTrue(dpkg_ge("1.7.0~test0", "1.7.0~"))
        self.assertFalse(dpkg_ge("1.6.9-0caramos1", "1.7.0~"))
        apps = app_names()
        self.assertTrue(apps, f"no package found in {', '.join(map(str, APP_LISTS))}")
        for package, deb in sorted(self.debs.items()):
            with self.subTest(package=package):
                field = depends(deb)
                relations = re.split(r"[,|]", field)
                names = {match[1] for relation in relations if (match := RELATION_NAME_RE.match(relation))}
                self.assertFalse(names & apps, f"apps in Depends of {package}: {field}")


if __name__ == "__main__":
    unittest.main()
