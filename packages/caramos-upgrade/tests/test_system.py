"""system.py: what of a computer the way back is about, and what stays as the person has it."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from caramos_upgrade import system


class SystemCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-system-")))
        self.root = self.tmp / "computer"
        self.root.mkdir()

    def write(self, name: str, text: str = "x") -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def mounts(self, *lines: str) -> None:
        """`/boot /dev/sda2 ext4`, and more words for the root of the mount and for the options of the file system."""
        text = ""
        for number, line in enumerate(lines):
            place, device, kind, inside, options = (*line.split(), "/", "rw")[:5]
            text += f"{number} 1 8:{number} {inside} {place} rw,relatime shared:1 - {kind} {device} {options}\n"
            if device.startswith("/dev/"):
                self.write(device.lstrip("/"))
                link = self.root / "dev/disk/by-uuid" / f"id-{Path(device).name}"
                link.parent.mkdir(parents=True, exist_ok=True)
                if not link.is_symlink():
                    link.symlink_to(f"../../{Path(device).name}")
        self.write("proc/self/mountinfo", text)


class DriveTests(SystemCase):
    def test_the_drives_of_the_system(self) -> None:
        """What packages write to, and nothing else: not the person's drives, not a folder that is mounted twice."""
        self.mounts("/ /dev/sda3 ext4", "/proc proc proc", "/boot /dev/sda2 ext4", "/boot/efi /dev/sda1 vfat", "/home /dev/sda4 ext4",
                    "/media/lan/USB /dev/sdb1 vfat", "/srv /dev/sdc1 ext4", "/var/lib/docker /dev/sdd1 ext4", "/snap/x/1 /dev/loop1 squashfs",
                    "/usr/share/mine /dev/sda3 ext4 /home/mine", "/run tmpfs tmpfs")
        self.assertEqual([(drive.mount, drive.uuid, drive.kind) for drive in system.drives(self.root)],
                         [("/", "id-sda3", "ext4"), ("/boot", "id-sda2", "ext4"), ("/boot/efi", "id-sda1", "vfat")])

    def test_a_subvolume(self) -> None:
        self.mounts("/ /dev/sda3 btrfs /@ rw,subvolid=256,subvol=/@", "/var /dev/sda3 btrfs /@var rw,subvolid=258,subvol=/@var",
                    "/home /dev/sda3 btrfs /@home rw,subvol=/@home")
        self.assertEqual([(drive.mount, drive.options) for drive in system.drives(self.root)],
                         [("/", "subvol=/@"), ("/var", "subvol=/@var")])

    def test_a_file_system_of_a_program(self) -> None:
        """lxcfs shows files of its own there. It is no part of the system that somebody has to find again."""
        self.mounts("/ /dev/sda3 ext4", "/var/lib/lxcfs lxcfs fuse.lxcfs")
        self.assertEqual([drive.mount for drive in system.drives(self.root)], ["/"])

    def test_a_drive_that_nobody_could_find_again(self) -> None:
        self.mounts("/ /dev/sda3 ext4", "/usr tank/usr ext4")
        with self.assertRaisesRegex(system.UnknownDrive, "/usr"):
            system.drives(self.root)


