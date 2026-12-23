"""Every account looked at before the yes (plan-phase-3.md, Task 15; design 4.6; TC-CONV-21).

Each test makes a computer in a folder with one or two accounts. The account that is well is the one who runs the
tests (its uid in /etc/passwd), so its home really belongs to it. `chattr +i` needs root, so a lock is the answer of
a stand-in for the kernel's ioctl, the same one for homes.py and for the runner's stamp.locked.
"""

from __future__ import annotations

import fcntl
import hashlib
import io
import logging
import os
import shutil
import stat
import struct
import subprocess
import tempfile
import unittest
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from caramos_convert import checks, homes, texts
from caramos_convert.homes import Finding
from caramos_convert.runner import convert as runner_convert
from caramos_convert.runner import input_method as runner_input_method
from caramos_convert.runner import stamp as runner_stamp
from caramos_convert.runner.session import Session

PACKAGE = Path(__file__).resolve().parents[1]
RUNNER = PACKAGE.parent / "caramos-desktop/payload/caramos-settings-common/usr/lib/caramos/caramos_user_steps"
UID, GID = os.getuid(), os.getgid()
OTHER = UID + 1
REAL_IOCTL = fcntl.ioctl
GIB = 1024**3


class _Quiet(Session):
    """The runner's session without dconf: nothing here types another language with IBus."""

    def dconf_read(self, path: str) -> str:
        return ""


@contextmanager
def locked(*paths: Path) -> Iterator[None]:
    """The kernel says that these files or folders are locked (chattr +i), to homes.py and to the runner alike."""
    nodes = {os.lstat(path).st_ino for path in paths}

    def ioctl(fd, request, *args):
        if request == runner_stamp.FS_IOC_GETFLAGS:
            flags = 0x10 if os.fstat(fd).st_ino in nodes else 0
            return struct.pack("q", flags)
        return REAL_IOCTL(fd, request, *args)

    with mock.patch("fcntl.ioctl", ioctl):
        yield


@unittest.skipUnless(1000 <= UID <= 59999, "the tests need an ordinary account (uid 1000 to 59999)")
class HomesCase(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="caramos-convert-homes-")
        self.addCleanup(self._cleanup, folder)
        self.tmp = Path(folder.name)
        self.root = self.tmp / "root"
        (self.root / "etc").mkdir(parents=True)
        self.accounts: list[str] = []
        self.room = mock.patch.object(homes, "_free", lambda fd: 100 * GIB)
        self.room.start()
        self.addCleanup(self.room.stop)
        self.quota = mock.patch.object(homes, "_quota_left", lambda root, fd, uid: None)
        self.quota.start()
        self.addCleanup(self.quota.stop)

    def _cleanup(self, folder: tempfile.TemporaryDirectory) -> None:
        self.writable(self.tmp)
        folder.cleanup()

    @staticmethod
    def writable(top: Path) -> None:
        for path, folders, _ in os.walk(top):
            for name in folders:
                full = Path(path, name)
                if not full.is_symlink():
                    full.chmod(0o755)

    def clear(self) -> None:
        """No accounts and no homes."""
        self.writable(self.root)
        shutil.rmtree(self.root / "home", ignore_errors=True)
        self.accounts = []

    def account(self, user: str = "lan", uid: int = UID, *, settings: bool = True) -> Path:
        """An account with the settings that Linux Mint gives one after its first login."""
        self.accounts.append(f"{user}:x:{uid}:{GID}::/home/{user}:/bin/bash\n")
        (self.root / "etc/passwd").write_text("root:x:0:0::/root:/bin/sh\n" + "".join(self.accounts))
        home = self.root / "home" / user
        home.mkdir(parents=True)
        if settings:
            for path, data in ((".config/dconf/user", b"GVariant" + bytes(200)),
                               (".config/cinnamon/spices/menu@cinnamon.org/0.json", b"{}"),
                               (".config/xfce4/xfconf/xfce-perchannel-xml/xsettings.xml", b"<channel/>"),
                               (".config/fcitx5/profile", b"[Groups/0]\nName=Default\n"),
                               (".xinputrc", b"run_im ibus\n"),
                               ("Documents/thu-rieng-cua-lan.odt", b"secret letter"),
                               ("Pictures/anh.jpg", b"jpeg")):
                (home / path).parent.mkdir(parents=True, exist_ok=True)
                (home / path).write_bytes(data)
        return home

    def look(self, edition: str = "") -> list[Finding]:
        return homes.look(self.root, edition)

    def codes(self, edition: str = "") -> list[tuple[str, str, str | None]]:
        return [(item.user, item.code, item.path) for item in self.look(edition)]

    def problems(self) -> list[checks.Problem]:
        found = checks._Found([], [], [], checks.Simulation(), {})
        checks._homes(self.root, "cinnamon", found)
        return found.problems


