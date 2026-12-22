"""The busy cursor turns evenly (ticket H-1269, migration 20261215130000): Bibata-Modern-Classic-CaramOS, made by
tools/build-busy-cursor.py, replaces Bibata-Modern-Classic in CaramOS's defaults and in every account still on it."""

from __future__ import annotations

import importlib
import importlib.util
import json
import math
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update import deferred
from caramos_ota_update.context import MigrationContext

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
THEME = ROOT / "usr/share/icons/Bibata-Modern-Classic-CaramOS"
MIGRATION_DIR = ROOT / "usr/lib/python3/dist-packages/caramos_ota_update/migrations/20261215130000_smooth_busy_cursor"
migration = importlib.import_module("caramos_ota_update.migrations.20261215130000_smooth_busy_cursor.migration")

_spec = importlib.util.spec_from_file_location("build_busy_cursor", ROOT / "tools/build-busy-cursor.py")
try:
    tool = importlib.util.module_from_spec(_spec)
    sys.modules[_spec.name] = tool
    _spec.loader.exec_module(tool)
except SystemExit:  # no pycairo where the tests run: the reader below is enough
    tool = None

BIBATA_SIZES = [16, 20, 22, 24, 28, 32, 40, 48, 56, 64, 72, 80, 88, 96]

# What CaramOS 1.5.4 has, for each file the migration changes.
OVERRIDE_1_5_4 = """[x.dm.slick-greeter]
theme-name='Cinnamon-Delight'
cursor-theme-name='Bibata-Modern-Classic'
cursor-theme-size=24

[org.cinnamon.desktop.interface]
icon-theme='Tela-circle-light'
cursor-theme='Bibata-Modern-Classic'

[org.gnome.desktop.interface]
cursor-theme='Bibata-Modern-Classic'
"""
GREETER_1_5_4 = """[Greeter]
icon-theme-name=Tela-circle-light
cursor-theme-name=Bibata-Modern-Classic
font-name=Be Vietnam Pro 11
"""
SCRIPT_1_5_4 = """#!/bin/bash
gsettings set org.cinnamon.desktop.interface icon-theme 'Tela-circle-light' 2>/dev/null || true
gsettings set org.cinnamon.desktop.interface cursor-theme 'Bibata-Modern-Classic' 2>/dev/null || true
"""
XSETTINGS_1_5_4 = """<?xml version="1.0" encoding="UTF-8"?>
<channel name="xsettings" version="1.0">
  <property name="Gtk" type="empty">
    <property name="CursorThemeName" type="string" value="Bibata-Modern-Classic"/>
    <property name="CursorThemeSize" type="int" value="24"/>
  </property>
</channel>
"""


def done(code: int = 0, out: str = "", err: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, out, err)


def xcursor_images(path: Path) -> list[tuple[int, int, int, int, int, int, bytes]]:
    """(nominal size, width, height, x hotspot, y hotspot, delay, pixels) of each image, as libXcursor reads them."""

    import struct

    data = path.read_bytes()
    magic, header, _version, count = struct.unpack_from("<4sIII", data, 0)
    assert magic == b"Xcur"
    images = []
    for index in range(count):
        kind, subtype, position = struct.unpack_from("<III", data, header + 12 * index)
        assert kind == 0xFFFD0002
        chunk, kind2, size, _ver, width, height, xhot, yhot, delay = struct.unpack_from("<9I", data, position)
        assert (chunk, kind2, size) == (36, kind, subtype)
        images.append((size, width, height, xhot, yhot, delay, data[position + 36:position + 36 + width * height * 4]))
    return images


def inherited(theme: Path) -> list[str]:
    """The themes of the Inherits line, in libXcursor's order (it splits at "," and at ";")."""

    for line in (theme / "index.theme").read_text(encoding="utf-8").splitlines():
        if line.startswith("Inherits="):
            return [name.strip() for name in re.split("[,;]", line.removeprefix("Inherits=")) if name.strip()]
    return []


