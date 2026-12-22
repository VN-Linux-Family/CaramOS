"""The defaults of the Cinnamon session (plan-phase-2d Task 6; TC-MS-07, the package's part of TC-DEF-05): login entries,
pinned apps, shortcuts, and what happens to them on a machine that has CaramOS 1.x. The values of
gschema/50-cinnamon.override are tested by test_defaults.py, with data/effective-defaults/50-cinnamon.tsv.

data/session-1.x/ holds what 1.x wrote where the package ships something else; the other login entries are the same.

A setting of an applet is decided by Cinnamon's js/ui/settings.js. `load_template`, `install`, `check_sanity` and
`upgrade` are its _loadTemplate, _doInstall, _checkSanity and _doUpgrade (Cinnamon 6.6.4), line by line.

As in test_defaults.py, every dconf command gets addresses where no bus is: `dconf update` tells the host's programs.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from fakepkg import composed_deb, failpoints, maintscripts
from harness import KILLED, UNATTENDED, FakeRoot, debs, ota_deb, require_tools
from realfiles import PRISTINE, apply_patch
from test_divert import copy_of
from test_user_steps import UID, USER, RunnerCase

PACKAGE_DIR = Path(__file__).resolve().parents[1]
REPOSITORY = PACKAGE_DIR.parents[1]
PACKAGE, COMMON = "caramos-settings-cinnamon", "caramos-settings-common"
PAYLOAD = PACKAGE_DIR / "payload" / PACKAGE
AREAS = PACKAGE_DIR / "debian" / f"{PACKAGE}.d"
OLD = PACKAGE_DIR / "tests/data/session-1.x"
OVERLAY = REPOSITORY / "config/includes.chroot"
STEP = PACKAGE_DIR / "payload" / COMMON / "usr/share/caramos/user-steps/0001-cinnamon-wallpaper-collection.py"

SESSIONS = ("/etc/xdg/xdg-cinnamon/autostart", "/etc/xdg/xdg-cinnamon2d/autostart")
ALARM, BLUEMAN = "org.gnome.Evolution-alarm-notify.desktop", "blueman.desktop"
KILLER, MINTUPDATE, PRINT = "cinnamon-killer-daemon.desktop", "mintupdate.desktop", "print-applet.desktop"
ENTRIES = (ALARM, BLUEMAN, KILLER, MINTUPDATE, PRINT)
MINTREPORT = "/etc/skel/.config/autostart/mintreport.desktop"
# What the migrations wrote, by the brief of the task: 20261010120100, 20261213170000 and 20261215210000.
SHA256_1X = {
    ALARM: "0fd587fd07d2c33b93e657a4d0f810bacd019833242008b62cb0f7aa22aaeb6d",
    BLUEMAN: "6d75a12899269ef5367ced99a6681f6e62b75ea49d3ee4721da0b4dbe6fa026d",
    KILLER: "af473877779ba0b11e335525782bebbe3d4085766ffc5d06d57b373e8afda29b",
    MINTUPDATE: "ee85a0d29321940112772a29fb63a91f632dc43b3f93afe8ffa8df592a5994d0",
    PRINT: "fa1847b3523ca2aa3badc5f843767d72164e591303d8622930244d618ed0710c",
    MINTREPORT: "acfeba10bdb5b7f4b38c3d6a6046d7edcebc2ea586210ce72d9c883a932d8975",
}
# What a 1.x machine has: its entries, and the migrations that its ledger names with their manifest.
FIRST, SECOND, THIRD = (
    "20261010120100_lighten_desktop_session",
    "20261213170000_hide_mint_update",
    "20261215210000_lighten_cinnamon_session",
)
STATES: dict[str, tuple[list[str], list[str]]] = {
    "1.5.4": ([f"{SESSIONS[0]}/{name}" for name in (ALARM, PRINT)], [FIRST]),
    "1.5.4.12": ([f"{SESSIONS[0]}/{name}" for name in (ALARM, PRINT, MINTUPDATE)], [FIRST, SECOND]),
    "20261215210000": (
        [f"{SESSIONS[0]}/{name}" for name in ENTRIES]
        + [f"{SESSIONS[1]}/{name}" for name in (BLUEMAN, KILLER)]
        + [MINTREPORT],
        [FIRST, SECOND, THIRD],
    ),
}
LATEST = "20261215210000"
# The files that stay deleted when a person deleted them: 40-session.preinst says why.
STAY_DELETED = [
    *(f"{SESSIONS[0]}/{name}" for name in (PRINT, MINTUPDATE, KILLER)), f"{SESSIONS[1]}/{KILLER}", MINTREPORT
]
COME_BACK = [f"{SESSIONS[0]}/{ALARM}", f"{SESSIONS[0]}/{BLUEMAN}", f"{SESSIONS[1]}/{BLUEMAN}"]
MIGRATIONS = "/usr/lib/python3/dist-packages/caramos_ota_update/migrations"
LEDGER, HANDOVER_DONE = "/var/lib/caramos-ota/migrations.json", "/var/lib/caramos/handover-done"
LIST = "/var/lib/caramos/session-deleted"

APPLETS = "/usr/share/cinnamon/applets"
WINDOW_LIST, SOUND = "grouped-window-list@cinnamon.org", "sound@cinnamon.org"
PINS = ["firefox.desktop", "nemo.desktop", "caramos-app-center.desktop", "cinnamon-settings.desktop"]
OVERLAY_SCHEMA = (
    REPOSITORY / "tools/build/adoption/forms"
    / f"{APPLETS}/{WINDOW_LIST}/settings-schema.json".strip("/").replace("/", "__") / "2c0ca9ce.patch"
)

SHORTCUTS = "/etc/dconf/db/local.d/01-caramos-shortcuts"
CUSTOM = "/org/cinnamon/desktop/keybindings/custom-keybindings"
DATABASE, FLAG = "etc/dconf/db/local", "var/lib/caramos-ota/dconf-update-pending"
# What dpkg and the adoption put next to a file.
BESIDE_RE = re.compile(r"\.(?:dpkg-(?:dist|new|old|tmp)|caramos-(?:adopt|new))$")
# More than any call here has commands: a sweep over kill_at that gets there has gone wrong.
SWEEP_END = 60


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def shipped(path: str) -> bytes:
    return (PAYLOAD / path.lstrip("/")).read_bytes()


def of_1x(path: str) -> bytes:
    """What 1.x wrote at that path."""
    old = OLD / Path(path).name
    return old.read_bytes() if old.exists() else shipped(path)


def keys_of(entry: bytes) -> dict[str, str]:
    """key -> value of a desktop entry's [Desktop Entry]."""
    group = entry.decode().split("[Desktop Entry]\n", 1)[1].split("\n[", 1)[0]
    return dict(line.split("=", 1) for line in group.splitlines() if "=" in line and not line.startswith("#"))


