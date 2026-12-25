"""The defaults of a new account that both editions share (TC-DEF-01, TC-DEF-02; plan-phase-2c Task 8): the fragments of
gschema/, which tools/join_schemas.py joins into zz_caramos.gschema.override, and the profile that makes dconf read the
system's keyfiles.

The values are read with gsettings from the schemas of Linux Mint 22.3 (data/schemas-22.3.tar.xz, their packages in
data/schemas-22.3.tsv), caramos-ota's overrides and the joined file. data/effective-defaults/<fragment>.tsv says what
they have to be: `<X-Cinnamon or XFCE>TAB<schema>TAB<key>TAB<value as gsettings prints it>`, one table per fragment, a
row for each desktop where the key changes something. The rows of 20-common were read from CaramOS 1.5.4.12, not from
the fragment.

`dconf update` tells every program on the system's D-Bus that the defaults changed, also when it is given another folder,
and a running Cinnamon 6.6 crashes under that. So every command here gets addresses where no bus is.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from collections.abc import Iterable
from pathlib import Path

from harness import FakeRoot, debs, ota_deb, require_tools

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import series  # noqa: E402

PACKAGE_DIR = Path(__file__).resolve().parents[1]
DATA = PACKAGE_DIR / "tests/data"
FRAGMENTS = PACKAGE_DIR / "gschema"
# What only caramos-settings-cinnamon has: a computer without that package does not get it (test_cinnamon_beside_xfce).
CINNAMON_FRAGMENTS = PACKAGE_DIR / "gschema-cinnamon"
TABLES = DATA / "effective-defaults"
TOOL = PACKAGE_DIR / "tools/join_schemas.py"
OTA_OVERRIDES = PACKAGE_DIR.parent / "caramos-ota/usr/share/glib-2.0/schemas"
AREA = PACKAGE_DIR / "debian/caramos-settings-common.d"

PACKAGE = "caramos-settings-common"
SCHEMAS = "usr/share/glib-2.0/schemas"
OVERRIDE = "zz_caramos.gschema.override"
CINNAMON_OVERRIDE = "zz_caramos_cinnamon.gschema.override"
GREETER = "x.dm.slick-greeter"
DESKTOPS = {"cinnamon": "X-Cinnamon", "xfce": "XFCE"}
# The 1.5.4 ISO's /etc/dconf/profile/user.
PROFILE = "user-db:user\nsystem-db:local\n"
FLAG = "var/lib/caramos-ota/dconf-update-pending"

Key = tuple[str, str]  # schema, key


def join(folder: Path, out: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", str(TOOL), str(folder), str(out)], capture_output=True, text=True, check=False
    )


def rows(table: Path) -> list[tuple[str, str, str, str]]:
    """(desktop, schema, key, value) of each line."""
    found = [tuple(line.split("\t")) for line in table.read_text(encoding="utf-8").splitlines()]
    if any(len(row) != 4 or row[0] not in DESKTOPS.values() for row in found):
        raise ValueError(f"{table.name}: write <X-Cinnamon or XFCE>TAB<schema>TAB<key>TAB<value>")
    return found


def built_fragments() -> dict[str, Path]:
    """Name without .override -> fragment, of the series under test: gschema/ and series/<codename>/gschema/."""
    return {Path(name).stem: path for name, path in series.entries(PACKAGE_DIR, "gschema").items()}


def every_fragment() -> set[str]:
    """The names of the fragments of all series."""
    places = [FRAGMENTS, *(PACKAGE_DIR / series.FOLDER / name / "gschema" for name in series.known(PACKAGE_DIR))]
    return {path.stem for place in places if place.is_dir() for path in place.iterdir()}


def expected(desktop: str) -> dict[Key, str]:
    """What every table of the series under test together says for one desktop."""
    return {
        (schema, key): value
        for table in sorted(TABLES.glob("*.tsv"))
        if table.stem in built_fragments() or (CINNAMON_FRAGMENTS / f"{table.stem}.override").exists()
        for row_desktop, schema, key, value in rows(table)
        if row_desktop == desktop
    }


def fragment_keys(fragment: Path) -> set[tuple[str, str, str]]:
    """(schema, desktop or "", key) of each value in a fragment."""
    found, schema, desktop = set(), "", ""
    for line in fragment.read_text(encoding="utf-8").splitlines():
        if line.startswith("["):
            schema, _, desktop = line.strip("[]").partition(":")
        elif line and not line.startswith("#"):
            found.add((schema, desktop, line.partition("=")[0]))
    return found


class DefaultsCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        require_tools("glib-compile-schemas", "gsettings", "dconf")
        tmp = tempfile.TemporaryDirectory(prefix="caramos-defaults-")
        cls.addClassCleanup(tmp.cleanup)
        cls.shared = Path(tmp.name)
        with tarfile.open(DATA / "schemas-22.3.tar.xz") as archive:
            archive.extractall(cls.shared / "mint", filter="data")

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-defaults-test-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.home = self.tmp / "home"
        self.home.mkdir()

    def env(self, **more: str) -> dict[str, str]:
        nowhere = f"unix:path={self.tmp}/no-bus"
        return {
            "PATH": "/usr/bin:/bin",
            "LC_ALL": "C.UTF-8",
            "HOME": str(self.home),
            "XDG_CONFIG_HOME": str(self.home / ".config"),
            "XDG_RUNTIME_DIR": str(self.home),
            "XDG_DATA_DIRS": str(self.tmp / "no-data"),
            "DBUS_SYSTEM_BUS_ADDRESS": nowhere,
            "DBUS_SESSION_BUS_ADDRESS": nowhere,
            **more,
        }

    def run_tool(self, *command: str, **more: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(command, env=self.env(**more), capture_output=True, text=True, check=False)

    def joined(self) -> Path:
        out = self.tmp / OVERRIDE
        result = join(FRAGMENTS, out)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        return out

    def joined_of_cinnamon(self) -> Path:
        out = self.tmp / CINNAMON_OVERRIDE
        result = join(CINNAMON_FRAGMENTS, out)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        return out

    def schemas(self, edition: str, *more: Path, leave_out: Iterable[str] = ()) -> Path:
        """A folder with what /usr/share/glib-2.0/schemas of that edition holds, and the files of `more`."""
        folder = Path(tempfile.mkdtemp(prefix=f"{edition}-", dir=self.tmp))
        for source in (self.shared / "mint/both", self.shared / "mint" / edition, OTA_OVERRIDES):
            shutil.copytree(source, folder, dirs_exist_ok=True)
        for file in more:
            shutil.copy(file, folder)
        if more and edition == "cinnamon":
            shutil.copy(self.joined_of_cinnamon(), folder)
        for name in leave_out:
            (folder / name).unlink()
        return folder

    def compile(self, folder: Path) -> str:
        """As glib's trigger does it, so without --strict; what it complained about."""
        result = self.run_tool("glib-compile-schemas", str(folder))
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stderr

    def values(self, folder: Path, desktop: str | None) -> dict[Key, str]:
        """Every value a new account gets; with None as on the login screen, whose session names no desktop."""
        session = {} if desktop is None else {"XDG_CURRENT_DESKTOP": desktop}
        result = self.run_tool(
            "gsettings", "list-recursively", GSETTINGS_BACKEND="memory", GSETTINGS_SCHEMA_DIR=str(folder), **session
        )
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        lines = (line.split(" ", 2) for line in result.stdout.splitlines())
        return {(schema, key): value for schema, key, value in lines}

    def with_dconf(self, folder: Path, profile: Path, schema: str, key: str) -> subprocess.CompletedProcess[str]:
        """`gsettings get` as in a session: the account's own value, then the system's keyfiles, then the default."""
        return self.run_tool(
            "gsettings", "get", schema, key,
            GSETTINGS_BACKEND="dconf", DCONF_PROFILE=str(profile), GSETTINGS_SCHEMA_DIR=str(folder),
            XDG_CURRENT_DESKTOP="X-Cinnamon",
        )


