"""back.py: a computer that was upgraded gets the system back that it had, and keeps what is the people's."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from wayback_computer import KERNEL, WayBackCase

from caramos_upgrade import back, endings, system, wayback


class BackCase(WayBackCase):
    # What is the people's, and the log, the copy, and what is written at every way back.
    NOT_COMPARED = ("home", "root", "srv", "usr/local", "var/log", "var/lib/caramos-upgrade", "data", "boot/caramos-before", str(back.LOOK_MARK),
                    # grub-install writes these anew, with the same content: LoaderTests.
                    "boot/grub/i386-pc")

    def make_and_upgrade(self) -> None:
        self.write("dev/sda")
        self.make()
        wayback.restore_at_next_start(self.root)
        self.before = self.tree(*self.NOT_COMPARED)
        self.upgrade()

    def upgrade(self) -> None:
        """What an upgrade and a month of use do to it."""
        self.write("usr/bin/program", "new")
        (self.root / "usr/bin/goes").unlink()
        self.write("usr/bin/arrives", "new")
        (self.root / "usr/bin/link").unlink()
        self.write("usr/bin/link", "a file now")
        self.write("usr/lib/new-folder/a", "new")
        self.write("var/lib/dpkg/status", "new")
        self.write("etc/fstab", "new")
        self.write("etc/cups/printers.conf", "a new printer")
        self.write("usr/lib/grub/i386-pc/normal.mod", "new")
        self.write("boot/grub/i386-pc/normal.mod", "new")
        self.write("boot/grub/i386-pc/more.mod", "new")
        self.write("boot/grub/grub.cfg", "new menu")
        self.write("boot/vmlinuz-7.3.0-1-generic", "new kernel")
        self.write("home/lan/new.odt", "after the upgrade")
        self.write("srv/new", "mine")
        self.write("usr/local/bin/new", "mine")
        self.write("data/new", "mine")
        self.write("var/log/syslog", "one two")

    def back(self, *more: str) -> subprocess.CompletedProcess:
        """In a process of its own, as at a start."""
        code = ("import sys; from pathlib import Path; from caramos_upgrade import back\n"
                "work = back.WayBack(Path(sys.argv[1]), sys_folder=Path(sys.argv[1]) / 'sys')\nwork.run()\nprint(*work.notes)")
        return subprocess.run([sys.executable, "-B", "-c", code, str(self.root), *more], capture_output=True, text=True, check=False)

    def is_back(self) -> None:
        told = self.root / endings.RESULT
        self.assertEqual((json.loads(told.read_text(encoding="utf-8"))["code"], told.stat().st_mode & 0o777), ("returned", 0o644))
        # Of the time after: the rest is what it was.
        told.unlink()
        if not any(told.parent.iterdir()) and "var/lib/caramos" not in self.before:
            told.parent.rmdir()
        after = self.tree(*self.NOT_COMPARED)
        self.assertEqual({name for name in {*after, *self.before} if after.get(name) != self.before.get(name)}, set())
        self.assertFalse((self.root / wayback.BOOT / "go").exists())
        self.assertIsNone(wayback.exists(self.root))


class RestoreTests(BackCase):
    def test_the_system_is_what_it_was(self) -> None:
        self.make_and_upgrade()
        done = self.back()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.is_back()
        for name, text in (("home/lan/new.odt", "after the upgrade"), ("home/lan/thesis.odt", "years"), ("srv/new", "mine"),
                           ("usr/local/bin/new", "mine"), ("data/new", "mine"), ("var/log/syslog", "one two")):
            self.assertEqual(self.read(name), text)
        kept = self.folder.parent / "after-2.0"
        self.assertEqual((kept / "etc/cups/printers.conf").read_text(), "a new printer")
        self.assertIn("printers", (kept / "DOC-TRUOC.txt").read_text())
        self.assertEqual(kept.stat().st_mode & 0o777, 0o700)

    def test_the_page_says_where_the_newer_settings_are(self) -> None:
        """Nobody looks into the folder of the way back by chance: the page of the next login names it, and until when it
        stays, also after a cut behind its rename."""
        self.make_and_upgrade()
        with mock.patch.dict(os.environ, {"CARAMOS_WAY_BACK_CUT": "restored"}):
            self.assertEqual(self.back().returncode, -9)
        done = self.back()
        self.assertEqual(done.returncode, 0, done.stderr)
        kept = self.folder.parent / "after-2.0"
        told = json.loads((self.root / endings.RESULT).read_text(encoding="utf-8"))
        self.assertEqual(told["notes"], [f"after-2.0 {int(kept.stat().st_mtime)}"])
        self.assertLess(abs(kept.stat().st_mtime - time.time()), 600)

    def test_a_cut_at_every_point(self) -> None:
        """The next start goes on, also when several are cut one after the other. Until the end the flag leads back here."""
        self.make_and_upgrade()
        for point in ("aside", "files", "files-done", "accounts", "loader", "loader-disk", "done"):
            with self.subTest(point=point), mock.patch.dict(os.environ, {"CARAMOS_WAY_BACK_CUT": point}):
                self.assertEqual(self.back().returncode, -9)
                self.assertTrue((self.root / wayback.BOOT / "go").exists())
        done = self.back()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.is_back()
        # What was put aside is of the time before the first of them.
        self.assertEqual((self.folder.parent / "after-2.0/etc/cups/printers.conf").read_text(), "a new printer")

    def test_a_cut_in_the_middle_of_the_files(self) -> None:
        self.make_and_upgrade()
        real = shutil.which("rsync")
        self.program("rsync", f'#!/bin/bash\ncase "$*" in *delete-before*) printf half > "{self.root}/usr/bin/program"; kill -9 $PPID; exit 1;; esac\n'
                              f'exec {real} "$@"\n')
        self.assertEqual(self.back().returncode, -9)
        (self.tmp / "bin/rsync").unlink()
        self.assertEqual(self.back().returncode, 0)
        self.is_back()

    def test_the_same_size_and_time_say_nothing(self) -> None:
        """Two releases have files that differ only in what is in them. And a power cut leaves files with their size and their
        time, but nothing in them: 2308 on the first real computer."""
        self.make_and_upgrade()
        for name, text in (("usr/bin/program", "new"), ("usr/bin/goes", "\0\0\0"), ("boot/vmlinuz-" + KERNEL, "\0" * 6)):
            path, old = self.root / name, (self.folder / "root" / name).stat()
            self.write(name, text)
            os.utime(path, ns=(old.st_mtime_ns, old.st_mtime_ns))
            self.assertEqual(path.stat().st_size, old.st_size)
        self.assertEqual(self.back().returncode, 0)
        self.is_back()

    def test_a_cut_before_the_last_word(self) -> None:
        """The mark says that it is done, and the flag is still there."""
        self.make_and_upgrade()
        self.assertEqual(self.back().returncode, 0)
        (self.root / wayback.BOOT / "go").touch()
        self.write("etc/new-since", "x")
        self.assertEqual(self.back().returncode, 0)
        self.assertFalse((self.root / wayback.BOOT / "go").exists())
        self.assertTrue((self.root / "etc/new-since").exists(), "it is not done twice")

    def test_a_copy_that_is_not_whole(self) -> None:
        """Nothing is touched then."""
        self.make_and_upgrade()
        before = self.tree()
        for breaks in (lambda: (self.folder / "root/etc/fstab").unlink(), lambda: (self.folder / "way.json").write_text("{")):
            breaks()
            with self.assertRaises(back.Failed) as raised:
                back.WayBack(self.root).run()
            self.assertTrue(raised.exception.untouched)
        after = self.tree()
        self.assertEqual({name for name in {*before, *after} if before.get(name) != after.get(name)},
                         {f"{wayback.FOLDER}/way.json", f"{wayback.FOLDER}/root/etc/fstab"})

    def test_it_says_when_rsync_fails(self) -> None:
        self.make_and_upgrade()
        self.program("rsync", '#!/bin/bash\n[[ "$*" != *delete-before* ]] || { echo "rsync: No space left on device (28)" >&2; exit 11; }\n'
                              f'exec {shutil.which("rsync")} "$@"\n')
        with self.assertRaises(back.Failed) as raised:
            back.WayBack(self.root).run()
        self.assertFalse(raised.exception.untouched)
        self.assertIn("No space left", str(raised.exception))
        self.assertTrue((self.root / wayback.BOOT / "go").exists())

    def test_the_upgrade_does_not_begin_again(self) -> None:
        """The copy can be of a moment when the journal of the upgrade was there already."""
        self.write("var/lib/caramos/upgrading", "{}")
        self.make()
        (self.root / "system-update").symlink_to("var/cache/caramos-upgrade")
        self.assertEqual(self.back().returncode, 0)
        self.assertFalse(os.path.lexists(self.root / "system-update"))
        self.assertFalse((self.root / "var/lib/caramos/upgrading").exists())

    def test_programs_in_opt(self) -> None:
        self.write("var/lib/dpkg/info/chrome.list", "/opt/google\n/opt/google/chrome\n")
        self.write("opt/google/chrome", "old")
        self.write("opt/game/mine", "old")
        self.make()
        self.write("opt/google/chrome", "new")
        self.write("opt/teams/program", "new")
        self.write("var/lib/dpkg/info/teams.list", "/opt/teams\n/opt/teams/program\n")
        self.write("opt/game/mine", "saved again")
        self.write("opt/other/mine", "by hand")
        self.assertEqual(self.back().returncode, 0)
        self.assertEqual(self.read("opt/google/chrome"), "old")
        self.assertFalse((self.root / "opt/teams").exists())
        self.assertEqual((self.read("opt/game/mine"), self.read("opt/other/mine")), ("saved again", "by hand"))

    def test_programs_of_packages_in_usr_local(self) -> None:
        """Mint has some there (/usr/local/bin/apt). What lies beside them is the person's."""
        self.write("var/lib/dpkg/info/mint.list", "/usr/local\n/usr/local/bin\n/usr/local/bin/apt\n/usr/local/lib/a/b\n")
        self.write("usr/local/bin/apt", "old")
        self.write("usr/local/lib/a/b", "old")
        self.make()
        self.write("usr/local/bin/apt", "new")
        self.write("usr/local/lib/a/b", "new")
        self.write("usr/local/lib/python3.14/site/mine", "by hand")
        self.write("usr/local/bin/arrives", "new")
        self.write("var/lib/dpkg/info/python.list", "/usr/local/bin/arrives\n/usr/local/lib/python3.14\n/usr/local/lib/python3.14/site\n")
        self.write("usr/local/bin/mine", "changed")
        self.assertEqual(self.back().returncode, 0)
        self.assertEqual((self.read("usr/local/bin/apt"), self.read("usr/local/lib/a/b")), ("old", "old"))
        self.assertEqual((self.read("usr/local/bin/mine"), self.read("usr/local/lib/python3.14/site/mine")), ("changed", "by hand"))
        self.assertFalse((self.root / "usr/local/bin/arrives").exists())

    def test_a_database(self) -> None:
        """The old server needs its old files. Those of now are put aside."""
        self.write("var/lib/mysql/ibdata1", "old")
        self.make()
        self.write("var/lib/mysql/ibdata1", "a month more")
        self.assertEqual(self.back().returncode, 0)
        self.assertEqual(self.read("var/lib/mysql/ibdata1"), "old")
        self.assertEqual((self.folder.parent / "after-2.0/var/lib/mysql/ibdata1").read_text(), "a month more")

    def test_a_database_and_a_cut_right_after_it_was_put_aside(self) -> None:
        """The next start begins once more, and must not take what the first one has put aside for something old."""
        self.write("var/lib/mysql/ibdata1", "old")
        self.make()
        self.write("var/lib/mysql/ibdata1", "a month more")
        for point in ("aside", "aside-mark", "moved", "files"):
            with self.subTest(point=point), mock.patch.dict(os.environ, {"CARAMOS_WAY_BACK_CUT": point}):
                self.assertEqual(self.back().returncode, -9)
        self.assertEqual(self.back().returncode, 0)
        self.assertEqual(self.read("var/lib/mysql/ibdata1"), "old")
        self.assertEqual((self.folder.parent / "after-2.0/var/lib/mysql/ibdata1").read_text(), "a month more")

    def test_a_database_without_room_for_both(self) -> None:
        """Nobody has said that a month of data may go. The computer stays as it is, and the person hears why."""
        self.write("var/lib/mysql/ibdata1", "old")
        self.make()
        self.write("var/lib/mysql/ibdata1", "a month more")
        before = self.tree("var/lib/caramos-upgrade", "boot/caramos-before")
        with mock.patch.object(back, "_free", return_value=1), self.assertRaises(back.Failed) as raised:
            back.WayBack(self.root).run()
        self.assertTrue(raised.exception.untouched and raised.exception.room)
        self.assertEqual(self.tree("var/lib/caramos-upgrade", "boot/caramos-before"), before)

    def test_a_database_on_a_drive_of_its_own(self) -> None:
        """Nothing can be moved from one drive to another at once, so it is copied before the old one comes."""
        self.write("var/lib/mysql/ibdata1", "old")
        self.make()
        self.write("var/lib/mysql/ibdata1", "a month more")
        with mock.patch.object(back.WayBack, "_can_move", return_value=False):
            back.WayBack(self.root).run()
        self.assertEqual(self.read("var/lib/mysql/ibdata1"), "old")
        self.assertEqual((self.folder.parent / "after-2.0/var/lib/mysql/ibdata1").read_text(), "a month more")

    def test_a_service_that_came_after_the_upgrade(self) -> None:
        """Its data goes with it, but not for ever."""
        self.make()
        self.write("var/lib/gitea/data/gitea.db", "a month of work")
        self.write("var/lib/docker/volumes/x", "stays")
        self.write("var/lib/libvirt/images/windows.qcow2", "stays")
        self.assertEqual(self.back().returncode, 0)
        self.assertFalse((self.root / "var/lib/gitea").exists())
        self.assertEqual((self.folder.parent / "after-2.0/var/lib/gitea/data/gitea.db").read_text(), "a month of work")
        self.assertEqual((self.read("var/lib/docker/volumes/x"), self.read("var/lib/libvirt/images/windows.qcow2")), ("stays", "stays"))

    def test_a_service_that_was_there_before_the_upgrade(self) -> None:
        """Its old data comes back, and what it has written since is put aside, whatever program it is."""
        self.write("var/lib/gitea/gitea.db", "old")
        self.make()
        self.write("var/lib/gitea/gitea.db", "a month of work")
        self.write("var/lib/dpkg/status", "new")
        self.assertEqual(self.back().returncode, 0)
        kept = self.folder.parent / "after-2.0/var/lib"
        self.assertEqual((self.read("var/lib/gitea/gitea.db"), self.read("var/lib/dpkg/status")), ("old", "old"))
        self.assertEqual((kept / "gitea/gitea.db").read_text(), "a month of work")
        self.assertFalse((kept / "dpkg").exists(), "nobody has work in there")

    def test_a_database_with_a_drive_inside_it(self) -> None:
        """Whoever renames the folder takes the drive that is mounted in it along, and its old files go to another place."""
        self.write("var/lib/mysql/big/ibdata1", "old")
        self.make()
        mark = self.mark
        mark["drives"].append({"mount": "/var/lib/mysql/big", "uuid": "x", "kind": "ext4", "options": "", "folder": "drives/big", "rules": []})
        (self.folder / "drives/big").mkdir(parents=True)
        (self.folder / "drives/big/ibdata1").write_text("old")
        (self.folder / "way.json").write_text(json.dumps(mark))
        self.write("var/lib/mysql/big/ibdata1", "a month more")
        with mock.patch.dict(os.environ, {"CARAMOS_WAY_BACK_CUT": "moved"}):
            self.assertEqual(self.back().returncode, -9)
        self.assertTrue((self.root / "var/lib/mysql/big").is_dir(), "the drive is mounted there")
        self.assertEqual(self.back().returncode, 0)
        self.assertEqual(self.read("var/lib/mysql/big/ibdata1"), "old")
        self.assertEqual((self.folder.parent / "after-2.0/var/lib/mysql/big/ibdata1").read_text(), "a month more")

    def test_a_service_that_timeshift_has_copied_in_part(self) -> None:
        """The part that it left out stays where it is, and nothing of the rest is lost."""
        self.write("var/lib/gitea/gitea.db", "old")
        self.make()
        mark = self.mark
        mark["source"] = {"uuid": "x", "options": "", "path": "timeshift/snapshots/x/localhost"}
        del mark["drives"][0]["entries"]
        (self.folder / "way.json").write_text(json.dumps(mark))
        source = self.tmp / "localhost"
        (self.folder / "root").rename(source)
        self.write("var/lib/gitea/gitea.db", "a month of work")
        self.write("var/lib/gitea/big/film", "left out")
        (self.folder / "exclude.list").write_text("/var/lib/gitea/big/***\n")
        back.WayBack(self.root, source, sys_folder=self.root / "sys").run()
        self.assertEqual((self.read("var/lib/gitea/gitea.db"), self.read("var/lib/gitea/big/film")), ("old", "left out"))
        self.assertEqual((self.folder.parent / "after-2.0/var/lib/gitea/gitea.db").read_text(), "a month of work")

    def test_nothing_was_changed_when_etc_cannot_be_put_aside(self) -> None:
        """A full disk. Before the first file is replaced it is no half way back, and CaramOS 2 has to start again."""
        self.make_and_upgrade()
        before = self.tree("var/lib/caramos-upgrade", "boot/caramos-before")
        self.write("var/lib/dpkg/info/teams.list", "/opt/teams\n")
        self.write("opt/teams/program", "new")
        real = shutil.which("rsync")
        self.program("rsync", f'#!/bin/bash\ncase "$*" in *after.new*) echo "rsync: write failed: No space left on device (28)" >&2; exit 11;; esac\n'
                              f'exec {real} "$@"\n')
        with self.assertRaises(back.Failed) as raised:
            back.WayBack(self.root).run()
        self.assertTrue(raised.exception.untouched and raised.exception.room)
        self.assertEqual(self.read("opt/teams/program"), "new")
        self.assertEqual({name for name in before if before[name] != self.tree().get(name)}, set())
        self.assertFalse((self.folder / "after.new").exists())
        self.assertEqual(self.mark["state"], "made")

    def test_folders_of_people_that_came_after_the_upgrade(self) -> None:
        """/var is where the room is: a new account has its home there, somebody has made a folder, and /home is shown from it."""
        self.write("var/lib/dpkg/info/base-files.list", "/var\n/var/lib\n/var/lib/dpkg\n/var/cache\n/var/log\n/usr\n/usr/bin\n/usr/lib\n")
        self.make()
        self.write("etc/passwd", self.read("etc/passwd") + "minh:x:1002:1002::/usr/lib/nha/minh:/bin/bash\n")
        self.write("etc/fstab", "UUID=1 / ext4 defaults 0 1\n/var/nha /home none bind 0 0\n")
        mine = {"usr/lib/nha/minh/letter": "dear", "var/nha/lan/new.odt": "thesis", "var/samba/share/plan": "ours"}
        for name, text in mine.items():
            self.write(name, text)
        with mock.patch.dict(os.environ, {"CARAMOS_WAY_BACK_CUT": "files-done"}):
            self.assertEqual(self.back().returncode, -9)
        done = self.back()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual({name: self.read(name) for name in mine if (self.root / name).exists()}, mine)

    def test_the_flag_says_that_it_has_begun(self) -> None:
        """way-back.sh reads it when a drive is not there at the next start."""
        self.make_and_upgrade()
        flag = self.root / wayback.BOOT / "go"
        for point, words in (("aside", ""), ("files", "restoring\n")):
            with mock.patch.dict(os.environ, {"CARAMOS_WAY_BACK_CUT": point}):
                self.back()
            self.assertEqual(flag.read_text(), words)

    def test_timeshifts_own_exceptions(self) -> None:
        """What Timeshift has not copied stays as it is, or it would be gone from both."""
        self.make_and_upgrade()
        mark = self.mark
        mark["source"] = {"uuid": "x", "options": "", "path": "timeshift/snapshots/x/localhost"}
        del mark["drives"][0]["entries"]
        (self.folder / "way.json").write_text(json.dumps(mark))
        source = self.tmp / "localhost"
        (self.folder / "root").rename(source)
        shutil.rmtree(source / "var/lib/mine", ignore_errors=True)
        self.write("var/lib/mine/big", "not copied")
        self.write("var/lib/mysql/ibdata1", "not copied")
        (self.folder / "exclude.list").write_text("/var/lib/mine/***\n/var/lib/mysql/***\n")
        back.WayBack(self.root, source, sys_folder=self.root / "sys").run()
        self.assertEqual(self.read("usr/bin/program"), "old")
        self.assertEqual((self.read("var/lib/mine/big"), self.read("var/lib/mysql/ibdata1")), ("not copied", "not copied"))

    def test_a_menu_that_is_older_than_the_way_back(self) -> None:
        """Timeshift's snapshot is made before our entry is written. With that menu a cut would start a system that is half of each
        release, and nothing would lead back here: seen on a machine with btrfs, which stood still at the logo."""
        self.make_and_upgrade()
        mark = self.mark
        mark["source"] = {"uuid": "x", "options": "", "path": "timeshift/snapshots/x/localhost"}
        mark["drives"][0].pop("entries", None)
        (self.folder / "way.json").write_text(json.dumps(mark))
        source = self.tmp / "localhost"
        (self.folder / "root").rename(source)
        (source / "boot/grub/grub.cfg").write_text("menu of before")
        self.write("boot/grub/grub.cfg", "new menu caramos-before")
        code = ("import sys; from pathlib import Path; from caramos_upgrade import back\n"
                "back.WayBack(Path(sys.argv[1]), Path(sys.argv[2]), sys_folder=Path(sys.argv[1]) / 'sys').run()")
        for point in ("files", "files-done", "accounts", "loader", "done", "restored", "menu", ""):
            with self.subTest(point=point), mock.patch.dict(os.environ, {"CARAMOS_WAY_BACK_CUT": point}):
                done = subprocess.run([sys.executable, "-B", "-c", code, str(self.root), str(source)], capture_output=True, text=True, check=False)
                self.assertEqual(done.returncode, -9 if point else 0, done.stderr)
                self.assertEqual(self.read("boot/grub/grub.cfg"), "menu of before" if point in ("menu", "") else "new menu caramos-before")
        self.assertFalse((self.root / wayback.BOOT / "go").exists())

    def test_rights_that_timeshift_does_not_copy(self) -> None:
        """ping may open its socket by a capability of its file, and Timeshift copies none: seen on a machine that came back."""
        right = self.enterContext(mock.patch.object(back, "CAPABILITY", "user.caramos-right"))
        for name in ("usr/bin/program", "usr/bin/goes"):
            os.setxattr(self.root / name, right, b"\x01net_raw")
        self.assertEqual(system.capabilities(self.root), {name: "016e65745f726177" for name in ("usr/bin/goes", "usr/bin/program")})
        self.make_and_upgrade()
        mark = self.mark
        mark["source"] = {"uuid": "x", "options": "", "path": "timeshift/snapshots/x/localhost"}
        mark["capabilities"] = {**system.capabilities(self.folder / "root"), "usr/bin/no-more": "01"}
        del mark["drives"][0]["entries"]
        (self.folder / "way.json").write_text(json.dumps(mark))
        source = self.tmp / "localhost"
        (self.folder / "root").rename(source)
        for name in ("usr/bin/program", "usr/bin/goes"):
            os.removexattr(source / name, right)
        back.WayBack(self.root, source, sys_folder=self.root / "sys").run()
        self.assertEqual(os.getxattr(self.root / "usr/bin/program", right), b"\x01net_raw")
        self.assertEqual(os.getxattr(self.root / "usr/bin/goes", right), b"\x01net_raw")


