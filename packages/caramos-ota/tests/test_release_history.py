"""RELEASE_HISTORY is generated from the release notes blocks of debian/changelog (TC-REL-05).

tools/release-history.py reads the "Release notes (vi)" and "Release notes (en)" blocks of caramos-ota's changelog
and writes caramos_ota/release_history.py. The comparison with the hand-written tuple (TC-REL-05) is in
test_release_history_hand_written.py, branch only until the 1.7.0 merge.
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import test_prepare_release as prepare_fixture

PKG_DIR = Path(__file__).resolve().parents[1]
ROOT = PKG_DIR.parents[1]
TOOL = PKG_DIR / "tools/release-history.py"
CHANGELOG = PKG_DIR / "debian/changelog"
MODULE = PKG_DIR / "usr/lib/python3/dist-packages/caramos_ota/release_history.py"
STAMP_TOOL = ROOT / "tools/build/stamp_test_build.py"
DESKTOP_CHANGELOG = ROOT / "packages/caramos-desktop/debian/changelog"


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


release_history = load("release_history_tool", TOOL)
SAMPLE = release_history.ReleaseNotes(
    "1.6.0.1", "Tiêu đề của bản 1.6.0.1", "Title of 1.6.0.1",
    ("Ghi chú một.", "Ghi chú hai."), ("Note one.", "Note two."),
)

TRAILER = " -- Vietnam Linux Family <developer@vietnamlinuxfamily.net>  Mon, 21 Dec 2026 10:00:00 +0700"
TEST_ENTRY = (
    "caramos-ota (1.7.0~test0-0caramos1) noble; urgency=medium\n\n"
    "  * Test build from caramos-1.7-packages, not a release.\n\n"
    f"{TRAILER}\n\n"
)


def entry(version: str, block: str = "") -> str:
    """One changelog entry with a bullet and, when given, a notes block after it."""

    return (
        f"caramos-ota ({version}) noble; urgency=medium\n\n"
        "  * A change.\n"
        "    - Its detail.\n"
        f"{block}\n"
        f"{TRAILER}\n\n"
    )


def run_tool(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-I", str(TOOL), *args], capture_output=True, text=True, check=False)


def assert_round_trip(case: unittest.TestCase, rows) -> None:
    """format_block, then parse_entries, gives each row back; every line within 79 columns."""

    case.assertTrue(rows)
    for row in rows:
        with case.subTest(version=row[0]):
            notes = release_history.ReleaseNotes(*row)
            block = release_history.format_block(notes)
            for line in block.splitlines():
                case.assertLessEqual(len(line), 79, line)
            parsed = release_history.parse_entries(entry(f"{row[0]}-0caramos1", block))
            case.assertEqual([notes], parsed)
            case.assertEqual(tuple(row), tuple(parsed[0]))


def changelog_entries() -> tuple:
    return tuple(tuple(notes) for notes in release_history.parse_entries(CHANGELOG.read_text(encoding="utf-8")))


class ReleaseHistoryTests(unittest.TestCase):
    def test_round_trip(self) -> None:
        # Every entry of the real changelog, and a sample.
        assert_round_trip(self, (*changelog_entries(), tuple(SAMPLE)))

    def test_module_in_sync(self) -> None:
        result = run_tool("--check")
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertTrue(MODULE.read_text(encoding="utf-8").startswith(release_history.HEADER + "\n"))
        caramos_ota = load("caramos_ota_release_history", MODULE)
        self.assertEqual(changelog_entries(), caramos_ota.RELEASE_HISTORY)
        from caramos_ota import release_metadata

        self.assertEqual(caramos_ota.RELEASE_HISTORY, release_metadata.RELEASE_HISTORY)

    def test_without_the_module_there_are_no_notes(self) -> None:
        """It loads when caramos-ota starts: a broken one costs the notes, not the update that brings its fix."""

        path = MODULE.with_name("release_metadata.py")
        own = (re.search(r'^PRODUCT_VERSION = "(.+)"$', path.read_text(encoding="utf-8"), re.M).group(1), "Có", "Some")
        wrong = (None, ((),), (own,), ((*own, None, None),), ((*own, ("Một.",), None),))
        for broken in (None, types.ModuleType("empty"),
                       *(types.SimpleNamespace(RELEASE_HISTORY=history) for history in wrong)):
            with self.subTest(broken=broken), mock.patch.dict(sys.modules, {"caramos_ota.release_history": broken}):
                metadata = load("caramos_ota.release_metadata", path)
                self.assertEqual(((), "", ()), (metadata.RELEASE_HISTORY, metadata.RELEASE_TITLE_VI,
                                                metadata.RELEASE_NOTES_VI))

    def test_check_reports_stale_module(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            module = Path(tmp) / "release_history.py"
            module.write_text(MODULE.read_text(encoding="utf-8").replace("1.5.4.12", "1.5.4.99", 1), encoding="utf-8")
            result = run_tool("--check", "--module", str(module))
            self.assertEqual(1, result.returncode, result.stdout + result.stderr)
            self.assertIn("1.5.4.99", result.stdout)
            self.assertEqual(0, run_tool("--write", "--module", str(module)).returncode)
            self.assertEqual(MODULE.read_text(encoding="utf-8"), module.read_text(encoding="utf-8"))

    def test_malformed_block_refused(self) -> None:
        vi_only = "  * Release notes (vi): Tiêu đề\n    - Một dòng.\n"
        en_block = "  * Release notes (en): Title\n    - One line.\n    - Two lines.\n"
        cases = {
            "vi without en": vi_only,
            "en without vi": en_block,
            "different note counts": vi_only + en_block,
            "en before vi": en_block + vi_only,
            "a bullet after the block": vi_only + "  * Release notes (en): Title\n    - One line.\n  * More.\n",
        }
        with tempfile.TemporaryDirectory() as tmp:
            for name, block in cases.items():
                with self.subTest(name):
                    changelog = Path(tmp) / "changelog"
                    changelog.write_text(entry("1.6.1-0caramos1") + entry("1.6.0.3-0caramos1", block), encoding="utf-8")
                    with self.assertRaisesRegex(release_history.MalformedNotes, r"^1\.6\.0\.3-0caramos1: "):
                        release_history.parse_entries(changelog.read_text(encoding="utf-8"))
                    result = run_tool("--check", "--changelog", str(changelog), "--module", str(Path(tmp) / "m.py"))
                    self.assertEqual(2, result.returncode, result.stdout + result.stderr)
                    self.assertIn("1.6.0.3-0caramos1", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)

    def test_same_version_twice_refused(self) -> None:
        block = release_history.format_block(SAMPLE)
        changelog = entry("1.6.0.1-0caramos2", block) + entry("1.6.0.1-0caramos1", block)
        refused = r"^1\.6\.0\.1-0caramos1: CaramOS 1\.6\.0\.1 already"
        with self.assertRaisesRegex(release_history.MalformedNotes, refused):
            release_history.parse_entries(changelog)

    def test_format_refuses_text_that_does_not_round_trip(self) -> None:
        good = release_history.ReleaseNotes("1.6.1", "Tiêu đề", "Title", ("Một.",), ("One.",))
        for bad in (good._replace(title_vi="Hai  dấu cách"), good._replace(notes_en=("Two\nlines",)),
                    good._replace(notes_vi=("",)), good._replace(notes_vi=("A", "B")),
                    # Wraps right before "- z", which would read back as a note.
                    good._replace(title_vi="w " * 28 + "- z")):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    release_history.format_block(bad)

    def test_block_from_hand_written_tuple(self) -> None:
        # At a merge of main, a new hand-written entry of main's release_metadata.py becomes a notes block.
        with tempfile.TemporaryDirectory() as tmp:
            metadata = Path(tmp) / "release_metadata.py"
            other = ("1.6.0", "Bản 1.6.0", "1.6.0", ("Một.",), ("One.",))
            metadata.write_text(
                '"""As main writes it by hand."""\n\nPRODUCT_VERSION = "1.6.0.1"\n\n'
                "RELEASE_HISTORY: tuple[tuple[str, str, str, tuple[str, ...], tuple[str, ...]], ...] = "
                f"({tuple(SAMPLE)!r}, {other!r})\n", encoding="utf-8")
            result = run_tool("--block", str(metadata), "1.6.0.1")
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual(release_history.format_block(SAMPLE), result.stdout)
            missing = run_tool("--block", str(metadata), "1.6.0.9")
            self.assertEqual(2, missing.returncode)
            self.assertIn("no entry 1.6.0.9", missing.stderr)

    def test_test_entry_skipped(self) -> None:
        text = CHANGELOG.read_text(encoding="utf-8")
        self.assertEqual(release_history.parse_entries(text), release_history.parse_entries(TEST_ENTRY + text))

    def test_notes_in_test_entry_refused(self) -> None:
        block = release_history.format_block(release_history.ReleaseNotes("1.7.0", "Tiêu đề", "Title", (), ()))
        with tempfile.TemporaryDirectory() as tmp:
            changelog = Path(tmp) / "changelog"
            changelog.write_text(entry("1.7.0~test0-0caramos1", block) + CHANGELOG.read_text(encoding="utf-8"),
                                 encoding="utf-8")
            result = run_tool("--check", "--changelog", str(changelog), "--module", str(Path(tmp) / "m.py"))
        self.assertEqual(2, result.returncode, result.stdout + result.stderr)
        self.assertIn("1.7.0~test0-0caramos1", result.stderr)
        self.assertIn("test build", result.stderr)

    def test_stamped_tree_in_sync(self) -> None:
        # Every build from the branch is stamped (tools/build/README.md); its dh_auto_test runs this suite. The
        # source package alone (Launchpad, the job launchpad) has no tools/build: nothing to stamp a copy with.
        if not STAMP_TOOL.is_file() or not DESKTOP_CHANGELOG.is_file():
            self.skipTest("no tools/build/stamp_test_build.py or caramos-desktop changelog: a source package tree")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "stamped"
            stamp = subprocess.run(
                # -B: it loads modules from this folder, and what it left there would go into the package that is built.
                [sys.executable, "-I", "-B", str(STAMP_TOOL), "--repo", str(ROOT), "--out", str(out),
                 "--package", "caramos-ota", "--n", "0"],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(0, stamp.returncode, stamp.stdout + stamp.stderr)
            stamped = out / "packages/caramos-ota"
            text = (stamped / "debian/changelog").read_text(encoding="utf-8")
            self.assertRegex(text.splitlines()[0], r"^caramos-ota \([0-9.]+~test0-0caramos1(\+26\.04\.1)?\) (noble|resolute); ")
            check = subprocess.run([sys.executable, "-I", str(stamped / "tools/release-history.py"), "--check"],
                                   capture_output=True, text=True, check=False)
            self.assertEqual(0, check.returncode, check.stdout + check.stderr)
            # The stamped ~test entry adds nothing (test_release_history_hand_written.py compares with the tuple).
            self.assertEqual(changelog_entries(), tuple(tuple(notes) for notes in release_history.parse_entries(text)))

    def test_prepare_release_regenerates(self) -> None:
        prepare_release = prepare_fixture.prepare_release
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepare_fixture.write_release_tree(root)
            changelog = root / "packages/caramos-ota/debian/changelog"
            module = root / "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/release_history.py"
            notes = release_history.ReleaseNotes("1.7.0", "Tiêu đề 1.7.0", "Title of 1.7.0", ("Một.",), ("One.",))
            with prepare_fixture.patch_release_paths(root):
                prepare_release.prepare("1.7.0", check=False)
                self.assertNotIn('"1.7.0"', module.read_text(encoding="utf-8"))
                # The release's notes go into its changelog entry, after its bullets.
                text = changelog.read_text(encoding="utf-8")
                head, tail = text.split("\n\n -- ", 1)
                changelog.write_text(f"{head}\n{release_history.format_block(notes)}\n -- {tail}", encoding="utf-8")
                with self.assertRaisesRegex(RuntimeError, "release_history.py"):
                    prepare_release.prepare("1.7.0", check=True)
                prepare_release.prepare("1.7.0", check=False)
                prepare_release.prepare("1.7.0", check=True)
            generated = load("generated_release_history", module).RELEASE_HISTORY
            self.assertEqual((tuple(notes),), generated)

    def test_prepare_release_refuses_malformed_block(self) -> None:
        prepare_release = prepare_fixture.prepare_release
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepare_fixture.write_release_tree(root)
            changelog = root / "packages/caramos-ota/debian/changelog"
            changelog.write_text(entry("1.7.0-0caramos1", "  * Release notes (vi): Chỉ có tiếng Việt\n"),
                                 encoding="utf-8")
            before = prepare_fixture.snapshot(root)
            with prepare_fixture.patch_release_paths(root):
                # prepare-release loads its own copy of the tool, so its own MalformedNotes.
                with self.assertRaisesRegex(prepare_release.release_history.MalformedNotes, "^1.7.0-0caramos1: "):
                    prepare_release.prepare("1.7.0", check=False)
            self.assertEqual(before, prepare_fixture.snapshot(root))


if __name__ == "__main__":
    unittest.main()
