"""A timed screenshot for open menus (ticket H-1250): `caramos-print-screen --delay 5` ticks each second, takes the
whole screen with a shutter sound and copies it as Print Screen does. Ctrl+Print runs it on Xfce (the ISO's
shortcuts, migration 20261205100200), and "Screenshot in 5 Seconds" in the menu on both editions."""

from __future__ import annotations

import configparser
import importlib
import importlib.machinery
import importlib.util
import json
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update.context import MigrationContext

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
HELPER = ROOT / "usr/bin/caramos-print-screen"
ENTRY = ROOT / "usr/share/applications/caramos-timed-screenshot.desktop"
SHORTCUTS_1_5_0 = (ROOT / "tests/data/xfce4-keyboard-shortcuts.xml-1.5.0").read_text(encoding="utf-8")
ISO_XFCE = REPO / "config/includes.chroot.xfce/etc/xdg/caramos-xfce/xfce4/xfconf/xfce-perchannel-xml/xfce4-keyboard-shortcuts.xml"
migration = importlib.import_module("caramos_ota_update.migrations.20261205100200_xfce_timed_screenshot.migration")


def load_helper() -> types.ModuleType:
    """caramos-print-screen with a stand-in for gi: the tests need neither GTK nor a display."""

    gi = types.ModuleType("gi")
    gi.require_version = lambda *_args: None
    repository = types.ModuleType("gi.repository")
    for name in ("Gdk", "Gio", "GLib", "Gtk"):
        setattr(repository, name, mock.MagicMock(name=name))
    gi.repository = repository
    loader = importlib.machinery.SourceFileLoader("caramos_print_screen", str(HELPER))
    spec = importlib.util.spec_from_loader("caramos_print_screen", loader)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, {"gi": gi, "gi.repository": repository}):
        loader.exec_module(module)
    return module


class DelayTests(unittest.TestCase):
    def setUp(self) -> None:
        self.helper = load_helper()

    def test_the_delay_option(self) -> None:
        self.assertEqual(0, self.helper.parse_args([]).delay)
        self.assertEqual(5, self.helper.parse_args(["--delay", "5"]).delay)
        for bad in ("-1", "61", "five"):
            with mock.patch("sys.stderr"), self.assertRaises(SystemExit):
                self.helper.parse_args(["--delay", bad])

    def test_a_tick_each_second_after_a_notification_that_goes_first(self) -> None:
        with mock.patch.object(self.helper, "play") as play, mock.patch.object(self.helper, "notify") as notify:
            sleep = mock.Mock()
            self.helper.count_down(5, sleep=sleep)
        self.assertEqual([mock.call(self.helper.TICK)] * 5, play.call_args_list)
        self.assertEqual([mock.call(1)] * 5, sleep.call_args_list)
        notify.assert_called_once()
        summary, _body, shown_ms = notify.call_args.args
        self.assertEqual("Screenshot in 5 seconds", summary)
        # The notification must be gone before the picture: it would be in it, over the menu being taken.
        self.assertLess(shown_ms, self.helper.COUNTDOWN_NOTICE_FROM * 1000)

    def test_a_short_delay_has_no_notification(self) -> None:
        with mock.patch.object(self.helper, "play") as play, mock.patch.object(self.helper, "notify") as notify:
            self.helper.count_down(3, sleep=mock.Mock())
        notify.assert_not_called()
        self.assertEqual(3, play.call_count)

    def test_sounds_play_without_waiting_and_never_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sound = Path(tmp) / "tick.oga"
            with mock.patch.object(self.helper.subprocess, "Popen") as popen:
                self.helper.play(sound)  # no file
                popen.assert_not_called()
                sound.write_bytes(b"OggS")
                with mock.patch.object(self.helper.shutil, "which", side_effect=lambda name: f"/usr/bin/{name}"):
                    self.helper.play(sound)
                self.assertEqual(["/usr/bin/paplay", str(sound)], popen.call_args.args[0])
                self.assertTrue(popen.call_args.kwargs["start_new_session"])
                with mock.patch.object(self.helper.shutil, "which",
                                       side_effect=lambda name: "/usr/bin/pw-play" if name == "pw-play" else None):
                    self.helper.play(sound)
                self.assertEqual(["/usr/bin/pw-play", str(sound)], popen.call_args.args[0])
                popen.reset_mock()
                with mock.patch.object(self.helper.shutil, "which", return_value=None):
                    self.helper.play(sound)
                popen.assert_not_called()
                popen.side_effect = OSError("broken")
                with mock.patch.object(self.helper.shutil, "which", side_effect=lambda name: f"/usr/bin/{name}"):
                    self.helper.play(sound)  # does not raise: the picture matters more than the sound

    def run_main(self, argv: list[str]) -> list[str]:
        order: list[str] = []
        display = mock.Mock()
        display.supports_clipboard_persistence.return_value = True
        self.helper.Gdk.Display.get_default.return_value = display
        with mock.patch.object(self.helper, "count_down", side_effect=lambda s: order.append(f"count {s}")), \
                mock.patch.object(self.helper, "capture", side_effect=lambda: order.append("capture") or object()), \
                mock.patch.object(self.helper, "play", side_effect=lambda sound: order.append(sound.name)), \
                mock.patch.object(self.helper, "notify", side_effect=lambda *a: order.append("notify")):
            self.assertEqual(0, self.helper.main(argv))
        return order

    def test_delayed_the_shutter_sounds_when_the_screen_is_taken(self) -> None:
        self.assertEqual(["count 5", "capture", "camera-shutter.oga", "notify"], self.run_main(["--delay", "5"]))

    def test_print_screen_itself_stays_silent_and_at_once(self) -> None:
        self.assertEqual(["capture", "notify"], self.run_main([]))

    def test_the_sounds_of_sound_theme_freedesktop(self) -> None:
        self.assertEqual(Path("/usr/share/sounds/freedesktop/stereo"), self.helper.SOUNDS)
        self.assertEqual({"audio-volume-change.oga", "camera-shutter.oga"},
                         {self.helper.TICK.name, self.helper.SHUTTER.name})