class LookTests(HomesCase):
    def test_all_well(self) -> None:
        self.account()
        self.assertEqual(self.look(), [])
        self.assertEqual(self.problems(), [])
        # A home without settings yet, and a computer whose accounts have no home.
        self.clear()
        self.account(settings=False)
        self.assertEqual(self.look(), [])
        shutil.rmtree(self.root / "home")
        self.assertEqual(self.look(), [])

    def test_no_passwd(self) -> None:
        self.assertEqual(self.look(), [])

    def test_locked_file_named(self) -> None:
        home = self.account()
        with locked(home / ".config/dconf/user"):
            self.assertEqual(self.codes(), [("lan", "locked", "/home/lan/.config/dconf/user")])
        # Deep in a folder that goes: the place of the table is named, never the file.
        with locked(home / ".config/cinnamon/spices/menu@cinnamon.org/0.json"):
            self.assertEqual(self.codes(), [("lan", "locked", "/home/lan/.config/cinnamon/spices/")])
        # The folder that the copy goes into, and that of a file of the input method.
        (home / ".local/share/caramos").mkdir(parents=True)
        with locked(home / ".local/share/caramos"):
            self.assertEqual(self.codes(), [("lan", "locked", "/home/lan/.local/share/caramos/")])
        with locked(home / ".config/fcitx5/profile"):
            self.assertEqual(self.codes(), [("lan", "locked", "/home/lan/.config/fcitx5/profile")])
        problem = self.problems()
        self.assertEqual([(item.code, item.stops) for item in problem], [])
        with locked(home / ".config/dconf/user"):
            problem = self.problems()
        self.assertEqual([(item.code, item.stops) for item in problem], [("home", True)])
        sentence, command = texts.problem("vi", "home", problem[0].detail)
        self.assertIn("lan: tệp /home/lan/.config/dconf/user đang bị khóa. Mở khóa tệp này rồi bấm Kiểm tra lại.",
                      sentence)
        self.assertEqual(command, "sudo chattr -i -a /home/lan/.config/dconf/user")

    def test_folder_is_a_link_out(self) -> None:
        home = self.account()
        outside = self.tmp / "elsewhere"
        shutil.move(home / ".config", outside)
        os.symlink(outside, home / ".config")
        self.assertEqual(self.codes(), [("lan", "link-out", "/home/lan/.config")])
        # A link that stays in the home is the person's own order of things (dotfiles): well.
        os.unlink(home / ".config")
        shutil.move(outside, home / "dotfiles")
        os.symlink("dotfiles", home / ".config")
        self.assertEqual(self.look(), [])
        os.unlink(home / ".config")
        os.symlink("/home/lan/dotfiles", home / ".config")
        self.assertEqual(self.look(), [])
        # Out by `..`, and a folder of the copy that is a link at all.
        os.unlink(home / ".config")
        os.symlink("../../../elsewhere", home / ".config")
        self.assertEqual(self.codes(), [("lan", "link-out", "/home/lan/.config")])
        os.unlink(home / ".config")
        os.symlink("dotfiles", home / ".config")
        (home / "dotfiles/share").mkdir()
        (home / ".local").mkdir()
        os.symlink("../dotfiles/share", home / ".local/share")
        self.assertEqual(self.codes(), [("lan", "not-a-real-folder", "/home/lan/.local/share")])

    def test_no_room(self) -> None:
        self.account()
        self.room.stop()
        with mock.patch.object(homes, "_free", lambda fd: 4096):
            self.assertEqual(self.codes(), [("lan", "no-room", None)])
        with mock.patch.object(homes, "_free", lambda fd: 100 * GIB):
            self.assertEqual(self.codes(), [])
        self.room.start()
        # The quota of the account counts where the file system has one.
        self.quota.stop()
        with mock.patch.object(homes, "_quota_left", lambda root, fd, uid: 10):
            self.assertEqual(self.codes(), [("lan", "quota", None)])
        with mock.patch.object(homes, "_quota_left", lambda root, fd, uid: GIB):
            self.assertEqual(self.codes(), [])
        self.quota.start()

    def test_room_counts_the_copy(self) -> None:
        home = self.account()
        (home / ".config/cinnamon/spices/big.json").write_bytes(bytes(3 * 1024 * 1024))
        account = homes._Account(self.root, UID, "lan", "/home/lan", {GID}, {}, channels=True)
        try:
            self.assertEqual(account.look(), [])
        finally:
            account.close()
        self.assertGreater(account.room[1], 4 * 1024 * 1024)
        self.assertLess(account.room[1], 5 * 1024 * 1024)

    def test_foreign_owner(self) -> None:
        self.account("lan", OTHER)
        self.assertEqual(self.codes(), [("lan", "foreign-owner", "/home/lan/")])
        sentence = texts.problem("en", "home", self.problems()[0].detail)[0]
        self.assertIn("lan: the home folder /home/lan/ belongs to another account.", sentence)

    def test_not_writable(self) -> None:
        home = self.account()
        (home / ".config/dconf").chmod(0o500)
        self.assertEqual(self.codes(), [("lan", "not-writable", "/home/lan/.config/dconf/")])
        (home / ".config/dconf").chmod(0o700)
        (home / ".config/cinnamon/spices/menu@cinnamon.org").chmod(0o500)
        self.assertEqual(self.codes(), [("lan", "not-writable", "/home/lan/.config/cinnamon/spices/")])

    def test_encrypted_logged_out_does_not_stop(self) -> None:
        home = self.account("lan")
        self.account("minh", OTHER, settings=False)
        os.symlink("/home/.ecryptfs/minh/.ecryptfs", self.root / "home/minh/.ecryptfs")
        os.symlink("/usr/share/ecryptfs-utils/ecryptfs-mount-private.desktop",
                   self.root / "home/minh/Access-Your-Private-Data.desktop")
        self.assertEqual(self.codes(), [("minh", "unseen", None)])
        problems = self.problems()
        self.assertEqual([(item.code, item.detail, item.stops) for item in problems], [("home-unseen", "minh", False)])
        self.assertIn("minh", texts.problem("vi", "home-unseen", "minh")[0])
        # Logged in: the mount covers the folder, and the home is looked at like any other.
        (self.root / "proc/self").mkdir(parents=True)
        (self.root / "proc/self/mounts").write_text("/home/.ecryptfs/lan/.Private /home/lan ecryptfs rw 0 0\n")
        os.symlink("/home/.ecryptfs/lan/.ecryptfs", home / ".ecryptfs")
        self.assertEqual(self.codes(), [("minh", "unseen", None)])
        # A home that is mounted only at the login (fstab, systemd-homed, pam_mount), and fscrypt without its key.
        (home / ".ecryptfs").unlink()
        (self.root / "proc/self/mounts").write_text("")
        self.assertEqual(self.codes(), [("minh", "unseen", None)])
        (self.root / "etc/fstab").write_text("UUID=1 /home/lan ext4 noauto 0 2\n")
        self.assertIn(("lan", "unseen", None), self.codes())
        (self.root / "etc/fstab").unlink()
        (self.root / "home/lan.homedir").mkdir()
        self.assertIn(("lan", "unseen", None), self.codes())
        (self.root / "home/lan.homedir").rmdir()
        (self.root / "etc/security").mkdir()
        (self.root / "etc/security/pam_mount.conf.xml").write_text(
            '<pam_mount><volume user="lan" fstype="crypt" path="/dev/sda3" mountpoint="~" /></pam_mount>\n')
        self.assertIn(("lan", "unseen", None), self.codes())
        (self.root / "proc/self/mounts").write_text("/dev/mapper/x /home/lan ext4 rw 0 0\n")
        self.assertEqual(self.codes(), [("minh", "unseen", None)])
        with mock.patch.object(homes, "_fscrypt_locked", lambda fd: True):
            self.assertEqual(self.codes(), [("lan", "unseen", None), ("minh", "unseen", None)])
        # A home that refuses root (FUSE), read as one that nobody can read now.
        with mock.patch.object(homes, "_open", side_effect=PermissionError(13, "no")):
            self.assertEqual(self.codes(), [("lan", "unseen", None), ("minh", "unseen", None)])

    def test_two_accounts_one_bad(self) -> None:
        home = self.account("lan")
        self.account("minh", OTHER)
        self.assertEqual(self.codes(), [("minh", "foreign-owner", "/home/minh/")])
        with locked(home / ".xinputrc"):
            self.assertEqual(self.codes(), [("lan", "locked", "/home/lan/.xinputrc"),
                                            ("minh", "foreign-owner", "/home/minh/")])
            problems = self.problems()
        self.assertEqual(len(problems), 1)
        sentence = texts.problem("vi", "home", problems[0].detail)[0].split("\n")
        self.assertEqual(len(sentence), 3)
        self.assertTrue(sentence[1].startswith("lan: ") and sentence[2].startswith("minh: "))

    def test_cinnamon_leaves_the_channels(self) -> None:
        home = self.account()
        with locked(home / ".config/xfce4/xfconf/xfce-perchannel-xml/xsettings.xml"):
            self.assertEqual(self.codes("cinnamon"), [])
            self.assertEqual(self.codes("xfce"), [
                ("lan", "locked", "/home/lan/.config/xfce4/xfconf/xfce-perchannel-xml/xsettings.xml")])

    def test_input_method_entries(self) -> None:
        home = self.account()
        autostart = home / ".config/autostart"
        autostart.mkdir()
        (autostart / "ibus.desktop").write_text("[Desktop Entry]\nExec=ibus-daemon -drx\n")
        (autostart / "thu-cua-lan.desktop").write_text("[Desktop Entry]\nExec=thunderbird\n")
        with locked(autostart / "thu-cua-lan.desktop"):
            self.assertEqual(self.codes(), [])
        with locked(autostart / "ibus.desktop"):
            self.assertEqual(self.codes(), [("lan", "locked", "/home/lan/.config/autostart/ibus.desktop")])


