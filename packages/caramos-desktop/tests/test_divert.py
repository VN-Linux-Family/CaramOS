"""lib/divert.sh: `hide` and `replace` lines, and the local diversions of old migrations (part of TC-MS-10 and
TC-MS-20). Real dpkg calls in a fake root, uninterrupted, killed before each command that changes a file, and with each
such command failing.

`owner` stands for a package of Linux Mint, `ours` for one of the CaramOS packages.

`make test` runs one sweep of each kind. CARAMOS_SWEEPS=all runs them for every call that dpkg can make of our scripts:
set it after a change of lib/divert.sh.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tempfile
import unittest
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from itertools import repeat
from pathlib import Path
from unittest import mock

import fakepkg
from fakepkg import LIB, Content, composed_deb, failpoints, make_deb
from harness import ADMINDIR, FAKEROOT_INTERRUPTED, KILLED, SKELETON, UNATTENDED, FakeRoot, pool_workers, require_tools

HIDDEN = "/usr/share/x/a.conf"
TOOL = "/usr/bin/tool"
CONFFILE = "/etc/id"
OWN = "/usr/lib/ours"
# How a person removes a package that dpkg was killed in.
PURGE = ("--purge", "--force-remove-reinstreq", "ours")

Snapshot = dict[str, tuple[str, int, str]]


def owner_files(version: str) -> dict[str, Content]:
    return {HIDDEN: f"a {version}\n", TOOL: (f"tool {version}\n", 0o755), CONFFILE: f"id {version}\n"}


def dpkg_divert(root: FakeRoot, *args: str) -> None:
    command = ["dpkg-divert", f"--root={root.base}", f"--admindir={root.admindir}", *args]
    subprocess.run(command, env=root.env(), check=True, capture_output=True)


def old_local_diversion(root: FakeRoot, path: str, text: str | None) -> None:
    """What a migration of caramos-ota did: the owner's file at .distrib, and at the path its own, or nothing."""
    dpkg_divert(root, "--local", "--rename", "--divert", f"{path}.distrib", "--add", path)
    if text is not None:
        root.write(path, text, 0o755)


def snapshot(root: FakeRoot) -> Snapshot:
    """Everything in the root but the files of dpkg and of fakepkg.failpoints: path -> (what it is, mode, content or
    target). Not the mode of a folder: it depends on the umask of whoever runs the tests. Nor owner and group: fakeroot
    forgets them after each call, and on the disk every file is the test runner's (test_owner_and_group looks at them).
    """
    found = {}
    for folder, folders, files in os.walk(root.base):
        for name in folders + files:
            path = Path(folder, name)
            relative = path.relative_to(root.base).as_posix()
            if relative in SKELETON or relative.startswith((f"{ADMINDIR}/", "tmp/", "usr/share/caramos-qa")):
                continue
            mode = path.lstat().st_mode & 0o7777
            if path.is_symlink():
                found[f"/{relative}"] = ("link", 0, os.readlink(path))
            elif path.is_dir():
                found[f"/{relative}"] = ("folder", 0, "")
            else:
                found[f"/{relative}"] = ("file", mode, path.read_text(encoding="utf-8", errors="surrogateescape"))
    return found


def differences(found: Snapshot, expected: Snapshot) -> list[str]:
    return [
        f"{path}: {found.get(path, 'missing')}, not {expected.get(path, 'there')}"
        for path in sorted(found.keys() | expected.keys())
        if found.get(path) != expected.get(path)
    ]


def failing_points() -> str:
    """fakepkg.FAILPOINTS, but the n-th command fails instead of killing dpkg, as on a full or read-only disk: a cp that
    fails leaves an empty file. `sync` is counted too. The file caramos-qa-hit says that the point was reached."""
    text = fakepkg.FAILPOINTS
    for old, new in (
        ('    kill -9 "$PPID" "$$" $qa_inner\n', '    echo hit > "$TMPDIR/caramos-qa-hit"\n    return 1\n'),
        (") caramos_qa_point ;; esac", ") caramos_qa_point || return 2 ;; esac"),
        *((f"{name}() {{ caramos_qa_point;", f"{name}() {{ caramos_qa_point || return 1;") for name in fakepkg.COUNTED),
        ("cp() { caramos_qa_point || return 1;", 'cp() { caramos_qa_point || { caramos_qa_empty "$@"; return 1; };'),
    ):
        if old not in text:
            raise AssertionError(f"fakepkg.FAILPOINTS has no {old!r} any more: adapt failing_points")
        text = text.replace(old, new)
    text += 'caramos_qa_empty() ( for qa_last; do :; done; umask 077; : > "$qa_last" )\n'
    return text + 'sync() { caramos_qa_point || return 1; command sync "$@"; }\n'


def frozen_points(path: str, *, folder: bool = False, mounted: bool = False, broken: bool = False) -> str:
    """fakepkg.FAILPOINTS on a machine where a person made sure that the file at the path stays: chattr +i on it, or on
    its folder, or something mounted over it. (Nobody but root can do that.) lsattr and mountpoint say so, and no
    command changes it. `broken`: nobody wanted that, the disk fails there."""
    if folder:
        # Nothing in it can go or come; rm -f of a file that is not there is no failure.
        path = path.rpartition("/")[0]
        gone = '[ "$qa_name" = rm ] && [ ! -e "$qa_file" ] && [ ! -L "$qa_file" ]'
        refused = f'"$DPKG_ROOT/FROZEN"/*) {gone} || return 0 ;;'
        marked = '"$DPKG_ROOT/FROZEN/."'
    else:
        refused = '"$DPKG_ROOT/FROZEN") return 0 ;;'
        marked = '"$DPKG_ROOT/FROZEN"'
    text = (
        "caramos_qa_frozen() {\n"
        "    qa_name=$1; shift\n"
        '    [ "$qa_name" != cp ] || while [ $# -gt 1 ]; do shift; done\n'  # cp may read it, and patch too
        '    [ "$qa_name" != patch ] || for qa_file; do\n'
        '        case "$qa_file" in --output=*) set -- "${qa_file#--output=}" ;; esac\n'
        "    done\n"
        '    for qa_file; do case "$qa_file" in REFUSED esac; done\n'
        "    return 1\n"
        "}\n"
    )
    if mounted:
        text += 'mountpoint() { for qa_file; do :; done; [ "$qa_file" = MARKED ]; }\n'
        text += "lsattr() { :; }\n"
    elif not broken:
        text += "lsattr() {\n"
        text += '    for qa_file; do case "$qa_file" in\n'
        text += '        MARKED) echo "----i---------e------- $qa_file" ;;\n'
        text += '        /*) echo "--------------e------- $qa_file" ;;\n'
        text += "    esac; done\n}\n"
    for name in fakepkg.COUNTED:
        if f"{name}() {{ caramos_qa_point;" not in fakepkg.FAILPOINTS:
            raise AssertionError(f"fakepkg.FAILPOINTS has no {name}() any more: adapt frozen_points")
        text += f'{name}() {{ ! caramos_qa_frozen {name} "$@" || return 1; caramos_qa_point; command {name} "$@"; }}\n'
    for word, value in (("REFUSED", refused), ("MARKED", marked), ("/FROZEN", path)):
        text = text.replace(word, value)
    return fakepkg.FAILPOINTS + text


class DivertCase(unittest.TestCase):
    """A folder for .debs and roots, with short names for what these tests build. The same package, and a new root with
    the same packages, are made once per class (`once`): most tests begin with one of a few."""

    maxDiff = None
    # In memory where that is possible: the library syncs every file it writes. Not the traced roots: the strace check
    # takes everything below /dev for devices.
    MEMORY = "/dev/shm" if os.access("/dev/shm", os.W_OK) else None
    made: dict[object, tuple[Path, object]]

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.made = {}

    def setUp(self) -> None:
        require_tools("fakeroot")
        self.tmp, self.traced = (self.temporary(parent, self.addCleanup) for parent in (self.MEMORY, None))
        self.count = 0

    @staticmethod
    def temporary(parent: str | None, cleanup: Callable[..., object]) -> Path:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-desktop-divert-", dir=parent)
        cleanup(tmp.cleanup)
        return Path(tmp.name)

    def once(self, key: object, make: Callable[[Path], object]) -> object:
        """What `make(folder)` returned when a test of this class asked for `key` first. Nobody may change it."""
        if key not in self.made:
            folder = self.temporary(self.MEMORY, self.addClassCleanup)
            self.made[key] = (folder, make(folder))
        return self.made[key][1]

    def deb(self, make: Callable[[Path], Path], *key: object) -> Path:
        """The package that `make` builds in a folder; `key` is all that it depends on."""
        deb = self.once(repr(key), make)
        assert isinstance(deb, Path)
        return deb

    def folder(self, name: str) -> Path:
        self.count += 1
        folder = self.tmp / f"{name}{self.count}"
        folder.mkdir()
        return folder

    def root(self, *installed: Path, traced: bool = False) -> FakeRoot:
        def make(base: Path, cleanup: Callable[..., object]) -> FakeRoot:
            root = FakeRoot(base, traced=traced)
            cleanup(root.close)
            root.mint()
            if installed:
                root.install(*installed)
            return root

        folders = {folder for folder, _ in self.made.values()}
        if installed and not traced and all(deb.parent in folders for deb in installed):
            root = self.once(installed, lambda folder: make(folder / "root", self.addClassCleanup))
            assert isinstance(root, FakeRoot)
            return self.copy(root)
        return make(self.traced / "root" if traced else self.folder("root"), self.addCleanup)

    def copy(self, root: FakeRoot) -> FakeRoot:
        self.count += 1
        return copy_of(root.base, self.tmp / f"root{self.count}")

    def owner(self, version: str = "1", files: dict[str, Content] | None = None, name: str = "owner") -> Path:
        files = files or owner_files(version)
        return self.deb(lambda folder: make_deb(folder, name, files, version=version), name, files, version)

    def ours(
        self,
        version: str = "1",
        *,
        hide: str = "",
        replace: str = "",
        files: dict[str, Content] | None = None,
        points: str = fakepkg.FAILPOINTS,
    ) -> Path:
        """Our package with failure points. `hide` and `replace` are the lines; own files are at /usr/lib/ours/."""
        areas = {f"20-x.{kind}": text + "\n" for kind, text in (("hide", hide), ("replace", replace)) if text}
        if files is None:
            files = {f"{OWN}/{name}": (f"own {name}\n", 0o755) for name in ("tool", "id")}

        def make(folder: Path) -> Path:
            with mock.patch.object(fakepkg, "FAILPOINTS", points):
                return failpoints(composed_deb(folder, "ours", files, version=version, areas=areas), folder)

        return self.deb(make, "ours", version, areas, files, points)

    def ok(self, result: subprocess.CompletedProcess[str]) -> subprocess.CompletedProcess[str]:
        self.assertEqual(result.returncode, 0, f"{result.stdout}{result.stderr}")
        return result

    def assertMissing(self, root: FakeRoot, *paths: str) -> None:
        for path in paths:
            self.assertFalse(os.path.lexists(root.base / path.lstrip("/")), path)

    def assertLink(self, root: FakeRoot, path: str, target: str) -> None:
        self.assertEqual(os.readlink(root.base / path.lstrip("/")), target)

    def assertSame(self, root: FakeRoot, expected: FakeRoot | Snapshot) -> None:
        """The same files in both roots, and the same diversions."""
        if isinstance(expected, FakeRoot):
            self.assertEqual(root.diversions(), expected.diversions())
            expected = snapshot(expected)
        self.assertEqual(differences(snapshot(root), expected), [])


