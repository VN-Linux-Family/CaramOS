"""Tests for explicit release version stamping."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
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
CONSTANTS = "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/constants.py"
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
                             lambda _version, packages_file=None: Path(packages_file or packages).read_bytes())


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
            listing = root / "ppa_packages.json"
            listing.write_text(ppa_list("1.0.16", {}), encoding="utf-8")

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

    def test_an_entry_is_newer_than_the_one_below_it(self) -> None:
        """1.7.0.1 carried the planned hour of its release. 2.0.0 closed on the evening before got an older date, which
        lintian calls an error."""
        planned = "Sat, 26 Dec 2026 09:00:00 +0700"
        for now, expected in (("Fri, 25 Dec 2026 04:45:48 +0700", "Sat, 26 Dec 2026 09:01:00 +0700"),
                              ("Sat, 26 Dec 2026 01:30:00 +0000", "Sat, 26 Dec 2026 09:01:00 +0700"),
                              (planned, "Sat, 26 Dec 2026 09:01:00 +0700"),
                              ("Sat, 26 Dec 2026 09:00:01 +0700", "Sat, 26 Dec 2026 09:00:01 +0700")):
            with self.subTest(now), tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                write_release_tree(root)
                with patch_release_paths(root):
                    prepare_release.prepare("1.7.0.1", check=False, timestamp=planned)
                    prepare_release.prepare("1.7.0.2", check=False, timestamp=now)
                for package in ("caramos-ota", "caramos-desktop"):
                    text = (root / f"packages/{package}/debian/changelog").read_text(encoding="utf-8")
                    dates = [line.partition(">  ")[2] for line in text.splitlines() if line.startswith(" -- ")]
                    self.assertEqual(dates[:2], [expected, planned])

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

    # ---- A rebuild: Launchpad could not build a package, and nothing changes on computers (review R3) ------------

    def released(self, version: str = "1.7.0") -> Path:
        """The tree of a release that prepare-release stamped."""

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        write_release_tree(root)
        with patch_release_paths(root):
            prepare_release.prepare(version, check=False)
        return root

    def rebuild(self, root: Path, package: str, reason: str) -> tuple[int, str]:
        with patch_release_paths(root), contextlib.redirect_stderr(io.StringIO()) as err, \
                mock.patch.object(prepare_release, "read_index", side_effect=AssertionError("a rebuild reads no index")):
            code = prepare_release.main(["--rebuild", package, "--reason", reason])
        return code, err.getvalue()

    def changed(self, root: Path, before: dict[str, bytes]) -> set[str]:
        after = snapshot(root)
        self.assertEqual(set(before), set(after), "no new file, no lost one")
        return {path for path in after if after[path] != before[path]}

    def test_rebuild_changes_one_changelog(self) -> None:
        for package, also in (("caramos-desktop", set()), ("caramos-ota", {CONSTANTS})):
            changelog = f"packages/{package}/debian/changelog"
            with self.subTest(package):
                root = self.released()
                for revision in (2, 3):
                    before = snapshot(root)
                    reason = f"Launchpad's builder had no space left ({revision})."
                    self.assertEqual(self.rebuild(root, package, reason), (0, ""))
                    self.assertEqual(self.changed(root, before), {changelog, *also})
                    text = (root / changelog).read_text(encoding="utf-8")
                    self.assertTrue(text.endswith(before[changelog].decode()), "the older entries as they were")
                    entry = text.removesuffix(before[changelog].decode()).splitlines()
                    self.assertEqual(entry[:4], [f"{package} (1.7.0-0caramos{revision}) noble; urgency=medium", "",
                                                 f"  * {reason}", ""])
                    self.assertRegex(entry[4], r"^ -- Vietnam Linux Family <developer@vietnamlinuxfamily\.net>  "
                                               r"\w{3}, \d\d \w{3} \d{4} \d\d:\d\d:\d\d [+-]\d{4}$")
                    self.assertEqual(entry[5:], [""])
                    if also:
                        self.assertEqual((root / CONSTANTS).read_text(encoding="utf-8"),
                                         f'TOOL_VERSION = "1.7.0-0caramos{revision}"\n')

    def test_a_long_reason_is_wrapped(self) -> None:
        """lintian counts a line above 80 characters, and CI fails on it."""

        reason = ("Máy dựng của Launchpad hết chỗ trống khi đang nén gói caramos-settings-cinnamon nên dừng giữa "
                  "chừng, dựng lại đúng mã nguồn cũ, máy người dùng không đổi gì.")
        root = self.released()
        self.assertEqual(self.rebuild(root, "caramos-desktop", reason)[0], 0)
        body = (root / "packages/caramos-desktop/debian/changelog").read_text(encoding="utf-8").split("\n\n")[1]
        lines = body.splitlines()
        self.assertGreater(len(lines), 1)
        self.assertLessEqual(max(map(len, lines)), 80)
        self.assertEqual([line[:4] for line in lines], ["  * "] + ["    "] * (len(lines) - 1))
        self.assertEqual(" ".join(line[4:] for line in lines), reason)

    def test_check_accepts_a_rebuild(self) -> None:
        root = self.released()
        for package in ("caramos-desktop", "caramos-desktop", "caramos-ota"):
            self.assertEqual(self.rebuild(root, package, "Built again.")[0], 0)
            with patch_release_paths(root):
                prepare_release.prepare("1.7.0", check=True)
        # `make release VERSION=1.7.0` prepares before it builds an ISO: a rebuilt package keeps its number.
        before = snapshot(root)
        with patch_release_paths(root):
            prepare_release.prepare("1.7.0", check=False)
        self.assertEqual(self.changed(root, before), set())
        # The next release starts at the first build again, in both.
        with patch_release_paths(root):
            prepare_release.prepare("1.7.0.1", check=False)
            prepare_release.prepare("1.7.0.1", check=True)
        for package in ("caramos-ota", "caramos-desktop"):
            first = (root / f"packages/{package}/debian/changelog").read_text(encoding="utf-8").splitlines()[0]
            self.assertEqual(first, f"{package} (1.7.0.1-0caramos1) noble; urgency=medium")
        self.assertEqual((root / CONSTANTS).read_text(encoding="utf-8"), 'TOOL_VERSION = "1.7.0.1-0caramos1"\n')

    def test_an_urgent_release(self) -> None:
        """Launchpad builds urgency=high before the others: whoever releases an urgent fix writes that into its entry
        (1.6.0.1). `make release VERSION=...` prepares once more before it builds: no second entry of the release."""

        root = self.released()
        for package in ("caramos-ota", "caramos-desktop"):
            path = root / f"packages/{package}/debian/changelog"
            path.write_text(path.read_text(encoding="utf-8").replace("urgency=medium", "urgency=high", 1), encoding="utf-8")
        before = snapshot(root)
        with patch_release_paths(root):
            prepare_release.prepare("1.7.0", check=False)
            prepare_release.prepare("1.7.0", check=True)
        self.assertEqual(self.changed(root, before), set())
        for package in ("caramos-ota", "caramos-desktop"):
            self.assertEqual(self.rebuild(root, package, "Built again."), (0, ""))
            first = (root / f"packages/{package}/debian/changelog").read_text(encoding="utf-8").splitlines()[0]
            self.assertEqual(first, f"{package} (1.7.0-0caramos2) noble; urgency=medium")

    def test_check_refuses_two_release_numbers(self) -> None:
        """Both changelogs, scripts/config.sh, release_metadata.py and the list have one release number."""

        other = self.released("1.7.0.1")
        for path in VERSION_FILES:
            with self.subTest(path):
                root = self.released()
                shutil.copy(other / path, root / path)
                if path == LIST:
                    self.assertIn('"release": "1.7.0.1"', (root / path).read_text(encoding="utf-8"))
                with patch_release_paths(root), self.assertRaises(RuntimeError) as raised:
                    prepare_release.prepare("1.7.0", check=True)
                self.assertEqual(str(raised.exception), f"release metadata is not stamped: {path}")

    def test_check_refuses_another_tool_version(self) -> None:
        root = self.released()
        self.assertEqual(self.rebuild(root, "caramos-ota", "Built again.")[0], 0)
        (root / CONSTANTS).write_text('TOOL_VERSION = "1.7.0-0caramos1"\n', encoding="utf-8")
        with patch_release_paths(root), self.assertRaisesRegex(RuntimeError, f"not stamped: {CONSTANTS}$"):
            prepare_release.prepare("1.7.0", check=True)

    def test_no_rebuild_of_what_is_no_release(self) -> None:
        for name, path, first in (
            ("two release numbers", "packages/caramos-ota/debian/changelog", "caramos-ota (1.6.0-0caramos1) noble;"),
            ("a test build", "packages/caramos-desktop/debian/changelog",
             "caramos-desktop (1.7.0~test1-0caramos1) noble;"),
            ("not released yet", "packages/caramos-desktop/debian/changelog",
             "caramos-desktop (1.7.0-0caramos1) UNRELEASED;"),
            ("another package's changelog", "packages/caramos-desktop/debian/changelog",
             "caramos-ota (1.7.0-0caramos1) noble;"),
            ("an empty changelog", "packages/caramos-desktop/debian/changelog", None),
        ):
            with self.subTest(name):
                root = self.released()
                text = (root / path).read_text(encoding="utf-8")
                (root / path).write_text("" if first is None else f"{first}{text.partition(';')[2]}", encoding="utf-8")
                before = snapshot(root)
                code, said = self.rebuild(root, "caramos-desktop", "Built again.")
                self.assertEqual(code, 1, said)
                self.assertRegex(said, r"^prepare-release: .+; nothing written\n$")
                self.assertEqual(self.changed(root, before), set())

    def test_a_reason_is_one_line(self) -> None:
        for reason in ("", "   ", "one\ntwo", "one\n\n -- Somebody <x@example.com>  Mon, 21 Dec 2026 10:00:00 +0700",
                       "tab\tstop", "bell\a"):
            with self.subTest(reason):
                root = self.released()
                before = snapshot(root)
                code, said = self.rebuild(root, "caramos-desktop", reason)
                self.assertEqual(code, 1, said)
                self.assertIn("reason", said)
                self.assertEqual(self.changed(root, before), set())

    def test_a_reason_that_opens_release_notes_is_refused(self) -> None:
        root = self.released()
        before = snapshot(root)
        self.assertEqual(self.rebuild(root, "caramos-ota", "Release notes (vi): dựng lại")[0], 2)
        self.assertEqual(self.changed(root, before), set())

    def test_the_command_line_of_a_rebuild(self) -> None:
        for arguments in (["--rebuild", "caramos-desktop"], ["--reason", "x"], ["1.7.0", "--reason", "x"],
                          ["1.7.0", "--rebuild", "caramos-ota", "--reason", "x"], ["--check"], [],
                          ["--check", "--rebuild", "caramos-ota", "--reason", "x"],
                          ["--rebuild", "caramos-ota", "--reason", "x", "--packages-file", "Packages"],
                          ["--rebuild", "caramos-business", "--reason", "x"], ["--rebuild", "", "--reason", "x"]):
            with self.subTest(arguments), contextlib.redirect_stderr(io.StringIO()), \
                    mock.patch.object(prepare_release, "prepare", side_effect=AssertionError), \
                    mock.patch.object(prepare_release, "rebuild", side_effect=AssertionError), \
                    self.assertRaises(SystemExit) as stopped:
                prepare_release.main(arguments)
            self.assertEqual(stopped.exception.code, 2)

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

    def test_a_cut_while_writing_writes_nothing(self) -> None:
        """An error and a Ctrl-C alike, before and after each file has its new content."""

        write = prepare_release.atomic_write
        root = self.released("1.6.0.1")
        before = snapshot(root)
        for error in (OSError(28, "No space left on device"), KeyboardInterrupt()):
            for after in (False, True):
                for number in range(1, len(VERSION_FILES) + 1):
                    calls = 0

                    def cut(path: Path, content: str) -> None:
                        nonlocal calls
                        calls += 1
                        if calls != number:
                            write(path, content)
                            return
                        if after:
                            write(path, content)
                        raise error

                    with self.subTest(error=type(error).__name__, after=after, number=number), \
                            patch_release_paths(root), mock.patch.object(prepare_release, "atomic_write", cut), \
                            self.assertRaises(type(error)):
                        prepare_release.prepare("1.7.0", check=False)
                    self.assertGreaterEqual(calls, number, "it was cut")
                    self.assertEqual(snapshot(root), before)

    def test_a_cut_write_leaves_no_file_behind(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "changelog"
            path.write_text("old\n", encoding="utf-8")
            for error in (OSError(28, "No space left on device"), KeyboardInterrupt()):
                with self.subTest(type(error).__name__), mock.patch.object(Path, "replace", side_effect=error), \
                        self.assertRaises(type(error)):
                    prepare_release.atomic_write(path, "new\n")
                self.assertEqual({entry.name: entry.read_text(encoding="utf-8") for entry in Path(temp_dir).iterdir()},
                                 {"changelog": "old\n"})

    def test_an_error_names_its_own_file(self) -> None:
        """Only what is wrong with the list or the index is called the package list."""

        root = self.released()
        (root / "scripts/config.sh").unlink()
        for arguments in (["1.7.0.1"], ["--check", "1.7.0"], ["--rebuild", "caramos-desktop", "--reason", "x"]):
            with self.subTest(arguments), patch_release_paths(root), \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(prepare_release.main(arguments), 2)
                self.assertIn(str(root / "scripts/config.sh"), err.getvalue())
                self.assertNotIn("package list", err.getvalue())
        root = self.released()
        (root / LIST).write_text("{", encoding="utf-8")
        for arguments in (["1.7.0.1"], ["--check", "1.7.0"]):
            with self.subTest(arguments), patch_release_paths(root), \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(prepare_release.main(arguments), 2)
                self.assertIn("the package list: ", err.getvalue())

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


class MakeTests(unittest.TestCase):
    """The two targets, run by the real make on a tree of files that prepare-release stamped."""

    def setUp(self) -> None:
        missing = [tool for tool in ("make", "dpkg-parsechangelog") if not shutil.which(tool)]
        if missing:
            self.skipTest(f"not installed: {', '.join(missing)}")
        rollout_row = ROOT.parents[1] / "tools/release/rollout_row.py"
        if not rollout_row.is_file():
            self.skipTest("the source package has no tools/release")
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        write_release_tree(self.root)
        with patch_release_paths(self.root):
            prepare_release.prepare("1.7.0", check=False)
        self.ota = self.root / "packages/caramos-ota"
        for name in ("Makefile", "tools/prepare-release.py", "tools/ppa-packages.py", "tools/release-history.py",
                     "usr/lib/python3/dist-packages/caramos_ota/release_packages.py",
                     "usr/lib/python3/dist-packages/caramos_ota/series.py"):
            (self.ota / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, self.ota / name)
        (self.root / "tools/release").mkdir(parents=True)
        (self.root / "tools/unconfirmed_copyright.py").write_text("", encoding="utf-8")  # no picture stops
        shutil.copy(rollout_row, self.root / "tools/release/rollout_row.py")
        self.step = self.ota / ("usr/lib/python3/dist-packages/caramos_ota_update/migrations/"
                                "20270105100000_hand_over_to_packages/migration.py")
        self.step.parent.mkdir(parents=True)
        self.step.write_text("def run(context):\n    pass\n", encoding="utf-8")

    def make(self, *arguments: str, **environment: str) -> subprocess.CompletedProcess[str]:
        # A `make` above this one passes its flags and variables down; these runs must not inherit them.
        inherited = {name: value for name, value in os.environ.items()
                     if name not in ("MAKEFLAGS", "MFLAGS", "MAKELEVEL", "MAKEOVERRIDES", "PACKAGE", "REASON", "VERSION")}
        return subprocess.run(["make", "--no-print-directory", "-C", str(self.ota), *arguments], capture_output=True,
                              text=True, env={**inherited, "PYTHONDONTWRITEBYTECODE": "1", **environment}, check=False)

    def first_lines(self, package: str) -> list[str]:
        return (self.root / f"packages/{package}/debian/changelog").read_text(encoding="utf-8").splitlines()[:3]

    def check_release(self, version: str) -> subprocess.CompletedProcess[str]:
        return self.make("check-release", f"VERSION={version}", f"PACKAGES_FILE={self.root}/Packages")

    def git(self, *arguments: str) -> None:
        environment = {**{name: value for name, value in os.environ.items() if not name.startswith("GIT_")},
                       "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        subprocess.run(["git", "-C", str(self.root), "-c", "user.name=test", "-c", "user.email=test@localhost",
                        *arguments], check=True, capture_output=True, env=environment)

    def test_check_release_wants_the_handover_to_say_its_own_number(self) -> None:
        """A forgotten HANDOVER_RELEASE sends the handover to every computer at once, without its 5% row."""

        def says(number: str) -> None:
            self.step.write_text(f'HANDOVER_RELEASE = "{number}"\n', encoding="utf-8")

        for number, code, words in (("1.7.0", 0, ""), ("1.7.1", 2, "a later release than this one, 1.7.0"),
                                    ("1.6.9", 2, "no tag ota-1.6.9"), ("1.7.0~test3", 2, "left from the test PPA")):
            with self.subTest(number=number):
                says(number)
                result = self.check_release("1.7.0")
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)
                self.assertIn(words, result.stderr)
        if not shutil.which("git"):
            self.skipTest("git is not installed")
        # A hotfix after the handover keeps its number; the tags lie where REPOSITORY says, or in this folder.
        says("1.6.9")
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "the handover")
        self.git("tag", "ota-1.6.9")
        self.assertEqual(self.check_release("1.7.0").returncode, 0)
        with tempfile.TemporaryDirectory() as elsewhere:
            (self.root / ".git").rename(Path(elsewhere, ".git"))
            self.assertNotEqual(self.check_release("1.7.0").returncode, 0)
            result = self.make("check-release", "VERSION=1.7.0", f"PACKAGES_FILE={self.root}/Packages",
                               f"REPOSITORY={elsewhere}")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_check_release_accepts_any_revision(self) -> None:
        result = self.check_release("1.7.0")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for package in ("caramos-desktop", "caramos-ota"):
            result = self.make("prepare-rebuild", f"PACKAGE={package}", "REASON=Built again.")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = self.check_release("1.7.0")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for version in ("1.7.0.1", "1.7", "1.7.0-0caramos2"):
            with self.subTest(version):
                self.assertNotEqual(self.check_release(version).returncode, 0)

    def test_the_reason_reaches_the_changelog_as_it_is(self) -> None:
        reason = """Launchpad's "builder" stopped: $5 & `x` $(id) 100% \\n; #1, thử lại."""
        for number, arguments in enumerate(([f"REASON={reason}"], [])):  # and from the environment
            environment = {} if arguments else {"REASON": reason}
            result = self.make("prepare-rebuild", "PACKAGE=caramos-desktop", *arguments, **environment)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(self.first_lines("caramos-desktop"),
                             [f"caramos-desktop (1.7.0-0caramos{number + 2}) noble; urgency=medium", "",
                              f"  * {reason}"])

    def test_prepare_rebuild_needs_both(self) -> None:
        """PACKAGE is a variable of the Makefile itself: left out, it is not taken for caramos-ota."""

        before = snapshot(self.root)
        for arguments, environment in (
            ([], {}), (["REASON=x"], {}), (["REASON=x"], {"PACKAGE": "caramos-desktop"}),
            (["PACKAGE=caramos-desktop"], {}), (["PACKAGE=caramos-desktop", "REASON="], {}),
            (["PACKAGE=caramos-desktop", "REASON=  "], {}), (["PACKAGE=caramos-business", "REASON=x"], {}),
            (["PACKAGE=", "REASON=x"], {}), (["PACKAGE=caramos-ota caramos-desktop", "REASON=x"], {}),
        ):
            with self.subTest(arguments=arguments, environment=environment):
                result = self.make("prepare-rebuild", *arguments, **environment)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Usage: make prepare-rebuild PACKAGE=", result.stderr)
                self.assertEqual(snapshot(self.root), before)


if __name__ == "__main__":
    unittest.main()
