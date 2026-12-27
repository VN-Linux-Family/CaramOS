"""tools/mint_data.py: Mint's lists out of a mintupgrade .deb, and what is different by now. The package is made up; the
real one is read when it is there ($CARAMOS_MINTUPGRADE_DEB)."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fakepkg import make_deb

PACKAGE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE_DIR / "tools"))

import mint_data  # noqa: E402

from caramos_upgrade import mint  # noqa: E402

REAL = "CARAMOS_MINTUPGRADE_DEB"
TEXT = '''"""Words before."""
ORIGIN = "Linux Mint 1"
ORIGIN_CODENAME = "old"
ORIGIN_BASE_CODENAME = "oldbase"
DESTINATION = "Linux Mint 2"
DESTINATION_CODENAME = "new"
DESTINATION_BASE_CODENAME = "newbase"
KEYRING_MINT = "/mint.gpg"
KEYRING_BASE = "/base.gpg"
KEYRING_DBGSYM = "/dbgsym.gpg"
SUPPORTED_EDITIONS = ["cinnamon", "mate", "xfce"]
CHECK_UP_TO_DATE = ["apt"]
CHECK_ABSENT = ["ippusbxd"]
CHECK_PRESENT = ["os-prober"]
IMPORTANT_PACKAGES = ["nemo", "cinnamon"]
PACKAGES_PRE_REMOVALS = []
NEW_ORPHANS_TO_KEEP = []
PACKAGES_ADDITIONS = ["tree"]
PACKAGES_ADDITIONS_CINNAMON = ["velocitty"]
PACKAGES_ADDITIONS_MATE = ["mate-calc"]
PACKAGES_ADDITIONS_XFCE = ["labwc"]
KERNEL_META = ["linux-generic"]
PACKAGES_REMOVALS = ["aptdaemon"]
PACKAGES_REMOVALS_CINNAMON = ["gnome-terminal"]
PACKAGES_REMOVALS_MATE = ["mate-system-monitor"]
PACKAGES_REMOVALS_XFCE = ["mugshot"]
'''


class MintDataCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-data-")))
        self.table = self.tmp / "table.json"

    def deb(self, text: str = TEXT, steps: str = "pass\n", name: str = "mintupgrade", version: str = "1",
            changed: str = "checks.py") -> Path:
        folder = self.tmp / f"deb-{len(list(self.tmp.iterdir()))}"
        folder.mkdir()
        files = {mint_data.CONSTANTS: text} | {f"{mint_data.FOLDER}/{one}": "pass\n" for one in mint_data.STEPS}
        files = {place.removeprefix("."): content for place, content in files.items()}
        files[f"{mint_data.FOLDER}/{changed}".removeprefix(".")] = steps
        return make_deb(folder, name, files, version=version)

    def run_tool(self, action: str, deb: Path) -> tuple[int, str]:
        said = io.StringIO()
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
            code = mint_data.main([action, "--deb", str(deb), "--table", str(self.table)])
        return code, said.getvalue()


class ReadTests(MintDataCase):
    def test_the_table(self) -> None:
        self.assertEqual(self.run_tool("write", self.deb()), (0, "table.json: from mintupgrade 1\n"))
        table = json.loads(self.table.read_text(encoding="utf-8"))
        self.assertEqual(table["source"]["version"], "1")
        self.assertEqual((table["from"], table["to"]), ({"mint": "old", "ubuntu": "oldbase"},
                                                        {"mint": "new", "ubuntu": "newbase"}))
        self.assertEqual(table["important"], ["cinnamon", "nemo"])
        self.assertEqual(table["removals"], {"all": ["aptdaemon"], "cinnamon": ["gnome-terminal"], "xfce": ["mugshot"]})

    def test_nothing_of_it_is_run(self) -> None:
        mark = self.tmp / "ran"
        bad = TEXT.replace('["tree"]', f'[open({str(mark)!r}, "w").name]')
        code, said = self.run_tool("write", self.deb(bad))
        self.assertEqual(code, 2)
        self.assertIn("PACKAGES_ADDITIONS is computed", said)
        self.assertFalse(mark.exists() or self.table.exists())

    def test_what_it_does_not_know_is_an_error(self) -> None:
        for text, words in (
            (TEXT + 'PACKAGES_POST_REMOVALS = ["x1"]\n', "something new: PACKAGES_POST_REMOVALS"),
            (TEXT.replace('KERNEL_META = ["linux-generic"]\n', ""), "does not have KERNEL_META"),
            (TEXT + 'PACKAGES_REMOVALS += ["x1"]\n', "not a plain assignment"),
            (TEXT + "import os\n", "not a plain assignment"),
            (TEXT + 'KERNEL_META = ["linux-new"]\n', "KERNEL_META is there twice"),
            (TEXT.replace('["tree"]', '"tree"'), "PACKAGES_ADDITIONS is not a list of packages"),
            (TEXT.replace('["tree"]', '["tree --purge"]'), "PACKAGES_ADDITIONS is not a list of packages"),
            (TEXT.replace('["tree"]', '["tree-"]'), "PACKAGES_ADDITIONS is not a list of packages"),
            (TEXT.replace('["tree"]', '["tree+"]'), "PACKAGES_ADDITIONS is not a list of packages"),
            (TEXT.replace('["tree"]', "[" * 5000 + "]" * 5000), "constants_mint.py"),
            (TEXT.replace('["tree"]', "-" * 100_000 + "1"), "constants_mint.py"),
            (TEXT.replace('"new"', "7"), "DESTINATION_CODENAME is not a text"),
            (TEXT + "x = (\n", "constants_mint.py: "),
        ):
            with self.subTest(words=words):
                code, said = self.run_tool("write", self.deb(text))
                self.assertEqual(code, 2, said)
                self.assertIn(words, said)

    def test_a_list_that_nobody_acts_on(self) -> None:
        for name in ("PACKAGES_PRE_REMOVALS", "NEW_ORPHANS_TO_KEEP"):
            for action in ("write", "check"):
                with self.subTest(name=name, action=action):
                    code, said = self.run_tool(action, self.deb(TEXT.replace(f"{name} = []", f'{name} = ["cups"]')))
                    self.assertEqual(code, 2)
                    self.assertIn(f"{name} is not empty any more", said)

    def test_more_than_any_mintupgrade_has(self) -> None:
        """A small file that unpacks to a lot: read as a stream, and only so far."""
        with mock.patch.object(mint_data, "MOST_UNPACKED", 100_000):
            self.assertEqual(self.run_tool("write", self.deb())[0], 0)
            code, said = self.run_tool("write", self.deb(steps="#" * 200_000))
        self.assertEqual(code, 2)
        self.assertIn("more than 100000 bytes unpacked", said)

    def test_no_such_package(self) -> None:
        code, said = self.run_tool("check", self.deb(name="mintupdate"))
        self.assertEqual((code, "not mintupgrade" in said), (2, True))
        nothing = self.tmp / "nothing.deb"
        nothing.write_text("<html>", encoding="utf-8")
        self.assertEqual(self.run_tool("write", nothing)[0], 2)
        self.assertEqual(self.run_tool("write", self.tmp / "missing.deb")[0], 2)


class CheckTests(MintDataCase):
    def setUp(self) -> None:
        super().setUp()
        self.run_tool("write", self.deb())

    def test_a_new_version_with_the_same_lists(self) -> None:
        """Also in another order."""
        same = TEXT.replace('["nemo", "cinnamon"]', '["cinnamon", "nemo"]')
        self.assertEqual(self.run_tool("check", self.deb(same, version="2"))[0], 0)

    def test_every_difference_on_a_line(self) -> None:
        new = TEXT.replace('["tree"]', '["iw"]').replace("newbase", "newer")
        code, said = self.run_tool("check", self.deb(new, version="2"))
        self.assertEqual(code, 1)
        self.assertEqual(said.splitlines(), ["additions.all: + iw", "additions.all: - tree", "to.ubuntu: newbase -> newer"])

    def test_changed_steps(self) -> None:
        for name in ("checks.py", "apt_utils.py", "mintupgrade.py", "mint.postinstall"):
            with self.subTest(name=name):
                code, said = self.run_tool("check", self.deb(steps="purge everything\n", changed=name))
                self.assertEqual((code, said.split(",")[0]), (1, name))

    def test_no_table(self) -> None:
        self.table.unlink()
        self.assertEqual(self.run_tool("check", self.deb())[0], 2)


class OurTableTests(unittest.TestCase):
    def test_what_the_program_reads_of_it(self) -> None:
        table = mint.table()
        self.assertEqual((table["from"], table["to"]), ({"mint": "zena", "ubuntu": "noble"},
                                                        {"mint": "adrien", "ubuntu": "resolute"}))
        for edition, comes, goes in (("cinnamon", "velocitty", "gnome-terminal"), ("xfce", "labwc", "mugshot")):
            self.assertIn(comes, mint.additions(edition))
            self.assertIn(goes, mint.removals(edition))
            self.assertIn("tree", mint.additions(edition))
            self.assertNotIn("sysstat", mint.additions(edition))  # Mint adds it, CaramOS does not
            self.assertIn("aptdaemon", mint.removals(edition))
        self.assertNotIn("labwc", mint.additions("cinnamon"))

    def test_the_real_package(self) -> None:
        value = os.environ.get(REAL)
        if not value:
            self.skipTest(f"{REAL} is not set: `make check-mint-data` compares the table with Mint's own package")
        said = io.StringIO()
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
            code = mint_data.main(["check", "--deb", value])
        self.assertEqual(code, 0, said.getvalue())


if __name__ == "__main__":
    unittest.main()
