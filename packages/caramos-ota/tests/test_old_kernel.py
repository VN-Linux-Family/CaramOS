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
TOP_LEVEL = 'if [ "x$GRUB_TOP_LEVEL" != x ]; then\n'
NEW_MENU = f"{MENU}# written again\n"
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
        self.new_menu = NEW_MENU
        self.commands: list[str] = []
        self.file("boot/grub/grub.cfg", MENU)
        self.file("etc/default/grub", "GRUB_DEFAULT=0\nGRUB_TIMEOUT=0\n")
        for release in (OLD, NEW):
            self.file(f"boot/vmlinuz-{release}", "")
            self.file(f"boot/initrd.img-{release}", "")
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
        if command[0] == "update-grub":
            self.assertEqual("-o", command[1])
            Path(command[2]).write_text(self.new_menu)
        return (0, self.listed) if command[0] == "dpkg-query" else (self.grub, "")

    def free(self, running: str = OLD) -> bool:
        return old_kernel.free(self.run_, running=running)

    def there(self, path: str) -> bool:
        return (self.root / path).exists()

    def test_the_old_kernel_stays_the_default_and_the_driver_is_skipped(self) -> None:
        self.assertTrue(self.free())
        self.assertIn(f" || GRUB_DEFAULT='{ENTRY}'\n", (self.root / old_kernel.DEFAULT).read_text())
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
        self.file("etc/grub.d/10_linux", "#!/bin/sh\n")   # one that cannot put a kernel first
        self.assertFalse(self.free())
        self.file("etc/grub.d/10_linux", TOP_LEVEL)
        self.file("etc/default/grub.d/50_own.cfg", "GRUB_DEFAULT='1>2'\n")   # a number that means another kernel then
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

    def hold(self, running: str = OLD) -> bool:
        self.listed = "bash ii \n"
        return old_kernel.hold(self.run_, running=running)

    def test_a_kernel_finished_by_hand_without_the_driver_is_not_started_next(self) -> None:
        """UP-3 of batch 1: RELEASE_UPGRADE_IN_PROGRESS=1 dpkg --configure -a finished the kernel without evdi."""

        with patch.object(old_kernel, "_newest", return_value=NEW):
            self.assertTrue(self.hold())
            self.assertIn(f" || GRUB_DEFAULT='{ENTRY}'\n", (self.root / old_kernel.DEFAULT).read_text())
            self.assertEqual((OLD, ["evdi/1.14"]), (old_kernel.kept(), old_kernel.waiting_for()))
            self.assertIn("update-grub", self.commands)
            self.assertFalse(self.there(old_kernel.SKIP), "dpkg is whole: DKMS's switch is not needed")
            self.assertFalse(self.hold(), "once is enough")
            old_kernel.look_again(self.run_)
            self.assertEqual(OLD, old_kernel.kept())
            self.known("evdi/1.14", OLD, NEW)
            old_kernel.look_again(self.run_)
            self.assertEqual("", old_kernel.kept())

    def test_the_newest_kernel_started_by_hand_stands(self) -> None:
        """rev-batch-1x: the driver does not build (its headers are missing), and the person picked the newest kernel
        under "Advanced options" once. The old kernel went on starting at every later start; now the choice stands, and
        DKMS's switch stays while the driver does not build."""

        with patch.object(old_kernel, "_newest", return_value=NEW):
            for keep in ("hold", "free"):
                with self.subTest(keep):
                    self.listed = STUCK
                    self.assertTrue(self.hold() if keep == "hold" else self.free())
                    old_kernel.look_again(self.run_, running=OLD)
                    self.assertEqual(OLD, old_kernel.kept(), "started as the menu says: nothing changes")
                    self.commands.clear()
                    old_kernel.look_again(self.run_, running=NEW)
                    self.assertEqual("", old_kernel.kept())
                    self.assertFalse(self.there(old_kernel.GOING))
                    self.assertEqual(["update-grub"], self.commands)
                    self.assertEqual(keep == "free", self.there(old_kernel.SKIP))
                    self.assertIn(f"Kernel {NEW} was started by hand without evdi/1.14", self.logs[-1])
                    self.assertFalse(self.hold(NEW), "and it is not taken back")

    def test_hold_leaves_every_other_computer_as_it_is(self) -> None:
        with patch.object(old_kernel, "_newest", return_value=NEW):
            with self.subTest("started with the newest kernel already: no other kernel is chosen for the person"):
                self.assertFalse(self.hold(NEW))
            with self.subTest("the driver is built for the newest kernel"):
                self.known("evdi/1.14", OLD, NEW)
                self.assertFalse(self.hold())
            self.known("evdi/1.14", OLD)
            with self.subTest("the driver rules some kernels out by itself"):
                self.file("var/lib/dkms/evdi/1.14/source/dkms.conf", 'AUTOINSTALL="yes"\nBUILD_EXCLUSIVE_KERNEL="^6"\n')
                self.assertFalse(self.hold())
            self.known("evdi/1.14", OLD)
            with self.subTest("the newest kernel has no initrd"):
                (self.root / f"boot/initrd.img-{NEW}").unlink()
                self.assertFalse(self.hold())
                self.file(f"boot/initrd.img-{NEW}", "")
            with self.subTest("update-grub fails"):
                self.grub = 1
                self.assertFalse(self.hold())
                self.grub = 0
            with self.subTest("the boot menu has no entry of the running kernel"):
                self.file("boot/grub/grub.cfg", "")
                self.assertFalse(self.hold())
        self.assertFalse(self.there(old_kernel.DEFAULT) or self.there(old_kernel.SKIP))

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

        self.assertEqual(MENU, (self.root / old_kernel.MENU).read_text())
        self.grub, self.new_menu = 0, ""
        old_kernel.look_again(self.run_)
        self.assertEqual((OLD, MENU), (old_kernel.kept(), (self.root / old_kernel.MENU).read_text()))
        self.new_menu = NEW_MENU
        old_kernel.look_again(self.run_)
        self.assertEqual(NEW_MENU, (self.root / old_kernel.MENU).read_text())
        self.assertEqual(["grub.cfg"], [path.name for path in (self.root / "boot/grub").iterdir()])

    def test_a_power_cut_before_the_new_menu_is_there(self) -> None:
        """The old menu starts the old kernel still: the next run has to know that the menu is not written yet."""

        self.free()
        self.known("evdi/1.14", NEW)
        with self.assertRaises(KeyboardInterrupt):
            old_kernel.look_again(lambda command: (_ for _ in ()).throw(KeyboardInterrupt()))
        self.assertFalse(self.there(old_kernel.DEFAULT), "GRUB would still read it")
        self.commands.clear()
        old_kernel.look_again(self.run_)
        self.assertEqual(["update-grub"], self.commands)
        self.assertEqual(NEW_MENU, (self.root / old_kernel.MENU).read_text())
        self.assertFalse(any(self.there(path) for path in (old_kernel.DEFAULT, old_kernel.GOING, old_kernel.SKIP)))

    def test_never_to_a_kernel_without_an_initrd(self) -> None:
        self.free()
        self.known("evdi/1.14", NEW)
        (self.root / f"boot/initrd.img-{NEW}").unlink()
        old_kernel.look_again(self.run_)
        self.assertEqual(OLD, old_kernel.kept())
        self.assertNotIn("update-grub", self.commands)

    def test_the_file_is_the_last_one_that_grub_reads(self) -> None:
        self.assertEqual("99-own.cfg", min("99-own.cfg", Path(old_kernel.DEFAULT).name))
        self.assertFalse(old_kernel.GOING.endswith(".cfg"))

    def test_an_entry_after_the_submenu_is_not_in_it(self) -> None:
        """As grub-customizer writes them."""

        name = f"gnulinux-{OLD}-advanced-{DISK}"
        self.file("boot/grub/grub.cfg", f"submenu 'x' $menuentry_id_option 'gnulinux-advanced-{DISK}' {{\n\tmenuentry 'y' "
                  f"$menuentry_id_option 'gnulinux-{NEW}-advanced-{DISK}' {{\n\t}}\n}}\n"
                  f"menuentry 'z' $menuentry_id_option '{name}' {{\n}}\n")
        self.assertEqual(name, old_kernel.menu_entry(OLD))

    def settings(self, own: str) -> list[str]:
        """What grub-mkconfig reads: GRUB_DEFAULT and GRUB_TOP_LEVEL, with this in /etc/default/grub."""

        sourced = subprocess.run(["sh", "-ec", 'GRUB_DEFAULT="$2"; . "$1"; echo "$GRUB_DEFAULT $GRUB_TOP_LEVEL"', "sh",
                                  self.root / old_kernel.DEFAULT, own], capture_output=True, text=True, check=True)
        return sourced.stdout.split()

    def test_a_default_chosen_later_stands(self) -> None:
        self.free()
        for own, starts in (("", ENTRY), ("0", ENTRY), ("saved", "saved"), ("2", "2")):
            self.assertEqual([starts, f"/boot/vmlinuz-{OLD}"], self.settings(own), own)

    def test_a_default_that_somebody_chose_is_freed_too_and_stands(self) -> None:
        self.file("etc/grub.d/10_linux", TOP_LEVEL)
        for own in ("saved", "2", "osprober-efi-1234", "gnulinux-advanced-x>gnulinux-y"):
            with self.subTest(own):
                self.file("etc/default/grub", f"GRUB_DEFAULT='{own}'\n")
                self.assertTrue(self.free())
                self.assertEqual([own, f"/boot/vmlinuz-{OLD}"], self.settings(own))
                self.assertEqual((OLD, ["evdi/1.14"]), (old_kernel.kept(), old_kernel.waiting_for()))
                (self.root / old_kernel.DEFAULT).unlink()

    def test_the_package_of_a_driver_that_was_left_unfinished(self) -> None:
        """Mint's Update Manager brought a new evdi-dkms that does not build for the kernel that runs."""

        self.listed = f"evdi-dkms iF \nlinux-image-{OLD} ii \n"
        self.assertFalse(self.free(NEW), "not a package of DKMS, as far as dpkg says")
        self.file("var/lib/dpkg/info/evdi-dkms.list", "/.\n/usr/src/evdi-1.14\n/usr/src/evdi-1.14/dkms.conf\n")
        self.assertTrue(self.free(NEW))
        self.assertTrue(self.there(old_kernel.SKIP))
        self.assertFalse(self.there(old_kernel.DEFAULT))
        self.known("evdi/1.14", NEW)
        (self.root / old_kernel.SKIP).unlink()
        self.assertFalse(self.free(NEW), "it is built: something else is wrong with it")

    def test_a_driver_package_that_builds_only_for_the_kernel_that_runs(self) -> None:
        """No script of a kernel writes the boot menu then, and the menu there is starts the newest one."""

        self.listed = "evdi-dkms iF \n"
        self.file("var/lib/dpkg/info/evdi-dkms.list", "/usr/src/evdi-1.14/dkms.conf\n")
        self.grub = 1
        self.assertTrue(self.free())
        self.assertEqual("", old_kernel.kept(), "the menu is as it was")
        self.grub = 0
        self.assertTrue(self.free())
        self.assertEqual((OLD, NEW_MENU), (old_kernel.kept(), (self.root / old_kernel.MENU).read_text()))

    def test_files_of_somebody_else_stay(self) -> None:
        self.file(old_kernel.SKIP, "")
        self.known("evdi/1.14", NEW)
        old_kernel.look_again(self.run_)
        self.assertTrue(self.there(old_kernel.SKIP))
        self.assertEqual([], self.commands)


if __name__ == "__main__":
    unittest.main()