class ThemeTests(unittest.TestCase):
    def test_it_inherits_every_other_cursor_from_bibata(self) -> None:
        # From 1.7.0 the drawings are caramos-artwork's ...-base. Without that package (every machine that gets this
        # file through an update before 1.7.0's packages), libXcursor goes on to the second name, the one of today.
        text = (THEME / "index.theme").read_text(encoding="utf-8")
        self.assertIn("[Icon Theme]\n", text)
        self.assertIn("Inherits=Bibata-Modern-Classic-CaramOS-base,Bibata-Modern-Classic\n", text)
        self.assertEqual(["Bibata-Modern-Classic-CaramOS-base", "Bibata-Modern-Classic"], inherited(THEME))
        self.assertEqual({"wait", "left_ptr_watch", "watch", "progress", "half-busy",
                          "00000000000000020006000e7e9ffc3f", "08e8e1c95fe2fc01f976f1e063a24ccd",
                          "3ecb610c1bf2410f44200f48c40d3599"},
                         {path.name for path in (THEME / "cursors").iterdir()})
        self.assertEqual("wait", (THEME / "cursors/watch").readlink().as_posix())
        for name in ("progress", "half-busy", "08e8e1c95fe2fc01f976f1e063a24ccd"):
            self.assertEqual("left_ptr_watch", (THEME / "cursors" / name).readlink().as_posix())

    def test_the_busy_cursors_turn_evenly_at_every_size(self) -> None:
        for name in ("wait", "left_ptr_watch"):
            images = xcursor_images(THEME / "cursors" / name)
            by_size: dict[int, list] = {}
            for image in images:
                by_size.setdefault(image[0], []).append(image)
            self.assertEqual(BIBATA_SIZES, sorted(by_size), name)
            for size, frames in by_size.items():
                self.assertEqual(60, len(frames), (name, size))
                self.assertEqual({20}, {frame[5] for frame in frames}, "one speed: every frame 20 ms")
                self.assertEqual({(size, size)}, {frame[1:3] for frame in frames})
                self.assertEqual(1, len({frame[3:5] for frame in frames}), "one hotspot")
                pixels = [frame[6] for frame in frames]
                self.assertEqual(len(pixels), len(set(pixels)), (name, size, "every frame turns a little"))

    def test_the_hotspots_are_bibatas(self) -> None:
        # Bibata 2.0.6: the wait cursor's hotspot is its centre, the arrow's tip for left_ptr_watch (55, 17 of 256).
        wait = {image[0]: image[3:5] for image in xcursor_images(THEME / "cursors/wait")}
        arrow = {image[0]: image[3:5] for image in xcursor_images(THEME / "cursors/left_ptr_watch")}
        self.assertEqual((12, 12), wait[24])
        self.assertEqual((48, 48), wait[96])
        self.assertEqual((5, 1), arrow[24])

    @unittest.skipIf(tool is None, "pycairo is not installed")
    def test_one_turn_is_sixty_even_steps(self) -> None:
        self.assertEqual(60, tool.FRAMES)
        self.assertEqual(1200, tool.FRAMES * tool.DELAY_MS)
        self.assertEqual(("#32A0DA", "#F05024", "#FCB813", "#7EBA41"), tool.SLICE_COLOURS)

    @unittest.skipIf(tool is None, "pycairo is not installed")
    def test_a_frame_redraws_only_the_pinwheel(self) -> None:
        size = 48
        first = tool.Image(size, size, size, 24, 24, 40, bytes([255, 255, 255, 255]) * size * size)
        busy = tool.BUSY[0]
        frame = tool.turned_frame(first, busy, math.radians(30))
        self.assertEqual(20, frame.delay)
        changed = [index // 4 for index in range(0, len(frame.pixels), 4)
                   if frame.pixels[index:index + 4] != first.pixels[index:index + 4]]
        scale = size / 256
        cx, cy = busy.centre[0] * scale, busy.centre[1] * scale
        reach = (busy.radius + 0.5 / scale) * scale + math.sqrt(0.5)  # a pixel the edge crosses
        for pixel in changed:
            x, y = pixel % size + 0.5, pixel // size + 0.5
            self.assertLessEqual(math.hypot(x - cx, y - cy), reach, "only pixels of the pinwheel change")

    def test_packaged_with_bibatas_licence(self) -> None:
        self.assertIn("usr/share/icons/Bibata-Modern-Classic-CaramOS usr/share/icons/\n",
                      (ROOT / "debian/install").read_text(encoding="utf-8"))
        copyright = (ROOT / "debian/copyright").read_text(encoding="utf-8")
        block = copyright[copyright.index("Files: usr/share/icons/Bibata-Modern-Classic-CaramOS/*"):]
        self.assertIn("Abdulkaiz Khatri", block.split("\n\n")[0])
        self.assertIn("License: GPL-3\n", block.split("\n\n")[0])
        self.assertIn("\nLicense: GPL-3\n This program", copyright)
        readme = (THEME / "README.md").read_text(encoding="utf-8")
        self.assertIn("Abdulkaiz Khatri", readme)
        self.assertIn("GNU General Public License v3.0", readme)

    @unittest.skipUnless((REPO / "packages/caramos-artwork").is_dir() and (REPO / "packages/caramos-desktop").is_dir(),
                         "the source package has no packages/caramos-artwork or packages/caramos-desktop")
    def test_the_drawings_come_from_caramos_artwork(self) -> None:
        # The first theme it inherits is one caramos-artwork ships, and caramos-branding brings that package along, at a
        # version that exists.
        first = inherited(THEME)[0]
        shipped = REPO / "packages/caramos-artwork/files/usr/share/icons" / first
        self.assertIn(f"Name={first}\n", (shipped / "index.theme").read_text(encoding="utf-8"))
        depends = (REPO / "packages/caramos-desktop/debian/caramos-branding.d/50-artwork.depends").read_text(encoding="utf-8")
        relations = [line.strip() for line in depends.splitlines() if line.strip() and not line.startswith("#")]
        self.assertEqual(["caramos-artwork (>= 0.1)"], relations)
        changelog = (REPO / "packages/caramos-artwork/debian/changelog").read_text(encoding="utf-8")
        version = re.match(r"caramos-artwork \(([^)]+)\) ", changelog)[1]
        self.assertEqual(0, subprocess.run(["dpkg", "--compare-versions", version, "ge", "0.1"]).returncode, version)

    def test_caramos_styles_and_dark_theme_name_it(self) -> None:
        styles = json.loads((ROOT / "usr/share/cinnamon/styles.d/30_caramos.styles").read_text(encoding="utf-8"))
        cursors = {variant["cursor"] for style in styles["styles"] for mode in ("light", "dark", "mixed")
                   for variant in style.get(mode, [])}
        self.assertEqual({"Bibata-Modern-Classic-CaramOS"}, cursors)
        self.assertIn("CursorTheme=Bibata-Modern-Classic-CaramOS\n",
                      (ROOT / "usr/share/themes/Cinnamon-Delight-Dark/index.theme").read_text(encoding="utf-8"))