class RuleTests(SystemCase):
    def copied(self, mount: str = "/") -> set[str]:
        """What rsync takes with the rules, as the copy has it."""
        copy = self.tmp / "copy"
        subprocess.run(["rsync", "-a", "--delete", "--delete-excluded", *(f"--filter={rule}" for rule in system.rules(self.root, mount)),
                        f"{self.root / mount.lstrip('/')}/", f"{copy}/"], check=True)
        return {path.relative_to(copy).as_posix() for path in copy.rglob("*") if not path.is_dir()}

    def setUp(self) -> None:
        super().setUp()
        self.mounts("/ /dev/sda3 ext4")

    def test_what_is_copied(self) -> None:
        system_files = ["usr/bin/a", "etc/b", "var/lib/dpkg/status", "boot/vmlinuz-1", "var/cache/debconf/config.dat", "opt/google/chrome/c",
                        "bin.usr-is-merged/d", "var/lib/mysql/e"]
        stays = ["home/lan/a", "root/b", "srv/c", "usr/local/bin/d", "var/log/syslog", "tmp/e", "var/tmp/f", "var/lib/docker/g",
                 "var/lib/flatpak/h", "var/lib/bluetooth/i", "var/spool/cron/crontabs/lan", "opt/my game/j", "data/k", "swapfile",
                 "timeshift/snapshots/l", "var/cache/apt/archives/m.deb", "var/cache/caramos-upgrade/n", "var/lib/caramos-upgrade/o",
                 "media/p", "run/q", "var/lib/swap", "boot/caramos-before/vmlinuz", "var/mail/lan", "var/www/index.html", "var/lib/snapd/r"]
        for name in system_files + stays:
            self.write(name)
        self.write("var/lib/dpkg/info/google-chrome-stable.list", "/.\n/opt\n/opt/google\n/opt/google/chrome\n/opt/google/chrome/c\n")
        self.write("proc/swaps", "Filename Type Size Used Priority\n/dev/sda5 partition 1 0 -2\n/var/lib/swap file 1 0 -3\n")
        self.assertEqual(self.copied(), {*system_files, "var/lib/dpkg/info/google-chrome-stable.list"})
        # The folders are there, or nothing could be mounted on the copy.
        for name in ("proc", "dev", "run", "tmp", "home", "mnt"):
            (self.root / name).mkdir(exist_ok=True)
        self.copied()
        self.assertTrue((self.tmp / "copy/proc").is_dir() and (self.tmp / "copy/mnt").is_dir())

    def test_other_drives_are_not_of_this_one(self) -> None:
        self.mounts("/ /dev/sda3 ext4", "/boot /dev/sda2 ext4", "/var /dev/sda5 ext4", "/usr/share/photos /dev/sdb1 ext4")
        for name in ("usr/a", "boot/b", "var/lib/c", "var/log/d", "usr/share/photos/e", "boot/caramos-before/f"):
            self.write(name)
        self.assertEqual(self.copied(), {"usr/a"})
        self.assertEqual(self.copied("/var"), {"lib/c"})
        self.assertEqual(self.copied("/boot"), {"b"})

    def test_folders_of_people_below_var_and_usr(self) -> None:
        """/home can be shown from /var/home, or be a link to it, and somebody has a folder of their own on the large drive.
        None of it is the system's, and what is made there after the upgrade would be gone on the way back."""
        self.write("etc/fstab", "UUID=1 / ext4 defaults 0 1\n/var/khach /home/khach none bind 0 0\n/usr/share/a /mnt/a none rw,bind 0 0\n")
        self.write("etc/passwd", "root:x:0:0::/root:/bin/sh\ndaemon:x:1:1::/usr/sbin:/x\nlan:x:1000:1000::/home/lan:/bin/bash\n"
                                 "minh:x:1001:1001::/usr/lib/people/minh:/bin/bash\nx:x:1002:1002::/var/lib/dpkg:/bin/sh\n")
        self.write("var/lib/dpkg/info/base-files.list", "/.\n/usr\n/usr/share\n/usr/share/a\n/usr/share/a/x\n/usr/lib\n/var\n/var/lib\n/var/lib/dpkg\n/var/backups\n")
        system_files = ["usr/share/a/x", "var/lib/dpkg/status", "var/backups/b", "usr/lib/c", "var/spool/cups/d", "usr/lib/people/readme"]
        own = ["var/nha/lan/thesis.odt", "var/khach/photo", "var/samba/share/plan", "usr/lib/people/minh/letter", "usr/games2/mine"]
        for name in system_files + own:
            self.write(name)
        (self.root / "home").symlink_to("/var/nha")
        found = self.copied()
        self.assertEqual({name for name in own if name in found}, set())
        self.assertEqual({name for name in system_files if name not in found}, set())

    def test_virtual_machines_keep_what_belongs_to_their_disks(self) -> None:
        """The images stay as they are now, so their firmware, their TPM and their list of snapshots have to stay too."""
        for name in ("images/a.qcow2", "qemu/nvram/a_VARS.fd", "qemu/snapshot/a/b.xml", "swtpm/x/tpm2/state"):
            self.write(f"var/lib/libvirt/{name}")
        self.write("var/opt/mssql/data/master.mdf")
        self.write("var/local/mine")
        self.assertEqual(self.copied(), {"etc/passwd"} & self.copied())

    def test_a_mount_that_nobody_may_look_at(self) -> None:
        """What a session mounts for itself (gvfs, an AppImage) is closed for root too."""
        self.mounts("/ /dev/sda3 ext4", "/run/user/1000/gvfs gvfsd-fuse fuse.gvfsd-fuse", "/usr/share/closed/in x fuse.x")
        for name in ("run/user/1000", "usr/share/closed"):
            (self.root / name / "in").mkdir(parents=True)
            (self.root / name).chmod(0)
            self.addCleanup((self.root / name).chmod, 0o755)
        found = system.rules(self.root)
        # rsync could not even ask what it is, so its name is left out as well.
        self.assertIn("- /usr/share/closed/in", found)

    def test_a_name_with_signs_of_a_pattern(self) -> None:
        for name in ("opt/a[1]*/x", "opt/a1b/y"):
            self.write(name)
        self.write("var/lib/dpkg/info/a.list", "/opt/a[1]*\n/opt/a[1]*/x\n")
        self.assertIn("opt/a[1]*/x", self.copied())
        self.assertNotIn("opt/a1b/y", self.copied())

    def test_the_size(self) -> None:
        for name in ("usr/a", "home/b", "var/lib/docker/c", "var/lib/dpkg/d", "opt/mine/e", "data/f"):
            self.write(name).write_bytes(b"x" * 2**20)
        self.assertEqual(system.size(self.root) // 2**20, 2)


if __name__ == "__main__":
    unittest.main()
