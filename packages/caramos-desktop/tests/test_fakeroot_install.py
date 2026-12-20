"""The caramos-desktop packages install and purge in a fake root, without root (MS-19, qa.md 3.2).

Every dpkg call here runs under strace (FakeRoot(traced=True)) and fails when anything was written outside the fake
root: the install, the purge, and the upgrade and abort tests phase 2 adds.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from harness import NEEDRESTART_HOOK, FakeRoot, debs, written_paths

BINARIES = (
    "caramos-desktop-cinnamon",
    "caramos-desktop-xfce",
    "caramos-settings-common",
    "caramos-settings-cinnamon",
    "caramos-settings-xfce",
    "caramos-branding",
)


class FakeRootInstallTests(unittest.TestCase):
    def setUp(self) -> None:
        self.debs = debs()
        tmp = tempfile.TemporaryDirectory(prefix="caramos-desktop-root-")
        self.addCleanup(tmp.cleanup)
        self.root = FakeRoot(Path(tmp.name), traced=True)
        self.addCleanup(self.root.close)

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
        # Files, symlinks and directories alike, in the fake root and in HOME.
        self.assertEqual(self.root.leftovers(), [])


if __name__ == "__main__":
    unittest.main()
