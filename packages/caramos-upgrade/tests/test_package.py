"""The built package: what is in it, and that it works without the checkout. `make test` builds it first
($CARAMOS_UPGRADE_DEB)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[1]
PACKAGES = PACKAGE_DIR.parent
DEB_VARIABLE = "CARAMOS_UPGRADE_DEB"
LIBRARY = "usr/lib/caramos-upgrade"


def built_deb() -> Path:
    value = os.environ.get(DEB_VARIABLE)
    if not value:
        if os.environ.get("CI"):
            raise AssertionError(f"{DEB_VARIABLE} is not set: the tests of the package must run in CI")
        raise unittest.SkipTest(f"{DEB_VARIABLE} is not set: run `make test`, which builds the .deb")
    return Path(value).resolve(strict=True)


class SourceTests(unittest.TestCase):
    """The way of a PPA: a source package, built with nothing beside it."""

    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-source-")))
        self.tree = self.tmp / "caramos-upgrade"
        shutil.copytree(PACKAGE_DIR, self.tree, symlinks=True,
                        ignore=shutil.ignore_patterns("build", "__pycache__", "caramos_convert"))
        self.modules = self.tree / "src/caramos_convert"

    def rules(self) -> subprocess.CompletedProcess:
        return subprocess.run(["make", "-f", "debian/rules", "override_dh_auto_configure"], cwd=self.tree, capture_output=True,
                              text=True, check=False)

    def refused(self) -> None:
        done = self.rules()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("make tree", done.stderr)

    def test_refuses_a_link(self) -> None:
        self.modules.symlink_to(PACKAGES / "caramos-convert/src/caramos_convert")
        self.refused()

    def test_refuses_the_text_in_place_of_a_link(self) -> None:
        self.modules.write_text("../../caramos-convert/src/caramos_convert", encoding="utf-8")
        self.refused()

    def test_takes_files(self) -> None:
        shutil.copytree(PACKAGES / "caramos-convert/src/caramos_convert", self.modules)
        done = self.rules()
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_make_source(self) -> None:
        self.modules.symlink_to("../../caramos-convert/src/caramos_convert")
        steps = "caramos-desktop/payload/caramos-settings-common/usr/lib/caramos/caramos_user_steps"
        for name in ("caramos-convert/src", steps):   # caramos-convert has one more link, to the steps
            shutil.copytree(PACKAGES / name, self.tmp / name, symlinks=True, ignore=shutil.ignore_patterns("__pycache__"))
        done = subprocess.run(["make", "-C", str(self.tree), "source"], capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        [archive] = (self.tree / "build").glob("caramos-upgrade_*.tar.*")
        listing = subprocess.run(["tar", "-tvf", str(archive)], capture_output=True, text=True, check=True).stdout.splitlines()
        self.assertEqual([line for line in listing if line.startswith("l")], [])
        self.assertTrue(any(line.endswith("/src/caramos_convert/__init__.py") for line in listing))
        self.assertEqual(len(list((self.tree / "build").glob("*_source.changes"))), 1)


class PackageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.deb = built_deb()
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-package-")))
        subprocess.run(["dpkg-deb", "--extract", str(self.deb), str(self.root)], check=True)
        self.files = {path.relative_to(self.root).as_posix() for path in self.root.rglob("*") if not path.is_dir()}

    def python(self, code: str) -> str:
        """In an interpreter that knows neither the checkout nor the variables of the tests."""
        done = subprocess.run([sys.executable, "-I", "-B", "-c", code], cwd=self.root, capture_output=True, text=True,
                              check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_files(self) -> None:
        outside = {name for name in self.files if not name.startswith((f"{LIBRARY}/", "usr/share/doc/", "usr/share/lintian/"))}
        self.assertEqual(outside, {"usr/bin/caramos-upgrade", "usr/share/caramos-upgrade/mint-27.json",
                                   "usr/lib/tmpfiles.d/caramos-upgrade.conf",
                                   "usr/share/caramos-upgrade/apt/caramos-ppa.sources",
                                   "usr/share/caramos-upgrade/apt/caramos-xfdesktop4.pref",
                                   "usr/share/caramos-upgrade/apt/fcitx5-lotus.list"})
        self.assertEqual([name for name in self.files if (self.root / name).is_symlink()], [])
        self.assertEqual([name for name in self.files if "__pycache__" in name], [])

    def test_the_modules_are_those_of_the_checkout(self) -> None:
        """caramos-convert's modules are taken whole when the package is built, and git has them once."""
        for package, source in (("caramos_upgrade", PACKAGE_DIR / "src/caramos_upgrade"),
                                ("caramos_convert", PACKAGES / "caramos-convert/src/caramos_convert")):
            there = {path.relative_to(source).as_posix(): path.read_bytes() for path in source.rglob("*.py")}
            for name in (source / "runner").glob("*.py"):   # a link in the checkout, which rglob does not follow
                there[f"runner/{name.name}"] = name.read_bytes()
            folder = self.root / LIBRARY / package
            self.assertEqual({path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob("*.py")}, there)
        self.assertTrue((PACKAGE_DIR / "src/caramos_convert").is_symlink())

    def test_it_starts_without_the_checkout(self) -> None:
        said = self.python(f"import sys; sys.path.insert(0, {str(self.root / LIBRARY)!r}); import caramos_upgrade.cli as c,"
                           " caramos_convert as v; print(c.__file__, v.__file__)")
        self.assertEqual(said.split(), [str(self.root / LIBRARY / name) for name in (
            "caramos_upgrade/cli.py", "caramos_convert/__init__.py")])

    def test_the_table_of_mint_is_found(self) -> None:
        said = self.python(f"import sys; sys.path.insert(0, {str(self.root / LIBRARY)!r}); from caramos_upgrade import mint;"
                           " print(mint.table()['source']['version'])")
        self.assertRegex(said, r"^\d{4}\.")

    def test_what_it_leaves(self) -> None:
        """The start of the computer takes away the copy of a rehearsal that was cut, and a purge the whole folder."""
        rule = (self.root / "usr/lib/tmpfiles.d/caramos-upgrade.conf").read_text(encoding="utf-8").splitlines()[-1]
        self.assertEqual(rule.split()[:2], ["R!", "/var/cache/caramos-upgrade/rehearsal"])
        control = subprocess.run(["dpkg-deb", "--ctrl-tarfile", str(self.deb)], capture_output=True, check=True).stdout
        script = subprocess.run(["tar", "-xO", "./postrm"], input=control, capture_output=True, check=True).stdout.decode()
        self.assertIn("rm -rf /var/cache/caramos-upgrade", script)

    def test_beside_caramos_convert(self) -> None:
        """Both can be on one computer: no file has the same place."""
        install = (PACKAGES / "caramos-convert/debian/install").read_text(encoding="utf-8")
        places = [line.split()[-1].strip("/") for line in install.splitlines() if line.strip() and not line.startswith("#")]
        self.assertTrue(places)
        for place in places:
            if place not in ("usr/bin", "usr/sbin"):
                self.assertFalse({name for name in self.files if name.startswith(f"{place}/")}, place)


if __name__ == "__main__":
    unittest.main()