def groups_of(keyfile: str) -> dict[tuple[str, str], str]:
    """(group, key) -> value, as text."""
    found, group = {}, ""
    for line in keyfile.splitlines():
        if line.startswith("["):
            group = line.strip("[]")
        elif line and not line.startswith("#"):
            key, _, value = line.partition("=")
            found[group, key] = value
    return found


# --- Cinnamon's js/ui/settings.js --------------------------------------------------------------------------------


def load_template(schema: bytes, override: bytes | None) -> dict:
    """An object without "override-props" would replace the whole setting; one with it changes the named properties."""
    template = json.loads(schema)
    for key, change in json.loads(override or b"{}").items():
        if "override-props" in change:
            for prop, value in change.items():
                if prop != "override-props":
                    template[key][prop] = value
        else:
            template[key] = change
    return template


def install(template: dict) -> dict:
    """The settings file of a new account."""
    settings = copy.deepcopy(template)
    for props in settings.values():
        if "type" in props and "default" in props:
            props["value"] = props["default"]
    return settings


def check_sanity(value: object, setting: dict) -> bool:
    if setting["type"] in ("spinbutton", "scale"):
        return setting["min"] < value < setting["max"]
    if setting["type"] in ("combobox", "radiogroup"):
        return value in setting["options"].values()
    return True


def upgrade(settings: dict, template: dict) -> dict:
    """An account's settings file when the applet's files are other ones than last time."""
    result = copy.deepcopy(template)
    for key, props in result.items():
        if not ("type" in props and "default" in props):
            continue
        if "value" in settings.get(key, {}) and check_sanity(settings[key]["value"], props):
            props["value"] = settings[key]["value"]
        props.setdefault("value", props["default"])
    return result


def values(settings: dict) -> dict[str, object]:
    return {key: props["value"] for key, props in settings.items() if "value" in props}


def mint_schema(uuid: str) -> bytes:
    path = f"{APPLETS}/{uuid}/settings-schema.json"
    return next(item for item in PRISTINE if item.path == path).file.read_bytes()


def overlay_schema() -> bytes:
    """The window list's schema that the 1.x overlay wrote over Mint's."""
    schema = apply_patch(OVERLAY_SCHEMA, mint_schema(WINDOW_LIST))
    if schema is None:
        raise AssertionError(f"{OVERLAY_SCHEMA} does not apply to Mint's file")
    return schema


def ours(uuid: str) -> dict:
    return load_template(mint_schema(uuid), shipped(f"{APPLETS}/{uuid}/settings-override.json"))


# --- the files ---------------------------------------------------------------------------------------------------


class EntryTests(unittest.TestCase):
    def test_same_entries_in_both_sessions(self) -> None:
        first, second = (
            {path.name: path.read_bytes() for path in (PAYLOAD / folder.lstrip("/")).iterdir()} for folder in SESSIONS
        )
        self.assertEqual(sorted(first), sorted(ENTRIES))
        self.assertEqual(first, second)

    def test_contents_are_those_of_1x(self) -> None:
        # Only the folder of the two wrappers is another one, in the Exec line and in the comment.
        for name, known in SHA256_1X.items():
            path = name if name.startswith("/") else f"{SESSIONS[0]}/{name}"
            with self.subTest(name):
                self.assertEqual(sha256(of_1x(path)), known)
                text = shipped(path)
                old = text.replace(b"/usr/libexec/caramos/", b"/usr/local/libexec/")
                self.assertEqual(sha256(old), known)
                self.assertEqual(text != old, name in (ALARM, BLUEMAN))

    def test_hidden_or_started_through_a_wrapper(self) -> None:
        for name in ENTRIES:
            keys = keys_of(shipped(f"{SESSIONS[0]}/{name}"))
            with self.subTest(name):
                self.assertEqual(keys.get("Hidden"), None if name in (ALARM, BLUEMAN) else "true")
        report = keys_of(shipped(MINTREPORT))
        # The switch of Startup Applications, not Hidden: the entry is listed there and can be switched on.
        self.assertEqual((report["X-GNOME-Autostart-enabled"], report.get("Hidden")), ("false", None))

    def test_commands_exist(self) -> None:
        # The wrappers of plan-phase-2c Task 12.
        found = set()
        for name in ENTRIES:
            keys = keys_of(shipped(f"{SESSIONS[0]}/{name}"))
            if keys.get("Hidden") == "true":
                continue
            command = keys["Exec"].split()[0]
            program = PACKAGE_DIR / "payload" / COMMON / command.lstrip("/")
            with self.subTest(name, command=command):
                self.assertTrue(command.startswith("/usr/libexec/caramos/"))
                self.assertTrue(program.is_file() and program.stat().st_mode & 0o111)
            found.add(command)
        self.assertEqual(len(found), 2)