class PeopleTests(BackCase):
    def fields(self, name: str) -> dict[str, str]:
        return {line.split(":")[0]: line for line in self.read(f"etc/{name}").splitlines()}

    def test_accounts_of_now(self) -> None:
        """Lan has a new password and is no administrator any more, Minh is new, and Binh has been deleted."""
        for name, line in (("passwd", "binh:x:1001:1001::/home/binh:/bin/bash"), ("shadow", "binh:b:1::::::"), ("group", "binh:x:1001:"),
                           ("gshadow", "binh:!::")):
            self.write(f"etc/{name}", self.read(f"etc/{name}") + line + "\n")
        self.make()
        self.write("etc/passwd", "root:x:0:0:root:/root:/bin/bash\ncups:x:119:119::/:/usr/sbin/nologin\nnew-daemon:x:120:120::/:/bin/false\n"
                                 "lan:x:1000:1000:Lan Nguyễn:/home/lan:/bin/bash\nminh:x:1002:1002::/home/minh:/usr/bin/fish\n")
        self.write("etc/shadow", "root:new-root:1::::::\ncups:!:1::::::\nnew-daemon:!:1::::::\nlan:new-password:2:0:99999:7:::\nminh:m:2::::::\n")
        self.write("etc/group", "root:x:0:\nsudo:x:27:minh\ncups:x:119:new-daemon,lan\nnew-daemon:x:120:\nlan:x:1000:\nminh:x:1002:\n")
        self.write("etc/gshadow", "root:*::\nsudo:*::minh\ncups:!::lan\nnew-daemon:!::\nlan:!::\nminh:!::\n")
        self.write("etc/subuid", "lan:100000:65536\nminh:165536:65536\n")
        (self.root / "etc/shadow").chmod(0o600)
        self.assertEqual(self.back().returncode, 0)
        self.assertEqual(self.fields("passwd"), {
            "root": "root:x:0:0:root:/root:/bin/bash", "cups": "cups:x:110:110::/:/usr/sbin/nologin",
            "lan": "lan:x:1000:1000:Lan Nguyễn:/home/lan:/bin/bash",
            # The shell came with the new release, and nobody could log in without one.
            "minh": "minh:x:1002:1002::/home/minh:/bin/bash"})
        self.assertEqual(self.fields("shadow"), {"root": "root:new-root:1::::::", "cups": "cups:!:1::::::",
                                                 "lan": "lan:new-password:2:0:99999:7:::", "minh": "minh:m:2::::::"})
        self.assertEqual(self.fields("group"), {"root": "root:x:0:", "sudo": "sudo:x:27:minh", "cups": "cups:x:110:lan",
                                                "lan": "lan:x:1000:", "minh": "minh:x:1002:"})
        self.assertEqual(self.fields("gshadow")["sudo"], "sudo:*::minh")
        self.assertEqual(self.fields("subuid")["minh"], "minh:165536:65536")

    def test_drives_of_now(self) -> None:
        """Somebody has moved /home to a new drive after the upgrade and taken an old one out. With the table of before, the homes
        would seem empty, and a start waits for a drive that is gone and ends in the emergency mode."""
        self.write("etc/fstab", "UUID=id-sda2 / ext4 defaults 0 1\nUUID=gone /data ext4 defaults 0 2\n")
        self.write("etc/crypttab", "old UUID=gone none luks\n")
        self.make()
        now = "UUID=id-sda2 / ext4 defaults 0 1\nUUID=new /home ext4 defaults 0 2\nUUID=usb /usb ext4\n"
        self.write("etc/fstab", now)
        (self.root / "etc/crypttab").unlink()
        self.assertEqual(self.back().returncode, 0)
        self.assertEqual(self.read("etc/fstab"), """\
UUID=id-sda2 / ext4 defaults 0 1
UUID=new /home ext4 defaults,nofail,x-systemd.before=local-fs.target 0 2
UUID=usb /usb ext4 defaults,nofail,x-systemd.before=local-fs.target
""")
        self.assertFalse((self.root / "etc/crypttab").exists())

    def test_the_same_drives_as_before(self) -> None:
        """The table keeps its remarks and its order."""
        text = "# <file system>\nUUID=x /home ext4 defaults 0 2\nUUID=id-sda2 / ext4 defaults 0 1\n"
        self.write("etc/fstab", text)
        self.make()
        self.assertEqual(self.back().returncode, 0)
        self.assertEqual(self.read("etc/fstab"), text)

    def test_a_new_encrypted_drive(self) -> None:
        self.write("etc/fstab", "UUID=id-sda2 / ext4 defaults 0 1\n")
        self.make()
        self.write("etc/crypttab", "new UUID=x none luks\n").chmod(0o600)
        self.assertEqual(self.back().returncode, 0)
        self.assertEqual(self.read("etc/crypttab"), "new UUID=x none luks,nofail\n")
        self.assertEqual((self.root / "etc/crypttab").stat().st_mode & 0o777, 0o600)

    def test_a_table_of_drives_that_is_broken(self) -> None:
        """That may be the reason why somebody goes back."""
        self.write("etc/fstab", "UUID=id-sda2 / ext4 defaults 0 1\n")
        self.make()
        for broken in ("", "bad\n", "#UUID=id-sda2 / ext4 defaults 0 1\n"):
            self.write("etc/fstab", broken)
            (self.folder / "way.json").write_text(json.dumps({**self.mark, "state": "made"}))
            self.assertEqual(self.back().returncode, 0)
            self.assertEqual(self.read("etc/fstab"), "UUID=id-sda2 / ext4 defaults 0 1\n")

    def test_networks_of_now(self) -> None:
        folder = "etc/NetworkManager/system-connections"
        for name in ("home.nmconnection", "gone.nmconnection"):
            self.write(f"{folder}/{name}", "old")
        self.write("etc/netplan/01-network-manager-all.yaml", "old")
        self.make()
        (self.root / folder / "gone.nmconnection").unlink()
        self.write(f"{folder}/home.nmconnection", "a new password").chmod(0o600)
        self.write(f"{folder}/school.nmconnection", "new").chmod(0o600)
        self.write("etc/netplan/90-NM-1.yaml", "new")
        self.write("etc/netplan/01-network-manager-all.yaml", "new")
        self.assertEqual(self.back().returncode, 0)
        there = {path.name: path.read_text() for path in (self.root / folder).iterdir()}
        self.assertEqual(there, {"home.nmconnection": "a new password", "school.nmconnection": "new"})
        self.assertEqual((self.root / folder / "school.nmconnection").stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.read("etc/netplan/90-NM-1.yaml"), self.read("etc/netplan/01-network-manager-all.yaml")), ("new", "old"))


