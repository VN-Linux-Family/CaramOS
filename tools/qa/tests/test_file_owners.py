"""Tests for file_owners: dpkg owners, conffiles and diversions of paths in an ISO's root file system."""

from __future__ import annotations

import contextlib
import io
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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
        # A conffile that its package no longer ships and removes when it is upgraded: the flag precedes the path.
        (info / "udev.conffiles").write_text("/etc/udev/udev.conf\nremove-on-upgrade /etc/udev/old rules.conf\n")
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

    def test_remove_on_upgrade_conffile(self) -> None:
        self.assertTrue(self._row("/etc/udev/udev.conf").conffile)
        self.assertTrue(self._row("/etc/udev/old rules.conf").conffile)
        self.assertFalse(any(path.startswith("remove-on-upgrade") for path in self.conffiles), self.conffiles)

    def test_truncated_diversions_file_is_refused(self) -> None:
        # Three lines per diversion. dpkg stops on a file that ends in the middle of one; so must the table, which
        # would else show that path as not diverted.
        lines = DIVERSIONS.splitlines(keepends=True)
        for count in (1, 2, 4, 5):
            with self.subTest(lines=count):
                (self.admindir / "diversions").write_text("".join(lines[:count]))
                with self.assertRaisesRegex(ValueError, "diversions: .*cut short"):
                    file_owners.dpkg_diversions(self.admindir)
        (self.admindir / "diversions").write_text("")
        self.assertEqual(file_owners.dpkg_diversions(self.admindir), {})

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

    def test_read_paths_keeps_a_hash_inside_a_path(self) -> None:
        # A comment starts at the beginning of a line or after a blank.
        paths_file = self.admindir / "paths.txt"
        paths_file.write_text("/usr/share/icons/C#.svg  # overlay #2\n  # indented\n/etc/a#b\n/etc/c\t# tab\n#/etc/d\n")
        self.assertEqual(file_owners.read_paths(paths_file), ["/usr/share/icons/C#.svg", "/etc/a#b", "/etc/c"])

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
        with self.assertRaises(file_owners.ExtractionError):
            self._extract(self.iso_a)
        self.assertFalse((self.work / "filesystem.squashfs").exists())
        self._extract(self.iso_a)
        self.assertEqual(self.fake.calls, ["osirrox", "osirrox", "unsquashfs"])


class ExtractionFailureTest(unittest.TestCase):
    """A failed extraction says why: the tool's own stderr is shown."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        (self.base / "a.iso").write_text("not an ISO")
        (self.base / "paths.txt").write_text("/etc/issue\n")

    def fake_tool(self, name: str, script: str) -> None:
        tool = self.base / "bin" / name
        tool.parent.mkdir(exist_ok=True)
        tool.write_text(f"#!/bin/sh\n{script}\n")
        tool.chmod(0o755)

    def run_main(self) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with (
            mock.patch.dict(os.environ, {"PATH": f"{self.base / 'bin'}:{os.environ.get('PATH', '/usr/bin:/bin')}"}),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            status = file_owners.main([str(self.base / "a.iso"), str(self.base / "paths.txt")])
        return status, out.getvalue(), err.getvalue()

    def test_osirrox_stderr_is_shown(self) -> None:
        self.fake_tool("osirrox", "echo 'xorriso : FAILURE : Cannot determine attributes' >&2; exit 5")
        self.assertEqual(
            self.run_main(),
            (1, "", "file-owners: osirrox exited 5:\n  xorriso : FAILURE : Cannot determine attributes\n"),
        )

    def test_unsquashfs_stderr_is_shown(self) -> None:
        self.fake_tool("osirrox", 'for last; do :; done; echo image > "${last}"')
        self.fake_tool("unsquashfs", "echo 'FATAL ERROR: no valid SQUASHFS superblock' >&2; exit 1")
        self.assertEqual(
            self.run_main(), (1, "", "file-owners: unsquashfs exited 1:\n  FATAL ERROR: no valid SQUASHFS superblock\n")
        )

    def test_warnings_of_a_good_extraction_are_shown(self) -> None:
        # unsquashfs can leave something out and still exit 0. osirrox's own ten lines of progress are not shown.
        self.fake_tool("osirrox", 'echo progress >&2; for last; do :; done; echo image > "${last}"')
        self.fake_tool("unsquashfs", """case "$*" in
  *-lls*) echo '-rw-r--r-- root/root 26 2025-12-01 10:00 squashfs-root/etc/issue' ;;
  *) while [ "$1" != -d ]; do shift; done; mkdir -p "$2/var/lib/dpkg/info"; echo 'write_xattr: skipped' >&2 ;;
esac""")
        status, out, err = self.run_main()
        self.assertEqual((status, err), (0, "write_xattr: skipped\n"))
        self.assertEqual(out.splitlines()[1:], ["/etc/issue\tf\t-\tno\t-"])

    def test_failed_listing_says_why(self) -> None:
        self.fake_tool("unsquashfs", "echo 'FATAL ERROR: corrupt table' >&2; exit 2")
        with mock.patch.dict(os.environ, {"PATH": f"{self.base / 'bin'}:/usr/bin:/bin"}):
            with self.assertRaisesRegex(file_owners.ExtractionError, "(?s)unsquashfs exited 2:.*corrupt table"):
                file_owners.list_tree(self.base / "x.squashfs")

    def test_long_stderr_keeps_its_end(self) -> None:
        # osirrox says what failed last, after its progress.
        self.fake_tool("osirrox", "i=0; while [ $i -lt 100 ]; do echo line $i >&2; i=$((i+1)); done; exit 5")
        _, _, err = self.run_main()
        self.assertIn("  line 99\n", err)
        self.assertNotIn("line 9\n", err)
        self.assertLessEqual(len(err.splitlines()), file_owners.STDERR_LINES + 1)

    def test_silent_failure(self) -> None:
        self.fake_tool("osirrox", "exit 5")
        self.assertEqual(self.run_main(), (1, "", "file-owners: osirrox exited 5: (nothing on stderr)\n"))


class RemoveTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)

    def test_read_only_tree(self) -> None:
        # osirrox and unsquashfs keep the image's modes: read-only folders, whose entries nobody may remove.
        top = self.base / "root.part"
        deep = top / "var/lib/dpkg"
        deep.mkdir(parents=True)
        (deep / "status").write_text("x")
        (deep / "status").chmod(0o400)
        (top / "closed").mkdir()
        (top / "closed/file").write_text("x")
        (top / "closed").chmod(0)
        for folder in (deep, deep.parent, top):
            folder.chmod(0o500)
        file_owners._remove(top)
        self.assertFalse(top.exists())

    def test_file_link_and_nothing(self) -> None:
        kept = self.base / "kept"
        kept.mkdir()
        (kept / "file").write_text("x")
        kept.chmod(0o500)
        self.addCleanup(kept.chmod, 0o700)
        link, file = self.base / "link", self.base / "file"
        link.symlink_to(kept)
        file.write_text("x")
        file.chmod(0o400)
        for path in (link, file, self.base / "absent"):
            file_owners._remove(path)
            self.assertFalse(os.path.lexists(path))
        # A link is removed, not what it points at.
        self.assertTrue((kept / "file").is_file())
        self.assertEqual(stat.S_IMODE(kept.stat().st_mode), 0o500)


if __name__ == "__main__":
    unittest.main()
