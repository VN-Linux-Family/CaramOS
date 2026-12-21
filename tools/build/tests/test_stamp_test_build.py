"""stamp_test_build: every build from caramos-1.7-packages is a test build (design 4.8).

Changelogs live in temporary trees laid out like the repository. dpkg-parsechangelog and dpkg --compare-versions are
the real ones (dpkg and dpkg-dev are on the runner); the tests that need them skip without them.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import stamp_test_build as stamp

REPO = Path(__file__).resolve().parents[3]
TOOL = REPO / "tools" / "build" / "stamp_test_build.py"
OTA = "packages/caramos-ota/debian/changelog"
DESKTOP = "packages/caramos-desktop/debian/changelog"
MAINTAINER = "Vietnam Linux Family <developer@vietnamlinuxfamily.net>"
NO_DPKG = "dpkg is not installed"
NO_DPKG_DEV = "dpkg-parsechangelog is not installed (dpkg-dev)"


def changelog(package: str, *versions: str) -> str:
    return "".join(
        f"{package} ({version}) noble; urgency=medium\n\n  * Entry {version}.\n\n"
        f" -- {MAINTAINER}  Sun, 20 Dec 2026 10:00:00 +0700\n" + ("\n" if index < len(versions) - 1 else "")
        for index, version in enumerate(versions)
    )


def clean_env() -> dict[str, str]:
    return {
        name: value
        for name, value in os.environ.items()
        if name not in ("MAKEFLAGS", "MFLAGS", "MAKELEVEL", "MAKEOVERRIDES", "CARAMOS_TEST_N")
    }


class TreeTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tree = Path(tempfile.mkdtemp(prefix="stamp-test-build-"))
        self.addCleanup(shutil.rmtree, self.tree, ignore_errors=True)

    def write(self, relative: str, text: str) -> Path:
        path = self.tree / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def run_tool(self, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-I", str(TOOL), *args],
            capture_output=True,
            text=True,
            env=dict(clean_env(), **(env or {})),
            check=False,
        )


class VersionTests(TreeTestCase):
    def test_version_format(self) -> None:
        self.assertEqual(stamp.test_version("1.7.0", 2), "1.7.0~test2-0caramos1")
        self.assertEqual(stamp.test_version("1.7.0", 0), "1.7.0~test0-0caramos1")
        with self.assertRaises(ValueError):
            stamp.test_version("1.7.0", -1)

    def test_base_refuses_tilde(self) -> None:
        only_test = self.write(DESKTOP, changelog("caramos-desktop", "1.7.0~test1-0caramos1"))
        with self.assertRaises(ValueError):
            stamp.base_version(only_test)
        for text in ("garbage", "", changelog("caramos-desktop", "1.7.0~rc1-0caramos1"),
                     changelog("caramos-desktop", "1.7.0-0caramos2"), changelog("caramos-desktop", "next-0caramos1")):
            with self.subTest(text=text[:40]):
                with self.assertRaises(ValueError):
                    stamp.base_version(self.write(DESKTOP, text))

    def test_base_skips_test_entries(self) -> None:
        path = self.write(DESKTOP, changelog("caramos-desktop", "1.7.0~test0-0caramos1", "1.7.0-0caramos1"))
        self.assertEqual(stamp.base_version(path), "1.7.0")
        self.assertEqual(stamp.read_version(path), "1.7.0~test0-0caramos1")
        self.assertEqual(stamp.real_version(path), "1.7.0-0caramos1")

    @unittest.skipUnless(shutil.which("dpkg"), NO_DPKG)
    def test_should_stamp(self) -> None:
        self.assertTrue(stamp.should_stamp("1.5.4.12-0caramos1", "1.7.0"))
        self.assertTrue(stamp.should_stamp("1.6.3.1-0caramos1", "1.7.0"))
        self.assertFalse(stamp.should_stamp("1.7.0-0caramos1", "1.7.0"))
        self.assertFalse(stamp.should_stamp("1.7.0.1-0caramos1", "1.7.0"))


class StampTests(TreeTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.ota_text = changelog("caramos-ota", "1.5.4.12-0caramos1", "1.5.4.11-0caramos1")
        self.desktop_text = changelog("caramos-desktop", "1.7.0-0caramos1")
        self.ota = self.write(OTA, self.ota_text)
        self.desktop = self.write(DESKTOP, self.desktop_text)

    @unittest.skipUnless(shutil.which("dpkg-parsechangelog"), NO_DPKG_DEV)
    def test_stamp_prepends_and_keeps_bytes(self) -> None:
        self.assertEqual(stamp.stamp_tree(self.tree, 4, auto=False),
                         {"caramos-ota": "1.7.0~test4-0caramos1", "caramos-desktop": "1.7.0~test4-0caramos1"})
        for path, package, old in ((self.ota, "caramos-ota", self.ota_text),
                                   (self.desktop, "caramos-desktop", self.desktop_text)):
            with self.subTest(package=package):
                data = path.read_bytes()
                # The old file, byte for byte, after the new entry and the blank line between entries.
                self.assertTrue(data.endswith(old.encode()), data)
                lines = data[: len(data) - len(old.encode())].decode().split("\n")
                self.assertEqual(lines[0], f"{package} (1.7.0~test4-0caramos1) noble; urgency=medium")
                self.assertEqual(lines[1:4], ["", "  * Test build from caramos-1.7-packages, not a release.", ""])
                self.assertRegex(lines[4], rf"^ -- {MAINTAINER}  \w{{3}}, \d{{2}} \w{{3}} \d{{4}} \d\d:\d\d:\d\d [+-]\d{{4}}$")
                self.assertEqual(lines[5:], ["", ""])
                parsed = subprocess.run(["dpkg-parsechangelog", "-l", str(path), "-S", "Version"],
                                        capture_output=True, text=True, check=True).stdout.strip()
                self.assertEqual(parsed, "1.7.0~test4-0caramos1")
                self.assertEqual(stamp.read_version(path), "1.7.0~test4-0caramos1")
        self.assertEqual(stamp.real_version(self.ota), "1.5.4.12-0caramos1")
        self.assertEqual(stamp.real_version(self.desktop), "1.7.0-0caramos1")
        self.assertEqual(stamp.base_version(self.desktop), "1.7.0")

    def test_stamps_only_the_changelogs_that_exist(self) -> None:
        self.ota.unlink()
        self.assertEqual(stamp.stamp_tree(self.tree, 1, auto=False), {"caramos-desktop": "1.7.0~test1-0caramos1"})
        self.assertFalse(self.ota.exists())

    def test_desktop_changelog_is_required(self) -> None:
        self.desktop.unlink()
        with self.assertRaises(ValueError):
            stamp.stamp_tree(self.tree, 1, auto=False)
        self.assertEqual(self.ota.read_text(encoding="utf-8"), self.ota_text)

    def test_a_bad_changelog_changes_nothing(self) -> None:
        self.write(OTA, "garbage\n")
        with self.assertRaises(ValueError):
            stamp.stamp_tree(self.tree, 1, auto=False)
        self.assertEqual(self.desktop.read_text(encoding="utf-8"), self.desktop_text)

    @unittest.skipUnless(shutil.which("dpkg"), NO_DPKG)
    def test_auto_stamps_on_branch(self) -> None:
        result = self.run_tool("--tree", str(self.tree), "--auto")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(),
                         ["caramos-ota 1.7.0~test0-0caramos1", "caramos-desktop 1.7.0~test0-0caramos1"])
        self.assertEqual(stamp.read_version(self.ota), "1.7.0~test0-0caramos1")
        self.assertEqual(stamp.read_version(self.desktop), "1.7.0~test0-0caramos1")

    @unittest.skipUnless(shutil.which("dpkg"), NO_DPKG)
    def test_auto_stops_after_release(self) -> None:
        for version in ("1.7.0-0caramos1", "1.7.0.1-0caramos1"):
            with self.subTest(version=version):
                ota_text = changelog("caramos-ota", version, "1.5.4.12-0caramos1")
                self.write(OTA, ota_text)
                self.assertEqual(stamp.stamp_tree(self.tree, 0, auto=True), {})
                self.assertEqual(self.ota.read_text(encoding="utf-8"), ota_text)
                self.assertEqual(self.desktop.read_text(encoding="utf-8"), self.desktop_text)
                result = self.run_tool("--tree", str(self.tree), "--auto")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, f"not stamped: caramos-ota {version} is not below 1.7.0~\n")
                self.assertEqual(self.ota.read_text(encoding="utf-8"), ota_text)
                self.assertEqual(self.desktop.read_text(encoding="utf-8"), self.desktop_text)

    def test_auto_needs_the_caramos_ota_changelog(self) -> None:
        self.ota.unlink()
        with self.assertRaises(ValueError):
            stamp.stamp_tree(self.tree, 0, auto=True)
        self.assertEqual(self.desktop.read_text(encoding="utf-8"), self.desktop_text)

    @unittest.skipUnless(shutil.which("dpkg"), NO_DPKG)
    def test_auto_reads_env(self) -> None:
        result = self.run_tool("--tree", str(self.tree), "--auto", env={"CARAMOS_TEST_N": "3"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("caramos-ota 1.7.0~test3-0caramos1", result.stdout)
        for value in ("x", "-1", "1.5", " ", "01"):
            with self.subTest(CARAMOS_TEST_N=value):
                self.write(OTA, self.ota_text)
                self.write(DESKTOP, self.desktop_text)
                result = self.run_tool("--tree", str(self.tree), "--auto", env={"CARAMOS_TEST_N": value})
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertEqual(self.ota.read_text(encoding="utf-8"), self.ota_text)

    def test_cli_exit_codes(self) -> None:
        for args in (("--n", "-1"), ("--n", "x"), ("--n", "01"), ()):
            with self.subTest(args=args):
                result = self.run_tool("--tree", str(self.tree), *args)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertEqual(self.ota.read_text(encoding="utf-8"), self.ota_text)
        self.write(DESKTOP, changelog("caramos-desktop", "1.7.0~rc1-0caramos1"))
        result = self.run_tool("--tree", str(self.tree), "--n", "1")
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn(f"Error: the 1.7 version 1.7.0~rc1 in {DESKTOP} already has a ~", result.stderr)
        self.desktop.unlink()
        result = self.run_tool("--tree", str(self.tree), "--n", "1")
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn(f"Error: cannot read the 1.7 version from {DESKTOP}", result.stderr)
        self.assertEqual(self.ota.read_text(encoding="utf-8"), self.ota_text)

    def test_cli_n_stamps_without_dpkg(self) -> None:
        # upload-test runs the tool with a PATH that has no dpkg: --n never asks dpkg.
        result = self.run_tool("--tree", str(self.tree), "--n", "2", env={"PATH": "/nonexistent"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(),
                         ["caramos-ota 1.7.0~test2-0caramos1", "caramos-desktop 1.7.0~test2-0caramos1"])


class StampedTreeTests(TreeTestCase):
    def make_repo(self) -> Path:
        repo = self.tree / "repo"
        for relative, text in (
            (OTA, changelog("caramos-ota", "1.5.4.12-0caramos1")),
            ("packages/caramos-ota/tests/test_x.py", "pass\n"),
            ("packages/caramos-ota/dist-testkit/caramos-ota_1.5.4.12-0caramos1_all.deb", "old\n"),
            ("packages/caramos-ota/dist/x", "old\n"),
            (DESKTOP, changelog("caramos-desktop", "1.7.0-0caramos1")),
            ("packages/caramos-desktop/debian/control", "Source: caramos-desktop\n"),
            ("packages/caramos-desktop/Makefile", "all:\n"),
            ("packages/caramos-app-center/Makefile", "all:\n"),
            ("packages/veyon/4.11/debian/changelog", "veyon\n"),
            ("packages/README.md", "packages\n"),
            ("config/includes.chroot/etc/x", "x\n"),
            ("scripts/config.sh", "x\n"),
            (".gitmodules", "x\n"),
        ):
            path = repo / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        (repo / "packages/caramos-ota/debian/compat-link").symlink_to("changelog")
        return repo

    def test_stamped_tree_layout(self) -> None:
        repo = self.make_repo()
        out = self.tree / "out"
        self.assertEqual(stamp.make_stamped_tree(repo, out, ("caramos-ota",)), out)
        ota = out / "packages/caramos-ota"
        self.assertTrue(ota.is_dir() and not ota.is_symlink())
        self.assertTrue((ota / "tests/test_x.py").is_file() and not (ota / "tests").is_symlink())
        self.assertFalse((ota / "dist-testkit").exists())
        self.assertFalse((ota / "dist").exists())
        self.assertTrue((ota / "debian/compat-link").is_symlink())
        for name in ("config", "scripts", ".gitmodules", "packages/caramos-app-center", "packages/veyon",
                     "packages/README.md"):
            with self.subTest(name=name):
                self.assertTrue((out / name).is_symlink(), name)
                self.assertEqual((out / name).resolve(), (repo / name).resolve())
        self.assertFalse((out / "packages").is_symlink())
        # The other package's changelog is a real copy: it is stamped too, and it gives the base.
        desktop = out / DESKTOP
        self.assertTrue(desktop.is_file() and not desktop.is_symlink())
        self.assertFalse((out / "packages/caramos-desktop").is_symlink())
        self.assertFalse((out / "packages/caramos-desktop/debian").is_symlink())
        self.assertTrue((out / "packages/caramos-desktop/Makefile").is_symlink())
        self.assertTrue((out / "packages/caramos-desktop/debian/control").is_symlink())
        # Stamping the tree never writes into the repository.
        stamp.stamp_tree(out, 0, auto=False)
        self.assertEqual(stamp.read_version(repo / OTA), "1.5.4.12-0caramos1")
        self.assertEqual(stamp.read_version(repo / DESKTOP), "1.7.0-0caramos1")
        self.assertEqual(stamp.read_version(out / OTA), "1.7.0~test0-0caramos1")
        self.assertEqual(stamp.read_version(out / DESKTOP), "1.7.0~test0-0caramos1")

    def test_stamped_tree_of_both_packages(self) -> None:
        repo = self.make_repo()
        out = stamp.make_stamped_tree(repo, self.tree / "out", ("caramos-ota", "caramos-desktop"))
        for package in ("caramos-ota", "caramos-desktop"):
            for name in (f"packages/{package}", f"packages/{package}/debian", f"packages/{package}/debian/changelog"):
                self.assertFalse((out / name).is_symlink(), name)
        self.assertTrue((out / "packages/caramos-desktop/Makefile").is_file())
        self.assertFalse((out / "packages/caramos-desktop/Makefile").is_symlink())

    def test_stamped_tree_refuses(self) -> None:
        repo = self.make_repo()
        with self.assertRaises(ValueError):
            stamp.make_stamped_tree(repo, self.tree / "out", ())
        with self.assertRaises(ValueError):
            stamp.make_stamped_tree(repo, self.tree / "out", ("caramos-business",))
        (self.tree / "full").mkdir()
        (self.tree / "full/x").write_text("x\n")
        with self.assertRaises(ValueError):
            stamp.make_stamped_tree(repo, self.tree / "full", ("caramos-ota",))

    @unittest.skipUnless(shutil.which("dpkg"), NO_DPKG)
    def test_cli_repo_out(self) -> None:
        repo = self.make_repo()
        out = self.tree / "out"
        out.mkdir()  # mktemp -d gives an empty folder
        result = self.run_tool("--repo", str(repo), "--out", str(out), "--package", "caramos-ota", "--n", "0")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(),
                         ["caramos-ota 1.7.0~test0-0caramos1", "caramos-desktop 1.7.0~test0-0caramos1"])
        self.assertEqual(stamp.read_version(out / OTA), "1.7.0~test0-0caramos1")
        self.assertEqual(stamp.read_version(repo / OTA), "1.5.4.12-0caramos1")
        for args in (("--tree", str(out), "--repo", str(repo)), ("--repo", str(repo)),
                     ("--repo", str(repo), "--out", str(self.tree / "o2")), ("--tree", str(out), "--package", "caramos-ota")):
            with self.subTest(args=args):
                self.assertEqual(self.run_tool(*args, "--n", "1").returncode, 2)

    def test_stamped_tree_mirrors_repo(self) -> None:
        out = stamp.make_stamped_tree(REPO, self.tree / "out", ("caramos-ota",))
        for entry in REPO.iterdir():
            with self.subTest(entry=entry.name):
                self.assertTrue(os.path.lexists(out / entry.name), entry.name)
        for entry in (REPO / "packages").iterdir():
            with self.subTest(entry=f"packages/{entry.name}"):
                self.assertTrue(os.path.lexists(out / "packages" / entry.name), entry.name)
        self.assertTrue((out / OTA).is_file() and not (out / OTA).is_symlink())
        self.assertTrue((out / DESKTOP).is_file() and not (out / DESKTOP).is_symlink())


@unittest.skipUnless(shutil.which("make"), "make is not installed")
class UploadTestGuardTests(unittest.TestCase):
    def test_upload_test_refuses_n0(self) -> None:
        # ~test0 is the number of builds that are never uploaded: neither upload-test takes it, not even with -n.
        for package in ("caramos-ota", "caramos-desktop"):
            with self.subTest(package=package):
                result = subprocess.run(
                    ["make", "-n", "--no-print-directory", "-C", str(REPO / "packages" / package), "upload-test", "N=0"],
                    capture_output=True, text=True, env=clean_env(), check=False,
                )
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("Usage: make upload-test N=<n>", result.stderr)
                self.assertNotIn("dput", result.stdout)


if __name__ == "__main__":
    unittest.main()