class LoaderTests(BackCase):
    def installed(self) -> list[str]:
        path = self.tmp / "installed"
        return path.read_text().split() if path.exists() else []

    def test_the_copies_of_a_look_are_made_anew(self) -> None:
        """Those in the homes are for the Cinnamon of 2.0, and the one of before cannot read them. The clock may be behind."""
        self.write("var/lib/caramos-ota/look-sources-changed", "")
        self.make_and_upgrade()
        made = self.write("home/lan/.local/share/caramos/look/refreshed", "")
        os.utime(made, (time.time() + 7 * 3600,) * 2)
        done = self.back()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertGreater((self.root / "var/lib/caramos-ota/look-sources-changed").stat().st_mtime, made.stat().st_mtime)
        hook = (Path(__file__).parents[2] / "caramos-ota/etc/X11/Xsession.d/97caramos-look-refresh").read_text(encoding="utf-8")
        self.assertIn(f"CARAMOS_LOOK_MARK=/{back.LOOK_MARK}\n", hook)
        self.assertIn(f'CARAMOS_LOOK_DONE="$HOME/{back.LOOK_MADE}"\n', hook)

    def test_bios(self) -> None:
        """The core of GRUB is on the disk itself, and only grub-install writes it together with its modules."""
        self.write("dev/sda")
        self.make_and_upgrade()
        done = self.back()
        self.assertEqual((done.returncode, done.stdout.strip()), (0, ""), done.stderr)
        self.assertEqual(self.installed(), ["/dev/sda"])
        self.assertEqual({path.name: path.read_text() for path in (self.root / "boot/grub/i386-pc").iterdir()}, {"normal.mod": "old"})

    def test_bios_where_grub_was_not_written(self) -> None:
        """There was no room for the new one either: the modules are those of then, and nothing is written."""
        self.write("dev/sda")
        self.make_and_upgrade()
        (self.root / "boot/grub/i386-pc/more.mod").unlink()
        self.write("boot/grub/i386-pc/normal.mod", "old")
        self.assertEqual(self.back().returncode, 0)
        self.assertEqual(self.installed(), [])

    def test_bios_without_room_or_disk(self) -> None:
        """Modules of one release with the core of another start nothing: both stay those of now."""
        for variables in ({"NO_ROOM": "1"}, {"DISKS": ""}, {"DISKS": "/dev/gone"}):
            with self.subTest(variables=variables), mock.patch.dict(os.environ, variables):
                self.write("dev/sda")
                self.make()
                self.write("boot/grub/i386-pc/normal.mod", "new")
                done = self.back()
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertIn("stays on the disk", done.stdout)
                self.assertEqual(self.read("boot/grub/i386-pc/normal.mod"), "new")
                self.write("boot/grub/i386-pc/normal.mod", "old")

    def uefi(self) -> None:
        self.write("proc/self/mountinfo", "20 1 8:2 / / rw - ext4 /dev/sda2 rw\n21 20 8:1 / /boot/efi rw - vfat /dev/sda1 rw\n")
        self.write("dev/sda1")
        (self.root / "dev/disk/by-uuid/AB-CD").symlink_to("../../sda1")
        shutil.rmtree(self.root / "boot/grub/i386-pc")
        self.write("boot/grub/x86_64-efi/normal.mod", "old")
        for name in ("ubuntu/shimx64.efi", "BOOT/BOOTX64.EFI", "Microsoft/Boot/bootmgfw.efi"):
            self.write(f"boot/efi/EFI/{name}", "old")

    def new_loaders(self, boot: str = "new") -> None:
        for name in ("ubuntu/shimx64.efi", "Microsoft/Boot/bootmgfw.efi"):
            self.write(f"boot/efi/EFI/{name}", "new")
        self.write("boot/efi/EFI/ubuntu/more.efi", "new")
        self.write("boot/efi/EFI/BOOT/BOOTX64.EFI", boot)
        self.write("boot/grub/x86_64-efi/normal.mod", "new")

    def loaders(self) -> dict[str, str]:
        found = {path.relative_to(self.root / "boot/efi/EFI").as_posix(): path.read_text() for path in (self.root / "boot/efi/EFI").rglob("*.*")}
        return found | {"module": self.read("boot/grub/x86_64-efi/normal.mod")}

    def test_uefi(self) -> None:
        self.uefi()
        self.make()
        self.new_loaders()
        self.assertEqual(self.back().returncode, 0)
        self.assertEqual(self.loaders(), {"ubuntu/shimx64.efi": "old", "BOOT/BOOTX64.EFI": "old", "module": "old",
                                          "Microsoft/Boot/bootmgfw.efi": "new"})

    def test_uefi_where_windows_has_the_other_folder(self) -> None:
        self.uefi()
        self.make()
        self.new_loaders(boot="of Windows")
        self.assertEqual(self.back().returncode, 0)
        self.assertEqual((self.loaders()["BOOT/BOOTX64.EFI"], self.loaders()["ubuntu/shimx64.efi"]), ("of Windows", "old"))

    def test_secure_boot_that_refuses_old_loaders(self) -> None:
        """A new shim can tell the firmware to start no older one any more. Then the old one must not come back."""
        self.uefi()
        folder = "sys/firmware/efi/efivars"
        self.write(f"{folder}/{back.SBAT}", "\x07\0\0\0sbat,1,2024")
        for secure, level, stays in (("\1", "2026", True), ("\1", "2024", False), ("\0", "2026", False)):
            with self.subTest(secure=secure, level=level):
                self.write(f"{folder}/{back.SBAT}", "\x07\0\0\0sbat,1,2024")
                self.write(f"{folder}/{back.SECURE}", f"\x06\0\0\0{secure}")
                for name in ("boot/efi/EFI/ubuntu/shimx64.efi", "boot/efi/EFI/BOOT/BOOTX64.EFI", "boot/grub/x86_64-efi/normal.mod"):
                    self.write(name, "old")
                self.make()
                self.new_loaders()
                self.write(f"{folder}/{back.SBAT}", f"\x07\0\0\0sbat,1,{level}")
                done = self.back()
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual((self.loaders()["ubuntu/shimx64.efi"], self.loaders()["module"]), ("new" if stays else "old",) * 2)
                self.assertEqual("Secure Boot" in done.stdout, stays)

    def test_secure_boot_that_nobody_can_ask(self) -> None:
        """The variables of the firmware could not be mounted. An old loader that is refused starts nothing: the new one starts both."""
        self.uefi()
        self.make()
        self.new_loaders()
        (self.root / "sys/firmware/efi/efivars").mkdir(parents=True)
        done = self.back()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((self.loaders()["ubuntu/shimx64.efi"], self.loaders()["module"]), ("new", "new"))

    def test_a_loader_that_is_gone(self) -> None:
        """The one of CaramOS 2 is to stay, and there is none: seen on a machine that then started nothing at all."""
        self.uefi()
        self.write("boot/efi/EFI/ubuntu/grubx64.efi", "old")
        self.make()
        self.new_loaders()
        for name in ("boot/efi/EFI/ubuntu/shimx64.efi", "boot/grub/x86_64-efi/normal.mod"):
            (self.root / name).unlink()
        self.write("boot/efi/EFI/ubuntu/grubx64.efi", "new")
        self.write(f"sys/firmware/efi/efivars/{back.SBAT}", "\x07\0\0\0sbat,1,2026")
        self.write(f"sys/firmware/efi/efivars/{back.SECURE}", "\x06\0\0\0\1")
        done = self.back()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.loaders(), {"ubuntu/shimx64.efi": "old", "ubuntu/grubx64.efi": "new", "ubuntu/more.efi": "new", "module": "old",
                                          "BOOT/BOOTX64.EFI": "new", "Microsoft/Boot/bootmgfw.efi": "new"})


if __name__ == "__main__":
    unittest.main()
