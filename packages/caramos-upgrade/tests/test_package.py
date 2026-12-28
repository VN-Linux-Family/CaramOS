"""The built package: what is in it, and that it works without the checkout. `make test` builds it first
($CARAMOS_UPGRADE_DEB)."""

from __future__ import annotations

import configparser
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

PACKAGE_DIR = Path(__file__).resolve().parents[1]
PACKAGES = PACKAGE_DIR.parent
DEB_VARIABLE = "CARAMOS_UPGRADE_DEB"
LIBRARY = "usr/lib/caramos-upgrade"
UNITS = "usr/lib/systemd/system"
UNIT_FILES = ("caramos-upgrade.service", "caramos-upgrade-offline.service", "caramos-upgrade-resume.service",
              "caramos-upgrade-finish.service", "caramos-upgrade-finish.timer", "caramos-upgrade-tidy.service",
              "caramos-upgrade-tidy.timer")
LINKS = ("system-update.target.wants/caramos-upgrade-offline.service", "multi-user.target.wants/caramos-upgrade-resume.service",
         "timers.target.wants/caramos-upgrade-finish.timer", "timers.target.wants/caramos-upgrade-tidy.timer")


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
                                   "usr/share/applications/caramos-upgrade.desktop",
                                   "etc/xdg/autostart/caramos-upgrade-autostart.desktop",
                                   "usr/share/polkit-1/actions/com.caramos.upgrade.policy",
                                   "usr/share/caramos-upgrade/apt/caramos-ppa.sources",
                                   "usr/share/caramos-upgrade/apt/caramos-xfdesktop4.pref",
                                   "usr/share/caramos-upgrade/apt/fcitx5-lotus.list",
                                   "usr/share/caramos-upgrade/way-back.sh", "usr/share/caramos-upgrade/42_caramos_before",
                                   f"{UNITS}/postgresql@.service.d/caramos-upgrade.conf",
                                   *(f"{UNITS}/{name}" for name in UNIT_FILES), *(f"{UNITS}/{name}" for name in LINKS)})
        self.assertEqual({name for name in self.files if (self.root / name).is_symlink()}, {f"{UNITS}/{name}" for name in LINKS})
        for name in LINKS:
            self.assertTrue((self.root / UNITS / name).resolve(strict=True).is_file())
        for name in ("run", "at-start"):
            self.assertEqual((self.root / LIBRARY / name).stat().st_mode & 0o777, 0o755)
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

    def test_the_window(self) -> None:
        """It starts by its path (person.open_window), and the menu, the login and polkit know this program and no other."""
        self.assertTrue(os.access(self.root / LIBRARY / "window", os.X_OK))
        action = ElementTree.parse(self.root / "usr/share/polkit-1/actions/com.caramos.upgrade.policy").getroot()
        self.assertIn("/usr/bin/caramos-upgrade", [one.text for one in action.iter("annotate")])
        for name, option in (("usr/share/applications/caramos-upgrade.desktop", "--window"),
                             ("etc/xdg/autostart/caramos-upgrade-autostart.desktop", "--reminder")):
            entry = configparser.RawConfigParser()
            entry.read(self.root / name, encoding="utf-8")
            self.assertEqual(entry["Desktop Entry"]["Exec"], f"caramos-upgrade {option}")
            self.assertTrue(entry["Desktop Entry"]["Name[vi]"])
            if program := shutil.which("desktop-file-validate"):
                done = subprocess.run([program, str(self.root / name)], capture_output=True, text=True, check=False)
                self.assertEqual((done.returncode, done.stdout), (0, ""))

    def test_the_table_of_mint_is_found(self) -> None:
        said = self.python(f"import sys; sys.path.insert(0, {str(self.root / LIBRARY)!r}); from caramos_upgrade import mint;"
                           " print(mint.table()['source']['version'])")
        self.assertRegex(said, r"^\d{4}\.")

    def test_the_units(self) -> None:
        done = subprocess.run(["systemd-analyze", "verify", "--man=no", "--recursive-errors=no", *(str(self.root / UNITS / name) for name in UNIT_FILES)],
                              capture_output=True, text=True, check=False)
        # The programs are not on this computer, and that is all that may be said.
        said = [line for line in done.stderr.splitlines() if "caramos-upgrade" in line and "is not executable" not in line]
        self.assertEqual(said, [])

    def test_the_last_steps_come_at_the_first_start(self) -> None:
        """systemd looks at the condition of the timer long before the first start of CaramOS 2 is accepted, which writes the
        file that it waits for (seen on a real computer: nothing came before the second start)."""
        unit = (self.root / UNITS / "caramos-upgrade-resume.service").read_text(encoding="utf-8").splitlines()
        self.assertIn("ExecStartPost=-/usr/bin/systemctl --no-block start caramos-upgrade-finish.timer", unit)

    def test_the_databases_wait_for_the_end(self) -> None:
        """After a power cut the upgrade goes on in an ordinary start. The old MySQL came up beside it and held the databases, and the
        script of the new one failed over the lock at every try (seen on a real computer)."""
        from caramos_upgrade import wayback
        unit = (self.root / UNITS / "caramos-upgrade-resume.service").read_text(encoding="utf-8").splitlines()
        waits = {name for line in unit if line.startswith("Before=") for name in line.removeprefix("Before=").split()}
        self.assertLessEqual({"display-manager.service", *wayback.SERVERS}, waits)
        # postgresql.service starts nothing: each cluster is a unit made from this one, and runs before it.
        more = (self.root / UNITS / "postgresql@.service.d/caramos-upgrade.conf").read_text(encoding="utf-8").splitlines()
        self.assertEqual(more[more.index("[Unit]"):], ["[Unit]", "After=caramos-upgrade-resume.service"])

    def test_what_it_leaves(self) -> None:
        """The start of the computer takes away the copy of a rehearsal that was cut, and a purge the whole folder."""
        rule = (self.root / "usr/lib/tmpfiles.d/caramos-upgrade.conf").read_text(encoding="utf-8").splitlines()[-1]
        self.assertEqual(rule.split()[:2], ["R!", "/var/cache/caramos-upgrade/rehearsal"])
        control = subprocess.run(["dpkg-deb", "--ctrl-tarfile", str(self.deb)], capture_output=True, check=True).stdout
        script = subprocess.run(["tar", "-xO", "./postrm"], input=control, capture_output=True, check=True).stdout.decode()
        self.assertIn("rm -rf /var/cache/caramos-upgrade", script)

    def test_the_way_back(self) -> None:
        """Its program answers without the checkout, the scripts are read, and the day's timer runs that program."""
        program = self.root / LIBRARY / "way-back"
        self.assertTrue(os.access(program, os.X_OK))
        said = self.python(f"import sys; sys.path.insert(0, {str(self.root / LIBRARY)!r}); from caramos_upgrade import wayback as w;"
                           f" from pathlib import Path; print(w.SHARE); sys.exit(w.main(['--state'], Path({str(self.root)!r})))")
        self.assertEqual(said.split("\n")[:2], ["/usr/share/caramos-upgrade", '{"kind": "none"}'])
        units = self.root / "usr/lib/systemd/system"
        service = (units / "caramos-upgrade-tidy.service").read_text(encoding="utf-8")
        self.assertIn(f"ExecStart=/{LIBRARY}/way-back --tidy\n", service)
        # Also on a computer that has only downloaded: either folder starts it.
        self.assertIn("\nConditionPathIsDirectory=|/var/lib/caramos-upgrade\nConditionPathIsDirectory=|/var/cache/caramos-upgrade\n", service)
        # Not a day later: after the way back with our own copy the menu still has the entry of the copy until then.
        timer = (units / "caramos-upgrade-tidy.timer").read_text(encoding="utf-8")
        self.assertIn("\nOnBootSec=2min\n", timer)
        self.assertIn("\nOnCalendar=daily\n", timer)
        self.assertIn("\nRandomizedDelaySec=10min\n", timer)

    def test_a_purge_takes_the_way_back_too(self) -> None:
        """Without the package nobody would forget it after 30 days, and the menu would keep its entry."""
        control = subprocess.run(["dpkg-deb", "--ctrl-tarfile", str(self.deb)], capture_output=True, check=True).stdout
        script = subprocess.run(["tar", "-xO", "./postrm"], input=control, capture_output=True, check=True).stdout.decode()
        root = self.root / "computer"
        for name in ("var/lib/caramos-upgrade/before-2.0/root/etc/fstab", "etc/grub.d/42_caramos_before", "boot/caramos-before/vmlinuz",
                     "var/cache/caramos-upgrade/report.json", "etc/grub.d/10_linux"):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text("")
        tools = self.root / "tools"
        tools.mkdir()
        (tools / "update-grub").write_text(f"#!/bin/sh\necho menu >> {root}/said\n")
        (tools / "update-grub").chmod(0o755)
        # A snapshot of btrfs is a volume of its own, which rm --one-file-system leaves, and with an error.
        (tools / "btrfs").write_text(f'#!/bin/sh\necho "$1 $2" >> {root}/said\nrm -r "$3"\n')
        (tools / "btrfs").chmod(0o755)
        (tools / "rm").write_text(f'#!/bin/sh\ncase "$*" in *one-file-system*) [ ! -d {root}/var/lib/caramos-upgrade/before-2.0/root ] || exit 1;; esac\n'
                                  'exec /bin/rm "$@"\n')
        (tools / "rm").chmod(0o755)
        for place in ("/var/", "/etc/", "/boot/"):
            script = script.replace(f" {place}", f" {root}{place}")
        run = ["sh", "-c", script, "postrm"]
        environment = {**os.environ, "PATH": f"{tools}:{os.environ['PATH']}", "DPKG_MAINTSCRIPT_PACKAGE": "caramos-upgrade"}
        subprocess.run([*run, "remove"], env=environment, check=True, capture_output=True)
        self.assertTrue((root / "var/lib/caramos-upgrade/before-2.0/root").is_dir())
        subprocess.run([*run, "purge"], env=environment, check=True, capture_output=True)
        left = {path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()}
        self.assertEqual(left, {"etc/grub.d/10_linux", "said"})
        self.assertEqual((root / "said").read_text(), "menu\nsubvolume delete\n")

    def test_beside_caramos_convert(self) -> None:
        """Both can be on one computer: no file has the same place."""
        install = (PACKAGES / "caramos-convert/debian/install").read_text(encoding="utf-8")
        places = [line.split()[-1].strip("/") for line in install.splitlines() if line.strip() and not line.startswith("#")]
        self.assertTrue(places)
        names = {Path(line.split()[0]).name for line in install.splitlines() if line.strip() and not line.startswith("#")}
        self.assertFalse({name for name in self.files if Path(name).name in names - {"window"} and not name.startswith(LIBRARY)})
        for place in places:
            if place not in ("usr/bin", "usr/sbin", UNITS, "usr/share/applications", "etc/xdg/autostart",
                             "usr/share/polkit-1/actions"):   # those have files of every package, and ours have our name
                self.assertFalse({name for name in self.files if name.startswith(f"{place}/")}, place)


if __name__ == "__main__":
    unittest.main()