def copy_of(base: Path, target: Path) -> FakeRoot:
    """A second root in the same state, hard links included."""
    subprocess.run(["cp", "-a", "--", base, target], check=True)
    return FakeRoot(target)


class HideTests(DivertCase):
    def test_hide(self) -> None:
        root = self.root(self.owner("1"), traced=True)
        result = root.install(self.ours(hide=f"{HIDDEN} owner"))
        self.assertNotIn("divert:", result.stdout)
        self.assertMissing(root, HIDDEN)
        self.assertEqual(root.read(f"{HIDDEN}.distrib"), "a 1\n")
        self.assertEqual(root.diversions(), {HIDDEN: (f"{HIDDEN}.distrib", "ours")})
        # The owner's update, twice: also after our own reinstallation.
        root.install(self.owner("2"))
        self.assertMissing(root, HIDDEN)
        self.assertEqual(root.read(f"{HIDDEN}.distrib"), "a 2\n")
        root.install(self.ours("2", hide=f"{HIDDEN} owner"))
        root.install(self.owner("3"))
        self.assertMissing(root, HIDDEN)
        self.assertEqual(root.read(f"{HIDDEN}.distrib"), "a 3\n")
        removed = self.copy(root)
        self.ok(removed.dpkg("--remove", "ours"))
        for gone in (removed, root):
            self.ok(gone.dpkg("--purge", "ours"))
            self.assertSame(gone, self.root(self.owner("3")))

    def test_hide_missing_file(self) -> None:
        # Migrations deleted linuxmint.xml on 1.x machines.
        root = self.root(self.owner("1"))
        (root.base / HIDDEN.lstrip("/")).unlink()
        before = self.copy(root)
        root.install(self.ours(hide=f"{HIDDEN} owner"))
        self.assertEqual(root.diversions(), {HIDDEN: (f"{HIDDEN}.distrib", "ours")})
        self.assertMissing(root, HIDDEN, f"{HIDDEN}.distrib")
        early = self.copy(root)
        self.ok(early.dpkg("--purge", "ours"))
        self.assertSame(early, before)
        root.install(self.owner("2"))
        self.assertMissing(root, HIDDEN)
        self.assertEqual(root.read(f"{HIDDEN}.distrib"), "a 2\n")
        self.ok(root.dpkg("--purge", "ours"))
        self.assertSame(root, self.root(self.owner("2")))

    def test_file_of_no_package(self) -> None:
        # The owner is not installed; what stands at the path was written by somebody.
        lines = f"{HIDDEN} owner"
        for before in ("before", "after"):
            with self.subTest(written=before):
                root = self.root()
                if before == "before":
                    root.write(HIDDEN, "somebody's\n", 0o600)
                deb = self.ours(hide=lines)
                root.install(deb)
                if before == "after":
                    root.write(HIDDEN, "somebody's\n", 0o600)
                    root.install(deb)
                self.assertMissing(root, HIDDEN)
                self.assertEqual(root.read(f"{HIDDEN}.distrib"), "somebody's\n")
                self.ok(root.dpkg("--purge", "ours"))
                expected = self.root()
                expected.write(HIDDEN, "somebody's\n", 0o600)
                self.assertSame(root, expected)


class ReplaceTests(DivertCase):
    FILES = {"/usr/lib/x": "x 1\n", CONFFILE: "id 1\n"}
    LINES = f"/usr/lib/x owner /etc/y\n{CONFFILE} owner {OWN}/id"
    OWN_FILES = {"/etc/y": "own x\n", f"{OWN}/id": "own id\n"}

    def test_replace(self) -> None:
        root = self.root(self.owner("1", self.FILES), traced=True)
        root.install(self.ours(replace=self.LINES, files=self.OWN_FILES))
        # Relative, so that they also hold when the system is read from outside: here without the root's help.
        self.assertLink(root, "/usr/lib/x", "../../etc/y")
        self.assertLink(root, CONFFILE, "../usr/lib/ours/id")
        self.assertEqual((root.base / "usr/lib/x").read_text(encoding="utf-8"), "own x\n")
        self.assertEqual((root.base / "etc/id").read_text(encoding="utf-8"), "own id\n")
        self.assertEqual(root.read("/usr/lib/x.distrib"), "x 1\n")
        self.assertEqual(
            root.diversions(),
            {path: (f"{path}.distrib", "ours") for path in ("/usr/lib/x", CONFFILE)},
        )
        # Nobody is asked about the conffile, although no option says what to do and stdin is closed.
        update = {"/usr/lib/x": "x 2\n", CONFFILE: "id 2\n"}
        before = snapshot(root)
        root.install(self.owner("2", update))
        self.assertEqual(
            {path for path in before if snapshot(root).get(path) != before[path]},
            {"/usr/lib/x.distrib", f"{CONFFILE}.distrib"},
        )
        self.assertEqual(root.read(f"{CONFFILE}.distrib"), "id 2\n")
        self.ok(root.dpkg("--purge", "ours"))
        self.assertSame(root, self.root(self.owner("2", update)))

    def test_another_version_of_the_own_file(self) -> None:
        root = self.root(self.owner("1", self.FILES))
        root.install(self.ours(replace=self.LINES, files=self.OWN_FILES))
        inode = (root.base / "etc/id").lstat().st_ino
        root.install(self.ours("2", replace=self.LINES, files=self.OWN_FILES | {f"{OWN}/id": "own id 2\n"}))
        self.assertEqual(root.read(CONFFILE), "own id 2\n")
        self.assertEqual((root.base / "etc/id").lstat().st_ino, inode, "a right link is not made again")
        # A link to another own file is changed in place.
        lines = self.LINES.replace(f"{OWN}/id", f"{OWN}/id2")
        both = self.OWN_FILES | {f"{OWN}/id2": "own id 3\n"}
        root.install(self.ours("3", replace=lines, files=both))
        self.assertLink(root, CONFFILE, "../usr/lib/ours/id2")

    def test_replace_of_an_edited_file(self) -> None:
        root = self.root(self.owner("1", self.FILES))
        root.write(CONFFILE, "id of CaramOS 1.x\n")
        copy = {f"/usr/share/caramos/originals/22.3{CONFFILE}": "id 1\n"}
        root.install(self.ours(replace=self.LINES, files=self.OWN_FILES | copy))
        self.assertEqual(root.read(f"{CONFFILE}.distrib"), "id 1\n")
        update = {"/usr/lib/x": "x 2\n", CONFFILE: "id 2\n"}
        root.install(self.owner("2", update))
        self.ok(root.dpkg("--purge", "ours"))
        self.assertSame(root, self.root(self.owner("2", update)))

    def test_replace_missing_file(self) -> None:
        # An administrator deletes /etc/issue.net.
        root = self.root(self.owner("1"))
        (root.base / "etc/id").unlink()
        root.install(self.ours(replace=f"{CONFFILE} owner {OWN}/id"))
        self.assertLink(root, CONFFILE, "../usr/lib/ours/id")
        self.assertEqual(root.diversions(), {CONFFILE: (f"{CONFFILE}.distrib", "ours")})
        early = self.copy(root)
        self.ok(early.dpkg("--purge", "ours"))
        self.assertMissing(early, CONFFILE, f"{CONFFILE}.distrib")
        update = self.owner("2")
        self.ok(root.dpkg(*UNATTENDED, "--install", str(update)))
        self.assertLink(root, CONFFILE, "../usr/lib/ours/id")
        self.ok(root.dpkg("--purge", "ours"))
        self.assertMissing(root, CONFFILE)
        # What dpkg leaves without our package too.
        expected = self.root(self.owner("1"))
        (expected.base / "etc/id").unlink()
        self.ok(expected.dpkg(*UNATTENDED, "--install", str(update)))
        self.assertEqual(expected.read(f"{CONFFILE}.dpkg-dist"), "id 2\n")
        self.assertSame(root, expected)

    def test_replace_without_own_file(self) -> None:
        root = self.root(self.owner("1"))
        before = self.copy(root)
        result = root.install(self.ours(replace=f"{CONFFILE} owner {OWN}/none", files={}))
        self.assertIn(f"divert: {OWN}/none is missing, {CONFFILE} stays as it is\n", result.stdout)
        self.assertEqual(root.diversions(), {})
        self.assertEqual(root.read(CONFFILE), "id 1\n")
        self.ok(root.dpkg("--purge", "ours"))
        self.assertSame(root, before)

    def test_own_file_through_an_absolute_link(self) -> None:
        # Followed inside the root, not on the machine that runs the tests.
        root = self.root(self.owner("1"))
        files = {f"{OWN}/id": (f"{OWN}/real",), f"{OWN}/real": "own id\n"}
        root.install(self.ours(replace=f"{CONFFILE} owner {OWN}/id", files=files))
        self.assertEqual(root.read(CONFFILE), "own id\n")
        self.assertLink(root, CONFFILE, "../usr/lib/ours/id")

    def test_owner_not_installed(self) -> None:
        lines = {"hide": f"{HIDDEN} owner", "replace": f"{CONFFILE} owner {OWN}/id\n/usr/share/y/z owner {OWN}/tool"}
        empty = self.root()
        root = self.root(self.ours(**lines), traced=True)
        self.assertLink(root, "/usr/share/y/z", "../../lib/ours/tool")
        early = self.copy(root)
        self.ok(early.dpkg("--purge", "ours"))
        self.assertSame(early, empty)  # not even the folder that the link needed
        files = owner_files("1") | {"/usr/share/y/z": "z 1\n"}
        root.install(self.owner("1", files))
        self.assertMissing(root, HIDDEN)
        for path, text in ((HIDDEN, "a 1\n"), (CONFFILE, "id 1\n"), ("/usr/share/y/z", "z 1\n")):
            self.assertEqual(root.read(f"{path}.distrib"), text)
        self.assertEqual(root.read(CONFFILE), "own id\n")
        self.ok(root.dpkg("--purge", "ours"))
        self.assertSame(root, self.root(self.owner("1", files)))

    def test_link_of_the_owner(self) -> None:
        files: dict[str, Content] = {"/usr/share/x/l": ("a",), "/usr/bin/l": ("/usr/share/x/a",), "/usr/share/x/a": "a"}
        root = self.root(self.owner("1", files))
        before = self.copy(root)
        root.install(self.ours(hide="/usr/share/x/l owner", replace=f"/usr/bin/l owner {OWN}/tool"))
        self.assertMissing(root, "/usr/share/x/l")
        self.assertLink(root, "/usr/share/x/l.distrib", "a")
        self.assertLink(root, "/usr/bin/l", "../lib/ours/tool")
        self.assertLink(root, "/usr/bin/l.distrib", "/usr/share/x/a")
        self.ok(root.dpkg("--purge", "ours"))
        self.assertSame(root, before)

    def test_ms20_every_moment(self) -> None:
        names = ("os-release", "lsb-release", "issue", "issue.net", "info")
        lines = "\n".join(f"/etc/id/{name} owner {OWN}/{name}" for name in names)
        ours = self.ours(replace=lines, files={f"{OWN}/{name}": f"CaramOS {name}\n" for name in names})
        for machine in ("Mint", "1.x"):
            for point in ("preinst", "unpack", "postinst"):
                with self.subTest(machine=machine, fail_at=point):
                    root = self.root(self.owner("1", {f"/etc/id/{name}": f"Mint {name}\n" for name in names}))
                    if machine == "1.x":
                        for name in names:
                            root.write(f"/etc/id/{name}", f"CaramOS 1.5 {name}\n")
                    before = self.copy(root)
                    self.assertNotEqual(root.dpkg("--install", str(ours), fail_at=point).returncode, 0)
                    for name in names:
                        self.assertEqual(root.read(f"/etc/id/{name}"), before.read(f"/etc/id/{name}"))
                    root.install(ours)
                    for name in names:
                        self.assertEqual(root.read(f"/etc/id/{name}"), f"CaramOS {name}\n")
                    self.ok(root.dpkg("--purge", "ours"))
                    self.assertSame(root, before)


