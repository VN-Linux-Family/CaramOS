"""Tests for explicit release version stamping."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import re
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
OTHER_FILES = {
    "packages/caramos-ota/debian/control": "Source: caramos-ota\n",
    "packages/caramos-desktop/debian/control": "Source: caramos-desktop\n",
    "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota_update/migrations/20260101000000_test/manifest.json": '{"schema": 2}\n',
    # Generated from the changelog, which has no Release notes block here: prepare-release leaves it as it is.
    "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/release_history.py": (
        prepare_release.release_history.render_module([])
    ),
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
    ):
        stack.enter_context(mock.patch.object(prepare_release, name, path))
    return stack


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
                prepare_release.prepare("1.0.17", check=False)
                prepare_release.prepare("1.0.17", check=True)

            self.assertIn('CARAMOS_VERSION="1.0.17"', config.read_text(encoding="utf-8"))
            self.assertIn('PRODUCT_VERSION = "1.0.17"', release_metadata.read_text(encoding="utf-8"))
            self.assertIn('TOOL_VERSION = "1.0.17-0caramos1"', constants.read_text(encoding="utf-8"))
            self.assertTrue(changelog.read_text(encoding="utf-8").startswith("caramos-ota (1.0.17-0caramos1)"))
            self.assertEqual(migration_before, migration.read_bytes())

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


if __name__ == "__main__":
    unittest.main()
