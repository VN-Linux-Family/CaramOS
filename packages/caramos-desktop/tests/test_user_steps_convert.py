"""The runner's conversion mode (Task 11; design 4.3; Review Focus 5): save the person's settings, then reset them.

The accounts of a Linux Mint machine that becomes CaramOS are listed as `converted`. Each test logs such an account in
(main() with a root and a home of its own) and looks at what is left of the settings and at the saved copy. The fakes
keep dconf's values in a JSON file, as in test_user_steps.py, and can refuse, hang or kill the runner at a given call.
RealToolsTests does the same with dconf and xfconf themselves. The environment of a D-Bus session must be the test's own
from the start (env= of dbus-run-session): the services the session starts take theirs from it, and with the caller's
HOME they would write into the settings of whoever runs the tests.
"""

from __future__ import annotations

import errno
import fcntl
import hashlib
import json
import os
import shutil
import signal
import stat
import struct
import subprocess
import sys
import textwrap
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

import test_user_steps
from harness import require_tools
from test_user_steps import ID, LIBRARY, OLD_TIME, OTHER_ID, UID, USER

from caramos_user_steps import convert as convert_module
from caramos_user_steps import input_method
from caramos_user_steps import main as main_module
from caramos_user_steps import stamp as stamp_module
from caramos_user_steps.convert import default_keys

THIRD_ID = "11111111-2222-3333-4444-555555555555"

FAKE_DCONF = r'''#!/usr/bin/python3 -IS
import json, os, signal, sys, time
state, log = os.environ["FAKE_STATE"], os.environ["FAKE_LOG"]
profile = os.path.basename(os.environ.get("DCONF_PROFILE", ""))
saved = os.path.exists(os.environ["HOME"] + "/.local/share/caramos/before-caramos/info.json")
with open(log, "a") as stream:
    stream.write(json.dumps(["dconf"] + sys.argv[1:] + ["profile=" + profile, "saved" if saved else "not saved"]) + "\n")
try:
    with open(state) as stream:
        data = json.load(stream)
except FileNotFoundError:
    data = {}
user = data.setdefault("user", {})
command, args = sys.argv[1], sys.argv[2:]
if command == os.environ.get("FAKE_KILL_IN"):
    with open(log) as stream:
        calls = sum(json.loads(line)[1] == command for line in stream if '"dconf"' in line)
    if calls >= int(os.environ["FAKE_KILL_AT"]):
        os.kill(os.getppid(), signal.SIGKILL)
        sys.exit(1)
if command == os.environ.get("FAKE_FAIL_IN"):
    sys.stderr.write("error: no\n")
    sys.exit(1)
if command == "dump":
    values = dict(user) if profile == "user-only.dconf-profile" else {**data.get("system", {}), **user}
    groups = {}
    for path in sorted(values):
        folder, key = path.rsplit("/", 1)
        groups.setdefault(folder.strip("/") or "/", []).append(key + "=" + values[path])
    print("\n\n".join("[%s]\n%s" % (group, "\n".join(lines)) for group, lines in groups.items()))
elif command == "read":
    if args[0] in user:
        print(user[args[0]])
elif command == "load":
    assert args == ["/"] and profile == "user-only.dconf-profile", (args, profile)
    group, loaded = "", {}
    for line in sys.stdin:
        line = line.rstrip("\n")
        if line.startswith("["):
            group = "/" if line == "[/]" else "/" + line[1:-1] + "/"
        elif line:
            key, value = line.split("=", 1)
            loaded[group + key] = value
    if "invalid" in loaded.values():
        sys.exit(1)
    user.update(loaded)
    with open(state + ".new", "w") as stream:
        json.dump(data, stream)
    os.rename(state + ".new", state)
elif command == "reset":
    if args[-1] in os.environ.get("FAKE_LOCKED", "").split(","):
        sys.exit(1)
    if args[0] == "-f":
        assert args[1].startswith("/") and args[1].endswith("/"), args
        user = {path: value for path, value in user.items() if not path.startswith(args[1])}
    else:
        assert not args[0].endswith("/"), args
        user.pop(args[0], None)
    data["user"] = user
    with open(state + ".new", "w") as stream:
        json.dump(data, stream)
    os.rename(state + ".new", state)
else:
    sys.exit(1)
'''

FAKE_XFCONF = r'''#!/usr/bin/python3 -IS
import json, os, sys
with open(os.environ["FAKE_LOG"], "a") as stream:
    stream.write(json.dumps(["xfconf-query"] + sys.argv[1:]) + "\n")
channel = sys.argv[sys.argv.index("-c") + 1]
assert sys.argv[3:] == ["-p", "/", "-r", "-R"], sys.argv
if channel in os.environ.get("FAKE_LOCKED", "").split(","):
    sys.exit(1)
'''

FAKE_GSETTINGS = r'''#!/bin/sh
[ "$*" = "list-schemas --print-paths" ] || exit 1
cat "$FAKE_SCHEMAS"
'''

FAKE_DPKG_QUERY = r'''#!/bin/sh
case $1 in
  -W) printf 1.7.0-0caramos1 ;;
  -L) cat "$FAKE_LISTS"; echo "dpkg-query: package 'caramos-settings-xfce' is not installed" >&2; exit 1 ;;
  *) exit 2 ;;
esac
'''

# Fcitx 5 with Unikey and Pinyin, what the conversion makes of it, and what CaramOS gives a new account.
FCITX5_PROFILE = """[Groups/0]
Name=Default
Default Layout=us
DefaultIM=unikey

[Groups/0/Items/0]
Name=keyboard-us
Layout=

[Groups/0/Items/1]
Name=unikey
Layout=

[Groups/0/Items/2]
Name=pinyin
Layout=

[GroupOrder]
0=Default
"""
FCITX5_LOTUS = FCITX5_PROFILE.replace("unikey", "lotus")
SKEL = {name: (test_user_steps.COMMON / "etc/skel" / name).read_text(encoding="utf-8")
        for name in (".xinputrc", ".config/fcitx5/profile", ".config/fcitx5/config")}

SCHEMAS = """org.cinnamon /org/cinnamon/
org.cinnamon.desktop.interface /org/cinnamon/desktop/interface/
org.cinnamon.sounds /org/cinnamon/sounds/
org.gnome.gedit /org/gnome/gedit/
org.other /org/other/
"""
CUSTOM = "/org/cinnamon/desktop/keybindings/custom-keybindings/custom0/"

# What Mint's account holds. The first group has a CaramOS default, the second has none.
SHIPPED = {
    "/org/cinnamon/enabled-applets": "['panel1:left:0:menu@cinnamon.org:0']",
    "/org/cinnamon/desktop/interface/gtk-theme": "'Mint-Y'",
    "/org/cinnamon/desktop/interface/icon-theme": "'Mint-Y'",
    "/org/cinnamon/sounds/login-enabled": "true",
    CUSTOM + "binding": "['<Super>x']",
    # Of the panel that the applets above sit on: no CaramOS package has a value for these, Cinnamon's own applies.
    "/org/cinnamon/panels-enabled": "['1:0:top']",
    "/org/cinnamon/panels-autohide": "['1:true']",
    "/org/cinnamon/panel-zone-text-sizes": "'[{\"panelId\": 1, \"left\": 14}]'",
}
OWN = {
    "/org/cinnamon/next-applet-id": "12",
    "/org/gnome/gedit/font": "'Mono 14'",
    "/org/lab/policy": "'mine'",
    "/org/other/key": "'mine'",
    "/top": "2",
}


def tree(folder: Path) -> dict[str, tuple]:
    """Every entry of a folder: kind, rights, content."""
    result = {}
    for path in sorted([folder, *folder.rglob("*")]):
        info = path.lstat()
        content = os.readlink(path) if path.is_symlink() else (
            hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "")
        result[str(path.relative_to(folder))] = (stat.S_IFMT(info.st_mode), stat.S_IMODE(info.st_mode), content)
    return result


