"""lib/adopt.sh: a file that CaramOS wrote into /etc before it had packages becomes the package's (TC-MS-01..06, design
4.5). A file that a person made or changed stays, and dpkg asks nothing about any other.

AdoptTests installs packages made by the real tools/maintscripts.py; FunctionTests calls the functions by themselves in
a fake root, for the contents and the failures that would need a package each.
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from collections.abc import Iterable
from pathlib import Path

from fakepkg import LIB, PACKAGE_DIR, composed_deb, failpoints, maintscripts, make_deb
from harness import KILLED, FakeRoot, debs, require_tools

CONF, TAKEN, THEIRS = "/etc/t.conf", "/etc/taken.conf", "/etc/theirs.conf"
# What CaramOS wrote there, what the package ships in its versions 1 and 2, and a person's content.
OLD, NEW, NEW_2, MINE = "old\n", "new\n", "new 2\n", "mine\n"
KEYS = "/etc/dconf/db/local.d/01-shortcuts"
SKEL = "/etc/skel/Desktop/nemo.desktop"
SET_ASIDE = "/var/lib/caramos/set-aside"
# More than any call here has commands: a sweep over kill_at that gets there has gone wrong.
SWEEP_END = 40
TAKEOVER_PATHS = PACKAGE_DIR.parents[1] / "docs/caramos-1.7-packages/research/takeover-paths.txt"
# caramos-ota's put_back(), which gives a set-aside file a copy under its own name at a start after a cut.
OTA_LIBRARY = PACKAGE_DIR.parent / "caramos-ota/usr/lib/python3/dist-packages"


def sha256(content: str) -> str:
    return hashlib.sha256(content.encode()).hexdigest()


# What the postinst of a package calls that ships NEW at CONF.
TAKEN_OVER = f"caramos_adopt_postinst {CONF} {sha256(NEW)}"


def keyfile(value: str) -> str:
    return f"[a]\nkey='{value}'\n"


def identity(path: Path) -> tuple[int, int, int]:
    """Changes with every write to the file or link, its mode, or another one at its place; not when it is read."""
    stat = path.lstat()
    return stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns


def said(result: subprocess.CompletedProcess[str]) -> list[str]:
    """The lines of the log that lib/adopt.sh wrote."""
    return [line for line in result.stdout.splitlines() if line.startswith("adopt: ")]


def without_history(packages: Iterable[Path], listed: set[str], known: set[str]) -> list[str]:
    """The files that the packages ship in /etc at a listed path of which no old content is known."""
    missing = []
    for deb in packages:
        content = subprocess.run(["dpkg-deb", "--fsys-tarfile", str(deb)], capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(content)) as archive:
            files = ["/" + member.name.removeprefix("./") for member in archive if member.isreg()]
        missing += [path for path in files if path.startswith("/etc/") and path in listed and path not in known]
    return sorted(missing)


class RootCase(unittest.TestCase):
    """A fake root for each test, and a folder for the .debs of the class."""

    @classmethod
    def setUpClass(cls) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-adopt-debs-")
        cls.addClassCleanup(tmp.cleanup)
        cls.debs = Path(tmp.name)

    def new_root(self, *, traced: bool = False) -> FakeRoot:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-adopt-root-")
        self.addCleanup(tmp.cleanup)
        root = FakeRoot(Path(tmp.name), traced=traced)
        self.addCleanup(root.close)
        # The preinst refuses a machine that is no Linux Mint of the package's editions (caramos_edition_guard). An
        # installed mint-info-cinnamon without files tells the edition and leaves nothing in root.leftovers().
        with (root.admindir / "status").open("a", encoding="utf-8") as status:
            status.write(
                "Package: mint-info-cinnamon\nStatus: install ok installed\nMaintainer: test <test@example.org>\n"
                "Architecture: all\nVersion: 1\nDescription: fake\n\n"
            )
        return root

    def assert_succeeded(self, result: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def beside(self, root: FakeRoot, path: str = CONF) -> dict[str, str]:
        """What lies next to the file under its name and an ending: ending -> content."""
        target = root.base / path.lstrip("/")
        files = target.parent.glob(f"{target.name}.*")
        return {file.name.removeprefix(target.name): file.read_text(encoding="utf-8") for file in files}

    def mode(self, root: FakeRoot, path: str = CONF) -> int:
        return (root.base / path.lstrip("/")).stat().st_mode & 0o7777


class AdoptTests(RootCase):
    """Packages that dpkg installs."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.ours_1 = cls.ours({CONF: NEW})
        cls.ours_2 = cls.ours({CONF: NEW_2}, version="2")
        cls.without_file = cls.ours({"/usr/share/caramos/x": "x"}, version="0")
        cls.ours_none = cls.ours({}, version="3")
        cls.mover = cls.ours({CONF: NEW_2}, name="mover", version="3", known=(OLD, NEW))
        cls.keys_1, cls.keys_2, cls.keys_3 = (
            cls.ours({KEYS: keyfile(f"package {version}")}, name="keys", version=version) for version in "123"
        )

    @classmethod
    def ours(
        cls, files: dict[str, str], *, name: str = "p", version: str = "1", known: tuple[str, ...] = (OLD,)
    ) -> Path:
        """A package of ours; `known` is what the table says that CaramOS wrote to CONF and SKEL."""
        checksums = {path: [sha256(content) for content in known] for path in (CONF, SKEL)}
        return composed_deb(cls.debs, name, files, version=version, checksums=checksums)

    @classmethod
    def that_fails(cls, deb: Path) -> Path:
        built = cls.debs / f"{deb.stem}-failpoints.deb"
        return built if built.exists() else failpoints(deb, cls.debs)

    def install(
        self, root: FakeRoot, deb: Path, options: tuple[str, ...] = FakeRoot.UNATTENDED
    ) -> subprocess.CompletedProcess[str]:
        """As an update that nobody watches does it. Without the options dpkg asks, and fails: its stdin is closed."""
        result = root.dpkg(*options, "--install", str(deb))
        self.assert_succeeded(result)
        return result

    def test_ms01_unowned_file_outside_etc(self) -> None:
        root = self.new_root(traced=True)
        root.write("/usr/share/caramos/x", "x")
        self.assertEqual(said(self.install(root, self.without_file)), [])
        self.assertEqual((root.status("p"), root.read("/usr/share/caramos/x")), ("ii", "x"))
        command = ["dpkg-query", f"--admindir={root.admindir}", "-S", "/usr/share/caramos/x"]
        owner = subprocess.run(command, capture_output=True, text=True, check=True).stdout
        self.assertEqual(owner, "p: /usr/share/caramos/x\n")

    def test_ms02_known_checksum(self) -> None:
        for options in (FakeRoot.UNATTENDED, ()):
            with self.subTest(options=options):
                root = self.new_root(traced=True)
                root.write(CONF, OLD)
                result = self.install(root, self.ours_1, options)
                self.assertEqual(said(result), [f"adopt: took over {CONF}"])
                self.assertNotIn("*** t.conf", result.stdout)
                self.assertEqual((root.status("p"), root.read(CONF), self.beside(root)), ("ii", NEW, {}))
                # It is an ordinary configuration file of the package from now on.
                result = self.install(root, self.ours_2, options)
                self.assertEqual((said(result), root.read(CONF), self.beside(root)), ([], NEW_2, {}))

    def test_content_that_the_package_ships(self) -> None:
        root = self.new_root()
        root.write(CONF, NEW)
        self.assertEqual(said(root.install(self.ours_1)), [f"adopt: took over {CONF}"])
        self.assertEqual((root.read(CONF), self.beside(root)), (NEW, {}))

    def test_ms03_user_file(self) -> None:
        root = self.new_root(traced=True)
        root.write(CONF, MINE, mode=0o600)
        self.assertEqual(said(self.install(root, self.ours_1)), [f"adopt: kept user file {CONF}"])
        self.assertEqual((root.read(CONF), self.beside(root)), (MINE, {".dpkg-dist": NEW}))
        self.assertEqual(said(self.install(root, self.ours_2)), [])
        self.assertEqual((root.read(CONF), self.beside(root)), (MINE, {".dpkg-dist": NEW_2}))
        self.assertEqual(self.mode(root), 0o600)

    def test_ms03_path_without_history(self) -> None:
        root = self.new_root()
        root.write(CONF, OLD)
        deb = self.ours({CONF: NEW}, name="new-here", known=())
        self.assertEqual(said(self.install(root, deb)), [f"adopt: kept user file {CONF}"])
        self.assertEqual((root.read(CONF), self.beside(root)), (OLD, {".dpkg-dist": NEW}))

    def test_user_file_is_the_only_question(self) -> None:
        # What test_ms02_known_checksum would see if the old file were still in dpkg's way.
        root = self.new_root()
        root.write(CONF, MINE)
        result = root.dpkg("--install", str(self.ours_1))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("conffile prompt", result.stderr)
        self.assertEqual(root.read(CONF), MINE)

    def test_ms04_fail_at_preinst(self) -> None:
        root = self.new_root(traced=True)
        root.write(CONF, OLD)
        result = root.dpkg("--install", str(self.that_fails(self.ours_1)), fail_at="preinst")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(said(result), [f"adopt: took over {CONF}", f"adopt: put back {CONF}"])
        self.assertEqual((root.read(CONF), self.beside(root)), (OLD, {}))

    def test_ms05_fail_at_unpack(self) -> None:
        root = self.new_root(traced=True)
        root.write(CONF, OLD)
        result = root.dpkg("--install", str(self.that_fails(self.ours_1)), fail_at="unpack")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(said(result), [f"adopt: took over {CONF}", f"adopt: put back {CONF}"])
        self.assertEqual((root.read(CONF), self.beside(root)), (OLD, {}))
        self.assert_succeeded(root.dpkg("--configure", "-a"))
        root.install(self.ours_1)
        self.assertEqual((root.status("p"), root.read(CONF), self.beside(root)), ("ii", NEW, {}))

    def test_ms06_fail_at_postinst(self) -> None:
        root = self.new_root(traced=True)
        root.write(CONF, OLD)
        result = root.dpkg("--install", str(self.that_fails(self.ours_1)), fail_at="postinst")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((root.status("p"), root.read(CONF)), ("iF", NEW))
        self.assert_succeeded(root.dpkg("--configure", "-a"))
        self.assertEqual((root.status("p"), root.read(CONF), self.beside(root)), ("ii", NEW, {}))

    def test_killed_after_preinst(self) -> None:
        root = self.new_root()
        root.write(CONF, OLD)
        result = root.dpkg("--install", str(self.that_fails(self.ours_1)), fail_at="kill")
        self.assertEqual(result.returncode, KILLED)
        self.assertEqual(self.beside(root), {".caramos-adopt": OLD})
        self.assert_succeeded(root.dpkg("--configure", "-a"))
        self.assertEqual(self.beside(root), {".caramos-adopt": OLD})
        root.install(self.ours_1)
        self.assertEqual((root.status("p"), root.read(CONF), self.beside(root)), ("ii", NEW, {}))

    def test_file_written_after_a_kill(self) -> None:
        # Whoever finds the file gone after a power cut may write it again. That one is theirs, with its rights: the
        # old one was open to everybody.
        root = self.new_root()
        root.write(CONF, OLD)
        deb = self.that_fails(self.ours_1)
        self.assertEqual(root.dpkg("--install", str(deb), fail_at="kill").returncode, KILLED)
        root.write(CONF, MINE, mode=0o600)
        self.assertEqual(said(self.install(root, deb)), [f"adopt: kept user file {CONF}"])
        self.assertEqual((root.read(CONF), self.mode(root)), (MINE, 0o600))
        self.assertEqual(self.beside(root), {".dpkg-dist": NEW})

    def test_removed_before_configure(self) -> None:
        root = self.new_root()
        root.write(CONF, OLD)
        self.assert_succeeded(root.dpkg("--unpack", str(self.ours_1)))
        self.assertEqual(said(root.dpkg("--remove", "p")), [f"adopt: put back {CONF}"])
        self.assertEqual(root.read(CONF), OLD)
        # dpkg has the file on its list by now, but knows no content of it yet: the next install takes it over again,
        # and asks nothing.
        self.assertEqual(said(root.install(self.ours_1)), [f"adopt: took over {CONF}"])
        self.assertEqual((root.read(CONF), self.beside(root)), (NEW, {}))

    def test_removal_killed_before_configure(self) -> None:
        deb = self.that_fails(self.ours_1)
        for kill_at in range(1, SWEEP_END):
            with self.subTest(kill_at=kill_at):
                root = self.new_root()
                root.write(CONF, OLD)
                self.assert_succeeded(root.dpkg("--unpack", str(deb)))
                result = root.dpkg("--remove", "p", kill_at=kill_at)
                self.assertIn(OLD, [root.read(CONF)] if (root.base / CONF[1:]).exists() else self.beside(root).values())
                root.install(self.ours_1)
                self.assertEqual((root.status("p"), root.read(CONF), self.beside(root)), ("ii", NEW, {}))
            if result.returncode != KILLED:
                self.assert_succeeded(result)
                break
        self.assertIn(kill_at, range(2, SWEEP_END - 1))

    def test_next_version_fails_before_configure(self) -> None:
        # Version 1 is unpacked when version 2 fails: dpkg has thrown version 1's file away by then, and configures the
        # package without it. The old file is there until the next version takes it over, and nobody is asked.
        root = self.new_root()
        root.write(CONF, OLD)
        self.assert_succeeded(root.dpkg("--unpack", str(self.that_fails(self.ours_1))))
        result = root.dpkg("--install", str(self.that_fails(self.ours_2)), fail_at="unpack")
        self.assertNotEqual(result.returncode, 0)
        self.assert_succeeded(root.dpkg("--configure", "-a"))
        self.assertEqual((root.status("p"), root.read(CONF), self.beside(root)), ("ii", OLD, {}))
        self.assertEqual(said(root.install(self.ours_2)), [f"adopt: took over {CONF}"])
        self.assertEqual((root.status("p"), root.read(CONF), self.beside(root)), ("ii", NEW_2, {}))

    def test_upgrade_that_adds_the_file(self) -> None:
        root = self.new_root(traced=True)
        root.install(self.without_file)
        root.write(CONF, OLD)
        self.assertEqual(said(root.install(self.ours_1)), [f"adopt: took over {CONF}"])
        self.assertEqual((root.status("p"), root.read(CONF), self.beside(root)), ("ii", NEW, {}))

    def test_upgrade_that_adds_the_file_fails(self) -> None:
        root = self.new_root()
        root.install(self.that_fails(self.without_file))
        root.write(CONF, OLD)
        result = root.dpkg("--install", str(self.that_fails(self.ours_1)), fail_at="unpack")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(said(result), [f"adopt: took over {CONF}", f"adopt: put back {CONF}"])
        self.assertEqual((root.status("p"), root.read(CONF), self.beside(root)), ("ii", OLD, {}))

    def test_reinstall_after_remove(self) -> None:
        root = self.new_root()
        root.install(self.ours_1)
        self.assertEqual(said(root.dpkg("--remove", "p")), [])
        self.assertEqual((root.status("p"), root.read(CONF)), ("rc", NEW))
        self.assertEqual(said(root.install(self.ours_2)), [])
        self.assertEqual((root.read(CONF), self.beside(root)), (NEW_2, {}))

    def test_file_moves_between_packages(self) -> None:
        # dpkg compares the file with the record of the package that had it. If it were gone, dpkg would take it for
        # deleted by a person, and ask, although the table knows the content by then.
        kept = [f"adopt: kept user file {CONF}"]
        for content, after, beside, lines in ((NEW, NEW_2, {}, []), (MINE, MINE, {".dpkg-dist": NEW_2}, kept)):
            with self.subTest(content):
                root = self.new_root()
                root.install(self.ours_1)
                root.write(CONF, content)
                self.install(root, self.ours_none)
                options = () if content == NEW else FakeRoot.UNATTENDED
                self.assertEqual(said(self.install(root, self.mover, options)), lines)
                self.assertEqual((root.status("mover"), root.read(CONF)), ("ii", after))
                self.assertEqual(self.beside(root), beside)

    def test_record_of_a_removed_package(self) -> None:
        # dpkg compares the file with what the removed package had there: it stays, although the table knows it, and
        # without the options dpkg would ask. The log says at least which file it is about.
        root = self.new_root()
        root.install(make_deb(self.debs, "foreign", {CONF: "foreign\n"}))
        self.assert_succeeded(root.dpkg("--remove", "foreign"))
        self.assertEqual(root.status("foreign"), "rc")
        root.write(CONF, OLD)
        self.assertEqual(said(self.install(root, self.ours_1)), [f"adopt: kept user file {CONF}"])
        self.assertEqual((root.read(CONF), self.beside(root)), (OLD, {".dpkg-dist": NEW}))
        # From now on dpkg has a record of ours.
        self.assertEqual(said(self.install(root, self.ours_2)), [])

    def test_symlink_left_alone(self) -> None:
        # Even when the text behind it is one of CaramOS's: a person made the link.
        root = self.new_root(traced=True)
        root.write("/etc/other", OLD)
        conf = root.base / CONF.lstrip("/")
        conf.symlink_to("/etc/other")
        self.assertEqual(said(self.install(root, self.ours_1)), [f"adopt: kept user file {CONF}"])
        self.assertEqual((os.readlink(conf), root.read("/etc/other")), ("/etc/other", OLD))
        self.assertNotIn(".caramos-adopt", self.beside(root))

    def test_diverted_by_the_administrator(self) -> None:
        # The package's file goes to another name, so the one that stood here comes back.
        root = self.new_root()
        root.write(CONF, OLD, mode=0o600)
        command = ["fakeroot", "dpkg-divert", "--quiet", "--local", "--no-rename", "--divert", f"{CONF}.pkg"]
        environment = root.env() | {"DPKG_ROOT": str(root.base), "DPKG_ADMINDIR": str(root.admindir)}
        subprocess.run([*command, "--add", CONF], env=environment, check=True)
        self.assertEqual(said(root.install(self.ours_1)), [f"adopt: took over {CONF}", f"adopt: put back {CONF}"])
        self.assertEqual((root.read(CONF), self.mode(root), self.beside(root)), (OLD, 0o600, {".pkg": NEW}))

    def test_rights_stay(self) -> None:
        # `chmod 600`, or 000, on an autostart entry switches it off for everybody. dpkg gives the next version of a
        # configuration file the rights of the installed one; it cannot when the file is out of its sight.
        for mode in (0o600, 0o755):
            with self.subTest(oct(mode)):
                root = self.new_root(traced=True)
                root.write(CONF, OLD, mode=mode)
                self.assertEqual(said(root.install(self.ours_1)), [f"adopt: took over {CONF}"])
                self.assertEqual((root.read(CONF), self.mode(root), self.beside(root)), (NEW, mode, {}))

    def dconf(self, root: FakeRoot) -> str:
        """The value in force: what `dconf update` makes of the folder."""
        require_tools("dconf")
        database, profile = self.debs / "database", self.debs / "profile"
        subprocess.run(["dconf", "compile", database, (root.base / KEYS.lstrip("/")).parent], check=True)
        profile.write_text(f"file-db:{database}\n", encoding="utf-8")
        environment = os.environ | {"DCONF_PROFILE": str(profile)}
        command = ["dconf", "read", "/a/key"]
        return subprocess.run(command, env=environment, capture_output=True, text=True, check=True).stdout.strip("'\n")

    def test_dconf_edit_stays_in_force(self) -> None:
        root = self.new_root(traced=True)
        self.install(root, self.keys_1)
        self.assertEqual(self.dconf(root), "package 1")
        root.write(KEYS, keyfile("mine"))
        self.assertEqual(said(self.install(root, self.keys_2)), [f"adopt: set aside {KEYS}.dpkg-dist"])
        self.assertEqual((self.dconf(root), self.beside(root, KEYS)), ("mine", {}))
        self.assertEqual(root.read(f"{SET_ASIDE}{KEYS}.dpkg-dist"), keyfile("package 2"))
        # Whoever answers dpkg's question with "the package's version" gets that one.
        root.write(KEYS, keyfile("mine again"), mode=0o600)
        result = self.install(root, self.keys_3, ("--force-confnew",))
        self.assertEqual(said(result), [f"adopt: set aside {KEYS}.dpkg-old"])
        self.assertEqual((self.dconf(root), self.beside(root, KEYS)), ("package 3", {}))
        self.assertEqual(root.read(f"{SET_ASIDE}{KEYS}.dpkg-old"), keyfile("mine again"))
        # A person's: nobody but root gets there, whatever the rights of the file and its folder were.
        self.assertEqual((self.mode(root, SET_ASIDE), self.mode(root, "/var/lib/caramos")), (0o700, 0o755))
        self.assertEqual(self.mode(root, f"{SET_ASIDE}{KEYS}.dpkg-old"), 0o600)
        self.assert_succeeded(root.dpkg("--remove", "keys"))
        self.assertEqual(root.read(f"{SET_ASIDE}{KEYS}.dpkg-old"), keyfile("mine again"))
        root.purge("keys")
        self.assertEqual(root.leftovers(), [])

    def test_dconf_link_stays_in_force(self) -> None:
        # dpkg never installs the file behind a link: its .dpkg-new stays in the folder, where dconf reads it.
        root = self.new_root()
        root.write("/srv/keys", keyfile("mine"))
        keys = root.base / KEYS.lstrip("/")
        keys.parent.mkdir(parents=True)
        keys.symlink_to("../../../../srv/keys")
        result = self.install(root, self.keys_1)
        self.assertEqual(said(result), [f"adopt: kept user file {KEYS}", f"adopt: set aside {KEYS}.dpkg-new"])
        self.assertEqual((self.dconf(root), self.beside(root, KEYS)), ("mine", {}))
        self.assertEqual(root.read("/srv/keys"), keyfile("mine"))
        self.assertEqual(root.read(f"{SET_ASIDE}{KEYS}.dpkg-new"), keyfile("package 1"))

    def new_account(self, root: FakeRoot) -> dict[str, str]:
        """What `useradd -m`, which the Users window of Cinnamon calls, puts into a new home: path -> content."""
        for name in ("passwd", "group"):
            root.write(f"/etc/{name}", "")
        (root.base / "home").mkdir(exist_ok=True)
        command = ["fakeroot", "/usr/sbin/useradd", "--prefix", root.base, "--no-log-init", "--create-home"]
        subprocess.run([*command, "--skel", root.base / "etc/skel", "lan"], check=True)
        home = root.base / "home/lan"
        files = {path.relative_to(home).as_posix(): path.read_text(encoding="utf-8") for path in home.rglob("*.*")}
        shutil.rmtree(home)
        return files

    def test_new_account_gets_no_second_version(self) -> None:
        # useradd copies every file of the skeleton, whatever its ending.
        launcher = SKEL.removeprefix("/etc/skel/")
        ours_1, ours_2, ours_3 = (
            self.ours({SKEL: f"package {version}\n"}, name="skel", version=version) for version in "123"
        )
        root = self.new_root()
        root.write(SKEL, MINE)
        lines = [f"adopt: kept user file {SKEL}", f"adopt: set aside {SKEL}.dpkg-dist"]
        self.assertEqual(said(self.install(root, ours_1)), lines)
        self.assertEqual(self.new_account(root), {launcher: MINE})
        self.assertEqual(root.read(f"{SET_ASIDE}{SKEL}.dpkg-dist"), "package 1\n")
        result = self.install(root, ours_2, ("--force-confnew",))
        self.assertEqual(said(result), [f"adopt: set aside {SKEL}.dpkg-old"])
        self.assertEqual(self.new_account(root), {launcher: "package 2\n"})
        self.assertEqual(root.read(f"{SET_ASIDE}{SKEL}.dpkg-old"), MINE)
        # A link: dpkg leaves its .dpkg-new. It has a record by now, so there is no other line.
        on_disk = root.base / SKEL[1:]
        root.write("/etc/lan.desktop", MINE)
        on_disk.unlink()
        on_disk.symlink_to("../../lan.desktop")
        self.assertEqual(said(self.install(root, ours_3)), [f"adopt: set aside {SKEL}.dpkg-new"])
        self.assertEqual([path.name for path in on_disk.parent.iterdir()], [on_disk.name])
        for name in ("etc/passwd", "etc/passwd-", "etc/group", "etc/lan.desktop", SKEL[1:]):
            (root.base / name).unlink(missing_ok=True)
        (root.base / "home").rmdir()
        root.purge("skel")
        self.assertEqual(root.leftovers(), [])

    def test_purge_leaves_nothing(self) -> None:
        for content in (None, OLD, MINE):
            with self.subTest(content):
                root = self.new_root(traced=True)
                if content is not None:
                    root.write(CONF, content)
                self.install(root, self.ours_1)
                root.purge("p")
                self.assertEqual((root.status("p"), root.leftovers()), ("", []))

    def test_purge_keeps_what_others_set_aside(self) -> None:
        root = self.new_root()
        self.install(root, self.keys_1)
        root.write(KEYS, keyfile("mine"))
        self.install(root, self.keys_2)
        other = f"{SET_ASIDE}/etc/dconf/db/local.d/02-other.dpkg-dist"
        root.write(other, "other")
        root.purge("keys")
        left = [path for path in root.leftovers() if (root.base / path).is_file()]
        self.assertEqual(left, [other.lstrip("/")])

    def test_killed_anywhere(self) -> None:
        # Every moment of an install, first or as an update: the old file is whole or replaced, a person's stay as they
        # are, and the next install ends as if nothing had happened.
        mine = "/etc/mine.conf"
        profile = "/etc/skel/.config/fcitx5/profile"
        files = {CONF: NEW, mine: NEW, KEYS: keyfile("package 1"), SKEL: NEW, profile: NEW}
        before = self.that_fails(self.ours({"/usr/share/caramos/x": "x"}, name="cut", version="0"))
        deb = self.that_fails(self.ours(files, name="cut"))
        for update in (False, True):
            for kill_at in range(1, SWEEP_END):
                with self.subTest(update=update, kill_at=kill_at):
                    root = self.new_root()
                    if update:
                        root.install(before)
                    root.write(CONF, OLD, mode=0o600)
                    root.write(mine, MINE, mode=0o640)
                    root.write(KEYS, keyfile("mine"))
                    root.write(SKEL, OLD)
                    root.write(profile, MINE)
                    result = root.dpkg(*FakeRoot.UNATTENDED, "--install", str(deb), kill_at=kill_at)
                    there = [path for path in (CONF, f"{CONF}.caramos-adopt") if (root.base / path[1:]).exists()]
                    self.assertTrue(there)
                    self.assertLessEqual({root.read(path) for path in there}, {OLD, NEW})
                    self.assertEqual((root.read(mine), root.read(KEYS)), (MINE, keyfile("mine")))
                    if result.returncode == KILLED:
                        self.assert_succeeded(root.dpkg(*FakeRoot.UNATTENDED, "--configure", "-a"))
                        self.install(root, deb)
                    self.assertEqual((root.status("cut"), root.read(CONF), self.mode(root)), ("ii", NEW, 0o600))
                    self.assertEqual((root.read(mine), self.mode(root, mine)), (MINE, 0o640))
                    self.assertEqual((self.beside(root), self.beside(root, mine)), ({}, {".dpkg-dist": NEW}))
                    self.assertEqual((self.dconf(root), self.beside(root, KEYS)), ("mine", {}))
                    skeleton = [path for path in (root.base / "etc/skel").rglob("*") if path.is_file()]
                    texts = {f"/{path.relative_to(root.base)}": path.read_text(encoding="utf-8") for path in skeleton}
                    self.assertEqual(texts, {SKEL: NEW, profile: MINE})
                    root.purge("cut")
                    self.assertEqual(root.leftovers(), [])
                if result.returncode != KILLED:
                    self.assert_succeeded(result)
                    break
            self.assertIn(kill_at, range(6, SWEEP_END - 1))

    def test_person_s_old_version_survives_a_kill(self) -> None:
        # Whoever takes the package's version may still want the lines of the own one.
        keys_1, keys_2 = map(self.that_fails, (self.keys_1, self.keys_2))
        names = (KEYS, f"{KEYS}.dpkg-old", f"{SET_ASIDE}{KEYS}.dpkg-old")
        for kill_at in range(1, SWEEP_END):
            with self.subTest(kill_at=kill_at):
                root = self.new_root()
                self.install(root, keys_1)
                root.write(KEYS, keyfile("mine"), mode=0o600)
                result = root.dpkg("--force-confnew", "--install", str(keys_2), kill_at=kill_at)
                there = [path for path in names if (root.base / path[1:]).exists()]
                self.assertIn(keyfile("mine"), [root.read(path) for path in there])
                self.assertEqual({self.mode(root, path) for path in there}, {0o600})
                self.assert_succeeded(root.dpkg("--configure", "-a"))
                self.assertEqual((self.dconf(root), self.beside(root, KEYS)), ("package 2", {}))
                self.assertEqual(root.read(names[-1]), keyfile("mine"))
            if result.returncode != KILLED:
                self.assert_succeeded(result)
                break
        self.assertIn(kill_at, range(3, SWEEP_END - 1))

    def test_purge_killed_anywhere(self) -> None:
        keys_1, keys_2 = map(self.that_fails, (self.keys_1, self.keys_2))
        for kill_at in range(1, SWEEP_END):
            with self.subTest(kill_at=kill_at):
                root = self.new_root()
                self.install(root, keys_1)
                root.write(KEYS, keyfile("mine"))
                self.install(root, keys_2)
                result = root.dpkg("--purge", "keys", kill_at=kill_at)
                if result.returncode == KILLED:
                    root.purge("keys")
                self.assertEqual((root.status("keys"), root.leftovers()), ("", []))
            if result.returncode != KILLED:
                self.assert_succeeded(result)
                break
        self.assertIn(kill_at, range(3, SWEEP_END - 1))

    def test_every_taken_over_file_has_history(self) -> None:
        # A file that a package ships at a path where CaramOS wrote before would stay as it was on every old machine if
        # the table did not know what CaramOS wrote.
        lines = [line.split("#", 1)[0].strip() for line in TAKEOVER_PATHS.read_text(encoding="utf-8").splitlines()]
        listed = set(filter(None, lines))
        table = (PACKAGE_DIR / maintscripts.CHECKSUMS).read_text(encoding="utf-8").splitlines()
        known = {line.split("\t")[0] for line in table if not line.startswith("#")}
        fake = make_deb(self.debs, "fake", {"/etc/a b": "", "/etc/b": "", "/etc/c": "", "/usr/d": "", "/etc/l": ("b",)})
        self.assertEqual(without_history([fake], {"/etc/a b", "/etc/b", "/usr/d", "/etc/l"}, {"/etc/b"}), ["/etc/a b"])
        self.assertIn("/etc/dconf/profile/user", listed)
        self.assertEqual(without_history(debs(), listed, known), [])


