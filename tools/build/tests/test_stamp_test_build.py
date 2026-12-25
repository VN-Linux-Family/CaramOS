"""stamp_test_build: every build from caramos-1.7-packages is a test build (design 4.8).

Changelogs live in temporary trees laid out like the repository. dpkg-parsechangelog and dpkg --compare-versions are
the real ones (dpkg and dpkg-dev are on the runner); the tests that need them skip without them, and fail in CI.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import stamp_test_build as stamp

from .support import require_tools

REPO = Path(__file__).resolve().parents[3]
TOOL = REPO / "tools" / "build" / "stamp_test_build.py"
OTA = "packages/caramos-ota/debian/changelog"
DESKTOP = "packages/caramos-desktop/debian/changelog"
MAINTAINER = "Vietnam Linux Family <developer@vietnamlinuxfamily.net>"
LIST = "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/ppa_packages.json"
DESKTOP_BINARIES = ["caramos-branding", "caramos-desktop-cinnamon", "caramos-desktop-xfce", "caramos-settings-cinnamon",
                    "caramos-settings-common", "caramos-settings-xfce"]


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
                     changelog("caramos-desktop", "1.7.0~rc1-0caramos2"),
                     changelog("caramos-desktop", "next-0caramos1"), changelog("caramos-desktop", "1.7.0-0caramos0"),
                     changelog("caramos-desktop", "1.7.0-0caramos01"), changelog("caramos-desktop", "1.7.0-0caramos"),
                     changelog("caramos-desktop", "1.7.0-1"), changelog("caramos-desktop", "1.7.0")):
            with self.subTest(text=text[:40]):
                with self.assertRaises(ValueError):
                    stamp.base_version(self.write(DESKTOP, text))

    def test_base_skips_test_entries(self) -> None:
        path = self.write(DESKTOP, changelog("caramos-desktop", "1.7.0~test0-0caramos1", "1.7.0-0caramos1"))
        self.assertEqual(stamp.base_version(path), "1.7.0")
        self.assertEqual(stamp.read_version(path), "1.7.0~test0-0caramos1")
        self.assertEqual(stamp.real_version(path), "1.7.0-0caramos1")

    def test_base_of_a_rebuild(self) -> None:
        for revision in ("2", "9", "10", "42"):
            with self.subTest(revision):
                path = self.write(DESKTOP, changelog("caramos-desktop", f"1.7.0-0caramos{revision}", "1.7.0-0caramos1"))
                self.assertEqual(stamp.base_version(path), "1.7.0")

    def test_should_stamp(self) -> None:
        require_tools("dpkg")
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

    def test_stamp_prepends_and_keeps_bytes(self) -> None:
        require_tools("dpkg-parsechangelog")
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

    def test_the_stamp_is_dated_after_the_entry_below_it(self) -> None:
        # prepare-release dates a release for its morning; a test build of the evening before comes after it all the
        # same, or lintian finds the newest entry older than the one below it.
        later = self.desktop_text.replace("Sun, 20 Dec 2026 10:00:00 +0700", "Sat, 26 Dec 2099 09:00:00 +0700")
        self.desktop.write_text(later, encoding="utf-8")
        stamp.stamp_tree(self.tree, 1, auto=False)
        self.assertTrue(self.desktop.read_text(encoding="utf-8").endswith(later))
        self.assertIn(f" -- {MAINTAINER}  Sat, 26 Dec 2099 09:01:00 +0700\n", self.desktop.read_text(encoding="utf-8"))
        # The other changelog keeps today's date: its entry below is older.
        self.assertNotIn("2099", self.ota.read_text(encoding="utf-8"))

    def test_a_date_that_cannot_be_read_stamps_nothing(self) -> None:
        self.desktop.write_text(self.desktop_text.replace("Sun, 20 Dec 2026 10:00:00 +0700", "sometime"),
                                encoding="utf-8")
        before = self.ota.read_bytes()
        with self.assertRaisesRegex(ValueError, "cannot be read"):
            stamp.stamp_tree(self.tree, 1, auto=False)
        self.assertEqual(self.ota.read_bytes(), before)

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

    def test_auto_stamps_on_branch(self) -> None:
        require_tools("dpkg")
        result = self.run_tool("--tree", str(self.tree), "--auto")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(),
                         ["caramos-ota 1.7.0~test0-0caramos1", "caramos-desktop 1.7.0~test0-0caramos1"])
        self.assertEqual(stamp.read_version(self.ota), "1.7.0~test0-0caramos1")
        self.assertEqual(stamp.read_version(self.desktop), "1.7.0~test0-0caramos1")

    def test_auto_stops_after_release(self) -> None:
        require_tools("dpkg")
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

    def test_a_rebuild_does_not_stop_the_builds(self) -> None:
        """caramos-desktop's newest entry is -0caramos2: before the release a test build is stamped on the same base,
        with revision 1; after it nothing is stamped, and the build is the rebuild itself."""

        require_tools("dpkg")
        rebuilt = changelog("caramos-desktop", "1.7.0-0caramos2", "1.7.0-0caramos1")
        for ota, stamped, output in (
            ("1.5.4.12-0caramos1", True, "caramos-ota 1.7.0~test0-0caramos1\ncaramos-desktop 1.7.0~test0-0caramos1\n"),
            ("1.7.0-0caramos1", False, "not stamped: caramos-ota 1.7.0-0caramos1 is not below 1.7.0~\n"),
            ("1.7.0-0caramos2", False, "not stamped: caramos-ota 1.7.0-0caramos2 is not below 1.7.0~\n"),
        ):
            with self.subTest(ota=ota):
                ota_text = changelog("caramos-ota", ota)
                self.write(OTA, ota_text)
                self.write(DESKTOP, rebuilt)
                result = self.run_tool("--tree", str(self.tree), "--auto")
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, output, ""))
                version = "1.7.0~test0-0caramos1" if stamped else None
                self.assertEqual(stamp.read_version(self.ota), version or ota)
                self.assertEqual(stamp.read_version(self.desktop), version or "1.7.0-0caramos2")
                self.assertTrue(self.ota.read_text(encoding="utf-8").endswith(ota_text))
                self.assertTrue(self.desktop.read_text(encoding="utf-8").endswith(rebuilt))

    def test_auto_goes_on_for_a_series_on_trial(self) -> None:
        for folder in ("resolute", "noble"):   # another series' trial version changes nothing here; its own does
            self.write(DESKTOP, changelog("caramos-desktop", "1.7.0-0caramos1"))
            self.write(OTA, changelog("caramos-ota", "1.7.0-0caramos1"))
            self.write(f"packages/caramos-ota/series/{folder}/TRIAL", "")
            with self.subTest(folder):
                self.assertEqual({} if folder == "resolute" else {"caramos-ota": "1.7.0~test2-0caramos1",
                                                                  "caramos-desktop": "1.7.0~test2-0caramos1"},
                                 stamp.stamp_tree(self.tree, 2, auto=True))

    def test_the_launchpad_job_gives_both_steps_the_trial(self) -> None:
        """pr-checks.yml stamps caramos-ota and caramos-desktop from archives of their own; the step of caramos-desktop
        built 2.0.0 unstamped while caramos-ota's was a trial build, as its archive had no caramos-ota/series (ci-517)."""
        workflow = (REPO / ".github/workflows/pr-checks.yml").read_text(encoding="utf-8")
        archives = [line.strip() for line in workflow.splitlines() if "git archive HEAD" in line]
        self.assertEqual(2, len(archives), archives)
        for line in archives:
            with self.subTest(line):
                self.assertTrue("packages/caramos-ota " in line or "packages/caramos-ota/series" in line, line)

    def test_auto_needs_the_caramos_ota_changelog(self) -> None:
        self.ota.unlink()
        with self.assertRaises(ValueError):
            stamp.stamp_tree(self.tree, 0, auto=True)
        self.assertEqual(self.desktop.read_text(encoding="utf-8"), self.desktop_text)

    def test_auto_reads_env(self) -> None:
        require_tools("dpkg")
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
        for revision in ("1", "2"):
            self.write(DESKTOP, changelog("caramos-desktop", f"1.7.0~rc1-0caramos{revision}"))
            result = self.run_tool("--tree", str(self.tree), "--n", "1")
            self.assertEqual(result.returncode, 2, result.stdout)
            self.assertIn(f"Error: the 1.7 version 1.7.0~rc1 in {DESKTOP} already has a ~", result.stderr)
        self.desktop.unlink()
        result = self.run_tool("--tree", str(self.tree), "--n", "1")
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn(f"Error: cannot read the 1.7 version from {DESKTOP}", result.stderr)
        self.assertEqual(self.ota.read_text(encoding="utf-8"), self.ota_text)

    def test_cli_n_stamps_without_dpkg(self) -> None:
        # --n never asks dpkg; only --auto compares versions.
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

    def test_cli_repo_out(self) -> None:
        require_tools("dpkg")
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


