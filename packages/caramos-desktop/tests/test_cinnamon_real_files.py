"""caramos-settings-cinnamon on Mint 22.3's own files of Cinnamon and Nemo (TC-MS-08, 09, 10): the real .deb with its
CaramOS dependencies in a fake root whose owners are built from tests/data/mint-22.3, on a new system and on machines
whose files migrations of 1.x changed in place.

What a cut or a failed call leaves is tested in test_patches.py and test_divert.py, on small packages with the same
library; here, each thing that a later version or a removal can meet comes once. A computer is built once per test
process and copied for each test: most of the time here is dpkg's.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from fakepkg import SERIES, make_deb, recomposed, repacked, usurper
from harness import UNATTENDED, FakeRoot, debs, memory_folder, ota_deb, require_strace
from realfiles import FORMS, PRISTINE, STAND_IN_SHA256, apply_patch, form_bytes, with_blocks
from test_divert import copy_of, frozen_points
from test_patches import watching_points, without_patches_sums
from test_seed_in_fakeroot import deb_of

PACKAGE = "caramos-settings-cinnamon"
REPOSITORY = Path(__file__).resolve().parents[3]
OWNERS = ("cinnamon-common", "cinnamon-screensaver", "nemo-data", "mint-artwork")
CONTENTS = {item.path: item.file.read_bytes() for item in PRISTINE if item.package in OWNERS}
MODES = {item.path: item.file.stat().st_mode & 0o777 for item in PRISTINE}
# The ten files that the package patches, by a short name.
TARGETS = {item.path: item for item in PRISTINE if item.patch and item.package in OWNERS}
APPLETS = "/usr/share/cinnamon/applets"
CALENDAR = f"{APPLETS}/calendar@cinnamon.org/calendar.js"
CALENDAR_APPLET = f"{APPLETS}/calendar@cinnamon.org/applet.js"
WINDOWS = f"{APPLETS}/grouped-window-list@cinnamon.org/appGroup.js"
TRAY = f"{APPLETS}/systray@cinnamon.org/applet.js"
BACKGROUNDS = "/usr/share/cinnamon/cinnamon-settings/modules/cs_backgrounds.py"
PASSWORD = "/usr/share/cinnamon/js/misc/inputMethod.js"
PANEL = "/usr/share/cinnamon/js/ui/panel.js"
NEMO = "/usr/share/nemo/actions/change-background.nemo_action"
SCHEMA = f"{APPLETS}/grouped-window-list@cinnamon.org/settings-schema.json"
MINT_XML = "/usr/share/cinnamon-background-properties/linuxmint.xml"
CARAMOS_XML = "/usr/share/cinnamon-background-properties/caramos.xml"
# The names in the order of the lines of 20-code.patches, which is the order of the log.
NAMES = ["running-dot", "wallpaper-collection", "lunar", "hidden-password", "tray-order", "taskbar-room",
         "shown-password", "lock-screen-password", "nemo-menu-spaces"]
# The names that came after 1.x (1.7.0.2): caramos-ota never changed their files.
ONLY_HERE = ("shown-password", "lock-screen-password")
# The packages for resolute have more lines, for files that only a patch for Mint 27 changes: here they wait for it, diverted
# and without a patch. The menu files are of programs that Mint 22.3 does not have. test_mint_27.py has the files of 6.8.
WAITING = {"/usr/share/cinnamon/js/misc/fcitxInputMethod.js": "hidden-password-fcitx",
           "/usr/libexec/cinnamon/cinnamon-calendar-server.py": "calendar-server-quiet",
           "/usr/share/cinnamon/js/ui/main.js": "driver-notice",
           "/usr/share/cinnamon/js/ui/automountManager.js": "notices",
           "/usr/share/cinnamon/js/ui/messageTray.js": "notices",
           "/usr/share/cinnamon/js/ui/screensaver/unlockDialog.js": "lock-screen-words",
           "/usr/share/applications/cinnamon-screenshot.desktop": "vietnamese-screenshot",
           "/usr/share/applications/org.x.superlight.desktop": "vietnamese-superlight",
           "/usr/share/applications/org.x.velocitty.desktop": "vietnamese-velocitty",
           **{f"/usr/share/cinnamon/js/ui/{name}.js": "modal-dialogs"
              for name in ("polkitAuthenticationAgent", "networkAgent", "keyringPrompt", "endSessionDialog")},
           "/usr/lib/python3/dist-packages/velocitty/tab.py": "home-title"} if SERIES == "resolute" else {}
# The window list's settings as the overlay of the 1.5.4 ISO wrote them, a diff from Mint's file.
OVERLAY_SCHEMA = REPOSITORY / "tools/build/adoption/forms" / f"{SCHEMA.strip('/').replace('/', '__')}/2c0ca9ce.patch"
OVERLAY_SCHEMA_SHA256 = "2c0ca9ce7556a3e948ac5eba139f9237551d7651b180faf88cc4420500ece460"
# The lines that a new version of each owner adds at the top of its files.
NEW_TOP = b"// a line of the new version\n"
NEXT = {"cinnamon-common": "6.6.9+zena", "cinnamon-screensaver": "6.6.2+zena", "nemo-data": "6.6.4+zena"}


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def md5(content: bytes) -> str:
    return hashlib.md5(content).hexdigest()


def patched(path: str, content: bytes | None = None) -> bytes:
    """The owner's file, Mint 22.3's when no content is given, with today's patch."""
    result = apply_patch(TARGETS[path].patch_file, CONTENTS[path] if content is None else content)
    if result is None:
        raise AssertionError(f"the patch of {path} does not apply")
    return result