class ValuesTests(DefaultsCase):
    def test_values_in_force(self) -> None:
        # TC-DEF-01.
        joined = self.joined()
        for edition, desktop in DESKTOPS.items():
            folder = self.schemas(edition, joined)
            # A value that glib cannot use is a line here, and nothing but that key is left out.
            self.assertEqual(self.compile(folder), "")
            values = self.values(folder, desktop)
            wanted = expected(desktop)
            self.assertTrue(wanted)
            for key, value in wanted.items():
                with self.subTest(edition=edition, key=key):
                    self.assertEqual(values.get(key), value)
            # The login screen reads its rows without $XDG_CURRENT_DESKTOP: a [x.dm.slick-greeter:XFCE] never reaches it.
            values = self.values(folder, None)
            greeter = {key: value for key, value in wanted.items() if key[0] == GREETER}
            self.assertTrue(greeter)
            for key, value in greeter.items():
                with self.subTest(edition=edition, key=key, desktop=None):
                    self.assertEqual(values.get(key), value)

    def test_cinnamon_beside_xfce(self) -> None:
        # Cinnamon installed on CaramOS Xfce: no caramos-settings-cinnamon, so the bar is Linux Mint's, and every applet
        # in it is one that Cinnamon brings.
        folder = self.schemas("cinnamon")
        self.compile(folder)
        before = self.values(folder, "X-Cinnamon")
        shutil.copy(self.joined(), folder)
        self.compile(folder)
        after = self.values(folder, "X-Cinnamon")
        applets = after["org.cinnamon", "enabled-applets"]
        self.assertEqual(applets, before["org.cinnamon", "enabled-applets"])
        self.assertIn(":menu@cinnamon.org", applets)
        self.assertNotRegex(applets, "@json|@caramos")

    def test_nothing_else_changes(self) -> None:
        # TC-DEF-02.
        joined = self.joined()
        for edition, desktop in DESKTOPS.items():
            with self.subTest(edition=edition):
                found = []
                for more in ((), (joined,)):
                    folder = self.schemas(edition, *more)
                    self.compile(folder)
                    found.append(self.values(folder, desktop))
                before, after = found
                self.assertEqual(before.keys(), after.keys())
                changed = {key for key in after if after[key] != before[key]}
                self.assertEqual(changed - expected(desktop).keys(), set())
                self.assertTrue(changed)

    def test_every_key_has_a_row_and_a_schema(self) -> None:
        # glib says nothing about a schema that is not there, so a wrong name would never be noticed.
        known: set[Key] = set()
        for edition, desktop in DESKTOPS.items():
            folder = self.schemas(edition)
            self.compile(folder)
            known |= self.values(folder, desktop).keys()
        bar = {path.stem: path for path in CINNAMON_FRAGMENTS.iterdir()}  # Cinnamon's bar, for both series
        fragments = {**built_fragments(), **bar}
        self.assertEqual(sorted(every_fragment() | bar.keys()), sorted(path.stem for path in TABLES.iterdir()))
        for name, fragment in sorted(fragments.items()):
            in_table = {(schema, key) for _, schema, key, _ in rows(TABLES / f"{name}.tsv")}
            keys = fragment_keys(fragment)
            self.assertTrue(keys)
            with self.subTest(fragment=name):
                self.assertEqual(sorted({(schema, key) for schema, _, key in keys} ^ in_table), [])
                self.assertEqual(sorted(in_table - known), [])
            for schema, desktop, key in sorted(keys):
                if desktop:
                    with self.subTest(fragment=name, schema=schema, key=key):
                        self.assertIn((desktop, schema, key), [row[:3] for row in rows(TABLES / f"{name}.tsv")])

    def test_missing_schema_or_key_costs_nothing_else(self) -> None:
        # An app that somebody removed, or a Mint update that drops a key: the other values stay.
        joined = self.joined()
        gone = {
            "cinnamon": ("org.nemo.gschema.xml", "org.mate.interface.gschema.xml", "org.cinnamon.gschema.xml"),
            "xfce": ("org.nemo.gschema.xml", "org.blueman.gschema.xml", "apps.light-locker.gschema.xml"),
        }
        for edition, desktop in DESKTOPS.items():
            for name in gone[edition]:
                with self.subTest(edition=edition, without=name):
                    folder = self.schemas(edition, joined, leave_out=[name])
                    self.compile(folder)
                    self.assert_others_hold(folder, desktop)
            with self.subTest(edition=edition, without="the key side-pane-view"):
                folder = self.schemas(edition, joined)
                nemo = folder / "org.nemo.gschema.xml"
                text = nemo.read_text(encoding="utf-8")
                nemo.write_text(text.replace('name="side-pane-view"', 'name="other-name"'), encoding="utf-8")
                self.assertIn("side-pane-view", self.compile(folder))
                self.assert_others_hold(folder, desktop)

    def assert_others_hold(self, folder: Path, desktop: str) -> None:
        values = self.values(folder, desktop)
        wanted = expected(desktop)
        there = wanted.keys() & values.keys()
        self.assertTrue(0 < len(there) < len(wanted), "nothing was left out, or everything")
        self.assertEqual({key: values[key] for key in there}, {key: wanted[key] for key in there})

    def test_own_value_stays(self) -> None:
        # A person who set a key keeps it; the others are the package's without anything written into the account.
        folder = self.schemas("cinnamon", self.joined())
        self.compile(folder)
        keyfiles = self.tmp / "own"
        keyfiles.mkdir()
        (keyfiles / "own").write_text("[org/cinnamon/desktop/interface]\nicon-theme='Mint-Y'\n", encoding="utf-8")
        database = self.home / ".config/dconf/user"
        database.parent.mkdir(parents=True)
        self.assertEqual(self.run_tool("dconf", "compile", str(database), str(keyfiles)).returncode, 0)
        profile = self.tmp / "profile"
        profile.write_text("user-db:user\n", encoding="utf-8")
        for key, value in (("icon-theme", "'Mint-Y'"), ("gtk-theme", "'Cinnamon-Delight'")):
            result = self.with_dconf(folder, profile, "org.cinnamon.desktop.interface", key)
            self.assertEqual((result.stdout.strip(), result.stderr), (value, ""))

    def test_file_name_sorts_last(self) -> None:
        # glib reads the overrides in the byte order of their names, and the last value wins.
        names = set()
        for folder in (*(self.shared / "mint").iterdir(), OTA_OVERRIDES):
            names |= {path.name for path in folder.glob("*.gschema.override")}
        self.assertLessEqual({"mint-artwork.gschema.override", "zz_caramos-ota.gschema.override"}, names)
        for name in (OVERRIDE, CINNAMON_OVERRIDE):
            self.assertEqual(max(names | {name}, key=str.encode), name)


