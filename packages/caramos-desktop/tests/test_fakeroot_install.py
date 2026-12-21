"""The caramos-desktop packages install and purge in a fake root, without root (MS-19, qa.md 3.2), and depend on
caramos-ota at the floor (PKG-06).

Every dpkg call here runs under strace (FakeRoot(traced=True)) and fails when anything was written outside the fake
root: the install, the purge, and the upgrade and abort tests phase 2 adds. caramos-ota is unpacked into the fake root
first (FakeRoot.extract), because caramos-settings-common's postinst runs its caramos-package-helper.
"""

from __future__ import annotations

import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from harness import NEEDRESTART_HOOK, FakeRoot, debs, ota_deb, written_paths

BINARIES = (
    "caramos-desktop-cinnamon",
    "caramos-desktop-xfce",
    "caramos-settings-common",
    "caramos-settings-cinnamon",
    "caramos-settings-xfce",
    "caramos-branding",
)
# The floor of design 4.8: caramos-ota with the seed helper (H_seed), ending in ~ so that test builds reach it too.
FLOOR = "caramos-ota (>= 1.7.0~)"
FLOORED = ("caramos-desktop-cinnamon", "caramos-desktop-xfce", "caramos-settings-common", "caramos-branding")
# What caramos-settings-common's postinst leaves when it seeds (caramos-package-helper seed): caramos-ota's files, not
# the package's, so a purge keeps them.
SEED_OUTPUTS = ("etc/caramos-release", "var/lib/caramos-ota", "var/lib/caramos-ota/migrations.json")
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
        self.debs = debs()
        tmp = tempfile.TemporaryDirectory(prefix="caramos-desktop-root-")
        self.addCleanup(tmp.cleanup)
        self.root = FakeRoot(Path(tmp.name), traced=True)
        self.addCleanup(self.root.close)
        # caramos-settings-common's postinst runs caramos-ota's caramos-package-helper.
        self.ota_files = self.root.extract(ota_deb())

    def test_all_binaries_install(self) -> None:
        self.root.install(*self.debs)
        for package in BINARIES:
            with self.subTest(package=package):
                self.assertEqual(self.root.status(package), "ii")

    def test_install_writes_only_inside_root(self) -> None:
        # FakeRoot(traced=True) already fails the install otherwise; this shows what it saw.
        self.root.install(*self.debs)
        self.assertTrue(self.root.writes, "strace saw no writing call: the trace is not working")
        self.assertEqual(self.root.outside(self.root.writes), [], "dpkg wrote outside the fake root")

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
        (self.root.home / ".dpkg.cfg").write_text(f"status-logger={hook}\n", encoding="utf-8")
        self.root.install(*self.debs)
        self.assertIn(unpacked, written_paths(self.root.trace), "the hook did not run, or strace did not see it")
        self.assertNotIn(unpacked, self.root.writes)
        self.assertTrue(self.root.writes, "the package's own writes were set apart too")

    def test_purge_leaves_only_dpkg_records(self) -> None:
        self.root.install(*self.debs)
        self.root.purge(*BINARIES)
        for package in BINARIES:
            with self.subTest(package=package):
                self.assertEqual(self.root.status(package), "")
        # Files, symlinks and directories alike, in the fake root and in HOME: only the caramos-ota that was unpacked
        # and what the seed wrote, both caramos-ota's.
        self.assertTrue(self.ota_files, "dpkg-deb -x unpacked nothing")
        self.assertEqual(self.root.leftovers(), sorted({*self.ota_files, *SEED_OUTPUTS}))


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