class AppletTests(unittest.TestCase):
    def assertOnlyChange(self, uuid: str, key: str, default: object) -> None:
        mint, merged = load_template(mint_schema(uuid), None), ours(uuid)
        self.assertEqual(merged[key], mint[key] | {"default": default})
        self.assertNotEqual(mint[key]["default"], default)
        self.assertEqual(merged | {key: None}, mint | {key: None})

    def test_pins_and_badges(self) -> None:
        self.assertOnlyChange(WINDOW_LIST, "pinned-apps", PINS)
        new = values(install(ours(WINDOW_LIST)))
        self.assertEqual(new["pinned-apps"], PINS)
        # The overlay's schema was one of an older Cinnamon, which had `number-display` in the place of these two.
        self.assertIs(new["enable-window-count-badges"], True)
        self.assertIs(new["enable-notification-badges"], True)
        self.assertNotIn("number-display", new)

    def test_right_with_the_overlay_schema_too(self) -> None:
        # Until the postinst has put Mint's schema back, or when a person edited 1.x's.
        schema = overlay_schema()
        override = shipped(f"{APPLETS}/{WINDOW_LIST}/settings-override.json")
        self.assertEqual(load_template(schema, override), load_template(schema, None))
        self.assertEqual(values(install(load_template(schema, override)))["pinned-apps"], PINS)

    def test_sound_menu_has_no_shortcut(self) -> None:
        self.assertOnlyChange(SOUND, "keyOpen", "::")

    def test_existing_accounts_keep_their_values(self) -> None:
        # Review Focus 4: an app that a person unpinned, a shortcut, a size.
        cases = {
            "Mint's schema": (WINDOW_LIST, mint_schema(WINDOW_LIST)),
            "the overlay's schema": (WINDOW_LIST, overlay_schema()),
            "sound": (SOUND, mint_schema(SOUND)),
        }
        own = {
            WINDOW_LIST: {"pinned-apps": ["org.gnome.Terminal.desktop", "nemo.desktop"], "thumbnail-size": 9,
                          "group-apps": False, "hover-peek-opacity": 40, "show-apps-order-hotkey": "<Super>o"},
            SOUND: {"keyOpen": "<Super>m", "truncatetext": 60, "showtrack": True},
        }
        for name, (uuid, schema) in cases.items():
            for chosen in (own[uuid], {}):
                with self.subTest(name, chosen=sorted(chosen)):
                    account = install(load_template(schema, None))
                    for key, value in chosen.items():
                        self.assertNotEqual(account[key]["value"], value)
                        account[key]["value"] = value
                    before, after = values(account), values(upgrade(account, ours(uuid)))
                    # A setting that the new schema does not have any more goes; nothing reads it.
                    self.assertLessEqual(before.keys() - after.keys(), {"number-display"})
                    self.assertEqual({key: after[key] for key in before.keys() & after.keys()},
                                     {key: before[key] for key in before.keys() & after.keys()})
        # Also pinning nothing at all, and no shortcut, are choices.
        account = install(load_template(mint_schema(WINDOW_LIST), None))
        account["pinned-apps"]["value"] = []
        self.assertEqual(upgrade(account, ours(WINDOW_LIST))["pinned-apps"]["value"], [])

    def test_values_at_the_limit(self) -> None:
        # Cinnamon refuses a number at its lowest or highest value whenever one of the two files changes; also at an
        # update of its own. These are all values that go back to the default, and nothing here can keep them.
        back = {}
        for uuid in (WINDOW_LIST, SOUND):
            template = ours(uuid)
            for key, props in template.items():
                if props["type"] in ("spinbutton", "scale"):
                    possible = range(props["min"], props["max"] + 1)
                elif props["type"] in ("combobox", "radiogroup"):
                    possible = props["options"].values()
                else:
                    continue
                for value in possible:
                    result = upgrade({key: props | {"value": value}}, template)[key]["value"]
                    if result != value:
                        back[key, value] = result
        self.assertEqual(back, {
            ("hover-peek-opacity", 0): 100,  # and 100 itself is the default
            ("show-apps-order-timeout", 100): 2500, ("show-apps-order-timeout", 10000): 2500,
            ("truncatetext", 5): 30, ("truncatetext", 512): 30,
        })


