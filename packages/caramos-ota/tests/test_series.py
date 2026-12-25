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

from caramos_ota import series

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


if __name__ == "__main__":
    unittest.main()
