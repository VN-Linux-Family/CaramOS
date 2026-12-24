"""Tests for caramos_ota.old_kernel: a computer whose new kernel dpkg could not finish because of a DKMS driver. The way
out itself ran on a computer with CaramOS 1.6.0.1 that was stuck so, with a restart."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from caramos_ota import old_kernel  # noqa: E402

OLD, NEW = "6.14.0-37-generic", "7.0.0-56-generic"
DISK = "b0ba55a5-b87b-4ffd-98b4-ac2bee338a7b"
ENTRY = f"gnulinux-advanced-{DISK}>gnulinux-{OLD}-advanced-{DISK}"
MENU = f"""menuentry 'CaramOS' --class os $menuentry_id_option 'gnulinux-simple-{DISK}' {{
submenu 'Advanced options for CaramOS' $menuentry_id_option 'gnulinux-advanced-{DISK}' {{
\tmenuentry 'CaramOS, with Linux {OLD}' --class os $menuentry_id_option 'gnulinux-{OLD}-advanced-{DISK}' {{
\tmenuentry 'CaramOS, with Linux {OLD} (recovery mode)' $menuentry_id_option 'gnulinux-{OLD}-recovery-{DISK}' {{
}}
"""
STUCK = f"""bash ii 
linux-generic-hwe-24.04 iU 
linux-headers-{NEW} iF 
linux-image-{NEW} iF 
linux-image-{OLD} ii 
"""


class OldKernelTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.logs: list[str] = []
        for level in ("info", "warn"):
            self.enterContext(patch.object(old_kernel, f"log_{level}", self.logs.append))
        self.enterContext(patch.object(old_kernel, "ROOT", self.root))
        self.listed, self.grub = STUCK, 0
        self.commands: list[str] = []
        self.file("boot/grub/grub.cfg", MENU)
        self.file("etc/default/grub", "GRUB_DEFAULT=0\nGRUB_TIMEOUT=0\n")
        for release in (OLD, NEW):
            self.file(f"boot/vmlinuz-{release}", "")
        self.known("evdi/1.14", OLD)

    def file(self, path: str, text: str) -> None:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)

    def known(self, module: str, *kernels: str) -> None:
        self.file(f"var/lib/dkms/{module}/source/dkms.conf", 'AUTOINSTALL="yes"\n')
        for kernel in kernels:
            self.file(f"var/lib/dkms/{module}/{kernel}/x86_64/module/x.ko.zst", "")

    def run_(self, command):
        self.commands.append(command[0])
        return (0, self.listed) if command[0] == "dpkg-query" else (self.grub, "")

    def free(self, running: str = OLD) -> bool:
        return old_kernel.free(self.run_, running=running)

    def there(self, path: str) -> bool:
        return (self.root / path).exists()

    def test_the_old_kernel_stays_the_default_and_the_driver_is_skipped(self) -> None:
        self.assertTrue(self.free())
        self.assertIn(f"\nGRUB_DEFAULT='{ENTRY}'\n", (self.root / old_kernel.DEFAULT).read_text())
        self.assertTrue(self.there(old_kernel.SKIP))
        self.assertEqual((OLD, ["evdi/1.14"]), (old_kernel.kept(), old_kernel.waiting_for()))
        sourced = subprocess.run(["sh", "-c", '. "$1"; echo "$GRUB_DEFAULT"', "sh", self.root / old_kernel.DEFAULT],
                                 capture_output=True, text=True, check=True)
        self.assertEqual(ENTRY, sourced.stdout.strip())
        self.assertTrue(self.free(), "again after a cut: the same")

    def test_another_reason_changes_nothing(self) -> None:
        for listed, modules in ((STUCK, False), ("wps-office iF \n", True)):
            with self.subTest(listed=listed), patch.object(old_kernel.dkms_trial, "to_build", return_value={}
                                                           if not modules else {"evdi/1.14": True}):
                self.listed = listed
                self.assertFalse(self.free())
                self.assertFalse(self.there(old_kernel.DEFAULT) or self.there(old_kernel.SKIP))

    def test_nothing_changes_when_the_menu_cannot_keep_the_old_kernel(self) -> None:
        """A working driver is not lost at the next start without a word."""

        self.file("boot/grub/grub.cfg", "")
        self.assertFalse(self.free())
        self.file("boot/grub/grub.cfg", MENU)
        self.file("etc/default/grub.d/50_own.cfg", "GRUB_DEFAULT=saved\n")
        self.assertFalse(self.free())
        self.assertFalse(self.there(old_kernel.DEFAULT) or self.there(old_kernel.SKIP))

    def test_a_driver_that_the_running_kernel_does_not_use(self) -> None:
        for path in (self.root / "var/lib/dkms/evdi/1.14" / OLD).rglob("*.zst"):
            path.unlink()
        self.assertTrue(self.free())
        self.assertFalse(self.there(old_kernel.DEFAULT))
        self.assertTrue(self.there(old_kernel.SKIP))

    def test_a_computer_that_runs_the_unfinished_kernel_already(self) -> None:
        self.assertTrue(self.free(NEW))
        self.assertFalse(self.there(old_kernel.DEFAULT))

    def test_the_files_stay_while_the_driver_does_not_build(self) -> None:
        self.free()
        old_kernel.look_again(self.run_)
        self.assertTrue(self.there(old_kernel.DEFAULT) and self.there(old_kernel.SKIP))
        self.assertNotIn("update-grub", self.commands)

    def test_the_files_go_when_the_driver_builds_or_is_gone(self) -> None:
        for way in ("builds", "gone"):
            with self.subTest(way):
                self.free()
                if way == "builds":
                    self.known("evdi/1.14", NEW)
                else:
                    shutil.rmtree(self.root / "var/lib/dkms/evdi")   # what removing the package leaves
                old_kernel.look_again(self.run_)
                self.assertFalse(self.there(old_kernel.DEFAULT) or self.there(old_kernel.SKIP))
                self.assertEqual("update-grub", self.commands.pop())
                for path in (self.root / "var/lib/dkms/evdi/1.14" / NEW).rglob("*.zst"):
                    path.unlink()

    def test_a_boot_menu_that_cannot_be_written_is_tried_again(self) -> None:
        self.free()
        self.known("evdi/1.14", NEW)
        self.grub = 1
        old_kernel.look_again(self.run_)
        self.assertEqual(OLD, old_kernel.kept())

    def test_files_of_somebody_else_stay(self) -> None:
        self.file(old_kernel.SKIP, "")
        self.known("evdi/1.14", NEW)
        old_kernel.look_again(self.run_)
        self.assertTrue(self.there(old_kernel.SKIP))
        self.assertEqual([], self.commands)


if __name__ == "__main__":
    unittest.main()