class ReadOnlyTests(HomesCase):
    def tree(self) -> dict[str, tuple]:
        """Everything about every file below root/home: kind, rights, owner, size, times, content, attributes. Read
        with O_NOATIME itself, so that the reading leaves no trace."""
        found: dict[str, tuple] = {}

        def walk(fd: int, path: str) -> None:
            info = os.fstat(fd)
            found[path] = (info.st_mode, info.st_uid, info.st_size, info.st_mtime_ns, info.st_ctime_ns,
                           info.st_atime_ns, info.st_ino, info.st_nlink, flags(fd), b"")
            with os.scandir(fd) as entries:
                for entry in entries:
                    full = f"{path}/{entry.name}"
                    info = entry.stat(follow_symlinks=False)
                    if stat.S_ISLNK(info.st_mode):
                        found[full] = (info.st_mode, info.st_size, info.st_mtime_ns, info.st_atime_ns)
                        continue
                    child = os.open(entry.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NOATIME, dir_fd=fd)
                    try:
                        if stat.S_ISDIR(info.st_mode):
                            walk(child, full)
                        else:
                            found[full] = (info.st_mode, info.st_uid, info.st_size, info.st_mtime_ns, info.st_ctime_ns,
                                           info.st_atime_ns, info.st_ino, info.st_nlink, flags(child),
                                           hashlib.sha256(os.read(child, 1 << 20)).digest())
                    finally:
                        os.close(child)

        def flags(fd: int) -> int:
            try:
                return struct.unpack_from("i", REAL_IOCTL(fd, runner_stamp.FS_IOC_GETFLAGS, bytes(8)))[0]
            except OSError:
                return -1

        top = os.open(self.root / "home", os.O_RDONLY | os.O_DIRECTORY | os.O_NOATIME)
        try:
            walk(top, "home")
        finally:
            os.close(top)
        return found

    def test_reads_only(self) -> None:
        home = self.account()
        autostart = home / ".config/autostart"
        autostart.mkdir()
        (autostart / "ibus.desktop").write_text("[Desktop Entry]\nExec=ibus-daemon -drx\n")
        os.symlink("dconf", home / ".config/dconf-link")
        # Every time a day back, the reading time before the writing time: a read would set the reading time anew
        # (relatime), also of a folder that is listed. A link's own reading time is set by every readlink, so it is
        # after its writing time here, as on any home where the link was read once.
        day = 86400 * 10**9
        then = os.stat(home).st_mtime_ns - day
        for path, folders, files in os.walk(home):
            for name in [*folders, *files]:
                full = Path(path, name)
                link = full.is_symlink()
                os.utime(full, ns=(then + (10**9 if link else -(10**9)), then), follow_symlinks=False)
        os.utime(home, ns=(then - 10**9, then))
        before = self.tree()
        reading = self.tree()
        self.assertEqual(before, reading, "the test's own reading must change nothing")
        with locked(home / ".config/fcitx5/profile"):
            self.assertEqual(len(self.look()), 1)
        self.assertEqual(self.look(), [])
        self.assertEqual(self.tree(), before)

    def test_no_names_of_other_files_in_the_log(self) -> None:
        home = self.account()
        (home / ".config/cinnamon/spices/thu-rieng-cua-lan").mkdir()
        secret = home / ".config/cinnamon/spices/thu-rieng-cua-lan/mat-khau.json"
        secret.write_text("{}")
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        logger = logging.getLogger("caramos_convert")
        logger.addHandler(handler)
        old = logger.level
        logger.setLevel(logging.DEBUG)
        try:
            with locked(secret):
                found = self.look()
            # An error of the disk below a place: its number, not its words.
            with mock.patch.object(homes, "_entries", side_effect=OSError(5, "I/O error", str(secret))):
                found += self.look()
        finally:
            logger.removeHandler(handler)
            logger.setLevel(old)
        words = stream.getvalue() + repr(found) + "".join(texts.problem("vi", "home", texts.home_detail(
            [(item.user, item.code, item.path) for item in found]))) + "".join(
            texts.problem("en", "home", texts.home_detail([(item.user, item.code, item.path) for item in found])))
        self.assertIn("lan: locked /home/lan/.config/cinnamon/spices/", stream.getvalue())
        self.assertIn("EIO", stream.getvalue())
        for name in ("thu-rieng", "mat-khau", "Documents", "anh.jpg", "secret"):
            self.assertNotIn(name, words)