class ConvertCase(test_user_steps.RunnerCase):
    def setUp(self) -> None:
        super().setUp()
        for name, text in (("dconf", FAKE_DCONF), ("xfconf-query", FAKE_XFCONF), ("gsettings", FAKE_GSETTINGS),
                           ("dpkg-query", FAKE_DPKG_QUERY)):
            (self.bin / name).write_text(text, encoding="utf-8")
            (self.bin / name).chmod(0o755)
        self.environ["PATH"] = str(self.bin) + ":/usr/bin:/bin"
        self.environ["FAKE_SCHEMAS"] = str(self.tmp / "schemas")
        self.environ["FAKE_LISTS"] = str(self.tmp / "lists")
        (self.tmp / "schemas").write_text(SCHEMAS, encoding="utf-8")
        self.ship()
        self.add_step(3)
        self.add_step(4, "xfce")
        self.write_accounts(system="converted", listed={str(UID): {"user": USER, "mode": "converted"}})

    def fake_calls(self) -> list[list[str]]:
        """Without the reads, which change nothing: the runner asks IBus's settings what language the account types."""
        return [call for call in super().fake_calls() if call[:2] != ["dconf", "read"]]

    # --- what the packages ship -----------------------------------------------------------------------------------

    def system_file(self, relative: str, content: str) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def ship(self) -> None:
        schemas = "usr/share/glib-2.0/schemas/"
        self.system_file(schemas + "zz_caramos.gschema.override",
                         "# [org.other]\n[org.cinnamon]\nenabled-applets=['panel1:left:0:Cinnamenu@json:0', '[x]']\n\n"
                         "[org.cinnamon.desktop.interface:X-Cinnamon]\ngtk-theme='Cinnamon-Delight'\n"
                         "[org.cinnamon.desktop.interface]\nicon-theme = 'Tela'\n# key=1\n"
                         "[org.not.installed]\nkey=1\n")
        self.system_file(schemas + "zz_caramos-ota.gschema.override", "[org.cinnamon.sounds]\nlogin-enabled=false\n")
        self.system_file(schemas + "zy_other.gschema.override", "[org.other]\nkey='x'\n")
        local = "etc/dconf/db/local.d/"
        self.system_file(local + "any name", f"[{CUSTOM.strip('/')}]\nbinding=['<Super>v']\n")
        self.system_file(local + "10-lab", "[org/lab]\npolicy='lab'\n")
        self.system_file("usr/share/an.ini", "[org/lab]\npolicy=1\n")
        self.system_file(local + "locks/caramos", "/org/lab/policy\n")
        (self.tmp / "lists").write_text(
            "/.\n/etc\n/etc/dconf\n/etc/dconf/db\n/etc/dconf/db/local.d\n/etc/dconf/db/local.d/any name\n"
            "/etc/dconf/db/local.d/deleted-by-the-administrator\n/etc/dconf/db/local.d/locks\n"
            "/etc/dconf/db/local.d/locks/caramos\n/usr/share/an.ini\n", encoding="utf-8")
        channels = "usr/share/caramos/xfce/xfce4/xfconf/xfce-perchannel-xml/"
        for name in ("xfce4-panel.xml", "xsettings.xml", "never-used.xml"):
            self.system_file(channels + name, "<channel/>\n")
        for name, text in SKEL.items():
            self.system_file("etc/skel/" + name, text)

    # --- Mint's account ------------------------------------------------------------------------------------------

    def mint_account(self) -> None:
        self.dconf_values(user={**SHIPPED, **OWN}, system={"/org/lab/policy": "'lab'", "/org/lab/more": "1"})
        self.home_file(".config/dconf/user", "GVariant and more")
        self.home_file(".config/cinnamon/spices/menu@cinnamon.org/0.json", '{"pinned": ["a"]}')
        self.home_file(".config/cinnamon/spices/grouped-window-list@cinnamon.org/2.json", '{"pinned-apps": ["b"]}')
        self.home_file(".config/xfce4/panel/whiskermenu-1.rc", "favorites=a,b\n")
        self.home_file(".config/xfce4/panel/launcher-3/1.desktop", "[Desktop Entry]\n")
        (self.home / ".config/xfce4/panel/link").symlink_to("/etc/hostname")
        for name in ("xfce4-panel", "xsettings", "displays"):
            self.home_file(f".config/xfce4/xfconf/xfce-perchannel-xml/{name}.xml", f"<channel name='{name}'/>\n")
        self.home_file("Documents/thesis.odt", "years of work")
        self.home_file(".mozilla/firefox/x/prefs.js", "pref")

    @property
    def copies(self) -> Path:
        return self.home / ".local/share/caramos"

    @property
    def saved(self) -> Path:
        return self.copies / "before-caramos"

    def settings(self) -> dict:
        """All of the person's settings that a conversion may touch."""
        return {"dconf": self.user_dconf(), "config": tree(self.home / ".config")}

    def info(self) -> dict:
        return json.loads((self.saved / "info.json").read_text(encoding="utf-8"))

    def assert_whole_copy(self) -> None:
        """The finished copy of mint_account()."""
        saved = self.saved
        self.assertEqual({**SHIPPED, **OWN}, self.parsed_dump(saved / "dconf.ini"))
        self.assertEqual('{"pinned": ["a"]}', (saved / "spices/menu@cinnamon.org/0.json").read_text())
        self.assertEqual('{"pinned-apps": ["b"]}', (saved / "spices/grouped-window-list@cinnamon.org/2.json").read_text())
        self.assertEqual("favorites=a,b\n", (saved / "panel/whiskermenu-1.rc").read_text())
        self.assertEqual("[Desktop Entry]\n", (saved / "panel/launcher-3/1.desktop").read_text())
        self.assertEqual("/etc/hostname", os.readlink(saved / "panel/link"))
        self.assertEqual(["displays.xml", "xfce4-panel.xml", "xsettings.xml"],
                         sorted(os.listdir(saved / "xfconf")))
        self.assertEqual("<channel name='xsettings'/>\n", (saved / "xfconf/xsettings.xml").read_text())
        self.assertEqual("GVariant and more", (saved / "dconf-user").read_text())
        self.assertEqual(ID, self.info()["id"])

    def parsed_dump(self, path: Path) -> dict:
        values, group = {}, ""
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("["):
                group = "/" if line == "[/]" else f"/{line[1:-1]}/"
            elif line:
                key, value = line.split("=", 1)
                values[group + key] = value
        return values

    def assert_no_mint_welcome(self) -> None:
        """"Chào mừng bạn đến với Linux Mint" would open over CaramOS's welcome (seen on a converted Mint 22.3)."""
        self.assertTrue((self.home / ".linuxmint/mintwelcome/norun.flag").is_file())

    def assert_converted(self) -> None:
        self.assert_no_mint_welcome()
        self.assertEqual(OWN, self.user_dconf())
        self.assertFalse(os.path.lexists(self.home / ".config/cinnamon/spices"))
        self.assertFalse(os.path.lexists(self.home / ".config/xfce4/panel"))
        self.assertEqual(["displays.xml"], os.listdir(self.home / ".config/xfce4/xfconf/xfce-perchannel-xml"))
        self.assertEqual(f"cinnamon 3\nxfce 4\naccounts {ID}\n", self.stamp())

    def person_sets(self) -> dict[str, str]:
        """What the person does between two tries: a dconf value, one of an xfconf channel, of an applet and of a panel
        item. Returns the account's dconf values as they are now."""
        values = {**self.user_dconf(), "/org/cinnamon/desktop/interface/gtk-theme": "'Chosen'"}
        self.dconf_values(user=values)
        self.home_file(".config/xfce4/xfconf/xfce-perchannel-xml/xsettings.xml", "<channel name='chosen'/>\n")
        self.home_file(".config/cinnamon/spices/menu@cinnamon.org/0.json", '{"pinned": ["chosen"]}')
        self.home_file(".config/xfce4/panel/whiskermenu-1.rc", "favorites=chosen\n")
        return values

    def assert_copy_of_what_the_person_set(self, name: str, values: dict[str, str]) -> None:
        copy = self.copies / name
        self.assertEqual(values, self.parsed_dump(copy / "dconf.ini"))
        self.assertEqual("<channel name='chosen'/>\n", (copy / "xfconf/xsettings.xml").read_text())
        self.assertEqual('{"pinned": ["chosen"]}', (copy / "spices/menu@cinnamon.org/0.json").read_text())
        self.assertEqual("favorites=chosen\n", (copy / "panel/whiskermenu-1.rc").read_text())
        self.assertEqual(ID, json.loads((copy / "info.json").read_text())["id"])

    def resets(self) -> list[list[str]]:
        return [call for call in self.fake_calls() if "reset" in call or "-r" in call]


class PlacesTests(ConvertCase):
    """places(): what the rehearsal of caramos-convert holds against every path that a conversion changed."""

    OF_THE_PERSON = ("Documents/thesis.odt", "Pictures/a.jpg", "Desktop/list.txt", ".mozilla/firefox/x/logins.json",
                     ".config/google-chrome/Default/Login Data", ".thunderbird/x/Mail/Inbox", ".ssh/id_ed25519",
                     ".gnupg/private-keys-v1.d/a.key", ".local/share/keyrings/login.keyring", ".config/autostart/mine.desktop",
                     ".local/share/cinnamon/applets/mine@me/applet.js", ".profile", ".bashrc")

    def changed_by_a_login(self) -> list[Path]:
        def paths() -> dict[Path, tuple]:
            found = {}
            for path in self.home.rglob("*"):
                state = path.lstat()
                if not path.is_dir() or path.is_symlink():
                    found[path] = (state.st_ino, state.st_mtime_ns)
            return found

        before = paths()
        self.login()
        after = paths()
        return sorted(path for path in before.keys() | after.keys() if before.get(path) != after.get(path))

    def assert_inside(self, changed: list[Path], places: list[Path]) -> None:
        self.assertTrue(changed)
        for path in changed:
            self.assertTrue(any(path == place or path.is_relative_to(place) for place in places), path)

    def account(self) -> None:
        self.mint_account()
        for name in self.OF_THE_PERSON:
            self.home_file(name, "[Desktop Entry]\nType=Application\nExec=mine\n")
        self.system_file("etc/skel/.xinputrc", "run_im fcitx5\n")
        self.home_file(".xinputrc", "run_im ibus\n")
        self.home_file(".config/fcitx5/profile", "[Groups/0]\nName=Default\nDefaultIM=unikey\n\n[Groups/0/Items/0]\nName=unikey\n")
        self.home_file(".config/autostart/ibus.desktop", "[Desktop Entry]\nExec=ibus-daemon -drx\n")
        self.home_file(".config/caramos/mint-look", "x")

    def test_hold_all_that_a_conversion_changes(self) -> None:
        self.account()
        places = convert_module.places(self.session())
        changed = self.changed_by_a_login()
        self.assert_converted()
        self.assertIn(self.home / ".config/autostart/ibus.desktop", changed)
        self.assertIn(self.home / ".config/fcitx5/profile", changed)
        self.assert_inside(changed, places)

    def test_hold_what_an_own_input_method_needs(self) -> None:
        self.account()
        self.home_file(".xinputrc", "run_im uim\n")
        places = convert_module.places(self.session())
        changed = self.changed_by_a_login()
        self.assertIn(self.home / ".config/autostart/org.fcitx.Fcitx5.desktop", changed)
        self.assert_inside(changed, places)

    def test_nothing_of_the_person_is_in_them(self) -> None:
        self.account()
        places = convert_module.places(self.session())
        for name in (*self.OF_THE_PERSON, "", ".config", ".local", ".local/share", ".config/autostart"):
            path = self.home / name
            self.assertFalse(any(path == place or path.is_relative_to(place) for place in places), name)

    def test_follow_a_config_folder_that_is_a_link(self) -> None:
        self.account()
        (self.home / "dotfiles").mkdir()
        os.rename(self.home / ".config", self.home / "dotfiles/config")
        (self.home / ".config").symlink_to("dotfiles/config")
        places = convert_module.places(self.session())
        self.assert_inside(self.changed_by_a_login(), places)
        self.assertFalse(any((self.home / "dotfiles").is_relative_to(place) for place in places))