class DconfCase(unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        # In memory where that is possible: a computer is thousands of files.
        tmp = tempfile.TemporaryDirectory(
            prefix="caramos-session-", dir="/dev/shm" if os.access("/dev/shm", os.W_OK) else None
        )
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def dconf(self, *args: str, **more: str) -> str:
        require_tools("dconf")
        nowhere = f"unix:path={self.tmp}/no-bus"
        env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8", "HOME": str(self.tmp), "XDG_RUNTIME_DIR": str(self.tmp),
               "DBUS_SYSTEM_BUS_ADDRESS": nowhere, "DBUS_SESSION_BUS_ADDRESS": nowhere, **more}
        result = subprocess.run(["dconf", *args], env=env, capture_output=True, text=True, check=False)
        self.assertEqual((result.returncode, result.stderr), (0, ""), args)
        return result.stdout.strip()

    def in_force(self, database: Path) -> dict[str, dict[str, str]]:
        """The three shortcuts as an account without its own gets them from the compiled database."""
        profile = self.tmp / "profile"
        profile.write_text(f"file-db:{database}\n", encoding="utf-8")
        return {
            name: {
                key: self.dconf("read", f"{CUSTOM}/{name}/{key}", DCONF_PROFILE=str(profile))
                for key in ("name", "command", "binding")
            }
            for name in ("custom0", "custom1", "custom2")
        }


SHIPPED_SHORTCUTS = {
    "custom0": {"name": "'Flameshot'", "command": "'flameshot gui'", "binding": "['<Super><Shift>s']"},
    "custom1": {"name": "'Screenshot to clipboard'", "command": "'caramos-print-screen'", "binding": "['Print']"},
    "custom2": {"name": "'CopyQ'", "command": "'caramos-clipboard'", "binding": "['<Super>v']"},
}


class ShortcutTests(DconfCase):
    def compiled(self, files: dict[str, str]) -> dict[str, dict[str, str]]:
        folder = Path(tempfile.mkdtemp(dir=self.tmp))
        for name, text in files.items():
            (folder / name).write_text(text, encoding="utf-8")
        database = folder.with_suffix(".db")
        self.dconf("compile", str(database), str(folder))
        return self.in_force(database)

    def test_edited_1x_keyfile_still_wins(self) -> None:
        # Review Focus 3: dconf takes the last file name, so any other one in the folder comes after the package's.
        package = {Path(SHORTCUTS).name: shipped(SHORTCUTS).decode()}
        self.assertEqual(self.compiled(package), SHIPPED_SHORTCUTS)
        old = (OLD / "02-caramos-screenshot-keys").read_text(encoding="utf-8")
        edited = old.replace("'flameshot gui'", "'lab-screenshot'")
        self.assertNotEqual(edited, old)
        lab = f"[{CUSTOM.lstrip('/')}/custom0]\ncommand='lab-screenshot'\n"
        wanted = SHIPPED_SHORTCUTS | {"custom0": SHIPPED_SHORTCUTS["custom0"] | {"command": "'lab-screenshot'"}}
        for name, text in (("02-caramos-screenshot-keys", edited), ("10-lab", lab)):
            with self.subTest(name):
                self.assertEqual(self.compiled(package | {name: text}), wanted)

    def test_1x_keyfiles_change_nothing(self) -> None:
        # Between the installation and the handover, which deletes them, all three are there.
        files = {path.name: path.read_text(encoding="utf-8") for path in OLD.glob("0*")}
        self.assertEqual(sorted(files), ["02-caramos-screenshot-keys", "03-caramos-clipboard-key"])
        self.assertEqual(self.compiled(files), SHIPPED_SHORTCUTS)
        self.assertEqual(self.compiled(files | {Path(SHORTCUTS).name: shipped(SHORTCUTS).decode()}), SHIPPED_SHORTCUTS)

    def test_1x_keyfiles_are_the_known_ones(self) -> None:
        table = (PACKAGE_DIR / maintscripts.CHECKSUMS).read_text(encoding="utf-8").splitlines()
        known = {tuple(line.split("\t")[:2]) for line in table if not line.startswith("#")}
        for path in OLD.glob("0*"):
            self.assertIn((f"/etc/dconf/db/local.d/{path.name}", sha256(path.read_bytes())), known)


@unittest.skipUnless(OVERLAY.is_dir(), "phase 2e has deleted the overlay")
class OverlayTests(unittest.TestCase):
    """Nothing that the overlay sets for the Cinnamon session was forgotten."""

    def overlay(self, path: str) -> str:
        file = OVERLAY / path
        if not file.exists():
            self.skipTest(f"phase 2e has deleted {path}")
        return file.read_text(encoding="utf-8")

    def joined(self) -> dict[tuple[str, str], str]:
        fragments = sorted((PACKAGE_DIR / "gschema").glob("*.override"))
        return groups_of("\n".join(path.read_text(encoding="utf-8") for path in fragments))

    def test_theme_script_is_covered(self) -> None:
        # The script and its login entry are not shipped: each value that it sets is a default now.
        text = self.overlay("usr/bin/caramos-theme-apply")
        wallpaper = re.search(r"^WALLPAPER_URI='(.*)'$", text, re.MULTILINE)[1]
        joined = self.joined()
        mint = {
            ("org.nemo.desktop", "computer-icon-visible"): "false",
            ("org.nemo.desktop", "home-icon-visible"): "false",
            ("org.nemo.desktop", "network-icon-visible"): "false",
            ("org.cinnamon.desktop.wm.preferences", "button-layout"): ":minimize,maximize,close",
        }
        found = 0
        for line in text.splitlines():
            if not line.startswith("gsettings set "):
                continue
            schema, key, value = shlex.split(line.replace("$WALLPAPER_URI", wallpaper))[2:5]
            with self.subTest(schema=schema, key=key):
                ours_or_mints = joined.get((schema, key), mint.get((schema, key), "")).strip("'")
                self.assertEqual(ours_or_mints, value)
            found += 1
        self.assertEqual(found, text.count("gsettings set"))
        self.assertGreater(found, 10)

    def test_shortcuts_equal_the_overlay(self) -> None:
        overlay = {}
        for name in ("02-caramos-screenshot-keys", "03-caramos-clipboard-key"):
            overlay |= groups_of(self.overlay(f"etc/dconf/db/local.d/{name}"))
        self.assertEqual(groups_of(shipped(SHORTCUTS).decode()), overlay)
        self.assertEqual(len(overlay), 9)

    def test_panel_equals_the_overlay(self) -> None:
        # The last keyfile that names a key wins; the pinned apps are the applet's own setting now.
        overlay = {}
        for name in ("00-caramos-theme", "01-caramos-task17-panel"):
            overlay |= groups_of(self.overlay(f"etc/dconf/db/local.d/{name}"))
        joined = self.joined()
        mint = {"panels-enabled": "['1:0:bottom']", "panels-autohide": "['1:false']",
                "panel-zone-text-sizes": '\'[{"panelId": 1, "left":0.0, "center":0.0, "right":0.0}]\''}
        looked_at = 0
        for (group, key), value in overlay.items():
            if group != "org/cinnamon" or key in ("app-menu-icon-name", "system-icon"):  # the logo is 20-common's
                continue
            with self.subTest(key):
                self.assertEqual(joined.get(("org.cinnamon", key), mint.get(key)), value)
            looked_at += 1
        self.assertEqual(looked_at, 10)