class MenuEntryTests(unittest.TestCase):
    def test_the_entry(self) -> None:
        parser = configparser.ConfigParser(interpolation=None)
        parser.optionxform = str
        parser.read(ENTRY, encoding="utf-8")
        entry = parser["Desktop Entry"]
        self.assertEqual("caramos-print-screen --delay 5", entry["Exec"])
        self.assertEqual("Chụp màn hình sau 5 giây", entry["Name[vi]"])
        self.assertNotIn("OnlyShowIn", entry, "both editions")
        self.assertIn("hẹn giờ", entry["Keywords"])
        self.assertIn("usr/share/applications/caramos-timed-screenshot.desktop usr/share/applications/",
                      (ROOT / "debian/install").read_text(encoding="utf-8"))


class XfceDefaultsTests(unittest.TestCase):
    def assert_after_print_screen(self, before: str) -> None:
        new = migration.xfce_defaults_updated(before)
        lines = new.splitlines()
        self.assertEqual(lines.index("      " + migration.XFCE_PROPERTY), lines.index("      " + migration.PRINT) + 1)
        self.assertEqual("", migration.xfce_defaults_updated(new), "once")

    def test_after_print_screen(self) -> None:
        # The shortcuts since Print runs caramos-print-screen, made from the file in tests/data: the source package
        # that Launchpad builds and tests has no config/.
        flameshot = '<property name="Print" type="string" value="flameshot gui"/>'
        self.assertEqual(1, SHORTCUTS_1_5_0.count(flameshot))
        self.assert_after_print_screen(SHORTCUTS_1_5_0.replace(flameshot, migration.PRINT))

    @unittest.skipUnless(ISO_XFCE.is_file(), "the source package has no config/")
    def test_after_print_screen_in_the_iso_file(self) -> None:
        self.assert_after_print_screen(
            ISO_XFCE.read_text(encoding="utf-8").replace(f"      {migration.XFCE_PROPERTY}\n", ""))

    @unittest.skipUnless(ISO_XFCE.is_file(), "the source package has no config/")
    def test_new_installs_have_it(self) -> None:
        text = ISO_XFCE.read_text(encoding="utf-8")
        self.assertEqual(1, text.count(migration.XFCE_PROPERTY))
        self.assertEqual("", migration.xfce_defaults_updated(text))

    def test_1_5_0_where_print_still_ran_flameshot(self) -> None:
        new = migration.xfce_defaults_updated(SHORTCUTS_1_5_0)
        self.assertIn(migration.XFCE_PROPERTY, new)
        self.assertEqual(len(SHORTCUTS_1_5_0) + len(migration.XFCE_PROPERTY) + 1 + 6, len(new))

    def test_someone_elses_ctrl_print_stays(self) -> None:
        theirs = SHORTCUTS_1_5_0.replace(
            '<property name="Print"', '<property name="&lt;Control&gt;Print" type="string" value="gimp"/>\n'
            '      <property name="Print"', 1)
        self.assertEqual("", migration.xfce_defaults_updated(theirs))
        self.assertEqual("", migration.xfce_defaults_updated("<channel>not the shortcuts</channel>"))

    def test_the_defaults_file_is_written_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "xfce4-keyboard-shortcuts.xml"
            path.write_text(SHORTCUTS_1_5_0, encoding="utf-8")
            context = MigrationContext()
            with mock.patch.object(context, "log"):
                migration.xfce_defaults(context, path)
                first = path.read_text(encoding="utf-8")
                migration.xfce_defaults(context, path)
                migration.xfce_defaults(context, Path(tmp) / "missing.xml")
            self.assertIn(migration.XFCE_PROPERTY, first)
            self.assertEqual(first, path.read_text(encoding="utf-8"))