def states() -> dict[str, dict[str, bytes | None]]:
    """What a machine has in the place of Mint's files before our package comes; None: the file is missing."""
    form = {item.sha256[:8]: form_bytes(item) for item in FORMS if item.text_is_kept}
    calendar = with_blocks(CONTENTS[CALENDAR])  # nobody keeps the older calendars: CinnamonCase.knowing_the_stand_in
    schema = apply_patch(OVERLAY_SCHEMA, CONTENTS[SCHEMA])
    if schema is None or sha256(schema) != OVERLAY_SCHEMA_SHA256:
        raise AssertionError(f"{OVERLAY_SCHEMA} does not give the overlay's file")
    iso: dict[str, bytes | None] = {path: patched(path) for path in (BACKGROUNDS, PASSWORD)}
    iso |= {WINDOWS: form["413b18bf"], TRAY: form["a0b92d13"], CALENDAR: calendar, CALENDAR_APPLET: form["b5942de4"]}
    iso |= {SCHEMA: schema, MINT_XML: None}
    ota = iso | {path: patched(path) for path in (PANEL, NEMO)}
    lines = calendar.splitlines(True)
    lines[2] = lines[2].rstrip(b"\n") + b" // by hand\n"
    return {
        "new": {},
        "iso-1.5.4": iso,
        "ota-1.5.4.12": ota,
        "updated": {path: patched(path) for path in TARGETS},
        "unknown": iso | {CALENDAR: b"".join(lines)},
    }


STATES = states()
KNOWN = [name for name in STATES if name not in ("new", "unknown")]


def change_a_line(path: str) -> bytes:
    """The owner's file after an update that changes a line which the patch removes, or else uses as context."""
    patch = TARGETS[path].patch_file.read_text(encoding="utf-8").splitlines(True)
    start = next(index for index, line in enumerate(patch) if line.startswith("@@"))
    number = int(re.match(r"@@ -(\d+)", patch[start])[1]) - 1  # of the line that the next line of the patch is about
    context = None
    for line in patch[start + 1 :]:
        if line.startswith("-") or line.startswith("@@"):
            break
        if line.startswith(" "):
            context = number if line.strip() else context
            number += 1
    lines = CONTENTS[path].splitlines(True)
    changed = number if line.startswith("-") else context
    lines[changed] = lines[changed].rstrip(b"\n") + b" changed upstream\n"
    return b"".join(lines)