class ConversionTests(ConvertCase):
    def test_saves_then_applies(self) -> None:
        self.mint_account()
        self.login()
        self.assert_whole_copy()
        self.assert_converted()
        calls = [call for call in self.fake_calls() if call[0] == "dconf"]
        self.assertEqual(["dump", "/", "profile=user-only.dconf-profile", "not saved"], calls[0][1:])
        resets = [call for call in calls if call[1] == "reset"]
        self.assertTrue(resets)
        for call in resets:
            # Every reset came after the finished copy, and into the same database that was saved.
            self.assertEqual(["profile=user-only.dconf-profile", "saved"], call[-2:])
        info = self.info()
        self.assertEqual(("1.7.0-0caramos1", "cinnamon"), (info["version"], info["desktop"]))
        self.assertRegex(info["time"], r"^\d{4}-\d\d-\d\dT.*[+-]\d\d:\d\d$")
        self.assertIn("user-steps: converted", self.log_lines())
        self.assertEqual([], self.ran())

    def test_only_shipped_keys_reset(self) -> None:
        self.mint_account()
        self.login()
        # A key without a CaramOS default, a key of an override and of a keyfile that are not CaramOS's: all stay. The
        # key of the keyfile "any name", which a CaramOS package lists, is reset.
        self.assertEqual(OWN, self.user_dconf())
        self.assertNotIn(CUSTOM + "binding", self.user_dconf())
        self.assertEqual("<channel name='displays'/>\n",
                         (self.home / ".config/xfce4/xfconf/xfce-perchannel-xml/displays.xml").read_text())
        channels = [call[2] for call in self.fake_calls() if call[0] == "xfconf-query"]
        self.assertEqual(["xfce4-panel", "xsettings"], sorted(channels))

    def test_mints_welcome_never_stops_a_conversion(self) -> None:
        self.mint_account()
        self.home_file(".linuxmint", "a file in the place of the folder")
        self.login()
        self.assertEqual(f"cinnamon 3\nxfce 4\naccounts {ID}\n", self.stamp())
        self.assertEqual((self.home / ".linuxmint").read_text(), "a file in the place of the folder")

    def test_default_keys(self) -> None:
        with mock.patch.dict(os.environ, self.environ):
            keys = default_keys(self.root)
        self.assertEqual(sorted(SHIPPED), keys.dconf)
        self.assertEqual(["never-used", "xfce4-panel", "xsettings"], keys.channels)

    def test_no_defaults_found_changes_nothing(self) -> None:
        # Packages half there, gsettings or dpkg-query without an answer: never "converted" with nothing reset.
        self.mint_account()
        before = self.settings()
        for path in (self.tmp / "lists", self.tmp / "schemas",
                     self.root / "usr/share/glib-2.0/schemas/zz_caramos.gschema.override"):
            with self.subTest(path=path.name):
                content = path.read_text(encoding="utf-8")
                path.write_text("", encoding="utf-8")
                if path.suffix == ".override":
                    (path.parent / "zz_caramos-ota.gschema.override").unlink()
                self.stamp_path.unlink(missing_ok=True)
                self.login()
                self.assertEqual(before, self.settings())
                self.assertEqual(f"convert {ID} 1\n", self.stamp())
                path.write_text(content, encoding="utf-8")

    def test_one_call_per_folder(self) -> None:
        # A folder in which the person has only shipped keys is one call; a folder with one other key is not.
        shipped = {f"/org/cinnamon/theme/{folder}/key{number}": "1" for folder in "abc" for number in range(20)}
        text = "".join(f"[org/cinnamon/theme/{folder}]\n" + "".join(f"key{n}=2\n" for n in range(20)) for folder in "abc")
        self.system_file("etc/dconf/db/local.d/any name", text)
        self.dconf_values(user={**shipped, "/org/cinnamon/theme/c/own": "1", "/org/cinnamon/other": "1"})
        self.home_file(".config/dconf/user", "GVariant")
        self.login()
        self.assertEqual({"/org/cinnamon/theme/c/own": "1", "/org/cinnamon/other": "1"}, self.user_dconf())
        calls = [call[2:-2] for call in self.resets()]
        self.assertEqual([["-f", "/org/cinnamon/theme/a/"], ["-f", "/org/cinnamon/theme/b/"]],
                         [call for call in calls if call[0] == "-f"])
        self.assertEqual(22, len(calls))

    def test_only_shipped_values_never_resets_the_root(self) -> None:
        self.dconf_values(user=dict(SHIPPED))
        self.home_file(".config/dconf/user", "GVariant")
        self.login()
        self.assertEqual({}, self.user_dconf())
        self.assertNotIn(["-f", "/"], [call[2:-2] for call in self.resets()])

    def test_documents_untouched(self) -> None:
        self.mint_account()
        before = tree(self.home / "Documents"), tree(self.home / ".mozilla")
        self.login()
        self.assertEqual(before, (tree(self.home / "Documents"), tree(self.home / ".mozilla")))

    def look_account(self, desktop: str, **record: object) -> None:
        """A home kept from an earlier CaramOS, with a look of CaramOS Looks on the screen of this desktop."""
        self.mint_account()
        record = {"preset": "win", "variant": "dark", "restore": False, "modules": {"taskbar": {}}, **record}
        self.home_file(".config/caramos/look/active.json", json.dumps(record))
        if desktop == "xfce":
            self.home_file(".config/xfce4/xfconf/xfce-perchannel-xml/xsettings.xml",
                           '<?xml version="1.0"?>\n<channel name="xsettings" version="1.0">\n<property name="Net" '
                           'type="empty"><property name="ThemeName" type="string" value="caramos-look-b"/></property>\n'
                           '</channel>\n')
        else:
            self.dconf_values(user={**self.user_dconf(),
                                    "/org/cinnamon/enabled-extensions": "['a@b', 'caramos-look@caramos']"})

    def test_look_on_the_screen_stays(self) -> None:
        # Its panel, theme and stylesheet belong together: a reset would take away only some of it.
        for desktop in ("cinnamon", "xfce"):
            with self.subTest(desktop=desktop):
                self.look_account(desktop)
                before = self.settings()["dconf"], tree(self.home / ".config")
                self.login(desktop)
                after = tree(self.home / ".config")
                self.assertEqual(before, (self.user_dconf(), {name: after.get(name) for name in before[1]}))
                self.assertEqual([], self.resets())
                self.assertTrue((self.saved / "spices").is_dir())
                self.assertEqual(f"cinnamon 0\nxfce 0\naccounts {ID}\n", self.stamp())
                self.assertEqual([], self.ran())
                # The settings are as old as the home, so the steps bring them up to date.
                self.login(desktop)
                self.assertEqual({"cinnamon": ["0003"], "xfce": ["0003", "0004"]}[desktop],
                                 [name[:4] for name in self.ran()])
                shutil.rmtree(self.home)
                self.home.mkdir()
                self.stamp_path.unlink(missing_ok=True)
                self.calls.unlink()

    def test_look_and_steps_already_done(self) -> None:
        self.look_account("cinnamon")
        self.write_stamp(f"cinnamon 2\naccounts {OTHER_ID}\n")
        self.login()
        self.assertEqual(f"cinnamon 2\nxfce 0\naccounts {OTHER_ID}\naccounts {ID}\n", self.stamp())

    def test_given_up_with_a_look_on_the_screen(self) -> None:
        # Its settings are as old as its CaramOS, so every step since then runs, as after a conversion that worked.
        for case, desktop, change, expected in (
                ("cinnamon", "cinnamon", {}, "cinnamon 0\nxfce 0\n"),
                ("xfce", "xfce", {}, "cinnamon 0\nxfce 0\n"),
                ("dconf cannot say it", "cinnamon", {}, "cinnamon 0\nxfce 0\n"),
                ("CaramOS's own look", "cinnamon", {"restore": True}, "cinnamon 3\nxfce 4\n")):
            with self.subTest(case):
                self.look_account(desktop, **change)
                self.write_stamp(f"convert {ID} 3\n")
                if case == "dconf cannot say it":
                    self.environ["FAKE_FAIL_IN"] = "read"
                self.login(desktop)
                self.environ.pop("FAKE_FAIL_IN", None)
                self.assertEqual(f"{expected}accounts {ID}\nconvert {ID} 3\n", self.stamp())
                shutil.rmtree(self.home)
                self.home.mkdir()

    def test_look_that_is_not_on_the_screen(self) -> None:
        record = self.home / ".config/caramos/look/active.json"
        for name, desktop, change in (
                ("CaramOS's own look", "cinnamon", {"restore": True}),
                ("no look", "cinnamon", {"modules": None}),
                ("reset on Mint", "cinnamon", None),
                ("another theme since", "xfce", None),
                ("a look of the other desktop", "xfce", {})):
            with self.subTest(name):
                self.look_account("cinnamon" if name != "another theme since" else "xfce", **change or {})
                if name == "reset on Mint":
                    self.dconf_values(user={**SHIPPED, **OWN, "/org/cinnamon/enabled-extensions": "['x@y']"})
                if name == "another theme since":
                    self.home_file(".config/xfce4/xfconf/xfce-perchannel-xml/xsettings.xml",
                                   "<channel name='xsettings'/>\n")
                text = record.read_text(encoding="utf-8")
                self.login(desktop)
                self.assertNotIn("/org/cinnamon/enabled-applets", self.user_dconf())
                self.assertEqual(f"cinnamon 3\nxfce 4\naccounts {ID}\n", self.stamp())
                self.assertEqual(text, record.read_text(encoding="utf-8"))
                shutil.rmtree(self.home)
                self.home.mkdir()
                self.stamp_path.unlink(missing_ok=True)

    def test_both_desktops_stamped(self) -> None:
        for desktop in ("cinnamon", "xfce"):
            with self.subTest(desktop=desktop):
                self.stamp_path.unlink(missing_ok=True)
                self.login(desktop)
                self.assertEqual(f"cinnamon 3\nxfce 4\naccounts {ID}\n", self.stamp())
        self.assertEqual([], self.ran())

    def test_xfconfd_removes_its_file_first(self) -> None:
        with (self.bin / "xfconf-query").open("a", encoding="utf-8") as stream:
            stream.write('os.unlink(os.environ["HOME"] + "/.config/xfce4/xfconf/xfce-perchannel-xml/" + channel + ".xml")\n')
        self.mint_account()
        self.login("xfce")
        self.assert_whole_copy()
        self.assert_converted()

    def test_no_xfconf_on_cinnamon(self) -> None:
        # Cinnamon's edition has no xfconf-query. The account may still hold Xfce's channels: no xfconfd is there to
        # keep them in memory, so the files are all there is.
        (self.bin / "xfconf-query").unlink()
        self.environ["PATH"] = str(self.only_tools("dconf", "gsettings", "dpkg-query"))
        self.mint_account()
        self.login()
        self.assert_whole_copy()
        self.assert_converted()

    def only_tools(self, *names: str) -> Path:
        folder = self.tmp / "only"
        folder.mkdir()
        for name in names:
            (folder / name).symlink_to(self.bin / name)
        (folder / "cat").symlink_to("/bin/cat")
        return folder

    def test_account_that_never_logged_in(self) -> None:
        # TC-CONV-11: nothing to save, so no copy; it has the new defaults already. An empty folder is no setting.
        (self.home / ".config/dconf").mkdir(parents=True)
        self.login()
        self.assert_no_mint_welcome()
        self.assertEqual(f"cinnamon 3\nxfce 4\naccounts {ID}\n", self.stamp())
        self.assertEqual([], self.fake_calls())
        self.assertFalse(self.copies.joinpath("before-caramos").exists())

    def test_one_kind_of_setting_is_enough_for_a_copy(self) -> None:
        for relative in ("dconf/user", "cinnamon/spices/a/1.json", "xfce4/panel/a.rc",
                         "xfce4/xfconf/xfce-perchannel-xml/xsettings.xml"):
            with self.subTest(relative):
                self.stamp_path.unlink(missing_ok=True)
                shutil.rmtree(self.home / ".config", ignore_errors=True)
                shutil.rmtree(self.copies, ignore_errors=True)
                self.home_file(f".config/{relative}", "GVariant")
                self.login()
                self.assertEqual(ID, self.info()["id"])

    def test_copy_is_the_persons_own(self) -> None:
        self.mint_account()
        (self.home / ".config/xfce4/panel/whiskermenu-1.rc").chmod(0o666)
        (self.home / ".config/xfce4/panel/launcher-3").chmod(0o777)
        old = os.umask(0)
        try:
            self.login()
        finally:
            os.umask(old)
        for name, (kind, mode, _) in tree(self.saved).items():
            if kind != stat.S_IFLNK:
                self.assertEqual(0o700 if kind == stat.S_IFDIR else 0o600, mode, name)

    def test_save_is_synced_before_anything_is_reset(self) -> None:
        self.mint_account()
        events: list = []
        real_fsync, real_run = os.fsync, subprocess.run

        def fsync(descriptor: int) -> None:
            info = os.fstat(descriptor)
            events.append((info.st_dev, info.st_ino, self.saved.exists()))
            real_fsync(descriptor)

        def run(args, **kwargs):
            if args[1] == "reset" or args[0] == "xfconf-query":
                events.append("reset")
            return real_run(args, **kwargs)

        with mock.patch("os.fsync", fsync), mock.patch("subprocess.run", run):
            self.login()
        self.assert_whole_copy()
        synced = events[:events.index("reset")]
        inodes = {event[:2] for event in synced}
        for path in [self.saved, *self.saved.rglob("*")]:
            if not path.is_symlink():
                self.assertIn((path.stat().st_dev, path.stat().st_ino), inodes, path)
        # The folder the copy was renamed in, after the rename.
        base = self.copies.stat()
        self.assertIn((base.st_dev, base.st_ino, True), synced)

    def test_copy_found_again_is_synced_too(self) -> None:
        # The run that made it may have ended between the rename and the sync of the folder.
        self.mint_account()
        self.home_file(".local/share/caramos/before-caramos/info.json", json.dumps({"id": ID}))
        synced = []
        real_run = subprocess.run

        def run(args, **kwargs):
            if args[1] == "reset":
                self.assertIn(self.copies.stat().st_ino, synced)
            return real_run(args, **kwargs)

        with mock.patch("os.fsync", lambda descriptor: synced.append(os.fstat(descriptor).st_ino)), \
                mock.patch("subprocess.run", run):
            self.login()
        self.assertEqual(["info.json"], os.listdir(self.saved))
        self.assert_converted()


