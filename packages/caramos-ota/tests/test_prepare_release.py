"""Tests for explicit release version stamping."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota import rollout

ROOT = Path(__file__).parents[1]
SCRIPT = ROOT / "tools/prepare-release.py"
SPEC = importlib.util.spec_from_file_location("prepare_release", SCRIPT)
assert SPEC and SPEC.loader
prepare_release = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(prepare_release)

DESKTOP_CHANGELOG_1_0_16 = (
    "caramos-desktop (1.0.16-0caramos1) noble; urgency=medium\n\n"
    "  * Release CaramOS 1.0.16.\n\n"
    " -- Test <test@example.com>  Wed, 05 Aug 2026 00:00:00 +0700\n"
)
VERSION_FILES = {
    "scripts/config.sh": 'CARAMOS_VERSION="1.6.0"\n',
    "packages/caramos-ota/debian/changelog": (
        "caramos-ota (1.6.0-0caramos1) noble; urgency=medium\n\n"
        "  * Release CaramOS 1.6.0.\n\n"
        " -- Test <test@example.com>  Wed, 05 Aug 2026 00:00:00 +0700\n"
    ),
    "packages/caramos-desktop/debian/changelog": (
        "caramos-desktop (1.6.0-0caramos1) noble; urgency=medium\n\n"
        "  * Release CaramOS 1.6.0.\n\n"
        " -- Test <test@example.com>  Wed, 05 Aug 2026 00:00:00 +0700\n"
    ),
    "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/release_metadata.py": 'PRODUCT_VERSION = "1.6.0"\n',
    "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/constants.py": 'TOOL_VERSION = "1.6.0-0caramos1"\n',
}
LIST = "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/ppa_packages.json"
DESKTOP_BINARIES = ["caramos-branding", "caramos-desktop-cinnamon", "caramos-desktop-xfce", "caramos-settings-cinnamon",
                    "caramos-settings-common", "caramos-settings-xfce"]


def ppa_list(release: str, packages: dict[str, str]) -> str:
    return json.dumps({"schema": 1, "release": release, "with_this_release": DESKTOP_BINARIES, "packages": packages,
                       "may_remove": {}}, indent=2, sort_keys=True) + "\n"


def packages_index(*entries: tuple[str, str]) -> str:
    return "\n".join(f"Package: {name}\nVersion: {version}\nArchitecture: amd64\n" for name, version in entries)


def single_package(root: Path, folder: str, version: str) -> None:
    """packages/<folder> of a CaramOS package that is not caramos-ota or caramos-desktop, released at `version`."""
    debian = root / "packages" / folder / "debian"
    debian.mkdir(parents=True, exist_ok=True)
    (debian / "changelog").write_text(f"{folder} ({version}) noble; urgency=medium\n\n  * Entry.\n\n"
                                      " -- Test <test@example.com>  Wed, 05 Aug 2026 00:00:00 +0700\n",
                                      encoding="utf-8")
    (debian / "control").write_text(f"Source: {folder}\n\nPackage: {folder}\nArchitecture: all\n", encoding="utf-8")


VERSION_FILES[LIST] = ppa_list("1.6.0", {"caramos-business": "0.4.2", "fcitx5": "5.1.7-1build3+caramos2"})
OTHER_FILES = {
    "packages/caramos-ota/debian/control": "Source: caramos-ota\n",
    "packages/caramos-desktop/debian/control": "Source: caramos-desktop\n",
    "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota_update/migrations/20260101000000_test/manifest.json": '{"schema": 2}\n',
    # Generated from the changelog, which has no Release notes block here: prepare-release leaves it as it is.
    "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/release_history.py": (
        prepare_release.release_history.render_module([])
    ),
    # What the main PPA has: prepare-release reads it, never the network, in these tests.
    "Packages": packages_index(("caramos-business", "0.4.2"), ("fcitx5", "5.1.7-1build3+caramos2"),
                               ("caramos-ota", "1.6.0-0caramos1")),
}


def write_release_tree(root: Path) -> None:
    for relative, content in {**VERSION_FILES, **OTHER_FILES}.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def patch_release_paths(root: Path) -> contextlib.ExitStack:
    stack = contextlib.ExitStack()
    stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
    ota = root / "packages/caramos-ota"
    for name, path in (
        ("ROOT", root),
        ("CONFIG", root / "scripts/config.sh"),
        ("CHANGELOG", ota / "debian/changelog"),
        ("DESKTOP_CHANGELOG", root / "packages/caramos-desktop/debian/changelog"),
        ("RELEASE_METADATA", ota / "usr/lib/python3/dist-packages/caramos_ota/release_metadata.py"),
        ("CONSTANTS", ota / "usr/lib/python3/dist-packages/caramos_ota/constants.py"),
        ("RELEASE_HISTORY_MODULE", ota / "usr/lib/python3/dist-packages/caramos_ota/release_history.py"),
        ("LIST_FILE", root / LIST),
    ):
        stack.enter_context(mock.patch.object(prepare_release, name, path))
    stack.enter_context(offline(root / "Packages"))
    return stack


def offline(packages: Path) -> contextlib.AbstractContextManager:
    """The index from `packages` unless the call names a file of its own; never the PPA."""
    return mock.patch.object(prepare_release, "read_index",
                             lambda packages_file=None: Path(packages_file or packages).read_bytes())


def snapshot(root: Path) -> dict[str, bytes]:
    return {str(path.relative_to(root)): path.read_bytes() for path in root.rglob("*") if path.is_file()}


class PrepareReleaseTests(unittest.TestCase):
    def test_rejects_invalid_version_before_writes(self) -> None:
        with (
            mock.patch.object(prepare_release, "atomic_write") as atomic_write,
            mock.patch.object(prepare_release, "DESKTOP_CHANGELOG", Path("/nonexistent/caramos-desktop/changelog")),
        ):
            with self.assertRaisesRegex(ValueError, "invalid CaramOS release version"):
                prepare_release.prepare("release-next", check=False)
        atomic_write.assert_not_called()

    def test_refuses_test_versions_before_writes(self) -> None:
        # ~testN versions go to the test PPA from a copy (make upload-test) and are never stamped (qa 2.7).
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_release_tree(root)
            before = snapshot(root)
            with patch_release_paths(root), mock.patch.object(prepare_release, "atomic_write") as atomic_write:
                for version in ("1.7.0~test1", "1.7.0~", "1.7.0-rc1~1"):
                    with self.subTest(version=version):
                        with self.assertRaisesRegex(ValueError, "invalid CaramOS release version"):
                            prepare_release.prepare(version, check=False)
                        with self.assertRaisesRegex(ValueError, "invalid CaramOS release version"):
                            prepare_release.prepare(version, check=True)
            atomic_write.assert_not_called()
            self.assertEqual(snapshot(root), before)

    def test_takes_no_number_that_the_rollout_gate_cannot_read(self) -> None:
        """Such a release would have no rollout and no stop: every computer would take it at its next check, whatever
        the CaramOS site says (caramos_ota.rollout, rule 6)."""

        self.assertEqual(rollout.RELEASE.pattern, prepare_release.VERSION_RE.pattern + r"(~test[0-9]{1,4})?",
                         "the gate reads what is released here, and its test builds")
        for version in ("1.7.0.3+fix1", "1.7.0.3-rc1", "1.7.1000", "1.7.0.3.1", "1", "1.7.0\n", "١.٧"):
            with self.subTest(version), mock.patch.object(prepare_release, "CONFIG", Path("/nonexistent/config.sh")), \
                    self.assertRaisesRegex(ValueError, "invalid CaramOS release version"):
                prepare_release.prepare(version, check=False)

    def test_every_number_so_far_is_one_that_the_gate_reads(self) -> None:
        changelog = (ROOT / "debian/changelog").read_text(encoding="utf-8")
        versions = re.findall(r"^caramos-ota \((.+)\) ", changelog, re.MULTILINE)
        self.assertGreater(len(versions), 60)
        self.assertIn("1.0.2-0caramos1", versions)
        for version in versions:
            with self.subTest(version):
                release = rollout.release_of(version)
                stamped = release.partition("~")[0]         # a branch build puts its ~testN on top, in a copy
                self.assertTrue(prepare_release.VERSION_RE.fullmatch(stamped))
                for test_build in (f"{stamped}~test0", f"{stamped}~test12"):
                    self.assertEqual(test_build, rollout.release_of(f"{test_build}-0caramos1"))

    def test_stamps_only_release_metadata_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            config = root / "scripts/config.sh"
            changelog = root / "packages/caramos-ota/debian/changelog"
            desktop_changelog = root / "packages/caramos-desktop/debian/changelog"
            release_metadata = root / "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/release_metadata.py"
            constants = root / "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/constants.py"
            history = root / "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/release_history.py"
            migration = root / "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota_update/migrations/20260101000000_test/manifest.json"
            for path in (config, changelog, desktop_changelog, release_metadata, constants, migration):
                path.parent.mkdir(parents=True, exist_ok=True)
            config.write_text('CARAMOS_VERSION="1.0.16"\n', encoding="utf-8")
            changelog.write_text(
                "caramos-ota (1.0.16-0caramos1) noble; urgency=medium\n\n"
                "  * Existing release.\n\n"
                " -- Test <test@example.com>  Wed, 05 Aug 2026 00:00:00 +0700\n",
                encoding="utf-8",
            )
            desktop_changelog.write_text(DESKTOP_CHANGELOG_1_0_16, encoding="utf-8")
            release_metadata.write_text('PRODUCT_VERSION = "1.0.16"\n', encoding="utf-8")
            constants.write_text('TOOL_VERSION = "1.0.16-0caramos1"\n', encoding="utf-8")
            history.write_text(prepare_release.release_history.render_module([]), encoding="utf-8")
            migration.write_text('{"schema": 2}\n', encoding="utf-8")
            migration_before = migration.read_bytes()
            listing = root / LIST
            listing.write_text(ppa_list("1.0.16", {"fcitx5": "1.0"}), encoding="utf-8")
            (root / "Packages").write_text(packages_index(("fcitx5", "1.0")), encoding="utf-8")

            with (
                mock.patch.object(prepare_release, "ROOT", root),
                mock.patch.object(prepare_release, "CONFIG", config),
                mock.patch.object(prepare_release, "CHANGELOG", changelog),
                mock.patch.object(prepare_release, "DESKTOP_CHANGELOG", desktop_changelog),
                contextlib.redirect_stdout(io.StringIO()),
                mock.patch.object(prepare_release, "RELEASE_METADATA", release_metadata),
                mock.patch.object(prepare_release, "CONSTANTS", constants),
                mock.patch.object(prepare_release, "RELEASE_HISTORY_MODULE", history),
                mock.patch.object(prepare_release, "LIST_FILE", listing),
                offline(root / "Packages"),
            ):
                prepare_release.prepare("1.0.17", check=False)
                prepare_release.prepare("1.0.17", check=True)

            self.assertIn('CARAMOS_VERSION="1.0.17"', config.read_text(encoding="utf-8"))
            self.assertIn('PRODUCT_VERSION = "1.0.17"', release_metadata.read_text(encoding="utf-8"))
            self.assertIn('TOOL_VERSION = "1.0.17-0caramos1"', constants.read_text(encoding="utf-8"))
            self.assertTrue(changelog.read_text(encoding="utf-8").startswith("caramos-ota (1.0.17-0caramos1)"))
            self.assertEqual(migration_before, migration.read_bytes())
            self.assertEqual(json.loads(listing.read_text(encoding="utf-8"))["release"], "1.0.17")

    def test_check_fails_when_metadata_is_not_stamped(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            config = root / "config.sh"
            changelog = root / "changelog"
            desktop_changelog = root / "desktop-changelog"
            release_metadata = root / "release_metadata.py"
            constants = root / "constants.py"
            history = root / "release_history.py"
            config.write_text('CARAMOS_VERSION="1.0.16"\n', encoding="utf-8")
            changelog.write_text("caramos-ota (1.0.16-0caramos1) noble; urgency=medium\n", encoding="utf-8")
            desktop_changelog.write_text(DESKTOP_CHANGELOG_1_0_16, encoding="utf-8")
            release_metadata.write_text('PRODUCT_VERSION = "1.0.16"\n', encoding="utf-8")
            constants.write_text('TOOL_VERSION = "1.0.16-0caramos1"\n', encoding="utf-8")
            history.write_text(prepare_release.release_history.render_module([]), encoding="utf-8")

            with (
                mock.patch.object(prepare_release, "ROOT", root),
                mock.patch.object(prepare_release, "CONFIG", config),
                mock.patch.object(prepare_release, "CHANGELOG", changelog),
                mock.patch.object(prepare_release, "DESKTOP_CHANGELOG", desktop_changelog),
                contextlib.redirect_stdout(io.StringIO()),
                mock.patch.object(prepare_release, "RELEASE_METADATA", release_metadata),
                mock.patch.object(prepare_release, "CONSTANTS", constants),
                mock.patch.object(prepare_release, "RELEASE_HISTORY_MODULE", history),
            ):
                with self.assertRaisesRegex(RuntimeError, "release metadata is not stamped"):
                    prepare_release.prepare("1.0.17", check=True)

    def test_stamps_caramos_desktop_changelog(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            write_release_tree(root)
            desktop_changelog = root / "packages/caramos-desktop/debian/changelog"

            with patch_release_paths(root):
                prepare_release.prepare("1.7.0", check=False, timestamp="Sun, 20 Dec 2026 10:00:00 +0700")
                prepare_release.prepare("1.7.0", check=True)

            lines = desktop_changelog.read_text(encoding="utf-8").splitlines()
            self.assertEqual("caramos-desktop (1.7.0-0caramos1) noble; urgency=medium", lines[0])
            self.assertEqual("  * Release CaramOS 1.7.0.", lines[2])
            self.assertEqual(
                " -- Vietnam Linux Family <developer@vietnamlinuxfamily.net>  Sun, 20 Dec 2026 10:00:00 +0700",
                lines[4],
            )
            self.assertEqual("caramos-desktop (1.6.0-0caramos1) noble; urgency=medium", lines[6])

    def test_check_names_unstamped_desktop_changelog(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            write_release_tree(root)
            desktop_changelog = root / "packages/caramos-desktop/debian/changelog"

            with patch_release_paths(root):
                prepare_release.prepare("1.7.0", check=False)
                desktop_changelog.write_text(VERSION_FILES["packages/caramos-desktop/debian/changelog"], encoding="utf-8")
                with self.assertRaises(RuntimeError) as raised:
                    prepare_release.prepare("1.7.0", check=True)

            message = str(raised.exception)
            self.assertIn("packages/caramos-desktop/debian/changelog", message)
            self.assertNotIn("packages/caramos-ota/debian/changelog", message)
            self.assertNotIn("scripts/config.sh", message)

    def test_unexpected_changelog_header_names_the_file(self) -> None:
        # Both changelogs are debian/changelog of a package in this repository: the message says which file to open.
        for package, other in (("caramos-ota", "caramos-desktop"), ("caramos-desktop", "caramos-ota")):
            for text in (VERSION_FILES[f"packages/{other}/debian/changelog"], "", "\n"):
                with self.subTest(package=package, text=text[:20]), tempfile.TemporaryDirectory() as temp_dir:
                    root = Path(temp_dir)
                    write_release_tree(root)
                    changelog = root / f"packages/{package}/debian/changelog"
                    changelog.write_text(text, encoding="utf-8")
                    before = snapshot(root)
                    with patch_release_paths(root):
                        for check in (False, True):
                            with self.assertRaises(RuntimeError) as raised:
                                prepare_release.prepare("1.7.0", check=check)
                            self.assertIn(str(changelog), str(raised.exception))
                            self.assertIn(f"{package} (", str(raised.exception))
                    self.assertEqual(snapshot(root), before)

    def test_missing_desktop_changelog_changes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            write_release_tree(root)
            desktop_changelog = root / "packages/caramos-desktop/debian/changelog"
            desktop_changelog.unlink()
            before = snapshot(root)
            with patch_release_paths(root):
                for check in (False, True):
                    with self.assertRaises(FileNotFoundError) as raised:
                        prepare_release.prepare("1.7.0", check=check)
                    self.assertEqual(raised.exception.filename, str(desktop_changelog))
            self.assertEqual(snapshot(root), before)

    def test_caramos_ota_entry_byte_for_byte(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            write_release_tree(root)
            with patch_release_paths(root):
                prepare_release.prepare("1.7.0", check=False, timestamp="Sun, 20 Dec 2026 10:00:00 +0700")
            self.assertEqual(
                (root / "packages/caramos-ota/debian/changelog").read_bytes(),
                (
                    "caramos-ota (1.7.0-0caramos1) noble; urgency=medium\n"
                    "\n"
                    "  * Release CaramOS 1.7.0.\n"
                    "  * Run all pending timestamp migrations by migration ID ledger.\n"
                    "\n"
                    " -- Vietnam Linux Family <developer@vietnamlinuxfamily.net>  Sun, 20 Dec 2026 10:00:00 +0700\n"
                    "\n" + VERSION_FILES["packages/caramos-ota/debian/changelog"]
                ).encode(),
            )

    def test_touches_only_version_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            write_release_tree(root)
            before = snapshot(root)

            with patch_release_paths(root):
                prepare_release.prepare("1.7.0", check=False)

            after = snapshot(root)
            self.assertEqual(set(before), set(after))
            changed = {path for path in after if after[path] != before[path]}
            self.assertEqual(set(VERSION_FILES), changed)

    # ---- The package list (review R2, TC-PKG-05) ----------------------------------------------------------------

    def test_the_list_is_written_with_the_release(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            write_release_tree(root)
            single_package(root, "caramos-business", "0.4.3")
            single_package(root, "caramos-artwork", "0.1")
            others = {path: path.read_bytes() for path in (root / "packages").glob("*/debian/changelog")
                      if path.parts[-3] not in ("caramos-ota", "caramos-desktop")}
            with patch_release_paths(root):
                prepare_release.prepare("1.7.0", check=False)
            written = json.loads((root / LIST).read_text(encoding="utf-8"))
            self.assertEqual(written["release"], "1.7.0")
            self.assertEqual(written["packages"], {"caramos-artwork": "0.1", "caramos-business": "0.4.3",
                                                   "fcitx5": "5.1.7-1build3+caramos2"})
            self.assertEqual((root / LIST).read_text(encoding="utf-8"), ppa_list("1.7.0", written["packages"]))
            self.assertEqual(len(others), 2)
            for path, content in others.items():
                self.assertEqual(path.read_bytes(), content, "a single package keeps its own changelog")

    def test_no_index_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            write_release_tree(root)
            before = snapshot(root)
            for packages in (root / "missing", root / "packages"):
                with self.subTest(packages.name), patch_release_paths(root), \
                        contextlib.redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(prepare_release.main(["1.7.0", "--packages-file", str(packages)]), 2)
                self.assertIn("prepare-release", err.getvalue())
                self.assertEqual(snapshot(root), before, "all six other files and the list as before")

    def test_a_stop_of_the_list_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            write_release_tree(root)
            single_package(root, "caramos-business", "0.4.1")  # the PPA has 0.4.2: not in git
            before = snapshot(root)
            with patch_release_paths(root), contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(prepare_release.main(["1.7.0"]), 1)
            self.assertIn("0.4.1", err.getvalue())
            self.assertIn("0.4.2", err.getvalue())
            self.assertEqual(snapshot(root), before)

    def test_check_refuses_an_old_list(self) -> None:
        """make check-release runs ppa-packages.py --check --release after prepare-release.py --check."""

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            write_release_tree(root)
            single_package(root, "caramos-business", "0.4.3")
            with patch_release_paths(root):
                prepare_release.prepare("1.7.0", check=False)
            tool = ROOT / "tools/ppa-packages.py"

            def check(release: str) -> subprocess.CompletedProcess[str]:
                return subprocess.run([sys.executable, "-I", str(tool), "--check", "--release", release,
                                       "--packages-file", str(root / "Packages"), "--list-file", str(root / LIST),
                                       "--top", str(root)], capture_output=True, text=True, check=False)

            self.assertEqual(check("1.7.0").returncode, 0, check("1.7.0").stderr)
            single_package(root, "caramos-business", "0.4.4")
            behind = check("1.7.0")
            self.assertEqual(behind.returncode, 1)
            self.assertIn("caramos-business: listed as 0.4.3, the release has 0.4.4", behind.stdout)
            single_package(root, "caramos-business", "0.4.3")
            only_release = check("1.7.0.1")
            self.assertEqual(only_release.returncode, 1)
            self.assertEqual(only_release.stdout, "release: 1.7.0 -> 1.7.0.1\n")

    def test_check_release_runs_the_list_check(self) -> None:
        makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
        target = re.search(r"^check-release:\n((?:\t.*\n)+)", makefile, re.MULTILINE)[1].splitlines()
        stamped = [index for index, line in enumerate(target) if "prepare-release.py --check" in line]
        listed = [index for index, line in enumerate(target) if "ppa-packages.py" in line]
        self.assertEqual(len(listed), 1, target)
        self.assertIn("--check --release '$(VERSION)'", target[listed[0]])
        self.assertLess(stamped[0], listed[0])


if __name__ == "__main__":
    unittest.main()