class CinnamonCase(unittest.TestCase):
    maxDiff = None
    folder: Path
    traced: Path
    made: dict[tuple[str, ...], FakeRoot]

    @classmethod
    def setUpClass(cls) -> None:
        # As in DivertCase: in memory where that is possible, but for the traced computers.
        memory = memory_folder()
        folders = [tempfile.TemporaryDirectory(prefix="caramos-cinnamon-", dir=place) for place in (memory, None)]
        for folder in folders:
            cls.addClassCleanup(folder.cleanup)
        cls.folder, cls.traced = (Path(folder.name) for folder in folders)
        cls.made = {}
        found = debs()
        cls.ours = cls.knowing_the_stand_in(deb_of(PACKAGE, found))
        cls.common = deb_of("caramos-settings-common", found)

    # --- packages -------------------------------------------------------------------------------------------------

    @classmethod
    def subfolder(cls, name: str) -> Path:
        return Path(tempfile.mkdtemp(prefix=f"{name}-", dir=cls.folder))

    @classmethod
    def owner(cls, package: str, version: str | None = None, changes: dict[str, bytes] | None = None) -> Path:
        """A version of one of Mint's packages: by default Mint 22.3's, with some files changed."""
        items = [item for item in PRISTINE if item.package == package]
        files = {item.path: ((changes or {}).get(item.path, CONTENTS[item.path]), MODES[item.path]) for item in items}
        return make_deb(cls.subfolder("deb"), package, files, version=version or items[0].version)

    @classmethod
    def updates(cls) -> tuple[list[Path], dict[str, bytes]]:
        """The next version of both owners, each file with a line added at its top, and those files."""
        contents = {path: NEW_TOP + CONTENTS[path] for path in TARGETS}
        return [cls.owner(package, version, contents) for package, version in NEXT.items()], contents

    @classmethod
    def knowing_the_stand_in(cls, deb: Path) -> Path:
        """Our package with the checksum of the calendar that the machines of these tests have added to its list of
        older calendars. tools/build/tests/test_lunar_forms.py tests the list itself."""
        path = f"usr/share/caramos/patches/{PACKAGE}/lunar/6.6/calendar.js.1x-blocks"

        def add(tree: Path) -> None:
            with (tree / path).open("a", encoding="utf-8") as file:
                file.write(f"{STAND_IN_SHA256}  a stand-in\n")

        return repacked(deb, cls.subfolder("changed"), "", add)

    @classmethod
    def next_ours(cls) -> list[Path]:
        """Our package and the one it depends on in exactly that version, one version later."""
        return [repacked(deb, cls.subfolder("next"), "+next") for deb in (cls.common, cls.ours)]

    @classmethod
    def composed(cls, later: str, *without: str, points: str = "") -> list[Path]:
        """next_ours() without the patches of these targets, and with `points` at the top of each script."""
        ours = recomposed(cls.ours, PACKAGE, cls.subfolder("next"), later, *without, points=points)
        return [repacked(cls.common, cls.subfolder("next"), later), ours]

    # --- computers ------------------------------------------------------------------------------------------------

    @classmethod
    def once(cls, *key: str) -> FakeRoot:
        """The computer (state, version of Cinnamon) before our package came, or with it (state, version, "ours")."""
        if key in cls.made:
            return cls.made[key]
        state, version, *installed = key
        if installed:
            root = cls.twin(cls.once(state, version))
            cls.logs[state, version] = root.install(*UNATTENDED, cls.ours).stdout
        elif state != "new":
            root = cls.twin(cls.once("new", version))
            for path, content in STATES[state].items():
                if content is None:
                    (root.base / path.lstrip("/")).unlink()
                else:
                    root.write(path, content)
        else:
            root = FakeRoot(cls.subfolder("root") / "root")
            root.mint()
            root.extract(ota_deb())
            owners = [cls.owner(name, version if name == "cinnamon-common" else None) for name in OWNERS]
            root.install(*owners, cls.common)
        cls.made[key] = root
        return root

    logs: dict[tuple[str, str], str] = {}

    @classmethod
    def twin(cls, root: FakeRoot, *, traced: bool = False) -> FakeRoot:
        """A copy. Every dpkg call of a traced one fails when it writes anything outside the root."""
        folder = Path(tempfile.mkdtemp(prefix="traced-", dir=cls.traced)) if traced else cls.subfolder("root")
        copy = copy_of(root.base, folder / "root")
        if traced:
            require_strace()
            copy.traced = True
        return copy

    def mine(self, state: str, *key: str, traced: bool = False) -> FakeRoot:
        """A copy for this test alone, which goes with it: a computer takes memory."""
        root = self.twin(self.once(state, *key), traced=traced)
        self.addCleanup(shutil.rmtree, root.base.parent)
        return root

    def installed(self, state: str, version: str = "6.6.4+zena") -> tuple[FakeRoot, str]:
        """A computer in that state with our package, and what its installation printed."""
        return self.mine(state, version, "ours"), self.logs[state, version]

    # --- questions -----------------------------------------------------------------------------------------------

    def content(self, root: FakeRoot, path: str) -> bytes:
        return (root.base / path.lstrip("/")).read_bytes()

    def assertPatched(self, root: FakeRoot, contents: dict[str, bytes] | None = None, *but: str) -> None:
        """Every target is today's patch on the owner's file, which is at .real."""
        for path, item in TARGETS.items():
            if path in but:
                continue
            owners = (contents or CONTENTS)[path]
            self.assertEqual(sha256(self.content(root, f"{path}.real")), sha256(owners), path)
            self.assertEqual(sha256(self.content(root, path)), sha256(patched(path, owners)), path)
            if contents is None:
                self.assertEqual(sha256(self.content(root, path)), item.patched_sha256, path)
                self.assertEqual(md5(self.content(root, f"{path}.real")), item.md5, path)

    def diverted(self, root: FakeRoot) -> dict[str, str]:
        """Our package's diversions: target -> new path. caramos-settings-common has some of its own."""
        return {path: renamed for path, (renamed, package) in root.diversions().items() if package == PACKAGE}

    def assertDiverts(self, root: FakeRoot) -> None:
        expected = {path: f"{path}.real" for path in (*TARGETS, *WAITING)}
        self.assertEqual(self.diverted(root), expected | {MINT_XML: f"{MINT_XML}.distrib"})

    def assertBothInstalled(self, root: FakeRoot, *packages: str) -> None:
        for package in (PACKAGE, *packages):
            self.assertEqual(root.status(package), "ii", package)

    def install(self, root: FakeRoot, *packages: Path) -> str:
        """What it printed, but for the line about the patch that waits for Cinnamon 6.8 (WAITING): Mint 22.3 has that file."""
        output = root.install(*UNATTENDED, *packages).stdout
        return output.replace("patch: skipped driver-notice, using upstream\n", "") if WAITING else output

    def lines(self, output: str) -> list[str]:
        return [line for line in output.splitlines() if line.startswith("patch: ")]