class XfceUserTests(unittest.TestCase):
    def test_the_plan(self) -> None:
        mine = {"/commands/custom/Print": "caramos-print-screen"}
        self.assertEqual("set", migration.xfce_plan(mine))
        self.assertIn("first login", migration.xfce_plan({"/commands/default/Print": "caramos-print-screen"}))
        self.assertIn("already", migration.xfce_plan({**mine, "/commands/custom/<Primary>Print": migration.COMMAND}))
        for key in ("<Primary>Print", "<Control>Print", "<Ctrl>Print"):
            self.assertIn("something else", migration.xfce_plan({**mine, f"/commands/custom/{key}": "gimp"}), key)
        self.assertIn("something else", migration.xfce_plan({**mine, "/xfwm4/custom/<Primary>Print": "close"}))

    def user(self, listing: str, logged_in: bool) -> list[list[str]]:
        commands: list[list[str]] = []

        def run(args, *, allow_fail=False, env=None):  # noqa: ANN001
            commands.append(list(args))
            return subprocess.CompletedProcess(args, 0, listing if "-l" in args else "", "")

        context = MigrationContext()
        with mock.patch.object(context, "run_command", side_effect=run), mock.patch.object(context, "log"), \
                mock.patch.object(migration.clipboard, "_logged_in", return_value=logged_in):
            migration.xfce_user(context, "minh", 1000)
        return commands

    def test_a_user_with_their_own_shortcuts_gets_ctrl_print(self) -> None:
        listing = "/commands/custom/Print        caramos-print-screen\n"
        for logged_in in (True, False):
            commands = self.user(listing, logged_in)
            self.assertEqual(["runuser", "-u", "minh", "--"], commands[-1][:4])
            self.assertEqual(not logged_in, "dbus-run-session" in commands[-1])
            self.assertEqual(["-p", "/commands/custom/<Primary>Print", "-n", "-t", "string", "-s", migration.COMMAND],
                             commands[-1][-7:])

    def test_a_user_whose_ctrl_print_is_theirs(self) -> None:
        commands = self.user("/commands/custom/Print  caramos-print-screen\n/commands/custom/<Primary>Print  gimp\n",
                             True)
        self.assertEqual(1, len(commands), "only the listing")

    def test_cinnamon_has_the_menu_entry_only(self) -> None:
        context = MigrationContext()
        with mock.patch.object(context, "run_command") as run, mock.patch.object(context, "log") as log, \
                mock.patch.object(context, "write_file_if_changed") as write:
            migration.run(context, desktop="cinnamon")
        run.assert_not_called()
        write.assert_not_called()
        self.assertIn("menu", log.call_args.args[0])

    def test_the_manifest(self) -> None:
        manifest = json.loads((Path(migration.__file__).parent / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(["xfce"], manifest["desktops"])
        self.assertEqual("anytime", manifest["unattended"])
        self.assertEqual(len(manifest["release_notes_vi"]), len(manifest["release_notes_en"]))
        self.assertIn("Ctrl+PrtSc", manifest["summary"])


if __name__ == "__main__":
    unittest.main()