class FailureTests(ConvertCase):
    def test_failed_save_changes_nothing(self) -> None:
        self.mint_account()
        cases = {
            "dump refused": lambda: self.environ.update(FAKE_FAIL_IN="dump"),
            "unreadable applet settings": lambda: (
                self.home / ".config/cinnamon/spices/menu@cinnamon.org/0.json").chmod(0),
            "a file as target": lambda: (self.copies.rmdir(), self.copies.write_text("x")),
        }
        for name, prepare in cases.items():
            with self.subTest(name):
                before = self.settings()
                prepare()
                if name.startswith("unreadable"):
                    if os.access(self.home / ".config/cinnamon/spices/menu@cinnamon.org/0.json", os.R_OK):
                        continue
                    self.assertRaises(PermissionError, self.settings)
                self.stamp_path.unlink(missing_ok=True)
                self.login()
                self.environ.pop("FAKE_FAIL_IN", None)
                (self.home / ".config/cinnamon/spices/menu@cinnamon.org/0.json").chmod(
                    before["config"]["cinnamon/spices/menu@cinnamon.org/0.json"][1])
                self.assertEqual(before, self.settings())
                self.assertEqual([], self.resets())
                self.assertFalse(self.saved.exists())
                self.assertEqual(f"convert {ID} 1\n", self.stamp())
                self.assertTrue(any("conversion failed (try 1 of 3)" in line for line in self.log_lines()))
        self.copies.unlink()
        self.login()
        self.assert_whole_copy()
        self.assert_converted()

    def test_damaged_database_is_not_an_empty_one(self) -> None:
        # `dconf dump` prints nothing and exits 0 when it cannot read the database (checked with dconf 0.40).
        self.dconf_values(user={})
        database = self.home_file(".config/dconf/user", "garbage")
        self.login()
        self.assertFalse(self.saved.exists())
        self.assertEqual(f"convert {ID} 1\n", self.stamp())
        database.write_text("GVariant", encoding="utf-8")
        database.chmod(0)
        if not os.access(database, os.R_OK):
            self.login()
            self.assertFalse(self.saved.exists())
        database.chmod(0o600)
        database.write_text("", encoding="utf-8")
        self.login()
        self.assertTrue(self.saved.exists())

    def test_database_damaged_after_the_save(self) -> None:
        # The copy is there, but what is left to reset cannot be read: never "converted" with nothing reset.
        self.mint_account()
        self.home_file(".local/share/caramos/before-caramos/info.json", json.dumps({"id": ID}))
        database = self.home_file(".config/dconf/user", "garbage")
        self.dconf_values(user={})
        self.login()
        self.assertEqual(f"convert {ID} 1\n", self.stamp())
        self.assertTrue((self.home / ".config/cinnamon/spices").is_dir())
        database.write_text("GVariant", encoding="utf-8")
        self.dconf_values(user={**SHIPPED, **OWN})
        self.login()
        self.assert_converted()

    def test_second_run_keeps_first_backup(self) -> None:
        # Review Focus 5: killed after half the resets.
        self.mint_account()
        self.environ.update(FAKE_KILL_IN="reset", FAKE_KILL_AT="3")
        self.kill_in_login()
        self.assert_whole_copy()
        left = self.user_dconf()
        self.assertTrue(set(OWN) < set(left) < {*SHIPPED, *OWN}, left)
        self.assertEqual(f"convert {ID} 1\n", self.stamp())
        for path in [self.saved, *self.saved.rglob("*")]:
            os.utime(path, (OLD_TIME, OLD_TIME), follow_symlinks=False)
        before = {path: path.lstat().st_mtime for path in self.saved.rglob("*")}, tree(self.saved)
        del self.environ["FAKE_KILL_IN"]
        self.login()
        self.assert_converted()
        self.assertEqual(before, ({path: path.lstat().st_mtime for path in self.saved.rglob("*")}, tree(self.saved)))
        self.assertEqual(["before-caramos"], os.listdir(self.copies))

    def kill_in_login(self) -> None:
        """A login whose runner is killed by a fake command."""
        pid = os.fork()
        if pid == 0:
            try:
                main_module.main(["cinnamon"], root=self.root, environ=self.environ)
            finally:
                os._exit(0)
        self.assertEqual(-signal.SIGKILL, os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]))

    def test_backup_of_another_conversion(self) -> None:
        self.mint_account()
        old = self.saved
        for ident, name in ((OTHER_ID, OTHER_ID), (OTHER_ID, OTHER_ID + ".1"), (OTHER_ID, OTHER_ID + ".2"),
                            (None, "old"), ("../../../Documents", "old.1")):
            with self.subTest(name=name):
                if old.exists():
                    shutil.rmtree(old)
                info = "cut" if ident is None else json.dumps({"id": ident})
                self.home_file(".local/share/caramos/before-caramos/info.json", info)
                self.home_file(".local/share/caramos/before-caramos/dconf.ini", f"[of]\nbefore='{name}'\n")
                for path in (old / "info.json", old / "dconf.ini", old):
                    os.utime(path, (OLD_TIME, OLD_TIME))
                before = tree(old)
                self.mint_values_again()
                self.stamp_path.unlink(missing_ok=True)
                self.login()
                self.assertEqual(before, tree(self.copies / f"before-caramos.{name}"))
                self.assert_whole_copy()
                self.assert_converted()

    def mint_values_again(self) -> None:
        shutil.rmtree(self.home / ".config", ignore_errors=True)
        self.mint_account()

    def test_refused_reset_is_tried_again(self) -> None:
        # The other keys are reset all the same; the folders stay until every reset has worked.
        spices = self.home / ".config/cinnamon/spices"
        channel = self.home / ".config/xfce4/xfconf/xfce-perchannel-xml/xsettings.xml"
        for refused in ("/org/cinnamon/desktop/", "xsettings"):
            with self.subTest(refused=refused):
                self.mint_values_again()
                self.stamp_path.unlink(missing_ok=True)
                self.environ["FAKE_LOCKED"] = refused
                self.login()
                self.assertNotIn("/org/cinnamon/enabled-applets", self.user_dconf())
                self.assertEqual(refused == "xsettings", channel.exists())
                self.assertEqual(refused != "xsettings", "/org/cinnamon/desktop/interface/gtk-theme" in self.user_dconf())
                self.assertTrue(spices.is_dir())
                self.assertTrue(any("refused" in line and refused in line for line in self.log_lines()))
                self.assertEqual(f"convert {ID} 1\n", self.stamp())
                del self.environ["FAKE_LOCKED"]
                self.login()
                self.assert_whole_copy()
                self.assert_converted()

    def test_set_between_two_tries(self) -> None:
        # Each try that finds something new keeps it before it resets anything; the first copy stays byte for byte.
        self.mint_account()
        self.environ["FAKE_LOCKED"] = "/org/cinnamon/sounds/login-enabled"
        self.login()
        self.assert_whole_copy()
        first = tree(self.saved)
        values = self.person_sets()
        calls = len(self.fake_calls())
        kept = []
        real_run = subprocess.run

        def run(args, **kwargs):
            if args[1] == "reset" or args[0] == "xfconf-query":
                kept.append((self.copies / f"before-caramos.{ID}/info.json").exists())
            return real_run(args, **kwargs)

        with mock.patch("subprocess.run", run):
            self.login()
        self.assertTrue(kept and all(kept), kept)
        self.assertGreater(len(self.fake_calls()), calls)
        self.assert_copy_of_what_the_person_set(f"before-caramos.{ID}", values)
        self.assertTrue(any(f"before-caramos.{ID}" in line for line in self.log_lines()))
        # The third and last try, with one more value: a second copy more, and no further one can follow.
        self.dconf_values(user={**self.user_dconf(), "/org/cinnamon/desktop/interface/icon-theme": "'Third'"})
        self.login()
        self.assertEqual("'Third'", self.parsed_dump(self.copies / f"before-caramos.{ID}.1/dconf.ini")[
            "/org/cinnamon/desktop/interface/icon-theme"])
        self.person_sets()
        before = self.settings()
        self.login()
        self.assertEqual(before, self.settings())
        self.assertEqual(["before-caramos", f"before-caramos.{ID}", f"before-caramos.{ID}.1"],
                         sorted(os.listdir(self.copies)))
        self.assertEqual(first, tree(self.saved))
        self.assertEqual(ID, (self.stamp() or "").split("accounts ")[1].split("\n")[0])

    def test_second_save_that_fails_resets_nothing(self) -> None:
        self.mint_account()
        self.environ["FAKE_LOCKED"] = "/org/cinnamon/sounds/login-enabled"
        self.login()
        first = tree(self.saved)
        self.person_sets()
        before = self.settings()
        calls = len(self.resets())
        self.environ["FAKE_FAIL_IN"] = "dump"
        self.login()
        self.assertEqual((before, calls), (self.settings(), len(self.resets())))
        self.assertEqual(["before-caramos"], os.listdir(self.copies))
        self.assertEqual(first, tree(self.saved))

    def test_account_that_cannot_be_finished_is_not_touched(self) -> None:
        # A program once run with sudo leaves a folder that the person cannot write in.
        config = self.home / ".config"
        for relative in ("dconf", "cinnamon", "cinnamon/spices", "cinnamon/spices/menu@cinnamon.org", "xfce4",
                         "xfce4/panel/launcher-3", "xfce4/xfconf/xfce-perchannel-xml"):
            with self.subTest(relative):
                self.mint_values_again()
                self.stamp_path.unlink(missing_ok=True)
                (config / relative).chmod(0o555)
                if os.access(config / relative, os.W_OK):
                    self.skipTest("this account may write everywhere")
                for number in range(1, 5):
                    self.person_sets_theme(f"'Theme{number}'")
                    before = self.settings()
                    self.login()
                    self.assertEqual(before, self.settings())
                self.assertEqual([], self.resets())
                self.assertFalse(self.copies.exists() and os.listdir(self.copies))
                self.assertIn(f"accounts {ID}\nconvert {ID} 3\n", self.stamp() or "")
                self.assertTrue(any(str(config / relative) in line for line in self.log_lines()))
                (config / relative).chmod(0o755)

    def locked(self, path: Path, flag: int):
        """As after `chattr +i` (0x10) or `+a` (0x20), which take root to set: the answer of the file system is made up."""
        inode, real_ioctl = path.stat().st_ino, fcntl.ioctl

        def ioctl(descriptor, request, *args):
            if request != stamp_module.FS_IOC_GETFLAGS:
                return real_ioctl(descriptor, request, *args)
            # 0x80000: a flag that every file of ext4 has (extents).
            return struct.pack("ii", 0x80000 | (flag if os.fstat(descriptor).st_ino == inode else 0), 0)

        return mock.patch("fcntl.ioctl", ioctl)

    def test_locked_file_of_the_input_method(self) -> None:
        # Lotus takes over at the very end, so what it needs is asked for before the first reset too.
        self.mint_account()
        file = self.home_file(".xinputrc", "run_im ibus\n")
        before = self.user_dconf()
        with self.locked(file, 0x10):
            self.login()
        self.assertEqual((before, []), (self.user_dconf(), self.resets()))
        self.assertFalse(self.saved.exists())
        self.assertTrue(any(f"{file} is locked" in line for line in self.log_lines()))
        self.login()
        self.assert_converted()

    def test_locked_file_is_found_before_anything_is_reset(self) -> None:
        config = self.home / ".config"
        for relative, flag in (("dconf/user", 0x10), ("xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml", 0x10),
                               ("cinnamon/spices/menu@cinnamon.org/0.json", 0x20), ("cinnamon/spices", 0x20),
                               ("xfce4/panel/launcher-3", 0x10), ("cinnamon", 0x20)):
            with self.subTest(relative):
                self.mint_values_again()
                self.stamp_path.unlink(missing_ok=True)
                before, calls = self.settings(), len(self.resets())
                with self.locked(config / relative, flag):
                    self.login()
                self.assertEqual((before, calls), (self.settings(), len(self.resets())))
                self.assertFalse(self.saved.exists())
                self.assertTrue(any(f"{config / relative} is locked" in line for line in self.log_lines()))
                # The person unlocks it.
                self.login()
                self.assert_converted()
                shutil.rmtree(self.copies)

    def test_lock_is_read_from_the_file_system(self) -> None:
        # The number of the call and its answer are right: a flag that needs no root (`chattr +d`) is seen.
        file = self.home_file("flags", "")
        nodump, set_flags = 0x40, 0x40086602
        with open(file, "rb") as opened:
            try:
                fcntl.ioctl(opened, set_flags, struct.pack("ii", nodump, 0))
            except OSError as error:
                self.skipTest(f"no such flags here: {error}")
        self.assertFalse(stamp_module.locked(file))
        with mock.patch.object(stamp_module, "LOCKED_FLAGS", nodump):
            self.assertTrue(stamp_module.locked(file))

    def test_channel_that_cannot_be_deleted_does_not_stop_the_others(self) -> None:
        self.mint_account()
        channels = self.home / ".config/xfce4/xfconf/xfce-perchannel-xml"
        real_unlink = os.unlink

        def unlink(path, *args, **kwargs):
            if str(path).endswith("xfce4-panel.xml"):
                raise PermissionError(errno.EPERM, os.strerror(errno.EPERM), str(path))
            return real_unlink(path, *args, **kwargs)

        with mock.patch("os.unlink", unlink):
            self.login()
        self.assertTrue((channels / "xfce4-panel.xml").exists())
        self.assertFalse((channels / "xsettings.xml").exists())
        self.assertTrue((self.home / ".config/cinnamon/spices").is_dir())
        self.assertTrue(any("1 resets were refused: xfce4-panel" in line for line in self.log_lines()))
        self.login()
        self.assert_whole_copy()
        self.assert_converted()

    def test_info_that_cannot_be_read_ends_the_try(self) -> None:
        # The first try saved and reset a part. A disk or a server that then does not give info.json says nothing about
        # whose copy it is: it must not move aside for one of the half reset settings.
        self.mint_account()
        self.environ["FAKE_LOCKED"] = "/org/cinnamon/sounds/login-enabled"
        self.login()
        first, before, calls = tree(self.saved), self.settings(), len(self.resets())
        info = self.saved / "info.json"
        real_open = os.open
        del self.environ["FAKE_LOCKED"]
        for number in (errno.EIO, errno.ESTALE):
            def failing(path, *args, **kwargs):
                if str(path) == str(info):
                    raise OSError(number, os.strerror(number), str(path))
                return real_open(path, *args, **kwargs)

            self.stamp_path.write_text(f"convert {ID} 1\n", encoding="ascii")
            with self.subTest(errno.errorcode[number]), mock.patch("os.open", failing):
                self.login()
            self.assertEqual((before, calls), (self.settings(), len(self.resets())))
            self.assertEqual(["before-caramos"], os.listdir(self.copies))
            self.assertEqual(first, tree(self.saved))
        self.login()
        self.assertEqual(["before-caramos"], os.listdir(self.copies))
        self.assert_whole_copy()
        self.assert_converted()

    def test_copy_that_brings_nothing_new_is_not_synced(self) -> None:
        # On a slow disk the sync takes the time of a try. So the second one compares first, and gets to its resets.
        self.mint_account()
        self.home_file(".xinputrc", "run_im ibus\n")
        self.home_file(".config/fcitx5/conf/x.conf", "a=1\n")
        self.home_file(".config/autostart/ibus.desktop", "[Desktop Entry]\nExec=ibus-daemon -drx\n")
        self.environ["FAKE_LOCKED"] = "/org/cinnamon/sounds/login-enabled"
        self.login()
        self.assertEqual(["autostart", "fcitx5", "xinputrc"], sorted(os.listdir(self.saved / "input-method")))
        del self.environ["FAKE_LOCKED"]
        synced = []
        real_fsync = os.fsync

        def fsync(descriptor: int) -> None:
            synced.append(os.readlink(f"/proc/self/fd/{descriptor}"))
            real_fsync(descriptor)

        with mock.patch("os.fsync", fsync):
            self.login()
        self.assertEqual([], [path for path in synced if "before-caramos" in path])
        self.assertIn(str(self.copies), synced)
        self.assert_converted()

    def person_sets_theme(self, value: str) -> None:
        self.dconf_values(user={**self.user_dconf(), "/org/cinnamon/desktop/interface/gtk-theme": value})

    def test_no_conversion_without_the_lock(self) -> None:
        # Some network shares cannot lock. The second login starts in the middle of the first one.
        self.mint_account()
        before = self.settings()
        real_save, inside = main_module._Run._save, []

        def save(run, stamp) -> None:
            real_save(run, stamp)
            if not inside:
                inside.append(True)
                self.login()

        with mock.patch.object(main_module._Run, "_lock", return_value=None):
            with mock.patch.object(main_module._Run, "_save", save):
                self.login()
            self.assertEqual([True], inside)
            self.assertEqual(f"convert {ID} 2\n", self.stamp())
            self.assertEqual(2, sum("cannot be locked" in line for line in self.log_lines()))
            self.login()
            self.login()
            # Given up, as after any three tries; later steps run without a lock as they always did.
            self.assertEqual(f"cinnamon 3\nxfce 4\naccounts {ID}\nconvert {ID} 3\n", self.stamp())
            self.add_step(5)
            self.login()
        self.assertEqual(["0005-all-fix.py"], self.ran())
        self.assertEqual(before, self.settings())
        self.assertEqual([], self.fake_calls())
        self.assertFalse(self.copies.exists())

    def test_home_that_cannot_lock(self) -> None:
        self.mint_account()
        before = self.settings()
        with mock.patch("fcntl.flock", side_effect=OSError(errno.ENOLCK, "No locks available")):
            self.login()
        self.assertEqual(f"convert {ID} 1\n", self.stamp())
        self.assertEqual(before, self.settings())
        self.login()
        self.assert_whole_copy()
        self.assert_converted()

    def test_home_of_somebody_else(self) -> None:
        self.mint_account()
        self.environ["USER"] = USER
        self.write_accounts(system="converted", listed={str(UID + 1): {"user": USER, "mode": "converted"}})
        before = self.settings()
        with mock.patch("os.getuid", return_value=UID + 1), mock.patch("pwd.getpwuid", side_effect=KeyError(UID + 1)):
            self.login()
        self.assertEqual(before, self.settings())
        self.assertEqual(f"convert {ID} 1\n", self.stamp())
        self.assertFalse(self.copies.exists())
        self.assertTrue(any("does not belong to" in line for line in self.log_lines()))

    def test_file_system_without_fsync_on_folders(self) -> None:
        # EINVAL: this file system has no such call. Every other error still stops the conversion.
        real_fsync = os.fsync

        def fsync(descriptor: int) -> None:
            if stat.S_ISDIR(os.fstat(descriptor).st_mode):
                raise OSError(number, os.strerror(number))
            real_fsync(descriptor)

        self.mint_account()
        before = self.settings()
        for number in (errno.EIO, errno.EINVAL):
            with self.subTest(errno.errorcode[number]), mock.patch("os.fsync", fsync):
                self.login()
                if number == errno.EIO:
                    self.assertEqual(before, self.settings())
                    self.assertEqual([], self.fake_calls())
        self.assert_whole_copy()
        self.assert_converted()

    def test_file_that_cannot_be_synced_stops_the_save(self) -> None:
        real_fsync = os.fsync

        def fsync(descriptor: int) -> None:
            if stat.S_ISREG(os.fstat(descriptor).st_mode) and self.copies.exists():
                raise OSError(errno.EINVAL, "no")
            real_fsync(descriptor)

        self.mint_account()
        before = self.settings()
        with mock.patch("os.fsync", fsync):
            self.login()
        self.assertEqual(before, self.settings())
        self.assertFalse(self.saved.exists())

    def test_long_file_names(self) -> None:
        # 255 bytes is the limit of most file systems: a longer, temporary name in the copy would not fit.
        self.mint_account()
        names = [".config/cinnamon/spices/" + "s" * 250, ".config/xfce4/panel/" + "p" * 250,
                 ".config/xfce4/xfconf/xfce-perchannel-xml/" + "c" * 246 + ".xml"]
        for name in names:
            self.home_file(name, "long")
        self.login()
        self.assertEqual("long", (self.saved / "spices" / ("s" * 250)).read_text())
        self.assertEqual("long", (self.saved / "panel" / ("p" * 250)).read_text())
        self.assertEqual("long", (self.saved / "xfconf" / ("c" * 246 + ".xml")).read_text())
        self.assertIn(f"accounts {ID}\n", self.stamp() or "")

    def test_three_tries(self) -> None:
        self.mint_account()
        before = self.settings()
        self.environ["FAKE_FAIL_IN"] = "dump"
        for number in (1, 2, 3):
            self.login()
            self.assertEqual(f"convert {ID} {number}\n", self.stamp())
        calls = len(self.fake_calls())
        del self.environ["FAKE_FAIL_IN"]
        self.login()
        # Given up: nothing more is tried, the account counts as stamped, and its settings are Mint's.
        self.assertEqual(calls, len(self.fake_calls()))
        self.assertEqual(f"cinnamon 3\nxfce 4\naccounts {ID}\nconvert {ID} 3\n", self.stamp())
        self.assertEqual(before, self.settings())
        self.assertTrue(any("gave up the conversion after 3 tries" in line for line in self.log_lines()))
        self.login()
        self.assertEqual(calls, len(self.fake_calls()))
        # Later steps run as in any account.
        self.add_step(5)
        self.login()
        self.assertEqual(["0005-all-fix.py"], self.ran())
        # On purpose again: accounts.json with a new id, and three new tries.
        self.write_accounts(system="converted", ident=OTHER_ID, listed={str(UID): {"user": USER, "mode": "converted"}})
        self.login()
        self.assertEqual(f"cinnamon 5\nxfce 5\naccounts {ID}\naccounts {OTHER_ID}\n", self.stamp())
        self.assertEqual(OWN, self.user_dconf())

    def test_given_up_keeps_the_steps_already_done(self) -> None:
        # A /home of an earlier CaramOS: its own numbers stay, so the steps after them still run.
        self.add_step(9)
        self.write_stamp(f"cinnamon 3\naccounts {OTHER_ID}\nconvert {ID} 3\n")
        self.login()
        self.assertEqual(f"cinnamon 3\nxfce 9\naccounts {OTHER_ID}\naccounts {ID}\nconvert {ID} 3\n", self.stamp())
        self.login()
        self.assertEqual(["0009-all-fix.py"], self.ran())

    def test_tries_of_another_id_do_not_count(self) -> None:
        self.write_stamp(f"convert {OTHER_ID} 3\n")
        self.mint_account()
        self.login()
        self.assert_converted()

    def test_killed_conversion_counts(self) -> None:
        self.mint_account()
        self.environ.update(FAKE_KILL_IN="dump", FAKE_KILL_AT="1")
        for number in (1, 2, 3):
            self.kill_in_login()
            self.assertEqual(f"convert {ID} {number}\n", self.stamp())
        self.login()
        self.assertEqual({**SHIPPED, **OWN}, self.user_dconf())
        self.assertIn(f"accounts {ID}\n", self.stamp() or "")

    def test_uncounted_try_does_not_start(self) -> None:
        # The stamp cannot be written: the try could not be counted, so nothing starts.
        self.mint_account()
        before = self.settings()
        with mock.patch.object(main_module, "write_stamp", side_effect=OSError(errno.ENOSPC, "full")):
            self.login()
        self.assertEqual([], self.fake_calls())
        self.assertEqual(before, self.settings())

    def test_no_time_left(self) -> None:
        self.mint_account()
        before = self.settings()
        with mock.patch.object(main_module, "START_STEPS_UNTIL", 0.0):
            self.login()
        # Too late to start at all: not a try.
        self.assertIsNone(self.stamp())
        self.assertEqual([], self.fake_calls())
        self.assertEqual(before, self.settings())

    def test_time_runs_out_between_the_resets(self) -> None:
        self.mint_account()
        real_run = subprocess.run
        clock = [0.0]

        def run(args, **kwargs):
            clock[0] += 1000 if args[1] == "reset" else 0
            return real_run(args, **kwargs)

        with mock.patch("subprocess.run", run), \
                mock.patch.object(convert_module.time, "monotonic", lambda: clock[0]):
            self.login()
        self.assertEqual(1, len(self.resets()))
        self.assert_whole_copy()
        self.assertTrue(any("no time left" in line for line in self.log_lines()))
        self.login()
        self.assert_converted()