class RealFilesTests(CinnamonCase):
    def test_new_system_patched(self) -> None:
        # All in one call, as an ISO build or the handover does it. The one test under strace: the installation, the
        # trigger and the removal, which run every function of the scripts.
        root = self.mine("new", "6.6.4+zena", traced=True)
        root.purge("caramos-settings-common")
        output = self.install(root, self.ours, self.common)
        self.assertEqual(self.lines(output), [f"patch: applied {name} (6.6)" for name in NAMES])
        self.assertPatched(root)
        self.assertDiverts(root)
        for path in TARGETS:
            self.assertEqual((root.base / path.lstrip("/")).stat().st_mode & 0o777, MODES[path], path)
        self.assertEqual(self.content(root, SCHEMA), CONTENTS[SCHEMA])
        self.assertTrue(root.writes, "strace saw no writing call: the trace is not working")
        self.install(root, self.owner("cinnamon-common", "6.6.9+zena"))
        self.assertPatched(root)
        root.purge(PACKAGE)
        self.assertEqual(self.diverted(root), {})

    def test_owner_update_is_patched_again(self) -> None:
        root, _ = self.installed("new")
        packages, contents = self.updates()
        for package in packages:  # one after the other: each owner alone fires the trigger
            output = self.install(root, package)
            self.assertNotIn("skipped", output)
        self.assertPatched(root, contents)
        for path in TARGETS:
            self.assertTrue(self.content(root, path).startswith(NEW_TOP), path)
        self.assertBothInstalled(root, *NEXT)

    def test_1x_files_undone_then_patched(self) -> None:
        for version in ("6.6.4+zena", "6.6.9+zena"):
            for state in KNOWN:
                with self.subTest(state, version=version):
                    root, output = self.installed(state, version)
                    self.assertNotIn("waiting", output)
                    self.assertEqual(output.count("patch: applied"), len(NAMES), output)
                    self.assertPatched(root)
                    self.assertDiverts(root)
                    self.assertEqual(sha256(self.content(root, SCHEMA)), sha256(CONTENTS[SCHEMA]))
                    self.assertEqual(f"original: put back {SCHEMA}\n" in output, SCHEMA in STATES[state])

    def test_unknown_form_waits(self) -> None:
        root, output = self.installed("unknown")
        self.assertEqual(output.count(f"patch: waiting for lunar, {CALENDAR} was edited before\n"), 1, output)
        self.assertEqual([line for line in self.lines(output) if "lunar" in line and "waiting" not in line], [])
        for path in (CALENDAR, CALENDAR_APPLET):
            self.assertEqual(self.content(root, path), STATES["unknown"][path], path)
        self.assertPatched(root, None, CALENDAR, CALENDAR_APPLET)
        self.install(root, self.owner("cinnamon-common", "6.6.9+zena"))
        self.assertPatched(root)

    def test_both_upgraded_in_one_run(self) -> None:
        # Ticket H-1268: an update of Cinnamon and of the CaramOS packages in one apt run.
        packages, contents = self.updates()
        for order in ("owners first", "ours first"):
            with self.subTest(order):
                root, _ = self.installed("new")
                ours = self.next_ours()
                self.install(root, *(packages + ours if order == "owners first" else ours + packages))
                self.assertPatched(root, contents)
                self.assertBothInstalled(root, *NEXT)

    def assertSkipped(self, path: str) -> None:
        """The owner's update changes this file, where the patch needs it: the files of that patch are the owner's."""
        item = TARGETS[path]
        contents = {name: NEW_TOP + CONTENTS[name] for name in TARGETS if TARGETS[name].package == item.package}
        contents[path] = change_a_line(path)
        root, _ = self.installed("new")
        output = self.install(root, self.owner(item.package, NEXT[item.package], contents))
        group = [name for name in TARGETS if TARGETS[name].patch == item.patch]
        self.assertIn(f"patch: skipped {item.patch}, using upstream\n", output)
        self.assertEqual(output.count("skipped"), 1, output)
        for name in group:
            self.assertEqual(self.content(root, name), contents[name], name)
            self.assertEqual(self.content(root, f"{name}.real"), contents[name], name)
        self.assertPatched(root, CONTENTS | contents, *group)
        self.assertBothInstalled(root, item.package)

    def test_patch_does_not_fit(self) -> None:
        for path, item in TARGETS.items():
            if path != CALENDAR:  # the next test
                with self.subTest(item.patch):
                    self.assertSkipped(path)

    def test_calendar_both_or_neither(self) -> None:
        self.assertSkipped(CALENDAR)

    def test_remove_and_purge(self) -> None:
        for state in STATES:
            with self.subTest(state):
                before = set(self.once(state, "6.6.4+zena").leftovers())
                root, _ = self.installed(state)
                self.assertEqual(root.dpkg("--remove", PACKAGE).returncode, 0)
                stay = (CALENDAR, CALENDAR_APPLET) if state == "unknown" else ()
                for path, content in CONTENTS.items():
                    if STATES[state].get(path, content) is None:
                        self.assertFalse((root.base / path.lstrip("/")).exists(), path)
                        continue
                    expected = STATES[state][path] if path in stay else content
                    self.assertEqual(sha256(self.content(root, path)), sha256(expected), path)
                self.assertEqual(self.diverted(root), {})
                if state == "new":
                    for path in CONTENTS:
                        self.assertEqual((root.base / path.lstrip("/")).stat().st_mode & 0o777, MODES[path], path)
                root.purge(PACKAGE)
                self.assertEqual(set(root.leftovers()) ^ before, set())

    def test_linuxmint_xml_hidden(self) -> None:
        for state in STATES:
            with self.subTest(state):
                root, _ = self.installed(state)
                self.assertFalse((root.base / MINT_XML.lstrip("/")).exists())
                diverted = root.base / f"{MINT_XML}.distrib".lstrip("/")
                self.assertEqual(diverted.exists(), MINT_XML not in STATES[state])
        new = b"<!-- 1.9.4 -->\n" + CONTENTS[MINT_XML]
        for state in ("new", "iso-1.5.4"):
            with self.subTest(state, after="mint-artwork 1.9.4"):
                root, _ = self.installed(state)
                self.install(root, self.owner("mint-artwork", "1.9.4", {MINT_XML: new}))
                self.assertFalse((root.base / MINT_XML.lstrip("/")).exists())
                self.assertEqual(root.dpkg("--remove", PACKAGE).returncode, 0)
                self.assertEqual(self.content(root, MINT_XML), new)

    def test_wallpaper_list(self) -> None:
        root, _ = self.installed("new")
        text = self.content(root, CARAMOS_XML)
        self.assertEqual(sha256(text), "11c8080f5387bbc4bd7f380ae22f09eca63c35525e16f685aa6d70fbdba3be83")
        names = [element.text or "" for element in ET.fromstring(text).iter("filename")]
        self.assertEqual(len(names), 5)
        for number, name in enumerate(names, 1):
            self.assertRegex(name, rf"^/usr/share/backgrounds/caramos/0{number}-[a-z-]+-2k\.jpg$")
        # What it names is what caramos-branding ships.
        listed = subprocess.run(
            ["dpkg-deb", "-c", str(deb_of("caramos-branding", debs()))], capture_output=True, text=True, check=True
        ).stdout
        for name in names:
            self.assertIn(f" .{name}\n", listed)


