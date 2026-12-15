"""CaramOS Looks' Cinnamon extension on for every account (migration 20261211160000_look_extension_for_everyone).

The extension turns CaramOS's khế on the Start button on hover. CaramOS Looks and the first-login chooser switch it on for
the accounts that use them; this switches it on for accounts from before 1.6.0 too (design 7.9)."""

from __future__ import annotations

import importlib
import json
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update import deferred
from caramos_ota_update.context import MigrationContext

ROOT = Path(__file__).resolve().parents[1]
MIGRATION_ID = "20261211160000_look_extension_for_everyone"
MIGRATION_DIR = ROOT / "usr/lib/python3/dist-packages/caramos_ota_update/migrations" / MIGRATION_ID
migration = importlib.import_module(f"caramos_ota_update.migrations.{MIGRATION_ID}.migration")
HELP_APPLET = importlib.import_module("caramos_ota_update.migrations.20261012180000_add_help_applet.migration")
UUID = "caramos-look@caramos"


def done(code: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, stdout, stderr)


class ValueTests(unittest.TestCase):
    def test_gsettings_text(self) -> None:
        self.assertEqual([], migration.enabled("@as []\n"))
        self.assertEqual([], migration.enabled("[]"))
        self.assertEqual(["a@b", "c@d"], migration.enabled("['a@b', 'c@d']\n"))
        self.assertIsNone(migration.enabled(""))
        self.assertIsNone(migration.enabled("No such schema “org.cinnamon”"))

    def test_ours_goes_after_the_others(self) -> None:
        self.assertEqual(f"['a@b', '{UUID}']", migration.with_ours(["a@b"]))
        self.assertEqual(f"['{UUID}']", migration.with_ours([]))

    def test_the_extension_is_the_one_the_package_installs(self) -> None:
        install = (ROOT / "debian/install").read_text(encoding="utf-8")
        self.assertIn(f"usr/share/caramos-ota/customize/extension/{UUID} usr/share/cinnamon/extensions/", install)
        self.assertEqual(Path("/usr/share/cinnamon/extensions") / UUID / "metadata.json", migration.EXTENSION)
        meta = json.loads((ROOT / "usr/share/caramos-ota/customize/extension" / UUID / "metadata.json")
                          .read_text(encoding="utf-8"))
        self.assertEqual(UUID, meta["uuid"])
        engine = (ROOT / "usr/share/caramos-ota/customize/engine.py").read_text(encoding="utf-8")
        self.assertIn(f'EXT_UUID = "{UUID}"', engine)


class SwitchOnTests(unittest.TestCase):
    def switch(self, value: str | None, write_ok: bool = True):
        writes: list[str] = []
        logs: list[str] = []

        def write(new: str) -> tuple[bool, str]:
            writes.append(new)
            return write_ok, "" if write_ok else "dconf: permission denied"

        changed = migration.switch_on(lambda: value, write, logs.append, "minh")
        return changed, writes, logs

    def test_added_after_the_ones_there(self) -> None:
        changed, writes, _logs = self.switch("['transparent-panels@germanfr']\n")
        self.assertTrue(changed)
        self.assertEqual([f"['transparent-panels@germanfr', '{UUID}']"], writes)
        changed, writes, _logs = self.switch("@as []\n")
        self.assertEqual([f"['{UUID}']"], writes)

    def test_already_on_or_unreadable_changes_nothing(self) -> None:
        for value in (f"['{UUID}']\n", f"['a@b', '{UUID}']", None, "garbage"):
            with self.subTest(value=value):
                changed, writes, _logs = self.switch(value)
                self.assertFalse(changed)
                self.assertEqual([], writes)

    def test_a_failed_write_is_logged(self) -> None:
        changed, _writes, logs = self.switch("@as []", write_ok=False)
        self.assertFalse(changed)
        self.assertIn("warning", logs[-1])


class UserTests(unittest.TestCase):
    def test_an_account_that_is_not_logged_in_changes_at_once(self) -> None:
        calls = []

        def gsettings(username, env, args):
            calls.append(args)
            return done(0, "['a@b']\n") if args[0] == "get" else done()

        with mock.patch.object(HELP_APPLET, "_user_environment", return_value={"HOME": "/home/minh"}), \
                mock.patch.object(HELP_APPLET, "_gsettings", side_effect=gsettings):
            migration.extension_user("minh", 1000, Path("/home/minh"), lambda message: None)
        self.assertEqual([["get", "org.cinnamon", "enabled-extensions"],
                          ["set", "org.cinnamon", "enabled-extensions", f"['a@b', '{UUID}']"]], calls)


