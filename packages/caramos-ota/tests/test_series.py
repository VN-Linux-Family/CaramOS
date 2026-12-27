"""The table of the series that CaramOS is built for (caramos_ota.series), and what a computer says of itself."""

from __future__ import annotations

import ast
import io
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from caramos_ota import release, series, stats
from caramos_ota_update import registry, seed
from computer_1x import caramos_ota_of_1x

LIBRARY = Path(series.__file__).resolve().parents[1]
NOBLE, RESOLUTE = series.ALL
# What Mint's base-files says on each.
OS_RELEASE = 'NAME="Linux Mint"\nVERSION_CODENAME={mint}\nUBUNTU_CODENAME={ubuntu}\n'


class TableTests(unittest.TestCase):
    def test_the_rows(self) -> None:
        self.assertEqual([("noble", "Linux Mint 22.3", "zena", "1"), ("resolute", "Linux Mint 27", "adrien", "2")],
                         [(row.ubuntu, row.mint_name, row.mint, row.caramos) for row in series.ALL])

    def test_no_name_stands_for_two_series(self) -> None:
        for field in ("ubuntu", "mint_name", "mint", "caramos", "ppa_suite", "version_suffix"):
            self.assertEqual(len(series.ALL), len({getattr(row, field) for row in series.ALL}), field)

    def test_where_a_release_of_it_is_made(self) -> None:
        """tools/release and build.yml read this. A second row on main would let a tag of 2.x go on a commit of 1.x."""

        self.assertEqual([("main", True), ("caramos-2.0", False)], [(row.branch, row.iso_on_github) for row in series.ALL])
        self.assertEqual(["22.3", "27"], [row.mint_version for row in series.ALL])

    def test_the_series_of_a_linux_mint(self) -> None:
        for number, row in (("22.3", NOBLE), ("22", NOBLE), ("27", RESOLUTE), ("27.1", RESOLUTE), ("2", NOBLE), ("270", NOBLE)):
            self.assertIs(row, series.of_mint(number), number)

    def test_the_kernel_that_an_update_follows(self) -> None:
        """Mint 22.3 comes with linux-generic-hwe-24.04. Mint 27 comes with linux-generic (7.0): the ISO changes it."""

        self.assertEqual(["generic-hwe-24.04", "generic-hwe-26.04-edge"], [row.kernel for row in series.ALL])

    def test_the_first_series_is_the_one_that_is_meant_without_a_word(self) -> None:
        self.assertEqual([True, False], [series.is_first(row) for row in series.ALL])
        self.assertEqual([False, True], [series.may_have_nothing_yet(row) for row in series.ALL])

    def test_only_the_oldest_has_migrations(self) -> None:
        self.assertEqual([True, False], [row.migrations for row in series.ALL])

    def test_the_engine_names_no_series_elsewhere(self) -> None:
        """Migrations are history: each names the release it was written for."""

        word = re.compile(r"\b(?:noble|zena|resolute|adrien)\b")
        found = []
        for package in ("caramos_ota", "caramos_ota_update", "caramos_ota_notifier"):
            for path in sorted((LIBRARY / package).rglob("*.py")):
                if "migrations" in path.parts or path.name == "series.py":
                    continue
                tree = ast.parse(path.read_text(encoding="utf-8"))
                texts = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}  # docstrings
                found += [f"{path.relative_to(LIBRARY)}: {node.value}" for node in ast.walk(tree)
                          if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in texts
                          and word.search(node.value)]
        self.assertEqual([], found)


class HereTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def write(self, name: str, content: str) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def test_each_series(self) -> None:
        for row in series.ALL:
            self.write("usr/lib/os-release", OS_RELEASE.format(mint=row.mint, ubuntu=row.ubuntu))
            self.assertIs(row, series.here(self.root))

    def test_mints_own_file_wins_over_the_names_caramos_wrote(self) -> None:
        """In the middle of an upgrade to 2.0: the packages are resolute's, CaramOS's record still says noble."""

        self.write("usr/lib/os-release.distrib", OS_RELEASE.format(mint="adrien", ubuntu="resolute"))
        self.write("usr/lib/os-release", 'UBUNTU_CODENAME=noble\n')
        self.write("etc/caramos-release", 'UBUNTU_CODENAME="noble"\n')
        self.assertIs(RESOLUTE, series.here(self.root))

    def test_caramos_own_record_when_nothing_else_says(self) -> None:
        self.write("etc/caramos-release", 'NAME="CaramOS"\nUBUNTU_CODENAME="resolute"\n')
        self.assertIs(RESOLUTE, series.here(self.root))

    def test_what_names_none_of_ours_is_passed_over(self) -> None:
        self.write("usr/lib/os-release", "UBUNTU_CODENAME=jammy\nnot a line\n")
        self.write("etc/caramos-release", "UBUNTU_CODENAME='resolute'\n")
        self.assertIs(RESOLUTE, series.here(self.root))

    def test_never_an_error(self) -> None:
        """The engine asks before it can update itself: whatever lies there, there is an answer."""

        self.assertIs(NOBLE, series.here(self.root))
        self.assertIs(NOBLE, series.here(self.root / "nowhere"))
        (self.root / "usr/lib/os-release").mkdir(parents=True)
        self.write("etc/caramos-release", "")
        (self.root / "etc/caramos-release").write_bytes(b"\xff\xfe\x00=UBUNTU")
        self.assertIs(NOBLE, series.here(self.root))

    def test_a_link_in_a_fake_root_is_not_followed(self) -> None:
        self.write("real", "UBUNTU_CODENAME=resolute\n")
        (self.root / "usr/lib").mkdir(parents=True)
        (self.root / "usr/lib/os-release").symlink_to(self.root / "real")
        self.assertIs(NOBLE, series.here(self.root))