class LaterVersionTests(CinnamonCase):
    """What lib/patched.sh and lib/divert.sh do when a later version of our package has other lines, and when a removal
    meets what a person did, each once with the real lines."""

    LUNAR = (CALENDAR, CALENDAR_APPLET)
    WATCH = watching_points(CALENDAR_APPLET, "Calendar.caramosLunarText", CALENDAR, "function caramosLunarText")
    RECORD = f"/var/lib/caramos/patches/{PACKAGE}"

    def assertRecord(self, root: FakeRoot, *but: str) -> None:
        """Every name in alphabetical order, with its files in the order in which they are written."""
        sum_, _, text = root.read(self.RECORD).partition("\n")
        self.assertEqual(sum_, md5(text.encode()))
        text = without_patches_sums(text)
        expected = [
            f"{name} patched {path} .real"
            for name in sorted(NAMES)
            for path in (self.LUNAR if name == "lunar" else [path for path in TARGETS if TARGETS[path].patch == name])
            if path not in but
        ] + [f"{name} upstream {path} .real" for path, name in WAITING.items()]
        self.assertEqual(text.splitlines(), sorted(expected, key=lambda line: line.split()[0]))

    def assertNeverBroken(self, root: FakeRoot) -> None:
        looks, broken = (root.base / "tmp" / name for name in ("caramos-qa-looks", "caramos-qa-broken"))
        self.assertTrue(looks.exists(), "no script had the watch")
        looks.unlink()
        self.assertFalse(broken.exists(), broken.read_text(encoding="utf-8") if broken.exists() else "")

    def assertOwners(self, root: FakeRoot, *paths: str) -> None:
        """Mint's file at the path, and nothing next to it."""
        for path in paths:
            self.assertEqual(self.content(root, path), CONTENTS[path], path)
            self.assertFalse((root.base / f"{path}.real".lstrip("/")).exists(), path)
            self.assertNotIn(path, root.diversions())

    def test_record(self) -> None:
        # An older form that a person edited is not touched, so the record says nothing of the calendar.
        for state, but in (("new", ()), ("iso-1.5.4", ()), ("unknown", self.LUNAR)):
            with self.subTest(state):
                self.assertRecord(self.installed(state)[0], *but)

    def test_lines_dropped_and_back(self) -> None:
        # The three ways to drop something of the lunar calendar, and a downgrade after each. Without the callee the
        # watch sees nothing useful: today's patch of the applet calls it, so nobody would release that as it is here.
        lines = {"both": self.LUNAR, "the caller": (CALENDAR_APPLET,), "the callee": (CALENDAR,)}
        first = self.composed("", points=self.WATCH)
        for name, dropped in lines.items():
            with self.subTest(name):
                root, _ = self.installed("new")
                output = self.install(root, *self.composed("+2", *dropped, points=self.WATCH))
                self.assertNotIn("waiting", output)
                self.assertPatched(root, None, *dropped)
                self.assertOwners(root, *dropped)
                self.assertRecord(root, *dropped)
                if name != "the callee":
                    self.assertNeverBroken(root)
                self.assertEqual(root.dpkg("--install", *map(str, first)).returncode, 0)
                self.assertPatched(root)
                self.assertRecord(root)
                if name != "the callee":
                    self.assertNeverBroken(root)
                root.purge(PACKAGE)
                self.assertOwners(root, *TARGETS)
                self.assertFalse((root.base / self.RECORD.lstrip("/")).exists())

    def test_removed_with_a_frozen_or_foreign_diverted_file(self) -> None:
        for path in (CALENDAR, NEMO, MINT_XML):
            diverted = self.once("new", "6.6.4+zena", "ours").diversions()[path][0]
            for how in ("frozen", "a folder"):
                with self.subTest(path, how=how):
                    root, _ = self.installed("new")
                    if how == "frozen":
                        root.dpkg("--unpack", *map(str, self.composed("+2", points=frozen_points(diverted))))
                    else:
                        (root.base / diverted.lstrip("/")).unlink()
                        root.write(f"{diverted}/inside", "in a folder\n")
                    result = root.dpkg("--purge", PACKAGE)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertIn(f"divert: {diverted} cannot be changed, left alone\n", result.stdout)
                    self.assertEqual(self.diverted(root), {})
                    if how == "frozen":
                        self.assertOwners(root, *(other for other in TARGETS if other != path))
                        self.assertEqual(self.content(root, path), CONTENTS[path])
                        self.assertEqual(self.content(root, diverted), CONTENTS[path])
                        continue
                    # Nothing can go back, and what belongs together stays together until the owner's next update.
                    name = TARGETS[path].patch if path in TARGETS else None
                    group = [other for other, item in TARGETS.items() if item.patch == name]
                    self.assertOwners(root, *(other for other in TARGETS if other not in group))
                    for other in group:
                        self.assertEqual(self.content(root, other), patched(other), other)
                    self.assertEqual(root.read(f"{diverted}/inside"), "in a folder\n")

    def test_a_file_that_cannot_be_read(self) -> None:
        # The window list's settings, which an old overlay changed: a disk that does not give them stops the
        # installation, and its log names the file. The next try goes on.
        root = self.mine("iso-1.5.4", "6.6.4+zena")
        schema = root.base / SCHEMA.lstrip("/")
        schema.chmod(0)
        result = root.dpkg("--install", *UNATTENDED, str(self.ours))
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stderr.count(f"original: cannot read {SCHEMA}\n"), 1, result.stderr)
        schema.chmod(0o644)
        self.assertEqual(root.dpkg("--configure", "-a").returncode, 0)
        self.assertPatched(root)
        self.assertEqual(self.content(root, SCHEMA), CONTENTS[SCHEMA])

    def test_all_files_taken_by_another_package(self) -> None:
        # dpkg removes it without a prerm, and tells its postrm so: Mint's files come back all the same.
        root, _ = self.installed("new")
        result = root.dpkg("--force-overwrite", "--install", str(usurper(self.ours, self.subfolder("next"))))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn(root.status(PACKAGE), ("ii", "iU"))
        self.assertOwners(root, *TARGETS)
        self.assertEqual(self.diverted(root), {})
        self.assertEqual(self.content(root, MINT_XML), CONTENTS[MINT_XML])
        self.assertFalse((root.base / self.RECORD.lstrip("/")).exists())