class OtherDiversionTests(DivertCase):
    """A path that somebody else diverts, or that this package diverted in another way."""

    OLD = "old wrapper\n"

    def test_local_diversion_taken_over(self) -> None:
        for kind, column in (("hide", ""), ("replace", f" {OWN}/tool")):
            with self.subTest(kind=kind):
                root = self.root(self.owner("1"), traced=kind == "replace")
                old_local_diversion(root, TOOL, self.OLD)
                result = root.install(self.ours(**{kind: f"{TOOL} owner{column} local:.distrib"}))
                self.assertEqual(result.stdout.count(f"divert: took over the local diversion of {TOOL}\n"), 1)
                self.assertEqual(root.diversions(), {TOOL: (f"{TOOL}.distrib", "ours")})
                self.assertEqual(snapshot(root)[f"{TOOL}.distrib"], ("file", 0o755, "tool 1\n"))
                if kind == "hide":
                    self.assertMissing(root, TOOL)
                else:
                    self.assertEqual(root.read(TOOL), "own tool\n")
                again = root.install(self.ours("2", **{kind: f"{TOOL} owner{column} local:.distrib"}))
                self.assertNotIn("divert:", again.stdout)
                self.ok(root.dpkg("--purge", "ours"))
                self.assertSame(root, self.root(self.owner("1")))

    def test_local_diversion_of_a_file_that_is_gone(self) -> None:
        # The owner was removed after the migration: only the migration's own file is left.
        root = self.root()
        old_local_diversion(root, TOOL, self.OLD)
        root.install(self.ours(replace=f"{TOOL} owner {OWN}/tool local:.distrib"))
        self.assertEqual(root.read(TOOL), "own tool\n")
        self.assertMissing(root, f"{TOOL}.distrib")
        self.ok(root.dpkg("--purge", "ours"))
        self.assertSame(root, self.root())

    def test_local_diversion_without_a_file(self) -> None:
        # A migration hid the file; its owner may not even be installed.
        for installed in (True, False):
            with self.subTest(installed=installed):
                root = self.root(*([self.owner("1")] if installed else []))
                old_local_diversion(root, HIDDEN, None)
                root.install(self.ours(hide=f"{HIDDEN} owner local:.distrib"))
                self.assertMissing(root, HIDDEN)
                self.assertEqual(root.diversions(), {HIDDEN: (f"{HIDDEN}.distrib", "ours")})
                self.ok(root.dpkg("--purge", "ours"))
                self.assertSame(root, self.root(*([self.owner("1")] if installed else [])))

    def test_local_diversion_not_declared(self) -> None:
        # An administrator's own. The second one is declared, but leads elsewhere.
        for name, column in (("distrib", ""), ("mine", " local:.distrib")):
            for kind, own in (("hide", ""), ("replace", f" {OWN}/tool")):
                with self.subTest(name=name, kind=kind):
                    root = self.root(self.owner("1"))
                    dpkg_divert(root, "--local", "--rename", "--divert", f"{TOOL}.{name}", "--add", TOOL)
                    root.write(TOOL, "administrator's\n")
                    before = self.copy(root)
                    result = root.install(self.ours(**{kind: f"{TOOL} owner{own}{column}"}))
                    self.assertIn(f"divert: {TOOL} is already diverted by LOCAL, left alone\n", result.stdout)
                    self.assertEqual(root.diversions(), before.diversions())
                    self.assertEqual(root.read(TOOL), "administrator's\n")
                    self.assertEqual(root.read(f"{TOOL}.{name}"), "tool 1\n")
                    self.ok(root.dpkg("--purge", "ours"))
                    self.assertSame(root, before)

    def test_foreign_diversion_changes_nothing(self) -> None:
        divert = f'dpkg-divert --quiet --package other --divert {TOOL}.other --rename --add {TOOL}'
        other = make_deb(self.folder("debs"), "other", {TOOL: "other's\n"}, preinst=f"#!/bin/sh\n{divert}\n")
        for kind, own in (("hide", ""), ("replace", f" {OWN}/tool")):
            for column in ("", " local:.distrib"):
                with self.subTest(kind=kind, column=column):
                    root = self.root(self.owner("1"), other)
                    before = self.copy(root)
                    self.assertEqual(before.read(f"{TOOL}.other"), "tool 1\n")
                    result = root.install(self.ours(**{kind: f"{TOOL} owner{own}{column}"}))
                    self.assertIn(f"divert: {TOOL} is already diverted by other, left alone\n", result.stdout)
                    self.assertEqual(root.diversions(), before.diversions())
                    self.assertEqual((root.read(TOOL), root.read(f"{TOOL}.other")), ("other's\n", "tool 1\n"))
                    self.ok(root.dpkg("--purge", "ours"))
                    self.assertSame(root, before)

    def test_stale_diverted_file(self) -> None:
        root = self.root(self.owner("1"))
        before = self.copy(root)
        for path in (HIDDEN, CONFFILE):
            root.write(f"{path}.distrib", "from another time\n", 0o600)
        result = root.install(self.ours(hide=f"{HIDDEN} owner", replace=f"{CONFFILE} owner {OWN}/id"))
        for path, text in ((HIDDEN, "a 1\n"), (CONFFILE, "id 1\n")):
            self.assertEqual(snapshot(root)[f"{path}.distrib"], ("file", 0o644, text))
            self.assertIn(f"divert: replaced {path}.distrib, which was not ours\n", result.stdout)
        self.ok(root.dpkg("--purge", "ours"))
        for path in (HIDDEN, CONFFILE):
            before.write(f"{path}.dpkg-old", "from another time\n", 0o600)
        self.assertSame(root, before)

    def test_line_dropped_in_the_next_version(self) -> None:
        root = self.root(self.owner("1"))
        before = self.copy(root)
        old_local_diversion(root, TOOL, self.OLD)
        lines = {"hide": f"{HIDDEN} owner", "replace": f"{TOOL} owner {OWN}/tool local:.distrib"}
        root.install(self.ours("1", **lines))
        for version, left in (("2", {"hide": f"{HIDDEN} owner"}), ("3", {})):
            root.install(self.ours(version, **left))
            self.assertEqual(root.read(TOOL), "tool 1\n")
            self.assertEqual(set(root.diversions()), {HIDDEN} if left else set())
        self.assertEqual(root.read(HIDDEN), "a 1\n")
        self.ok(root.dpkg("--purge", "ours"))
        self.assertSame(root, before)

    def test_downgrade(self) -> None:
        old = {"hide": f"{HIDDEN} owner"}
        new = {"hide": f"{TOOL} owner", "replace": f"{HIDDEN} owner {OWN}/id\n{CONFFILE} owner {OWN}/id"}
        expected = self.root(self.owner("1"), self.ours("1", **old))
        root = self.root(self.owner("1"), self.ours("2", **new))
        self.assertEqual(set(root.diversions()), {HIDDEN, TOOL, CONFFILE})
        root.install(self.ours("1", **old))
        self.assertSame(root, expected)

    def test_diverted_to_another_name_by_an_older_version(self) -> None:
        # A path that was patched (.real) is hidden or replaced from the next version on.
        for kind, own in (("hide", ""), ("replace", f" {OWN}/tool")):
            with self.subTest(kind=kind):
                root = self.root(self.owner("1"))
                dpkg_divert(root, "--package", "ours", "--rename", "--divert", f"{TOOL}.real", "--add", TOOL)
                root.write(TOOL, "patched\n")
                root.install(self.ours(**{kind: f"{TOOL} owner{own}"}))
                self.assertEqual(root.diversions(), {TOOL: (f"{TOOL}.distrib", "ours")})
                self.assertEqual(root.read(f"{TOOL}.distrib"), "tool 1\n")
                self.assertMissing(root, f"{TOOL}.real", *([TOOL] if kind == "hide" else []))
                self.ok(root.dpkg("--purge", "ours"))
                self.assertSame(root, self.root(self.owner("1")))


