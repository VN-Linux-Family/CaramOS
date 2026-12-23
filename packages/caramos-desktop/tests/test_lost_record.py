"""lib/adopt.sh after a power cut that kept dpkg from recording a file in /etc.

dpkg gives its version of a configuration file its name, and notes the checksum after that. Cut in between, it never
notes it: `dpkg --configure -a` finishes the package, and the status says `newconffile` until the package's next version.
That one then takes the file for a person's and keeps it, and lays one down again that a person had deleted. The preinst
asks the installed version's postinst for the checksum instead: a file that nobody touched gives way, and one that a
person edited, deleted, linked away or diverted stays as they left it.

All with the real dpkg, and the scripts that the real tools/maintscripts.py composed.
"""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from collections.abc import Callable, Iterable
from pathlib import Path

from fakepkg import PACKAGE_DIR, composed_deb, failpoints, recomposed, repacked
from harness import KILLED, FakeRoot, debs, ota_deb
from test_adopt import CONF, KEYS, SWEEP_END, RootCase, said

PAYLOAD = PACKAGE_DIR / "payload"
PACKAGES = ("caramos-branding", "caramos-settings-cinnamon", "caramos-settings-common", "caramos-settings-xfce")
OTHER = "/etc/other.conf"
FIRST, SECOND, THIRD, MINE = "first\n", "second\n", "third\n", "mine\n"
DELETED = "/var/lib/caramos/deleted"


def shipped(top: Path) -> dict[str, bytes]:
    """What a package ships in /etc, from its payload or its unpacked .deb: path -> content."""
    files = [path for path in (top / "etc").rglob("*") if path.is_file() and not path.is_symlink()]
    return {f"/{path.relative_to(top)}": path.read_bytes() for path in sorted(files)}


class LostRecordCase(RootCase):
    def there(self, root: FakeRoot, path: str) -> bool:
        file = root.base / path.lstrip("/")
        return file.exists() or file.is_symlink()

    def dpkg(self, root: FakeRoot, *args: str, options: tuple[str, ...] = FakeRoot.UNATTENDED) -> list[str]:
        """The call has to succeed; returns the lines of the log that the adoption wrote."""
        result = root.dpkg(*options, *args)
        self.assert_succeeded(result)
        return said(result)

    def cut(self, deb: Path, *paths: str) -> FakeRoot:
        """The package went in, and a power cut took dpkg's record of these files; the start after it configured it."""
        root = self.new_root()
        root.cut_before_the_record(deb, *paths)
        self.dpkg(root, "--configure", "-a")
        self.assertEqual(sorted(root.without_record()), sorted(paths), "dpkg notes the checksum after all")
        return root

    def assert_clean(self, root: FakeRoot, without_record: Iterable[str] = ()) -> None:
        """dpkg has all of its records again, and nothing of the adoption is left."""
        self.assertEqual(sorted(root.without_record()), sorted(without_record))
        left = [path for path in root.leftovers() if "caramos-adopt" in path or path.startswith(DELETED[1:])]
        self.assertEqual(left, [])