# caramos-ota's module, taken from its .deb in the fake root, with every function that changes a file replaced by one
# that records the call: restore()'s root is only where it reads the diversions, its changes go to the real /usr.
RESTORE = """
import json, sys, types
from pathlib import Path
root = Path(sys.argv[1])
sys.path.insert(0, str(root / "usr/lib/python3/dist-packages"))
from caramos_ota_update import cinnamon_patches as module
calls, lines = [], []
def record(name):
    return lambda context: calls.append(name)
module.restore_taskbar = record("taskbar")
module.restore_wallpaper_collection_name = record("wallpaper")
module._migration = lambda name: types.SimpleNamespace(restore=record(name))
module.restore(types.SimpleNamespace(log=lines.append), None, root)
print(json.dumps({"file": module.__file__, "targets": module.TARGETS, "calls": calls, "lines": lines}))
"""


class OtaTests(CinnamonCase):
    """Two makers of the same changes never meet: caramos-ota's cinnamon_patches leaves these files to the package."""

    def restore(self, root: FakeRoot) -> dict:
        command = ["python3", "-IB", "-c", RESTORE, str(root.base)]
        result = subprocess.run(command, env=root.env(), capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        answer = json.loads(result.stdout)
        self.assertTrue(answer["file"].startswith(f"{root.base}/"), answer["file"])
        return answer

    def test_same_targets_as_caramos_ota(self) -> None:
        root, _ = self.installed("new")
        text = root.read(f"/usr/share/caramos/patches/{PACKAGE}/manifest")
        manifest = [line.split("\t") for line in text.splitlines()]
        # The one that the other calls comes first: written first, given back last.
        self.assertEqual([line[1] for line in manifest if line[0] == "lunar"], [CALENDAR, CALENDAR_APPLET])
        answer = self.restore(root)
        self.assertEqual(sorted(line[1] for line in manifest if line[0] not in ONLY_HERE and line[1] not in WAITING),
                         sorted(answer["targets"]))
        self.assertEqual(answer["calls"], [])
        self.assertEqual(len(answer["lines"]), 1, answer)
        line = rf"^{PACKAGE} makes the CaramOS changes to Cinnamon \(/usr/share/.* is diverted\)$"
        self.assertRegex(answer["lines"][0], line)
        root.purge(PACKAGE)
        answer = self.restore(root)
        self.assertEqual(len(set(answer["calls"])), 7, answer)
        self.assertEqual(answer["lines"], [])


if __name__ == "__main__":
    unittest.main()