class FrozenFileTests(DivertCase):
    """A file that a person made sure of (chattr +i on it or on its folder), or mounted something over: it stays, and
    dpkg goes on."""

    LINES = {
        "hide": {"hide": f"{TOOL} owner"},
        "replace": {"replace": f"{TOOL} owner {OWN}/tool"},
        "local": {"replace": f"{TOOL} owner {OWN}/tool local:.distrib"},
    }
    LOG = f"divert: {TOOL} cannot be changed, left alone\n"

    def test_left_alone(self) -> None:
        for how in ({}, {"mounted": True}, {"folder": True}):
            for name, lines in self.LINES.items():
                with self.subTest(how=how, line=name):
                    root = self.root(self.owner("1"))
                    if name == "local":
                        old_local_diversion(root, TOOL, "old wrapper\n")
                    before = self.copy(root)
                    for version in "12":
                        result = root.install(self.ours(version, points=frozen_points(TOOL, **how), **lines))
                        self.assertEqual(result.stdout.count(self.LOG), 1)
                        self.assertEqual(root.diversions(), before.diversions())
                        self.assertEqual(root.read(TOOL), before.read(TOOL))
                    self.ok(root.dpkg("--purge", "ours"))
                    self.assertSame(root, before)

    def test_frozen_since(self) -> None:
        # Our package diverts the path already, and a person puts a file of their own there.
        for name in ("hide", "replace"):
            for action in ("--remove", "--purge"):
                with self.subTest(line=name, action=action):
                    lines = self.LINES[name]
                    root = self.root(self.owner("1"), self.ours("1", **lines))
                    (root.base / TOOL.lstrip("/")).unlink(missing_ok=True)
                    root.write(TOOL, "somebody's\n")
                    result = root.install(self.ours("2", points=frozen_points(TOOL), **lines))
                    self.assertIn(self.LOG, result.stdout)
                    self.assertEqual(root.read(TOOL), "somebody's\n")
                    self.assertEqual(root.read(f"{TOOL}.distrib"), "tool 1\n")
                    root.install(self.owner("2"))
                    self.assertEqual(root.read(f"{TOOL}.distrib"), "tool 2\n")
                    self.assertIn(self.LOG, self.ok(root.dpkg(action, "ours")).stdout)
                    expected = self.root(self.owner("2"))
                    expected.write(TOOL, "somebody's\n")
                    self.assertSame(root, expected)

    def test_edited_original_next_to_a_frozen_file(self) -> None:
        # The administrator edited the owner's file at its diverted name too: that work is not in any package.
        root = self.root(self.owner("1"), self.ours("1", **self.LINES["hide"]))
        root.write(TOOL, "somebody's\n")
        root.write(f"{TOOL}.distrib", "tool 1, edited\n")
        root.install(self.ours("2", points=frozen_points(TOOL), **self.LINES["hide"]))
        self.assertIn(self.LOG, self.ok(root.dpkg("--purge", "ours")).stdout)
        self.assertEqual((root.read(TOOL), root.read(f"{TOOL}.distrib")), ("somebody's\n", "tool 1, edited\n"))
        self.assertEqual(root.diversions(), {})

    def test_folder_frozen_since(self) -> None:
        # Nothing in the folder can change, so both files stay where they are. The diversion goes all the same: else the
        # owner's updates would go to the diverted name for ever.
        root = self.root(self.owner("1"), self.ours("1", **self.LINES["replace"]))
        before = snapshot(root)
        for version in "23":
            deb = self.ours(version, points=frozen_points(TOOL, folder=True), **self.LINES["replace"])
            self.assertIn(self.LOG, root.install(deb).stdout)
            self.assertSame(root, before)
        # Not even what a cut run left there goes.
        root.write(f"{TOOL}.caramos-new", "cut off\n")
        self.assertIn(self.LOG, self.ok(root.dpkg("--purge", "ours")).stdout)
        self.assertEqual(root.diversions(), {})
        self.assertLink(root, TOOL, "../lib/ours/tool")
        self.assertEqual(root.read(f"{TOOL}.distrib"), "tool 1\n")

    def test_original_frozen_since(self) -> None:
        # The path gets a copy, and what is locked stays where it is. A script that fails would stop apt at every try.
        lines = {"hide": f"{TOOL} owner", "replace": f"{CONFFILE} owner {OWN}/id"}
        for path, own, text in ((TOOL, "", "tool 1\n"), (CONFFILE, "", "id 1\n"), (HIDDEN, "patched\n", "a 1\n")):
            for how in ({}, {"mounted": True}):
                with self.subTest(path, how=how):
                    root = self.root(self.owner("1"), self.ours("1", **lines))
                    if own:
                        dpkg_divert(root, "--package", "ours", "--rename", "--divert", f"{path}.real", "--add", path)
                        root.write(path, own)
                    name = root.diversions()[path][0]
                    # Not through a new version of ours: it would give the patched path back, which no line names.
                    self.ok(root.dpkg("--unpack", str(self.ours("2", points=frozen_points(name, **how), **lines))))
                    result = self.ok(root.dpkg("--purge", "ours"))
                    self.assertEqual(result.stdout.count(f"divert: {name} cannot be changed, left alone\n"), 1)
                    expected = self.root(self.owner("1"))
                    self.assertEqual(snapshot(root)[path], snapshot(expected)[path])
                    expected.write(name, text, snapshot(expected)[path][1])
                    self.assertSame(root, expected)

    def test_somebodys_frozen_file_at_the_diverted_name(self) -> None:
        # It was there before our package, and nothing can take its name: the path is left alone, as one that is locked.
        for name, lines in self.LINES.items():
            if name == "local":
                continue
            with self.subTest(line=name):
                root = self.root(self.owner("1"))
                root.write(f"{TOOL}.distrib", "somebody's\n")
                before = self.copy(root)
                for version in "12":
                    result = root.install(self.ours(version, points=frozen_points(f"{TOOL}.distrib"), **lines))
                    log = f"divert: {TOOL}.distrib cannot be changed, left alone\n"
                    self.assertEqual(result.stdout.count(log), 1)
                    self.assertEqual(root.diversions(), {})
                    self.assertEqual(root.read(TOOL), "tool 1\n")
                self.ok(root.dpkg("--purge", "ours"))
                self.assertSame(root, before)

    def test_folder_after_a_cut_removal(self) -> None:
        # The diversion is gone and a folder at the diverted name, while our link is still at the path: nothing can go
        # back.
        root = self.root(self.owner("1"), self.ours(**self.LINES["replace"]))
        dpkg_divert(root, "--package", "ours", "--no-rename", "--remove", TOOL)
        (root.base / f"{TOOL}.distrib".lstrip("/")).unlink()
        root.write(f"{TOOL}.distrib/inside", "in a folder\n")
        self.ok(root.dpkg("--purge", "ours"))
        self.assertEqual(root.read(f"{TOOL}.distrib/inside"), "in a folder\n")

    def test_frozen_after_a_cut_removal(self) -> None:
        # The diversion is gone and the original still at its diverted name, when a person puts a file of their own at
        # the path and locks it. Nothing says any more whose the other one is: it stays.
        for name, lines in self.LINES.items():
            with self.subTest(line=name):
                root = self.root(self.owner("1"))
                if name == "local":
                    old_local_diversion(root, TOOL, "old wrapper\n")
                root.install(self.ours("1", **lines))
                self.ok(root.dpkg("--unpack", str(self.ours("2", points=frozen_points(TOOL), **lines))))
                dpkg_divert(root, "--package", "ours", "--no-rename", "--remove", TOOL)
                (root.base / TOOL.lstrip("/")).unlink(missing_ok=True)
                root.write(TOOL, "somebody's\n")
                self.ok(root.dpkg("--purge", "ours"))
                self.assertEqual((root.read(TOOL), root.read(f"{TOOL}.distrib")), ("somebody's\n", "tool 1\n"))