class LinkTests(ConvertCase):
    def test_settings_outside_the_home_stay(self) -> None:
        # ~/.config on another disk, shared with another system perhaps: nothing outside the home is changed.
        self.mint_account()
        outside = self.tmp / "outside"
        shutil.move(self.home / ".config", outside)
        (self.home / ".config").symlink_to(outside)
        before = tree(outside), self.user_dconf()
        self.login()
        self.assertEqual(before, (tree(outside), self.user_dconf()))
        self.assertFalse(self.saved.exists())
        self.assertTrue(any("outside the home folder" in line for line in self.log_lines()))
        self.assertEqual(f"convert {ID} 1\n", self.stamp())

    def test_settings_elsewhere_in_the_home(self) -> None:
        # Dotfiles kept in a folder of the home, and a home that is itself reached through a link.
        self.mint_account()
        shutil.move(self.home / ".config", self.home / "dotfiles")
        (self.home / ".config").symlink_to("dotfiles")
        link = self.tmp / "home-link"
        link.symlink_to(self.home)
        self.environ["HOME"] = str(link)
        self.login()
        self.assert_whole_copy()
        self.assert_converted()

    def test_linked_folder_and_file(self) -> None:
        # The panel folder is a link: the link is saved and removed, its target keeps every byte. A channel file that
        # is a link: its content is saved.
        self.mint_account()
        outside = self.tmp / "outside"
        shutil.move(self.home / ".config/xfce4/panel", outside)
        (self.home / ".config/xfce4/panel").symlink_to(outside)
        channel = self.home / ".config/xfce4/xfconf/xfce-perchannel-xml/xsettings.xml"
        shutil.move(channel, self.tmp / "xsettings.xml")
        channel.symlink_to(self.tmp / "xsettings.xml")
        before = tree(outside)
        self.login()
        self.assert_converted()
        self.assertEqual(before, tree(outside))
        self.assertEqual(str(outside), os.readlink(self.saved / "panel"))
        self.assertFalse((self.saved / "xfconf/xsettings.xml").is_symlink())
        self.assertEqual("<channel name='xsettings'/>\n", (self.saved / "xfconf/xsettings.xml").read_text())
        self.assertTrue((self.tmp / "xsettings.xml").exists())

    def test_copy_is_never_written_through_a_link(self) -> None:
        self.mint_account()
        before = self.settings()
        outside = self.tmp / "outside"
        outside.mkdir()
        for relative in (".local/share", ".local/share/caramos"):
            with self.subTest(relative=relative):
                shutil.rmtree(self.home / ".local/share", ignore_errors=True)
                self.stamp_path.unlink(missing_ok=True)
                (self.home / relative).parent.mkdir(parents=True, exist_ok=True)
                (self.home / relative).symlink_to(outside)
                self.login()
                self.assertEqual([], os.listdir(outside))
                self.assertEqual(before, self.settings())
                (self.home / relative).unlink()
        # before-caramos itself a link: not a finished copy; the link moves aside, unfollowed.
        self.copies.mkdir(parents=True)
        (outside / "info.json").write_text(json.dumps({"id": ID}), encoding="utf-8")
        self.saved.symlink_to(outside)
        self.login()
        self.assert_whole_copy()
        self.assertFalse(self.saved.is_symlink())
        self.assertEqual(str(outside), os.readlink(self.copies / "before-caramos.old"))
        self.assertEqual(["info.json"], os.listdir(outside))

    def test_fifo_and_socket_do_not_block(self) -> None:
        self.mint_account()
        os.mkfifo(self.home / ".config/xfce4/panel/fifo")
        self.login_in_child()
        self.assert_whole_copy()
        self.assert_converted()


