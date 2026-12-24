"""caramos-settings-xfce runs the Start menu, the dock and the tray inside the panel, and hides gvfs's monitor of Online
Accounts (TC-MS-08, 10): the real .deb in a fake root whose owners are built from tests/data/noble-xfce, on a new system
and on machines where migrations of 1.x had made local diversions for the same files.

The panel reads each plugin's .desktop file. Without that file the plugin is gone, and with it the Start menu or the
tray; with X-XFCE-Internal=false it runs in a process of its own, as on Linux Mint. So whatever happens here, the file
has to be there and whole.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import tempfile
import unittest
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from fakepkg import PACKAGE_DIR, failpoints, make_deb, recomposed, usurper
from harness import FAIL_AT, KILLED, UNATTENDED, FakeRoot, debs, ota_deb, pool_workers
from realfiles import PATCHES, PRISTINE_XFCE, XFCE, apply_patch
from test_patches import without_patches_sums
from test_divert import DivertCase, Snapshot, copy_of, differences, dpkg_divert, frozen_points, snapshot
from test_seed_in_fakeroot import deb_of

PACKAGE = "caramos-settings-xfce"
ITEMS = {item.path: item for item in PRISTINE_XFCE}
CONTENTS = {path: item.file.read_bytes() for path, item in ITEMS.items()}
WHISKER, DOCKLIKE, TRAY = PLUGINS = tuple(
    f"/usr/share/xfce4/panel/plugins/{name}.desktop" for name in ("whiskermenu", "docklike", "systray")
)
GOA = "/usr/share/gvfs/remote-volume-monitors/goa.monitor"
PATHS = (*PLUGINS, GOA)
OURS = {path: (f"{path}.distrib", PACKAGE) for path in PATHS}
# The plugin's next version: the one after next for Whisker, whose series has to be read as a number, not as text.
NEXT = {WHISKER: "2.20.0-1", DOCKLIKE: "0.5.0-0caramos1", TRAY: "4.20.3-1"}
OUTSIDE = {WHISKER: "X-XFCE-Internal=false", DOCKLIKE: "X-XFCE-Internal=false", TRAY: "X-XFCE-Internal=FALSE"}
INSIDE = "X-XFCE-Internal=true"
# What migration 20261214100000 wrote at the path: two lines of comment, then the file as the patch makes it.
MIGRATIONS_COMMENT = (
    "# CaramOS Xfce (caramos-ota): runs inside the panel instead of a wrapper-2.0 process of its own (about\n"
    "# 10 MiB each). Xfce's file is {path}.distrib, a local dpkg diversion.\n"
)
MIGRATIONS_COPY_SHA256 = {
    WHISKER: "0133cbae799ace822c1d8ae51b38067a91b6132d6f9c809fe00b14d58f9683e5",
    DOCKLIKE: "776621e3f9dbf7e84d110da1165983f33d767dc0b8f615143a4034d9db347746",
    TRAY: "81728eff311a94b69523c314a752f6ea7d218e01e094971d12055415c881809a",
}
# The local diversions of a machine before our package comes.
STATES: dict[str, tuple[str, ...]] = {
    "new": (),
    "iso-1.5.4": (GOA,),  # and every machine below 1.5.4.10
    # That ISO gets CaramOS's build of Docklike after its migrations have run: the dock has no diversion.
    "iso-1.6.0": (GOA, WHISKER, TRAY),
    "ota-1.5.4.12": (GOA, *PLUGINS),
}
# Every path that a migration of 1.x diverted, and that migration.
MIGRATIONS = {
    GOA: "20261119100200_lighten_xfce_session",
    WHISKER: "20261214100000_xfce_plugins_in_panel",
    DOCKLIKE: "20261214100000_xfce_plugins_in_panel",
    TRAY: "20261214100000_xfce_plugins_in_panel",
    "/usr/bin/mint-remove-application": "20261215120000_start_menu_keeps_typing",
}
Call = tuple[str, ...]  # the arguments of one dpkg call
End = tuple[Snapshot, dict[str, tuple[str, str]]]  # a machine's files and diversions
CONFIGURE: Call = ("--configure", "-a")


def md5(content: bytes) -> str:
    return hashlib.md5(content).hexdigest()


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def inside(path: str, content: bytes | None = None) -> bytes:
    """The package's file, by default the one of tests/data, with the patch."""
    result = apply_patch(ITEMS[path].patch_file, CONTENTS[path] if content is None else content)
    if result is None:
        raise AssertionError(f"the patch of {path} does not apply")
    return result