class PersonsFileTests(DivertCase):
    """Nothing of a person disappears without a word: it stays where it is, or goes to .dpkg-old next to it, the name
    that dpkg itself uses for the file of a person that it replaces, and that programs skip when they read a folder."""

    PERSONS = "somebody's\n"

    @staticmethod
    def log(path: str) -> str:
        return f"divert: replaced {path}, which was not ours\n"

    def test_original_kept_beside_an_edited_file(self) -> None:
        # An administrator keeps the shipped file under dpkg-divert's own name and edits the other one.
        for path, line in (
            (CONFFILE, {"replace": f"{CONFFILE} owner {OWN}/id"}),
            (TOOL, {"replace": f"{TOOL} owner {OWN}/tool"}),
            (HIDDEN, {"hide": f"{HIDDEN} owner"}),
        ):
            with self.subTest(path=path):
                root = self.root(self.owner("1"))
                shipped = root.read(path)
                root.write(f"{path}.distrib", shipped)
                root.write(path, self.PERSONS)
                result = root.install(self.ours(**line))
                self.assertEqual(result.stdout.count(self.log(f"{path}.distrib")), 1)
                self.assertEqual(root.read(f"{path}.distrib"), self.PERSONS)
                self.assertEqual(root.read(f"{path}.distrib.dpkg-old"), shipped)
                self.ok(root.dpkg("--purge", "ours"))
                self.assertEqual((root.read(path), root.read(f"{path}.dpkg-old")), (self.PERSONS, shipped))
                self.assertMissing(root, f"{path}.distrib", f"{path}.distrib.dpkg-old")

    def test_original_beside_an_edited_file_of_a_local_line(self) -> None:
        # The same look for a path that migrations diverted: a run that was cut while the diversion changed hands leaves
        # it, so the shipped file stays the original, and the other one is kept beside.
        root = self.root(self.owner("1"))
        root.write(f"{TOOL}.distrib", "tool 1\n", 0o755)
        root.write(TOOL, self.PERSONS)
        result = root.install(self.ours(replace=f"{TOOL} owner {OWN}/tool local:.distrib"))
        self.assertEqual(result.stdout.count(self.log(TOOL)), 1)
        self.assertEqual((root.read(f"{TOOL}.distrib"), root.read(f"{TOOL}.dpkg-old")), ("tool 1\n", self.PERSONS))
        self.ok(root.dpkg("--purge", "ours"))
        self.assertEqual((root.read(TOOL), root.read(f"{TOOL}.dpkg-old")), ("tool 1\n", self.PERSONS))

    def test_path_that_was_never_diverted(self) -> None:
        # apt was interrupted before our package was configured, and the person removes it again.
        root = self.root(self.owner("1"))
        for path in (CONFFILE, TOOL, HIDDEN):
            root.write(f"{path}.distrib", root.read(path))
            root.write(path, self.PERSONS)
        before = self.copy(root)
        lines = {"hide": f"{HIDDEN} owner", "replace": f"{CONFFILE} owner {OWN}/id\n{TOOL} owner {OWN}/tool"}
        self.ok(root.dpkg("--unpack", str(self.ours(**lines))))
        self.ok(root.dpkg("--remove", "ours"))
        self.assertSame(root, before)

    def test_file_at_a_hidden_path(self) -> None:
        root = self.root(self.owner("1"), self.ours(hide=f"{HIDDEN} owner"))
        root.write(HIDDEN, self.PERSONS, 0o600)
        removed = self.copy(root)
        result = root.install(self.ours("2", hide=f"{HIDDEN} owner"))
        self.assertEqual(result.stdout.count(self.log(HIDDEN)), 1)
        self.assertMissing(root, HIDDEN)
        self.assertEqual(root.read(f"{HIDDEN}.distrib"), "a 1\n")
        self.assertEqual(snapshot(root)[f"{HIDDEN}.dpkg-old"], ("file", 0o600, self.PERSONS))
        self.assertNotIn("replaced", root.install(self.ours("3", hide=f"{HIDDEN} owner")).stdout)
        self.assertNotIn("replaced", self.ok(root.dpkg("--purge", "ours")).stdout)
        # Or our package goes first.
        self.assertEqual(self.ok(removed.dpkg("--purge", "ours")).stdout.count(self.log(HIDDEN)), 1)
        for gone in (root, removed):
            self.assertEqual((gone.read(HIDDEN), gone.read(f"{HIDDEN}.dpkg-old")), ("a 1\n", self.PERSONS))
            self.assertMissing(gone, f"{HIDDEN}.distrib")

    def test_file_over_our_link(self) -> None:
        # `sed -i` puts a file in the place of a link; an administrator may link the path to a file of their own.
        line = f"{TOOL} owner {OWN}/tool"
        for kind in ("file", "link"):
            with self.subTest(kind=kind):
                root = self.root(self.owner("1"), self.ours(replace=line))
                place = root.base / TOOL.lstrip("/")
                place.unlink()
                root.write("/usr/local/mine", self.PERSONS)
                if kind == "file":
                    root.write(TOOL, self.PERSONS)
                else:
                    place.symlink_to("../local/mine")
                removed = self.copy(root)
                result = root.install(self.ours("2", replace=line))
                self.assertEqual(result.stdout.count(self.log(TOOL)), 1)
                self.assertEqual((root.read(TOOL), root.read(f"{TOOL}.dpkg-old")), ("own tool\n", self.PERSONS))
                self.ok(root.dpkg("--purge", "ours"))
                self.assertEqual(self.ok(removed.dpkg("--purge", "ours")).stdout.count(self.log(TOOL)), 1)
                for gone in (root, removed):
                    self.assertEqual((gone.read(TOOL), gone.read(f"{TOOL}.dpkg-old")), ("tool 1\n", self.PERSONS))
                    self.assertMissing(gone, f"{TOOL}.distrib")

    def test_two_files_of_a_person(self) -> None:
        # The file was edited before it was hidden or replaced, and then a new one was written at the path. Nothing is
        # damaged, and neither is the owner's.
        for path, line in ((HIDDEN, {"hide": f"{HIDDEN} owner"}), (TOOL, {"replace": f"{TOOL} owner {OWN}/tool"})):
            with self.subTest(path=path):
                root = self.root(self.owner("1"))
                root.write(path, "edited before\n")
                root.install(self.ours(**line))
                (root.base / path.lstrip("/")).unlink(missing_ok=True)
                root.write(path, self.PERSONS)
                result = self.ok(root.dpkg("--purge", "ours"))
                self.assertIn(f"divert: {path} stays as it is, and {path}.distrib next to it\n", result.stdout)
                self.assertNotIn("damaged", result.stdout)
                self.assertEqual((root.read(path), root.read(f"{path}.distrib")), (self.PERSONS, "edited before\n"))
                self.assertEqual(root.diversions(), {})

    def test_links_of_older_versions_are_ours(self) -> None:
        # A version that hides what an older one replaced, or drops the line: with the own file still there, or not.
        for own in (True, False):
            for name, line in (("hide", {"hide": f"{TOOL} owner"}), ("dropped", {})):
                with self.subTest(own_file=own, line=name):
                    root = self.root(self.owner("1"), self.ours(replace=f"{TOOL} owner {OWN}/tool"))
                    result = root.install(self.ours("2", files=None if own else {}, **line))
                    self.assertNotIn("divert:", result.stdout)
                    self.ok(root.dpkg("--purge", "ours"))
                    self.assertSame(root, self.root(self.owner("1")))

    def test_second_file_of_a_person(self) -> None:
        # A file at a hidden path goes aside; later another one comes. The first one stays, under its name.
        root = self.root(self.owner("1"), self.ours(hide=f"{HIDDEN} owner"))
        root.write(HIDDEN, "first\n")
        self.assertEqual(root.install(self.ours("2", hide=f"{HIDDEN} owner")).stdout.count(self.log(HIDDEN)), 1)
        root.write(HIDDEN, "second\n")
        result = self.ok(root.dpkg("--purge", "ours"))
        self.assertEqual(result.stdout.count(self.log(HIDDEN)), 1)
        self.assertIn(f"divert: kept {HIDDEN} as {HIDDEN}.1.dpkg-old\n", result.stdout)
        found = [root.read(path) for path in (HIDDEN, f"{HIDDEN}.dpkg-old", f"{HIDDEN}.1.dpkg-old")]
        self.assertEqual(found, ["a 1\n", "first\n", "second\n"])

    def test_folder_at_a_name(self) -> None:
        # A folder of a person at the path, next to a .dpkg-old file; a file at the path, next to a .dpkg-old folder.
        for name, folder in (("folder at the path", HIDDEN), ("folder at .dpkg-old", f"{HIDDEN}.dpkg-old")):
            with self.subTest(name):
                root = self.root(self.owner("1"), self.ours(hide=f"{HIDDEN} owner"))
                other = f"{HIDDEN}.dpkg-old" if folder == HIDDEN else HIDDEN
                root.write(f"{folder}/inside", "in a folder\n")
                root.write(other, self.PERSONS)
                result = self.ok(root.dpkg("--install", str(self.ours("2", hide=f"{HIDDEN} owner"))))
                if folder == HIDDEN:
                    self.assertIn(f"divert: kept {HIDDEN} as {HIDDEN}.1.dpkg-old\n", result.stdout)
                    self.assertEqual(root.read(f"{HIDDEN}.1.dpkg-old/inside"), "in a folder\n")
                    self.assertEqual(root.read(f"{HIDDEN}.dpkg-old"), self.PERSONS)
                else:
                    self.assertEqual(root.read(f"{HIDDEN}.1.dpkg-old"), self.PERSONS)
                    self.assertEqual(root.read(f"{HIDDEN}.dpkg-old/inside"), "in a folder\n")
                self.assertMissing(root, HIDDEN)
                self.ok(root.dpkg("--purge", "ours"))
                self.assertEqual(root.read(HIDDEN), "a 1\n")

    def test_folder_at_the_diverted_name(self) -> None:
        # Nothing can go back, so the owner's next update brings the file, and the folder stays. A link to our own file
        # goes all the same: that file goes too.
        lines = {"hide": f"{HIDDEN} owner", "replace": f"{TOOL} owner {OWN}/tool"}
        for action in ("--remove", "--purge"):
            with self.subTest(action=action):
                root = self.root(self.owner("1"), self.ours(**lines))
                for path in (HIDDEN, TOOL):
                    (root.base / f"{path}.distrib".lstrip("/")).unlink()
                    root.write(f"{path}.distrib/inside", "in a folder\n")
                result = self.ok(root.dpkg(action, "ours"))
                expected = self.root(self.owner("1"))
                for path in (HIDDEN, TOOL):
                    self.assertIn(f"divert: {path}.distrib cannot be changed, left alone\n", result.stdout)
                    (expected.base / path.lstrip("/")).unlink()
                    expected.write(f"{path}.distrib/inside", "in a folder\n")
                self.assertSame(root, expected)

    def test_owners_kept_conffile_comes_back(self) -> None:
        # dpkg kept an older version of the conffile; later a person puts a file in the place of our link (sed -i).
        root = self.root(self.owner("1"))
        root.write(f"{CONFFILE}.dpkg-old", "older\n")
        root.install(self.ours(replace=f"{CONFFILE} owner {OWN}/id"))
        (root.base / CONFFILE.lstrip("/")).unlink()
        root.write(CONFFILE, self.PERSONS)
        result = self.ok(root.dpkg("--purge", "ours"))
        self.assertIn(f"divert: kept {CONFFILE}.distrib.dpkg-old as {CONFFILE}.1.dpkg-old\n", result.stdout)
        found = [root.read(path) for path in (CONFFILE, f"{CONFFILE}.dpkg-old", f"{CONFFILE}.1.dpkg-old")]
        self.assertEqual(found, ["id 1\n", self.PERSONS, "older\n"])
        self.assertEqual([path for path in snapshot(root) if path.startswith(f"{CONFFILE}.distrib")], [])

    def test_dpkgs_own_copy_is_not_overwritten(self) -> None:
        # dpkg kept an older version of the conffile, and there is somebody's file at the diverted name.
        root = self.root(self.owner("1"))
        root.write(f"{CONFFILE}.dpkg-old", "older\n")
        root.write(f"{CONFFILE}.distrib", self.PERSONS)
        root.install(self.ours(replace=f"{CONFFILE} owner {OWN}/id"))
        self.ok(root.dpkg("--purge", "ours"))
        texts = [entry[2] for path, entry in snapshot(root).items() if path.startswith(CONFFILE)]
        self.assertEqual(sorted(texts), ["id 1\n", "older\n", self.PERSONS])


