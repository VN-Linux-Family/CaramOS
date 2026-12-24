"""One source, two Ubuntu series (tools/series.py, series/README.md): which files a build takes, and that the files of a
series still belong to the ones they stand for."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PACKAGE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE_DIR / "tools"))

import series  # noqa: E402

TOOL = PACKAGE_DIR / "tools/series.py"
# The folders of the source that a series may have a part of its own of: the tools read these through tools/series.py.
LAYERED = ("debian/", "payload/", "patches/", "vendor/spices/patches/", "data/own-files.tsv")
ROWS_ADDED = "data/own-files.tsv"  # its rows are added to the others, it takes nobody's place


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class SourceTests(unittest.TestCase):
    """The files of series/ in this source."""

    def test_the_two_series(self) -> None:
        self.assertEqual(series.known(PACKAGE_DIR), ["noble", "resolute"])

    def test_noble_has_no_files_of_its_own(self) -> None:
        """What a 1.x computer gets is outside series/: README.md, 3."""
        self.assertEqual([path.name for path in (PACKAGE_DIR / "series/noble").iterdir()], ["README"])

    def test_every_file_is_read_by_a_tool(self) -> None:
        for name in series.known(PACKAGE_DIR):
            own = PACKAGE_DIR / "series" / name
            for path in own.rglob("*"):
                relative = path.relative_to(own).as_posix()
                if path.is_dir() or relative in ("README", "replaces.tsv"):
                    continue
                with self.subTest(file=f"{name}/{relative}"):
                    self.assertTrue(relative.startswith(LAYERED), f"no tool reads it; the folders: {LAYERED}")

    def test_what_it_replaces_is_what_it_was_compared_with(self) -> None:
        for name in series.known(PACKAGE_DIR):
            own = PACKAGE_DIR / "series" / name
            replaced = {
                path.relative_to(own).as_posix()
                for path in own.rglob("*")
                if not path.is_dir() and os.path.lexists(PACKAGE_DIR / path.relative_to(own))
            } - {ROWS_ADDED}
            table = own / "replaces.tsv"
            lines = table.read_text(encoding="utf-8").splitlines() if table.is_file() else []
            rows = dict(line.split("\t") for line in lines if not line.startswith("#"))
            self.assertEqual(set(rows), replaced, f"series/{name}/replaces.tsv: one row for each file that takes "
                                                  "another one's place")
            for relative, known in rows.items():
                with self.subTest(file=relative):
                    self.assertEqual(
                        sha256(PACKAGE_DIR / relative), known,
                        f"{relative} has changed since series/{name}/{relative} was compared with it: does the change "
                        "belong there too? Then write the new checksum",
                    )


class ToolTests(unittest.TestCase):
    """tools/series.py on a small source."""

    def setUp(self) -> None:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-series-")))
        self.enterContext(mock.patch.dict(os.environ))
        os.environ.pop(series.VARIABLE, None)
        self.changelog("noble")
        for file in ("series/noble/README", "series/new/payload/p/etc/a", "series/new/payload/p/etc/only-new",
                     "payload/p/etc/a", "payload/p/etc/b"):
            path = self.folder / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(file, encoding="utf-8")

    def changelog(self, distribution: str) -> None:
        path = self.folder / "debian/changelog"
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"p (1.0-0caramos1) {distribution}; urgency=medium\n\n  * x\n", encoding="utf-8")

    def texts(self) -> dict[str, str]:
        return {name: path.read_text() for name, path in series.tree(self.folder, "payload/p").items() if path.is_file()}

    def test_the_files_of_a_build(self) -> None:
        self.assertEqual(self.texts(), {"etc/a": "payload/p/etc/a", "etc/b": "payload/p/etc/b"})
        self.changelog("new")
        own = "series/new/payload/p/etc"
        self.assertEqual(self.texts(), {"etc/a": f"{own}/a", "etc/b": "payload/p/etc/b", "etc/only-new": f"{own}/only-new"})
        self.assertEqual(sorted(series.entries(self.folder, "payload/p/etc")), ["a", "b", "only-new"])
        self.assertEqual(series.source(self.folder, "payload/p/etc/a"), self.folder / own / "a")
        self.assertEqual(series.source(self.folder, "payload/p/etc/b"), self.folder / "payload/p/etc/b")

    def test_a_series_without_a_folder_stops_the_build(self) -> None:
        for distribution in ("UNRELEASED", "plucky", "noble-proposed"):
            self.changelog(distribution)
            with self.subTest(distribution=distribution), self.assertRaises(series.SeriesError):
                series.tree(self.folder, "payload/p")

    def test_the_tests_can_name_the_series(self) -> None:
        with mock.patch.dict(os.environ, {series.VARIABLE: "new"}):
            self.assertIn("etc/only-new", self.texts())

    def test_the_series_of_this_machine(self) -> None:
        for machine, expected in (
            ({"UBUNTU_CODENAME": "new", "VERSION_CODENAME": "adrien"}, "new"),
            ({"VERSION_CODENAME": "new"}, "new"),
            ({"VERSION_CODENAME": "trixie"}, "noble"),
        ):
            with self.subTest(machine=machine), mock.patch("platform.freedesktop_os_release", return_value=machine):
                self.assertEqual(series.here(self.folder), expected)
        answer = subprocess.run([sys.executable, "-I", str(TOOL), "here"], capture_output=True, text=True, check=True)
        self.assertIn(answer.stdout.strip(), series.known(PACKAGE_DIR))


if __name__ == "__main__":
    unittest.main()
