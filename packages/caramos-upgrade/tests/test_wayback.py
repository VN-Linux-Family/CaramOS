"""wayback.py: which way back a computer gets, making it, and giving it up again."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import cuts
from wayback_computer import KERNEL, WayBackCase

from caramos_convert.checks import SPARE
from caramos_upgrade import back, endings, journal, system, wayback

GIB = 2**30
DAY = 86400


class ChooseTests(WayBackCase):
    def free(self, size: int) -> None:
        self.enterContext(mock.patch.object(wayback, "_free", return_value=size))

    def timeshift(self, uuid: str = "id-sda2", **more: str) -> None:
        self.write("usr/bin/timeshift")
        self.write("etc/timeshift/timeshift.json", json.dumps({"backup_device_uuid": uuid, **more}))

    def test_a_copy(self) -> None:
        self.free(10 * GIB)
        way = wayback.choose(self.root)
        self.assertEqual((way.kind, way.why), ("copy", "no-timeshift"))
        self.assertGreater(way.needs_bytes, 0)

    def test_the_view_of_the_upgrade_is_a_computer_too(self) -> None:
        self.free(10 * GIB)
        class View:
            root = self.root
        self.assertEqual(wayback.choose(View()), wayback.choose(self.root))

    def test_timeshift(self) -> None:
        self.free(10 * GIB)
        self.timeshift()
        self.assertEqual((wayback.choose(self.root).kind, wayback.choose(self.root).why), ("timeshift", "timeshift"))

    def test_timeshift_on_another_encrypted_drive(self) -> None:
        """Nobody opens that one at a start, so its snapshot could not be brought back from there."""
        self.free(10 * GIB)
        self.write("dev/sdb1")
        (self.root / "dev/disk/by-uuid/id-sdb1").symlink_to("../../sdb1")
        self.timeshift("id-sdb1", parent_device_uuid="id-luks")
        self.assertEqual(wayback.choose(self.root).kind, "copy")
        self.timeshift("id-sdb1", parent_device_uuid="")
        self.assertEqual(wayback.choose(self.root).kind, "timeshift")
        # The computer's own encrypted disk is open by then.
        self.timeshift("id-sda2", parent_device_uuid="id-luks")
        self.assertEqual(wayback.choose(self.root).kind, "timeshift")

    def test_timeshift_without_room(self) -> None:
        """It copies Flatpak programs and the download as well. Our copy leaves them out, and can still fit."""
        self.timeshift()
        self.write("var/lib/flatpak/a").write_bytes(b"x" * 2**20)
        ours = system.size(self.root)
        self.free(SPARE + ours + 2**19)
        way = wayback.choose(self.root)
        self.assertEqual((way.kind, way.why), ("copy", "timeshift-full"))

    def test_no_room(self) -> None:
        self.free(SPARE)
        way = wayback.choose(self.root)
        self.assertEqual((way.kind, way.why), ("none", "no-room"))
        self.assertGreater(way.needs_bytes, 0)
        with self.assertRaises(wayback.WayBackFailed):
            wayback.make(way, lambda *_: None)
        self.assertFalse(self.folder.parent.exists())

    def test_what_is_there_already_counts(self) -> None:
        """A copy that was cut goes on, and needs less."""
        self.write("usr/share/big").write_bytes(b"x" * 2**21)
        before = wayback.choose(self.root).needs_bytes
        self.write(f"{wayback.FOLDER}.new/root/usr/share/big").write_bytes(b"x" * 2**21)
        self.assertLess(wayback.choose(self.root).needs_bytes, before - 2**20)

    def test_nobody_can_tell(self) -> None:
        self.program("du", "#!/bin/sh\nexit 1\n")
        self.assertEqual((wayback.choose(self.root).kind, wayback.choose(self.root).why), ("none", "unmeasured"))

    def test_a_drive_that_nobody_finds_again(self) -> None:
        self.write("proc/self/mountinfo", "20 1 8:2 / / rw - ext4 /dev/sda2 rw\n21 1 9:1 / /usr rw - zfs tank/usr rw\n")
        self.assertEqual((wayback.choose(self.root).kind, wayback.choose(self.root).why), ("none", "drive"))

    def test_the_words_come_with_it(self) -> None:
        self.free(SPARE)
        way = wayback.choose(self.root)
        with mock.patch.dict(os.environ, {"LC_ALL": "vi_VN.UTF-8", "LANGUAGE": ""}):
            self.assertEqual(way.words, wayback.words(way, "vi"))

    def test_words(self) -> None:
        for kind, whys in wayback.WHYS.items():
            for why in whys:
                for lang in ("vi", "en"):
                    text = wayback.words(wayback.Way(kind, 5 * GIB, why, free_bytes=GIB), lang)
                    with self.subTest(kind=kind, why=why, lang=lang):
                        self.assertNotRegex(text, r"[{}]|  |khoảng khoảng|about about")
                        self.assertRegex(text, r"[.]$")
                        self.assertEqual(bool(re.search("[ăâđêôơưạảấầậếềệộợụ]", text)), lang == "vi")


class MakeTests(WayBackCase):
    def test_a_whole_copy(self) -> None:
        self.make()
        copy = self.folder / "root"
        self.assertEqual((copy / "usr/bin/program").read_text(), "old")
        self.assertEqual(os.readlink(copy / "usr/bin/link"), "program")
        self.assertEqual((copy / "var/cache/debconf/config.dat").read_text(), "old")
        for name in ("home/lan", "srv/photos", "var/log/syslog", "usr/local/bin"):
            self.assertFalse((copy / name).exists(), name)
        self.assertTrue((copy / "home").is_dir())
        self.assertEqual(self.folder.stat().st_mode & 0o777, 0o700, "it has old programs with rights of root")
        way = wayback.exists(self.root)
        self.assertEqual((way.kind, way.root), ("copy", self.root))
        self.assertLess(abs(way.made - time.time()), 60)
        self.assertEqual((self.said[0], self.said[-1], self.said), (0, 100, sorted(self.said)))
        self.assertFalse(Path(f"{self.folder}.new").exists())

    def test_what_starts_it(self) -> None:
        """A kernel and an initrd of its own, with the words that this computer starts with, and an entry in the menu."""
        self.make()
        boot = self.root / wayback.BOOT
        self.assertEqual((boot / "vmlinuz").read_text(), "kernel")
        self.assertEqual((boot / "cmdline").read_text(), "root=UUID=id-sda2 ro nomodeset loglevel=3 noresume caramos.before\n")
        script = (boot / "initrd.img").read_text()
        self.assertIn("ROOT='id-sda2||ext4'", script)
        self.assertNotRegex(script, "@[A-Z]+@")
        self.assertEqual(subprocess.run(["sh", "-n"], input=script, text=True, check=False).returncode, 0)
        self.assertIn("42_caramos_before", self.read("boot/grub/grub.cfg"))
        self.assertIn(f"-o /{wayback.BOOT}/initrd.img.new {KERNEL}", (self.tmp / "calls").read_text())
        # The copy has the entry as well: the menu that comes back has it until the way back is through.
        self.assertIn("42_caramos_before", (self.folder / "root/boot/grub/grub.cfg").read_text())
        self.assertFalse((self.folder / "root" / wayback.BOOT / "vmlinuz").exists())
        # For somebody with a USB stick.
        self.assertEqual((self.folder.parent / wayback.STARTER).read_text(), script)
        self.assertEqual((self.folder / "back.py").read_bytes(), Path(back.__file__).read_bytes())

    def test_words_before_the_passphrase(self) -> None:
        """The initrd asks in English and shows nothing of what is typed."""
        self.make()
        script = (self.tmp / "before-the-disk").read_text()
        table = self.write("crypttab", "")
        font = self.tmp / "bin/setfont"
        font.write_text("#!/bin/sh\nexit 0\n")
        font.chmod(0o755)
        def said() -> str:
            return subprocess.run(["sh"], input=script.replace("/cryptroot/crypttab", str(table)), capture_output=True, text=True, check=True).stdout
        self.assertEqual(said(), "")
        table.write_text("data UUID=1 /etc/key luks\n")
        self.assertEqual(said(), "")
        table.write_text("vda4_crypt UUID=1 none luks,discard\n")
        self.assertRegex(said(), "mật khẩu ổ đĩa(?s:.*)passphrase")
        # The console has no Vietnamese letters by itself then.
        font.write_text("#!/bin/sh\nexit 1\n")
        self.assertRegex(said(), "mat khau o dia(?s:.*)passphrase")
        self.assertTrue(said().isascii())

    def test_the_letters_for_them(self) -> None:
        """Seen on a machine: at that moment the console shows signs in the place of ổ, ạ and ữ."""
        self.make()
        self.assertIn("Vietnamese-Fixed16", (self.tmp / "hook").read_text())

    def test_a_menu_that_nobody_would_see(self) -> None:
        """After a start that failed GRUB shows its menu, but on btrfs and LVM it cannot write that down, and with BIOS it says nothing."""
        self.make()
        lib = self.write("grub/grub-mkconfig_lib", """