class LoginTests(unittest.TestCase):
    def session(self, value: str, desktop: str = "cinnamon") -> tuple[deferred.Session, list[list[str]]]:
        calls: list[list[str]] = []

        def run(args, timeout=deferred.COMMAND_TIMEOUT):
            calls.append([str(part) for part in args])
            return done(0, value) if args[:2] == ["gsettings", "get"] else done()

        session = deferred.Session("minh", 1000, Path("/home/minh"), desktop, environ={})
        session.run = run
        return session, calls

    def test_registered(self) -> None:
        self.assertIs(migration.extension_at_login, migration.LOGIN_ACTIONS[migration.STEP])
        self.assertIs(migration.extension_at_login, deferred.find_action(MIGRATION_ID, migration.STEP))

    def test_on_at_the_next_login(self) -> None:
        session, calls = self.session("@as []\n")
        with mock.patch.object(migration, "EXTENSION", mock.Mock(exists=lambda: True)), mock.patch("sys.stderr"):
            migration.extension_at_login(session)
        self.assertEqual([["gsettings", "get", "org.cinnamon", "enabled-extensions"],
                          ["gsettings", "set", "org.cinnamon", "enabled-extensions", f"['{UUID}']"]], calls)

    def test_xfce_or_no_extension_is_left_alone(self) -> None:
        for desktop, exists in (("xfce", True), ("cinnamon", False)):
            with self.subTest(desktop=desktop, exists=exists):
                session, calls = self.session("@as []\n", desktop)
                with mock.patch.object(migration, "EXTENSION", mock.Mock(exists=lambda e=exists: e)):
                    migration.extension_at_login(session)
                self.assertEqual([], calls)


class RunTests(unittest.TestCase):
    USERS = [("minh", 1000, Path("/home/minh")), ("lan", 1001, Path("/home/lan"))]

    def run_migration(self, context: MigrationContext, desktop: str, logged_in=(), exists: bool = True):
        with mock.patch.object(migration, "extension_user") as user, \
                mock.patch.object(migration, "EXTENSION", mock.Mock(exists=lambda: exists)), \
                mock.patch.object(HELP_APPLET, "_desktop_users", return_value=self.USERS), \
                mock.patch.object(deferred, "logged_in", side_effect=lambda uid, *a, **k: uid in logged_in), \
                mock.patch.object(deferred, "queue_for_login") as queue, \
                mock.patch.object(context, "run_command") as run_command, \
                mock.patch.object(context, "log"):
            migration.run(context, desktop)
        run_command.assert_not_called()
        return [call.args[0] for call in user.call_args_list], [call.args[1:] for call in queue.call_args_list]

    def test_accounts_that_are_not_logged_in_change_now(self) -> None:
        self.assertEqual((["minh", "lan"], []), self.run_migration(MigrationContext(unattended=True), "cinnamon"))

    def test_a_logged_in_user_waits_for_the_next_login(self) -> None:
        for unattended in (True, False):
            with self.subTest(unattended=unattended):
                now, queued = self.run_migration(MigrationContext(unattended=unattended), "cinnamon", logged_in={1000})
                self.assertEqual(["lan"], now)
                self.assertEqual([(MIGRATION_ID, "look-extension", "minh", 1000)], queued)

    def test_xfce_a_missing_extension_or_a_dry_run_changes_nothing(self) -> None:
        self.assertEqual(([], []), self.run_migration(MigrationContext(unattended=True), "xfce", logged_in={1000}))
        self.assertEqual(([], []), self.run_migration(MigrationContext(unattended=True), "cinnamon", exists=False))
        self.assertEqual([], self.run_migration(MigrationContext(dry_run=True), "cinnamon")[0])


class ManifestTests(unittest.TestCase):
    def test_manifest(self) -> None:
        manifest = json.loads((MIGRATION_DIR / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual("anytime", manifest["unattended"], "a logged-in user waits for the next login")
        self.assertEqual(["cinnamon"], manifest["desktops"])
        for key in ("title", "summary", "title_en", "summary_en", "size", "size_en"):
            self.assertTrue(manifest[key].strip(), key)
        self.assertEqual(len(manifest["release_notes_vi"]), len(manifest["release_notes_en"]))
        for name in ("CaramOS Looks", "Tùy biến"):
            self.assertNotIn(name, json.dumps(manifest, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