class PutBackTests(RootCase):
    """A cut left a package unpacked and its old files at .caramos-adopt only; caramos-ota's put_back() gave each a copy
    under its own name before the login screen (plan 4b Task 4). The package's own file takes the place of a copy
    that nobody changed, and a person's edit of it stays."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        known = {CONF: [sha256(OLD)], KEYS: [sha256(keyfile("old"))]}
        cls.debs_of = {
            CONF: composed_deb(cls.debs, "p", {CONF: NEW}, checksums=known),
            KEYS: composed_deb(cls.debs, "keys", {KEYS: keyfile("package 1")}, checksums=known),
        }
        cls.old = {CONF: OLD, KEYS: keyfile("old")}
        cls.new = {CONF: NEW, KEYS: keyfile("package 1")}
        if str(OTA_LIBRARY) not in sys.path:
            sys.path.insert(0, str(OTA_LIBRARY))
        from caramos_ota import unfinished

        cls.put_back = staticmethod(unfinished.put_back)

    def cut(self, path: str, how: str) -> tuple[FakeRoot, str]:
        """The package of `path` cut `how`, then put_back(); returns the root and the package's name."""
        root = self.new_root()
        root.write(path, self.old[path], mode=0o640)
        deb = self.debs_of[path]
        package = "keys" if path == KEYS else "p"
        if how == "unpacked":
            self.assert_succeeded(root.dpkg("--unpack", str(deb)))
            self.assertEqual(root.status(package), "iU")
        else:
            deb = self.that_fails(deb)
            self.assertEqual(root.dpkg("--install", str(deb), fail_at="kill").returncode, KILLED)
            self.assertEqual(root.status(package), "iHR")
        self.assertFalse((root.base / path.lstrip("/")).exists())
        self.assertEqual(self.beside(root, path).get(".caramos-adopt"), self.old[path])
        self.assertEqual(self.put_back(root.base), [path])
        self.assertEqual((root.read(path), self.mode(root, path)), (self.old[path], 0o640))
        return root, package

    def that_fails(self, deb: Path) -> Path:
        built = self.debs / f"{deb.stem}-failpoints.deb"
        return built if built.exists() else failpoints(deb, self.debs)

    def finish(self, root: FakeRoot, path: str, how: str) -> None:
        """What the next apt run does: configure the unpacked package, or install the half-installed one again."""
        if how == "unpacked":
            self.assert_succeeded(root.dpkg(*FakeRoot.UNATTENDED, "--configure", "-a"))
        else:
            self.assert_succeeded(root.dpkg(*FakeRoot.UNATTENDED, "--install", str(self.debs_of[path])))

    def test_a_copy_that_was_put_back_gives_way(self) -> None:
        for path in (CONF, KEYS):
            for how in ("unpacked", "half-installed"):
                with self.subTest(path=path, how=how):
                    root, package = self.cut(path, how)
                    self.finish(root, path, how)
                    self.assertEqual(root.status(package), "ii")
                    self.assertEqual((root.read(path), self.beside(root, path)), (self.new[path], {}))
                    # The rights of the old file, as for every file that the adoption takes over.
                    self.assertEqual(self.mode(root, path), 0o640)
                    self.assertFalse((root.base / SET_ASIDE.lstrip("/")).exists())
                    verify = root.dpkg("--verify", package)
                    self.assertEqual((verify.returncode, verify.stdout, verify.stderr), (0, "", ""))

    def test_a_copy_that_a_person_edited_stays(self) -> None:
        for path in (CONF, KEYS):
            for how in ("unpacked", "half-installed"):
                with self.subTest(path=path, how=how):
                    root, package = self.cut(path, how)
                    mine = keyfile("mine") if path == KEYS else MINE
                    root.write(path, mine, mode=0o600)
                    self.finish(root, path, how)
                    self.assertEqual(root.status(package), "ii")
                    self.assertEqual((root.read(path), self.mode(root, path)), (mine, 0o600))
                    if path == KEYS:
                        # Next to it dconf would read it: it goes where only root looks.
                        self.assertEqual(self.beside(root, path), {})
                        self.assertEqual(root.read(f"{SET_ASIDE}{path}.dpkg-dist"), self.new[path])
                    else:
                        self.assertEqual(self.beside(root, path), {".dpkg-dist": self.new[path]})
                        self.assertFalse((root.base / SET_ASIDE.lstrip("/")).exists())

    def test_rights_that_a_person_gave_the_copy_stay(self) -> None:
        # chmod 600 switches a login entry off. The content is the package's all the same, as dpkg does it.
        for path in (CONF, KEYS):
            for how in ("unpacked", "half-installed"):
                with self.subTest(path=path, how=how):
                    root, package = self.cut(path, how)
                    (root.base / path.lstrip("/")).chmod(0o600)
                    self.finish(root, path, how)
                    self.assertEqual(root.status(package), "ii")
                    self.assertEqual((root.read(path), self.mode(root, path)), (self.new[path], 0o600))
                    self.assertEqual(self.beside(root, path), {})

    def test_a_cut_between_the_file_and_its_record(self) -> None:
        # dpkg gives its version the name .dpkg-dist and notes the checksum after that. Cut in between, it never notes
        # it: its next run finds no .dpkg-new and takes the file for done. Both the copy that caramos-ota put back and
        # a file of the same content as the package's end as without the cut.
        for path in (CONF, KEYS):
            with self.subTest(path=path):
                root, package = self.cut(path, "unpacked")
                file = root.base / path.lstrip("/")
                file.with_name(f"{file.name}.dpkg-new").rename(file.with_name(f"{file.name}.dpkg-dist"))
                self.finish(root, path, "unpacked")
                status = (root.admindir / "status").read_text(encoding="utf-8")
                self.assertIn(f" {path} newconffile\n", status, "dpkg notes the checksum after all")
                self.assertEqual(root.status(package), "ii")
                self.assertEqual((root.read(path), self.beside(root, path)), (self.new[path], {}))
                self.assertEqual(self.mode(root, path), 0o640)
        # The same without a put-back copy, as a person's `dpkg --configure -a` finds it: the rights stay.
        for path in (CONF, KEYS):
            with self.subTest("no copy", path=path):
                root = self.new_root()
                root.write(path, self.old[path], mode=0o640)
                root.cut_before_the_record(self.debs_of[path], path)
                self.assertEqual((self.mode(root, path), self.beside(root, path)),
                                 (0o644, {".caramos-adopt": self.old[path]}))
                self.finish(root, path, "unpacked")
                self.assertEqual(root.without_record(), [path], "dpkg notes the checksum after all")
                self.assertEqual((root.read(path), self.beside(root, path)), (self.new[path], {}))
                self.assertEqual(self.mode(root, path), 0o640)
        with self.subTest("an older .dpkg-dist"):
            root = self.new_root()
            root.write(CONF, NEW)
            root.write(f"{CONF}.dpkg-dist", "stale\n")
            self.assert_succeeded(root.dpkg("--unpack", str(self.debs_of[CONF])))
            self.assertEqual(self.put_back(root.base), [CONF])
            (root.base / f"{CONF}.dpkg-new".lstrip("/")).unlink()
            self.finish(root, CONF, "unpacked")
            self.assertEqual((root.read(CONF), self.beside(root)), (NEW, {".dpkg-dist": "stale\n"}))

    def test_an_older_version_of_dpkg_next_to_it_never_takes_its_place(self) -> None:
        # The old content is the package's own, so dpkg leaves no .dpkg-dist: the one that lies there is an older one.
        for how in ("not cut", "unpacked", "half-installed"):
            with self.subTest(how=how):
                root = self.new_root()
                root.write(CONF, NEW)
                root.write(f"{CONF}.dpkg-dist", "stale\n")
                deb = self.debs_of[CONF]
                if how == "unpacked":
                    self.assert_succeeded(root.dpkg("--unpack", str(deb)))
                elif how == "half-installed":
                    killed = root.dpkg("--install", str(self.that_fails(deb)), fail_at="kill")
                    self.assertEqual(killed.returncode, KILLED)
                if how != "not cut":
                    self.assertEqual(self.put_back(root.base), [CONF])
                self.finish(root, CONF, how)
                self.assertEqual(root.read(CONF), NEW)
                self.assertNotIn(".caramos-adopt", self.beside(root))
                verify = root.dpkg("--verify", "p")
                self.assertEqual((verify.returncode, verify.stdout, verify.stderr), (0, "", ""))