class TableTests(HomesCase):
    def test_same_table_as_the_runner(self) -> None:
        """homes.py takes the places from the runner's own code, which this package carries; and on the same homes the
        runner's own checks say what homes.py says."""
        if os.getuid() == 0:
            self.skipTest("os.access says yes to root: the runner's checks run as the person")
        shipped = Path(runner_convert.__file__).resolve().parent
        self.assertEqual(shipped, RUNNER.resolve())
        self.assertEqual(homes.TREES, tuple(Path(".config") / place for place in runner_convert.REMOVED))
        deb = os.environ.get("CARAMOS_CONVERT_DEB")
        if deb:
            unpacked = self.tmp / "deb"
            subprocess.run(["dpkg-deb", "-x", deb, str(unpacked)], check=True)
            copy = next(unpacked.glob("usr/lib/python3/dist-packages/caramos_convert/runner"))
            self.assertFalse(copy.is_symlink())
            names = sorted(path.name for path in RUNNER.glob("*.py"))
            self.assertEqual(sorted(path.name for path in copy.glob("*.py")), names)
            for name in names:
                self.assertEqual((copy / name).read_bytes(), (RUNNER / name).read_bytes(), name)
        # What CaramOS gives a new account: the runner writes it into every converted one.
        shutil.copytree(RUNNER.parents[3] / "etc/skel", self.root / "etc/skel")
        for case, change in CASES.items():
            with self.subTest(case=case):
                self.clear()
                home = self.account()
                lock = change(home, self.tmp)
                with locked(*lock):
                    mine = self.codes("xfce")
                    theirs = runner_verdict(self.root, home)
                self.assertEqual(bool(mine), theirs is not None, f"{case}: homes {mine}, runner {theirs}")


