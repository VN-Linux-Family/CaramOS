"""lib/originals.sh: what CaramOS changed in the files of other packages goes back (design 4.1.1, the shared part of
TC-MS-18). A file that a person edited stays as it is.

OriginalsTests installs packages made by the real tools/maintscripts.py; FunctionTests calls the functions by themselves
in a fake root, for the contents and the failures that would need a package each.
"""

from __future__ import annotations

import hashlib
import itertools
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from fakepkg import LIB, composed_deb, failpoints, make_deb
from harness import FAKEROOT_INTERRUPTED, KILLED, FakeRoot

CONF = "/etc/o.conf"
GRUB = "/etc/default/grub"
# The owner's content, that of its next version, what CaramOS wrote there, and a person's.
MINT, MINT_2, OLD, OTHER, MINE = "mint", "mint 2", "caramos", "other", "mine"
COPIES = "usr/share/caramos/originals"

# The line of today and the one that goes back (2c's debian/caramos-branding.d/20-boot.line-back).
GRUB_NOW = 'GRUB_DISTRIBUTOR="CaramOS"'
GRUB_BACK = "GRUB_DISTRIBUTOR=`( . /etc/os-release; echo ${NAME:-Ubuntu} ) 2>/dev/null || echo Ubuntu`"
# /etc/default/grub of Linux Mint 22.3, on both editions: grub2's debian/default/grub (Robert Millan and others,
# GPL-3+), with the one line that a test puts in.
GRUB_FILE = """\
# If you change this file, run 'update-grub' afterwards to update
# /boot/grub/grub.cfg.
# For full documentation of the options in this file, see:
#   info -f grub -n 'Simple configuration'

GRUB_DEFAULT=0
GRUB_TIMEOUT_STYLE=hidden
GRUB_TIMEOUT=0
{distributor}
GRUB_CMDLINE_LINUX_DEFAULT="quiet splash"
GRUB_CMDLINE_LINUX=""

# If your computer has multiple operating systems installed, then you
# probably want to run os-prober. However, if your computer is a host
# for guest OSes installed via LVM or raw disk devices, running
# os-prober can cause damage to those guest OSes as it mounts
# filesystems to look for things.
#GRUB_DISABLE_OS_PROBER=false

# Uncomment to enable BadRAM filtering, modify to suit your needs
# This works with Linux (no patch required) and with any kernel that obtains
# the memory map information from GRUB (GNU Mach, kernel of FreeBSD ...)
#GRUB_BADRAM="0x01234567,0xfefefefe,0x89abcdef,0xefefefef"

# Uncomment to disable graphical terminal
#GRUB_TERMINAL=console

# The resolution used on graphical terminal
# note that you can use only modes which your graphic card supports via VBE
# you can see them in real GRUB with the command `vbeinfo'
#GRUB_GFXMODE=640x480

# Uncomment if you don't want GRUB to pass "root=UUID=xxx" parameter to Linux
#GRUB_DISABLE_LINUX_UUID=true

# Uncomment to disable generation of recovery mode menu entries
#GRUB_DISABLE_RECOVERY="true"

# Uncomment to get a beep at grub start
#GRUB_INIT_TUNE="480 440 1"
"""


def md5(content: str | bytes) -> str:
    return hashlib.md5(content if isinstance(content, bytes) else content.encode()).hexdigest()


def sha256(content: str) -> str:
    return hashlib.sha256(content.encode()).hexdigest()


def grub_file(distributor: str) -> str:
    return GRUB_FILE.replace("{distributor}", distributor)


def identity(path: Path) -> tuple[int, int, int]:
    """Changes with every write to the file, its mode, or another file at its place; reading it does not count."""
    stat = path.stat()
    return stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns


def said(result: subprocess.CompletedProcess[str]) -> list[str]:
    """The lines of the log that lib/originals.sh wrote."""
    return [line for line in result.stdout.splitlines() if line.startswith("original: ")]


