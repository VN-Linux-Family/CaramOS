"""Open and Save dialogs fit the screen on the Xfce edition (migration 20261211140000_xfce_file_dialogs_fit).

GTK 3's file dialog opened 1096x822 for an account without a size of its own: Save and Cancel under the edge of a
768 or 800 px screen, which xfwm4 does not shrink windows to. The package's override gives Xfce sessions 880x560, and
the migration resets an own size that is too tall (GTK saves the size the first time a dialog opens)."""

from __future__ import annotations

import configparser
import importlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update import deferred
from caramos_ota_update.context import MigrationContext

ROOT = Path(__file__).resolve().parents[1]
MIGRATION_ID = "20261211140000_xfce_file_dialogs_fit"
MIGRATION_DIR = ROOT / "usr/lib/python3/dist-packages/caramos_ota_update/migrations" / MIGRATION_ID
OVERRIDE = ROOT / "usr/share/glib-2.0/schemas/60_caramos-ota.gschema.override"
SCHEMA = "org.gtk.Settings.FileChooser"
XFCE_GROUP = f"{SCHEMA}:XFCE"
migration = importlib.import_module(f"caramos_ota_update.migrations.{MIGRATION_ID}.migration")
HELP_APPLET = importlib.import_module("caramos_ota_update.migrations.20261012180000_add_help_applet.migration")

# GTK 3's schema for the key (libgtk-3-common, org.gtk.Settings.FileChooser.gschema.xml).
SCHEMA_XML = f"""<?xml version="1.0" encoding="UTF-8"?>
<schemalist>
  <schema id="{SCHEMA}" path="/org/gtk/settings/file-chooser/">
    <key name="window-size" type="(ii)"><default>(-1, -1)</default><summary>Window size</summary></key>
  </schema>
</schemalist>
"""
# Screens of the computers CaramOS runs on, the Xfce panel (48 px with its margin) and xfwm4's title bar.
SCREENS = ((1366, 768), (1280, 800), (1024, 768))
PANEL = 48
TITLE_BAR = 32


def done(code: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, stdout, stderr)


def override_size() -> tuple[int, int]:
    config = configparser.ConfigParser(interpolation=None, strict=False)
    config.read(OVERRIDE, encoding="utf-8")
    width, height = config[XFCE_GROUP]["window-size"].strip("()").split(",")
    return int(width), int(height)


class OverrideTests(unittest.TestCase):
    def test_xfce_sessions_get_a_size_that_fits(self) -> None:
        width, height = override_size()
        for screen_width, screen_height in SCREENS:
            with self.subTest(screen=(screen_width, screen_height)):
                self.assertLessEqual(width, screen_width)
                self.assertLessEqual(height + TITLE_BAR, screen_height - PANEL)
        self.assertLessEqual(height, migration.TALL, "the migration keeps the default it sets")

    def test_cinnamon_keeps_gtks_own_size(self) -> None:
        config = configparser.ConfigParser(interpolation=None, strict=False)
        config.read(OVERRIDE, encoding="utf-8")
        self.assertNotIn(SCHEMA, config)

    @unittest.skipUnless(shutil.which("glib-compile-schemas") and shutil.which("gsettings"), "GLib tools unavailable")
    def test_glib_picks_it_for_xfce_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / f"{SCHEMA}.gschema.xml").write_text(SCHEMA_XML, encoding="utf-8")
            groups = OVERRIDE.read_text(encoding="utf-8").split("\n[")
            ours = "[" + next(group for group in groups if group.startswith(XFCE_GROUP + "]"))
            (directory / "60_caramos-ota.gschema.override").write_text(ours, encoding="utf-8")
            subprocess.run(["glib-compile-schemas", "--strict", str(directory)], check=True, capture_output=True)

            def value(desktop: str) -> str:
                env = dict(os.environ, GSETTINGS_SCHEMA_DIR=str(directory), GSETTINGS_BACKEND="memory",
                           XDG_CURRENT_DESKTOP=desktop)
                return subprocess.run(["gsettings", "get", SCHEMA, "window-size"], env=env, check=True, text=True,
                                      capture_output=True).stdout.strip()

            self.assertEqual("(880, 560)", value("XFCE"))
            self.assertEqual("(-1, -1)", value("X-Cinnamon"))


class HeightTests(unittest.TestCase):
    def test_dconf_values(self) -> None:
        self.assertEqual(822, migration.own_height("(1096, 822)\n"))
        self.assertEqual(560, migration.own_height("(880,560)"))
        self.assertEqual(-1, migration.own_height("(-1, -1)"))
        for value in ("", "@(ii) nothing", "(1, 2, 3)", "'(1096, 822)'"):
            with self.subTest(value=value):
                self.assertIsNone(migration.own_height(value))