class CommandTests(unittest.TestCase):
    def run_main(self, *argv: str) -> tuple[int, str, str]:
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
            code = series.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_a_name(self) -> None:
        self.assertEqual((0, "resolute\n", ""), self.run_main("ppa_suite", "resolute"))

    def test_a_number_of_mint_or_of_caramos(self) -> None:
        self.assertEqual((0, "27\n", ""), self.run_main("mint_version", "resolute"))
        self.assertEqual((0, "resolute\n", ""), self.run_main("of_mint", "27"))
        self.assertEqual((0, "resolute\n", ""), self.run_main("of_release", "2.0.0"))
        self.assertEqual((0, "noble\n", ""), self.run_main("of_release", "1.7.0.4"))
        code, out, err = self.run_main("of_release", "3.0.0")
        self.assertEqual((1, ""), (code, out))
        self.assertIn("3.0.0 belongs to no series", err)

    def test_the_file_runs_by_its_path(self) -> None:
        """As debian/rules runs it, without caramos_ota on the path."""

        result = subprocess.run([sys.executable, "-IB", series.__file__, "mint", "noble"], capture_output=True,
                                text=True, check=False)
        self.assertEqual((0, "zena\n"), (result.returncode, result.stdout), result.stderr)

    def test_what_is_not_there(self) -> None:
        code, out, err = self.run_main("ppa_suite", "UNRELEASED")
        self.assertEqual((1, ""), (code, out))
        self.assertIn("only for noble, resolute", err)
        self.assertEqual(2, self.run_main("nothing", "noble")[0])
        self.assertEqual(2, self.run_main("mint")[0])



class MovedByMintTests(unittest.TestCase):
    """A CaramOS 1.x that Linux Mint's own tool put on Mint 27 stays a CaramOS 1.x: what lies under it is new, the
    packages are not (S3-3 of the review of the 2.0 branches)."""

    def computer(self, record: str = "noble", **packages: str) -> Path:
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for path, text in ((series.RECORDS[0], "UBUNTU_CODENAME=resolute\n"), (series.RECORDS[2], f"UBUNTU_CODENAME={record}\n"),
                           ("var/lib/dpkg/status", "\n".join(
                               f"Package: {name.replace('_', '-')}\nStatus: {said.partition('|')[0]}\n"
                               f"Version: {said.partition('|')[2]}\n" for name, said in packages.items()))):
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(text, encoding="utf-8")
        return root

    def test_whose_caramos_it_is(self) -> None:
        old, new, gone = "install ok installed|1.7.0.3-0caramos1", "install ok unpacked|2.0.0-0caramos1", \
            "deinstall ok config-files|1.7.0.3-0caramos1"
        for name, wanted, packages in (
                ("moved by Mint's tool", "noble", {"caramos_ota": old, "caramos_branding": old}),
                ("moved, and it lost the packages of CaramOS but one", "noble", {"caramos_ota": old, "caramos_branding": gone}),
                ("before the handover: only caramos-ota", "noble", {"caramos_ota": old.replace("1.7.0.3", "1.6.0.1")}),
                ("CaramOS's own upgrade has brought the first of 2.0", "resolute", {"caramos_ota": new, "caramos_branding": old}),
                ("the upgrade is done, the record not written yet", "resolute", {"caramos_ota": new, "caramos_branding": new}),
                ("no package of ours", "resolute", {"firefox": old}), ("no list of packages", "resolute", {})):
            with self.subTest(name):
                root = self.computer(**packages)
                self.assertEqual("resolute", series.base(root).ubuntu)
                self.assertEqual(wanted, series.here(root).ubuntu)

    def test_the_packages_are_not_read_when_the_records_agree(self) -> None:
        """Each start of caramos-ota asks: a computer that is what it says must not read dpkg's list for it."""

        root = self.computer("resolute")
        (root / "var/lib/dpkg/status").unlink()
        (root / "var/lib/dpkg/status").mkdir()
        with mock.patch.object(series, "_ours", side_effect=AssertionError("read")):
            self.assertEqual("resolute", series.here(root).ubuntu)

    def test_what_hangs_on_it(self) -> None:
        old = "install ok installed|1.7.0.3-0caramos1"
        root = self.computer(caramos_ota=old, caramos_branding=old)
        self.enterContext(caramos_ota_of_1x())   # the one that runs there
        self.assertTrue(release.moved_by_mint(root))
        self.assertFalse(release.upgrade_unfinished(root))
        self.assertEqual("resolute", stats.about_the_upgrade(root, look=root / "none")["series"], "the site's contract")
        self.assertFalse(seed.runs_on_packages(root=root), "a handover that was never done is not done now")
        ours = [SimpleNamespace(codename="noble"), SimpleNamespace(codename="resolute")]
        self.assertEqual(ours[:1], registry.for_this_series(ours, root))
        self.assertEqual("generic-hwe-24.04", series.here(root).kernel)

if __name__ == "__main__":
    unittest.main()
