"""Tests for file_owners: dpkg owners, conffiles and diversions of paths in an ISO's root file system."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import file_owners
from file_owners import Row

BASE_FILES_LIST = "/.\n/etc\n/etc/issue\n/etc/issue.net\n/usr\n/usr/lib\n/usr/lib/os-release\n"
MINT_INFO_LIST = "/.\n/etc\n/etc/linuxmint\n/etc/linuxmint/info\n"
UDEV_LIST = "/.\n/lib\n/lib/udev\n/lib/udev/rules.d\n/lib/udev/rules.d/60-foo.rules\n"
DIVERSIONS = (
    "/usr/bin/mint-remove-application\n/usr/bin/mint-remove-application.real\ncaramos-ota\n"
    "/usr/share/gvfs/remote-volume-monitors/goa.monitor\n"
    "/usr/share/gvfs/remote-volume-monitors/goa.monitor.distrib\n"
    ":\n"
)

LISTING = {
    "/etc": "d",
    "/etc/issue": "f",
    "/etc/os-release": "l",
    "/etc/linuxmint/info": "f",
    "/etc/xdg/caramos-xfce": "d",
    "/usr/bin/mint-remove-application": "f",
    "/usr/lib/os-release": "f",
    "/usr/lib/udev/rules.d/60-foo.rules": "f",
    "/usr/share/icons/Tela-circle/symbolic": "d",
    "/usr/share/icons/Tela-circle/symbolic/status/lotus.svg": "l",
    "/usr/share/icons/Tela-circle-light/symbolic": "l",
}
LINKS = {
    "/etc/os-release": "../usr/lib/os-release",
    "/usr/share/icons/Tela-circle/symbolic/status/lotus.svg": "/usr/share/icons/hicolor/lotus.svg",
    "/usr/share/icons/Tela-circle-light/symbolic": "../Tela-circle/symbolic",
}

LLS_OUTPUT = """\
Parallel unsquashfs: Using 8 processors
drwxr-xr-x root/root               100 2025-12-01 10:00 squashfs-root
drwxr-xr-x root/root               200 2025-12-01 10:00 squashfs-root/etc
-rw-r--r-- root/root                26 2025-12-01 10:00 squashfs-root/etc/issue
lrwxrwxrwx root/root                21 2025-12-01 10:00 squashfs-root/etc/os-release -> ../usr/lib/os-release
-rw-r--r-- root/root                 9 2025-12-01 10:00 squashfs-root/etc/name with spaces
crw-rw-rw- root/root             1,  3 2025-12-01 10:00 squashfs-root/dev/null
"""


class FileOwnersTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.admindir = Path(self._tmp.name)
        info = self.admindir / "info"
        info.mkdir()
        (info / "base-files.list").write_text(BASE_FILES_LIST)
        (info / "base-files.conffiles").write_text("/etc/issue\n/etc/issue.net\n")
        (info / "mint-info-xfce.list").write_text(MINT_INFO_LIST)
        (info / "mint-info.conffiles").write_text("/etc/linuxmint/info\n")
        (info / "udev.list").write_text(UDEV_LIST)
        (self.admindir / "diversions").write_text(DIVERSIONS)
        self.owners = file_owners.dpkg_owners(self.admindir)
        self.conffiles = file_owners.dpkg_conffiles(self.admindir)
        self.diversions = file_owners.dpkg_diversions(self.admindir)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _row(self, path: str) -> Row:
        (row,) = file_owners.describe([path], LISTING, self.owners, self.conffiles, self.diversions, LINKS)
        return row

    def test_owner_and_conffile(self) -> None:
        self.assertEqual(
            self._row("/etc/issue"),
            Row(path="/etc/issue", kind="f", owners=["base-files"], conffile=True, diverted_by=None),
        )

    def test_unowned_directory(self) -> None:
        row = self._row("/etc/xdg/caramos-xfce")
        self.assertEqual(row.kind, "d")
        self.assertEqual(row.owners, [])
        self.assertFalse(row.conffile)

    def test_missing_path(self) -> None:
        row = self._row("/etc/xdg/xdg-cinnamon2d/autostart")
        self.assertEqual(row.kind, "-")
        self.assertEqual(row.owners, [])

    def test_diversion(self) -> None:
        row = self._row("/usr/bin/mint-remove-application")
        self.assertEqual(row.diverted_by, "caramos-ota")
        self.assertEqual(self.diversions["/usr/bin/mint-remove-application"],
                         ("/usr/bin/mint-remove-application.real", "caramos-ota"))

    def test_local_diversion(self) -> None:
        self.assertEqual(self._row("/usr/share/gvfs/remote-volume-monitors/goa.monitor").diverted_by, "local")

    def test_path_through_symlinked_directory(self) -> None:
        # Tela-circle-light/symbolic is a link to ../Tela-circle/symbolic: the file is there, the path is not listed.
        self.assertEqual(self._row("/usr/share/icons/Tela-circle-light/symbolic/status/lotus.svg").kind, "l")
        self.assertEqual(self._row("/usr/share/icons/Tela-circle-light/symbolic/status/none.svg").kind, "-")
        # A link itself is reported as a link, not followed.
        self.assertEqual(self._row("/etc/os-release").kind, "l")

    def test_shared_directory_has_every_owner(self) -> None:
        self.assertEqual(self._row("/etc").owners, ["base-files", "mint-info-xfce"])

    def test_merged_usr_alias(self) -> None:
        # dpkg records /lib/udev/... while the path lives under /usr/lib after the /usr merge.
        self.assertEqual(self._row("/usr/lib/udev/rules.d/60-foo.rules").owners, ["udev"])

    def test_parse_listing(self) -> None:
        listing, links = file_owners.parse_listing(LLS_OUTPUT)
        self.assertEqual(links, {"/etc/os-release": "../usr/lib/os-release"})
        self.assertEqual(listing["/"], "d")
        self.assertEqual(listing["/etc/issue"], "f")
        self.assertEqual(listing["/etc/os-release"], "l")
        self.assertEqual(listing["/etc/name with spaces"], "f")
        self.assertEqual(listing["/dev/null"], "c")

    def test_read_paths_skips_comments(self) -> None:
        paths_file = self.admindir / "paths.txt"
        paths_file.write_text("# header\n\n/etc/issue  # overlay\n/etc/xdg/caramos-xfce\n/etc/issue # again\n")
        self.assertEqual(file_owners.read_paths(paths_file), ["/etc/issue", "/etc/xdg/caramos-xfce"])

    def test_read_paths_wants_absolute_paths(self) -> None:
        paths_file = self.admindir / "paths.txt"
        paths_file.write_text("/etc/issue\netc/hostname  # typo\n")
        with self.assertRaisesRegex(ValueError, "line 2: etc/hostname"):
            file_owners.read_paths(paths_file)

    def test_tsv(self) -> None:
        rows = file_owners.describe(
            ["/etc/issue", "/usr/bin/mint-remove-application"], LISTING, self.owners, self.conffiles, self.diversions
        )
        self.assertEqual(
            file_owners.to_tsv(rows),
            "path\tkind\towners\tconffile\tdiverted_by\n"
            "/etc/issue\tf\tbase-files\tyes\t-\n"
            "/usr/bin/mint-remove-application\tf\t-\tno\tcaramos-ota\n",
        )


class FakeExtraction:
    """Stands in for osirrox and unsquashfs: writes the files they would, records each call, can fail once."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.fail_next = False

    def __call__(self, cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        self.calls.append(cmd[0])
        if self.fail_next:
            self.fail_next = False
            raise subprocess.CalledProcessError(5, cmd)
        if cmd[0] == "osirrox":
            Path(cmd[-1]).write_text(f"image of {cmd[2]}")
        else:
            (Path(cmd[cmd.index("-d") + 1]) / "var/lib/dpkg").mkdir(parents=True)
        return subprocess.CompletedProcess(cmd, 0)


class WorkCacheTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.work = base / "work"
        self.iso_a, self.iso_b = base / "a.iso", base / "b.iso"
        self.iso_a.write_text("cinnamon")
        self.iso_b.write_text("xfce, a longer image")
        self.fake = FakeExtraction()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _extract(self, iso: Path) -> Path:
        squashfs, admindir = file_owners._extract_image(iso, self.work, run=self.fake)
        self.assertTrue(admindir.is_dir())
        return squashfs

    def test_same_iso_reuses_the_copy(self) -> None:
        self._extract(self.iso_a)
        self._extract(self.iso_a)
        self.assertEqual(self.fake.calls, ["osirrox", "unsquashfs"])

    def test_other_iso_extracts_again(self) -> None:
        self._extract(self.iso_a)
        squashfs = self._extract(self.iso_b)
        self.assertEqual(self.fake.calls, ["osirrox", "unsquashfs", "osirrox", "unsquashfs"])
        self.assertEqual(squashfs.read_text(), f"image of {self.iso_b}")

    def test_changed_iso_extracts_again(self) -> None:
        self._extract(self.iso_a)
        os.utime(self.iso_a, ns=(0, 0))
        self._extract(self.iso_a)
        self.assertEqual(self.fake.calls.count("osirrox"), 2)

    def test_interrupted_extraction_is_not_reused(self) -> None:
        self.fake.fail_next = True
        with self.assertRaises(subprocess.CalledProcessError):
            self._extract(self.iso_a)
        self.assertFalse((self.work / "filesystem.squashfs").exists())
        self._extract(self.iso_a)
        self.assertEqual(self.fake.calls, ["osirrox", "osirrox", "unsquashfs"])


if __name__ == "__main__":
    unittest.main()