make_system_path_relative_to_its_root() { echo /boot/caramos-before; }
prepare_grub_to_access_device() { echo "search it"; }
grub_probe() { case $1 in *fs) echo $FS;; *) echo $ABSTRACTION;; esac; }
grub_probe=grub_probe
""")
        script = (wayback.SHARE / "42_caramos_before").read_text().replace("folder=/boot", f"folder={self.root / 'boot'}")
        for file_system, abstraction, seen in (("ext2", "", False), ("btrfs", "", True), ("ext2", "lvm", True), ("ext2", "cryptodisk lvm", True)):
            with self.subTest(file_system, abstraction=abstraction):
                done = subprocess.run(["sh"], input=script, capture_output=True, text=True, check=True, env={
                    **os.environ, "pkgdatadir": str(lib.parent), "FS": file_system, "ABSTRACTION": abstraction})
                self.assertIn("--id caramos-before", done.stdout)
                self.assertEqual("set timeout=5" in done.stdout, seen, done.stdout)
                if shutil.which("grub-script-check"):
                    subprocess.run(["grub-script-check"], input=done.stdout, text=True, check=True)

    def test_a_computer_that_sleeps_on_its_disk(self) -> None:
        """An image of CaramOS 2 in the swap must not wake up in the place of the way back, over files that it is replacing."""
        self.write("proc/cmdline", "root=UUID=id-sda2 ro resume=UUID=swap resume_offset=34816 quiet\n")
        self.make()
        self.assertEqual((self.root / wayback.BOOT / "cmdline").read_text(), "root=UUID=id-sda2 ro loglevel=3 noresume caramos.before\n")

    def test_btrfs_that_takes_no_snapshot(self) -> None:
        """A swap file that is in use forbids it ("Text file busy"). The room for a copy was asked for anyway."""
        self.program("btrfs", '#!/bin/sh\necho "ERROR: cannot snapshot: Text file busy" >&2; exit 1\n')
        with mock.patch.object(wayback, "_can_snapshot", return_value=True):
            self.make()
        self.assertEqual((self.folder / "root/usr/bin/program").read_text(), "old")
        self.assertEqual((wayback.exists(self.root).kind, wayback.exists(self.root).why), ("copy", "no-timeshift"))
        self.assertIn("entries", self.mark["drives"][0])

    def test_other_drives(self) -> None:
        self.write("proc/self/mountinfo", "20 1 8:2 / / rw - ext4 /dev/sda2 rw\n21 20 8:1 / /boot/efi rw - vfat /dev/sda1 rw\n")
        self.write("dev/sda1")
        (self.root / "dev/disk/by-uuid/AB-CD").symlink_to("../../sda1")
        for name in ("ubuntu/shimx64.efi", "BOOT/BOOTX64.EFI", "Microsoft/Boot/bootmgfw.efi"):
            self.write(f"boot/efi/EFI/{name}")
        self.make()
        efi = self.folder / "drives/boot-efi/EFI"
        self.assertEqual({path.name for path in efi.iterdir()}, {"ubuntu", "BOOT"}, "Windows has its own updates")
        self.assertEqual(list((self.folder / "root/boot/efi").iterdir()), [])
        self.assertEqual([(drive["mount"], drive["uuid"], drive["folder"]) for drive in self.mark["drives"]],
                         [("/", "id-sda2", "root"), ("/boot/efi", "AB-CD", "drives/boot-efi")])
        self.assertIn("AB-CD|/boot/efi|vfat||drives/boot-efi", (self.folder.parent / wayback.STARTER).read_text())

    def test_a_cut_at_every_point(self) -> None:
        """Before the end there is no way back, whatever lies there, and the next time goes on."""
        for point in ("way-boot", "way-copy", "way-copy:2", "way-checked", "way-mark", "way-name"):
            with self.subTest(point=point):
                self.assertTrue(cuts.killed(point, self.make))
                self.assertIsNone(wayback.exists(self.root))
                with self.assertRaises(wayback.WayBackFailed):
                    wayback.restore_at_next_start(self.root)
        self.make()
        self.assertIsNotNone(wayback.exists(self.root))

    def test_a_cut_leaves_empty_files_that_look_whole(self) -> None:
        """Their size and their time are on the disk, and what was in them is not."""
        self.assertTrue(cuts.killed("way-checked", self.make))
        path = Path(f"{self.folder}.new/root/usr/bin/program")
        state = path.stat()
        path.write_text("\0\0\0")
        os.utime(path, ns=(state.st_mtime_ns, state.st_mtime_ns))
        with mock.patch.object(wayback, "SAMPLE", 0):
            self.make()
        self.assertEqual((self.folder / "root/usr/bin/program").read_text(), "old")

    def test_a_new_one_in_the_place_of_an_older_one(self) -> None:
        """The person has waited with the upgrade. A cut on the way leaves none, not the one of then."""
        self.make()
        self.write("usr/bin/program", "newer")
        self.write("usr/bin/goes").unlink()
        self.assertTrue(cuts.killed("way-copy", self.make))
        self.assertIsNone(wayback.exists(self.root))
        self.make()
        self.assertEqual((self.folder / "root/usr/bin/program").read_text(), "newer")
        self.assertFalse((self.folder / "root/usr/bin/goes").exists())

    def nothing_left(self) -> None:
        self.assertIsNone(wayback.exists(self.root))
        self.assertEqual([path.name for path in self.folder.parent.glob("*")], [])
        self.assertFalse((self.root / wayback.BOOT).exists())
        self.assertNotIn("42_caramos_before", self.read("boot/grub/grub.cfg"))

    def test_a_full_disk(self) -> None:
        self.program("rsync", '#!/bin/sh\necho "rsync: write failed: No space left on device (28)" >&2\nexit 11\n')
        with self.assertRaises(wayback.WayBackFailed) as raised:
            self.make()
        self.assertEqual(raised.exception.code, "room")
        self.nothing_left()

    def test_a_full_disk_that_rsync_does_not_name(self) -> None:
        """Its receiver is gone before the words get through: "write error: Broken pipe", status 10, seen in the lab."""
        for free, code in ((SPARE - 1, "room"), (SPARE, "copy")):
            with self.subTest(free=free):
                self.program("rsync", '#!/bin/sh\necho "rsync: [sender] write error: Broken pipe (32)" >&2\nexit 10\n')
                begun = self.folder.with_name(f"{self.folder.name}.new") / "root"
                with (mock.patch.object(wayback, "_free", side_effect=lambda _: free if begun.exists() else 100 * GIB),
                      self.assertRaises(wayback.WayBackFailed) as raised):
                    self.make()
                self.assertEqual(raised.exception.code, code)
                self.nothing_left()

    def test_rsync_fails(self) -> None:
        self.program("rsync", '#!/bin/sh\necho "rsync: read errors: Input/output error (5)" >&2\nexit 23\n')
        with self.assertRaises(wayback.WayBackFailed) as raised:
            self.make()
        self.assertEqual(raised.exception.code, "copy")
        self.assertIn("Input/output error", str(raised.exception))
        self.nothing_left()

    def test_the_boot_files_fail(self) -> None:
        for name in ("mkinitramfs", "update-grub"):
            with self.subTest(name=name), mock.patch.dict(os.environ, {"FAILS": name}):
                with self.assertRaises(wayback.WayBackFailed) as raised:
                    self.make()
                self.assertEqual(raised.exception.code, "boot")
                self.assertIsNone(wayback.exists(self.root))
                self.assertFalse((self.root / wayback.BOOT).exists())

    def test_an_initrd_that_never_starts_it(self) -> None:
        """mkinitramfs leaves a script out that it does not like, and ends well."""
        with mock.patch.dict(os.environ, {"FORGETS": "yes"}), self.assertRaises(wayback.WayBackFailed) as raised:
            self.make()
        self.assertEqual(raised.exception.code, "boot")
        self.assertFalse((self.root / wayback.BOOT).exists())

    def test_its_settings_do_not_stay(self) -> None:
        """Neither in the computer nor in the copy, also when the power went while they were there."""
        self.write("etc/initramfs-tools.caramos-before/scripts/half")
        self.make()
        for root in (self.root, self.folder / "root"):
            self.assertEqual(sorted(path.name for path in (root / "etc").glob("initramfs-tools*")), ["initramfs-tools"])

    def test_a_copy_that_is_not_the_same(self) -> None:
        """A disk that keeps something else than what it was given: the sums tell."""
        real = subprocess.run(["which", "rsync"], capture_output=True, text=True, check=True).stdout.strip()
        self.program("rsync", f'#!/bin/bash\n{real} "$@"; s=$?\nfor last; do :; done\n'
                              'f="$last/usr/bin/program"; [ ! -f "$f" ] || { touch -r "$f" "$0.t"; printf bad > "$f"; touch -r "$0.t" "$f"; }\nexit $s\n')
        time.sleep(0.2)  # what was written just now could be the work of a program
        with self.assertRaises(wayback.WayBackFailed) as raised:
            self.make()
        self.assertEqual(raised.exception.code, "check")
        self.assertIn("usr/bin/program", str(raised.exception))
        self.nothing_left()

    def test_programs_that_write_meanwhile(self) -> None:
        stop = threading.Event()

        def write() -> None:
            number = 0
            while not stop.is_set():
                number += 1
                self.write("var/lib/colord/mapping.db", str(number))
                self.write(f"etc/new-{number % 7}", str(number))
                (self.root / f"etc/new-{(number + 3) % 7}").unlink(missing_ok=True)

        thread = threading.Thread(target=write)
        thread.start()
        try:
            self.make()
        finally:
            stop.set()
            thread.join()
        self.assertIsNotNone(wayback.exists(self.root))

    def test_no_package_changes_meanwhile(self) -> None:
        with mock.patch.object(wayback, "LOCK_SECONDS", 0.3):
            holder = subprocess.Popen(["python3", "-c", "import fcntl,sys,time; f=open(sys.argv[1],'r+'); fcntl.lockf(f,fcntl.LOCK_EX); "
                                       "print(1,flush=True); time.sleep(60)", str(self.root / "var/lib/dpkg/lock-frontend")],
                                      stdout=subprocess.PIPE)
            try:
                holder.stdout.readline()
                with self.assertRaises(wayback.WayBackFailed) as raised:
                    self.make()
                self.assertEqual(raised.exception.code, "busy")
            finally:
                holder.kill()
                holder.communicate()

    def test_the_person_stops_it(self) -> None:
        """No entry in the menu for a copy that is not there. What was copied stays for the next time."""
        def stop(done: int, whole: int) -> None:
            if done:
                raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            wayback.make(wayback.choose(self.root), stop)
        self.assertIsNone(wayback.exists(self.root))
        self.assertFalse((self.root / wayback.BOOT).exists())
        self.assertTrue(Path(f"{self.folder}.new").exists())


class TimeshiftTests(WayBackCase):
    NAME = "2026-12-24_10-00-00"

    def setUp(self) -> None:
        super().setUp()
        self.write("usr/bin/timeshift")
        self.settings()
        self.program("timeshift", f"#!/bin/sh\necho \"timeshift $*\" >> '{self.tmp}/calls'\n[ -z \"$NO_SNAPSHOT\" ] || exit 1\n"
                                  f"echo \"Tagged snapshot '{self.NAME}': ondemand\"\n")

    def settings(self, **more: str) -> None:
        self.write("etc/timeshift/timeshift.json", json.dumps({"backup_device_uuid": "id-sda2", **more}))

    def test_made(self) -> None:
        for mode, source in (("false", {"uuid": "id-sda2", "options": "", "path": f"timeshift/snapshots/{self.NAME}/localhost"}),
                             ("true", {"uuid": "id-sda2", "options": "subvolid=5", "path": f"timeshift-btrfs/snapshots/{self.NAME}/@"})):
            with self.subTest(btrfs=mode):
                self.settings(btrfs_mode=mode)
                self.make()
                self.assertEqual(wayback.exists(self.root).kind, "timeshift")
                self.assertEqual(self.mark["source"], source)
                self.assertEqual(self.mark["capabilities"], {})
                self.assertFalse((self.folder / "root").exists())
                self.assertIn(f"SOURCE='{'|'.join(source.values())}'", (self.folder.parent / wayback.STARTER).read_text())
        self.assertIn("CaramOS 2", (self.tmp / "calls").read_text())
        self.assertEqual((self.tmp / "calls").read_text().count("--delete"), 1, "the snapshot of the first one goes when a new one comes")
        self.assertNotIn("Trước khi chuyển sang", (self.tmp / "calls").read_text())

    def test_it_fails_and_our_copy_fits(self) -> None:
        with mock.patch.dict(os.environ, {"NO_SNAPSHOT": "1"}):
            self.make()
        self.assertEqual(wayback.exists(self.root).kind, "copy")
        self.assertTrue((self.folder / "root/usr/bin/program").exists())

    def test_no_snapshot_stays_after_a_failure(self) -> None:
        """Nothing knows its name then, and each new try would leave gigabytes more."""
        with mock.patch.dict(os.environ, {"FAILS": "update-grub"}), self.assertRaises(wayback.WayBackFailed):
            self.make()
        self.assertIn(f"timeshift --delete --snapshot {self.NAME} --scripted", (self.tmp / "calls").read_text())

    def test_forgotten(self) -> None:
        """Nobody else would ever take this snapshot away."""
        self.make()
        self.assertTrue(cuts.killed("way-forget:2", wayback.forget, self.root))
        wayback.tidy(self.root)
        self.assertIn(f"timeshift --delete --snapshot {self.NAME} --scripted", (self.tmp / "calls").read_text())


class AfterTests(WayBackCase):
    def setUp(self) -> None:
        super().setUp()
        self.make()

    def test_none(self) -> None:
        for text in ("", "[]", '{"kind": "copy"}'):
            (self.folder / wayback.MARK).write_text(text)
            self.assertIsNone(wayback.exists(self.root))
        (self.folder / wayback.MARK).unlink()
        self.assertIsNone(wayback.exists(self.root))

    def test_a_menu_that_is_gone_is_written(self) -> None:
        self.make()
        (self.root / "boot/grub/grub.cfg").unlink()
        wayback.restore_at_next_start(self.root)
        self.assertIn("42_caramos_before", self.read("boot/grub/grub.cfg"))
        self.assertTrue(wayback.exists(self.root).armed)

    def test_at_the_next_start(self) -> None:
        flag = self.root / wayback.BOOT / "go"
        self.assertTrue(cuts.killed("way-arm", wayback.restore_at_next_start, self.root))
        self.assertFalse(flag.exists())
        # Somebody has written the menu without us.
        self.write("boot/grub/grub.cfg", "timeout=0\n")
        wayback.restore_at_next_start(self.root)
        self.assertTrue(flag.exists())
        self.assertIn("42_caramos_before", self.read("boot/grub/grub.cfg"))

    def test_not_without_what_starts_it(self) -> None:
        (self.root / wayback.BOOT / "initrd.img").unlink()
        with self.assertRaises(wayback.WayBackFailed):
            wayback.restore_at_next_start(self.root)
        self.assertFalse((self.root / wayback.BOOT / "go").exists())

    def test_forget(self) -> None:
        before = self.tree("var/lib/caramos-upgrade", "boot", "etc/grub.d")
        for point in ("way-forget", "way-forget:2", "way-forget:2"):
            self.assertTrue(cuts.killed(point, wayback.forget, self.root), point)
            # Whole, or none.
            self.assertEqual(wayback.exists(self.root) is None, point != "way-forget", point)
        wayback.forget(self.root)
        self.assertEqual(list(self.folder.parent.glob("*")), [])
        self.assertFalse((self.root / wayback.BOOT).exists())
        self.assertNotIn("caramos_before", self.read("boot/grub/grub.cfg"))
        self.assertEqual(self.tree("var/lib/caramos-upgrade", "boot", "etc/grub.d"), before)
        wayback.forget(self.root)

    def test_tidy(self) -> None:
        now = self.mark["made"]
        wayback.tidy(self.root, now + 29 * DAY)
        self.assertIsNotNone(wayback.exists(self.root))
        # A clock that is wrong after the battery on the board is empty.
        wayback.tidy(self.root, 0)
        self.assertIsNotNone(wayback.exists(self.root))
        self.assertEqual(wayback.exists(self.root).days_left(now + 29 * DAY), 1)
        wayback.tidy(self.root, now + 30 * DAY)
        wayback.tidy(self.root, now + 31 * DAY)
        self.assertIsNone(wayback.exists(self.root))
        self.assertEqual(list(self.folder.parent.glob("*")), [])

    def test_a_clock_that_runs_ahead_for_a_day(self) -> None:
        """Until the network sets it. One look with such a clock must not take the only way back away, nor what was put aside."""
        now = self.mark["made"]
        aside = self.folder.parent / "after-2.0"
        aside.mkdir()
        for when in (now + DAY, now + 9000 * DAY, now + 2 * DAY, now + 3 * DAY):
            wayback.tidy(self.root, when)
            self.assertIsNotNone(wayback.exists(self.root))
            self.assertTrue(aside.exists())

    def test_tidy_leaves_one_that_was_asked_for(self) -> None:
        """The 30 days end between the click and the restart, or in the middle of the way back."""
        now = self.mark["made"]
        wayback.restore_at_next_start(self.root)
        for state in ("made", "restoring"):
            (self.folder / wayback.MARK).write_text(json.dumps({**self.mark, "state": state}))
            for days in (31, 32, 33):
                wayback.tidy(self.root, now + days * DAY)
            self.assertTrue(wayback.exists(self.root).armed)

    def test_tidy_after_the_way_back(self) -> None:
        """The computer is what the copy was, and the copy goes. What was put aside stays for as long as a copy would."""
        (self.folder / wayback.MARK).write_text(json.dumps({**self.mark, "state": "restored"}))
        self.assertIsNone(wayback.exists(self.root))
        aside = self.folder.parent / "after-2.0"
        aside.mkdir()
        wayback.tidy(self.root, time.time())
        self.assertEqual(sorted(self.folder.parent.glob("*")), [aside, self.folder.parent / "looked"])
        wayback.tidy(self.root, time.time() + 31 * DAY)
        wayback.tidy(self.root, time.time() + 32 * DAY)
        self.assertFalse(aside.exists())

    def test_the_downloads_go_after_the_way_back(self) -> None:
        """The copy leaves them out (system.py), so the computer that is back has some gigabytes of 2.0 that nobody needs."""
        (self.folder / wayback.MARK).write_text(json.dumps({**self.mark, "state": "restored"}))
        work = self.write("var/cache/caramos-upgrade/archives/caramos-desktop_2.0.0_all.deb").parents[1]
        wayback.tidy(self.root, time.time())
        self.assertFalse(work.exists())

    def test_tidy_takes_a_half_copy(self) -> None:
        wayback.forget(self.root)
        self.assertTrue(cuts.killed("way-checked", self.make))
        wayback.tidy(self.root, time.time() + DAY)
        self.assertTrue(Path(f"{self.folder}.new").exists(), "it can go on")
        wayback.tidy(self.root, time.time() + 4 * DAY)
        self.assertEqual(list(self.folder.parent.glob("*")), [])
        self.assertFalse((self.root / wayback.BOOT).exists())

    def test_the_program(self) -> None:
        def said(*words: str) -> tuple[int, str]:
            with mock.patch("builtins.print") as printed:
                code = wayback.main([*words], self.root)
            return code, printed.call_args.args[0] if printed.call_args else ""
        code, text = said("--state")
        self.assertEqual((code, json.loads(text)["kind"], json.loads(text)["days_left"]), (0, "copy", 30))
        self.assertGreater(json.loads(text)["bytes"], 0)
        self.assertEqual(said("--go-back")[0], 0)
        self.assertTrue(json.loads(said("--state")[1])["armed"])
        self.assertEqual(said("--forget")[0], 0)
        self.assertEqual(json.loads(said("--state")[1]), {"kind": "none"})
        self.assertEqual(said("--go-back")[0], 3)
        self.assertEqual(said("--tidy")[0], 0)

    def test_what_everybody_may_know(self) -> None:
        """The person's own Update Center asks, and the copy is closed to it."""
        def state() -> dict:
            with (mock.patch("builtins.print") as printed, mock.patch.object(wayback, "exists", return_value=None),
                  mock.patch.dict("os.environ", {"LANG": "vi_VN.UTF-8", "LANGUAGE": "", "LC_ALL": ""})):
                self.assertEqual(wayback.main(["--state"], self.root), 0)
            return json.loads(printed.call_args.args[0])

        self.assertEqual(state(), {"kind": "none"}, "a computer that is only getting ready")
        way = endings.way(wayback.exists(self.root))
        endings.keep(self.root, endings.result("upgraded", way=way))
        self.assertEqual((state()["kind"], state()["days_left"]), ("copy", 30))
        self.assertNotIn("0 ", state()["until"].split("30 ")[1])
        endings.keep(self.root, endings.result("upgraded", way={**way, "bytes": 9_000_000_000}))
        self.assertIn("9,0 GB", state()["until"])
        wayback.forget(self.root)
        self.assertEqual(state(), {"kind": "none"})

    def test_the_button(self) -> None:
        """It arms and restarts, as root, with one password. In the middle of the upgrade the journal says where it goes."""
        real, ran = subprocess.run, []

        def run(command: list[str], **how: object) -> object:
            if command[0] != "systemctl":
                return real(command, **how)
            ran.append(command[1:])
            return mock.Mock(returncode=0, stdout="")

        flag = self.root / wayback.BOOT / "go"
        made = journal.Journal(journal.ARM, "cinnamon", ["x"], [], {})
        with mock.patch.object(wayback.subprocess, "run", run):
            journal.write(self.root, made)
            self.assertEqual((wayback.main(["--restart"], self.root), flag.exists(), ran), (5, False, []), "it has not begun")
            made.stage = journal.OFFLINE
            journal.write(self.root, made)
            self.assertEqual((wayback.main(["--restart"], self.root), flag.exists(), ran), (0, True, [["--no-block", "reboot"]]))
            self.assertEqual(journal.read(self.root).stage, journal.BACK)
            journal.remove(self.root)
            wayback.stay(self.root)
            self.assertFalse(flag.exists())
            self.assertEqual((wayback.main(["--restart"], self.root), flag.exists(), journal.read(self.root)), (0, True, None))
            wayback.forget(self.root)
            self.assertEqual((wayback.main(["--restart"], self.root), len(ran)), (3, 2))