class SchemasCopyrightTests(unittest.TestCase):
    def test_every_package_has_its_holders(self) -> None:
        # debian/copyright.d/30-defaults names the holders of the archive by package, one entry for each of its table.
        lines = (DATA / "schemas-22.3.tsv").read_text(encoding="utf-8").splitlines()
        packages = [line.split("\t")[0] for line in lines if not line.startswith("#")]
        text = (PACKAGE_DIR / "debian/copyright.d/30-defaults").read_text(encoding="utf-8")
        stanza = text.partition("\n\n")[0]
        self.assertTrue(stanza.startswith("Files: tests/data/schemas-22.3.tar.xz\n"))
        holders = stanza.partition("\nCopyright:")[2].partition("\nLicense:")[0]
        entries = re.findall(r"^ +((?:[a-z0-9.-]+, )*[a-z0-9.-]+): ", holders, re.MULTILINE)
        self.assertEqual(sorted(name for entry in entries for name in entry.split(", ")), sorted(packages))


class JoinTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-join-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def join(self, files: dict[str, str | bytes]) -> tuple[int, str, str | None]:
        """Exit status, stderr with the folder as `F`, and what was written."""
        folder = Path(tempfile.mkdtemp(dir=self.tmp)) / "gschema"
        folder.mkdir()
        for name, text in files.items():
            (folder / name).write_bytes(text if isinstance(text, bytes) else text.encode())
        out = folder.with_name("out") / "deep/joined"
        result = join(folder, out)
        self.assertEqual(result.stdout, "")
        written = out.read_text(encoding="utf-8") if out.exists() else None
        return result.returncode, result.stderr.replace(str(folder), "F"), written

    def test_join_in_name_order(self) -> None:
        # The same schema in two fragments, and the same key for one desktop only: different defaults for glib.
        files = {
            "60-b.override": "[s]\nb=2\n[s:XFCE]\na=3",
            "20-a.override": "# why\n[s]\na=1\n\n",
        }
        self.assertEqual(
            self.join(files),
            (0, "", "# gschema/20-a.override\n# why\n[s]\na=1\n\n# gschema/60-b.override\n[s]\nb=2\n[s:XFCE]\na=3\n"),
        )

    def test_join_refuses(self) -> None:
        cases = {
            "a key before any group": (
                {"20-a.override": "# c\na=1\n[s]\n"},
                "F/20-a.override:2: a belongs to no schema: write [schema] above it\n",
            ),
            "a second fragment does not go on in the first one's group": (
                {"20-a.override": "[s]\na=1\n", "50-b.override": "b=1\n"},
                "F/50-b.override:1: b belongs to no schema: write [schema] above it\n",
            ),
            "two fragments": (
                {"20-a.override": "[s]\na=1\n", "50-b.override": "[t]\na=1\n[s]\n\na=1\n"},
                "F/50-b.override:5: a of [s] is set in F/20-a.override:2 already\n",
            ),
            "one fragment": (
                {"20-a.override": "[s:XFCE]\na=1\n[s]\na=1\n[s:XFCE]\na = 2\n"},
                "F/20-a.override:6: a of [s:XFCE] is set in F/20-a.override:2 already\n",
            ),
            "every mistake": (
                {"20-a.override": "[s]\nrubbish\na=\n  b=1\n[s\n[s:]\n"},
                "".join(
                    f"F/20-a.override:{number}: {line!r} is neither [schema], [schema:DESKTOP], key=value, a comment"
                    " (#) nor empty\n"
                    for number, line in ((2, "rubbish"), (3, "a="), (4, "  b=1"), (5, "[s"), (6, "[s:]"))
                ),
            ),
            # Blank for Python and not for glib, which would leave out the whole file.
            "a no-break space alone on a line": (
                {"20-a.override": "[s]\na=1\n\u00a0\nb=1\n"},
                "F/20-a.override:3: '\\xa0' is neither [schema], [schema:DESKTOP], key=value, a comment (#) nor empty\n",
            ),
            "a vertical tab alone on a line": (
                {"20-a.override": "[s]\na=1\n\v\nb=1\n"},
                "F/20-a.override:3: '\\x0b' is neither [schema], [schema:DESKTOP], key=value, a comment (#) nor empty\n",
            ),
            "a no-break space around =": (
                {"20-a.override": "[s]\na\u00a0=1\nb=\u00a01\n"},
                "F/20-a.override:2: 'a\\xa0=1' is neither [schema], [schema:DESKTOP], key=value, a comment (#) nor empty\n"
                "F/20-a.override:3: 'b=\\xa01' is neither [schema], [schema:DESKTOP], key=value, a comment (#) nor empty\n",
            ),
            "not UTF-8": (
                {"20-a.override": b"[s]\n# \xff\na=1\n"},
                "F/20-a.override:2: not UTF-8, and glib leaves out the whole file\n",
            ),
            "a name that nobody would read": (
                {"20-a.override": "[s]\na=1\n", "50-b.overide": "[s]\nb=1\n"},
                "F/50-b.overide:1: name the fragment <NN>-<name>.override\n",
            ),
            "no fragment": ({}, "F:1: no fragment <NN>-<name>.override\n"),
        }
        for name, (files, message) in cases.items():
            with self.subTest(name):
                self.assertEqual(self.join(files), (2, message, None))