class DefaultsTests(unittest.TestCase):
    def test_each_file_names_the_new_theme(self) -> None:
        override = migration.keyfile_updated(OVERRIDE_1_5_4)
        self.assertEqual(3, override.count("'Bibata-Modern-Classic-CaramOS'"))
        self.assertNotIn("'Bibata-Modern-Classic'", override)
        self.assertIn("cursor-theme-size=24", override)
        self.assertEqual("", migration.keyfile_updated(override))
        greeter = migration.greeter_updated(GREETER_1_5_4)
        self.assertIn("cursor-theme-name=Bibata-Modern-Classic-CaramOS\n", greeter)
        self.assertEqual("", migration.greeter_updated(greeter))
        script = migration.script_updated(SCRIPT_1_5_4)
        self.assertIn("cursor-theme 'Bibata-Modern-Classic-CaramOS' 2>/dev/null", script)
        self.assertEqual("", migration.script_updated(script))
        xsettings = migration.xsettings_updated(XSETTINGS_1_5_4)
        self.assertIn('value="Bibata-Modern-Classic-CaramOS"/>', xsettings)
        self.assertEqual("", migration.xsettings_updated(xsettings))

    def test_another_cursor_is_left_alone(self) -> None:
        self.assertEqual("", migration.keyfile_updated("[org.cinnamon.desktop.interface]\ncursor-theme='DMZ-White'\n"))
        self.assertEqual("", migration.greeter_updated("[Greeter]\ncursor-theme-name=Adwaita\n"))
        self.assertEqual("", migration.xsettings_updated(XSETTINGS_1_5_4.replace("Bibata-Modern-Classic", "Adwaita")))

    @unittest.skipUnless((REPO / "config").is_dir(), "the source package has no config/")
    def test_new_installs_have_it(self) -> None:
        files = (
            ("config/includes.chroot/usr/share/glib-2.0/schemas/99_caramos.gschema.override", migration.keyfile_updated),
            ("config/includes.chroot/etc/dconf/db/local.d/00-caramos-theme", migration.keyfile_updated),
            ("config/includes.chroot/etc/lightdm/slick-greeter.conf", migration.greeter_updated),
            ("config/includes.chroot/usr/bin/caramos-theme-apply", migration.script_updated),
            ("config/includes.chroot.xfce/etc/xdg/caramos-xfce/xfce4/xfconf/xfce-perchannel-xml/xsettings.xml",
             migration.xsettings_updated),
        )
        for name, updated in files:
            text = (REPO / name).read_text(encoding="utf-8")
            self.assertEqual("", updated(text), name)
            self.assertIn("Bibata-Modern-Classic-CaramOS", text, name)
        hook = (REPO / "config/hooks/live/0100-caramos-setup.hook.chroot").read_text(encoding="utf-8")
        self.assertEqual(2, hook.count("cursor-theme='Bibata-Modern-Classic-CaramOS'"))
        self.assertIn("Bibata-Modern-Classic.tar.xz", hook, "the theme it inherits from is still installed")

    def test_manifest(self) -> None:
        manifest = json.loads((MIGRATION_DIR / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual("anytime", manifest["unattended"])
        self.assertNotIn("desktops", manifest)
        self.assertEqual(3, len(manifest["release_notes_vi"]))
        self.assertEqual(3, len(manifest["release_notes_en"]))


class AccountTests(unittest.TestCase):
    def test_cinnamon_keys_still_on_bibata_change(self) -> None:
        calls = []
        values = {"org.cinnamon.desktop.interface": "'Bibata-Modern-Classic'\n",
                  "org.gnome.desktop.interface": "'Adwaita'\n"}

        def gsettings(args):
            calls.append(args)
            return done(0, values[args[1]]) if args[0] == "get" else done()

        migration.switch_gsettings(gsettings, lambda message: None, "minh")
        self.assertIn(["set", "org.cinnamon.desktop.interface", "cursor-theme", "Bibata-Modern-Classic-CaramOS"], calls)
        self.assertNotIn("org.gnome.desktop.interface", [call[1] for call in calls if call[0] == "set"])

    def test_xfce_logged_in_asks_xfconfd(self) -> None:
        calls = []

        def run(args):
            calls.append(args)
            return done(0, "Bibata-Modern-Classic\n") if "-s" not in args else done()

        migration.switch_xfconf(run, lambda message: None, "lan")
        self.assertEqual(["xfconf-query", "-c", "xsettings", "-p", "/Gtk/CursorThemeName", "-s",
                          "Bibata-Modern-Classic-CaramOS"], calls[-1])
        calls.clear()
        migration.switch_xfconf(lambda args: calls.append(args) or done(0, "Adwaita\n"), lambda message: None, "lan")
        self.assertEqual(1, len(calls), "another cursor is only read")

    def test_xfce_not_logged_in_edits_their_own_file(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder, "home/lan")
            own = home / migration.USER_XSETTINGS
            own.parent.mkdir(parents=True)
            own.write_text(XSETTINGS_1_5_4, encoding="utf-8")
            context = MigrationContext()
            with mock.patch.object(context, "log"):
                migration.xfce_user(context, "lan", 1001, home, runtime_root=Path(folder, "run/user"))
            self.assertIn('value="Bibata-Modern-Classic-CaramOS"', own.read_text(encoding="utf-8"))
            other = home.parent / "an"
            (other / migration.USER_XSETTINGS).parent.mkdir(parents=True)
            (other / migration.USER_XSETTINGS).write_text(XSETTINGS_1_5_4.replace("Bibata-Modern-Classic", "Adwaita"),
                                                          encoding="utf-8")
            with mock.patch.object(context, "log"):
                migration.xfce_user(context, "an", 1002, other, runtime_root=Path(folder, "run/user"))
            self.assertIn('value="Adwaita"', (other / migration.USER_XSETTINGS).read_text(encoding="utf-8"))

    def test_nothing_changes_without_the_themes(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            context = MigrationContext()
            with mock.patch.object(migration, "update_defaults") as defaults, mock.patch.object(context, "log"):
                migration.run(context, "cinnamon", icons=Path(folder))
            defaults.assert_not_called()
            (Path(folder) / migration.NEW / "cursors").mkdir(parents=True)
            (Path(folder) / migration.NEW / "cursors/wait").write_bytes(b"Xcur")
            self.assertFalse(migration.themes_installed(Path(folder)))
            (Path(folder) / migration.OLD / "cursors").mkdir(parents=True)
            (Path(folder) / migration.OLD / "cursors/left_ptr").write_bytes(b"Xcur")
            self.assertTrue(migration.themes_installed(Path(folder)))


class RunTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.icons = self.root / "icons"
        for theme, name in ((migration.NEW, "wait"), (migration.OLD, "left_ptr")):
            (self.icons / theme / "cursors").mkdir(parents=True)
            (self.icons / theme / "cursors" / name).write_bytes(b"Xcur")
        runtime = self.root / "run/user"
        (runtime / "1000").mkdir(parents=True)
        (runtime / "1000/bus").touch()  # minh is logged in, lan is not
        for name, value in (("QUEUE_DIR", self.root / "login-actions"), ("RUNTIME_ROOT", runtime),
                            ("DCONF_FLAG", self.root / "dconf-update-pending")):
            patcher = mock.patch.object(deferred, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.files = {}
        for name, text in (("OVERRIDE", OVERRIDE_1_5_4), ("DCONF_DEFAULTS", OVERRIDE_1_5_4),
                           ("GREETER", GREETER_1_5_4), ("THEME_SCRIPT", SCRIPT_1_5_4),
                           ("XFCE_DEFAULTS", XSETTINGS_1_5_4)):
            path = self.root / name
            path.write_text(text, encoding="utf-8")
            self.files[name] = path
            patcher = mock.patch.object(migration, name, path)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_migration(self, desktop: str, unattended: bool):
        context = MigrationContext(unattended=unattended)
        users = [("minh", 1000, Path("/home/minh")), ("lan", 1001, Path("/home/lan"))]
        with mock.patch.object(context, "run_command", return_value=done()) as run_command, \
                mock.patch.object(migration.help_applet, "_desktop_users", return_value=users), \
                mock.patch.object(migration, "cinnamon_user") as cinnamon, \
                mock.patch.object(migration, "xfce_user") as xfce, mock.patch.object(context, "log"):
            migration.run(context, desktop, icons=self.icons)
        return run_command, cinnamon, xfce

    def test_defaults_change_and_dconf_waits_for_the_next_start(self) -> None:
        run_command, cinnamon, _xfce = self.run_migration("cinnamon", unattended=False)
        for path in self.files.values():
            self.assertIn("Bibata-Modern-Classic-CaramOS", path.read_text(encoding="utf-8"), path.name)
        commands = [call.args[0] for call in run_command.call_args_list]
        self.assertIn(["glib-compile-schemas", str(migration.SCHEMAS)], commands)
        self.assertNotIn(["dconf", "update"], commands, "minh is logged in: Cinnamon would crash")
        self.assertTrue(deferred.DCONF_FLAG.exists())
        self.assertEqual(["minh", "lan"], [call.args[1] for call in cinnamon.call_args_list])

    def test_an_automatic_update_waits_for_the_next_login(self) -> None:
        _run, cinnamon, _xfce = self.run_migration("cinnamon", unattended=True)
        self.assertEqual(["lan"], [call.args[1] for call in cinnamon.call_args_list])
        queued = json.loads(deferred.queue_file(1000).read_text(encoding="utf-8"))
        self.assertEqual([(migration.MIGRATION, "busy-cursor")],
                         [(entry["migration"], entry["action"]) for entry in queued["actions"]])

    def test_xfce_accounts(self) -> None:
        _run, cinnamon, xfce = self.run_migration("xfce", unattended=False)
        cinnamon.assert_not_called()
        self.assertEqual(["minh", "lan"], [call.args[1] for call in xfce.call_args_list])

    def test_the_next_login_switches_before_the_desktop_starts(self) -> None:
        commands = []

        class Session(deferred.Session):
            def run(self, args, timeout=deferred.COMMAND_TIMEOUT):  # noqa: ANN001
                commands.append(list(args))
                if args[0] == "gsettings" and args[1] == "get":
                    return done(0, "'Bibata-Modern-Classic'\n")
                if args[0] == "xfconf-query" and "-s" not in args:
                    return done(0, "Bibata-Modern-Classic\n")
                return done()

            def log(self, message: str) -> None:
                self.messages.append(message)

        migration.LOGIN_ACTIONS["busy-cursor"](Session("minh", 1000, Path("/home/minh"), "cinnamon", environ={}))
        self.assertIn(["gsettings", "set", "org.cinnamon.desktop.interface", "cursor-theme",
                       "Bibata-Modern-Classic-CaramOS"], commands)
        commands.clear()
        migration.LOGIN_ACTIONS["busy-cursor"](Session("lan", 1001, Path("/home/lan"), "xfce", environ={}))
        self.assertEqual(["xfconf-query", "-c", "xsettings", "-p", "/Gtk/CursorThemeName", "-s",
                          "Bibata-Modern-Classic-CaramOS"], commands[-1])
        self.assertIs(migration.cursor_at_login, deferred.find_action(migration.MIGRATION, "busy-cursor"))


if __name__ == "__main__":
    unittest.main()