# --- the step for accounts ---------------------------------------------------------------------------------------


class WallpaperCollectionTests(RunnerCase):
    """0001-cinnamon-wallpaper-collection: the collection that caramos-settings-cinnamon hides."""

    KEY = "/org/cinnamon/desktop/background/slideshow/image-source"
    LISTS = "usr/share/cinnamon-background-properties"
    MINT, OURS = (f"'xml:///usr/share/cinnamon-background-properties/{name}.xml'" for name in ("linuxmint", "caramos"))

    def setUp(self) -> None:
        super().setUp()
        shutil.copy2(STEP, self.steps / STEP.name)
        self.own_list = self.root / self.LISTS / "caramos.xml"
        self.own_list.parent.mkdir(parents=True)
        self.own_list.write_text("x", encoding="utf-8")
        self.write_accounts(baseline={"cinnamon": 0, "xfce": 0},
                            listed={str(UID): {"user": USER, "mode": "handover"}})
        self.handover_done()

    def after_login(self, user: dict[str, str], desktop: str = "cinnamon") -> dict[str, str]:
        self.dconf_values(user)
        self.login(desktop)
        return self.user_dconf()

    def test_hidden_collection_replaced(self) -> None:
        other = {"/org/cinnamon/desktop/background/picture-uri": "'file:///home/a/me.jpg'",
                 "/org/cinnamon/desktop/background/slideshow/slideshow-enabled": "true"}
        self.assertEqual(self.after_login({self.KEY: self.MINT, **other}), {self.KEY: self.OURS, **other})
        said = "wallpaper collection: Linux Mint's list is hidden, CaramOS's is chosen"
        self.assertIn(said, "\n".join(self.log_lines()))
        # Once: whoever chooses it again afterwards keeps it.
        self.assertEqual(self.after_login({self.KEY: self.MINT}), {self.KEY: self.MINT})

    def test_every_other_choice_stays(self) -> None:
        for value in (None, "''", self.OURS, "'directory:///home/a/Pictures'", "'directory:///usr/share/backgrounds'",
                      "'xml:///usr/share/cinnamon-background-properties/linuxmint-una.xml'"):
            with self.subTest(value):
                self.stamp_path.unlink(missing_ok=True)
                user = {} if value is None else {self.KEY: value}
                self.assertEqual(self.after_login(user), user)
                self.assertEqual(self.stamp().splitlines()[0], "cinnamon 1")

    def test_only_when_the_collection_is_hidden(self) -> None:
        # Without caramos-settings-cinnamon, and when Mint's list could not be hidden, the account's choice works.
        mint_list = self.own_list.with_name("linuxmint.xml")
        for there, missing in ((mint_list, None), (None, self.own_list)):
            with self.subTest(there=there and there.name, missing=missing and missing.name):
                self.stamp_path.unlink(missing_ok=True)
                self.own_list.write_text("x", encoding="utf-8")
                if there:
                    there.write_text("x", encoding="utf-8")
                if missing:
                    mint_list.unlink(missing_ok=True)
                    missing.unlink()
                self.assertEqual(self.after_login({self.KEY: self.MINT}), {self.KEY: self.MINT})

    def test_not_at_an_xfce_login(self) -> None:
        self.assertEqual(self.after_login({self.KEY: self.MINT}, "xfce"), {self.KEY: self.MINT})
        self.assertEqual(self.after_login({self.KEY: self.MINT}), {self.KEY: self.OURS})

    def test_the_lists_are_the_packages(self) -> None:
        hidden = (AREAS / "20-code.hide").read_text(encoding="utf-8")
        self.assertRegex(hidden, rf"(?m)^/{self.LISTS}/linuxmint\.xml ")
        self.assertTrue((PAYLOAD / self.LISTS / "caramos.xml").is_file())


# --- dpkg --------------------------------------------------------------------------------------------------------