class FunctionTests(RootCase):
    """The functions by themselves, with DPKG_ROOT a fake root in which version 0 of the package p is installed."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.package = make_deb(cls.debs, "p", {"/etc/has space": NEW}, version="0")

    def setUp(self) -> None:
        self.root = self.new_root()
        self.root.install(self.package)

    def run_sh(self, code: str, *args: str, path: str = "", event: str = "configure", fakeroot: bool = False):
        """Run the code after the two libraries, in a script of the package p that dpkg called with the event."""
        command = [*(["fakeroot", "--"] if fakeroot else []), "sh", "-c"]
        code = f'set -e\ncaramos_event={event}\n. "{LIB}/common.sh"\n. "{LIB}/adopt.sh"\n{code}'
        environment = {
            "PATH": path + os.environ["PATH"],
            "LC_ALL": "C.UTF-8",
            "DPKG_ROOT": str(self.root.base),
            "DPKG_ADMINDIR": str(self.root.admindir),
            "DPKG_MAINTSCRIPT_PACKAGE": "p",
        }
        return subprocess.run([*command, code, "test", *args], env=environment, capture_output=True, text=True)

    def sh(self, code: str, *args: str, **options: str | bool) -> str:
        """The same for code that has to succeed; return what it printed."""
        result = self.run_sh(code, *args, **options)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        return result.stdout

    def programs(self, **scripts: str) -> str:
        """A folder with these programs, to put before $PATH."""
        tmp = tempfile.TemporaryDirectory(prefix="caramos-adopt-bin-")
        self.addCleanup(tmp.cleanup)
        for name, script in scripts.items():
            program = Path(tmp.name, name)
            program.write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
            program.chmod(0o755)
        return f"{tmp.name}:"

    def on_disk(self, path: str) -> Path:
        return self.root.base / path.lstrip("/")

    def preinst(self, path: str = CONF, *known: str, **options: str | bool) -> str:
        return self.sh('caramos_adopt_preinst "$@"', path, *(known or (sha256("x"), sha256(OLD))), **options)

    def record(self, path: str, content: str) -> None:
        """Let dpkg have the package's own version of the file in place, as before every postinst."""
        status = self.root.admindir / "status"
        text = status.read_text(encoding="utf-8")
        line = f" {path} {hashlib.md5(content.encode()).hexdigest()}\n"
        status.write_text(text.replace("Conffiles:\n", f"Conffiles:\n{line}"), encoding="utf-8")
        self.root.write(path, content)

    def record_of_another(self, path: str) -> None:
        """Let dpkg have a record of a removed package, before ours in the database. Read as a number its md5 is 0, which
        awk takes for false."""
        status = self.root.admindir / "status"
        stanza = "Package: a\nStatus: deinstall ok config-files\nMaintainer: test <test@example.org>\nVersion: 1\n"
        md5 = "0e462097431906509019562988736854"
        stanza += f"Architecture: all\nConffiles:\n {path} {md5}\nDescription: fake\n\n"
        status.write_text(stanza + status.read_text(encoding="utf-8"), encoding="utf-8")

    def test_nothing_there(self) -> None:
        self.assertEqual(self.preinst(), "")
        self.assertFalse(self.on_disk(CONF).exists())

    def test_only_the_whole_content_counts(self) -> None:
        for name, content in (
            ("CRLF", b"old\r\n"),
            ("no line end at the end", b"old"),
            ("BOM", b"\xef\xbb\xbfold\n"),
            ("one more line end", b"old\n\n"),
            ("empty", b""),
            ("no text", b"old\n\0\xff"),
        ):
            with self.subTest(name):
                self.root.write(CONF, content)
                self.assertEqual(self.preinst(), f"adopt: kept user file {CONF}\n")
                self.assertEqual((self.on_disk(CONF).read_bytes(), self.beside(self.root)), (content, {}))

    def test_no_file_in_the_place(self) -> None:
        self.root.write("/etc/other", OLD)
        conf = self.on_disk(CONF)
        for name, make, delete in (
            ("link", lambda: conf.symlink_to("other"), conf.unlink),
            ("link to nothing", lambda: conf.symlink_to("/nowhere"), conf.unlink),
            ("folder", conf.mkdir, conf.rmdir),
            ("pipe", lambda: os.mkfifo(conf), conf.unlink),
        ):
            with self.subTest(name):
                make()
                before = identity(conf)
                self.assertEqual(self.preinst(), f"adopt: kept user file {CONF}\n")
                self.assertEqual(identity(conf), before)
                self.assertEqual(self.beside(self.root), {})
                delete()
        self.assertEqual(self.root.read("/etc/other"), OLD)

    def test_path_with_a_space(self) -> None:
        # dpkg has a record of "/etc/has space", and none of "/etc/has".
        self.root.write("/etc/has space", MINE)
        self.assertEqual(self.preinst("/etc/has space"), "")
        self.root.write("/etc/has", MINE)
        self.assertEqual(self.preinst("/etc/has"), "adopt: kept user file /etc/has\n")
        self.root.write("/etc/a b", OLD)
        self.assertEqual(self.preinst("/etc/a b"), "adopt: took over /etc/a b\n")
        self.record("/etc/a b", NEW)
        self.assertEqual(self.sh('caramos_adopt_postinst "$@"', "/etc/a b", sha256(NEW)), "")
        self.assertEqual((self.root.read("/etc/a b"), self.beside(self.root, "/etc/a b")), (NEW, {}))

    def test_no_record_counts_in_the_postinst(self) -> None:
        # Another package's says nothing about the file that dpkg has just put there, and after a cut there is none of
        # ours. A file with another content than the package's is a person's, with rights of its own.
        self.record_of_another(CONF)
        for content, mode in ((NEW, 0o600), (MINE, 0o644)):
            with self.subTest(content=content):
                self.root.write(CONF, content)
                self.root.write(f"{CONF}.caramos-adopt", OLD, mode=0o600)
                self.sh(TAKEN_OVER)
                self.assertEqual(self.root.read(CONF), content)
                self.assertEqual((self.mode(self.root), self.beside(self.root)), (mode, {}))

    def test_what_the_package_ships(self) -> None:
        # For the fragments of a postinst: they ask with the path alone, after the calls for all files.
        calls = "".join(f'caramos_adopt_postinst "{path}" {sha256(content)}\n'
                        for path, content in ((CONF, NEW), ("/etc/a b", OLD), (f"{CONF}.d/x", MINE)))
        for path, expected in ((CONF, sha256(NEW)), ("/etc/a b", sha256(OLD)), (f"{CONF}.d/x", sha256(MINE)),
                               (f"{CONF}.d", None), ("/etc/a", None), ("/etc/*", None)):
            with self.subTest(path=path):
                out = self.sh(f'{calls}(\nshipped=$(caramos_adopt_shipped "$1")\necho "<$shipped>"\n)', path)
                self.assertEqual(out, f"<{expected or ''}>\n")
        self.assertEqual(self.sh('caramos_adopt_shipped "$1"', CONF), "")

    def test_the_own_record_counts_in_the_preinst(self) -> None:
        # The preinst leaves a file with a record of ours to dpkg, whatever another package's says.
        self.record(CONF, NEW)
        self.record_of_another(CONF)
        self.root.write(CONF, MINE)
        self.assertEqual(self.preinst(), "")

    def lose_the_record(self, path: str, content: str, *, others: bool = True) -> None:
        """Version 0 of the package put `content` at PATH, and a cut kept dpkg from noting that; with `others` it noted
        another file of the package."""
        self.record(path, content)
        status = self.root.admindir / "status"
        text = re.sub(f"^ {re.escape(path)} .*$", f" {path} newconffile", status.read_text(encoding="utf-8"), flags=re.M)
        if not others:
            text = re.sub("^ (/etc/has space) .*$", r" \1 newconffile", text, flags=re.M)
        status.write_text(text, encoding="utf-8")

    def installed_postinst(self, text: str | None) -> None:
        """What dpkg keeps as the postinst of the installed version."""
        script = self.root.admindir / "info/p.postinst"
        script.unlink(missing_ok=True)
        if text is not None:
            script.write_text(text, encoding="utf-8")

    def test_the_installed_postinst_names_the_content(self) -> None:
        # The form in which tools/maintscripts.py wrote it for 1.7.0, and what is not one.
        def script(*lines: str) -> str:
            calls = "".join(f"        {line}\n" for line in lines)
            return ('#!/bin/sh\nset -e\ncaramos_event=$1\ncaramos_adopt_postinst() {\n    local file sha256\n}\n'
                    f'case "$1" in\n    configure)\n{calls}        ;;\nesac\n')

        ours, other = sha256(NEW_2), sha256("other\n")
        took = f"adopt: took over {CONF}\n"
        kept = f"adopt: kept user file {CONF}\n"
        for name, text, expected in (
            ("one", script(f"caramos_adopt_postinst {CONF} {ours}"), took),
            ("others", script(f"caramos_adopt_postinst {CONF}.d {other}", f"caramos_adopt_postinst {CONF} {ours}",
                              f"caramos_adopt_postinst /etc/z {other}"), took),
            ("another content", script(f"caramos_adopt_postinst {CONF} {other}"), kept),
            ("another path", script(f"caramos_adopt_postinst {CONF}.d {ours}", f"caramos_adopt_postinst /a{CONF} {ours}"),
             kept),
            ("no checksum, as in the test builds before 1.7.0", script(f"caramos_adopt_postinst {CONF}"), kept),
            ("half a checksum", script(f"caramos_adopt_postinst {CONF} {ours[:63]}"), kept),
            ("a comment", script(f"# caramos_adopt_postinst {CONF} {ours}"), kept),
            ("no call", "#!/bin/sh\n", kept),
            ("empty", "", kept),
            ("no script", None, kept),
        ):
            with self.subTest(name):
                self.lose_the_record(CONF, NEW_2)
                self.installed_postinst(text)
                self.assertEqual(self.preinst(event="upgrade"), expected)
                self.assertEqual(self.beside(self.root), {".caramos-adopt": NEW_2} if expected == took else {})
                self.root.write(f"{CONF}.caramos-adopt", "")
                self.on_disk(f"{CONF}.caramos-adopt").unlink()
        with self.subTest("a path with a space"):
            self.lose_the_record("/etc/a b", NEW_2)
            self.installed_postinst(script(f"caramos_adopt_postinst '/etc/a b' {ours}"))
            self.assertEqual(self.preinst("/etc/a b", event="upgrade"), "adopt: took over /etc/a b\n")

    def test_dpkg_does_not_say_what_was_installed(self) -> None:
        # Not a failure: at the first install there is no such script. The file stays, as one that nobody knows.
        self.lose_the_record(CONF, NEW_2)
        self.installed_postinst(f"caramos_adopt_postinst {CONF} {sha256(NEW_2)}\n")
        real = shutil.which("dpkg-query")
        for answer in ("exit 2", "echo broken >&2\nexit 1", "exit 0"):
            with self.subTest(answer):
                path = self.programs(**{"dpkg-query": f'case $1 in --control-show) {answer} ;; esac\nexec {real} "$@"'})
                expected = f"adopt: kept user file {CONF}\n"
                call = f"caramos_adopt_preinst {CONF} {sha256(OLD)}"
                self.assertEqual(self.sh(call, path=path, event="upgrade"), expected)
                self.assertEqual((self.root.read(CONF), self.beside(self.root)), (NEW_2, {}))

    def test_deleted_and_without_a_record(self) -> None:
        note = f"/var/lib/caramos/deleted{CONF}"
        with_note, without = {note: ""}, {}
        for name, prepare, force, expected in (
            ("deleted", lambda: None, "", with_note),
            ("other options", lambda: None, "depends,confold,confdef", with_note),
            ("asked for", lambda: None, "depends,confmiss,confdef", without),
            ("dpkg has not laid it down yet", lambda: self.root.write(f"{CONF}.dpkg-new", NEW), "", without),
            ("the old one is set aside", lambda: self.root.write(f"{CONF}.caramos-adopt", OLD), "", without),
        ):
            with self.subTest(name):
                self.lose_the_record(CONF, NEW)
                self.on_disk(CONF).unlink()
                prepare()
                code = f"DPKG_FORCE='{force}'\ncaramos_adopt_preinst {CONF} {sha256(NEW)}"
                self.assertEqual(self.sh(code, event="upgrade"), "")
                found = {path: text for path, text in self.files().items() if path.startswith("/var/lib/caramos")}
                self.assertEqual(found, expected)
                for left in (note, f"{CONF}.dpkg-new", f"{CONF}.caramos-adopt"):
                    self.on_disk(left).unlink(missing_ok=True)
        with self.subTest("dpkg has no record of any file: none was laid down"):
            self.lose_the_record(CONF, NEW, others=False)
            self.on_disk(CONF).unlink()
            self.assertEqual(self.preinst(event="upgrade"), "")
            self.assertFalse(self.on_disk(note).exists())

    def test_the_note_of_a_deleted_file(self) -> None:
        note = f"/var/lib/caramos/deleted{CONF}"
        for name, there, left, line in (
            ("the package's file", NEW, {}, f"adopt: {CONF} stays deleted\n"),
            ("one that a person made since", MINE, {CONF: MINE}, ""),
            ("none", None, {}, ""),
        ):
            with self.subTest(name):
                if there is not None:
                    self.root.write(CONF, there)
                self.root.write(note, "")
                self.assertEqual(self.sh(TAKEN_OVER), line)
                self.assertEqual({path: text for path, text in self.files().items() if path == CONF}, left)
                self.assertFalse(self.on_disk("/var/lib/caramos").exists())
                self.on_disk(CONF).unlink(missing_ok=True)
        with self.subTest("something else is in the folder"):
            self.root.write("/var/lib/caramos/list", "")
            self.root.write(note, "")
            self.sh(TAKEN_OVER)
            self.assertEqual(sorted(path.name for path in self.on_disk("/var/lib/caramos").iterdir()), ["list"])

    def test_owner_stays(self) -> None:
        self.record(CONF, NEW)
        self.root.write(f"{CONF}.caramos-adopt", OLD, mode=0o640)
        code = f'chown 12:34 "$1.caramos-adopt"\n{TAKEN_OVER}\nstat -c "%a %u:%g" "$1"'
        self.assertEqual(self.sh(code, str(self.on_disk(CONF)), fakeroot=True), "640 12:34\n")

    def test_rights_to_change_it_do_not_stay(self) -> None:
        # The content is CaramOS's again, and root runs what lies in /etc/profile.d.
        self.record(CONF, NEW)
        self.root.write(f"{CONF}.caramos-adopt", OLD, mode=0o6776)
        self.sh(TAKEN_OVER)
        self.assertEqual((self.root.read(CONF), oct(self.mode(self.root))), (NEW, "0o754"))

    def test_new_file_is_on_the_disk_first(self) -> None:
        # dpkg gives a configuration file its name without a sync: after a power cut it can be empty.
        self.record(CONF, NEW)
        self.root.write(f"{CONF}.caramos-adopt", OLD)
        seen = self.root.home / "seen"
        note = 'echo "{0} $*" >> "%s"\nexec {1} "$@"' % seen
        path = self.programs(**{name: note.format(name, shutil.which(name)) for name in ("sync", "rm")})
        self.sh(TAKEN_OVER, path=path)
        conf = self.on_disk(CONF)
        ran = seen.read_text(encoding="utf-8").splitlines()
        self.assertEqual(ran, [f"sync -- {conf} {conf.parent}", f"rm -f -- {conf}.caramos-adopt"])

    def changes(self) -> list[tuple[str, str, dict[str, str], dict[str, str]]]:
        """(event, call, files before, files after), the files as path -> content."""
        old, dist = f"{CONF}.caramos-adopt", f"{CONF}.dpkg-dist"
        aside = f"{SET_ASIDE}{KEYS}.dpkg-dist"
        return [
            ("install", f"caramos_adopt_preinst {TAKEN} {sha256(OLD)}", {TAKEN: OLD}, {f"{TAKEN}.caramos-adopt": OLD}),
            ("install", f"caramos_adopt_preinst {THEIRS} {sha256(OLD)}", {THEIRS: OLD}, {THEIRS: OLD}),
            ("configure", TAKEN_OVER, {CONF: NEW, old: OLD}, {CONF: NEW}),
            ("configure", TAKEN_OVER, {old: OLD}, {CONF: OLD}),
            # caramos-ota put a copy back before dpkg configured the package.
            ("configure", TAKEN_OVER, {CONF: OLD, old: OLD, dist: NEW}, {CONF: NEW}),
            ("configure", f"caramos_adopt_postinst {KEYS} {sha256(NEW)}", {f"{KEYS}.dpkg-dist": NEW}, {aside: NEW}),
            ("abort-install", f"caramos_adopt_postrm {CONF}", {old: OLD}, {CONF: OLD}),
            ("remove", f"caramos_adopt_postrm {CONF}", {CONF: NEW, old: OLD}, {CONF: NEW}),
            # The second one is what a kill left of a copy.
            ("purge", f"caramos_adopt_postrm {KEYS}", {aside: NEW, f"{aside}.caramos-new": "n"}, {}),
        ]

    def files(self) -> dict[str, str]:
        found = [f"/{path}" for path in self.root.leftovers() if (self.root.base / path).is_file()]
        return {path: self.root.read(path) for path in found if path.startswith(("/etc/t", "/etc/dconf", "/var/lib/c"))}

    def test_failed_step(self) -> None:
        # A full disk, a disk that breaks: nothing is lost, the call fails, nothing says that it was done, and the next
        # try finishes. Also in a condition, where sh ignores `set -e` in the function and in all that it calls.
        self.record(CONF, NEW)
        self.record_of_another(THEIRS)
        take, leave, replace, back, give_way, aside, abort, remove, purge = self.changes()
        dist = f"{CONF}.dpkg-dist"
        after_copy = f'case $3 in *.caramos-new) exec {shutil.which("rm")} "$@" ;; esac\nexit 1'
        for name, programs, cases in (
            ("dpkg's record not read", {"dpkg-query": "exit 2"}, (take,)),
            ("dpkg's record not read, awk", {"awk": "exit 2"}, (take,)),
            ("file not read, sha256", {"sha256sum": "exit 1"}, (take, replace, give_way)),
            ("file not read, md5", {"md5sum": "exit 1"}, (leave,)),
            ("rights or copy", {"cp": "exit 1"}, (replace, give_way, aside)),
            ("rights to change it", {"chmod": "exit 1"}, (replace,)),
            ("half a copy", {"cp": 'for to; do :; done\nprintf n > "$to"\nexit 1'}, (aside,)),
            ("sync", {"sync": "exit 1"}, (replace, aside)),
            ("rename", {"mv": "exit 1"}, (take, back, give_way, aside, abort)),
            ("no folder", {"mkdir": "exit 1"}, (aside,)),
            ("delete", {"rm": "exit 1"}, (replace, aside, remove, purge)),
            ("delete, after the copy", {"rm": after_copy}, (aside,)),
            ("folder left, find", {"find": "exit 1"}, (purge,)),
            ("folder left, rmdir", {"rmdir": "exit 1"}, (purge,)),
        ):
            path = self.programs(**programs)
            for event, call, before, after in cases:
                for code in (call, f"code=0\n{call} || code=$?\nexit $code", f"if {call}; then exit 0; fi\nexit 1"):
                    with self.subTest(name, code=code):
                        for left in self.files():
                            self.on_disk(left).unlink()
                        for file, content in before.items():
                            self.root.write(file, content)
                        result = self.run_sh(code, path=path, event=event)
                        self.assertNotEqual(result.returncode, 0)
                        self.assertEqual(result.stdout, "")
                        if name.startswith("file not read"):
                            unread = dist if dist in before else call.split()[1]
                            self.assertEqual(result.stderr, f"adopt: cannot read {unread}\n")
                        if not name.startswith("folder left"):
                            self.assertLessEqual(before.items(), self.files().items())
                        self.sh(call, event=event)
                        self.assertEqual(self.files(), after)

    def test_put_back_copy_that_a_person_made_fixed(self) -> None:
        # caramos-ota put the old file back, dpkg left the package's next to it, and no rename can replace the copy.
        on_disk = self.on_disk(CONF)
        self.record(CONF, NEW)
        refuses = f'for f; do :; done\n[ "$f" != {on_disk} ] || exit 1\nexec {shutil.which("mv")} "$@"'
        for name, fixed in (
            ("chattr +i", {"lsattr": f'for f; do case $f in {on_disk}) echo "----i----e--- $f" ;; esac; done'}),
            ("mounted", {"mountpoint": f'for f; do :; done\n[ "$f" = {on_disk} ]'}),
        ):
            with self.subTest(name):
                for file, content in ((CONF, OLD), (f"{CONF}.dpkg-dist", NEW), (f"{CONF}.caramos-adopt", OLD)):
                    self.root.write(file, content)
                before = identity(on_disk)
                self.assertEqual(self.sh(TAKEN_OVER, path=self.programs(mv=refuses, **fixed)), "")
                self.assertEqual(identity(on_disk), before)
                self.assertEqual(self.files(), {CONF: OLD, f"{CONF}.dpkg-dist": NEW})

    def test_file_that_a_person_made_fixed(self) -> None:
        # `chattr +i` or `+a`, on the file or its folder, or something mounted over the file: a rename cannot replace
        # it. Failing would stop apt at every try, until somebody finds out why.
        kept_keys = f"{KEYS}.dpkg-old"
        for file, content, call in (
            (CONF, OLD, f"caramos_adopt_preinst {CONF} {sha256(OLD)}"),
            (kept_keys, MINE, f"caramos_adopt_postinst {KEYS} {sha256(NEW)}"),
        ):
            on_disk = self.on_disk(file)
            lsattr = 'for f; do case $f in {}) echo "----{}----e--- $f" ;; /*) echo "---------e--- $f" ;; esac; done'
            for name, programs in (
                ("chattr +i", {"lsattr": lsattr.format(on_disk, "i")}),
                ("chattr +a", {"lsattr": lsattr.format(on_disk, "a")}),
                ("chattr +i on the folder", {"lsattr": lsattr.format(f"{on_disk.parent}/.", "i")}),
                ("mounted", {"mountpoint": f'for f; do :; done\n[ "$f" = {on_disk} ]'}),
            ):
                with self.subTest(name, file=file):
                    self.root.write(file, content)
                    before = identity(on_disk)
                    self.assertEqual(self.sh(call, path=self.programs(**programs)), f"adopt: kept user file {file}\n")
                    self.assertEqual(identity(on_disk), before)
                    self.assertEqual(self.files().keys() - {CONF}, {file} - {CONF})


if __name__ == "__main__":
    unittest.main()