class EveryFileTests(LostRecordCase):
    """Each file that the packages ship in /etc, in a version with another content."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.files = {package: shipped(PAYLOAD / package) for package in PACKAGES}
        cls.versions = {
            (package, version): composed_deb(
                cls.debs, package, {path: content + tail for path, content in files.items()}, version=version
            )
            for package, files in cls.files.items()
            for version, tail in (("1", b""), ("2", b"# 2\n"), ("3", b"# 3\n"))
        }

    def each(self, change: Callable[[FakeRoot, str], object], check: Callable[[FakeRoot, str], object], *,
             noted: bool = True) -> None:
        """Half of a package's files are cut in one root and half in the other: dpkg records the rest, as after a real
        cut. `change` is what a person does to a file afterwards; then come two more versions."""
        for package, files in self.files.items():
            for half in (0, 1):
                paths = list(files)[half::2]
                self.assertTrue(paths, package)
                with self.subTest(package, half=half):
                    root = self.cut(self.versions[package, "1"], *paths)
                    for path in paths:
                        change(root, path)
                    for version in "23":
                        root.version = version
                        self.dpkg(root, "--install", str(self.versions[package, version]))
                        for path in files:
                            with self.subTest(path=path, version=version):
                                if path in paths:
                                    check(root, path)
                                else:
                                    self.assert_new(root, path)
                        self.assert_clean(root, () if noted else paths)

    def assert_new(self, root: FakeRoot, path: str) -> None:
        content = next(files[path] for files in self.files.values() if path in files)
        file = root.base / path.lstrip("/")
        self.assertEqual(file.read_bytes(), content + f"# {root.version}\n".encode())
        self.assertEqual([other.name for other in file.parent.glob(f"{file.name}.*") if f"{path}{other.suffix}" not in
                          self.all_paths()], [])

    def all_paths(self) -> set[str]:
        return {path for files in self.files.values() for path in files}

    def test_there_are_files(self) -> None:
        self.assertGreater(len(self.all_paths()), 35)
        for path in ("/etc/profile.d/caramos-fcitx5.sh", "/etc/default/grub.d/60_caramos.cfg",
                     "/etc/xdg/autostart/org.fcitx.Fcitx5.desktop"):
            self.assertIn(path, self.all_paths())

    def test_untouched(self) -> None:
        self.each(lambda root, path: None, self.assert_new)

    def test_edited(self) -> None:
        def check(root: FakeRoot, path: str) -> None:
            self.assertEqual((root.read(path), self.mode(root, path)), (MINE, 0o600))

        self.each(lambda root, path: root.write(path, MINE, mode=0o600), check)

    def test_deleted(self) -> None:
        self.each(lambda root, path: (root.base / path.lstrip("/")).unlink(),
                  lambda root, path: self.assertFalse(self.there(root, path)))

    def test_linked_to_nothing(self) -> None:
        def link(root: FakeRoot, path: str) -> None:
            file = root.base / path.lstrip("/")
            file.unlink()
            file.symlink_to("/dev/null")

        # dpkg notes no checksum for a link to something that is no file, at no version.
        self.each(link, lambda root, path: self.assertEqual(
            (root.base / path.lstrip("/")).readlink(), Path("/dev/null")), noted=False)

    def test_diverted(self) -> None:
        """An administrator moved the file away with dpkg-divert, and has one of their own there, or none."""
        def divert(root: FakeRoot, path: str) -> None:
            command = ["fakeroot", "dpkg-divert", "--root", str(root.base), "--admindir", str(root.admindir), "--local",
                       "--rename", "--divert", f"{path}.away", "--add", path]
            subprocess.run(command, check=True, capture_output=True)
            if len(path) % 2:
                root.write(path, MINE)

        def check(root: FakeRoot, path: str) -> None:
            if len(path) % 2:
                self.assertEqual(root.read(path), MINE)
            else:
                self.assertFalse(self.there(root, path))
            self.assertTrue(self.there(root, f"{path}.away"))

        self.each(divert, check)


class LostRecordTests(LostRecordCase):
    """The same with small packages, for everything that dpkg calls the preinst for."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.one, cls.two, cls.three = (cls.package(version, content)
                                       for version, content in (("1", FIRST), ("2", SECOND), ("3", THIRD)))
        # dpkg also calls scripts of the installed version, so that one can be killed too.
        cls.before, cls.failing = failpoints(cls.one, cls.debs), failpoints(cls.two, cls.debs)

    @classmethod
    def package(cls, version: str, content: str) -> Path:
        return composed_deb(cls.debs, "p", {CONF: content, KEYS: f"[a]\nkey='{version}'\n", OTHER: "same\n"},
                            version=version)

    def test_nobody_is_asked(self) -> None:
        """A person's apt has no options that answer dpkg's question. Its input is closed here: a question fails."""
        root = self.cut(self.one, CONF, KEYS)
        self.assertEqual(self.dpkg(root, "--install", str(self.two), options=()),
                         [f"adopt: took over {KEYS}", f"adopt: took over {CONF}"])
        self.assertEqual((root.read(CONF), self.beside(root), self.beside(root, KEYS)), (SECOND, {}, {}))
        self.assertEqual(self.dpkg(root, "--install", str(self.three), options=()), [])
        self.assertEqual(root.read(CONF), THIRD)

    def test_the_rights_stay(self) -> None:
        # chmod 600 switches a login entry off: the content is the package's all the same.
        root = self.cut(self.one, CONF)
        (root.base / CONF.lstrip("/")).chmod(0o600)
        self.dpkg(root, "--install", str(self.two))
        self.assertEqual((root.read(CONF), self.mode(root)), (SECOND, 0o600))

    def test_the_same_version_again(self) -> None:
        for name, change, expected in (
            ("untouched", lambda root: None, FIRST),
            ("edited", lambda root: root.write(CONF, MINE), MINE),
            ("deleted", lambda root: (root.base / CONF.lstrip("/")).unlink(), None),
        ):
            with self.subTest(name):
                root = self.cut(self.one, CONF)
                change(root)
                for deb in (self.one, self.two):
                    self.dpkg(root, "--install", str(deb))
                    now = root.read(CONF) if self.there(root, CONF) else None
                    self.assertEqual(now, SECOND if deb == self.two and expected == FIRST else expected)
                    self.assert_clean(root)

    def test_a_version_that_fails(self) -> None:
        """dpkg goes back to version 1, and version 2 comes again later."""
        for name, change, before, after in (
            ("untouched", lambda root: None, FIRST, SECOND),
            ("edited", lambda root: root.write(CONF, MINE), MINE, MINE),
            ("deleted", lambda root: (root.base / CONF.lstrip("/")).unlink(), None, None),
        ):
            for fail_at in ("preinst", "unpack"):
                with self.subTest(name, fail_at=fail_at):
                    root = self.cut(self.one, CONF)
                    change(root)
                    result = root.dpkg(*FakeRoot.UNATTENDED, "--install", str(self.failing), fail_at=fail_at)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(root.read(CONF) if self.there(root, CONF) else None, before)
                    self.assertEqual(self.beside(root), {})
                    self.assertFalse(self.there(root, DELETED))
                    self.dpkg(root, "--configure", "-a")
                    self.assertEqual(root.status("p"), "ii")
                    self.dpkg(root, "--install", str(self.two))
                    self.assertEqual(root.read(CONF) if self.there(root, CONF) else None, after)
                    self.assert_clean(root)

    def test_killed_anywhere(self) -> None:
        """A second power cut in the next version, at every command of its scripts, then the install once more."""
        for name, change, expected in (("untouched", lambda root: None, SECOND),
                                       ("deleted", lambda root: (root.base / CONF.lstrip("/")).unlink(), None)):
            for number in range(1, SWEEP_END):
                with self.subTest(name, kill_at=number):
                    root = self.cut(self.before, CONF, KEYS)
                    change(root)
                    result = root.dpkg(*FakeRoot.UNATTENDED, "--install", str(self.failing), kill_at=number)
                    if result.returncode != KILLED:
                        self.assert_succeeded(result)
                    self.dpkg(root, "--configure", "-a")
                    self.dpkg(root, "--install", str(self.two))
                    self.assertEqual(root.read(CONF) if self.there(root, CONF) else None, expected)
                    self.assertEqual((root.read(KEYS), self.beside(root), self.beside(root, KEYS)),
                                     ("[a]\nkey='2'\n", {}, {}))
                    self.assert_clean(root)
                if result.returncode != KILLED:
                    break
            self.assertIn(number, range(3, SWEEP_END - 1))

    def test_the_next_version_is_cut_too(self) -> None:
        """Version 2 loses its record as well; version 3 comes over it."""
        for name, change, expected in (
            ("untouched", lambda root: None, THIRD),
            ("edited", lambda root: root.write(CONF, MINE), MINE),
            ("deleted", lambda root: (root.base / CONF.lstrip("/")).unlink(), None),
        ):
            with self.subTest(name):
                root = self.cut(self.one, CONF)
                change(root)
                self.dpkg(root, "--unpack", str(self.two))
                new = root.base / f"{CONF}.dpkg-new".lstrip("/")
                new.rename(new.with_name(new.name.replace("new", "dist") if name == "edited" else Path(CONF).name))
                self.dpkg(root, "--configure", "-a")
                self.assertEqual(root.without_record(), [CONF])
                self.assertEqual(root.read(CONF) if self.there(root, CONF) else None,
                                 {"untouched": SECOND, "edited": MINE, "deleted": None}[name])
                self.dpkg(root, "--install", str(self.three))
                self.assertEqual(root.read(CONF) if self.there(root, CONF) else None, expected)
                self.assert_clean(root)

    def test_a_file_that_was_never_laid_down_comes(self) -> None:
        """Without a record and without the file too, but nobody deleted anything."""
        for name, calls in (
            ("unpacked", [("--unpack", self.one)]),
            ("the first install failed", [("--unpack", self.one), ("--remove", "p")]),
        ):
            with self.subTest(name):
                root = self.new_root()
                for call in calls:
                    self.dpkg(root, *map(str, call))
                self.dpkg(root, "--install", str(self.two))
                self.assertEqual((root.read(CONF), root.read(OTHER)), (SECOND, "same\n"))
                self.assert_clean(root)
        with self.subTest("the next version fails before the first is configured"):
            root = self.new_root()
            self.dpkg(root, "--unpack", str(self.one))
            self.assertNotEqual(root.dpkg("--install", str(self.failing), fail_at="unpack").returncode, 0)
            self.dpkg(root, "--configure", "-a")
            self.assertFalse(self.there(root, CONF))
            self.dpkg(root, "--install", str(self.two))
            self.assertEqual((root.read(CONF), root.read(OTHER)), (SECOND, "same\n"))

    def test_a_missing_file_that_was_asked_for_comes(self) -> None:
        """--force-confmiss: caramos-convert repairs a computer with it."""
        for deb, content in ((self.one, FIRST), (self.two, SECOND)):
            with self.subTest(content):
                root = self.cut(self.one, CONF)
                (root.base / CONF.lstrip("/")).unlink()
                self.dpkg(root, "--force-confmiss", "--install", str(deb))
                self.assertEqual(root.read(CONF), content)
                self.assert_clean(root)

    def test_removed_and_installed_again(self) -> None:
        for name, change, expected in (
            ("edited", lambda root: root.write(CONF, MINE), MINE),
            ("deleted", lambda root: (root.base / CONF.lstrip("/")).unlink(), None),
        ):
            with self.subTest(name):
                root = self.cut(self.one, CONF)
                change(root)
                self.dpkg(root, "--remove", "p")
                self.dpkg(root, "--install", str(self.two))
                self.assertEqual(root.read(CONF) if self.there(root, CONF) else None, expected)
                self.assert_clean(root)

    def test_purged_and_installed_again(self) -> None:
        root = self.cut(self.one, CONF)
        (root.base / CONF.lstrip("/")).unlink()
        root.purge("p")
        self.assertFalse(self.there(root, "/var/lib/caramos"))
        self.dpkg(root, "--install", str(self.two))
        self.assertEqual(root.read(CONF), SECOND)