def migrations_copy(path: str) -> bytes:
    copy = MIGRATIONS_COMMENT.format(path=path).encode() + inside(path)
    if sha256(copy) != MIGRATIONS_COPY_SHA256[path]:
        raise AssertionError(f"this is not what the migration wrote at {path}")
    return copy


COPIES = {path: migrations_copy(path) for path in PLUGINS}


def with_a_translation(path: str) -> bytes:
    """The file of a later version, with one more language above the line that the patch changes."""
    return CONTENTS[path].replace(b"\nIcon=", b"\nName[xx]=A new language\nIcon=", 1)


def diverting(output: str) -> list[str]:
    """What the scripts say about diversions of the files here. (The wallpaper of Mint 27 is another matter: its picture is
    caramos-artwork's, which these machines do not have.)"""
    return [line for line in output.splitlines() if line.startswith("divert: ") and "default-background.jpg" not in line]


def problems(files: Snapshot) -> list[str]:
    """What a person would miss at this very moment, or could lose for good."""
    found = []
    for path in PLUGINS:
        # The package's file, the migration's or ours, whole: each is a plugin that the panel can load.
        whole = [content.decode() for content in (CONTENTS[path], COPIES[path], inside(path))]
        kind, _, text = files.get(path, ("missing", 0, ""))
        if kind != "file" or text not in whole:
            found.append(f"{path} is {kind}: {text[:200]!r}")
    for path in PATHS:
        kept = (files.get(name, ("", 0, ""))[2] for name in (path, f"{path}.distrib"))
        if CONTENTS[path].decode() not in kept:
            found.append(f"{path}: the package's own file is gone")
    return found