class RemovalTests(DivertCase):
    def patched(self, original: str | None, files: dict[str, Content] | None = None) -> FakeRoot:
        """TOOL as lib/patches.sh leaves it: diverted by our package, with a changed file at the path. `original` is
        what the diverted file holds in the end."""
        root = self.root(self.owner("1", files), self.ours())
        dpkg_divert(root, "--package", "ours", "--rename", "--divert", f"{TOOL}.real", "--add", TOOL)
        root.write(TOOL, "patched\n")
        if original is None:
            (root.base / f"{TOOL}.real".lstrip("/")).unlink()
        else:
            root.write(f"{TOOL}.real", original, 0o755)
        return root

    def test_diverted_file_goes_back(self) -> None:
        root = self.patched("tool 1\n")
        self.assertNotIn("divert:", self.ok(root.dpkg("--purge", "ours")).stdout)
        self.assertSame(root, self.root(self.owner("1")))

    def test_damaged_diverted_file(self) -> None:
        # A power cut can empty a file, or cut its end off.
        for original in ("", "too"):
            with self.subTest(original=original):
                root = self.patched(original)
                result = self.ok(root.dpkg("--purge", "ours"))
                self.assertIn(f"divert: {TOOL}.real is damaged, {TOOL} stays as it is\n", result.stdout)
                self.assertEqual(root.read(TOOL), "patched\n")
                self.assertMissing(root, f"{TOOL}.real")
                self.assertEqual(root.diversions(), {})

    def test_diverted_file_that_is_as_it_should_be(self) -> None:
        # The owner's file is empty; the owner's file was edited, and the one at the path is the same; no package
        # lists the file, so nobody knows its checksum.
        for name, files, original, after in (
            ("empty", {TOOL: ""}, "", ""),
            ("edited", None, "patched\n", "patched\n"),
            ("unknown", {CONFFILE: "id\n"}, "somebody's\n", "somebody's\n"),
        ):
            with self.subTest(name=name):
                root = self.root(self.owner("1", files), self.ours())
                root.write(TOOL, original)
                dpkg_divert(root, "--package", "ours", "--rename", "--divert", f"{TOOL}.real", "--add", TOOL)
                root.write(TOOL, "patched\n")
                self.assertNotIn("divert:", self.ok(root.dpkg("--purge", "ours")).stdout)
                self.assertEqual(root.read(TOOL), after)
                self.assertMissing(root, f"{TOOL}.real")

    def test_no_diverted_file(self) -> None:
        # The owner is there: what stands at the path is its file, put back by a removal that was cut. The owner is
        # gone: it is a file of ours.
        root = self.patched(None)
        gone = self.copy(root)
        self.ok(root.dpkg("--purge", "ours"))
        self.assertEqual(root.read(TOOL), "patched\n")
        self.ok(gone.dpkg("--purge", "owner"))
        self.ok(gone.dpkg("--purge", "ours"))
        self.assertSame(gone, self.root())

    def test_owner_and_ours_removed_together(self) -> None:
        lines = {"hide": f"{HIDDEN} owner", "replace": f"{CONFFILE} owner {OWN}/id\n{TOOL} owner {OWN}/tool"}
        for action in ("--remove", "--purge"):
            for order in (("owner", "ours"), ("ours", "owner")):
                with self.subTest(action=action, order=order):
                    root = self.root(self.owner("1"), self.ours(**lines))
                    self.ok(root.dpkg(action, *order))
                    files = {path for path, entry in snapshot(root).items() if entry[0] != "folder"}
                    if action == "--remove":
                        self.assertEqual(files, {CONFFILE, "/etc/linuxmint/info"})
                        self.ok(root.dpkg("--purge", *order))
                    expected = self.root()
                    if (action, order[0]) == ("--purge", "owner"):
                        # dpkg purges no conffile that is diverted at that moment, whoever diverts it (dpkg 1.22.6).
                        expected.write(CONFFILE, "id 1\n")
                    self.assertSame(root, expected)

    def test_only_its_own_names_are_deleted(self) -> None:
        lines = {"hide": f"{HIDDEN} owner", "replace": f"{CONFFILE} owner {OWN}/id"}
        root = self.root(self.owner("1"), self.ours(**lines))
        for path in (HIDDEN, CONFFILE):
            root.write(f"{path}.caramos-20261005-backup", "a migration's\n")
            root.write(f"{path}.distrib.mine", "somebody's\n")
            for place in (path, f"{path}.distrib"):
                for name in ("new", "out", "orig"):
                    root.write(f"{place}.caramos-{name}", "cut off\n")
        self.ok(root.dpkg("--purge", "ours"))
        expected = self.root(self.owner("1"))
        for path in (HIDDEN, CONFFILE):
            expected.write(f"{path}.caramos-20261005-backup", "a migration's\n")
            expected.write(f"{path}.distrib.mine", "somebody's\n")
        self.assertSame(root, expected)

    def test_purge_long_after_the_removal(self) -> None:
        # In between the files are the administrator's again, whatever they are called.
        root = self.root(self.owner("1"), self.ours(replace=f"{CONFFILE} owner {OWN}/id"))
        self.ok(root.dpkg("--remove", "ours"))
        root.write(f"{CONFFILE}.distrib", "id 1\n")
        root.write(CONFFILE, "administrator's\n")
        before = snapshot(root)
        self.ok(root.dpkg("--purge", "ours"))
        self.assertSame(root, before)

    def test_refused_installation_changes_nothing(self) -> None:
        # Such as the edition guard's: an administrator edited the file and kept the original under dpkg-divert's name.
        ours = self.ours(replace=f"{CONFFILE} owner {OWN}/id")
        for point in ("preinst", "unpack"):
            with self.subTest(fail_at=point):
                root = self.root(self.owner("1"))
                root.write(f"{CONFFILE}.distrib", "id 1\n")
                root.write(CONFFILE, "administrator's\n")
                before = snapshot(root)
                self.assertNotEqual(root.dpkg("--install", str(ours), fail_at=point).returncode, 0)
                self.assertSame(root, before)

    def test_removed_before_configure(self) -> None:
        # dpkg runs no prerm then.
        lines = {"hide": f"{HIDDEN} owner", "replace": f"{CONFFILE} owner {OWN}/id"}
        for action in ("--purge", "--remove"):
            with self.subTest(action=action):
                root = self.root(self.owner("1"), self.ours("1", **lines))
                self.ok(root.dpkg("--unpack", str(self.ours("2", **lines))))
                self.assertEqual(root.status("ours"), "iU")
                self.ok(root.dpkg(action, "ours"))
                self.assertSame(root, self.root(self.owner("1")))

    def test_all_files_taken_by_another_package(self) -> None:
        # dpkg then calls the package disappeared: no prerm runs, and the postrm is told `disappear`. When it is killed
        # there, the next call finishes it.
        lines = {"hide": f"{HIDDEN} owner", "replace": f"{CONFFILE} owner {OWN}/id"}
        start = self.root(self.owner("1"), self.ours(points=fakepkg.FAILPOINTS, **lines))
        listed = (start.admindir / "info/ours.list").read_text(encoding="utf-8").splitlines()
        files = {path: "taken\n" for path in listed if (start.base / path.lstrip("/")).is_file()}
        self.assertGreater(len(files), 3)
        call = ("--force-overwrite", "--install", str(self.owner("1", files, "other")))
        killed = 0
        while True:
            root = self.copy(start)
            result = root.dpkg(*call, kill_at=killed + 1)
            if result.returncode == KILLED:
                killed += 1
                self.ok(root.dpkg(*call))
            else:
                self.assertIn("disappear", self.ok(result).stdout)
            with self.subTest(killed_at=killed if result.returncode == KILLED else None):
                self.assertEqual(root.diversions(), {})
                self.assertEqual((root.read(HIDDEN), root.read(CONFFILE)), ("a 1\n", "id 1\n"))
                self.assertMissing(root, f"{HIDDEN}.distrib", f"{CONFFILE}.distrib")
            if result.returncode != KILLED:
                break
        self.assertGreater(killed, 5)


class WaitingConffileTests(DivertCase):
    """The owner is unpacked with a new conffile, and not configured yet."""

    LINE = f"{CONFFILE} owner {OWN}/id"

    def assertNothingWaits(self, root: FakeRoot) -> None:
        self.assertEqual([path for path in snapshot(root) if ".dpkg-" in path], [])

    def test_conffile_that_waits(self) -> None:
        root = self.root(self.owner("1"))
        self.ok(root.dpkg("--unpack", str(self.owner("2"))))
        root.install(self.ours(replace=self.LINE))
        self.assertEqual(root.status("owner"), "iU")
        self.ok(root.dpkg("--configure", "-a"))
        self.assertNothingWaits(root)
        self.assertEqual(root.read(f"{CONFFILE}.distrib"), "id 2\n")
        command = ["dpkg-query", f"--admindir={root.admindir}", "-W", "-f", "${Conffiles}", "owner"]
        recorded = subprocess.run(command, env=root.env(), capture_output=True, text=True, check=True).stdout
        self.assertEqual(recorded.split(), [CONFFILE, hashlib.md5(b"id 2\n").hexdigest()])
        self.assertEqual(root.read(CONFFILE), "own id\n")
        self.ok(root.dpkg("--purge", "ours"))
        self.assertSame(root, self.root(self.owner("2")))

    def test_purged_while_it_waits(self) -> None:
        root = self.root(self.owner("1"), self.ours(replace=self.LINE))
        self.ok(root.dpkg("--unpack", str(self.owner("2"))))
        self.assertEqual(root.read(f"{CONFFILE}.distrib.dpkg-new"), "id 2\n")
        self.ok(root.dpkg("--purge", "ours"))
        self.ok(root.dpkg("--configure", "-a"))
        self.assertSame(root, self.root(self.owner("2")))

    def test_two_updates_while_it_waits(self) -> None:
        # The first new conffile moved with the path, the second one was unpacked to the diverted name.
        root = self.root(self.owner("1"))
        self.ok(root.dpkg("--unpack", str(self.owner("2"))))
        root.install(self.ours(replace=self.LINE))
        self.ok(root.dpkg("--unpack", str(self.owner("3"))))
        root.install(self.ours("2", replace=self.LINE))
        self.ok(root.dpkg("--configure", "-a"))
        self.assertEqual(root.read(f"{CONFFILE}.distrib"), "id 3\n")
        self.assertNothingWaits(root)

    def test_kept_versions_move_too(self) -> None:
        # dpkg writes the next ones next to the diverted file.
        root = self.root(self.owner("1"))
        root.write(CONFFILE, "edited\n")
        self.ok(root.dpkg(*UNATTENDED, "--install", str(self.owner("2"))))
        root.write(f"{CONFFILE}.dpkg-old", "older\n")
        self.assertEqual(root.read(f"{CONFFILE}.dpkg-dist"), "id 2\n")
        before = self.copy(root)
        root.install(self.ours(replace=self.LINE))
        self.assertMissing(root, f"{CONFFILE}.dpkg-dist", f"{CONFFILE}.dpkg-old")
        self.assertEqual(root.read(f"{CONFFILE}.distrib.dpkg-dist"), "id 2\n")
        self.assertEqual(root.read(f"{CONFFILE}.distrib.dpkg-old"), "older\n")
        self.ok(root.dpkg("--purge", "ours"))
        self.assertSame(root, before)


