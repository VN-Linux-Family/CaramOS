"""The handover deletes the old files of CaramOS 1.x by the reviewed list and its conditions
(caramos_ota_update.leftovers, docs/caramos-1.7-packages/plan-phase-4b.md, Task 6).

A path goes only when it is in leftovers.txt, its condition holds, its content (a link: its target text) is in
known-checksums.tsv and no package owns it. Everything happens in a fake root; dpkg-query is a fake program in PATH,
which either answers from a table in the real format or runs the real dpkg-query on a private admin folder.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update import leftovers
from caramos_ota_update.context import MigrationContext

ADOPTION = "usr/share/caramos/adoption"
XFCE = "/etc/xdg/caramos-xfce"
CHANNELS = f"{XFCE}/xfce4/xfconf/xfce-perchannel-xml"
PANEL = f"{CHANNELS}/xfce4-panel.xml"
DEFAULT_XML = f"{XFCE}/xfce4/panel/default.xml"
PANEL_LINK = "../xfconf/xfce-perchannel-xml/xfce4-panel.xml"
BLUEMAN = "/usr/local/libexec/caramos-blueman-applet"
LOTUS = "/usr/local/bin/caramos-fcitx5-lotus-enable"
GREETER = "/etc/lightdm/slick-greeter.conf"
FRAME = "/usr/share/plymouth/themes/caramos/animation-0002.png"
CATALOG = "/etc/skel/.local/share/locale/ar/LC_MESSAGES/Cinnamenu@json.mo"
KEYS = "/etc/dconf/db/local.d/02-caramos-screenshot-keys"
CINNAMON_AUTOSTART = "/etc/xdg/xdg-cinnamon/autostart/mintupdate.desktop"
UNIT = "/etc/systemd/system/caramos-fcitx5-lotus-system-enable.service"
SCHEMA = "/usr/share/glib-2.0/schemas/99_caramos.gschema.override"
GRUB = "/etc/default/grub"

# A small leftovers.txt in the form that caramos-desktop's tools/maintscripts.py ships, with a path of each kind.
LIST = f"""\
# list: 20-boot
# when: always
{FRAME}  # a frame of the boot animation
# list: 30-cinnamon-spices
# when: cinnamon
{CATALOG}  # in /usr/share/locale
/etc/skel/.local/share/locale/ar/LC_MESSAGES/  # made for these catalogs
/etc/skel/.local/share/locale/ar/  # made for these catalogs
# list: 30-defaults
# when: always
{SCHEMA}  # its values are in zz_caramos.gschema.override
# list: 30-greeter
# when: always
{GREETER}  # its values are defaults now
# list: 35-input-method
# when: always
{UNIT}  # in /usr/lib/systemd/system
# when: unnamed
{LOTUS}  # in /usr/libexec/caramos; only when nothing names this one
# list: 40-cinnamon-session
# when: cinnamon
{KEYS}  # in 01-caramos-shortcuts
# when: no-cinnamon
{CINNAMON_AUTOSTART}  # of no use without Cinnamon
# list: 40-xfce-defaults
# when: xfce
{DEFAULT_XML}  # a link; goes before xfce4-panel.xml
{PANEL}  # in /usr/share/caramos/xfce
{XFCE}/autostart/blueman.desktop  # in /usr/share/caramos/xfce
{CHANNELS}/  # made for these files
{XFCE}/xfce4/xfconf/  # made for these files
{XFCE}/xfce4/panel/  # made for these files
{XFCE}/xfce4/  # made for these files
{XFCE}/autostart/  # made for these files
# list: 50-menu
# when: unnamed
{BLUEMAN}  # in /usr/libexec/caramos; only when nothing names this one
# when: always
/usr/local/libexec/  # made for the two wrappers
"""

FILES = {
    FRAME: b"\x89PNG frame 2",
    CATALOG: b"catalog ar",
    SCHEMA: b"[org.cinnamon]\nold=true\n",
    GREETER: b"[Greeter]\ntheme-name=CaramOS\n",
    UNIT: b"[Service]\nExecStart=/usr/local/sbin/caramos-fcitx5-lotus-system-enable\n",
    LOTUS: b"#!/bin/sh\nexec fcitx5\n",
    KEYS: b"[org/cinnamon/desktop/keybindings]\n",
    CINNAMON_AUTOSTART: b"[Desktop Entry]\nHidden=true\n",
    PANEL: b"<channel name='xfce4-panel'/>\n",
    f"{XFCE}/autostart/blueman.desktop": f"[Desktop Entry]\nExec={BLUEMAN}\n".encode(),
    BLUEMAN: b"#!/bin/sh\nexec blueman-applet\n",
    GRUB: b'GRUB_DISTRIBUTOR="CaramOS"\n',
}
LINKS = {DEFAULT_XML: PANEL_LINK}
FOLDERS = [
    "/etc/skel/.local/share/locale/ar/LC_MESSAGES", "/etc/skel/.local/share/locale/ar", CHANNELS,
    f"{XFCE}/xfce4/xfconf", f"{XFCE}/xfce4/panel", f"{XFCE}/xfce4", f"{XFCE}/autostart", "/usr/local/libexec",
]

COMMON = {"caramos-settings-common": "installed", "caramos-branding": "installed"}
CINNAMON_ONLY = {**COMMON, "cinnamon": "installed", "caramos-settings-cinnamon": "installed"}
XFCE_ONLY = {**COMMON, "xfce4-session": "installed", "caramos-settings-xfce": "installed"}

# The fake dpkg-query: answers in dpkg's own words from a table, or runs the real one on a private admin folder.
FAKE_DPKG_QUERY = r'''#!/usr/bin/python3 -IS
import json, os, signal, sys
config = json.load(open(os.environ["FAKE_DPKG_QUERY"]))
with open(config["calls"], "a") as calls:
    calls.write(json.dumps({"argv": sys.argv[1:], "lc_all": os.environ.get("LC_ALL")}) + "\n")
args = [arg for arg in sys.argv[1:] if arg != "--"]
if "admindir" in config:
    os.execv(config["real"], [config["real"], "--admindir=" + config["admindir"], *sys.argv[1:]])
if args[0] == "-W":
    found = 0
    for package in args[2:]:
        if package in config["status"]:
            print(package + "\t" + config["status"][package])
        else:
            print("dpkg-query: no packages found matching " + package, file=sys.stderr)
            found = 1
    sys.exit(config.get("W_exit", found))
search = config.get("S", {})
if search.get("signal"):
    os.kill(os.getpid(), signal.SIGKILL)
if "raw" in search:
    sys.stdout.write(search["raw"]["stdout"])
    sys.stderr.write(search["raw"]["stderr"])
    sys.exit(search["raw"]["exit"])
if search.get("nothing"):
    sys.exit(search.get("exit", 0))
failures = 0
for arg in args[1:]:
    path = arg.rstrip("/")
    if path == search.get("forget"):
        continue
    found = 0
    for by, source, target in config.get("diversions", []):
        if path in (source, target):
            who = "local diversion" if by is None else "diversion by " + by
            print(who + " from: " + source)
            print(who + " to: " + target)
            found += 1
    if path in config.get("owners", {}):
        print(", ".join(config["owners"][path]) + ": " + path)
        found += 1
    if not found:
        print("dpkg-query: no path found matching pattern " + arg, file=sys.stderr)
        failures += 1
sys.exit(search.get("exit", 1 if failures else 0))
'''


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Cut(BaseException):
    """The power goes."""


class LeftoversCase(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="leftovers-"))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.root = self.folder / "root"
        self.root.mkdir()
        bin_dir = self.folder / "bin"
        bin_dir.mkdir()
        (bin_dir / "dpkg-query").write_text(FAKE_DPKG_QUERY, encoding="utf-8")
        (bin_dir / "dpkg-query").chmod(0o755)
        self.config_file = self.folder / "dpkg.json"
        self.calls_file = self.folder / "calls"
        self.config = {"calls": str(self.calls_file), "status": dict(CINNAMON_ONLY), "owners": {}, "diversions": [],
                       "S": {}}
        self.save()
        environ = mock.patch.dict(os.environ, {"PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}",
                                               "FAKE_DPKG_QUERY": str(self.config_file), "LC_ALL": "C.UTF-8"})
        environ.start()
        self.addCleanup(environ.stop)
        self.lines: list[str] = []
        self.install()

    def save(self) -> None:
        self.config_file.write_text(json.dumps(self.config), encoding="utf-8")

    def status(self, states: dict[str, str]) -> None:
        self.config["status"] = dict(states)
        self.save()

    def path(self, path: str) -> Path:
        return self.root / path.lstrip("/")

    def install(self, *, known: dict[str, list[str]] | None = None) -> None:
        """The computer of a 1.x CaramOS with both desktops' files, and caramos-settings-common's tables."""
        for path, data in FILES.items():
            self.path(path).parent.mkdir(parents=True, exist_ok=True)
            self.path(path).write_bytes(data)
        for path, target in LINKS.items():
            self.path(path).parent.mkdir(parents=True, exist_ok=True)
            self.path(path).symlink_to(target)
        for folder in FOLDERS:
            self.path(folder).mkdir(parents=True, exist_ok=True)
        rows = {path: [sha(data)] for path, data in FILES.items()}
        rows.update({path: [sha(target.encode())] for path, target in LINKS.items()})
        rows.update(known or {})
        self.tables(LIST, rows)

    def tables(self, listed: str, rows: dict[str, list[str]]) -> None:
        shipped = self.path(f"/{ADOPTION}")
        shipped.mkdir(parents=True, exist_ok=True)
        (shipped / "leftovers.txt").write_text(listed, encoding="utf-8")
        table = "# <target path> TAB <sha256> TAB <sources>\n" + "".join(
            f"{path}\t{checksum}\tiso:1.5.4-cinnamon\n" for path, sums in sorted(rows.items()) for checksum in sums)
        (shipped / "known-checksums.tsv").write_text(table, encoding="utf-8")

    def remove(self) -> leftovers.Result:
        return leftovers.remove(self.root, log=self.lines.append)

    def there(self, path: str) -> bool:
        return os.path.lexists(self.path(path))

    def tree(self) -> dict[str, str]:
        """Every path of the fake root, with what it is."""
        found = {}
        for folder, folders, files in os.walk(self.root):
            for name in folders + files:
                full = Path(folder, name)
                key = "/" + full.relative_to(self.root).as_posix()
                if full.is_symlink():
                    found[key] = "-> " + os.readlink(full)
                elif full.is_dir():
                    found[key] = "dir"
                else:
                    found[key] = sha(full.read_bytes())
        return found

    def calls(self) -> list[dict]:
        if not self.calls_file.exists():
            return []
        return [json.loads(line) for line in self.calls_file.read_text(encoding="utf-8").splitlines()]

    def kept(self, result: leftovers.Result) -> dict[str, str]:
        return dict(result.kept)


class ConditionTests(LeftoversCase):
    def test_the_three_conditions(self) -> None:
        # Listed, known, unowned: gone. /etc/default/grub is in the table and not in the list: it stays.
        self.status(XFCE_ONLY)
        result = self.remove()
        self.assertIn(SCHEMA, result.removed)
        self.assertFalse(self.there(SCHEMA))
        self.assertTrue(self.there(GRUB))
        self.assertNotIn(GRUB, result.removed + [path for path, _ in result.kept])

        # Each condition missing: kept, with its reason.
        for missing in ("listed", "known", "unowned"):
            with self.subTest(missing=missing):
                self.path(SCHEMA).write_bytes(FILES[SCHEMA])
                rows = {SCHEMA: [sha(FILES[SCHEMA])]}
                listed = f"# list: 30-defaults\n# when: always\n{SCHEMA}  # moved\n"
                self.config["owners"] = {}
                if missing == "listed":
                    listed = f"# list: 30-defaults\n# when: always\n{GRUB}  # moved\n"
                elif missing == "known":
                    rows = {SCHEMA: [sha(b"what the administrator wrote")]}
                else:
                    self.config["owners"] = {SCHEMA: ["caramos-settings-common"]}
                self.save()
                self.tables(listed, rows)
                result = self.remove()
                self.assertTrue(self.there(SCHEMA))
                self.assertEqual(result.removed, [])
                if missing == "listed":
                    self.assertEqual(result.kept, [(GRUB, leftovers.UNKNOWN_CONTENT)])
                elif missing == "known":
                    self.assertEqual(result.kept, [(SCHEMA, leftovers.UNKNOWN_CONTENT)])
                else:
                    self.assertEqual(result.kept, [(SCHEMA, "owned by caramos-settings-common")])
                self.assertTrue(any(SCHEMA in line or GRUB in line for line in self.lines), self.lines)

    def test_every_owner_is_asked_at_once_before_anything_goes(self) -> None:
        self.status(XFCE_ONLY)
        self.remove()
        calls = self.calls()
        searches = [call for call in calls if call["argv"][0] == "-S"]
        self.assertEqual(len(searches), 1, calls)
        self.assertEqual(searches[0]["lc_all"], "C")
        self.assertIn(f"{CHANNELS}/", searches[0]["argv"])
        self.assertIn(SCHEMA, searches[0]["argv"])

    def test_the_other_desktop_keeps_its_files(self) -> None:
        xfce_paths = [DEFAULT_XML, PANEL, f"{XFCE}/autostart/blueman.desktop", *FOLDERS[2:7]]
        cinnamon_paths = [CATALOG, KEYS, CINNAMON_AUTOSTART, *FOLDERS[:2]]
        for name, states, stays, goes in (
            # Both desktops, Cinnamon's settings package: the Xfce session keeps its panel, theme and login entries.
            ("both, cinnamon", {**CINNAMON_ONLY, "xfce4-session": "installed"}, xfce_paths, [KEYS, CATALOG]),
            # Both desktops, Xfce's settings package: Cinnamon keeps its keys, Start menu catalogs and login entries.
            ("both, xfce", {**XFCE_ONLY, "cinnamon": "installed"}, cinnamon_paths, xfce_paths),
            ("cinnamon", CINNAMON_ONLY, [CINNAMON_AUTOSTART], [*xfce_paths, KEYS, CATALOG]),
            ("xfce", XFCE_ONLY, [], [*xfce_paths, *cinnamon_paths]),
            # cinnamon removed, its settings left: not installed.
            ("xfce, cinnamon's config-files", {**XFCE_ONLY, "cinnamon": "config-files"}, [], cinnamon_paths),
            # A Cinnamon that dpkg did not finish still has its files.
            ("xfce, cinnamon half-configured", {**XFCE_ONLY, "cinnamon": "half-configured"},
             [KEYS, CINNAMON_AUTOSTART, CATALOG], []),
            # The settings package not configured yet is no settings package.
            ("both, settings-cinnamon unpacked", {**CINNAMON_ONLY, "caramos-settings-cinnamon": "unpacked",
                                                  "xfce4-session": "installed"}, [KEYS, CATALOG], []),
        ):
            with self.subTest(name):
                shutil.rmtree(self.root)
                self.root.mkdir()
                self.install()
                self.status(states)
                result = self.remove()
                for path in stays:
                    self.assertTrue(self.there(path), path)
                    if not path.endswith("/") and path not in FOLDERS:
                        self.assertIn(path, self.kept(result))
                for path in goes:
                    self.assertFalse(self.there(path), path)

    def test_nothing_without_the_common_packages(self) -> None:
        for states in ({**XFCE_ONLY, "caramos-branding": "unpacked"}, {"xfce4-session": "installed"}):
            with self.subTest(states=states):
                self.status(states)
                before = self.tree()
                result = self.remove()
                self.assertEqual(result.removed, [])
                self.assertEqual(self.tree(), before)

    def test_an_edited_login_screen_stays(self) -> None:
        # CaramOS Looks puts a clock or a message on the Xfce login screen into this file (1.6.0).
        self.status(XFCE_ONLY)
        self.path(GREETER).write_bytes(FILES[GREETER] + b"clock-format=%H:%M\n")
        result = self.remove()
        self.assertTrue(self.there(GREETER))
        self.assertEqual(self.kept(result)[GREETER], leftovers.UNKNOWN_CONTENT)
        self.assertIn(f"leftovers: kept {GREETER}: {leftovers.UNKNOWN_CONTENT}", self.lines)


class DpkgTests(LeftoversCase):
    def assert_nothing_deleted(self, before: dict[str, str]) -> None:
        with self.assertRaises(leftovers.LeftoversError):
            self.remove()
        self.assertEqual(self.tree(), before)

    def test_dpkg_cannot_answer_deletes_nothing(self) -> None:
        self.status(XFCE_ONLY)
        before = self.tree()
        for name, search in (("exit 2", {"exit": 2}), ("signal", {"signal": True}),
                             ("nothing at all", {"nothing": True}), ("nothing, exit 0", {"nothing": True, "exit": 0}),
                             ("silent about one", {"forget": PANEL}),
                             ("silent about a folder", {"forget": CHANNELS})):
            with self.subTest(name):
                self.config["S"] = search
                self.save()
                self.assert_nothing_deleted(before)

    def test_package_states_that_dpkg_cannot_tell(self) -> None:
        self.status(XFCE_ONLY)
        before = self.tree()
        self.config["W_exit"] = 2
        self.save()
        self.assert_nothing_deleted(before)

    def test_a_missing_list_of_files_is_no_answer(self) -> None:
        # dpkg cannot say what a package with a lost file list owns.
        self.status(XFCE_ONLY)
        before = self.tree()
        stderr = ("dpkg-query: warning: files list file for package 'xfce4-panel' missing; assuming package has no "
                  "files currently installed\n")
        argv_paths = [*FILES, *LINKS, *(f"{folder}/" for folder in FOLDERS)]
        stderr += "".join(f"dpkg-query: no path found matching pattern {path}\n" for path in argv_paths)
        self.config["S"] = {"raw": {"stdout": "", "stderr": stderr, "exit": 1}}
        self.save()
        self.assert_nothing_deleted(before)

    def test_the_answers_of_the_real_dpkg(self) -> None:
        # Lines in the words of dpkg-query 1.22.6 (Ubuntu 24.04), LC_ALL=C: a folder asked with a slash at its end is
        # answered without it; a diversion is told in two lines, also for the path behind "to:", which holds the file
        # of another package.
        self.status(XFCE_ONLY)
        asked = [path for path in [*FILES, *LINKS, *(f"{folder}/" for folder in FOLDERS)] if path != GRUB]
        named = {
            f"{CHANNELS}/": f"caramos-settings-xfce: {CHANNELS}\n",
            GREETER: f"diversion by caramos-settings-common from: {GREETER}\n"
                     f"diversion by caramos-settings-common to: {GREETER}.distrib\n",
            KEYS: f"local diversion from: {KEYS}\nlocal diversion to: {KEYS}.old\n",
            UNIT: f"local diversion from: /usr/lib/systemd/system/x.service\nlocal diversion to: {UNIT}\n",
            CATALOG: f"diversion by caramos-settings-cinnamon from: /usr/share/locale/ar/x.mo\n"
                     f"diversion by caramos-settings-cinnamon to: {CATALOG}\n",
            FRAME: f"plymouth-theme-a, plymouth-theme-b:amd64: {FRAME}\n",
        }
        stdout = "".join(named.get(path, "") for path in asked)
        stderr = "".join(f"dpkg-query: no path found matching pattern {path}\n" for path in asked if path not in named)
        self.config["S"] = {"raw": {"stdout": stdout, "stderr": stderr, "exit": 1}}
        self.save()
        result = self.remove()
        kept = self.kept(result)
        self.assertEqual(kept[CHANNELS], "owned by caramos-settings-xfce")
        self.assertTrue(self.there(CHANNELS))
        self.assertEqual(kept[FRAME], "owned by plymouth-theme-a, plymouth-theme-b:amd64")
        self.assertEqual(kept[UNIT], leftovers.DIVERTED_HERE)
        self.assertEqual(kept[CATALOG], leftovers.DIVERTED_HERE)
        for path in (GREETER, KEYS, SCHEMA, PANEL):  # "from:" alone: answered, no owner
            self.assertIn(path, result.removed)

    def test_the_real_dpkg_query(self) -> None:
        # The same with dpkg-query itself, on a private admin folder.
        real = shutil.which("dpkg-query", path="/usr/bin:/bin")
        if real is None:
            self.skipTest("no dpkg-query")
        admin = self.folder / "dpkg"
        (admin / "info").mkdir(parents=True)
        (admin / "updates").mkdir()
        status = ""
        for package, state in XFCE_ONLY.items():
            want = "install ok installed" if state == "installed" else f"install ok {state}"
            status += (f"Package: {package}\nStatus: {want}\nPriority: optional\nSection: misc\n"
                       f"Maintainer: CaramOS <caramos@example.org>\nArchitecture: all\nVersion: 1.7.0\n"
                       f"Description: a package\n\n")
        status += ("Package: cinnamon\nStatus: deinstall ok config-files\nPriority: optional\nSection: misc\n"
                   "Maintainer: Mint <mint@example.org>\nArchitecture: amd64\nVersion: 6.6.4\nConfig-Version: 6.6.4\n"
                   "Description: a desktop\n\n")
        (admin / "status").write_text(status, encoding="utf-8")
        for package in XFCE_ONLY:
            (admin / f"info/{package}.list").write_text("/.\n", encoding="utf-8")
        (admin / "info/caramos-settings-xfce.list").write_text(
            f"/.\n/etc\n/etc/xdg\n{XFCE}\n{XFCE}/xfce4\n{XFCE}/xfce4/xfconf\n{CHANNELS}\n", encoding="utf-8")
        (admin / "diversions").write_text(
            f"{GREETER}\n{GREETER}.distrib\ncaramos-settings-common\n"
            f"/usr/lib/systemd/system/x.service\n{UNIT}\n:\n", encoding="utf-8")
        self.config.update({"admindir": str(admin), "real": real})
        self.save()
        result = self.remove()
        kept = self.kept(result)
        self.assertEqual(kept[CHANNELS], "owned by caramos-settings-xfce")
        self.assertEqual(kept[UNIT], leftovers.DIVERTED_HERE)
        self.assertIn(GREETER, result.removed)
        self.assertIn(KEYS, result.removed)  # cinnamon with its settings left is not installed
        self.assertFalse(self.there(f"{XFCE}/xfce4/panel"))


class OrderTests(LeftoversCase):
    def test_links_first_and_as_text(self) -> None:
        self.status(XFCE_ONLY)
        removed = self.remove().removed
        self.assertLess(removed.index(DEFAULT_XML), removed.index(PANEL))

        # With an edited xfce4-panel.xml both stay: the link still has to lead there.
        shutil.rmtree(self.root)
        self.root.mkdir()
        self.install()
        self.path(PANEL).write_bytes(b"<channel name='xfce4-panel'><!-- mine --></channel>\n")
        result = self.remove()
        self.assertTrue(self.there(PANEL))
        self.assertTrue(self.there(DEFAULT_XML))
        self.assertEqual(os.readlink(self.path(DEFAULT_XML)), PANEL_LINK)
        self.assertIn(DEFAULT_XML, self.kept(result))

        # A link with another target is not CaramOS's: it stays, also when the file it leads to is CaramOS's.
        shutil.rmtree(self.root)
        self.root.mkdir()
        self.install()
        self.path(DEFAULT_XML).unlink()
        self.path(DEFAULT_XML).symlink_to("/home/teacher/panel.xml")
        result = self.remove()
        self.assertEqual(os.readlink(self.path(DEFAULT_XML)), "/home/teacher/panel.xml")
        self.assertEqual(self.kept(result)[DEFAULT_XML], leftovers.UNKNOWN_CONTENT)

        # A link is known by its text, never by the file it leads to.
        shutil.rmtree(self.root)
        self.root.mkdir()
        self.install(known={DEFAULT_XML: [sha(FILES[PANEL])]})
        self.path(DEFAULT_XML).unlink()
        self.path(DEFAULT_XML).symlink_to("/etc/elsewhere/xfce4-panel.xml")
        self.path("/etc/elsewhere").mkdir(parents=True)
        self.path("/etc/elsewhere/xfce4-panel.xml").write_bytes(FILES[PANEL])
        self.tables(LIST, {DEFAULT_XML: [sha(FILES[PANEL])], PANEL: [sha(FILES[PANEL])]})
        result = self.remove()
        self.assertTrue(self.there(DEFAULT_XML))

    def test_folders_last_and_only_empty(self) -> None:
        self.status(XFCE_ONLY)
        self.path(f"{XFCE}/autostart/teacher.desktop").write_text("[Desktop Entry]\n", encoding="utf-8")
        result = self.remove()
        folders = [path for path in result.removed if path in FOLDERS]
        self.assertEqual(result.removed[-len(folders):], folders)
        depths = [path.count("/") for path in folders]
        self.assertEqual(depths, sorted(depths, reverse=True))
        self.assertFalse(self.there(CHANNELS))
        self.assertFalse(self.there(f"{XFCE}/xfce4"))
        self.assertTrue(self.there(f"{XFCE}/autostart/teacher.desktop"))
        self.assertEqual(self.kept(result)[f"{XFCE}/autostart"], leftovers.NOT_EMPTY)

    def test_programs_that_are_still_named(self) -> None:
        # Both desktops with Cinnamon's package: the Xfce files stay, and blueman.desktop there names the wrapper.
        self.status({**CINNAMON_ONLY, "xfce4-session": "installed"})
        result = self.remove()
        self.assertTrue(self.there(BLUEMAN))
        self.assertIn("/etc/xdg/caramos-xfce/autostart/blueman.desktop", self.kept(result)[BLUEMAN])
        self.assertFalse(self.there(LOTUS))  # nothing names this one

        self.status(XFCE_ONLY)
        account = self.path("/home/teacher/.config/autostart")
        for place, write in (
            ("/etc/xdg", lambda: self.path("/etc/xdg/autostart/blueman.desktop")),
            ("/etc/systemd/system", lambda: self.path("/etc/systemd/system/blueman-applet.service")),
            ("an account", lambda: account / "blueman.desktop"),
        ):
            with self.subTest(place):
                shutil.rmtree(self.root)
                self.root.mkdir()
                self.install()
                (self.root / "etc/passwd").write_text("teacher:x:1000:1000::/home/teacher:/bin/bash\n",
                                                      encoding="utf-8")
                path = write()
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f"[Desktop Entry]\nExec={BLUEMAN} --quiet\n", encoding="utf-8")
                result = self.remove()
                self.assertTrue(self.there(BLUEMAN))
                self.assertTrue(self.there("/usr/local/libexec"))
                self.assertIn(BLUEMAN, self.kept(result))

        # A home that the passwd file does not name (a directory server's account) is looked at too.
        shutil.rmtree(self.root)
        self.root.mkdir()
        self.install()
        (self.root / "home/ldap-user/.config/autostart").mkdir(parents=True)
        (self.root / "home/ldap-user/.config/autostart/b.desktop").write_text(f"Exec={BLUEMAN}\n", encoding="utf-8")
        self.remove()
        self.assertTrue(self.there(BLUEMAN))

        # An autostart folder that cannot be read: an encrypted home whose owner is not logged in.
        shutil.rmtree(self.root)
        self.root.mkdir()
        self.install()
        (self.root / "etc").mkdir(exist_ok=True)
        (self.root / "etc/passwd").write_text("pupil:x:1001:1001::/home/pupil:/bin/bash\n", encoding="utf-8")
        self.path("/home/pupil").mkdir(parents=True)
        self.path("/home/pupil/.ecryptfs").symlink_to("/home/.ecryptfs/pupil/.ecryptfs")
        result = self.remove()
        self.assertTrue(self.there(BLUEMAN))
        self.assertEqual(self.kept(result)[BLUEMAN], leftovers.ACCOUNT_UNREADABLE)

        # A ~/.config that is a link is not followed: the program stays, as for a home that cannot be read.
        shutil.rmtree(self.root)
        self.root.mkdir()
        self.install()
        self.path("/home/pupil").mkdir(parents=True)
        self.path("/srv/dotfiles/autostart").mkdir(parents=True)
        self.path("/home/pupil/.config").symlink_to(self.path("/srv/dotfiles"))
        result = self.remove()
        self.assertEqual(self.kept(result)[BLUEMAN], leftovers.ACCOUNT_UNREADABLE)

        # A link in an autostart folder is not followed; nothing else names the wrapper: it goes, and its folder.
        shutil.rmtree(self.root)
        self.root.mkdir()
        self.install()
        self.path("/srv/b.desktop").parent.mkdir(parents=True)
        self.path("/srv/b.desktop").write_text(f"Exec={BLUEMAN}\n", encoding="utf-8")
        account.mkdir(parents=True)
        (account / "b.desktop").symlink_to(self.path("/srv/b.desktop"))
        (self.root / "etc/passwd").write_text("teacher:x:1000:1000::/home/teacher:/bin/bash\n", encoding="utf-8")
        result = self.remove()
        self.assertFalse(self.there(BLUEMAN))
        self.assertFalse(self.there("/usr/local/libexec"))
        removed = result.removed
        self.assertGreater(removed.index(BLUEMAN), removed.index(f"{XFCE}/autostart/blueman.desktop"))
        self.assertGreater(removed.index("/usr/local/libexec"), removed.index(BLUEMAN))
        self.assertTrue(self.there("/srv/b.desktop"))
        self.assertTrue((account / "b.desktop").is_symlink())

    def test_cut_anywhere(self) -> None:
        self.status(XFCE_ONLY)
        self.remove()
        end = self.tree()
        count = 0
        real_unlink, real_rmdir = os.unlink, os.rmdir
        while True:
            shutil.rmtree(self.root)
            self.root.mkdir()
            self.install()
            done = []

            def cut(real):
                def call(*args, **kwargs):
                    real(*args, **kwargs)
                    done.append(args[0])
                    if len(done) > count:
                        raise Cut()
                return call

            with mock.patch.object(leftovers.os, "unlink", cut(real_unlink)), \
                    mock.patch.object(leftovers.os, "rmdir", cut(real_rmdir)):
                try:
                    self.remove()
                    finished = True
                except Cut:
                    finished = False
            self.remove()
            self.assertEqual(self.tree(), end, f"cut after {count + 1} deletions")
            if finished:
                break
            count += 1
        self.assertGreater(count, 10)


class StrangePathTests(LeftoversCase):
    def test_a_path_that_became_a_folder_or_a_device_stays(self) -> None:
        self.status(XFCE_ONLY)
        self.path(SCHEMA).unlink()
        self.path(SCHEMA).mkdir()
        (self.path(SCHEMA) / "mine").write_text("x", encoding="utf-8")
        self.path(KEYS).unlink()
        os.mkfifo(self.path(KEYS))
        # A listed folder that is a file now.
        shutil.rmtree(self.path("/usr/local/libexec"))
        self.path("/usr/local/libexec").write_text("x", encoding="utf-8")
        result = self.remove()
        kept = self.kept(result)
        self.assertEqual(kept[SCHEMA], leftovers.NOT_A_FILE)
        self.assertEqual(kept[KEYS], leftovers.NOT_A_FILE)
        self.assertEqual(kept["/usr/local/libexec"], leftovers.NOT_A_FOLDER)
        self.assertTrue(self.path(SCHEMA).is_dir())
        self.assertTrue(stat.S_ISFIFO(os.lstat(self.path(KEYS)).st_mode))
        self.assertTrue(self.path("/usr/local/libexec").is_file())

    def test_outside_the_root_stays(self) -> None:
        self.status(XFCE_ONLY)
        outside = self.folder / "outside"
        shutil.copytree(self.path(XFCE), outside)
        shutil.rmtree(self.path(XFCE))
        self.path(XFCE).symlink_to(outside)
        before = {path.relative_to(outside).as_posix() for path in outside.rglob("*")}
        result = self.remove()
        self.assertEqual({path.relative_to(outside).as_posix() for path in outside.rglob("*")}, before)
        self.assertEqual(self.kept(result)[PANEL], leftovers.OUTSIDE)
        self.assertIn(SCHEMA, result.removed)


    def test_a_file_changed_after_its_checksum_stays(self) -> None:
        # A person or a program can put another file there, write to it or repoint a link between the look at the
        # content and the deletion: what is deleted must be what was looked at.
        self.status(XFCE_ONLY)
        look = leftovers._checksum

        def replaced(path: Path) -> None:
            new = path.with_name("new")
            new.write_bytes(b"mine\n")
            new.replace(path)

        def written(path: Path) -> None:
            before = path.stat()
            path.write_bytes(b"x" * before.st_size)
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))  # the same size and time: ctime still tells

        def repointed(path: Path) -> None:
            path.unlink()
            path.symlink_to("mine.xml")

        for path, change in ((SCHEMA, replaced), (SCHEMA, written), (DEFAULT_XML, repointed)):
            with self.subTest(path=path, change=change.__name__):
                shutil.rmtree(self.root)
                self.root.mkdir()
                self.install()

                def look_then_change(root_fd: int, asked: str) -> object:
                    found = look(root_fd, asked)
                    if asked == path:
                        change(self.path(path))
                    return found

                with mock.patch.object(leftovers, "_checksum", look_then_change):
                    result = self.remove()
                self.assertTrue(self.there(path))
                self.assertEqual(self.kept(result)[path], leftovers.CHANGED)
                self.assertNotIn(path, result.removed)

    def test_a_program_changed_while_the_homes_are_read_stays(self) -> None:
        self.status(XFCE_ONLY)
        scan = leftovers.named

        def scan_then_change(root: Path, programs: list[str]) -> dict[str, str | None]:
            found = scan(root, programs)
            self.path(LOTUS).write_bytes(b"#!/bin/sh\n# mine\n")
            return found

        with mock.patch.object(leftovers, "named", scan_then_change):
            result = self.remove()
        self.assertEqual(self.path(LOTUS).read_bytes(), b"#!/bin/sh\n# mine\n")
        self.assertEqual(self.kept(result)[LOTUS], leftovers.CHANGED)

    def test_the_search_for_names_opens_only_files(self) -> None:
        # A link in /etc/xdg can lead to a folder with devices, and opening some of them does something.
        elsewhere = self.path("/srv/elsewhere")
        elsewhere.mkdir(parents=True)
        os.mkfifo(elsewhere / "pipe")
        (elsewhere / "text").write_text(LOTUS, encoding="utf-8")
        self.path("/etc/xdg/elsewhere").symlink_to(elsewhere)
        opened = []
        real_open = os.open

        def noted(path: object, *args: object, **kwargs: object) -> int:
            opened.append(os.path.basename(os.fspath(path)))
            return real_open(path, *args, **kwargs)

        with mock.patch.object(leftovers.os, "open", noted):
            needed = leftovers.named(self.root, [LOTUS])
        self.assertEqual("named in /etc/xdg/elsewhere/text", needed[LOTUS])
        self.assertNotIn("pipe", opened)


class ListTests(LeftoversCase):
    def test_a_table_it_cannot_read_deletes_nothing(self) -> None:
        self.status(XFCE_ONLY)
        table = self.path(f"/{ADOPTION}") / "known-checksums.tsv"
        good = table.read_text(encoding="utf-8")
        for line in (SCHEMA, f"{SCHEMA}\t", f"{SCHEMA}\tabc\tiso", f"etc/a\t{sha(b'x')}\tiso", f"{SCHEMA} {sha(b'x')}"):
            with self.subTest(line=line):
                table.write_text(f"{good}{line}\n", encoding="utf-8")
                before = self.tree()
                with self.assertRaises(leftovers.LeftoversError):
                    self.remove()
                self.assertEqual(self.tree(), before)

    def test_a_list_it_cannot_read_deletes_nothing(self) -> None:
        self.status(XFCE_ONLY)
        for name, text in (
            ("a path before its condition", f"# list: 30-defaults\n{SCHEMA}  # moved\n"),
            ("an unknown word", f"# list: 30-defaults\n# when: sometimes\n{SCHEMA}  # moved\n"),
            ("without a list", f"# when: always\n{SCHEMA}  # moved\n"),
            ("a relative path", "# list: 30-defaults\n# when: always\netc/a  # moved\n"),
            ("a way up", "# list: 30-defaults\n# when: always\n/etc/../usr/a  # moved\n"),
            ("no reason", f"# list: 30-defaults\n# when: always\n{SCHEMA}\n"),
        ):
            with self.subTest(name):
                self.tables(text, {SCHEMA: [sha(FILES[SCHEMA])]})
                before = self.tree()
                with self.assertRaises(leftovers.LeftoversError):
                    self.remove()
                self.assertEqual(self.tree(), before)
        (self.path(f"/{ADOPTION}") / "leftovers.txt").unlink()
        with self.assertRaises(leftovers.LeftoversError):
            self.remove()


class AfterTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def boot_screen(self, name: str, built: bool) -> None:
        """The boot screen that is chosen, through the link of update-alternatives, and whether caramos-branding built the
        initrd with it."""

        themes = self.root / "usr/share/plymouth/themes"
        for each in ("caramos", "caramos-khe"):
            (themes / each).mkdir(parents=True, exist_ok=True)
            (themes / each / f"{each}.plymouth").touch()
        link, state = themes / "default.plymouth", self.root / leftovers.BOOT_FILES
        link.unlink(missing_ok=True)
        link.symlink_to(f"{name}/{name}.plymouth")
        state.parent.mkdir(parents=True, exist_ok=True)
        state.unlink(missing_ok=True)
        if built:
            state.write_text("sums\n", encoding="utf-8")

    def test_the_initrd_is_not_built_a_second_time(self) -> None:
        """caramos-branding built it minutes ago, and the old pictures are of a boot screen that is not in it."""

        result = leftovers.Result(removed=[FRAME], kept=[], lists={"20-boot"})
        for name, built, again in (("caramos-khe", True, False), ("caramos-khe", False, True), ("caramos", True, True)):
            with self.subTest(name=name, built=built):
                self.boot_screen(name, built)
                self.assertEqual(again, ["update-initramfs", "-u"] in self.run_after(result)[0])

    def run_after(self, result: leftovers.Result, failing: set[str] = frozenset()) -> tuple[list, list[str]]:
        context = MigrationContext()
        commands, lines = [], []

        def run_command(args, *, allow_fail=False, env=None):
            commands.append(list(args))
            self.assertTrue(allow_fail)
            if args[0] == "update-initramfs" and "missing" in failing:
                raise FileNotFoundError(2, "No such file or directory", "update-initramfs")
            return subprocess.CompletedProcess(args, 1 if args[0] in failing else 0, "", "error text\n")

        with mock.patch.object(context, "run_command", side_effect=run_command), \
                mock.patch.object(context, "log", side_effect=lines.append):
            leftovers.after(result, context=context, root=self.root)
        return commands, lines

    def test_the_commands_after(self) -> None:
        commands, _ = self.run_after(leftovers.Result(removed=[SCHEMA], kept=[], lists={"30-defaults"}))
        self.assertEqual(commands, [["glib-compile-schemas", "/usr/share/glib-2.0/schemas"],
                                    ["systemctl", "daemon-reload"]])
        commands, _ = self.run_after(leftovers.Result(removed=[FRAME], kept=[], lists={"20-boot"}))
        self.assertEqual(commands[-1], ["update-initramfs", "-u"])

    def test_a_boot_command_that_fails_is_one_line(self) -> None:
        result = leftovers.Result(removed=[FRAME], kept=[], lists={"20-boot"})
        commands, lines = self.run_after(result, {"glib-compile-schemas", "systemctl", "update-initramfs"})
        self.assertEqual(len(commands), 3)
        self.assertEqual(len(lines), 3, lines)
        commands, lines = self.run_after(result, {"missing"})
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("update-initramfs", lines[0])


if __name__ == "__main__":
    unittest.main()
