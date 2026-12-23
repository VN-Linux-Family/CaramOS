"""What build.sh keeps in build/ between two runs (TC-ISO-01): the unpacked Mint ISO in the cache and the work tree.

Both are used again only for the edition and the ISO they were made from. The scripts run without root: shell functions
play mount and unsquashfs, and build.sh itself runs with small programs in place of the ones it would install.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import unittest

from .test_mint_iso import REPO, ScriptTests

MINT = b"Mint's ISO\n"
NEWER = b"a newer ISO\n"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class ExtractTests(ScriptTests):
    # mount shows the ISO's content; unsquashfs unpacks "the system of <ISO>" and writes down that it did.
    TOOLS = """
    umount() { :; }
    sync() { :; }
    # The real one escapes letters with accents in any other locale.
    findmnt() { [ "$LC_ALL" = C.UTF-8 ] || return 2; [ ! -f mounts ] || cat mounts; }
    rsync() { cp -r build/mnt/. "${!#}"; }
    mount() { mkdir -p "${!#}/casper"; cp "${@:$#-1:1}" "${!#}/casper/filesystem.squashfs"; }
    unsquashfs() { echo unsquashfs >> calls; mkdir "$2"; cp "$3" "$2/system"; }
    """

    def extract(self, iso: bytes = MINT, edition: str = "cinnamon", before: str = "", step: str = "step_extract"):
        (self.folder / "mint.iso").write_bytes(iso)
        return self.bash(f"{self.TOOLS}\nMINT_ISO=mint.iso ISO_SHA256={sha256(iso)}\n{before}\n{step}", edition=edition)

    def unpacked(self) -> int:
        """How many times Mint's system was unpacked since the last question."""
        calls = self.folder / "calls"
        number = len(calls.read_text().splitlines()) if calls.exists() else 0
        calls.unlink(missing_ok=True)
        return number

    def read(self, name: str) -> bytes | None:
        path = self.folder / "build" / name
        return path.read_bytes() if path.is_file() else None

    def assertPassed(self, result: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_tree_says_what_it_is(self) -> None:
        self.assertPassed(self.extract())
        self.assertEqual(self.read("squashfs/system"), MINT)
        self.assertEqual(self.read("edition"), b"cinnamon\n")
        self.assertEqual(self.read("source-iso"), f"{sha256(MINT)}\n".encode())

    def test_cache_is_used_again_for_the_same_iso(self) -> None:
        self.assertPassed(self.extract())
        self.assertEqual(self.unpacked(), 1)
        self.assertPassed(self.extract())
        self.assertEqual(self.unpacked(), 0)
        self.assertEqual(self.read("squashfs/system"), MINT)

    def test_cache_of_another_iso_is_renewed(self) -> None:
        self.assertPassed(self.extract())
        self.assertPassed(self.extract(NEWER))
        self.assertEqual(self.read("squashfs/system"), NEWER)
        self.assertEqual(self.read("custom/casper/filesystem.squashfs"), NEWER)
        self.assertEqual(self.read("source-iso"), f"{sha256(NEWER)}\n".encode())

    def test_cache_that_was_cut_or_is_from_an_older_script_is_renewed(self) -> None:
        self.assertPassed(self.extract())
        self.unpacked()
        shutil.rmtree(self.folder / "build/cache_iso")
        (self.folder / "build/cache.sha256").unlink()
        self.assertPassed(self.extract())
        self.assertEqual(self.unpacked(), 1)
        # Stopped after unsquashfs, before the second copy.
        shutil.rmtree(self.folder / "build/cache")
        (self.folder / "build/cache.sha256").unlink()
        result = self.extract(before='cp() { [ "$1" != -a ] || return 1; command cp "$@"; }')
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.unpacked()
        self.assertPassed(self.extract())
        self.assertEqual(self.unpacked(), 1)

    def test_each_edition_has_its_cache(self) -> None:
        self.assertPassed(self.extract())
        self.assertPassed(self.extract(NEWER, edition="xfce"))
        self.assertEqual(self.unpacked(), 2)
        self.assertEqual(self.read("edition"), b"xfce\n")
        self.assertPassed(self.extract())
        self.assertPassed(self.extract(NEWER, edition="xfce"))
        self.assertEqual(self.unpacked(), 0)

    def test_tree_that_was_cut_is_not_used(self) -> None:
        # Every command that fills the tree fails in turn, also when a function in a condition calls step_extract.
        for command in ("mount", "rsync", "unsquashfs", "cp"):
            for step in ("step_extract", "step_extract || exit 3", "ensure_work_tree"):
                with self.subTest(command=command, step=step):
                    shutil.rmtree(self.folder / "build", ignore_errors=True)
                    result = self.extract(before=f"{command}() {{ return 1; }}", step=step)
                    self.assertNotEqual(result.returncode, 0, result.stdout)
                    self.assertIsNone(self.read("edition"))
                    if command == "cp":
                        (self.folder / "build/squashfs").mkdir(exist_ok=True)
                        result = self.extract(step="ensure_work_tree\necho went on")
                        self.assertNotIn("went on", result.stdout)
                        self.assertIn("make clean-work", result.stdout)

    def test_a_new_tree_has_no_mark_of_the_old_one(self) -> None:
        self.assertPassed(self.extract())
        (self.folder / "build/customized").touch()
        (self.folder / "build/debs").mkdir()
        self.assertPassed(self.extract())
        self.assertFalse((self.folder / "build/customized").exists())
        self.assertFalse((self.folder / "build/debs").exists())

    def test_nothing_is_deleted_under_a_mount(self) -> None:
        # umount can fail; /dev of the computer that builds would be emptied then.
        self.assertPassed(self.extract())
        dev = self.folder / "build/squashfs/dev"
        dev.mkdir()
        (dev / "null").touch()
        (self.folder / "mounts").write_text(f"/\n{dev.resolve()}\n", encoding="utf-8")
        for step in ("step_extract", "safe_remove_work_dirs", "safe_remove_work_dirs || true", "clean_virtual_dirs"):
            with self.subTest(step=step):
                result = self.extract(step=f"{step}\necho went on")
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertNotIn("went on", result.stdout)
                self.assertTrue((dev / "null").exists())
                self.assertIn(f"umount -l '{dev.resolve()}'", result.stdout)
        (self.folder / "mounts").write_text("/\n/home/somebody/build/squashfs/dev\n", encoding="utf-8")
        self.assertPassed(self.extract())

    def test_nothing_is_deleted_when_the_mounts_cannot_be_read(self) -> None:
        self.assertPassed(self.extract())
        for command in ("findmnt", "realpath"):
            for step in ("safe_remove_work_dirs", "safe_remove_work_dirs || true", "clean_virtual_dirs"):
                with self.subTest(command=command, step=step):
                    result = self.extract(before=f"{command}() {{ echo it is broken >&2; return 2; }}",
                                          step=f"{step}\necho went on")
                    self.assertNotEqual(result.returncode, 0, result.stdout)
                    self.assertNotIn("went on", result.stdout)
                    self.assertIn("ERROR", result.stdout)
                    self.assertEqual(self.read("squashfs/system"), MINT)

    def test_old_tree_that_stays_stops(self) -> None:
        # cp would put the new system into a folder of the old one.
        self.assertPassed(self.extract())
        result = self.extract(before='rm() { [[ " $* " != *squashfs* ]]; }')
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("ERROR", result.stdout)

    def test_clean_cache_takes_both_editions(self) -> None:
        self.assertPassed(self.extract())
        self.assertPassed(self.extract(NEWER, edition="xfce"))
        self.assertPassed(self.extract(step="safe_remove_work_dirs\nremove_cache"))
        self.assertEqual(sorted(path.name for path in (self.folder / "build").iterdir()), [])


class ModeTests(ScriptTests):
    """build.sh itself, on a tree that is there."""

    MODES = ("boot-only", "overlay-only", "customize-only", "shell", "repack-only", "iso-only", "quick")

    def setUp(self) -> None:
        super().setUp()
        # Every program that needs root or the network, or would be installed: it says its name and does nothing.
        tools = self.folder / "bin"
        tools.mkdir()
        for name in ("sync", "umount", "mount", "gum", "apt-get", "debconf-set-selections", "chroot", "mksquashfs",
                     "xorriso", "rsync"):
            (tools / name).write_text('#!/bin/sh\n[ "${0##*/}" != gum ] && echo "$0" >> calls || echo "$@"\n', "utf-8")
            (tools / name).chmod(0o755)
        (tools / "id").write_text("#!/bin/sh\necho 0\n", "utf-8")
        (tools / "id").chmod(0o755)
        (self.folder / "mint.iso").write_bytes(MINT)
        for name in ("squashfs/etc/issue", "custom/isolinux/isolinux.cfg", "customized"):
            path = self.folder / "build" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("Linux Mint\n", encoding="utf-8")
        self.mark("cinnamon", MINT)

    def mark(self, edition: str, iso: bytes) -> None:
        (self.folder / "build/edition").write_text(f"{edition}\n", "utf-8")
        (self.folder / "build/source-iso").write_text(f"{sha256(iso)}\n", "utf-8")

    def tree(self) -> dict[str, bytes]:
        return {str(path.relative_to(self.folder)): path.read_bytes()
                for path in (self.folder / "build").rglob("*") if path.is_file()}

    def build(self, mode: str, edition: str) -> subprocess.CompletedProcess[str]:
        env = {"PATH": f"{self.folder / 'bin'}:{os.environ['PATH']}", "LC_ALL": "C.UTF-8", "MINT_EDITION": edition,
               "CARAMOS_ISO_ANY": "1", "CI": "true"}
        return subprocess.run(["bash", str(REPO / "build.sh"), f"--{mode}", "mint.iso"], cwd=self.folder, text=True,
                              check=False, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                              env=env)

    def test_another_editions_tree_stops(self) -> None:
        before = self.tree()
        for mode in self.MODES:
            with self.subTest(mode=mode):
                result = self.build(mode, "xfce")
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertRegex(result.stdout, r"Cinnamon.*make clean-work")
                self.assertEqual(self.tree(), before)  # the mark of a finished tree and the boot menu are as they were

    def test_another_isos_tree_stops(self) -> None:
        self.mark("cinnamon", NEWER)
        before = self.tree()
        for mode in self.MODES:
            with self.subTest(mode=mode):
                result = self.build(mode, "cinnamon")
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertRegex(result.stdout, r"mint\.iso.*make clean-work")
                self.assertEqual(self.tree(), before)

    def test_tree_of_an_older_script_stops(self) -> None:
        (self.folder / "build/edition").unlink()
        before = self.tree()
        for mode in self.MODES:
            with self.subTest(mode=mode):
                result = self.build(mode, "cinnamon")
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("make clean-work", result.stdout)
                self.assertEqual(self.tree(), before)

    def test_the_right_tree_goes_on(self) -> None:
        result = self.build("boot-only", "cinnamon")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn(b"CaramOS", self.tree()["build/custom/isolinux/isolinux.cfg"])


if __name__ == "__main__":
    unittest.main()
