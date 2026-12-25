"""The hooks that Ubiquity runs in target-config, on a new system that is only a folder."""

import os
import subprocess
import tempfile
import unittest
import unittest.mock
from pathlib import Path

HOOKS = Path(__file__).resolve().parents[3] / "config/includes.chroot/usr/lib/ubiquity/target-config"


class Target(unittest.TestCase):
    """The hooks on a new system that is only a folder."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.target = Path(folder.name)

    def write(self, place, text=""):
        path = self.target / place
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def run_hook(self, name):
        run = subprocess.run(["sh", str(HOOKS / name)], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                             env={"PATH": os.environ["PATH"], "CARAMOS_TARGET": str(self.target), "CARAMOS_CMDLINE": "/dev/null"})
        self.assertEqual((run.returncode, run.stdout), (0, ""), run.stderr)

    def boot(self, *versions):
        for version in versions:
            for name in ("vmlinuz", "initrd.img", "System.map", "config"):
                self.write(f"boot/{name}-{version}")

    def kernels(self):
        return sorted(p.name.partition("-")[2] for p in (self.target / "boot").glob("vmlinuz-*"))

    def test_kernels_of_the_system_before_go(self):
        # Without its modules a kernel ends in the emergency mode, and GRUB starts the newest number.
        self.boot("6.14.0-37-generic", "6.17.0-35-generic", "6.17.0-99-generic")
        self.write("boot/vmlinuz-6.17.0-35-generic.efi.signed")
        self.write("boot/grub/grubenv")
        self.write("usr/lib/modules/6.17.0-35-generic/kernel/fs/ext4.ko")
        (self.target / "boot/vmlinuz").symlink_to("vmlinuz-6.17.0-35-generic")
        (self.target / "boot/vmlinuz.old").symlink_to("vmlinuz-6.14.0-37-generic")
        self.run_hook("70caramos_old_kernels")
        self.assertEqual(sorted(p.name for p in (self.target / "boot").iterdir()),
                         ["System.map-6.17.0-35-generic", "config-6.17.0-35-generic", "grub", "initrd.img-6.17.0-35-generic", "vmlinuz",
                          "vmlinuz-6.17.0-35-generic", "vmlinuz-6.17.0-35-generic.efi.signed"])

    def test_the_only_kernels_stay(self):
        self.boot("6.14.0-37-generic")
        self.run_hook("70caramos_old_kernels")
        self.assertEqual(self.kernels(), ["6.14.0-37-generic"])

    def test_a_boot_partition_of_its_own_is_left_alone(self):
        self.boot("6.14.0-37-generic", "6.17.0-35-generic")
        self.write("usr/lib/modules/6.17.0-35-generic/kernel/fs/ext4.ko")
        findmnt = self.write("bin/findmnt", '#!/bin/sh\ncase "$*" in */boot) echo /dev/vda2 ;; *) exit 1 ;; esac\n')
        findmnt.chmod(0o755)
        with unittest.mock.patch.dict(os.environ, PATH=f"{findmnt.parent}:{os.environ['PATH']}"):
            self.run_hook("70caramos_old_kernels")
        self.assertEqual(self.kernels(), ["6.14.0-37-generic", "6.17.0-35-generic"])

if __name__ == "__main__":
    unittest.main()