class PackageListTests(TreeTestCase):
    """A test build carries the package list of its own tree (plan 4a Task 1): else no test machine would take a new
    single package, and the gate would test another list than the release's."""

    LISTED = {"fastfetch": "2.71.0-0caramos1", "caramos-ky-so": "0.1.1", "fcitx5": "5.1.7-1build3+caramos2"}

    def make_repo(self, ota: str = "1.6.0-0caramos1") -> Path:
        repo = self.tree / "repo"
        files = {
            OTA: changelog("caramos-ota", ota),
            DESKTOP: changelog("caramos-desktop", "1.7.0-0caramos1"),
            LIST: json.dumps({"schema": 1, "release": "1.6.0", "with_this_release": DESKTOP_BINARIES,
                              "packages": self.LISTED, "may_remove": {}}, indent=2, sort_keys=True) + "\n",
            "packages/fastfetch/debian/changelog": changelog("fastfetch", "2.71.0-0caramos2", "2.71.0-0caramos1"),
            "packages/fastfetch/debian/control": "Source: fastfetch\n\nPackage: fastfetch\nArchitecture: any\n",
            "packages/caramos-ky-so/debian/changelog": changelog("caramos-ky-so", "0.1.0"),  # below the list
            "packages/caramos-ky-so/debian/control": "Source: caramos-ky-so\n\nPackage: caramos-ky-so\n",
            "packages/caramos-artwork/debian/changelog": changelog("caramos-artwork", "0.1"),  # not listed yet
            "packages/caramos-artwork/debian/control": "Source: caramos-artwork\n\nPackage: caramos-artwork\n",
            "packages/plugin/debian/changelog": changelog("xfce4-caramos-plugin", "2.21.0").replace(
                " noble;", " UNRELEASED;", 1),
            "packages/plugin/debian/control": "Source: xfce4-caramos-plugin\n\nPackage: xfce4-caramos-plugin\n",
        }
        for relative, text in files.items():
            path = repo / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return repo

    def listed(self, root: Path) -> dict:
        return json.loads((root / LIST).read_text(encoding="utf-8"))

    def test_a_test_build_has_the_list_of_its_tree(self) -> None:
        repo = self.make_repo()
        before = (repo / LIST).read_bytes()
        out = self.tree / "out"
        result = self.run_tool("--repo", str(repo), "--out", str(out), "--package", "caramos-ota", "--n", "3")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = self.listed(out)
        self.assertEqual(data["packages"], {"fastfetch": "2.71.0-0caramos2", "caramos-ky-so": "0.1.1",
                                            "fcitx5": "5.1.7-1build3+caramos2", "caramos-artwork": "0.1"})
        self.assertEqual(data["release"], "1.6.0", "a test number is never a release")
        self.assertEqual((out / LIST).read_text(encoding="utf-8"),
                         json.dumps(data, indent=2, sort_keys=True) + "\n")
        self.assertFalse((out / LIST).is_symlink())
        self.assertEqual((repo / LIST).read_bytes(), before, "the repository is never written")
        self.assertEqual(stamp.read_version(out / OTA), "1.7.0~test3-0caramos1")

    def test_the_tree_itself_gives_the_numbers(self) -> None:
        repo = self.make_repo()
        result = self.run_tool("--tree", str(repo), "--n", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.listed(repo)["packages"]["fastfetch"], "2.71.0-0caramos2")

    def test_a_tree_of_caramos_ota_alone_keeps_the_list(self) -> None:
        repo = self.make_repo()
        shutil.rmtree(repo / "packages/fastfetch")
        shutil.rmtree(repo / "packages/caramos-ky-so")
        shutil.rmtree(repo / "packages/caramos-artwork")
        shutil.rmtree(repo / "packages/plugin")
        before = (repo / LIST).read_bytes()
        result = self.run_tool("--tree", str(repo), "--n", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((repo / LIST).read_bytes(), before)

    def test_a_build_of_caramos_desktop_alone_writes_no_list(self) -> None:
        repo = self.make_repo()
        before = (repo / LIST).read_bytes()
        out = self.tree / "out"
        result = self.run_tool("--repo", str(repo), "--out", str(out), "--package", "caramos-desktop", "--n", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((repo / LIST).read_bytes(), before, "the copy's caramos-ota/usr is a link into the repository")

    def test_a_release_keeps_what_git_has(self) -> None:
        require_tools("dpkg")
        repo = self.make_repo(ota="1.7.0-0caramos1")
        before = (repo / LIST).read_bytes()
        out = self.tree / "out"
        result = self.run_tool("--repo", str(repo), "--out", str(out), "--package", "caramos-ota", "--auto")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("not stamped", result.stdout)
        self.assertEqual((out / LIST).read_bytes(), before)

    def test_a_bad_list_or_changelog_stamps_nothing(self) -> None:
        for label, relative, text in (
                ("list", LIST, "{"),
                ("changelog", "packages/fastfetch/debian/changelog", "fastfetch\n")):
            with self.subTest(label):
                shutil.rmtree(self.tree / "repo", ignore_errors=True)
                repo = self.make_repo()
                (repo / relative).write_text(text, encoding="utf-8")
                before = (repo / OTA).read_bytes(), (repo / LIST).read_bytes()
                result = self.run_tool("--tree", str(repo), "--n", "1")
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertEqual(((repo / OTA).read_bytes(), (repo / LIST).read_bytes()), before)


class SeriesTests(TreeTestCase):
    """--series: the same source for another Ubuntu series."""

    def setUp(self) -> None:
        super().setUp()
        require_tools("dpkg")
        self.desktop = self.write(DESKTOP, changelog("caramos-desktop", "1.7.0-0caramos1"))
        self.ota = self.write(OTA, changelog("caramos-ota", "1.6.0-0caramos1"))

    def test_another_series(self) -> None:
        """Its name is the distribution, and the version sorts above the same build for noble: a computer that goes
        from one to the other gets the package of the new one."""
        for auto in (False, True):
            with self.subTest(auto=auto):
                stamped = stamp.stamp_tree(self.tree, 0, auto=auto, series="resolute")
                self.assertEqual(set(stamped.values()), {"1.7.0~test0-0caramos1+26.04.1"})
                for path in (self.ota, self.desktop):
                    self.assertEqual(stamp.changelog_series(path), "resolute")
        for older in ("1.7.0~test0-0caramos1", "1.6.0-0caramos1"):
            subprocess.run(["dpkg", "--compare-versions", older, "lt", "1.7.0~test0-0caramos1+26.04.1"], check=True)

    def test_a_release_of_that_series_itself(self) -> None:
        """2.0.0 exists for resolute only: no suffix, and tools/release/upload.py expects none."""
        self.write(DESKTOP, changelog("caramos-desktop", "2.0.0-0caramos1").replace(" noble;", " resolute;"))
        self.assertEqual(set(stamp.stamp_tree(self.tree, 1, auto=False).values()), {"2.0.0~test1-0caramos1"})

    def test_after_the_release(self) -> None:
        """--auto leaves a released tree alone, but never builds a package of one series with the entry of another."""
        self.write(OTA, changelog("caramos-ota", "1.7.0-0caramos1"))
        self.assertEqual(stamp.stamp_tree(self.tree, 0, auto=True, series="noble"), {})
        self.assertEqual(len(stamp.stamp_tree(self.tree, 0, auto=True, series="resolute")), 2)

    def test_a_series_nobody_knows(self) -> None:
        before = self.desktop.read_bytes()
        with self.assertRaisesRegex(ValueError, "plucky"):
            stamp.stamp_tree(self.tree, 0, auto=True, series="plucky")
        self.assertEqual(self.desktop.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