class ConditionTests(DivertCase):
    """The functions called behind `||`, where sh ignores `set -e`, as lib/patches.sh may: a command that fails and is
    missed is the function's failure, and the file that the owner shipped is still there."""

    COMMON = "".join(f'. "{LIB}/{name}.sh"; ' for name in ("common", "divert"))
    COMMON += "caramos_event=remove; status=0; "
    HELD = f"--package ours --rename --divert {TOOL}.distrib --add {TOOL}"
    LOCAL = f"--local --rename --divert {TOOL}.distrib --add {TOOL}"
    CASES = {
        "divert": ("", f"caramos_divert {TOOL} .distrib owner ''"),
        "divert with a conffile": ("", f"caramos_divert {CONFFILE} .distrib owner ''"),
        "divert a local one": (LOCAL, f"caramos_divert {TOOL} .distrib owner local"),
        "divert after a cut": (HELD, f"caramos_divert {TOOL} .distrib owner ''"),
        "hide": ("", f"caramos_hide {TOOL} owner ''"),
        "replace": ("", f"caramos_replace {TOOL} owner {HIDDEN} ''"),
        "undivert": (HELD, f"caramos_undivert {TOOL}"),
        "undivert all": (HELD, f"caramos_undivert_all {TOOL} .distrib owner '' ''"),
        "keep": (HELD, "caramos_diversions_keep"),
    }

    def machine(self, name: str, diversion: str) -> FakeRoot:
        root = self.root(self.owner("1"))
        self.ok(root.dpkg("--unpack", str(self.owner("2"))))
        if diversion:
            dpkg_divert(root, *diversion.split())
        if name == "divert after a cut":
            (root.base / f"{TOOL}.distrib".lstrip("/")).rename(root.base / TOOL.lstrip("/"))
        return root

    def run_code(self, root: FakeRoot, code: str, number: int, *command: str) -> tuple[str, bool]:
        env = root.env(kill_at=number) | {
            "DPKG_ROOT": str(root.base),
            "DPKG_ADMINDIR": str(root.admindir),
            "DPKG_MAINTSCRIPT_PACKAGE": "ours",
        }
        result = subprocess.run([*command, "sh"], input=code, env=env, capture_output=True, text=True, check=False)
        self.assertEqual((result.returncode, result.stderr.replace(FAKEROOT_INTERRUPTED, "")), (0, ""))
        (root.base / "tmp" / fakepkg.COUNT_FILE).unlink(missing_ok=True)
        hit = root.base / "tmp/caramos-qa-hit"
        reached = hit.exists()
        hit.unlink(missing_ok=True)
        return result.stdout.rpartition("status ")[2].strip(), reached

    def test_every_command_that_fails(self) -> None:
        for name, (diversion, call) in self.CASES.items():
            with self.subTest(call=name):
                code = f"set -e\n{failing_points()}{self.COMMON}\n{call} || status=$?\necho \"status $status\"\n"
                start = self.machine(name, diversion)
                whole = self.copy(start)
                self.assertEqual(self.run_code(whole, code, 1000), ("0", False))
                number, reached, failures = 0, True, 0
                while reached:
                    number += 1
                    root = self.copy(start)
                    status, reached = self.run_code(root, code, number)
                    with self.subTest(number=number):
                        failures += status != "0"
                        if status == "0":
                            self.assertSame(root, whole)
                        path = CONFFILE if CONFFILE in call else TOOL
                        text = "id 1\n" if path == CONFFILE else "tool 2\n"
                        found = [snapshot(root).get(place, ("", 0, ""))[2] for place in (path, f"{path}.distrib")]
                        self.assertIn(text, found)
                        if not diversion and path not in root.diversions():
                            self.assertMissing(root, f"{path}.distrib", f"{path}.distrib.caramos-new")
                        self.assertEqual(self.run_code(root, code, 1000), ("0", False))
                        self.assertSame(root, whole)
                self.assertGreater(failures, 3)

    def test_dpkg_that_does_not_answer(self) -> None:
        """An error of dpkg-query or dpkg-divert is an error, never "no package lists it" or "nobody diverts it"."""
        broken = {
            "dpkg-query -S": 'dpkg-query) case " $* " in *" -S "*) return 2 ;; esac ;;',
            "dpkg-divert --truename": 'dpkg-divert) case " $* " in *" --truename "*) return 2 ;; esac ;;',
            "dpkg-divert --listpackage": 'dpkg-divert) case " $* " in *" --listpackage "*) return 2 ;; esac ;;',
            "dpkg-divert --list": 'dpkg-divert) case " $* " in *" --list "*) return 2 ;; esac ;;',
        }
        for name, (diversion, call) in self.CASES.items():
            for program, answer in broken.items():
                if program == "dpkg-divert --list" and "keep" not in call and "all" not in call:
                    continue
                if program == "dpkg-divert --truename" and not diversion:
                    continue
                if program == "dpkg-query -S" and not (diversion and "--package" in diversion):
                    continue
                with self.subTest(call=name, program=program):
                    root = self.machine(name, diversion)
                    before = self.copy(root)
                    # An alias, because sh has no function with a - in its name.
                    code = (
                        f"set -e\nqa_run() {{ case $1 in {answer} esac; command \"$@\"; }}\n"
                        "alias dpkg-query='qa_run dpkg-query' dpkg-divert='qa_run dpkg-divert'\n"
                        f"{self.COMMON}\n{call} 2>/dev/null || status=$?\necho \"status $status\"\n"
                    )
                    self.assertNotEqual(self.run_code(root, code, 1000)[0], "0")
                    if name != "undivert all" or program != "dpkg-divert --list":  # asked after the declared paths
                        self.assertSame(root, before)

    def test_owner_and_group(self) -> None:
        # In one fakeroot from the beginning to the end: it forgets who owns a file when it ends.
        for path in (TOOL, CONFFILE):
            for call in (f"caramos_hide {path} owner ''", f"caramos_replace {path} owner {HIDDEN} ''"):
                with self.subTest(path=path, call=call):
                    ours = "" if "hide" in call else HIDDEN
                    code = (
                        f"set -e\n{self.COMMON}\nchown 33:34 \"$DPKG_ROOT{path}\"\nchmod 640 \"$DPKG_ROOT{path}\"\n"
                        f"{call}\nthere=$(stat -c '%u:%g %a' \"$DPKG_ROOT{path}.distrib\")\n"
                        f"caramos_undivert_all {path} .distrib owner '' '{ours}'\n"
                        f"echo \"status $there, $(stat -c '%u:%g %a' \"$DPKG_ROOT{path}\")\"\n"
                    )
                    root = self.machine("", "")
                    self.assertEqual(self.run_code(root, code, 1000, "fakeroot")[0], "33:34 640, 33:34 640")

    def test_what_it_returns(self) -> None:
        code = f"set -e\n{self.COMMON}\ncaramos_divert {TOOL} .distrib owner '' || status=$?\necho \"status $status\"\n"
        for diversion, expected in (("", "0"), (self.HELD, "0"), (self.LOCAL, "1")):
            root = self.machine("", diversion)
            before = self.copy(root)
            with self.subTest(diversion=diversion):
                self.assertEqual(self.run_code(root, code, 1)[0], expected)
                if expected == "1":
                    self.assertSame(root, before)


# --- cut anywhere ------------------------------------------------------------------------------------------------

MONITOR = "/usr/share/x/monitor"  # hidden by a migration's local diversion, with nothing at the path
LINK = "/usr/share/x/link"  # a link that the owner ships
LOOSE = "/usr/share/x/loose"  # a file that no package lists
WRAPPER = "old wrapper\n"  # what a migration put at the path of a local diversion
STATUS = "${Package} ${db:Status-Abbrev} ${Version} ${Config-Version} ${Conffiles} ${Triggers-Pending}\n"
CONFIGURE = ("--configure", "-a")
# A sweep takes about a minute of processor time.
ALL_SWEEPS = os.environ.get("CARAMOS_SWEEPS") == "all"

Call = tuple[str, ...]


@dataclass(frozen=True)
class State:
    """What a dpkg call left. From two equal states the next call leaves two equal ones."""

    files: Snapshot
    diversions: dict[str, tuple[str, str]]
    packages: str

    @classmethod
    def of(cls, root: FakeRoot) -> State:
        command = ["dpkg-query", f"--admindir={root.admindir}", "-W", "-f", STATUS]
        packages = subprocess.run(command, env=root.env(), capture_output=True, text=True, check=True)
        return cls(snapshot(root), root.diversions(), packages.stdout)


@dataclass(frozen=True)
class Scene:
    """A call that is to be cut, and what may stand at the paths of other packages at any moment."""

    start: Path
    call: Call
    failing: bool  # the n-th command fails; else dpkg and the script are killed before it
    dangling: bool  # dpkg has deleted our own files before the first of our scripts runs
    originals: dict[str, tuple[tuple[str, int, str], ...]]  # target -> its owner's files, or what somebody wrote
    dropped: tuple[str, ...]  # the targets that only the installed version has a line for


@dataclass(frozen=True)
class Cut:
    """What is left of the call that was cut at the n-th command. `reached`: it has that many."""

    scene: Scene
    number: int
    base: Path
    reached: bool
    returncode: int
    output: str
    state: State

    def __str__(self) -> str:
        return f"{'failed' if self.scene.failing else 'killed'} at {self.number}"


@dataclass(frozen=True)
class Way:
    """dpkg calls that may follow, and the state they leave when nothing was cut before."""

    name: str
    calls: tuple[Call, ...]
    end: State


def cut_at(scene: Scene, base: Path, number: int) -> Cut:
    root = copy_of(scene.start, base)
    result = root.dpkg(*scene.call, kill_at=number)
    reached = result.returncode == KILLED
    if scene.failing:
        hit = root.base / "tmp/caramos-qa-hit"
        reached = hit.exists()
        hit.unlink(missing_ok=True)
    return Cut(scene, number, root.base, reached, result.returncode, result.stdout + result.stderr, State.of(root))


def not_whole(state: State, scene: Scene) -> list[str]:
    """What is wrong at this very moment. The original of each target is whole, at the path or at its diverted name, and
    whoever opens a replaced one reads a file with content."""
    problems = []
    for target, originals in scene.originals.items():
        for path, (_, mode, _) in state.files.items():
            if path.startswith((f"{target}.caramos-", f"{target}.distrib")) and mode & ~max(o[1] for o in originals):
                problems.append(f"{path} is open to more people than {target}: {mode:o}")
        here, there = (state.files.get(path) for path in (target, f"{target}.distrib"))
        if here in originals:
            continue
        if there not in originals:
            problems.append(f"{target}: the original is gone, there are {here} and {there}")
        if target in (CONFFILE, TOOL):
            if here is None or here[0] == "file" and here[2] != WRAPPER:
                problems.append(f"{target} is {here}")
            elif here[0] == "link" and f"{OWN}/{Path(target).name}" not in state.files and not scene.dangling:
                problems.append(f"{target} leads nowhere")
    return problems


def go_on(cut: Cut, way: Way, base: Path) -> list[str]:
    """Take this way from the cut root, and say what is not as it would be without the cut."""
    root = copy_of(cut.base, base)
    problems = []
    for call in way.calls:
        result = root.dpkg(*call)
        if result.returncode:
            problems.append(f"{call}: exit status {result.returncode}: {result.stdout}{result.stderr}")
        state = State.of(root)
        problems += [f"{call}: {problem}" for problem in not_whole(state, cut.scene)]
        if call == CONFIGURE and "ours ii" in state.packages:
            problems += [f"{call}: {path} is left" for path in state.files if ".caramos-" in path]
    shutil.rmtree(root.base)
    files, diversions = expected_end(cut, way, state)
    problems += differences(state.files, files)
    if (state.diversions, state.packages) != (diversions, way.end.packages):
        problems.append(f"{state.diversions}, {state.packages}, not {diversions}, {way.end.packages}")
    return [f"{cut}, then {way.name}: {problem}" for problem in problems]


def expected_end(cut: Cut, way: Way, state: State) -> tuple[Snapshot, dict[str, tuple[str, str]]]:
    """The end of the way without the cut, but for three things."""
    files, diversions = dict(way.end.files), dict(way.end.diversions)
    if PURGE in way.calls:
        for target, (diverted, by) in cut.state.diversions.items():
            if by == "LOCAL":
                # Not taken over yet: it stays as it was, with the owner's file at the diverted name.
                diversions[target] = (diverted, by)
                files[diverted] = files.pop(target)
                if target in cut.state.files:
                    files[target] = cut.state.files[target]
    for target, originals in cut.scene.originals.items():
        copy = f"{target}.distrib"
        left = cut.state.files.get(copy)
        if target not in cut.state.diversions and left in originals and state.files.get(copy) == left:
            # Cut between a diversion and the second copy that comes before or goes after it. When the owner's file has
            # changed since, or the package has no line for it any more, nothing tells that this one is ours: it stays.
            # (A command that only failed is no reason: the script deletes the copy itself.)
            changed = state.files.get(target) != cut.state.files.get(target) and not cut.scene.failing
            if copy not in files and (changed or target in cut.scene.dropped):
                files[copy] = left
    # And what nobody knows any more goes to .dpkg-old when something takes its place: the owner's former file that was
    # at one of the two names when the owner's update came, and what a migration had put at the path of its local
    # diversion, once that is not the migration's any more.
    for target, originals in cut.scene.originals.items():
        if cut.state.diversions.get(target, ("", ""))[1] == "LOCAL":
            continue
        for path in (f"{target}.dpkg-old", f"{target}.distrib.dpkg-old"):
            entry = state.files.get(path)
            if path in files or entry not in (cut.state.files.get(target), cut.state.files.get(f"{target}.distrib")):
                continue
            former = entry in originals and entry not in (files.get(target), files.get(f"{target}.distrib"))
            if former or entry is not None and entry[2] == WRAPPER:
                files[path] = entry
    return files, diversions