class MachineCase(DconfCase):
    def machine(self, state: str | None = None, *, manifest: bool = True) -> FakeRoot:
        """Mint Cinnamon with caramos-ota, and with what CaramOS 1.x had written in that state."""
        base = Path(tempfile.mkdtemp(prefix="root-", dir=self.tmp))
        root = FakeRoot(base)
        self.addCleanup(root.close)
        root.mint()
        if state is not None:
            paths, migrations = STATES[state]
            for path in paths:
                root.write(path, of_1x(path))
            for path in OLD.glob("0*"):
                root.write(f"/etc/dconf/db/local.d/{path.name}", path.read_bytes())
            records = [
                {"id": name, "applied_at": "2026-12-16T08:00:00+07:00",
                 "source": f"{MIGRATIONS}/{name}/manifest.json" if manifest else "superseded-by-package"}
                for name in migrations
            ]
            # As caramos_ota_update/ledger.py writes it.
            root.write(LEDGER, json.dumps({"schema": 1, "applied_migrations": records}, indent=2) + "\n")
        return root

    def twin(self, root: FakeRoot) -> FakeRoot:
        """A second computer in the same state."""
        copy = copy_of(root.base, Path(tempfile.mkdtemp(prefix="twin-", dir=self.tmp)) / "root")
        self.addCleanup(copy.close)
        return copy

    def delete(self, root: FakeRoot, *paths: str) -> None:
        for path in paths:
            (root.base / path.lstrip("/")).unlink()

    def there(self, root: FakeRoot, paths: list[str]) -> list[str]:
        return [path for path in paths if (root.base / path.lstrip("/")).exists()]


