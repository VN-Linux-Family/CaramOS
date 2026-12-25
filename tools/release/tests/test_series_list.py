"""series_list.py: what the computers of a series get from a PPA, and that an image holds nothing of ours that no PPA has.

    python3 -B -m unittest discover -s tools/release/tests -t tools/release -p test_series_list.py
"""

from __future__ import annotations

import contextlib
import io
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import ppa
import release
import series_list

TOP = series_list.TOP
RESOLUTE = ppa.BY_UBUNTU["resolute"]
IMAGES = Path(__file__).with_name("images-resolute.tsv")


def images() -> dict[str, dict[str, str]]:
    found: dict[str, dict[str, str]] = {}
    for line in IMAGES.read_text(encoding="utf-8").splitlines():
        if not line.startswith("#"):
            image, name, version = line.split("\t")
            found.setdefault(image, {})[name] = version
    return found


class Images(unittest.TestCase):
    def test_nothing_of_ours_in_the_images_is_missing(self) -> None:
        self.assertEqual({"cinnamon", "xfce"}, images().keys())
        self.assertGreaterEqual(min(map(len, images().values())), 15)
        self.assertEqual([], series_list.lacking(TOP, RESOLUTE, images()))

    def test_every_package_that_leaves_the_list_is_seen(self) -> None:
        """Take one source after the other away: the images that hold it must say so."""

        whole = series_list.tool.binaries_for(TOP, RESOLUTE)
        inside = {name for packages in images().values() for name in packages if name in whole}
        self.assertGreater(len(inside), 15)
        for folder in sorted({whole[name] for name in inside}):
            rest = {name: where for name, where in whole.items() if where != folder}
            with self.subTest(folder), mock.patch.object(series_list.tool, "binaries_for", return_value=rest):
                said = " ".join(series_list.lacking(TOP, RESOLUTE, images()))
                # Lotus's own number says nothing of us while it comes from Lotus's archive.
                if folder != "packages/fcitx5-lotus":
                    self.assertIn("is ours, and the list for resolute lacks it", said)

    def test_what_counts_as_ours(self) -> None:
        for name, version, ours in (
                ("xfce4-taskmanager", "1.5.8-1build1+caramos1", True), ("caramos-new", "1.0", True),
                ("thing", "1.0+26.04.2", True), ("linux-image-generic", "7.3.0-23.23~26.04.1", False),
                ("shim-signed", "1.59", False), ("fcitx5-frontend-gtk3", "5.1.6-1", False)):
            with self.subTest(name):
                self.assertEqual(ours, series_list.tool.looks_like_ours(name, version))
        self.assertEqual(["caramos-new", "caramos-upgrade"], series_list.tool.not_sent(TOP, RESOLUTE, {
            "caramos-app-center": "1.4.4", "caramos-new": "1.0", "caramos-upgrade": "0.1.0"}))

    def test_a_package_that_waits_for_the_owner_is_not_in_an_image(self) -> None:
        self.assertEqual(["broadcom-sta-dkms"], series_list.tool.not_sent(
            TOP, RESOLUTE, {"broadcom-sta-dkms": "6.30.223.271-33caramos1"}))

    def test_the_command_as_the_page_writes_it(self) -> None:
        """`python3 -I` leaves the folder of the program out of its path."""

        run = subprocess.run([sys.executable, "-I", "-B", str(TOP / "tools/release/series_list.py"), "--help"],
                             cwd=tempfile.gettempdir(), capture_output=True, text=True, check=False)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_the_command(self) -> None:
        with tempfile.TemporaryDirectory(prefix="caramos-series-list-") as folder:
            manifest = Path(folder) / "manifest"
            for more, code in (("", 0), ("xfce4-foo:amd64\t1-1+caramos1\n", 1)):
                manifest.write_text("bash\t5.3-1\nfcitx5\t5.1.19-1caramos1\n" + more, encoding="utf-8")
                with self.subTest(more), contextlib.redirect_stdout(io.StringIO()) as out, \
                        contextlib.redirect_stderr(io.StringIO()) as said:
                    self.assertEqual(code, series_list.main(["--image", f"new={manifest}", "--tsv"]))
                self.assertEqual(bool(code), "new: xfce4-foo 1-1+caramos1 is ours" in said.getvalue())
                table = {line.split("\t")[0]: line.split("\t")[3] for line in out.getvalue().splitlines()}
                self.assertEqual(("new", "no"), (table["fcitx5"], table["opensc"]))


# Ours has a patch in the program alone (panel/main.c): what is built with Ubuntu's libxfce4panel-2.0-dev is the same.
SAME_HEADERS = {"xfce4-panel"}


class List(unittest.TestCase):
    def setUp(self) -> None:
        self.rows = series_list.rows(TOP, RESOLUTE)

    def test_the_two_ways_to_count_agree(self) -> None:
        """binaries_for runs no Makefile, the rows ask every one of them."""

        self.assertEqual({name for row in self.rows if not row.waits for name in row.binaries},
                         series_list.tool.binaries_for(TOP, RESOLUTE).keys())
        noble = {name for row in series_list.rows(TOP, ppa.OLDEST) for name in row.binaries}
        self.assertEqual(noble, series_list.tool.binaries_for(TOP, ppa.OLDEST).keys())

    def test_it_is_what_the_chain_sends(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            singles = {source: version for _, source, version, _ in release._single_packages(TOP, {}, RESOLUTE)}
        self.assertEqual(singles, {row.source: row.version for row in self.rows
                                   if not row.waits and not row.unreleased and row.source not in series_list.LAST})

    def test_each_is_built_like_launchpad_every_week(self) -> None:
        """resolute-builds.yml. caramos-desktop and caramos-ota: pr-checks.yml and resolute.yml build those two."""

        text = (TOP / ".github/workflows/resolute-builds.yml").read_text(encoding="utf-8")
        matrix = re.findall(r"[^\s,\"]+", re.search(r"^ *package: \[(.*?)\]", text, re.MULTILINE | re.DOTALL)[1])
        self.assertEqual(sorted(row.folder.removeprefix("packages/") for row in self.rows
                                if row.source not in series_list.tool.OWN_RELEASE), sorted(matrix))

    def test_what_has_to_be_there_first(self) -> None:
        """Every package of ours in a Build-Depends stands in BEFORE; what stands there comes earlier in the list."""

        maker = {name: row.source for row in self.rows for name in row.binaries}
        order = [row.source for row in self.rows]
        for row in self.rows:
            for first in row.before:
                self.assertLess(order.index(first), order.index(row.source), f"{first} before {row.source}")
            control = TOP / row.folder / "debian/control"
            if control.exists():
                field = re.search(r"^Build-Depends:(.*(?:\n[ \t].*)*)", control.read_text(encoding="utf-8"), re.MULTILINE)
                asked = {maker[name] for name in re.findall(r"[a-z0-9][a-z0-9.+-]+", field[1] if field else "")
                         if name in maker} - {row.source}
                self.assertLessEqual(asked - SAME_HEADERS, set(row.before), row.source)
        self.assertEqual(["caramos-artwork", "caramos-desktop", "caramos-ota"],
                         [row.source for row in self.rows if not row.waits][-3:])


if __name__ == "__main__":
    unittest.main()