class KilledAnywhereTests(DivertCase):
    """Every script killed before each command that changes a file, and each such command failing as on a full disk.
    From every state that this leaves: what a person or the next update may do."""

    # Two sets of paths, and the lines of our versions 1 and 2 for them. Version 2 has one line less, and in the usual
    # set the hidden file becomes a replaced one.
    TARGETS = {"usual": (HIDDEN, CONFFILE, TOOL), "odd": (MONITOR, LINK, LOOSE)}
    LINES = {
        "usual": (
            {
                "hide": f"{HIDDEN} owner",
                "replace": f"{CONFFILE} owner {OWN}/id\n{TOOL} owner {OWN}/tool local:.distrib",
            },
            {"replace": f"{HIDDEN} owner {OWN}/id\n{TOOL} owner {OWN}/tool local:.distrib"},
        ),
        "odd": (
            {"hide": f"{MONITOR} owner local:.distrib\n{LINK} owner\n{LOOSE} owner"},
            {"hide": f"{LINK} owner\n{LOOSE} owner"},
        ),
    }

    paths = "usual"

    def setUp(self) -> None:
        super().setUp()
        self.update = self.owner("2", self.files("2"))

    @staticmethod
    def files(version: str) -> dict[str, Content]:
        return owner_files(version) | {MONITOR: f"monitor {version}\n", LINK: ("a.conf",)}

    def machine(self, *installed: Path, old: bool = True) -> FakeRoot:
        """A computer with CaramOS 1.x, or (`old` False) with Linux Mint; then `installed`, one after the other.
        Somebody edited one of the owner's files there: what dpkg recorded does not say that it is an original."""
        root = self.root(self.owner("1", self.files("1")))
        root.write(HIDDEN, "a, edited\n")
        root.write(LOOSE, "loose\n", 0o600)
        if old and self.paths == "usual":
            old_local_diversion(root, TOOL, WRAPPER)
        elif old:
            old_local_diversion(root, MONITOR, None)
        for deb in installed:
            root.install(deb)
        return root

    def updated(self) -> FakeRoot:
        return self.machine(self.update, old=False)

    def sweep(
        self,
        start: Callable[[Path, Path], FakeRoot],
        call: Callable[[Path, Path], Call],
        *,
        paths: str = "usual",
        clean: Callable[[], FakeRoot] | None = None,
        newest: bool = False,
        dangling: bool = False,
        lost: bool = False,
    ) -> None:
        """Cut the call at every command, and take every way from there. `start` and `call` get our versions 1 and 2.
        `clean`: the computer in the end when our package is purged. `newest`: whoever installs it again takes version
        2, not 1. `lost`: the call removes the owner too, and its files with it."""
        self.paths = paths
        computers = [snapshot(root) for root in (self.machine(old=False), self.updated())]
        originals = {
            path: tuple(files[path] for files in computers)
            for path in self.TARGETS[self.paths]
            if path == LOOSE or not lost
        }
        scenes = []
        for points in (fakepkg.FAILPOINTS, failing_points()):
            debs = [self.ours(f"{n}", points=points, **lines) for n, lines in enumerate(self.LINES[self.paths], 1)]
            dropped = {"usual": (CONFFILE,), "odd": (MONITOR,)}[paths] if newest else ()
            scenes.append(Scene(start(*debs).base, call(*debs), len(scenes) > 0, dangling, originals, dropped))
            if len(scenes) == 1:
                ways = self.ways(scenes[0], debs[newest], clean() if clean else self.machine(old=False))
        whole = self.uncut(scenes[0])
        folder = self.folder("sweep")
        workers = pool_workers()
        problems = []
        with ProcessPoolExecutor(workers) as pool:
            reached: list[Cut] = []
            for scene in scenes:
                cuts: list[Cut] = []
                while not cuts or cuts[-1].reached:
                    numbers = range(len(cuts) + 1, len(cuts) + workers + 1)
                    places = [folder / f"{scene.failing}{number}" for number in numbers]
                    cuts += pool.map(cut_at, repeat(scene), places, numbers)
                points = [cut for cut in cuts if cut.reached]
                self.assertGreater(len(points), 0)
                self.assertEqual([cut.number for cut in points], list(range(1, len(points) + 1)))
                for cut in cuts:
                    if cut.returncode != 0 and not cut.reached:
                        problems.append(f"{cut}: exit status {cut.returncode}: {cut.output}")
                    if cut.returncode == 0 and cut.state != whole:
                        problems.append(f"{cut}: exit status 0, but {differences(cut.state.files, whole.files)}")
                    problems += [f"{cut}: {problem}" for problem in not_whole(cut.state, scene)]
                reached += points
            different = {repr(cut.state): cut for cut in reversed(reached)}.values()
            jobs = [(cut, way, folder / f"{cut}, {way.name}") for cut in different for way in ways]
            for found in pool.map(go_on, *zip(*jobs)):
                problems += found
        shutil.rmtree(folder)
        failed = sum(cut.scene.failing for cut in reached)
        self.swept(scenes[0].call, len(reached) - failed, failed, len(different), problems)
        self.assertEqual(problems[:20], [], f"{len(problems)} problems")

    def swept(self, call: Call, killed: int, failed: int, states: int, problems: list[str]) -> None:
        """For a person who wants to know how many there are."""

    def uncut(self, scene: Scene, *calls: Call) -> State:
        self.count += 1
        root = copy_of(scene.start, self.tmp / f"root{self.count}")
        for call in (scene.call, *calls):
            self.ok(root.dpkg(*call))
        return State.of(root)

    def ways(self, scene: Scene, ours: Path, clean: FakeRoot) -> list[Way]:
        install, update = ("--install", str(ours)), (*UNATTENDED, "--install", str(self.update))
        # The owner may be only unpacked where the call was cut: what counts is what there is in the end.
        waits = FakeRoot(scene.start).status("owner") == "iU" or str(self.update) in scene.call
        end = [CONFIGURE] if waits else []
        ways = {
            "repaired": (CONFIGURE, scene.call),
            "purged": (PURGE, *end),
            "installed again": (install, *end),
            "updated": (update, install),
            "updated, purged": (update, PURGE),
        }
        self.assertEqual(self.uncut(scene, *ways["purged"]), State.of(clean))
        return [Way(name, calls, self.uncut(scene, *calls)) for name, calls in ways.items()]

    def removed(self, ours: Path) -> FakeRoot:
        root = self.machine(ours)
        self.ok(root.dpkg("--remove", "ours"))
        return root

    def unpacked(self, root: FakeRoot, *debs: Path) -> FakeRoot:
        self.ok(root.dpkg("--unpack", *map(str, debs)))
        return root

    def test_install(self) -> None:
        self.sweep(lambda ours, _: self.machine(), lambda ours, _: ("--install", str(ours)))

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_install_on_mint(self) -> None:
        self.sweep(lambda ours, _: self.machine(old=False), lambda ours, _: ("--install", str(ours)))

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_install_odd_paths(self) -> None:
        self.sweep(lambda ours, _: self.machine(), lambda ours, _: ("--install", str(ours)), paths="odd")

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_install_again(self) -> None:
        for paths in self.TARGETS:
            with self.subTest(paths=paths):
                self.sweep(lambda ours, _: self.machine(ours), lambda ours, _: ("--install", str(ours)), paths=paths)

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_install_after_a_removal(self) -> None:
        self.sweep(lambda ours, _: self.removed(ours), lambda ours, _: ("--install", str(ours)))

    def test_install_while_a_conffile_waits(self) -> None:
        self.sweep(
            lambda ours, _: self.unpacked(self.machine(), self.update),
            lambda ours, _: ("--install", str(ours)),
            clean=self.updated,
        )

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_configure_everything(self) -> None:
        self.sweep(
            lambda ours, _: self.unpacked(self.machine(), ours, self.update),
            lambda ours, _: CONFIGURE,
            clean=self.updated,
        )

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_install_with_the_owners_update(self) -> None:
        for name, call in (
            ("owner first", lambda ours, _: ("--install", str(self.update), str(ours))),
            ("ours first", lambda ours, _: ("--install", str(ours), str(self.update))),
        ):
            with self.subTest(name):
                self.sweep(lambda ours, _: self.machine(), call, clean=self.updated)

    def test_upgrade(self) -> None:
        self.sweep(lambda old, _: self.machine(old), lambda _, new: ("--install", str(new)), newest=True)

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_upgrade_odd_paths(self) -> None:
        self.sweep(lambda old, _: self.machine(old), lambda _, new: ("--install", str(new)), newest=True, paths="odd")

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_downgrade(self) -> None:
        self.sweep(lambda _, new: self.machine(new), lambda old, _: ("--install", str(old)))

    def test_remove(self) -> None:
        self.sweep(lambda ours, _: self.machine(ours), lambda ours, _: ("--remove", "ours"))

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_purge(self) -> None:
        self.sweep(lambda ours, _: self.machine(ours), lambda ours, _: ("--purge", "ours"))

    def test_purge_odd_paths(self) -> None:
        self.sweep(lambda ours, _: self.machine(ours), lambda ours, _: ("--purge", "ours"), paths="odd")

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_purge_after_the_removal(self) -> None:
        self.sweep(lambda ours, _: self.removed(ours), lambda ours, _: ("--purge", "ours"))

    def test_purge_before_configure(self) -> None:
        # dpkg runs no prerm, and has deleted our own files when it runs the postrm: a link of ours leads nowhere from
        # there until the script comes to it.
        self.sweep(
            lambda old, new: self.unpacked(self.machine(old), new),
            lambda old, new: ("--purge", "ours"),
            newest=True,
            dangling=True,
        )

    def test_purge_while_a_conffile_waits(self) -> None:
        self.sweep(
            lambda ours, _: self.unpacked(self.machine(ours), self.update),
            lambda ours, _: ("--purge", "ours"),
            clean=self.updated,
        )

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_purge_after_the_owner(self) -> None:
        # In one call. The other way round it is a purge of ours, and then nothing of ours runs any more.
        def clean() -> FakeRoot:
            root = self.machine(old=False)
            self.ok(root.dpkg("--purge", "owner"))
            if self.paths == "usual":
                root.write(CONFFILE, "id 1\n")  # dpkg purges no conffile that is diverted
            return root

        for paths in self.TARGETS:
            with self.subTest(paths=paths):
                self.sweep(
                    lambda ours, _: self.machine(ours),
                    lambda ours, _: ("--purge", "owner", "ours"),
                    paths=paths,
                    clean=clean,
                    lost=True,
                )

    def test_nothing_runs_at_an_owners_update(self) -> None:
        root = self.machine(self.ours(**self.LINES["usual"][0]))
        self.ok(root.dpkg("--install", str(self.update), kill_at=1))
        self.ok(root.dpkg(*PURGE))
        self.assertSame(root, self.updated())

    def test_failed_upgrade(self) -> None:
        # dpkg calls the new version's postrm and the old one's postinst with abort-upgrade.
        old, new = (self.ours(f"{n}", **lines) for n, lines in enumerate(self.LINES["usual"], 1))
        before, after = (State.of(self.machine(*debs)) for debs in ((old,), (old, new)))
        for point in ("preinst", "unpack", "postinst"):
            with self.subTest(fail_at=point):
                root = self.machine(old)
                self.assertNotEqual(root.dpkg("--install", str(new), fail_at=point).returncode, 0)
                if point != "postinst":
                    self.assertEqual(State.of(root), before)
                self.ok(root.dpkg(*CONFIGURE))
                self.ok(root.dpkg("--install", str(new)))
                self.assertEqual(State.of(root), after)


if __name__ == "__main__":
    unittest.main()
