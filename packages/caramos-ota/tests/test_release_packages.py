"""The list of PPA package versions of a release: its loader, and the tool that writes it (design 4.1.3)."""

from __future__ import annotations

import contextlib
import dataclasses
import gzip
import importlib.util
import io
import json
import re
import shutil
import subprocess
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from caramos_ota import release_packages
from caramos_ota.release_packages import ReleasePackagesError, listed, load

ROOT = Path(__file__).parents[1]
TOOL = ROOT / "tools/ppa-packages.py"
SHIPPED = ROOT / "usr/lib/python3/dist-packages/caramos_ota/ppa_packages.json"

DESKTOP = [
    "caramos-branding",
    "caramos-desktop-cinnamon",
    "caramos-desktop-xfce",
    "caramos-settings-cinnamon",
    "caramos-settings-common",
    "caramos-settings-xfce",
]


def good(**changes: object) -> dict:
    data: dict = {
        "schema": 1,
        "release": "1.7.0",
        "with_this_release": list(DESKTOP),
        "packages": {"fcitx5": "5.1.7-1ubuntu1+caramos2", "caramos-business": "0.4.1-0caramos1"},
        "may_remove": {},
    }
    data.update(changes)
    return data


def stanza(name: str, version: str, arch: str = "amd64", source: str | None = None) -> str:
    source_line = f"Source: {source}\n" if source else ""
    return f"Package: {name}\n{source_line}Version: {version}\nArchitecture: {arch}\nDescription: x\n y\n"


def index(*entries: tuple[str, ...]) -> bytes:
    """Stanzas of (name, version) or (name, version, source)."""
    return "\n".join(stanza(entry[0], entry[1], source=entry[2] if len(entry) > 2 else None)
                     for entry in entries).encode()


def changelog(source: str, version: str, distribution: str = "noble") -> str:
    return (f"{source} ({version}) {distribution}; urgency=medium\n\n  * Entry.\n\n"
            " -- Vietnam Linux Family <developer@vietnamlinuxfamily.net>  Sun, 20 Dec 2026 10:00:00 +0700\n")


def control(source: str, *binaries: str) -> str:
    return f"Source: {source}\nSection: misc\n\n" + "\n".join(
        f"Package: {binary}\nArchitecture: all\nDescription: x\n y\n" for binary in binaries)


def makefile(source: str, version: str) -> str:
    """A package folder without debian/ (Ubuntu's source plus patches), as packages/fcitx5/Makefile."""
    return (f"SHELL := /usr/bin/env bash\nPACKAGE := {source}\nVERSION := {version}\n\n"
            ".PHONY: help print-version\n\nhelp:\n\t@echo help\n\n"
            "print-version:\n\t@printf '%s %s\\n' '$(PACKAGE)' '$(VERSION)'\n")


class Tree:
    """A made-up repository: package folders under top/packages."""

    def __init__(self, test: unittest.TestCase) -> None:
        self.top = Path(tempfile.mkdtemp(prefix="ppa-packages-tree-"))
        test.addCleanup(shutil.rmtree, self.top, ignore_errors=True)
        (self.top / "packages").mkdir()

    def write(self, relative: str, text: str) -> None:
        path = self.top / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def package(self, folder: str, source: str, version: str, *binaries: str, distribution: str = "noble") -> None:
        self.write(f"packages/{folder}/debian/changelog", changelog(source, version, distribution))
        self.write(f"packages/{folder}/debian/control", control(source, *(binaries or (source,))))

    def made(self, folder: str, source: str, version: str) -> None:
        self.write(f"packages/{folder}/Makefile", makefile(source, version))