class SweepTests(ConvertCase):
    """The runner killed, and the disk full, at every single write of the conversion. The commands are answered in this
    process, and a sync is counted but not made (it matters to a power cut, not to a kill): some hundred logins would take
    minutes otherwise. The account also has an input method of its own, which Lotus replaces after the resets."""

    CALLS = ("open", "write", "mkdir", "replace", "rename", "fsync", "unlink", "rmdir", "symlink")
    WRITES = ("write", "mkdir", "replace", "rename", "fsync", "symlink")

    def setUp(self) -> None:
        super().setUp()
        for patch in (mock.patch("subprocess.run", self.answer), mock.patch("os.fsync", lambda descriptor: None)):
            patch.start()
            self.addCleanup(patch.stop)

    def mint_account(self) -> None:
        super().mint_account()
        self.home_file(".xinputrc", "run_im ibus\n")
        self.home_file(".config/fcitx5/profile", FCITX5_PROFILE)
        self.home_file(".config/autostart/ibus.desktop", "[Desktop Entry]\nExec=ibus-daemon -drx\n")

    def settings(self) -> dict:
        """Without what a login adds that could not convert: the account goes on with its own input method."""
        config = {name: entry for name, entry in tree(self.home / ".config").items()
                  if name.split("/")[0] != "caramos" and os.path.basename(name) not in input_method.FCITX5_ENTRIES}
        return {"dconf": self.user_dconf(), "config": config,
                "xinputrc": (self.home / ".xinputrc").read_text(encoding="utf-8")}

    def assert_whole_copy(self) -> None:
        super().assert_whole_copy()
        saved = self.saved / "input-method"
        self.assertEqual(["autostart", "fcitx5", "xinputrc"], sorted(os.listdir(saved)))
        self.assertEqual("run_im ibus\n", (saved / "xinputrc").read_text(encoding="utf-8"))
        self.assertEqual(FCITX5_PROFILE, (saved / "fcitx5/profile").read_text(encoding="utf-8"))
        self.assertEqual(["ibus.desktop"], os.listdir(saved / "autostart"))
        self.assertEqual("ibus", self.info()["input_method"])

    def assert_converted(self) -> None:
        super().assert_converted()
        self.assertEqual(SKEL[".xinputrc"], (self.home / ".xinputrc").read_text(encoding="utf-8"))
        self.assertEqual(FCITX5_LOTUS, (self.home / ".config/fcitx5/profile").read_text(encoding="utf-8"))
        self.assertEqual([], os.listdir(self.home / ".config/autostart"))
        self.assertEqual("caramos\n", (self.home / ".config/caramos/input-method").read_text(encoding="utf-8"))

    def answer(self, args: list[str], **_: object) -> subprocess.CompletedProcess:
        out = ""
        if args[0] == "gsettings":
            out = SCHEMAS
        elif args[:2] == ["dpkg-query", "-L"]:
            out = (self.tmp / "lists").read_text(encoding="utf-8")
        elif args[:2] == ["dconf", "dump"]:
            out = "".join(f"[{path.rsplit('/', 1)[0].strip('/') or '/'}]\n{path.rsplit('/', 1)[1]}={value}\n"
                          for path, value in self.user_dconf().items())
        elif args[:2] == ["dconf", "reset"]:
            left = {path: value for path, value in self.user_dconf().items()
                    if path != args[-1] and not (args[2] == "-f" and path.startswith(args[3]))}
            self.dconf_values(user=left)
        return subprocess.CompletedProcess(args, 0, out, "")

    def attempt(self, at: int, mode: str) -> bool:
        """One login in a child in which file call number `at` of the conversion is the last (kill), or every
        writing one from it on fails (full). Whether the child got that far."""
        marker = self.tmp / "reached"
        marker.unlink(missing_ok=True)
        pid = os.fork()
        if pid == 0:
            try:
                self._patch(at, mode, marker)
                main_module.main(["cinnamon"], root=self.root, environ=self.environ)
            finally:
                os._exit(0)
        os.waitpid(pid, 0)
        return marker.exists()

    def _patch(self, at: int, mode: str, marker: Path) -> None:
        count, active = [0], [False]
        real_convert = convert_module.convert
        real_open = os.open

        def convert(*args, **kwargs):
            active[0] = True
            try:
                return real_convert(*args, **kwargs)
            finally:
                active[0] = False

        convert_module.convert = convert
        for name in self.CALLS if mode == "kill" else self.WRITES:
            def wrapped(*args, _real=getattr(os, name), **kwargs):
                if active[0]:
                    count[0] += 1
                    if count[0] >= at:
                        os.close(real_open(marker, os.O_CREAT | os.O_WRONLY))
                        if mode == "kill":
                            os._exit(137)
                        raise OSError(errno.ENOSPC, "No space left on device")
                return _real(*args, **kwargs)
            setattr(os, name, wrapped)

    def test_killed_anywhere(self) -> None:
        self.sweep("kill", 60)

    def test_disk_full_anywhere(self) -> None:
        self.sweep("full", 40)

    def test_killed_anywhere_in_a_second_try(self) -> None:
        self.second_try_sweep("kill", 60)

    def test_disk_full_anywhere_in_a_second_try(self) -> None:
        self.second_try_sweep("full", 40)

    def first_try_stopped(self) -> dict[str, tuple]:
        """The account after a first try that saved and was then stopped before its first reset. Returns the copy."""
        self.mint_account()
        state = self.state.read_bytes()
        shutil.copytree(self.home / ".config", self.tmp / "config", symlinks=True)
        self.login()
        shutil.copytree(self.tmp / "config", self.home / ".config", symlinks=True, dirs_exist_ok=True)
        self.state.write_bytes(state)
        self.stamp_path.write_text(f"convert {ID} 1\n", encoding="ascii")
        return tree(self.saved)

    def keep_home(self) -> Callable[[], None]:
        """Returns what brings the home and dconf's values back as they are now."""
        pristine, state = self.tmp / "pristine", self.state.read_bytes()
        shutil.copytree(self.home, pristine, symlinks=True)

        def back() -> None:
            shutil.rmtree(self.home)
            shutil.copytree(pristine, self.home, symlinks=True)
            self.state.write_bytes(state)

        return back

    def test_each_kind_of_setting_is_compared(self) -> None:
        spices, panel = ".config/cinnamon/spices/", ".config/xfce4/panel/"
        channels = ".config/xfce4/xfconf/xfce-perchannel-xml/"

        def link() -> None:
            (self.home / panel / "link").unlink()
            (self.home / panel / "link").symlink_to("/etc/issue")

        cases = {
            "a dconf value": lambda: self.dconf_values(user={**self.user_dconf(), "/org/cinnamon/enabled-applets": "[]"}),
            "a dconf key without a default": lambda: self.dconf_values(user={**self.user_dconf(), "/org/new": "1"}),
            "a channel": lambda: self.home_file(channels + "xsettings.xml", "new"),
            "a new channel": lambda: self.home_file(channels + "keyboards.xml", "new"),
            "a file": lambda: self.home_file(spices + "menu@cinnamon.org/0.json", "{}"),
            "a new file": lambda: self.home_file(spices + "menu@cinnamon.org/1.json", "{}"),
            "a new folder": lambda: (self.home / panel / "launcher-9").mkdir(),
            "a link": link,
            "a file in the place of a folder": lambda: (
                shutil.rmtree(self.home / panel / "launcher-3"), self.home_file(panel + "launcher-3", "")),
            "the input method": lambda: self.home_file(".xinputrc", "run_im uim\n"),
            "an input method of Fcitx 5": lambda: self.home_file(
                ".config/fcitx5/profile", FCITX5_PROFILE.replace("unikey", "mozc")),
        }
        fewer = {
            "nothing": lambda: None,
            "a dconf key less": lambda: self.dconf_values(user=dict(OWN)),
            "a channel less": lambda: (self.home / channels / "xsettings.xml").unlink(),
            "a file less": lambda: (self.home / panel / "launcher-3/1.desktop").unlink(),
            "a folder less": lambda: shutil.rmtree(self.home / ".config/cinnamon/spices"),
            "Lotus in the profile already": lambda: self.home_file(".config/fcitx5/profile", FCITX5_LOTUS),
            "CaramOS's own files": lambda: [self.home_file(name, text) for name, text in SKEL.items()],
            "only the database file": lambda: self.home_file(".config/dconf/user", "GVariant and others"),
        }
        first = self.first_try_stopped()
        back = self.keep_home()
        for name, change in {**cases, **fewer}.items():
            with self.subTest(name):
                back()
                change()
                self.login()
                self.assertEqual(["before-caramos"] + ([f"before-caramos.{ID}"] if name in cases else []),
                                 sorted(os.listdir(self.copies)))
                self.assertEqual(first, tree(self.saved))
                self.assertIn(f"accounts {ID}\n", self.stamp() or "")

    def second_try_sweep(self, mode: str, least: int) -> None:
        """The first try was stopped after its save, the person set something, and the second try is cut."""
        first = self.first_try_stopped()
        values = self.person_sets()
        extra = f"before-caramos.{ID}"
        before = self.settings()
        back = self.keep_home()
        at, unsaved, saved = 0, 0, 0
        while True:
            at += 1
            back()
            if not self.attempt(at, mode):
                break
            with self.subTest(at=at):
                if (self.copies / extra).exists():
                    saved += 1
                    self.assert_copy_of_what_the_person_set(extra, values)
                else:
                    unsaved += 1
                    self.assertEqual(before, self.settings())
                self.assertEqual(first, tree(self.saved))
                self.login()
                self.assert_converted()
                self.assert_copy_of_what_the_person_set(extra, values)
                self.assertEqual(first, tree(self.saved))
                # A third try finds everything in one of the two copies.
                self.assertEqual(["before-caramos", extra], sorted(os.listdir(self.copies)))
        self.assertGreater(at, least)
        self.assertTrue(saved and unsaved, (saved, unsaved))

    def sweep(self, mode: str, least: int) -> None:
        self.mint_account()
        before = self.settings()
        back = self.keep_home()
        at, unsaved, saved = 0, 0, 0
        while True:
            at += 1
            back()
            if not self.attempt(at, mode):
                break
            with self.subTest(at=at):
                if self.saved.exists():
                    saved += 1
                    self.assert_whole_copy()
                else:
                    unsaved += 1
                    self.assertEqual(before, self.settings())
                if "accounts" in (self.stamp() or ""):
                    # Only the last log line was lost.
                    self.assert_converted()
                self.login()
                self.assert_whole_copy()
                self.assert_converted()
                self.assertEqual(["before-caramos"], os.listdir(self.copies))
        self.assertGreater(at, least)
        self.assertTrue(saved and unsaved, (saved, unsaved))