class BuiltPackageTests(LostRecordCase):
    """The built packages with all of their scripts, and a next version of them that changes every file in /etc."""

    def test_the_next_version(self) -> None:
        for deb in debs():
            package = deb.name.partition("_")[0]
            if package not in PACKAGES:
                continue
            tmp = tempfile.TemporaryDirectory(prefix="caramos-lost-record-")
            self.addCleanup(tmp.cleanup)
            changed, later = Path(tmp.name, "changed"), Path(tmp.name, "later")
            unpacked = Path(tmp.name, "unpacked")
            for folder in (changed, later, unpacked):
                folder.mkdir()
            subprocess.run(["dpkg-deb", "-x", str(deb), str(unpacked)], check=True)
            files = shipped(unpacked)
            self.assertGreater(len(files), 1)

            def change(tree: Path, files: dict[str, bytes] = files) -> None:
                for path, content in files.items():
                    (tree / path.lstrip("/")).write_bytes(content + b"# 2\n")

            second = recomposed(repacked(deb, changed, "", change), package, later, "+later")
            for half in (0, 1):
                paths = list(files)[half::2]
                with self.subTest(package, half=half):
                    root = self.new_root()
                    root.extract(ota_deb())
                    root.mint("Xfce" if package.endswith("xfce") else "Cinnamon")
                    root.cut_before_the_record(deb, *paths)
                    self.dpkg(root, "--configure", "-a")
                    self.assertEqual(sorted(root.without_record()), sorted(paths))
                    lines = self.dpkg(root, "--install", str(second))
                    self.assertEqual(sorted(lines), sorted(f"adopt: took over {path}" for path in paths))
                    for path, content in files.items():
                        self.assertEqual((root.base / path.lstrip("/")).read_bytes(), content + b"# 2\n", path)
                    self.assert_clean(root)


if __name__ == "__main__":
    unittest.main()