if __name__ == "__main__":
    unittest.main()


class DownloadTests(WayBackCase):
    """What was downloaded and never used, such as after "Để sau", goes after 30 days. Never what an upgrade needs."""

    def download(self, when: float) -> Path:
        work = self.root / "var/cache/caramos-upgrade"
        for name in ("archives/caramos-desktop_2.0.0_all.deb", "report.json", "archives", ""):
            if name and "." in name:
                self.write(f"var/cache/caramos-upgrade/{name}")
            os.utime(work / name, (when, when))
        return work

    def test_an_unused_download(self) -> None:
        now = time.time()
        work = self.download(now)
        # A clock that runs ahead for one look does not count, as for the way back.
        for days in (0, 29, 9000, 29.5, 31):
            wayback.tidy(self.root, now + days * DAY)
            self.assertTrue(work.exists(), days)
        wayback.tidy(self.root, now + 32 * DAY)
        self.assertFalse(work.exists())
        self.assertEqual(list((self.root / "var/lib/caramos-upgrade").iterdir()), [])
        wayback.tidy(self.root, now + 33 * DAY)

    def test_a_download_that_is_used(self) -> None:
        now = time.time()
        work = self.download(now)
        wayback.tidy(self.root, now)
        os.utime(work / "report.json", (now + 20 * DAY, now + 20 * DAY))
        for days in (31, 32, 33):
            wayback.tidy(self.root, now + days * DAY)
        self.assertTrue(work.exists(), "rehearsed again on day 20")

    def test_never_while_an_upgrade_is_armed_or_under_way(self) -> None:
        now = time.time()
        for name in back.UPGRADE:
            with self.subTest(name=name):
                work = self.download(now)
                upgrade = self.write(name)
                for days in (0, 31, 32, 100):
                    wayback.tidy(self.root, now + days * DAY)
                self.assertTrue(work.exists())
                upgrade.unlink()
                wayback.tidy(self.root, now + 101 * DAY)
                self.assertFalse(work.exists())
                (self.root / wayback.LOOKED).unlink(missing_ok=True)
