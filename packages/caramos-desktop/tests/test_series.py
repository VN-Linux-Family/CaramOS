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
LAYERED = ("debian/", "gschema/", "payload/", "patches/", "po/", "vendor/spices/patches/", "data/own-files.tsv")
ROWS_ADDED = "data/own-files.tsv"  # its rows are added to the others, it takes nobody's place


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def number(folder: str) -> tuple[int, ...]:
    return tuple(int(part) for part in folder.split("."))


def stand_ins(package_dir: Path) -> dict[str, str]:
    """Every patch in a folder of a newer version -> the one of the next older version, which does the same there."""
    found = {}
    for file in package_dir.glob("patches/*/*/*.patch"):
        if ".1x-" in file.name:
            continue
        older = [path for path in file.parents[1].glob(f"*/{file.name}") if number(path.parent.name) < number(file.parent.name)]
        if older:
            found[file.relative_to(package_dir).as_posix()] = max(
                older, key=lambda path: number(path.parent.name)).relative_to(package_dir).as_posix()
    return found


def forgotten(package_dir: Path) -> list[str]:
    """A line for every file that stands for another one and has no row in a replaces.tsv, or whose other one has changed
    since they were compared, and for every row about nothing. The three kinds: series/README.md."""
    lines, rows, wanted = [], {}, dict(stand_ins(package_dir))
    named = set()  # what a row names itself, because its path does not say it
    for name in series.known(package_dir):
        own = package_dir / "series" / name
        for path in own.rglob("*"):
            relative = path.relative_to(own).as_posix()
            if path.is_dir() or relative == ROWS_ADDED:
                continue
            if os.path.lexists(package_dir / relative):
                wanted[f"series/{name}/{relative}"] = relative
            elif relative.startswith("patches/"):
                named.add(f"series/{name}/{relative}")
        table = own / "replaces.tsv"
        for line in table.read_text(encoding="utf-8").splitlines() if table.is_file() else []:
            if line.startswith("#"):
                continue
            file, *other, checksum = line.split("\t")
            inside = os.path.lexists(own / file)
            rows[f"series/{name}/{file}" if inside else file] = (other[0] if other else file, checksum)
    for file in sorted({*wanted, *named} - set(rows)):
        lines.append(f"{file}: no row in a replaces.tsv says which file it was compared with")
    for file, (other, checksum) in sorted(rows.items()):
        if file not in wanted and file not in named:
            lines.append(f"{file}: a row about a file that stands for no other one")
        elif other != wanted.get(file, other):
            lines.append(f"{file}: stands for {wanted[file]}, not for {other}")
        elif not (package_dir / other).is_file():
            lines.append(f"{file}: there is no {other}")
        elif sha256(package_dir / other) != checksum:
            lines.append(f"{other} has changed since {file} was compared with it: does the change belong there too? "
                         "Then write the new checksum")
    return lines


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

    def test_every_file_was_compared_with_the_one_it_stands_for(self) -> None:
        self.assertEqual(forgotten(PACKAGE_DIR), [])

    def test_a_preference_of_apt_is_said_to_lintian(self) -> None:
        """lintian calls the file an error, and the check of a pull request (pr-checks.yml, launchpad) then stops. It
        builds the series of the changelog only, so a file of the other one would be found on the day of its release."""
        shipped = [path for path in (*PACKAGE_DIR.glob("payload/*/etc/apt/preferences.d/*"),
                                     *PACKAGE_DIR.glob("series/*/payload/*/etc/apt/preferences.d/*"))]
        self.assertTrue(shipped)
        for path in shipped:
            package, target = path.parents[3].name, path.relative_to(path.parents[3]).as_posix()
            own = path.parents[5]   # the source, or series/<name>
            lines = {line for folder in {own, PACKAGE_DIR} for file in
                     folder.glob(f"debian/{package}.d/*.lintian-overrides") for line in file.read_text().splitlines()}
            with self.subTest(file=path.relative_to(PACKAGE_DIR).as_posix()):
                self.assertIn(f"package-installs-apt-preferences [{target}]", lines)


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

    def changelog(self, *distributions: str) -> None:
        """The newest entry first."""
        path = self.folder / "debian/changelog"
        path.parent.mkdir(exist_ok=True)
        path.write_text("\n".join(
            f"p (1.{number}-0caramos1) {name}; urgency=medium\n\n  * x\n\n -- A <a@example.org>  Thu, 01 Jan 2026 00:00:00 +0000\n"
            for number, name in reversed(list(enumerate(reversed(distributions))))), encoding="utf-8")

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

    def test_an_unreleased_entry_is_for_the_series_of_the_one_before(self) -> None:
        """`dch -i` writes such an entry, and the tools of a release leave it out: `make build` works all the same."""
        for before, expected in (("new", True), ("noble", False)):
            self.changelog("UNRELEASED", before)
            with self.subTest(before=before):
                self.assertEqual("etc/only-new" in self.texts(), expected)
        self.changelog("UNRELEASED", "plucky", "new")  # not further back than the newest one that says something
        with self.assertRaisesRegex(series.SeriesError, "plucky is no series"):
            series.tree(self.folder, "payload/p")

    def test_a_change_of_the_file_that_another_one_stands_for(self) -> None:
        patch, newer = "patches/a/6.6/x.js.patch", "patches/a/6.10/x.js.patch"
        renamed = "patches/a-new/6.8/y.js.patch"
        for file in (patch, "patches/a/6.6/x.js.1x-1.patch", newer, f"series/new/{renamed}"):
            path = self.folder / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(file, encoding="utf-8")
        table = self.folder / "series/new/replaces.tsv"
        self.assertEqual([line.split(": no row")[0] for line in forgotten(self.folder)],
                         [newer, f"series/new/{renamed}", "series/new/payload/p/etc/a"])
        sums = {file: sha256(self.folder / file) for file in (patch, "payload/p/etc/a")}
        good = (f"# comment\npayload/p/etc/a\t{sums['payload/p/etc/a']}\n{newer}\t{patch}\t{sums[patch]}\n"
                f"{renamed}\t{patch}\t{sums[patch]}\n")
        table.write_text(good, encoding="utf-8")
        self.assertEqual(forgotten(self.folder), [])
        table.write_text(good + f"payload/p/etc/only-new\tpayload/p/etc/b\t{sums[patch]}\n", encoding="utf-8")
        self.assertEqual(len(forgotten(self.folder)), 1)
        table.write_text(good.replace(f"{newer}\t{patch}", f"{newer}\tpayload/p/etc/a"), encoding="utf-8")
        self.assertEqual(forgotten(self.folder), [f"{newer}: stands for {patch}, not for payload/p/etc/a"])
        table.write_text(good, encoding="utf-8")
        (self.folder / patch).write_text("a fix for 1.x", encoding="utf-8")
        found = forgotten(self.folder)
        self.assertEqual(len(found), 2, found)
        for line, file in zip(found, (newer, f"series/new/{renamed}")):
            self.assertIn(f"{patch} has changed since {file} was compared with it", line)

    def test_the_build_does_not_listen_to_the_variable_of_the_tests(self) -> None:
        """Whoever has it in his shell would build a package of the one series that says it is for the other."""
        makefile = self.folder / "Makefile"
        rules = PACKAGE_DIR / "debian/rules"
        # Without the second line make would run `dh` to make the two files themselves: the target of the rules is `%`.
        makefile.write_text(f"include {rules}\n{rules} {makefile}: ;\nseen:\n\t@echo \"[$$CARAMOS_SERIES]\"\n",
                            encoding="utf-8")
        done = subprocess.run(["make", "--no-print-directory", "-f", str(makefile), "seen"], capture_output=True, text=True,
                              check=False, env=dict(os.environ, CARAMOS_SERIES="resolute"))
        self.assertEqual((done.returncode, done.stdout), (0, "[]\n"), done.stderr)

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