class RealToolsTests(ConvertCase):
    """With dconf and xfconf themselves, in a D-Bus session whose whole environment is the test's (module text)."""

    HELPER = """
        import json, os, subprocess, sys
        from pathlib import Path
        sys.path.insert(0, sys.argv[1])
        from caramos_user_steps.main import main
        assert os.environ["HOME"] == sys.argv[3] and os.environ["HOME"].startswith(sys.argv[4]), "not the test's home"
        def out(*args, **kwargs):
            return subprocess.run(args, capture_output=True, text=True, check=True, **kwargs).stdout
        user = dict(os.environ, DCONF_PROFILE=sys.argv[2] + "/usr/share/caramos/user-steps/user-only.dconf-profile")
        """

    def session_run(self, body: str, **environ: str) -> dict:
        helper = self.tmp / "helper.py"
        helper.write_text(textwrap.dedent(self.HELPER) + textwrap.dedent(body), encoding="utf-8")
        runtime = self.tmp / "runtime"
        runtime.mkdir(mode=0o700)
        env = {**self.environ, "XDG_RUNTIME_DIR": str(runtime), "XDG_CONFIG_HOME": str(self.home / ".config"),
               "XDG_CACHE_HOME": str(self.home / ".cache"), "XDG_DATA_HOME": str(self.home / ".local/share"), **environ}
        result = subprocess.run(["dbus-run-session", "--", sys.executable, "-IB", str(helper), str(LIBRARY),
                                 str(self.root), str(self.home), str(self.tmp)],
                                env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(0, result.returncode, result.stderr)
        return json.loads(result.stdout.splitlines()[-1])

    def test_saved_dump_has_only_the_users_values(self) -> None:
        require_tools("dconf", "dbus-run-session")
        if not Path("/usr/libexec/dconf-service").exists():
            require_tools("dconf-service")
        (self.bin / "dconf").unlink()
        keyfiles = self.tmp / "keyfiles"
        (keyfiles / "locks").mkdir(parents=True)
        (keyfiles / "00").write_text("[org/cinnamon]\nenabled-applets=['system']\nsystem-only=1\n", encoding="utf-8")
        (keyfiles / "locks/00").write_text("/org/cinnamon/sounds/login-enabled\n", encoding="utf-8")
        subprocess.run(["dconf", "compile", str(self.tmp / "sysdb"), str(keyfiles)], check=True)
        profile = self.tmp / "profile"
        profile.write_text(f"user-db:user\nfile-db:{self.tmp / 'sysdb'}\n", encoding="utf-8")
        values = self.tmp / "values.ini"
        own = {**OWN, "/org/gnome/gedit/odd": r"'a\nb [x]=y # \'ư\''"}
        values.write_text("".join(f"[{path.rsplit('/', 1)[0].strip('/') or '/'}]\n{path.rsplit('/', 1)[1]}={value}\n"
                                  for path, value in {**SHIPPED, **own}.items()), encoding="utf-8")
        out = self.session_run(f"""
            out("dconf", "load", "/", stdin=open({str(values)!r}), env=user)
            before = out("dconf", "dump", "/", env=user)
            result = main(["cinnamon"], root=Path(sys.argv[2]))
            saved = Path(os.environ["HOME"], ".local/share/caramos/before-caramos/dconf.ini")
            after = out("dconf", "dump", "/", env=user)
            force = out("dconf", "read", "/org/cinnamon/enabled-applets").strip()
            out("dconf", "load", "/", stdin=open(saved), env=user)
            print(json.dumps([before, saved.read_text(), after, force, out("dconf", "dump", "/", env=user)]))
            """, DCONF_PROFILE=str(profile))
        before, saved, after, force, restored = out
        self.assertEqual(before, saved)
        self.assertNotIn("system", saved)
        (self.tmp / "after.ini").write_text(after, encoding="utf-8")
        # Exactly the shipped keys are gone, the one an administrator locked included.
        self.assertEqual(sorted(own), sorted(self.parsed_dump(self.tmp / "after.ini")))
        self.assertEqual("['system']", force)
        self.assertEqual(before, restored)
        self.assertEqual(f"cinnamon 3\nxfce 4\naccounts {ID}\n", self.stamp())

    def test_set_between_two_tries_with_real_dconf(self) -> None:
        require_tools("dconf", "dbus-run-session")
        if not Path("/usr/libexec/dconf-service").exists():
            require_tools("dconf-service")
        (self.bin / "dconf").unlink()
        channel = ".config/xfce4/xfconf/xfce-perchannel-xml/xsettings.xml"
        self.home_file(channel, "<channel/>\n")
        first, second, between, raw, left = self.session_run("""
            theme = "/org/cinnamon/desktop/interface/gtk-theme"
            copies = Path(os.environ["HOME"], ".local/share/caramos")
            out("dconf", "write", theme, "'Mint-Y'")
            out("dconf", "write", "/own/key", "1")
            database = Path(os.environ["HOME"], ".config/dconf/user").read_bytes()
            os.environ["FAKE_LOCKED"] = "xsettings"
            main(["cinnamon"], root=Path(sys.argv[2]))
            os.environ["FAKE_LOCKED"] = ""
            between = out("dconf", "dump", "/")
            out("dconf", "write", theme, "'Chosen'")
            main(["cinnamon"], root=Path(sys.argv[2]))
            extra = [path for path in copies.iterdir() if path.name != "before-caramos"]
            print(json.dumps([(copies / "before-caramos/dconf.ini").read_text(),
                              [(path / "dconf.ini").read_text() for path in extra], between,
                              (copies / "before-caramos/dconf-user").read_bytes() == database, out("dconf", "dump", "/")]))
            """)
        self.assertIn("gtk-theme='Mint-Y'", first)
        self.assertNotIn("gtk-theme", between)
        self.assertEqual(1, len(second), second)
        self.assertIn("gtk-theme='Chosen'", second[0])
        self.assertTrue(raw)
        self.assertEqual("[own]\nkey=1\n", left)
        self.assertIn(f"accounts {ID}\n", self.stamp() or "")

    def test_real_xfconf(self) -> None:
        # The defaults of /etc/xdg (here: the test's folder) come into force, at once and for the next xfconfd.
        require_tools("xfconf-query", "dbus-run-session")
        (self.bin / "xfconf-query").unlink()
        channels = ".config/xfce4/xfconf/xfce-perchannel-xml"
        text = ('<?xml version="1.0" encoding="UTF-8"?>\n<channel name="{0}" version="1.0"><property name="a" '
                'type="empty"><property name="b" type="int" value="{1}"/></property></channel>\n')
        for name in ("xsettings", "displays"):
            self.home_file(f"{channels}/{name}.xml", text.format(name, 5))
            path = self.tmp / f"xdg/xfce4/xfconf/xfce-perchannel-xml/{name}.xml"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text.format(name, 77), encoding="utf-8")
        out = self.session_run("""
            import time
            read = lambda: [out("xfconf-query", "-c", name, "-p", "/a/b").strip() for name in ("xsettings", "displays")]
            before = read()
            main(["xfce"], root=Path(sys.argv[2]))
            after = read()
            folder = Path(os.environ["HOME"], ".config/xfce4/xfconf/xfce-perchannel-xml")
            at_once = sorted(os.listdir(folder))
            time.sleep(8)
            print(json.dumps([before, after, at_once, sorted(os.listdir(folder))]))
            """, XDG_CONFIG_DIRS=str(self.tmp / "xdg"))
        self.assertEqual([["5", "5"], ["77", "5"], ["displays.xml"], ["displays.xml"]], out)
        self.assertEqual(text.format("xsettings", 5), (self.saved / "xfconf/xsettings.xml").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