def load_tool():
    spec = importlib.util.spec_from_file_location("ppa_packages_tool", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LoaderTests(unittest.TestCase):
    def write(self, data: object) -> Path:
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(directory, ignore_errors=True))
        path = directory / "list.json"
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return path

    def test_the_shipped_list_loads(self) -> None:
        packages = load()
        names = ["fcitx5", "xfdesktop4", "caramos-gtk-trim"]
        # A test build for another series than its list's starts with an empty list and takes the repository's
        # single packages, fcitx5 too (ppa-packages.py, list_of_a_test_build); one whose changelog says UNRELEASED
        # does not go on it (stamp_test_build.py). Every other list has caramos-business since 1.7.0.
        with (ROOT / "debian/changelog").open(encoding="utf-8") as changelog:
            if not re.match(r"caramos-ota \(.+~test.+\) (?!noble;)", changelog.readline()):
                names.append("caramos-business")
        for name in names:
            self.assertIn(name, packages.versions)
        self.assertNotIn("caramos-ota", packages.versions)
        self.assertNotIn("caramos-app-center", packages.versions)
        self.assertEqual(packages.with_this_release, frozenset(DESKTOP))
        self.assertTrue(all("~test" not in version for version in packages.versions.values()))
        self.assertEqual(load(SHIPPED), packages)

    def test_the_shipped_list_has_sorted_keys(self) -> None:
        text = SHIPPED.read_text(encoding="utf-8")
        data = json.loads(text)
        self.assertEqual(text, json.dumps(data, indent=2, sort_keys=True) + "\n")

    def test_the_list_file_is_read_when_called(self) -> None:
        path = self.write(good())
        original = release_packages.LIST_FILE
        release_packages.LIST_FILE = path
        try:
            self.assertEqual(load().versions["fcitx5"], "5.1.7-1ubuntu1+caramos2")
        finally:
            release_packages.LIST_FILE = original

    def test_the_result_is_frozen(self) -> None:
        packages = load(self.write(good()))
        with self.assertRaises(dataclasses.FrozenInstanceError):
            packages.versions = {}  # type: ignore[misc]

    def test_desktop_packages_follow_the_release_number(self) -> None:
        """The limit is the release of the installed caramos-ota, whatever the Debian revision (review R3)."""

        packages = load(self.write(good()))
        for name in DESKTOP:
            self.assertEqual(listed(packages, name, "1.7.0-0caramos1"), "1.7.0+")
            self.assertEqual(listed(packages, name, "1.7.0-0caramos2"), "1.7.0+")
            self.assertEqual(listed(packages, name, "1.7.0.1-0caramos1"), "1.7.0.1+")
            self.assertEqual(listed(packages, name, "1.7.0~test5-0caramos1"), "1.7.0~test5+")
            self.assertEqual(listed(packages, name, "1.7.0"), "1.7.0+", "without a revision")
            self.assertIsNone(listed(packages, name, ""), "caramos-ota is not installed")
        self.assertEqual(listed(packages, "fcitx5", "1.7.0-0caramos1"), "5.1.7-1ubuntu1+caramos2",
                         "a single package has a number of its own")

    def test_dpkg_reads_the_limit_as_the_whole_release(self) -> None:
        packages = load(self.write(good()))
        for engine, version, allowed in (
            ("1.7.0-0caramos1", "1.7.0~test6-0caramos1", True),
            ("1.7.0-0caramos1", "1.7.0-0caramos1", True),
            ("1.7.0-0caramos1", "1.7.0-0caramos2", True),
            ("1.7.0-0caramos1", "1.7.0-0caramos99", True),
            ("1.7.0-0caramos2", "1.7.0-0caramos1", True),
            ("1.7.0-0caramos1", "1.7.0.1~test1-0caramos1", False),
            ("1.7.0-0caramos1", "1.7.0.1-0caramos1", False),
            ("1.7.0-0caramos1", "1.7.1-0caramos1", False),
            ("1.7.0~test5-0caramos1", "1.7.0~test5-0caramos1", True),
            ("1.7.0~test5-0caramos1", "1.7.0~test5-0caramos9", True),
            ("1.7.0~test5-0caramos1", "1.7.0~test6-0caramos1", False),
            ("1.7.0~test5-0caramos1", "1.7.0~test50-0caramos1", False),
            ("1.7.0~test5-0caramos1", "1.7.0-0caramos1", False),
        ):
            with self.subTest(engine=engine, version=version):
                limit = listed(packages, "caramos-branding", engine)
                result = subprocess.run(["dpkg", "--compare-versions", version, "le", limit], capture_output=True,
                                        text=True, check=False)
                self.assertEqual((result.returncode, result.stderr), (0 if allowed else 1, ""))

    def test_an_unlisted_package_has_no_version(self) -> None:
        packages = load(self.write(good()))
        for name in ("caramos-ota", "caramos-app-center", "firefox", ""):
            self.assertIsNone(listed(packages, name, "1.7.0"), name)

    def test_bad_lists_are_refused(self) -> None:
        cases = {
            "not json": "{",
            "not an object": [],
            "no schema": {k: v for k, v in good().items() if k != "schema"},
            "schema 2": good(schema=2),
            "schema true": good(schema=True),
            "extra key": good(extra=1),
            "missing may_remove": {k: v for k, v in good().items() if k != "may_remove"},
            "with_this_release not a list": good(with_this_release="caramos-branding"),
            "with_this_release repeats": good(with_this_release=DESKTOP + ["caramos-branding"]),
            "bad name in with_this_release": good(with_this_release=DESKTOP + ["Bad Name"]),
            "packages is a list": good(packages=[]),
            "invalid package name": good(packages={"Bad Name": "1.0"}),
            "empty package name": good(packages={"": "1.0"}),
            "invalid version": good(packages={"fcitx5": "not a version"}),
            "empty version": good(packages={"fcitx5": ""}),
            "version not a string": good(packages={"fcitx5": 5}),
            "test build in the list": good(packages={"fcitx5": "5.1.7~test2-1"}),
            "caramos-ota listed": good(packages={"caramos-ota": "1.7.0"}),
            "app center listed": good(packages={"caramos-app-center": "1.4.3"}),
            "desktop package also listed": good(packages={"caramos-branding": "1.7.0"}),
            "may_remove names caramos-ota": good(may_remove={"caramos-ota": "fcitx5"}),
            "may_remove names a desktop package": good(may_remove={"caramos-desktop-xfce": "fcitx5"}),
            "may_remove names a mint-meta": good(may_remove={"mint-meta-cinnamon": "fcitx5"}),
            "may_remove value not listed": good(may_remove={"old-thing": "firefox"}),
            "may_remove value not a string": good(may_remove={"old-thing": 3}),
            "may_remove invalid name": good(may_remove={"Old Thing": "fcitx5"}),
            "colon without an epoch": good(packages={"fcitx5": "1.0:2"}),
            "empty revision": good(packages={"fcitx5": "1.0-"}),
            "schema 1.0": good(schema=1.0),
        }
        for label, data in cases.items():
            with self.subTest(label), self.assertRaises(ReleasePackagesError):
                load(self.write(data))
        with self.subTest("missing file"), self.assertRaises(ReleasePackagesError):
            load(Path(tempfile.gettempdir()) / "no-such-ppa-packages-file.json")
        self.assertTrue(issubclass(ReleasePackagesError, ValueError))

    def test_release_is_required(self) -> None:
        """The list names the CaramOS number it was written for, as prepare-release.py takes it (review R2)."""

        without = {key: value for key, value in good().items() if key != "release"}
        for label, data in {"no key": without, "empty": good(release=""), "a test build": good(release="1.7.0~test1"),
                            "a package version": good(release="1.7.0-0caramos1"), "a number": good(release=1.7),
                            "an integer": good(release=170), "null": good(release=None),
                            "five parts": good(release="1.7.0.1.2"), "one part": good(release="1"),
                            "a newline": good(release="1.7.0\n")}.items():
            with self.subTest(label), self.assertRaises(ReleasePackagesError):
                load(self.write(data))
        for release in ("1.7.0", "1.7.0.12", "1.6.0"):
            with self.subTest(release):
                self.assertEqual(load(self.write(good(release=release))).release, release)

    def test_release_takes_what_prepare_release_takes(self) -> None:
        spec = importlib.util.spec_from_file_location("prepare_release_for_list", ROOT / "tools/prepare-release.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(release_packages.RELEASE.pattern, module.VERSION_RE.pattern)

    def test_deep_nesting_is_a_list_error(self) -> None:
        path = self.write("[" * 100000 + "]" * 100000)
        with self.assertRaises(ReleasePackagesError):
            load(path)

    def test_the_two_dicts_are_read_only(self) -> None:
        packages = load(self.write(good()))
        with self.assertRaises(TypeError):
            packages.versions["x"] = "1"  # type: ignore[index]
        with self.assertRaises(TypeError):
            packages.may_remove["x"] = "fcitx5"  # type: ignore[index]

    def test_a_good_may_remove_loads(self) -> None:
        packages = load(self.write(good(may_remove={"old-thing": "fcitx5", "other": "caramos-branding"})))
        self.assertEqual(packages.may_remove, {"old-thing": "fcitx5", "other": "caramos-branding"})


class ToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tool = load_tool()
        self.directory = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.directory, ignore_errors=True))
        self.list_file = self.directory / "list.json"
        self.packages_file = self.directory / "Packages"
        self.tree = Tree(self)  # no package folder unless a test makes one

    def run_tool(self, *args: str, release: str | None = "1.7.0") -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        extra = ["--release", release] if release is not None and "--release" not in args else []
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = self.tool.main([*args, *extra, "--list-file", str(self.list_file), "--top", str(self.tree.top)])
        return status, out.getvalue(), err.getvalue()

    def make_index(self, *entries: tuple[str, str], gz: bool = False) -> None:
        data = index(*entries)
        self.packages_file.write_bytes(gzip.compress(data) if gz else data)

    def written(self) -> dict:
        return json.loads(self.list_file.read_text(encoding="utf-8"))

    def test_write_from_a_packages_file(self) -> None:
        self.make_index(
            ("fcitx5", "5.1.7-1+caramos2"),
            ("caramos-ota", "1.7.0-0caramos1"),
            ("caramos-app-center", "1.4.3-0caramos1"),
            ("caramos-branding", "1.7.0-0caramos1"),
            ("caramos-business", "0.4.1-0caramos1"),
            gz=True,
        )
        status, _, _ = self.run_tool("--write", "--packages-file", str(self.packages_file))
        self.assertEqual(status, 0)
        data = self.written()
        self.assertEqual(data["schema"], 1)
        self.assertEqual(data["release"], "1.7.0")
        self.assertEqual(data["packages"], {"fcitx5": "5.1.7-1+caramos2", "caramos-business": "0.4.1-0caramos1"})
        self.assertEqual(data["with_this_release"], DESKTOP)
        self.assertEqual(data["may_remove"], {})
        self.assertEqual(load(self.list_file).versions, data["packages"])
        text = self.list_file.read_text(encoding="utf-8")
        self.assertEqual(text, json.dumps(data, indent=2, sort_keys=True) + "\n")

    def test_the_newest_version_of_a_name_wins_and_test_builds_never_do(self) -> None:
        self.make_index(
            ("fcitx5", "5.1.7-1+caramos1"),
            ("fcitx5", "5.1.7-1+caramos10"),
            ("fcitx5", "5.1.7-1+caramos9"),
            ("veyon", "4.11.5~test3-0caramos1"),
            ("xfdesktop4", "4.18.1-1+caramos2"),
            ("xfdesktop4", "4.18.1-1+caramos3~test1"),
        )
        status, _, err = self.run_tool("--write", "--packages-file", str(self.packages_file))
        self.assertEqual(status, 0)
        self.assertEqual(self.written()["packages"], {"fcitx5": "5.1.7-1+caramos10", "xfdesktop4": "4.18.1-1+caramos2"})
        self.assertIn("veyon", err)  # said, not silently dropped

    def test_other_architectures_are_ignored(self) -> None:
        text = stanza("fcitx5", "1.0") + "\n" + stanza("arm-only", "1.0", "arm64") + "\n" + stanza("docs", "2.0", "all")
        self.packages_file.write_text(text, encoding="utf-8")
        self.assertEqual(self.run_tool("--write", "--packages-file", str(self.packages_file))[0], 0)
        self.assertEqual(self.written()["packages"], {"docs": "2.0", "fcitx5": "1.0"})

    def test_set_wins(self) -> None:
        self.make_index(("fcitx5", "5.1.7-1+caramos2"), ("caramos-business", "0.4.1-0caramos1"))
        status, _, _ = self.run_tool(
            "--write", "--packages-file", str(self.packages_file),
            "--set", "fcitx5=5.1.8-1+caramos1", "--set", "brand-new=1.0-0caramos1",
        )
        self.assertEqual(status, 0)
        self.assertEqual(
            self.written()["packages"],
            {"brand-new": "1.0-0caramos1", "caramos-business": "0.4.1-0caramos1", "fcitx5": "5.1.8-1+caramos1"},
        )

    def test_set_refuses_bad_values(self) -> None:
        self.make_index(("fcitx5", "1.0"))
        for value in ("fcitx5", "fcitx5=", "Bad=1.0", "fcitx5=bad version", "fcitx5=1.0~test1", "caramos-ota=1.7.0"):
            with self.subTest(value):
                status, _, _ = self.run_tool("--write", "--packages-file", str(self.packages_file), "--set", value)
                self.assertEqual(status, 2)
                self.assertFalse(self.list_file.exists())

    def test_check_names_each_difference(self) -> None:
        self.list_file.write_text(
            json.dumps(good(packages={"fcitx5": "1.0", "gone": "1.0", "same": "1.0"})), encoding="utf-8"
        )
        self.make_index(("fcitx5", "2.0"), ("same", "1.0"), ("added", "3.0"))
        status, out, _ = self.run_tool("--check", "--packages-file", str(self.packages_file))
        self.assertEqual(status, 1)
        lines = out.splitlines()
        self.assertEqual(len(lines), 3, out)
        self.assertTrue(any("fcitx5" in line and "1.0" in line and "2.0" in line for line in lines))
        self.assertTrue(any("gone" in line for line in lines))
        self.assertTrue(any("added" in line and "3.0" in line for line in lines))
        self.assertFalse(any("same" in line for line in lines))

    def test_check_passes_when_nothing_differs(self) -> None:
        self.list_file.write_text(json.dumps(good(packages={"fcitx5": "1.0"})), encoding="utf-8")
        self.make_index(("fcitx5", "1.0"))
        self.assertEqual(self.run_tool("--check", "--packages-file", str(self.packages_file)), (0, "", ""))
        status, out, _ = self.run_tool(
            "--check", "--packages-file", str(self.packages_file), "--set", "fcitx5=1.1"
        )
        self.assertEqual(status, 1)
        self.assertIn("1.1", out)

    def test_check_reports_a_changed_with_this_release(self) -> None:
        self.list_file.write_text(json.dumps(good(with_this_release=DESKTOP[:3], packages={"fcitx5": "1.0"})), encoding="utf-8")
        self.make_index(("fcitx5", "1.0"))
        status, out, _ = self.run_tool("--check", "--packages-file", str(self.packages_file))
        self.assertEqual(status, 1)
        self.assertIn("with_this_release", out)

    def test_write_keeps_may_remove(self) -> None:
        self.list_file.write_text(
            json.dumps(good(may_remove={"old-thing": "fcitx5"})), encoding="utf-8"
        )
        self.make_index(("fcitx5", "2.0"))
        self.assertEqual(self.run_tool("--write", "--packages-file", str(self.packages_file))[0], 0)
        self.assertEqual(self.written()["may_remove"], {"old-thing": "fcitx5"})
        self.assertEqual(self.written()["packages"], {"fcitx5": "2.0"})

    def test_write_refuses_a_may_remove_whose_package_left_the_index(self) -> None:
        self.list_file.write_text(json.dumps(good(may_remove={"old-thing": "fcitx5"})), encoding="utf-8")
        self.make_index(("other", "2.0"))
        before = self.list_file.read_text(encoding="utf-8")
        self.assertEqual(self.run_tool("--write", "--packages-file", str(self.packages_file))[0], 2)
        self.assertEqual(self.list_file.read_text(encoding="utf-8"), before)

    def test_a_bad_index_is_refused(self) -> None:
        for label, raw in {
            "bad name": b"Package: Bad Name\nVersion: 1.0\nArchitecture: amd64\n",
            "bad version": b"Package: fcitx5\nVersion: not a version\nArchitecture: amd64\n",
            "no version": b"Package: fcitx5\nArchitecture: amd64\n",
            "not gzip": b"\x1f\x8b garbage",
            "binary": bytes(range(256)),
        }.items():
            with self.subTest(label):
                self.packages_file.write_bytes(raw)
                self.assertEqual(self.run_tool("--write", "--packages-file", str(self.packages_file))[0], 2)
                self.assertFalse(self.list_file.exists())

    def test_a_truncated_index_is_refused(self) -> None:
        entries = [(f"pkg{n}", f"1.{n}") for n in range(300)]
        full = gzip.compress(index(*entries))
        stanza_end = gzip.compress(index(*entries[:150]))
        cases = {
            "cut in half": full[: len(full) // 2],
            "trailer removed": full[:-8],
            "cut at a stanza boundary": self.cut_at_boundary(entries),
            "trailing junk": full + b"junk",
            "second member": full + stanza_end,
        }
        for label, raw in cases.items():
            with self.subTest(label):
                self.packages_file.write_bytes(raw)
                self.assertEqual(self.run_tool("--write", "--packages-file", str(self.packages_file))[0], 2)
                self.assertFalse(self.list_file.exists())
        with self.subTest("plain text cut mid-stanza"):
            self.packages_file.write_bytes(index(*entries)[:-20])
            self.assertEqual(self.run_tool("--write", "--packages-file", str(self.packages_file))[0], 2)
        with self.subTest("the whole index still works"):
            self.packages_file.write_bytes(full)
            self.assertEqual(self.run_tool("--write", "--packages-file", str(self.packages_file))[0], 0)

    def cut_at_boundary(self, entries: list) -> bytes:
        """A gzip stream that ends cleanly but holds only the first half of the stanzas, then loses its trailer."""
        compressor = __import__("zlib").compressobj(wbits=31)
        data = compressor.compress(index(*entries[:150]) + b"\n") + compressor.flush(__import__("zlib").Z_SYNC_FLUSH)
        return data

    def test_unexpected_errors_exit_2_not_1(self) -> None:
        for label, content in {"packages not a dict": json.dumps(good(packages=[])), "not json": "{", "list": "[]"}.items():
            with self.subTest(label):
                self.list_file.write_text(content, encoding="utf-8")
                self.make_index(("fcitx5", "1.0"))
                self.assertEqual(self.run_tool("--check", "--packages-file", str(self.packages_file))[0], 2)
        original = self.tool.parse_index
        self.tool.parse_index = lambda raw: (_ for _ in ()).throw(RuntimeError("boom"))
        self.addCleanup(setattr, self.tool, "parse_index", original)
        self.make_index(("fcitx5", "1.0"))
        self.list_file.write_text(json.dumps(good()), encoding="utf-8")
        self.assertEqual(self.run_tool("--check", "--packages-file", str(self.packages_file))[0], 2)

    def test_a_cut_connection_exits_2(self) -> None:
        import http.client

        original = self.tool.urllib.request.build_opener
        self.tool.urllib.request.build_opener = lambda *a: (_ for _ in ()).throw(http.client.BadStatusLine("x"))
        self.addCleanup(setattr, self.tool.urllib.request, "build_opener", original)
        self.list_file.write_text(json.dumps(good()), encoding="utf-8")
        self.assertEqual(self.run_tool("--check")[0], 2)

    def test_write_is_atomic(self) -> None:
        self.make_index(("fcitx5", "1.0"))
        self.assertEqual(self.run_tool("--write", "--packages-file", str(self.packages_file))[0], 0)
        self.assertEqual([p.name for p in self.directory.iterdir() if p.name.startswith("list")], ["list.json"])
        original = self.tool.os.replace
        self.tool.os.replace = lambda *a: (_ for _ in ()).throw(OSError("disk"))
        self.addCleanup(setattr, self.tool.os, "replace", original)
        before = self.list_file.read_text(encoding="utf-8")
        self.make_index(("fcitx5", "2.0"))
        self.assertEqual(self.run_tool("--write", "--packages-file", str(self.packages_file))[0], 2)
        self.assertEqual(self.list_file.read_text(encoding="utf-8"), before)
        self.assertEqual([p.name for p in self.directory.iterdir() if p.name.startswith("list")], ["list.json"])

    def test_an_empty_index_is_refused(self) -> None:
        self.packages_file.write_bytes(b"")
        self.assertEqual(self.run_tool("--write", "--packages-file", str(self.packages_file))[0], 2)

    def test_version_order_is_dpkgs(self) -> None:
        older_newer = [
            ("1.0", "1.1"), ("1.0~rc1", "1.0"), ("1.0", "1:0.5"), ("5.1.7-1+caramos9", "5.1.7-1+caramos10"),
            ("1.0-1", "1.0-1+b1"), ("1.0a", "1.0+"), ("1.0.1", "1.0.10"), ("2.0", "2.0-0caramos1"),
        ]
        for older, newer in older_newer:
            with self.subTest(older=older, newer=newer):
                self.assertLess(self.tool.compare_versions(older, newer), 0)
                self.assertGreater(self.tool.compare_versions(newer, older), 0)
        self.assertEqual(self.tool.compare_versions("1.0", "1.0"), 0)

    def test_the_tool_needs_one_mode(self) -> None:
        for args in ([], ["--write", "--check"]):
            with self.subTest(args), self.assertRaises(SystemExit):
                with contextlib.redirect_stderr(io.StringIO()):
                    self.tool.main(args)

    def test_the_tool_needs_the_release(self) -> None:
        self.make_index(("fcitx5", "1.0"))
        self.list_file.write_text(json.dumps(good()), encoding="utf-8")
        before = self.list_file.read_bytes()
        for mode in ("--write", "--check"):
            with self.subTest(mode), self.assertRaises(SystemExit) as stopped:
                with contextlib.redirect_stderr(io.StringIO()):
                    self.tool.main([mode, "--packages-file", str(self.packages_file),
                                    "--list-file", str(self.list_file), "--top", str(self.tree.top)])
            self.assertEqual(stopped.exception.code, 2)
            for release in ("", "1.7.0~test1", "1.7.0-0caramos1", "next"):
                with self.subTest(mode, release=release):
                    status, _, err = self.run_tool(mode, "--packages-file", str(self.packages_file),
                                                   "--release", release)
                    self.assertEqual(status, 2, err)
        self.assertEqual(self.list_file.read_bytes(), before)

    def test_check_names_an_old_release(self) -> None:
        self.list_file.write_text(json.dumps(good(release="1.6.0", packages={"fcitx5": "1.0"})), encoding="utf-8")
        self.make_index(("fcitx5", "1.0"))
        status, out, _ = self.run_tool("--check", "--packages-file", str(self.packages_file))
        self.assertEqual(status, 1)
        self.assertEqual(out, "release: 1.6.0 -> 1.7.0\n")
        self.assertEqual(self.run_tool("--check", "--packages-file", str(self.packages_file), release="1.6.0"),
                         (0, "", ""))

    # ---- The repository's own numbers (review R2) -----------------------------------------------------------

    def test_repository_versions(self) -> None:
        tree = self.tree
        tree.package("normal", "normal", "1.2.3", "normal", "normal-data")            # a source with two binaries
        tree.package("unreleased", "unreleased", "2.0", distribution="UNRELEASED")
        tree.package("deep/sub", "deep", "0.5-0caramos1")                              # two folders deep
        tree.made("ubuntu-patched", "patched", "5.1.7-1build3+caramos2")              # only a Makefile
        tree.made("two", "two", "4.7.5+repack1-1ubuntu5+caramos1")                    # two folders, one source
        tree.package("two/4.11", "two", "4.11.7+repack1-0caramos1", "two-master", "libtwo-core")
        tree.package("caramos-ota", "caramos-ota", "1.7.0-0caramos1")
        tree.package("caramos-desktop", "caramos-desktop", "1.7.0-0caramos1", "caramos-branding")
        tree.package("caramos-convert", "caramos-convert", "0.1.0")                    # never on the PPA
        tree.package("caramos-app-center", "caramos-app-center", "1.4.3")              # a submodule
        tree.write(".gitmodules", '[submodule "packages/caramos-app-center"]\n\tpath = packages/caramos-app-center\n'
                                  "\turl = https://example.invalid/app-center.git\n")
        tree.write("packages/README.md", "packages\n")
        tree.write("packages/no-package/notes.txt", "x\n")
        sources = {"patched": "patched", "libpatched1": "patched", "two-master": "two", "two-old": "two",
                   "normal": "normal", "unreleased": "unreleased", "caramos-convert": "caramos-convert"}
        expected = {
            "normal": "1.2.3", "normal-data": "1.2.3", "deep": "0.5-0caramos1",
            "patched": "5.1.7-1build3+caramos2", "libpatched1": "5.1.7-1build3+caramos2",
            "two-master": "4.11.7+repack1-0caramos1", "libtwo-core": "4.11.7+repack1-0caramos1",
            "two-old": "4.11.7+repack1-0caramos1",
        }
        self.assertEqual(self.tool.repository_versions(tree.top, sources), expected)
        offline = {name: version for name, version in expected.items()
                   if name not in ("patched", "libpatched1", "two-old")}  # only the index names those binaries
        self.assertEqual(self.tool.repository_versions(tree.top, {}), offline)
        self.assertEqual(self.tool.NOT_ON_THE_PPA, {"caramos-convert"})
        self.assertEqual(sorted(folder.path for folder in self.tool.package_folders(tree.top)), [
            "packages/deep/sub", "packages/normal", "packages/two", "packages/two/4.11", "packages/ubuntu-patched",
            "packages/unreleased"])

    def test_the_way_up_is_in_no_list(self) -> None:
        """caramos-upgrade goes to the PPA, but only a click installs it: no release and no test build names it."""

        self.tree.package("caramos-upgrade", "caramos-upgrade", "0.1.0")
        self.tree.package("normal", "normal", "1.2.3")
        self.assertEqual({"normal": "1.2.3"}, self.tool.repository_versions(self.tree.top, {}))
        self.assertIn("packages/caramos-upgrade", [folder.path for folder in self.tool.package_folders(self.tree.top)])
        self.make_index(("caramos-upgrade", "0.1.0"), ("normal", "1.2.3"))
        self.assertEqual(0, self.run_tool("--write", "--packages-file", str(self.packages_file))[0])
        self.assertNotIn("caramos-upgrade", self.list_file.read_text(encoding="utf-8"))

    def test_a_bad_changelog_is_an_error(self) -> None:
        self.tree.write("packages/broken/debian/changelog", "broken\n")
        self.tree.write("packages/broken/debian/control", control("broken", "broken"))
        with self.assertRaises(self.tool.ToolError):
            self.tool.repository_versions(self.tree.top, {})
        self.make_index(("fcitx5", "1.0"))
        self.assertEqual(self.run_tool("--write", "--packages-file", str(self.packages_file))[0], 2)
        self.assertFalse(self.list_file.exists())

    def test_print_version_ignores_the_callers_make_variables(self) -> None:
        """check-release runs inside `make ... VERSION=1.7.0`: that must not become the version of a package."""

        self.tree.made("patched", "patched", "5.1.7-1build3+caramos2")
        environment = {"MAKEFLAGS": " -- VERSION=1.7.0 PACKAGE=other", "VERSION": "1.7.0", "MAKELEVEL": "1"}
        with unittest.mock.patch.dict("os.environ", environment):
            self.assertEqual(self.tool.repository_versions(self.tree.top, {"libpatched1": "patched"}),
                             {"libpatched1": "5.1.7-1build3+caramos2"})

    def test_unreleased(self) -> None:
        self.tree.package("plugin", "xfce4-caramos-plugin", "2.21.0", distribution="UNRELEASED")
        self.tree.package("trim", "caramos-gtk-trim", "1.0.0", distribution="UNRELEASED")
        self.tree.package("normal", "normal", "1.0")
        known = {"xfce4-caramos-plugin": "xfce4-caramos-plugin", "normal": "normal"}
        self.assertEqual(self.tool.unreleased(self.tree.top, known), ["packages/plugin"])
        self.assertEqual(self.tool.unreleased(self.tree.top, {}), [])

    def test_repository_wins_over_the_index(self) -> None:
        self.tree.package("caramos-business", "caramos-business", "0.4.3")
        self.tree.package("caramos-artwork", "caramos-artwork", "0.1")            # not on the PPA yet
        self.make_index(("caramos-business", "0.4.2"), ("fcitx5", "5.1.7-1+caramos2"),
                        ("caramos-ota", "1.6.0-0caramos1"))
        status, _, err = self.run_tool("--write", "--packages-file", str(self.packages_file))
        self.assertEqual(status, 0, err)
        self.assertEqual(self.written()["packages"],
                         {"caramos-business": "0.4.3", "caramos-artwork": "0.1", "fcitx5": "5.1.7-1+caramos2"})
        self.assertEqual(self.run_tool("--check", "--packages-file", str(self.packages_file)), (0, "", ""))
        self.tree.package("caramos-business", "caramos-business", "0.4.4")
        status, out, _ = self.run_tool("--check", "--packages-file", str(self.packages_file))
        self.assertEqual(status, 1)
        self.assertIn("caramos-business", out)
        self.assertIn("0.4.4", out)

    def test_index_ahead_of_the_repository_stops(self) -> None:
        """Somebody uploaded something that is not in git."""

        self.tree.package("caramos-business", "caramos-business", "0.4.2")
        self.list_file.write_text(json.dumps(good(release="1.6.0", packages={"caramos-business": "0.4.2"})),
                                  encoding="utf-8")
        before = self.list_file.read_bytes()
        self.make_index(("caramos-business", "0.4.3"))
        for mode in ("--write", "--check"):
            with self.subTest(mode):
                status, _, err = self.run_tool(mode, "--packages-file", str(self.packages_file))
                self.assertEqual(status, 1, err)
                self.assertIn("caramos-business", err)
                self.assertIn("0.4.2", err)
                self.assertIn("0.4.3", err)
                self.assertIn("bring that upload into git", err)
                self.assertEqual(self.list_file.read_bytes(), before)

    def test_an_unreleased_change_of_a_known_package_stops(self) -> None:
        self.tree.package("xfce4-caramos-plugin", "xfce4-caramos-plugin", "2.21.0", distribution="UNRELEASED")
        self.list_file.write_text(json.dumps(good(release="1.6.0", packages={"xfce4-caramos-plugin": "2.0.0"})),
                                  encoding="utf-8")
        before = self.list_file.read_bytes()
        self.make_index(("xfce4-caramos-plugin", "2.0.0"))
        for mode in ("--write", "--check"):
            with self.subTest(mode):
                status, _, err = self.run_tool(mode, "--packages-file", str(self.packages_file))
                self.assertEqual(status, 1, err)
                self.assertIn("packages/xfce4-caramos-plugin", err)
                self.assertIn("change UNRELEASED to noble", err)
                self.assertEqual(self.list_file.read_bytes(), before)
        with self.subTest("by its source, whatever its binaries are called"):
            self.make_index(("libcaramos-panel1", "2.0.0", "xfce4-caramos-plugin (2.0.0)"))
            status, _, err = self.run_tool("--write", "--packages-file", str(self.packages_file))
            self.assertEqual(status, 1, err)
            self.assertEqual(self.list_file.read_bytes(), before)
        with self.subTest("a source that the PPA never had is only said"):
            self.make_index(("fcitx5", "1.0"))
            status, _, err = self.run_tool("--write", "--packages-file", str(self.packages_file))
            self.assertEqual(status, 0, err)
            self.assertIn("packages/xfce4-caramos-plugin", err)
            self.assertEqual(self.written()["packages"], {"fcitx5": "1.0"})

    def test_raised_never_goes_down(self) -> None:
        listed = {"fcitx5": "5.1.7-1+caramos2", "caramos-business": "0.4.2", "veyon-master": "4.11.7-0caramos2"}
        versions = {"caramos-business": "0.4.3", "veyon-master": "4.11.7-0caramos1", "caramos-artwork": "0.1"}
        self.assertEqual(self.tool.raised(listed, versions), {
            "fcitx5": "5.1.7-1+caramos2", "caramos-business": "0.4.3", "veyon-master": "4.11.7-0caramos2",
            "caramos-artwork": "0.1"})
        self.assertEqual(listed["caramos-business"], "0.4.2", "the given list is not changed")


class ToolBytecodeTests(unittest.TestCase):
    def test_the_tool_writes_no_bytecode_into_the_package(self) -> None:
        """`python3 -I` ignores PYTHONDONTWRITEBYTECODE, and the tool loads two modules by path: their
        __pycache__ went into the package folder and from there into the .deb (dh_install copies the folder)."""

        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "packages/caramos-ota"
            folder = copy / "usr/lib/python3/dist-packages/caramos_ota"
            folder.mkdir(parents=True)
            (copy / "tools").mkdir()
            shutil.copy2(TOOL, copy / "tools/ppa-packages.py")
            for name in ("release_packages.py", "series.py"):
                shutil.copy2(ROOT / "usr/lib/python3/dist-packages/caramos_ota" / name, folder)
            done = subprocess.run(["python3", "-I", str(copy / "tools/ppa-packages.py"), "--help"],
                                  capture_output=True, text=True, check=False)
            self.assertEqual(0, done.returncode, done.stderr)
            self.assertEqual([], [str(path.relative_to(copy)) for path in folder.rglob("*.pyc")])


if __name__ == "__main__":
    unittest.main()