class RootCase(unittest.TestCase):
    """A fake root for each test, and a folder for the .debs of the class."""

    @classmethod
    def setUpClass(cls) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-originals-debs-")
        cls.addClassCleanup(tmp.cleanup)
        cls.debs = Path(tmp.name)
        cls.owner_1 = make_deb(cls.debs, "owner", {CONF: MINT})
        cls.owner_2 = make_deb(cls.debs, "owner", {CONF: MINT_2}, version="2")

    def new_root(self, *owners: Path, traced: bool = False) -> FakeRoot:
        """A fake Linux Mint with these packages."""
        tmp = tempfile.TemporaryDirectory(prefix="caramos-originals-root-")
        self.addCleanup(tmp.cleanup)
        root = FakeRoot(Path(tmp.name), traced=traced)
        self.addCleanup(root.close)
        root.mint()
        if owners:
            root.install(*owners)
        return root

    def assert_succeeded(self, result: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def assert_nothing_beside(self, root: FakeRoot, path: str = CONF) -> None:
        """No temporary file, and no .dpkg-dist or .dpkg-old."""
        target = root.base / path.lstrip("/")
        beside = [path for path in target.parent.glob(f"{target.name}.*") if path.is_symlink() or not path.is_dir()]
        self.assertEqual(beside, [])


class OriginalsTests(RootCase):
    """The lines of .originals and .line-back, in packages that dpkg installs."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.ours_1 = cls.ours()
        cls.ours_2 = cls.ours(version="2")

    @classmethod
    def ours(cls, name: str = "p", *, version: str = "1", areas: dict[str, str] | None = None) -> Path:
        """Our package: a drop-in, the reference copies of two Mint releases, and a line for the owner's file."""
        files = {f"{CONF}.d/99_zz.conf": "drop-in", f"{COPIES}/22.3{CONF}": MINT, f"{COPIES}/22.4{CONF}": OTHER}
        areas = areas or {"20-o.originals": f"{CONF} owner\n"}
        return composed_deb(cls.debs, name, files, version=version, checksums={CONF: [sha256(OLD)]}, areas=areas)

    def recorded(self, root: FakeRoot) -> str:
        """The md5 of the owner's conffile, as dpkg records it."""
        command = ["dpkg-query", f"--admindir={root.admindir}", "-W", "-f", "${Conffiles}", "owner"]
        path, checksum = subprocess.run(command, capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual(path, CONF)
        return checksum

    def test_known_content_put_back(self) -> None:
        root = self.new_root(self.owner_1, traced=True)
        root.write(CONF, OLD)
        result = root.install(self.ours_1)
        self.assertEqual(said(result), [f"original: put back {CONF}"])
        self.assertEqual(root.read(CONF), MINT)
        self.assertEqual(self.recorded(root), md5(MINT))
        self.assert_nothing_beside(root)
        # Nobody is asked about the owner's next version: with a question dpkg would fail here, stdin is closed.
        self.assert_succeeded(root.dpkg("--install", str(self.owner_2)))
        self.assertEqual(root.read(CONF), MINT_2)
        self.assert_nothing_beside(root)

    def test_drop_in_is_there_first(self) -> None:
        root = self.new_root(self.owner_1)
        root.write(CONF, OLD)
        result = root.dpkg("--install", str(failpoints(self.ours_1, self.debs)), fail_at="postinst")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((root.read(f"{CONF}.d/99_zz.conf"), root.read(CONF)), ("drop-in", OLD))
        self.assert_succeeded(root.dpkg("--configure", "-a"))
        self.assertEqual(root.read(CONF), MINT)

    def test_user_content_kept(self) -> None:
        root = self.new_root(self.owner_1)
        root.write(CONF, MINE)
        kept = [f"original: kept user file {CONF}"]
        self.assertEqual(said(root.install(self.ours_1)), kept)
        self.assertEqual(root.read(CONF), MINE)
        self.assertEqual(said(root.install(self.ours_2)), kept)
        self.assertEqual(root.read(CONF), MINE)
        self.assert_nothing_beside(root)
        # What test_known_content_put_back would see if the original were not back.
        result = root.dpkg("--install", str(self.owner_2))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("conffile prompt", result.stderr)

    def test_link_kept(self) -> None:
        # Even when the text behind it is one of CaramOS's: a person made the link.
        root = self.new_root(self.owner_1)
        root.write("/etc/lan.conf", OLD)
        conf = root.base / CONF.lstrip("/")
        conf.unlink()
        conf.symlink_to("lan.conf")
        self.assertEqual(said(root.install(self.ours_1)), [f"original: kept user file {CONF}"])
        self.assertEqual((os.readlink(conf), root.read("/etc/lan.conf")), ("lan.conf", OLD))

    def test_already_original_is_silent(self) -> None:
        root = self.new_root(self.owner_1)
        before = identity(root.base / "etc/o.conf")
        self.assertEqual(said(root.install(self.ours_1)), [])
        self.assertEqual(identity(root.base / "etc/o.conf"), before)

    def test_deleted_file_stays_deleted(self) -> None:
        root = self.new_root(self.owner_1)
        (root.base / "etc/o.conf").unlink()
        self.assertEqual(said(root.install(self.ours_1)), [])
        self.assertFalse((root.base / "etc/o.conf").exists())

    def test_no_matching_copy_left(self) -> None:
        root = self.new_root(self.owner_2)
        root.write(CONF, OLD)
        result = root.install(self.ours_1)
        self.assertEqual(said(result), [f"original: no copy of {CONF} matches {md5(MINT_2)}, left as it is"])
        self.assertEqual(root.read(CONF), OLD)
        self.assert_nothing_beside(root)

    def test_owner_not_installed(self) -> None:
        root = self.new_root()
        root.write(CONF, OLD)
        self.assertEqual(said(root.install(self.ours_1)), [f"original: no record of {CONF}, left as it is"])
        self.assertEqual(root.read(CONF), OLD)

    def test_owner_with_alternatives(self) -> None:
        line = {"20-o.originals": f"{CONF} mint-info-cinnamon|mint-info-xfce\n"}
        root = self.new_root(make_deb(self.debs, "mint-info-xfce", {CONF: MINT}))
        root.write(CONF, OLD)
        self.assertEqual(said(root.install(self.ours("alternatives", areas=line))), [f"original: put back {CONF}"])
        self.assertEqual(root.read(CONF), MINT)

    def test_reinstall_changes_nothing(self) -> None:
        root = self.new_root(self.owner_1)
        root.write(CONF, OLD)
        self.assertEqual(said(root.install(self.ours_1)), [f"original: put back {CONF}"])
        self.assertEqual(root.read(CONF), MINT)
        before = identity(root.base / "etc/o.conf")
        self.assertEqual(said(root.install(self.ours_1)), [])
        self.assertEqual(identity(root.base / "etc/o.conf"), before)

    def test_diverted_original(self) -> None:
        # What a .replace line does, written as a fragment: the original that is out of use goes back whatever is in
        # it, so that the owner's next version asks nobody (design 4.1.1).
        fragment = f"""\
[ "$1" = configure ] || exit 0
dpkg-divert --package d --divert {CONF}.distrib --rename --add {CONF}
echo ours > "$DPKG_ROOT{CONF}"
caramos_put_back {CONF} owner .distrib
"""
        root = self.new_root(self.owner_1, traced=True)
        root.write(CONF, MINE)
        result = root.install(self.ours("d", areas={"20-o.postinst": fragment}))
        self.assertEqual(said(result), [f"original: put back {CONF}"])
        self.assertEqual((root.read(f"{CONF}.distrib"), root.read(CONF)), (MINT, "ours\n"))
        self.assert_succeeded(root.dpkg("--install", str(self.owner_2)))
        self.assertEqual((root.read(f"{CONF}.distrib"), root.read(CONF)), (MINT_2, "ours\n"))

    @classmethod
    def hiding(cls, name: str = "h", version: str = "1") -> Path:
        areas = {"20-o.hide": f"{CONF} owner\n", "20-o.originals": f"{CONF} owner\n"}
        return cls.ours(name, version=version, areas=areas)

    def test_hidden_original(self) -> None:
        # Both lines for one file: at the hidden name, CaramOS's content becomes the owner's, and a person's stays.
        first, second = self.hiding(), self.hiding(version="2")
        for content, log, after in (
            (OLD, [f"original: put back {CONF}"], MINT),
            (MINT, [], MINT),
            (MINE, [f"original: kept user file {CONF}"], MINE),
        ):
            with self.subTest(content=content):
                root = self.new_root(self.owner_1, traced=True)
                root.write(CONF, content)
                self.assertEqual(said(root.install(first)), log)
                self.assertFalse((root.base / CONF.lstrip("/")).exists())
                self.assertEqual(root.read(f"{CONF}.distrib"), after)
                root.install(second)
                self.assertEqual(root.read(f"{CONF}.distrib"), after)
                self.assert_succeeded(root.dpkg("--purge", "h"))
                self.assertEqual(root.read(CONF), after)
                self.assert_nothing_beside(root)

    def test_hidden_original_killed_anywhere(self) -> None:
        # At every moment CaramOS's content or the owner's is there whole; the owner's is never in use.
        deb = failpoints(self.hiding("cuthidden"), self.debs)
        for kill_at in itertools.count(1):
            with self.subTest(kill_at=kill_at):
                roots = [self.new_root(self.owner_1), self.new_root(self.owner_1)]
                for root in roots:
                    root.write(CONF, OLD)
                    result = root.dpkg("--install", str(deb), kill_at=kill_at)
                    used, hidden = (root.base / f"{CONF}{suffix}".lstrip("/") for suffix in ("", ".distrib"))
                    if used.exists():
                        self.assertEqual(used.read_text(encoding="utf-8"), OLD)
                    else:
                        self.assertIn(hidden.read_text(encoding="utf-8"), (OLD, MINT))
                again, purged = roots
                self.assert_succeeded(again.dpkg("--configure", "-a"))
                self.assert_succeeded(again.dpkg("--install", str(deb)))
                self.assertFalse((again.base / CONF.lstrip("/")).exists())
                self.assertEqual(again.read(f"{CONF}.distrib"), MINT)
                self.assert_succeeded(purged.dpkg("--purge", "cuthidden"))
                self.assertIn(purged.read(CONF), (OLD, MINT))
                self.assert_nothing_beside(purged)
            if result.returncode != KILLED:
                self.assert_succeeded(result)
                break
        self.assertGreater(kill_at, 5)

    def with_line_back(self, name: str, version: str = "1") -> Path:
        areas = {"20-o.originals": f"{CONF} owner\n", "20-o.line-back": f"{GRUB}\t{GRUB_NOW}\t{GRUB_BACK}\n"}
        return self.ours(name, version=version, areas=areas)

    def test_line_back_only_once(self) -> None:
        root = self.new_root()
        root.write(GRUB, grub_file(GRUB_NOW))
        result = root.install(self.with_line_back("once"))
        self.assertEqual(said(result), [f"original: put back one line of {GRUB}"])
        self.assertEqual(root.read(GRUB), grub_file(GRUB_BACK))
        # Whoever writes that line now is not CaramOS.
        root.write(GRUB, grub_file(GRUB_NOW))
        self.assertEqual(said(root.install(self.with_line_back("once", "2"))), [])
        self.assertEqual(root.read(GRUB), grub_file(GRUB_NOW))

    def test_killed_anywhere(self) -> None:
        # Every moment of an install: both files are whole, and `--configure -a`, or a purge, leaves nothing half done.
        # A person closed the second one, and nobody else can read what is written next to it either.
        deb = failpoints(self.with_line_back("cut"), self.debs)
        kills = halves = 0
        for kill_at in itertools.count(1):
            with self.subTest(kill_at=kill_at):
                roots = [self.new_root(self.owner_1), self.new_root(self.owner_1)]
                for root in roots:
                    root.write(CONF, OLD)
                    root.write(GRUB, grub_file(GRUB_NOW), mode=0o600)
                    result = root.dpkg("--install", str(deb), kill_at=kill_at)
                    for half in (root.base / "etc/default").glob("grub.*"):
                        halves += 1
                        self.assertEqual(half.stat().st_mode & 0o777, 0o600)
                    self.assertIn(root.read(CONF), (OLD, MINT))
                    self.assertIn(root.read(GRUB), (grub_file(GRUB_NOW), grub_file(GRUB_BACK)))
                again, purged = roots
                self.assert_succeeded(again.dpkg("--configure", "-a"))
                if again.status("cut") != "ii":  # killed before the unpack was over
                    self.assert_succeeded(again.dpkg("--install", str(deb)))
                self.assertEqual((again.read(CONF), again.read(GRUB)), (MINT, grub_file(GRUB_BACK)))
                self.assert_succeeded(purged.dpkg("--purge", "cut"))
                self.assertIn(purged.read(CONF), (OLD, MINT))
                for root in roots:
                    self.assertEqual((root.base / GRUB.lstrip("/")).stat().st_mode & 0o777, 0o600)
                    self.assert_nothing_beside(root)
                    self.assert_nothing_beside(root, GRUB)
            if result.returncode != KILLED:
                self.assert_succeeded(result)
                break
            kills += 1
        self.assertGreater(kills, 0)
        self.assertGreater(halves, 0)


class FunctionTests(RootCase):
    """The functions by themselves, with DPKG_ROOT a fake root in which the owner is installed."""

    def setUp(self) -> None:
        self.root = self.new_root(self.owner_1)
        for release, content in (("22.2", OTHER), ("22.3", MINT)):
            self.root.write(f"/{COPIES}/{release}{CONF}", content)

    def sh(self, code: str, *args: str, path: str = "", command: tuple[str, ...] = ()) -> str:
        """Run the code after the two libraries, in a script of the package p; return what it printed. `command` runs
        the shell."""
        result = self.run_sh(code, *args, path=path, command=command)
        self.assertEqual((result.returncode, result.stderr.replace(FAKEROOT_INTERRUPTED, "")), (0, ""))
        return result.stdout

    def run_sh(
        self, code: str, *args: str, path: str = "", command: tuple[str, ...] = ()
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*command, "sh", "-c", f'set -e\n. "{LIB}/common.sh"\n. "{LIB}/originals.sh"\n{code}', "test", *args],
            env={
                "PATH": path + os.environ["PATH"],
                "LC_ALL": "C.UTF-8",
                "DPKG_ROOT": str(self.root.base),
                "DPKG_ADMINDIR": str(self.root.admindir),
                "DPKG_MAINTSCRIPT_PACKAGE": "p",
            },
            capture_output=True,
            text=True,
            check=False,
        )

    def programs(self, **scripts: str) -> str:
        """A folder with these programs, to put before $PATH."""
        tmp = tempfile.TemporaryDirectory(prefix="caramos-originals-bin-")
        self.addCleanup(tmp.cleanup)
        for name, script in scripts.items():
            program = Path(tmp.name, name)
            program.write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
            program.chmod(0o755)
        return f"{tmp.name}:"

    def divert(self, *by: str, to: str = f"{CONF}.distrib") -> None:
        """Record a diversion of the file. No file moves."""
        self.sh('dpkg-divert --quiet --no-rename --divert "$@" --add ' + CONF, to, *by)

    def put_back(self, suffix: str, *known: str) -> str:
        return self.sh('caramos_put_back "$@"', CONF, "owner", suffix, *known)

    def line_back(self, now: str = GRUB_NOW, to_write: str = GRUB_BACK) -> str:
        return self.sh('caramos_line_back "$@"', GRUB, now, to_write)

    def test_line_back(self) -> None:
        nomodeset = ('GRUB_CMDLINE_LINUX=""', 'GRUB_CMDLINE_LINUX="nomodeset"')
        dual_boot = ("GRUB_TIMEOUT=0", "GRUB_TIMEOUT=10")
        for name, change, checksum in (
            # What ucf records of Mint 22.3's file, and the same for the file the installer leaves next to Windows.
            ("1.5.4", ("", ""), "2dd326fda84206926add7d39ebbf6c24"),
            ("dual boot", dual_boot, "b5a62cb14febe19b7194cbadb196d14e"),
            ("nomodeset", nomodeset, md5(grub_file(GRUB_BACK).replace(*nomodeset))),
        ):
            with self.subTest(name):
                self.root.write(GRUB, grub_file(GRUB_NOW).replace(*change))
                self.assertEqual(self.line_back(), f"original: put back one line of {GRUB}\n")
                self.assertEqual(md5((self.root.base / GRUB.lstrip("/")).read_bytes()), checksum)
                self.assert_nothing_beside(self.root, GRUB)

    def test_line_back_only_when_there_is_one(self) -> None:
        grub = self.root.base / GRUB.lstrip("/")
        for name, content in (
            ("none", grub_file('GRUB_DISTRIBUTOR="Lan"')),
            ("twice", f"{grub_file(GRUB_NOW)}{GRUB_NOW}\n"),
            ("longer", grub_file(f"{GRUB_NOW} # mine")),
            ("comment", grub_file(f"#{GRUB_NOW}")),
            ("already Mint's", grub_file(GRUB_BACK)),
            ("empty", ""),
        ):
            with self.subTest(name):
                self.root.write(GRUB, content)
                before = identity(grub)
                self.assertEqual((self.line_back(), self.root.read(GRUB), identity(grub)), ("", content, before))
        with self.subTest("link"):
            self.root.write("/etc/lan-grub", grub_file(GRUB_NOW))
            grub.unlink()
            grub.symlink_to("../lan-grub")
            self.assertEqual((self.line_back(), os.readlink(grub)), ("", "../lan-grub"))
            self.assertEqual(self.root.read("/etc/lan-grub"), grub_file(GRUB_NOW))
        with self.subTest("no file"):
            grub.unlink()
            self.assertEqual((self.line_back(), os.path.lexists(grub)), ("", False))

    def test_every_other_byte_stays(self) -> None:
        # A person's file can hold anything: no line end at the end, spaces, a \\r, bytes that are no UTF-8, a NUL.
        odd = b"a \t\r\n\n\\1 & /x/\n\xff\xfe\n\0\nK=caf\xe9"
        for now, to_write in (
            (b"K=old", b"K=\\1 & \\n / `x` $(y) ${z} 'q' \"r\" \\"),
            (b"-e [.*] ^\\$", b""),
        ):
            for before, after in ((odd + b"\n", b""), (b"", b"\n" + odd), (odd + b"\n", b"\n" + odd + b"\n")):
                with self.subTest(now=now, before=before, after=after):
                    self.root.write(GRUB, before + now + after)
                    self.line_back(now.decode(), to_write.decode())
                    self.assertEqual((self.root.base / GRUB.lstrip("/")).read_bytes(), before + to_write + after)

    def test_mode_and_owner_stay(self) -> None:
        for name, call, path, content in (
            ("original", f"caramos_put_back {CONF} owner - {sha256(OLD)}", CONF, OLD),
            ("line", "caramos_line_back /etc/default/grub A=1 A=2", GRUB, "A=1\n"),
        ):
            with self.subTest(name):
                self.root.write(path, content, mode=0o600)
                file = self.root.base / path.lstrip("/")
                code = f'chown 12:34 "$1"\n{call}\nstat -c "%a %u:%g" "$1"'
                printed = self.sh(code, str(file), command=("fakeroot", "--"))
                self.assertEqual(printed.splitlines()[-1], "600 12:34")
                self.assertNotEqual(self.root.read(path), content)

    def test_new_file_is_never_wider(self) -> None:
        # Its mode is there before the first byte. An umask would not do: a default ACL of the folder overrides it.
        self.root.write(GRUB, "A=1\n", mode=0o640)
        seen = Path(self.root.home, "mode")
        look = f"case $1 in [0-9]*) stat -L -c %a /proc/self/fd/3 3>&1 > {seen} ;; esac"
        self.sh(f"caramos_line_back {GRUB} A=1 A=2", path=self.programs(sed=f'{look}\nexec {shutil.which("sed")} "$@"'))
        self.assertEqual((seen.read_text(encoding="utf-8"), self.root.read(GRUB)), ("640\n", "A=2\n"))

    def test_diversion_of_somebody_else(self) -> None:
        # .distrib is the name dpkg-divert itself takes, so an administrator's diversion can have it too, or a file of
        # theirs without any diversion. What this package does not hold, it never touches.
        for name, by, to in (
            ("the administrator's", ("--local",), f"{CONF}.distrib"),
            ("the administrator's, to another name", ("--local",), f"{CONF}.mine"),
            ("another package's", ("--package", "other"), f"{CONF}.distrib"),
            ("none", (), ""),
        ):
            with self.subTest(name):
                (self.root.admindir / "diversions").unlink(missing_ok=True)
                if by:
                    self.divert(*by, to=to)
                for path in (f"{CONF}.distrib", f"{CONF}.distrib.caramos-new"):
                    self.root.write(path, MINE)
                self.assertEqual(self.put_back(".distrib"), "")
                for path in (f"{CONF}.distrib", f"{CONF}.distrib.caramos-new"):
                    self.assertEqual(self.root.read(path), MINE)

    def test_diverted_original_in_every_form(self) -> None:
        self.divert("--package", "p")
        diverted = f"{CONF}.distrib"
        file = self.root.base / diverted.lstrip("/")
        back = f"original: put back {CONF}\n"

        def edited() -> None:
            self.root.write(diverted, MINE)

        def link() -> None:
            self.root.write("/etc/lan.conf", MINE, mode=0o600)
            file.symlink_to("lan.conf")

        def dangling() -> None:
            file.symlink_to("/nowhere/x")

        def folder() -> None:
            file.mkdir()

        for make, printed in (
            (edited, back),
            (link, back),
            (dangling, back),
            (folder, f"original: kept user file {CONF}\n"),
        ):
            with self.subTest(make.__name__):
                make()
                self.assertEqual(self.put_back(".distrib"), printed)
                if make is folder:
                    self.assertTrue(file.is_dir())
                    continue
                self.assertFalse(file.is_symlink())
                self.assertEqual((self.root.read(diverted), file.stat().st_mode & 0o777), (MINT, 0o644))
                self.assertEqual(self.put_back(".distrib"), "")
                file.unlink()
        self.assertEqual(self.root.read("/etc/lan.conf"), MINE)
        # The file at the path itself is ours by then: never looked at.
        self.assertEqual(self.root.read(CONF), MINT)

    def test_diverted_original_that_cannot_be_read(self) -> None:
        # Nobody reads that file, so a disk that lost a part of it must not stop dpkg: the reference copy replaces it.
        self.divert("--package", "p")
        damaged = f'text=$(cat)\n[ "$text" != {MINE} ] || exit 1\nprintf %s "$text" | {shutil.which("md5sum")}'
        self.root.write(f"{CONF}.distrib", MINE)
        result = self.run_sh(f"caramos_put_back {CONF} owner .distrib", path=self.programs(md5sum=damaged))
        self.assertEqual((result.returncode, result.stdout), (0, f"original: put back {CONF}\n"), result.stderr)
        self.assertEqual(self.root.read(f"{CONF}.distrib"), MINT)

    def test_nothing_listed_nothing_changed(self) -> None:
        # The table has no row for the path: every content is a person's.
        self.root.write(CONF, OLD)
        self.assertEqual(self.put_back("-"), f"original: kept user file {CONF}\n")
        self.assertEqual(self.root.read(CONF), OLD)

    def test_old_temporary_file(self) -> None:
        # After a kill it can hold half a text, or be a link: never written through, never left there.
        for name, content, printed in (("changed", OLD, f"original: put back {CONF}\n"), ("unchanged", MINT, "")):
            with self.subTest(name):
                self.root.write(CONF, content)
                self.root.write("/etc/lan.conf", MINE)
                (self.root.base / "etc/o.conf.caramos-new").symlink_to("lan.conf")
                self.assertEqual(self.put_back("-", sha256(OLD)), printed)
                self.assertEqual((self.root.read(CONF), self.root.read("/etc/lan.conf")), (MINT, MINE))
                self.assert_nothing_beside(self.root)
        with self.subTest("line"):
            self.root.write(GRUB, f"{GRUB_NOW}\n")
            (self.root.base / "etc/default/grub.caramos-new").symlink_to("../lan.conf")
            self.line_back()
            self.assertEqual((self.root.read(GRUB), self.root.read("/etc/lan.conf")), (f"{GRUB_BACK}\n", MINE))

    def changes(self) -> list[tuple[str, str, str, str]]:
        """(file, content before, the call that changes it, content after)."""
        return [
            (CONF, OLD, f"caramos_put_back {CONF} owner - {sha256(OLD)}", MINT),
            (GRUB, "A=1\nB=1\n", f"caramos_line_back {GRUB} A=1 A=2", "A=2\nB=1\n"),
        ]

    def test_failed_step(self) -> None:
        # A full disk, a disk that breaks: the old file stays whole, the call fails, and nothing says "put back". Also
        # in a condition, where sh ignores `set -e` in the function and in all that it calls. The next try finishes.
        cp = shutil.which("cp")
        half = f'case $1 in --attributes-only) exec {cp} "$@" ;; esac\nfor to; do :; done\nprintf mi > "$to"\nexit 1'
        attributes = f'case $1 in --attributes-only) exit 1 ;; esac\nexec {cp} "$@"'
        # The copy is the only file with this text here.
        no_copy = f'text=$(cat)\n[ "$text" != {MINT} ] || exit 1\nprintf %s "$text" | {shutil.which("md5sum")}'
        copy = f"/{COPIES}/22.3{CONF}"
        for name, programs, files, unreadable in (
            ("file not read, md5", {"md5sum": "exit 1"}, (CONF,), CONF),
            ("file not read, sha256", {"sha256sum": "exit 1"}, (CONF,), CONF),
            ("copy not read", {"md5sum": no_copy}, (CONF,), copy),
            ("half a copy", {"cp": half}, (CONF,), ""),
            ("half a line", {"sed": "printf A=\nexit 1"}, (GRUB,), ""),
            (
                "no line to write",
                {"sed": f'case $1 in s*) exit 1 ;; esac\nexec {shutil.which("sed")} "$@"'},
                (GRUB,),
                "",
            ),
            ("file not read, grep", {"grep": "exit 2"}, (GRUB,), GRUB),
            ("attributes", {"cp": attributes}, (CONF, GRUB), ""),
            ("sync", {"sync": "exit 1"}, (CONF, GRUB), ""),
            ("rename", {"mv": "exit 1"}, (CONF, GRUB), ""),
        ):
            path = self.programs(**programs)
            for file, before, call, after in self.changes():
                if file not in files:
                    continue
                for code in (call, f"code=0\n{call} || code=$?\nexit $code", f"if {call}; then exit 0; fi\nexit 1"):
                    with self.subTest(name, file=file, code=code):
                        self.root.write(file, before)
                        result = self.run_sh(code, path=path)
                        self.assertEqual((result.returncode, result.stdout), (1, ""))
                        # md5sum and sha256sum do not say which file they could not read.
                        self.assertEqual(result.stderr, f"original: cannot read {unreadable}\n" if unreadable else "")
                        self.assertEqual(self.root.read(file), before)
                        self.sh(call)
                        self.assertEqual(self.root.read(file), after)
                        self.assert_nothing_beside(self.root, file)

    def test_file_that_a_person_made_fixed(self) -> None:
        # `chattr +i` or `+a`, on the file or its folder, or something mounted over the file: a rename cannot replace
        # it. Failing would stop apt at every try, until somebody finds out why.
        for file, before, call, _ in self.changes():
            on_disk = self.root.base / file.lstrip("/")
            lsattr = 'for f; do case $f in {}) echo "----{}----e--- $f" ;; /*) echo "---------e--- $f" ;; esac; done'
            for name, programs in (
                ("chattr +i", {"lsattr": lsattr.format(on_disk, "i")}),
                ("chattr +a", {"lsattr": lsattr.format(on_disk, "a")}),
                ("chattr +i on the folder", {"lsattr": lsattr.format(f"{on_disk.parent}/.", "i")}),
                ("mounted", {"mountpoint": f'for f; do :; done\n[ "$f" = {on_disk} ]'}),
            ):
                with self.subTest(name, file=file):
                    self.root.write(file, before)
                    unchanged = identity(on_disk)
                    printed = self.sh(call, path=self.programs(**programs))
                    self.assertEqual(printed, f"original: kept user file {file}\n")
                    self.assertEqual(identity(on_disk), unchanged)
                    self.assert_nothing_beside(self.root, file)


if __name__ == "__main__":
    unittest.main()