class XfceCase(DivertCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.ours_deb = deb_of(PACKAGE, debs())

    def owner_of(self, path: str, version: str | None = None, content: bytes | None = None) -> Path:
        """The package that has this file: by default as on the 1.5.4 ISO."""
        item = ITEMS[path]
        files = {path: CONTENTS[path] if content is None else content}
        return make_deb(self.folder("debs"), item.package, files, version=version or item.version)

    def machine(self, state: str) -> FakeRoot:
        """An Xfce computer before our package comes."""
        root = self.root(*(self.owner_of(path) for path in PATHS))
        root.mint("Xfce")
        for path in STATES[state]:
            dpkg_divert(root, "--local", "--rename", "--divert", f"{path}.distrib", "--add", path)
            if path in COPIES:
                root.write(path, COPIES[path])
        return root

    def install(self, root: FakeRoot, *packages: Path) -> str:
        return root.install(*UNATTENDED, *(packages or (self.ours_deb,))).stdout

    def content(self, root: FakeRoot, path: str) -> bytes:
        return (root.base / path.lstrip("/")).read_bytes()

    def assertInside(self, root: FakeRoot, contents: dict[str, bytes] | None = None) -> None:
        """Every plugin runs inside the panel, nothing starts the monitor, and the packages' files are at .distrib."""
        diversions = root.diversions()
        self.assertEqual({path: diversions.get(path) for path in PATHS}, OURS)
        self.assertNotIn("LOCAL", {by for _, by in diversions.values()})
        owners = CONTENTS | (contents or {})
        for path in PATHS:
            self.assertEqual(self.content(root, f"{path}.distrib"), owners[path], path)
        for path in PLUGINS:
            self.assertEqual(self.content(root, path), inside(path, owners[path]), path)
            if owners[path] == CONTENTS[path]:
                self.assertEqual(sha256(self.content(root, path)), ITEMS[path].patched_sha256, path)
        self.assertMissing(root, GOA)
        self.assertEqual(root.status(PACKAGE), "ii")


class PatchTests(unittest.TestCase):
    """The three patches on the packages' files (test_patch_files.py does the same for Mint's)."""

    def test_data_is_the_packages(self) -> None:
        self.assertEqual(set(ITEMS), set(PATHS))
        for item in PRISTINE_XFCE:
            with self.subTest(item.path):
                self.assertEqual(md5(item.file.read_bytes()), item.md5)
        for path in PLUGINS:
            self.assertIn(b"[Xfce Panel]\n", CONTENTS[path], path)  # without this group the panel has no such plugin
        on_disk = {path for path in XFCE.rglob("*") if path.is_file()}
        self.assertEqual(on_disk, {item.file for item in PRISTINE_XFCE} | {XFCE / "index.tsv"})

    def test_one_line_changes(self) -> None:
        """And it is the one that decides where the plugin runs: no comment, nothing else."""
        for path in PLUGINS:
            with self.subTest(path):
                self.assertEqual(sha256(inside(path)), ITEMS[path].patched_sha256)
                before, after = CONTENTS[path].decode().splitlines(), inside(path).decode().splitlines()
                changed = [(old, new) for old, new in zip(before, after, strict=True) if old != new]
                self.assertEqual(changed, [(OUTSIDE[path], INSIDE)])
                self.assertIsNone(apply_patch(ITEMS[path].patch_file, inside(path)))

    def test_every_patch_file_is_in_the_index(self) -> None:
        on_disk = {file for path in PLUGINS for file in (PATCHES / ITEMS[path].patch).rglob("*") if file.is_file()}
        self.assertEqual(on_disk, {ITEMS[path].patch_file for path in PLUGINS})


class PluginTests(XfceCase):
    def test_new_system(self) -> None:
        # With its real dependencies in one call, as an ISO build does it. The one test under strace: the installation,
        # an owner's update and the removal, which run every function of the scripts.
        root = self.root(traced=True)
        root.mint("Xfce")
        root.extract(ota_deb())
        root.install(*(self.owner_of(path) for path in PATHS))
        output = self.install(root, self.ours_deb, deb_of("caramos-settings-common", debs()))
        for path in PLUGINS:
            series = ITEMS[path].patch_file.parent.name
            self.assertIn(f"patch: applied {ITEMS[path].patch} ({series})\n", output)
        self.assertEqual(diverting(output), [])
        self.assertInside(root)
        for path in PLUGINS:
            self.assertEqual((root.base / path.lstrip("/")).stat().st_mode & 0o777, 0o644, path)
        self.assertTrue(root.writes, "strace saw no writing call: the trace is not working")
        self.install(root, self.owner_of(TRAY, NEXT[TRAY], with_a_translation(TRAY)))
        self.assertInside(root, {TRAY: with_a_translation(TRAY)})
        root.purge(PACKAGE)
        self.assertEqual([path for path in PATHS if path in root.diversions()], [])

    def test_lines_name_the_packages_of_the_files(self) -> None:
        """A wrong owner in the .hide line shows in no other test, and only after a power cut on a computer."""
        root = self.machine("new")
        self.install(root)
        manifest = root.read(f"/usr/share/caramos/patches/{PACKAGE}/manifest")
        rows = {tuple(line.split("\t")[:5]) for line in manifest.splitlines()}
        expected = {(ITEMS[path].patch, path, ITEMS[path].package, ".distrib", "local") for path in PLUGINS}
        self.assertLessEqual(expected, rows)
        hidden = (PACKAGE_DIR / f"debian/{PACKAGE}.d/20-plugins.hide").read_text(encoding="utf-8").splitlines()
        rows = [line.split() for line in hidden if line and not line.startswith("#")]
        self.assertEqual(rows, [[GOA, ITEMS[GOA].package, "local:.distrib"]])

    def test_local_diversions_taken_over(self) -> None:
        new = self.machine("new")
        self.install(new)
        for state, diverted in STATES.items():
            with self.subTest(state):
                root = self.machine(state)
                output = self.install(root)
                taken = re.findall(r"^divert: took over the local diversion of (.*)$", output, re.MULTILINE)
                self.assertEqual(sorted(taken), sorted(diverted))
                self.assertEqual(len(diverting(output)), len(diverted), output)
                self.assertInside(root)
                for path in PATHS:
                    self.assertEqual(md5(self.content(root, f"{path}.distrib")), ITEMS[path].md5, path)
                # Nothing is left of the migrations: the machine is the one that never had them.
                self.assertSame(root, new)

    def test_somebody_elses_diversion(self) -> None:
        # Two of the files each time, so that the other two show that ours still does its work.
        makers = {
            "an administrator": ("--local", ".mine", "LOCAL"),
            "another package": ("--package=other", ".distrib", "other"),
        }
        for who, (maker, suffix, by) in makers.items():
            for held in ((WHISKER, GOA), (DOCKLIKE, TRAY)):
                with self.subTest(who, held=held):
                    root = self.machine("new")
                    for path in held:
                        dpkg_divert(root, maker, "--rename", "--divert", f"{path}{suffix}", "--add", path)
                        root.write(path, f"[Xfce Panel]\n# of {who}\n")
                    before = self.copy(root)
                    output = self.install(root)
                    self.assertEqual(root.status(PACKAGE), "ii")
                    for path in held:
                        self.assertEqual(output.count(f"divert: {path} is already diverted by {by}, left alone\n"), 1)
                    self.assertEqual(len(diverting(output)), 2, output)
                    names = [ITEMS[path].patch for path in held if path != GOA]
                    left = {f"patch: {name} failed, its files stay as they are" for name in names}
                    self.assertEqual({line for line in output.splitlines() if " failed, " in line}, left)
                    for path in PATHS:
                        if path in held:
                            self.assertEqual(root.diversions()[path], (f"{path}{suffix}", by))
                            for name in (path, f"{path}{suffix}"):
                                self.assertEqual(self.content(root, name), self.content(before, name), name)
                        elif path == GOA:
                            self.assertMissing(root, GOA)
                        else:
                            self.assertEqual(self.content(root, path), inside(path), path)
                    root.purge(PACKAGE)
                    self.assertSame(root, before)

    def test_owner_updates(self) -> None:
        # From a machine of 1.x, one package after the other: each alone builds its own plugin's file again.
        root = self.machine("ota-1.5.4.12")
        self.install(root)
        contents: dict[str, bytes] = {}
        for path, version in NEXT.items():
            contents[path] = with_a_translation(path)
            output = self.install(root, self.owner_of(path, version, contents[path]))
            series = ITEMS[path].patch_file.parent.name  # still the one of the older version
            self.assertIn(f"patch: applied {ITEMS[path].patch} ({series})\n", output)
            self.assertNotIn("skipped", output)
            self.assertInside(root, contents)
            text = self.content(root, path).decode()
            self.assertIn("\nName[xx]=A new language\n", text)
            self.assertIn(f"\n{INSIDE}\n", text)
        contents[GOA] = CONTENTS[GOA] + b"# a later version\n"
        self.install(root, self.owner_of(GOA, "1.56.0-1", contents[GOA]))
        self.assertInside(root, contents)
        # The migration wrote its copy once. An update of the owner after it is at .distrib only.
        root = self.machine("ota-1.5.4.12")
        self.install(root, self.owner_of(WHISKER, NEXT[WHISKER], contents[WHISKER]))
        self.assertEqual(self.content(root, WHISKER), COPIES[WHISKER])
        self.install(root)
        self.assertInside(root, {WHISKER: contents[WHISKER]})

    def test_patch_does_not_fit(self) -> None:
        """The plugin then runs as its package says, in a process of its own or inside: never not at all."""
        for path, version in NEXT.items():
            line = f"\n{OUTSIDE[path]}\n".encode()
            later = {
                "says true itself": CONTENTS[path].replace(line, f"\n{INSIDE}\n".encode()),
                "writes the line in another way": CONTENTS[path].replace(line, b"\nX-XFCE-Internal = no\n"),
                "has no such line": CONTENTS[path].replace(line, b"\n"),
            }
            for what, content in later.items():
                self.assertNotEqual(content, CONTENTS[path])
                update = self.owner_of(path, version, content)
                for first in ("ours first", "owner first"):
                    with self.subTest(path, later=what, order=first):
                        root = self.machine("ota-1.5.4.12")
                        calls = (self.ours_deb, update) if first == "ours first" else (update, self.ours_deb)
                        output = "".join(self.install(root, deb) for deb in calls)
                        self.assertIn(f"patch: skipped {ITEMS[path].patch}, using upstream\n", output)
                        self.assertEqual(self.content(root, path), content)
                        self.assertEqual(self.content(root, f"{path}.distrib"), content)
                        for other in PLUGINS:
                            if other != path:
                                self.assertEqual(self.content(root, other), inside(other), other)
                        for package in (PACKAGE, ITEMS[path].package):
                            self.assertEqual(root.status(package), "ii", package)

    def test_owner_comes_and_goes(self) -> None:
        """A plugin that is not installed has no file, and one that is installed later runs inside the panel at once."""
        root = self.root(*(self.owner_of(path) for path in (WHISKER, TRAY)))
        root.mint("Xfce")
        output = self.install(root)
        self.assertNotIn(ITEMS[DOCKLIKE].patch, output)
        self.assertMissing(root, DOCKLIKE, f"{DOCKLIKE}.distrib", GOA, f"{GOA}.distrib")
        self.install(root, self.owner_of(DOCKLIKE), self.owner_of(GOA))
        self.assertInside(root)
        self.ok(root.dpkg("--remove", ITEMS[DOCKLIKE].package))
        self.assertMissing(root, DOCKLIKE, f"{DOCKLIKE}.distrib")

    def test_remove_and_purge(self) -> None:
        """Every machine then has what the packages ship: nothing of 1.x comes back."""
        clean = self.machine("new")
        for state in STATES:
            for call in ("--remove", "--purge"):
                with self.subTest(state, call=call):
                    root = self.machine(state)
                    self.install(root)
                    self.ok(root.dpkg(call, PACKAGE))
                    self.assertEqual(root.diversions(), {})
                    left = differences(snapshot(root), snapshot(clean))
                    # A removal keeps the package's conffiles.
                    self.assertEqual([line for line in left if call == "--purge" or not line.startswith("/etc/")], [])

    # --- cut short -----------------------------------------------------------------------------------------------

    def sweep(
        self, start: FakeRoot, call: Call, end: End, repairs: dict[str, tuple[Call, ...]], fail_at: Call = ()
    ) -> None:
        """Let the call fail at each of `fail_at`, and kill it before every command that changes a file. At each point
        the plugins' files are whole, and each repair ends as without the cut."""
        folder = self.folder("sweep")
        workers = pool_workers(4)  # dpkg under fakeroot takes memory, and the job has 4 GB
        found: list[str] = []

        def cut(points: tuple[str, ...] | range) -> list[bool]:
            jobs = [(start.base, call, point, folder / f"cut-{point}", end, repairs) for point in points]
            results = list(pool.map(cut_and_repair, *zip(*jobs, strict=True)))
            found.extend(problem for _, problems_there in results for problem in problems_there)
            return [stopped for stopped, _ in results]

        killed: list[bool] = []
        with ProcessPoolExecutor(workers) as pool:
            if fail_at:
                self.assertEqual(cut(fail_at), [True] * len(fail_at), f"{fail_at}: a call did not fail")
            while not killed or killed[-1]:
                killed += cut(range(len(killed) + 1, len(killed) + workers + 1))
        shutil.rmtree(folder)
        self.assertGreater(sum(killed), 0, "no point was reached: nothing was tested")
        self.assertEqual(found[:20], [], f"{len(found)} problems, {sum(killed)} points")

    def test_plugin_files_never_missing(self) -> None:
        ours = failpoints(self.ours_deb, self.folder("debs"))
        install = (*UNATTENDED, "--install", str(ours))
        start = self.machine("ota-1.5.4.12")
        done = self.copy(start)
        self.ok(done.dpkg(*install))
        self.assertInside(done)
        repairs = {"configured": (CONFIGURE, install), "installed again": (install,)}
        self.sweep(start, install, (snapshot(done), done.diversions()), repairs, FAIL_AT)

    def test_plugin_files_never_missing_at_the_removal(self) -> None:
        ours = failpoints(self.ours_deb, self.folder("debs"))
        root = self.machine("ota-1.5.4.12")
        self.install(root, ours)
        purge = ("--purge", "--force-remove-reinstreq", PACKAGE)
        clean = self.machine("new")
        self.sweep(root, purge, (snapshot(clean), clean.diversions()), {"purged again": (purge,)})


class LaterVersionTests(XfceCase):
    """What lib/patched.sh and lib/divert.sh do when a later version of the package has other lines, and when a removal
    meets what a person did (the same on the files of Cinnamon: test_cinnamon_real_files.py). Here the patched files'
    originals are at .distrib, where a migration had put them, not at .real."""

    def setUp(self) -> None:
        super().setUp()
        self.start = self.machine("ota-1.5.4.12")
        self.install(self.start)

    def next(self, later: str, *without: str, points: str = "") -> Path:
        return recomposed(self.ours_deb, PACKAGE, self.folder("next"), later, *without, points=points)

    def recorded(self, root: FakeRoot) -> list[str]:
        """The recorded lines of these files; on resolute the package patches the terminal's entry too, which this
        machine does not have."""
        sum_, _, text = root.read(f"/var/lib/caramos/patches/{PACKAGE}").partition("\n")
        self.assertEqual(sum_, md5(text.encode()))
        return [line for line in without_patches_sums(text).splitlines() if line.split(" ")[2] in PATHS]

    def test_lines_dropped_and_back(self) -> None:
        # Every name in alphabetical order.
        lines = sorted(f"{ITEMS[path].patch} patched {path} .distrib" for path in PLUGINS)
        self.assertEqual(self.recorded(self.start), lines)
        root = self.copy(self.start)
        self.install(root, self.next("+2", WHISKER, GOA))
        for path in (WHISKER, GOA):
            self.assertEqual(self.content(root, path), CONTENTS[path], path)
            self.assertMissing(root, f"{path}.distrib")
        # On resolute the package diverts more files than these (the terminal's entry, the autostart of xfce-polkit).
        mine = {path: by for path, by in root.diversions().items() if path in PATHS}
        self.assertEqual(mine, {path: OURS[path] for path in (DOCKLIKE, TRAY)})
        self.assertEqual(self.recorded(root), [line for line in lines if WHISKER not in line])
        self.install(root)  # the downgrade
        self.assertInside(root)
        self.assertEqual(self.recorded(root), lines)

    def test_removed_with_a_frozen_original(self) -> None:
        clean = self.machine("new")
        for path in (TRAY, GOA):
            with self.subTest(path):
                root = self.copy(self.start)
                self.install(root, self.next("+2", points=frozen_points(f"{path}.distrib")))
                self.assertInside(root)
                result = self.ok(root.dpkg("--purge", PACKAGE))
                self.assertIn(f"divert: {path}.distrib cannot be changed, left alone\n", result.stdout)
                self.assertEqual(self.content(root, f"{path}.distrib"), CONTENTS[path])
                (root.base / f"{path}.distrib".lstrip("/")).unlink()
                self.assertSame(root, clean)

    def test_all_files_taken_by_another_package(self) -> None:
        root = self.copy(self.start)
        self.ok(root.dpkg("--force-overwrite", "--install", str(usurper(self.ours_deb, self.folder("debs")))))
        self.assertNotIn(root.status(PACKAGE), ("ii", "iU"))
        self.assertEqual(root.diversions(), {})
        for path in PATHS:
            self.assertEqual(self.content(root, path), CONTENTS[path], path)
            self.assertMissing(root, f"{path}.distrib")
        self.assertMissing(root, "/var/lib/caramos")


def cut_and_repair(
    start: Path, call: Call, point: str | int, base: Path, end: End, repairs: dict[str, tuple[Call, ...]]
) -> tuple[bool, list[str]]:
    """Whether the call was stopped at the point, and what is wrong there or after a repair."""
    root = copy_of(start, base)
    how = {"fail_at": point} if isinstance(point, str) else {"kill_at": point}
    result = root.dpkg(*call, **how)
    # fail_at="kill" kills the call too; the others let dpkg end with an error.
    stopped = result.returncode != 0 if isinstance(point, str) else result.returncode == KILLED
    files, (end_files, end_diversions) = snapshot(root), end
    told = problems(files)
    if not stopped and result.returncode != 0:
        told.append(f"exit status {result.returncode}: {result.stdout}{result.stderr}")
    if GOA in files and GOA not in end_files:
        told.append(f"{GOA} is back")
    for name, calls in repairs.items():
        repaired = copy_of(base, base.with_name(f"{base.name}-{name.replace(' ', '-')}"))
        for again in calls:
            result = repaired.dpkg(*again)
            told += [f"{name}: {problem}" for problem in problems(snapshot(repaired))]
            if result.returncode != 0:
                told.append(f"{name}: {again} exits {result.returncode}: {result.stdout}{result.stderr}")
        files = snapshot(repaired)
        wrong = sorted(path for path in files.keys() | end_files.keys() if files.get(path) != end_files.get(path))
        told += [f"{name}: {path} is not as without the cut" for path in wrong]
        if repaired.diversions() != end_diversions:
            told.append(f"{name}: diversions {repaired.diversions()}")
        shutil.rmtree(repaired.base)
    shutil.rmtree(root.base)
    return stopped, [f"cut at {point}: {problem}" for problem in told]


class LocalLinesTests(unittest.TestCase):
    """`local:.distrib` lets a package take over a local diversion. It stands on the line of every file that a migration
    of 1.x diverted, or CaramOS's change would not come on those machines; and on no other, or the package would take
    over one of an administrator."""

    def test_only_where_a_migration_diverted(self) -> None:
        declared = set()
        for file in sorted((PACKAGE_DIR / "debian").glob("*.d/*")):
            if file.suffix not in (".hide", ".patches", ".replace"):
                continue
            for line in file.read_text(encoding="utf-8").splitlines():
                columns = line.split()
                if columns and not line.startswith("#") and columns[-1] == "local:.distrib":
                    declared.add(columns[1] if file.suffix == ".patches" else columns[0])
        self.assertEqual(declared, set(MIGRATIONS))

    def test_every_diversion_of_a_migration_is_known(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run(["dpkg-deb", "-x", str(ota_deb()), folder], check=True)
            migrations = Path(folder, "usr/lib/python3/dist-packages/caramos_ota_update/migrations")
            texts = {file.parent.name: file.read_text(encoding="utf-8") for file in migrations.glob("*/migration.py")}
        diverting = {name for name, text in texts.items() if '"dpkg-divert", "--local"' in text}
        self.assertEqual(diverting, set(MIGRATIONS.values()))
        for path, name in MIGRATIONS.items():
            with self.subTest(path):
                self.assertIn(Path(path).name.removesuffix(".desktop"), texts[name])


if __name__ == "__main__":
    unittest.main()