class UserTests(unittest.TestCase):
    """An account that is not logged in changes at once."""

    def user(self, own: str, logged_in: bool = False, read_code: int = 0):
        context = MigrationContext(unattended=True)
        env = {"HOME": "/home/minh"}
        with mock.patch.object(HELP_APPLET, "_user_environment", return_value=env), \
                mock.patch.object(HELP_APPLET, "_gsettings", return_value=done()) as gsettings, \
                mock.patch.object(context, "run_command", return_value=done(read_code, own)) as run_command, \
                mock.patch.object(context, "log") as log:
            migration.file_dialog_user(context, "minh", 1000, Path("/home/minh"))
        self.assertEqual(["runuser", "-u", "minh", "--", "dconf", "read", "/org/gtk/settings/file-chooser/window-size"],
                         run_command.call_args.args[0])
        return gsettings, log

    def test_a_tall_size_goes(self) -> None:
        gsettings, log = self.user("(1096, 822)\n")
        self.assertEqual(["reset", SCHEMA, "window-size"], gsettings.call_args.args[2])
        self.assertIn("the new default applies", log.call_args.args[0])

    def test_a_size_that_fits_or_none_stays(self) -> None:
        for own in ("(900, 600)\n", "(1200, 680)\n", "(-1, -1)\n", "", "something else\n"):
            with self.subTest(own=own):
                gsettings, _log = self.user(own)
                gsettings.assert_not_called()

    def test_a_failed_read_changes_nothing(self) -> None:
        gsettings, _log = self.user("(1096, 822)\n", read_code=1)
        gsettings.assert_not_called()


class LoginTests(unittest.TestCase):
    """A user who was logged in: at the next login, before any app of the old session can save the tall size again."""

    def session(self, own: str, desktop: str = "xfce") -> tuple[deferred.Session, list[list[str]]]:
        calls: list[list[str]] = []

        def run(args, timeout=deferred.COMMAND_TIMEOUT):
            calls.append([str(part) for part in args])
            return done(0, own) if args[:2] == ["dconf", "read"] else done()

        session = deferred.Session("minh", 1000, Path("/home/minh"), desktop, environ={})
        session.run = run
        return session, calls

    def test_registered(self) -> None:
        self.assertIs(migration.file_dialog_at_login, migration.LOGIN_ACTIONS[migration.STEP])
        self.assertIs(migration.file_dialog_at_login, deferred.find_action(MIGRATION_ID, migration.STEP))

    def test_a_tall_size_goes_at_login(self) -> None:
        session, calls = self.session("(1096, 822)\n")
        with mock.patch("sys.stderr"):
            migration.file_dialog_at_login(session)
        self.assertEqual([["dconf", "read", "/org/gtk/settings/file-chooser/window-size"],
                          ["gsettings", "reset", SCHEMA, "window-size"]], calls)

    def test_a_size_that_fits_stays(self) -> None:
        session, calls = self.session("(900, 600)\n")
        with mock.patch("sys.stderr"):
            migration.file_dialog_at_login(session)
        self.assertEqual([["dconf", "read", "/org/gtk/settings/file-chooser/window-size"]], calls)

    def test_cinnamon_is_left_alone(self) -> None:
        session, calls = self.session("(1096, 822)\n", "cinnamon")
        migration.file_dialog_at_login(session)
        self.assertEqual([], calls)


class RunTests(unittest.TestCase):
    USERS = [("minh", 1000, Path("/home/minh")), ("lan", 1001, Path("/home/lan"))]

    def run_migration(self, context: MigrationContext, desktop: str, logged_in=()):
        with mock.patch.object(migration, "file_dialog_user") as user, \
                mock.patch.object(HELP_APPLET, "_desktop_users", return_value=self.USERS), \
                mock.patch.object(deferred, "logged_in", side_effect=lambda uid, *a, **k: uid in logged_in), \
                mock.patch.object(deferred, "queue_for_login") as queue, \
                mock.patch.object(context, "run_command") as run_command, \
                mock.patch.object(context, "log"):
            migration.run(context, desktop)
        run_command.assert_not_called()
        return [call.args[1] for call in user.call_args_list], [call.args[1:] for call in queue.call_args_list]

    def test_every_xfce_account_that_is_not_logged_in_changes_now(self) -> None:
        now, queued = self.run_migration(MigrationContext(unattended=True), "xfce")
        self.assertEqual(["minh", "lan"], now)
        self.assertEqual([], queued)

    def test_a_logged_in_user_waits_for_the_next_login_whichever_way_the_update_came(self) -> None:
        for unattended in (True, False):
            with self.subTest(unattended=unattended):
                now, queued = self.run_migration(MigrationContext(unattended=unattended), "xfce", logged_in={1000})
                self.assertEqual(["lan"], now)
                self.assertEqual([(MIGRATION_ID, "file-dialog-size", "minh", 1000)], queued)

    def test_cinnamon_is_left_alone(self) -> None:
        self.assertEqual(([], []), self.run_migration(MigrationContext(unattended=True), "cinnamon", logged_in={1000}))

    def test_a_dry_run_changes_nothing(self) -> None:
        now, _queued = self.run_migration(MigrationContext(dry_run=True), "xfce")
        self.assertEqual([], now)


class ManifestTests(unittest.TestCase):
    def test_manifest(self) -> None:
        manifest = json.loads((MIGRATION_DIR / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual("anytime", manifest["unattended"], "a dialog reads the size each time it opens")
        self.assertEqual(["xfce"], manifest["desktops"])
        for key in ("title", "summary", "title_en", "summary_en", "size", "size_en"):
            self.assertTrue(manifest[key].strip(), key)
        self.assertEqual(len(manifest["release_notes_vi"]), len(manifest["release_notes_en"]))


if __name__ == "__main__":
    unittest.main()