class PackageTests(MachineCase):
    """The built package (`make test`)."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        found = {deb.name.split("_", 1)[0]: deb for deb in debs()}
        cls.deb, cls.common = found[PACKAGE], found[COMMON]

    def machine(self, state: str | None = None, *, manifest: bool = True) -> FakeRoot:
        root = super().machine(state, manifest=manifest)
        root.extract(ota_deb())
        return root

    def query(self, root: FakeRoot, *args: str) -> str:
        command = ["dpkg-query", f"--admindir={root.admindir}", *args]
        return subprocess.run(command, capture_output=True, text=True, check=True).stdout

    def next_version(self) -> Path:
        """One version later, with another content in every login entry."""
        tree = self.tmp / "next"
        subprocess.run(["dpkg-deb", "-R", str(self.deb), str(tree)], check=True)
        control = tree / "DEBIAN/control"
        text = control.read_text(encoding="utf-8")
        version = re.search(r"^Version: (.*)$", text, re.MULTILINE)[1]
        control.write_text(text.replace(f"Version: {version}", f"Version: {version}+next"), encoding="utf-8")
        for path in tree.glob("etc/**/*.desktop"):
            path.write_bytes(path.read_bytes() + b"# next\n")
        target = self.tmp / "next.deb"
        command = ["dpkg-deb", "--root-owner-group", "-Znone", "-b", str(tree), str(target)]
        subprocess.run(command, check=True, capture_output=True)
        return target

    def assertOurEntries(self, root: FakeRoot, but: str = "") -> None:
        for folder in SESSIONS:
            on_disk = root.base / folder.lstrip("/")
            self.assertTrue(on_disk.is_dir() and not on_disk.is_symlink(), folder)
            names = sorted(path.name for path in on_disk.iterdir() if f"{folder}/{path.name}" != f"{but}.dpkg-dist")
            self.assertEqual(names, sorted(ENTRIES))
            for name in ENTRIES:
                path = f"{folder}/{name}"
                self.assertFalse((on_disk / name).is_symlink(), path)
                self.assertEqual(self.query(root, "-S", path), f"{PACKAGE}: {path}\n")
                if path != but:
                    self.assertEqual((on_disk / name).read_bytes(), shipped(path), path)

    def test_ms07_existing_folders(self) -> None:
        for state, (paths, _) in STATES.items():
            with self.subTest(state):
                root = self.machine(state)
                result = root.install(*UNATTENDED, self.deb)
                self.assertEqual(root.status(PACKAGE), "ii")
                self.assertEqual(result.stderr, "")
                self.assertOurEntries(root)
                self.assertEqual(root.read(MINTREPORT).encode(), shipped(MINTREPORT))
                self.assertNotIn("kept user file", result.stdout)
                taken = re.findall(r"^adopt: took over (.*)$", result.stdout, re.MULTILINE)
                self.assertEqual(sorted(taken), sorted(paths))
                beside = [name for name in root.leftovers() if BESIDE_RE.search(name)]
                self.assertEqual(beside, [])
                self.assertFalse((root.base / LIST.lstrip("/")).exists())

    def test_ms07_edited_entry_stays(self) -> None:
        root = self.machine(LATEST)
        edited, content = f"{SESSIONS[0]}/{BLUEMAN}", of_1x(BLUEMAN) + b"# mine\n"
        root.write(edited, content)
        output = root.install(*UNATTENDED, self.deb).stdout
        self.assertEqual(root.status(PACKAGE), "ii")
        self.assertEqual(re.findall(r"^adopt: kept .*$", output, re.MULTILINE), [f"adopt: kept user file {edited}"])
        self.assertEqual(root.read(edited).encode(), content)
        self.assertOurEntries(root, but=edited)

    def test_ms07_no_link_where_a_folder_was(self) -> None:
        tree = self.tmp / "tree"
        subprocess.run(["dpkg-deb", "-R", str(self.deb), str(tree)], check=True)
        conffiles = (tree / "DEBIAN/conffiles").read_text(encoding="utf-8").split("\n")[:-1]
        self.assertLessEqual({SHORTCUTS, MINTREPORT} | {f"{folder}/{name}" for folder in SESSIONS for name in ENTRIES},
                             set(conffiles))
        for path in conffiles:
            on_disk = tree / path.lstrip("/")
            self.assertTrue(on_disk.is_file() and not on_disk.is_symlink(), path)
        for path in STATES[LATEST][0]:
            for parent in Path(path.lstrip("/")).parents:
                self.assertFalse((tree / parent).is_symlink(), parent)

    def test_new_system(self) -> None:
        root = self.machine()
        root.install(self.common, self.deb)
        self.assertOurEntries(root)
        self.assertEqual(root.read(MINTREPORT).encode(), shipped(MINTREPORT))
        for path in (SHORTCUTS, *(f"{APPLETS}/{uuid}/settings-override.json" for uuid in (WINDOW_LIST, SOUND))):
            self.assertEqual(root.read(path).encode(), shipped(path))
        for name in ("etc/skel/.config/cinnamon", "etc/skel/.config/autostart/flameshot.desktop",
                     "etc/xdg/autostart/caramos-theme.desktop", "usr/bin/caramos-theme-apply"):
            self.assertFalse((root.base / name).exists(), name)

    # --- what a person deleted ---------------------------------------------------------------------------------------

    def test_deleted_entries(self) -> None:
        root = self.machine(LATEST)
        self.delete(root, *STAY_DELETED, *COME_BACK)
        output = root.install(*UNATTENDED, self.deb).stdout
        self.assertEqual(self.there(root, STAY_DELETED), [])
        self.assertEqual(self.there(root, COME_BACK), COME_BACK)
        self.assertEqual(sorted(re.findall(r"^session: (.*) stays deleted$", output, re.MULTILINE)),
                         sorted(STAY_DELETED))
        self.assertFalse((root.base / LIST.lstrip("/")).exists())
        # dpkg takes them for deleted by a person from now on: at a reinstallation, and when their content changes.
        for deb in (self.deb, self.next_version()):
            output = root.install(*UNATTENDED, deb).stdout
            self.assertEqual(self.there(root, STAY_DELETED), [])
            self.assertEqual(self.there(root, COME_BACK), COME_BACK)
            self.assertNotIn("session: ", output)
        self.assertEqual(root.status(PACKAGE), "ii")
        # Whoever asks dpkg for the missing files gets them.
        root.install("--force-confmiss", str(self.deb))
        self.assertEqual(self.there(root, STAY_DELETED), STAY_DELETED)

    def test_one_deleted_entry(self) -> None:
        for path in STAY_DELETED:
            with self.subTest(path):
                root = self.machine(LATEST)
                self.delete(root, path)
                root.install(*UNATTENDED, self.deb)
                others = [other for other in STAY_DELETED + COME_BACK if other != path]
                self.assertEqual(self.there(root, [path, *others]), others)

    def test_missing_entries_that_nobody_deleted(self) -> None:
        paths = STAY_DELETED + COME_BACK
        # A system built from packages: the seed names no manifest. No ledger. A ledger that no program can read. The
        # handover, which deletes three of the files on a computer without Cinnamon.
        for name in ("seeded", "no ledger", "damaged ledger", "after the handover"):
            with self.subTest(name):
                root = self.machine(LATEST, manifest=name != "seeded")
                self.delete(root, *paths)
                if name == "no ledger":
                    self.delete(root, LEDGER)
                elif name == "damaged ledger":
                    root.write(LEDGER, b"\0\xff\n")
                elif name == "after the handover":
                    root.write(HANDOVER_DONE, "")
                root.install(*UNATTENDED, self.deb)
                self.assertEqual(self.there(root, paths), paths)

    # --- dconf -------------------------------------------------------------------------------------------------------

    def update(self, root: FakeRoot) -> None:
        """What caramos-ota's service does at the next start."""
        self.dconf("update", str(root.base / "etc/dconf/db"))
        (root.base / FLAG).unlink(missing_ok=True)

    def test_dconf_flag(self) -> None:
        root = self.machine()
        root.install(self.common, self.deb)
        self.assertEqual((root.base / FLAG).read_text(encoding="utf-8"), "dconf update\n")
        self.assertFalse((root.base / DATABASE).exists())
        self.update(root)
        self.assertEqual(self.in_force(root.base / DATABASE), SHIPPED_SHORTCUTS)
        root.purge(PACKAGE)
        # The database still has the three shortcuts, and local.d exists: the next start compiles it again.
        self.assertTrue((root.base / FLAG).exists())
        self.assertTrue((root.base / DATABASE).exists())
        self.update(root)
        self.assertEqual(self.in_force(root.base / DATABASE)["custom0"]["command"], "")
        control = self.tmp / "control"
        subprocess.run(["dpkg-deb", "-e", str(self.deb), str(control)], check=True)
        scripts = "\n".join((control / name).read_text(encoding="utf-8")
                            for name in ("preinst", "postinst", "prerm", "postrm"))
        code = re.sub(r"(?m)^\s*#.*$|echo 'dconf update'", "", scripts)
        self.assertEqual(re.findall(r"\bdconf\s+(?:update|compile)|gsettings\s+set", code), [])

    def test_purge_in_both_orders(self) -> None:
        # The compiled database and the flag go with the package that is purged last; an administrator's keyfile keeps
        # both. With and without a restart in between, which makes the database and takes the flag away.
        installed = self.machine()
        installed.install(self.common, self.deb)
        for order in ((PACKAGE, COMMON), (COMMON, PACKAGE)):
            for restarted in (True, False):
                for lab in (False, True):
                    with self.subTest(order=order, restarted=restarted, lab=lab):
                        root = self.twin(installed)
                        if lab:
                            root.write("/etc/dconf/db/local.d/10-lab", "[a]\nb=1\n")
                        if restarted:
                            self.update(root)
                        root.purge(order[0])
                        # Programs still read the profile or the keyfile of the other package.
                        self.assertEqual((root.base / DATABASE).exists(), restarted)
                        self.assertEqual((root.base / FLAG).exists(), order[0] == PACKAGE or not restarted)
                        root.purge(order[1])
                        self.assertEqual((root.base / DATABASE).exists(), restarted and lab)
                        self.assertEqual((root.base / FLAG).exists(), lab)
                        self.assertEqual((root.base / "etc/dconf").exists(), lab)
                        self.assertFalse((root.base / "var/lib/caramos/session-deleted").exists())

    def test_removed_then_purged(self) -> None:
        removed = self.machine()
        removed.install(self.common, self.deb)
        self.update(removed)
        self.assertEqual(removed.dpkg("--remove", PACKAGE, COMMON).returncode, 0)
        # A keyfile outlives the removal, like every configuration file.
        self.assertTrue((removed.base / SHORTCUTS.lstrip("/")).exists() and (removed.base / DATABASE).exists())
        for order in ((PACKAGE, COMMON), (COMMON, PACKAGE)):
            with self.subTest(order):
                root = self.twin(removed)
                for package in order:
                    root.purge(package)
                # Without a folder of a package that dpkg keeps in its list, an empty one can stay.
                self.assertEqual([path for path in (root.base / "etc/dconf").rglob("*") if not path.is_dir()], [])
                self.assertFalse((root.base / FLAG).exists())