def runner_verdict(root: Path, home: Path) -> str | None:
    """What the runner says at the login: None when it can convert, else its reason."""
    session = _Quiet(desktop="xfce", home=home, user="lan", uid=UID, environ={"HOME": str(home)}, log=lambda text: None,
                     old_defaults=None, root=root)
    channels = sorted(path.stem for path in (home / ".config/xfce4/xfconf/xfce-perchannel-xml").glob("*.xml"))
    try:
        runner_convert._check_places(session)
        runner_convert._check_removable(session, channels)
        runner_input_method.check(session)
    except (runner_convert.ConversionError, RuntimeError, OSError) as error:
        return str(error)
    return None


def _link_out(home: Path, tmp: Path) -> list[Path]:
    shutil.move(home / ".config", tmp / "out")
    os.symlink(tmp / "out", home / ".config")
    return []


def _link_in(home: Path, tmp: Path) -> list[Path]:
    shutil.move(home / ".config", home / "dotfiles")
    os.symlink("dotfiles", home / ".config")
    return []


def _not_writable(relative: str):
    def change(home: Path, tmp: Path) -> list[Path]:
        (home / relative).mkdir(parents=True, exist_ok=True)
        (home / relative).chmod(0o500)
        return []
    return change


def _locked(relative: str):
    def change(home: Path, tmp: Path) -> list[Path]:
        return [home / relative]
    return change