class FragmentTests(unittest.TestCase):
    """debian/caramos-settings-common.d/30-defaults.* by themselves."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-defaults-script-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def run_script(self, kind: str, *args: str) -> None:
        script = AREA / f"30-defaults.{kind}"
        result = subprocess.run(
            ["sh", "-eu", str(script), *args],
            env={"PATH": "/usr/bin:/bin", "DPKG_ROOT": str(self.root)}, capture_output=True, text=True, check=False,
        )
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def reset(self, *files: str) -> None:
        for path in self.root.iterdir():
            shutil.rmtree(path)
        for name in files:
            path = self.root / name
            if name.endswith("/"):
                path.mkdir(parents=True, exist_ok=True)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("x\n", encoding="utf-8")

    def test_flag_only_when_needed(self) -> None:
        state, database = "var/lib/caramos-ota/", "etc/dconf/db/local"
        for event, there, written in (
            (("configure", ""), [state], True),
            (("configure", "1"), [state], True),
            (("configure", ""), [state, database], False),
            # caramos-ota's folder is gone after its purge: nobody would read the flag, and nothing makes it again.
            (("configure", ""), [], False),
            (("triggered", "/usr/x"), [state], False),
            (("abort-remove",), [state], False),
        ):
            with self.subTest(event=event, there=there):
                self.reset(*there)
                self.run_script("postinst", *event)
                self.assertEqual((self.root / FLAG).exists(), written)
                self.assertEqual((self.root / state).exists(), state in there)
                if written:
                    self.assertEqual((self.root / FLAG).read_text(encoding="utf-8"), "dconf update\n")

    def test_database_deleted_with_the_last_keyfile(self) -> None:
        database, folder = "etc/dconf/db/local", "etc/dconf/db/local.d/"
        for event, more, stays in (
            ("purge", [], False),
            ("purge", [folder], False),
            ("purge", [f"{folder}10-lab"], True),
            ("purge", [f"{folder}locks/lab"], True),
            ("remove", [folder], True),
            ("upgrade", [folder], True),
        ):
            with self.subTest(event=event, more=more):
                self.reset(database, *more)
                self.run_script("postrm", event)
                self.assertEqual((self.root / database).exists(), stays)
        self.reset()
        self.run_script("postrm", "purge")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_flag_deleted_with_nothing_to_compile(self) -> None:
        # Without /etc/dconf/db `dconf update` fails, and caramos-ota's service would keep the flag and fail at every
        # start. dpkg takes the empty folder away after the script.
        database, folder = "etc/dconf/db/local", "etc/dconf/db/local.d/"
        for event, there, stays in (
            ("purge", [], False),
            ("purge", [folder], False),
            ("purge", [database, folder], False),
            ("purge", [database, f"{folder}10-lab"], True),
            ("purge", ["etc/dconf/db/other.d/10-x"], True),
            ("remove", [], True),
            ("upgrade", [], True),
        ):
            with self.subTest(event=event, there=there):
                self.reset(FLAG, *there)
                self.run_script("postrm", event)
                self.assertEqual((self.root / FLAG).exists(), stays)


class PackageTests(DefaultsCase):
    """The built packages (`make test`)."""

    def setUp(self) -> None:
        super().setUp()
        self.debs = {deb.name.split("_", 1)[0]: deb for deb in debs()}

    def fake_root(self) -> FakeRoot:
        """Mint Xfce, where no package ships a keyfile."""
        base = self.tmp / "root"
        base.mkdir()
        root = FakeRoot(base)
        self.addCleanup(root.close)
        root.mint("Xfce")
        root.extract(ota_deb())
        return root

    def test_who_ships_the_joined_files(self) -> None:
        for package, deb in sorted(self.debs.items()):
            tree = self.tmp / package
            subprocess.run(["dpkg-deb", "-x", str(deb), str(tree)], check=True)
            found = sorted(path.name for path in tree.rglob("*.gschema.override"))
            with self.subTest(package=package):
                wanted = {PACKAGE: [OVERRIDE], "caramos-settings-cinnamon": [CINNAMON_OVERRIDE]}
                self.assertEqual(found, wanted.get(package, []))
        shipped = self.tmp / PACKAGE / SCHEMAS / OVERRIDE
        self.assertEqual(shipped.read_text(encoding="utf-8"), self.joined().read_text(encoding="utf-8"))
        self.assertEqual(shipped.stat().st_mode & 0o7777, 0o644)
        cinnamon = self.tmp / "caramos-settings-cinnamon" / SCHEMAS / CINNAMON_OVERRIDE
        self.assertEqual(cinnamon.read_text(encoding="utf-8"), self.joined_of_cinnamon().read_text(encoding="utf-8"))

    def test_profile_adopted(self) -> None:
        lab = PROFILE + "system-db:lab\n"
        for before in (None, PROFILE, lab):
            with self.subTest(before=before):
                shutil.rmtree(self.tmp / "root", ignore_errors=True)
                root = self.fake_root()
                if before is not None:
                    root.write("/etc/dconf/profile/user", before)
                output = root.dpkg(*FakeRoot.UNATTENDED, "--install", str(self.debs[PACKAGE]))
                self.assertEqual(output.returncode, 0, output.stdout + output.stderr)
                self.assertEqual(root.read("/etc/dconf/profile/user"), before or PROFILE)
                beside = sorted(path.name for path in (root.base / "etc/dconf/profile").iterdir())
                # An administrator's own profile stays, and dpkg's copy of ours lies next to it.
                self.assertEqual(beside, ["user", "user.dpkg-dist"] if before == lab else ["user"])
                self.assertEqual("adopt: kept user file /etc/dconf/profile/user" in output.stdout + output.stderr,
                                 before == lab)
        # The profile makes dconf read a keyfile of local.d, before the default of the schema.
        folder = self.schemas("cinnamon", self.joined())
        self.compile(folder)
        root.write("/etc/dconf/db/local.d/10-lab", "[org/cinnamon/desktop/interface]\ngtk-theme='Mint-Y'\n")
        self.update(root)
        result = self.with_dconf(folder, self.profile(root, PROFILE), "org.cinnamon.desktop.interface", "gtk-theme")
        self.assertEqual((result.stdout.strip(), result.stderr), ("'Mint-Y'", ""))

    def profile(self, root: FakeRoot, text: str) -> Path:
        """The shipped profile, for the database of the fake root."""
        database = root.base / "etc/dconf/db/local"
        changed, count = re.subn(r"^system-db:local$", f"file-db:{database}", text, flags=re.MULTILINE)
        self.assertEqual(count, 1)
        profile = self.tmp / "profile"
        profile.write_text(changed, encoding="utf-8")
        return profile

    def update(self, root: FakeRoot) -> None:
        """What caramos-ota's service does at the next start."""
        result = self.run_tool("dconf", "update", str(root.base / "etc/dconf/db"))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_no_warning_without_a_keyfile(self) -> None:
        root = self.fake_root()
        root.install(self.debs[PACKAGE])
        folder = root.base / "etc/dconf/db/local.d"
        database = root.base / "etc/dconf/db/local"
        self.assertEqual(list(folder.iterdir()), [])
        self.assertEqual((root.base / FLAG).read_text(encoding="utf-8"), "dconf update\n")
        self.assertFalse(database.exists())

        schemas = self.schemas("xfce", self.joined())
        self.compile(schemas)
        profile = self.profile(root, root.read("/etc/dconf/profile/user"))

        def read() -> tuple[str, str]:
            result = self.with_dconf(schemas, profile, "org.gnome.desktop.interface", "gtk-theme")
            return result.stdout.strip(), result.stderr

        self.update(root)
        self.assertTrue(database.exists())
        self.assertEqual(read(), ("'Cinnamon-Delight'", ""))

        # The counter-test: without the folder there is no database, and every program says so.
        database.unlink()
        folder.rmdir()
        self.update(root)
        self.assertFalse(database.exists())
        value, warning = read()
        self.assertEqual(value, "'Cinnamon-Delight'")
        self.assertIn("dconf-WARNING", warning)

    def test_no_script_updates_dconf(self) -> None:
        control = self.tmp / "control"
        subprocess.run(["dpkg-deb", "-e", str(self.debs[PACKAGE]), str(control)], check=True)
        texts = [(control / name).read_text(encoding="utf-8") for name in ("preinst", "postinst", "prerm", "postrm")]
        scripts = "\n".join(line for text in texts for line in text.splitlines() if not line.lstrip().startswith("#"))
        self.assertTrue(Path(FLAG).name in scripts)
        commands = scripts.replace("echo 'dconf update'", "")
        self.assertEqual(re.findall(r"\bdconf\s+(?:update|compile)|gsettings\s+set", commands), [])

    def test_purge_deletes_the_database(self) -> None:
        # With and without a restart between the installation and the purge.
        for restarted in (True, False):
            with self.subTest(restarted=restarted):
                shutil.rmtree(self.tmp / "root", ignore_errors=True)
                root = self.fake_root()
                root.install(self.debs[PACKAGE])
                self.assertTrue((root.base / FLAG).exists())
                if restarted:
                    self.update(root)
                root.purge(PACKAGE)
                self.assertFalse(os.path.lexists(root.base / "etc/dconf"))
                self.assertFalse((root.base / FLAG).exists())
                self.assertTrue((root.base / FLAG).parent.is_dir())


if __name__ == "__main__":
    unittest.main()