class KillTests(MachineCase):
    """40-session.* with the real tools and libraries, without the package's patches: a power cut at every command."""

    def package(self) -> Path:
        table = (PACKAGE_DIR / maintscripts.CHECKSUMS).read_text(encoding="utf-8").splitlines()
        checksums: dict[str, list[str]] = {}
        for line in table:
            if not line.startswith("#"):
                path, known = line.split("\t")[:2]
                checksums.setdefault(path, []).append(known)
        files = {path: shipped(path) for path in (*STAY_DELETED, *COME_BACK, SHORTCUTS)}
        areas = {path.name: path.read_text(encoding="utf-8") for path in AREAS.glob("40-session.p*")}
        self.assertEqual(sorted(areas), ["40-session.postinst", "40-session.postrm", "40-session.preinst"])
        checksums = {path: known for path, known in checksums.items() if path in files}
        return failpoints(composed_deb(self.tmp, PACKAGE, files, areas=areas, checksums=checksums), self.tmp)

    def test_killed_anywhere(self) -> None:
        deb = self.package()
        gone, stay = STAY_DELETED[1:4], [STAY_DELETED[0], STAY_DELETED[4]]
        killed = 0
        for number in range(1, SWEEP_END):
            with self.subTest(kill_at=number):
                root = self.machine(LATEST)
                self.delete(root, *gone)
                result = root.dpkg(*UNATTENDED, "--install", str(deb), kill_at=number)
                if result.returncode == 0:
                    break
                self.assertEqual(result.returncode, KILLED, result.stderr)
                killed += 1
                # As apt goes on: first what can be configured, then the package once more.
                root.dpkg("--configure", "-a")
                root.install(*UNATTENDED, deb)
                self.assertEqual(root.status(PACKAGE), "ii")
                self.assertEqual(self.there(root, gone), [])
                for path in stay + COME_BACK:
                    self.assertEqual(root.read(path).encode(), shipped(path), path)
                self.assertFalse((root.base / LIST.lstrip("/")).exists())
                self.assertEqual([name for name in root.leftovers() if BESIDE_RE.search(name)], [])
        else:
            self.fail(f"the installation has more than {SWEEP_END} commands")
        self.assertGreater(killed, 10)

    def test_given_up(self) -> None:
        # The unpack fails, and the person purges the package: nothing of ours stays, the 1.x files do.
        deb = self.package()
        kept = [path for path in STATES[LATEST][0] if path not in STAY_DELETED]
        for point in ("unpack", "preinst"):
            with self.subTest(point):
                root = self.machine(LATEST)
                self.delete(root, *STAY_DELETED)
                self.assertNotEqual(root.dpkg(*UNATTENDED, "--install", str(deb), fail_at=point).returncode, 0)
                root.dpkg("--force-remove-reinstreq", "--purge", PACKAGE)
                self.assertEqual(self.there(root, STAY_DELETED), [])
                self.assertEqual([root.read(path).encode() for path in kept], [of_1x(path) for path in kept])
                self.assertFalse((root.base / "var/lib/caramos").exists())

    def test_made_again_by_a_person(self) -> None:
        # After a kill between the two scripts somebody puts an entry of their own there.
        root = self.machine(LATEST)
        mine = f"{SESSIONS[0]}/{PRINT}"
        self.delete(root, mine)
        root.write(LIST, f"{mine.lstrip('/')}\n")
        root.write(mine, "[Desktop Entry]\nExec=my-printer\n")
        output = root.install(*UNATTENDED, self.package()).stdout
        self.assertEqual(root.read(mine), "[Desktop Entry]\nExec=my-printer\n")
        self.assertNotIn("stays deleted", output)
        self.assertFalse((root.base / LIST.lstrip("/")).exists())


if __name__ == "__main__":
    unittest.main()