def _ibus_entry(home: Path, tmp: Path) -> list[Path]:
    (home / ".config/autostart").mkdir()
    (home / ".config/autostart/ibus.desktop").write_text("[Desktop Entry]\nExec=ibus-daemon -drx\n")
    return [home / ".config/autostart/ibus.desktop"]


CASES = {
    "well": lambda home, tmp: [],
    "config out": _link_out,
    "config in": _link_in,
    "dconf folder": _not_writable(".config/dconf"),
    "spices below": _not_writable(".config/cinnamon/spices/menu@cinnamon.org"),
    "fcitx5 folder": _not_writable(".config/fcitx5"),
    "channel folder": _not_writable(".config/xfce4/xfconf/xfce-perchannel-xml"),
    "dconf locked": _locked(".config/dconf/user"),
    "spices file locked": _locked(".config/cinnamon/spices/menu@cinnamon.org/0.json"),
    "channel locked": _locked(".config/xfce4/xfconf/xfce-perchannel-xml/xsettings.xml"),
    "profile locked": _locked(".config/fcitx5/profile"),
    "xinputrc locked": _locked(".xinputrc"),
    "home locked": _locked("."),
    "entry locked": _ibus_entry,
    "other file locked": _locked("Documents/thu-rieng-cua-lan.odt"),
}


class TextTests(unittest.TestCase):
    def test_texts_both_languages(self) -> None:
        findings = [("lan", code, "/home/lan/.config/dconf/user") for code in homes.CODES if code != homes.UNSEEN]
        findings.append(("minh", "locked", "/home/minh/.config/cinnamon/spices/"))
        detail = texts.home_detail(findings)
        self.assertNotIn("\n", detail)
        self.assertEqual(texts.home_entries(texts.home_detail([("bình an", "locked", "/home/b:a/x y")])),
                         [("bình an", "locked", "/home/b:a/x y")])
        for lang in texts.LANGUAGES:
            with self.subTest(lang=lang):
                self.assertEqual(set(texts.HOME[lang]), {*homes.CODES, "locked-folder"} - {homes.UNSEEN})
                sentence, command = texts.problem(lang, "home", detail)
                lines = sentence.split("\n")
                self.assertEqual(lines[0], texts.PROBLEMS[lang]["home"])
                self.assertEqual(len(lines), len(findings) + 1)
                for line in lines[1:]:
                    self.assertNotIn("{", line)
                    self.assertTrue(line.startswith(("lan: ", "minh: ")))
                self.assertEqual(command, "sudo chattr -R -i -a /home/lan/.config/dconf/user "
                                          "/home/minh/.config/cinnamon/spices")
                unseen = texts.problem(lang, "home-unseen", "lan minh")[0]
                self.assertIn("lan", unseen)
                self.assertNotIn("{", unseen)
                # Through the engine's difference of two offers, and on a page without "Kiểm tra lại".
                changed = texts.changes(lang, f"home: {detail}")
                self.assertEqual(changed[0].split("\n")[0], texts.PROBLEMS[lang]["home"])
        self.assertIn("Mở khóa tệp này rồi bấm Kiểm tra lại.", texts.problem("vi", "home", detail)[0])
        self.assertIn("home", texts.STOPPING)
        self.assertIn("home-unseen", texts.NOT_STOPPING)
        self.assertIn("home-unseen", checks.WARNINGS)


if __name__ == "__main__":
    unittest.main()
