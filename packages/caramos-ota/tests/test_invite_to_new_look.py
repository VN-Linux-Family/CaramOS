"""Accounts from before 1.6.0 on CaramOS's old look are invited to the new one (migration
20261216100000_invite_to_new_look): CaramOS Looks' first-run mark, saying "invite", so the chooser opens once at their
next login with the look they have still on the screen."""

from __future__ import annotations

import importlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update.context import MigrationContext

ROOT = Path(__file__).resolve().parents[1]
MIGRATION_ID = "20261216100000_invite_to_new_look"
MIGRATION_DIR = ROOT / "usr/lib/python3/dist-packages/caramos_ota_update/migrations" / MIGRATION_ID
migration = importlib.import_module(f"caramos_ota_update.migrations.{MIGRATION_ID}.migration")
HELP_APPLET = importlib.import_module("caramos_ota_update.migrations.20261012180000_add_help_applet.migration")
APP = ROOT / "usr/share/caramos-ota/customize"


class InviteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.chooser = base / "firstrun.py"
        self.chooser.write_text("", encoding="utf-8")
        self.homes = {name: base / name for name in ("minh", "lan", "hoa", "tuan", "linh")}
        for home in self.homes.values():
            home.mkdir()
        uid, gid = os.getuid(), os.getgid()
        self.users = [(name, uid, home) for name, home in self.homes.items()]
        self.gid = gid

        def look(name: str, record: dict) -> None:
            folder = self.homes[name] / ".config/caramos/look"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "active.json").write_text(json.dumps(record), encoding="utf-8")

        # minh never opened CaramOS Looks; lan went back to CaramOS (old engine's record); hoa uses Windows; tuan is on
        # the new CaramOS look already; linh is a new account with its own mark from /etc/skel.
        look("lan", {"preset": "caramos", "restore": True, "variant": "light"})
        look("hoa", {"preset": "win-light", "variant": "light", "modules": {"taskbar": {"use": "bar"}}})
        look("tuan", {"preset": "caramos-dark", "variant": "dark", "modules": {"taskbar": {"use": "shelf"}}})
        (self.homes["linh"] / ".config/caramos/look").mkdir(parents=True)
        (self.homes["linh"] / ".config/caramos/look/first-run").write_text("# new account\n", encoding="utf-8")

    def run_migration(self, context: MigrationContext, desktop: str = "cinnamon", system: bool = False) -> list[str]:
        log: list[str] = []
        system_look = Path(self.tmp.name) / "system.json"
        if system:
            system_look.write_text("{}", encoding="utf-8")
        with mock.patch.object(migration, "CHOOSER", self.chooser), \
                mock.patch.object(migration, "SYSTEM_LOOK", system_look), \
                mock.patch.object(HELP_APPLET, "_desktop_users", return_value=self.users), \
                mock.patch.object(context, "log", side_effect=log.append), \
                mock.patch.object(context, "run_command") as run_command:
            migration.run(context, desktop)
        run_command.assert_not_called()
        return log

    def marks(self) -> dict[str, str | None]:
        out = {}
        for name, home in self.homes.items():
            mark = home / ".config/caramos/look/first-run"
            out[name] = mark.read_text(encoding="utf-8") if mark.exists() else None
        return out

    def test_only_accounts_on_the_old_look_are_invited(self) -> None:
        for desktop in ("cinnamon", "xfce"):
            with self.subTest(desktop=desktop):
                self.run_migration(MigrationContext(unattended=True), desktop)
                self.assertEqual({"minh": "invite\n", "lan": "invite\n", "hoa": None, "tuan": None,
                                  "linh": "# new account\n"}, self.marks())
                folder = self.homes["minh"] / ".config/caramos/look"
                self.assertEqual(0o644, (folder / "first-run").stat().st_mode & 0o777)
                self.assertEqual(0o700, (self.homes["minh"] / ".config").stat().st_mode & 0o777)
                # Again: nothing new, nothing doubled.
                self.run_migration(MigrationContext(unattended=True), desktop)
                self.assertEqual("invite\n", self.marks()["minh"])

    def test_an_invitation_is_given_once_even_if_the_migration_runs_again(self) -> None:
        # The chooser deletes the mark when it closes (firstrun._forget): a second run must not ask again.
        self.run_migration(MigrationContext(unattended=True))
        for name in ("minh", "lan"):
            (self.homes[name] / ".config/caramos/look/first-run").unlink()
        log = self.run_migration(MigrationContext(unattended=True))
        self.assertEqual({"minh": None, "lan": None, "hoa": None, "tuan": None, "linh": "# new account\n"},
                         self.marks())
        self.assertTrue(any("minh was invited before" in line for line in log), log)
        stamp = self.homes["minh"] / ".config/caramos/look" / migration.STAMP
        self.assertEqual(0o644, stamp.stat().st_mode & 0o777)
        firstrun = (APP / "firstrun.py").read_text(encoding="utf-8")
        self.assertIn("engine.FIRST_RUN.unlink(missing_ok=True)", firstrun)
        for source in APP.glob("*.py"):
            self.assertNotIn(f'"{migration.STAMP}"', source.read_text(encoding="utf-8"), source.name)

    def test_the_mark_is_the_one_caramos_looks_reads(self) -> None:
        engine = (APP / "engine.py").read_text(encoding="utf-8")
        self.assertIn('FIRST_RUN = CONF / "first-run"', engine)
        self.assertIn('INVITE = "invite"', engine)
        self.assertEqual("invite\n", migration.INVITE)
        firstrun = (APP / "firstrun.py").read_text(encoding="utf-8")
        # The new look is picked on the page, and goes on the screen only with Xong (owner, 22/12).
        self.assertIn('return CLASSIC, "caramos", "dark"', firstrun)
        self.assertIn("return engine.invited() or engine.ACTIVE.exists()", firstrun)
        self.assertEqual(Path("/usr/share/caramos-ota/customize/firstrun.py"), migration.CHOOSER)

    def test_a_link_is_never_followed(self) -> None:
        elsewhere = Path(self.tmp.name) / "elsewhere"
        elsewhere.mkdir()
        (self.homes["minh"] / ".config").symlink_to(elsewhere)
        log = self.run_migration(MigrationContext(unattended=True))
        self.assertEqual([], list(elsewhere.iterdir()))
        self.assertTrue(any(line.startswith("warning: could not invite minh") for line in log), log)
        self.assertEqual("invite\n", self.marks()["lan"])

    def test_nobody_on_a_computer_with_one_look_for_all_or_another_desktop_or_a_dry_run(self) -> None:
        self.run_migration(MigrationContext(unattended=True), system=True)
        self.run_migration(MigrationContext(unattended=True), "gnome")
        self.run_migration(MigrationContext(dry_run=True))
        self.assertEqual({"minh": None, "lan": None, "hoa": None, "tuan": None, "linh": "# new account\n"},
                         self.marks())

    def test_manifest(self) -> None:
        manifest = json.loads((MIGRATION_DIR / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(2, manifest["schema"])
        self.assertEqual("anytime", manifest["unattended"])
        self.assertNotIn("desktops", manifest)  # both editions: no "desktops" (test_migration_desktops)
        for key in ("release", "version", "from_version", "to_version"):
            self.assertNotIn(key, manifest)
        text = json.dumps(manifest, ensure_ascii=False)
        self.assertNotIn("máy này", text)
        self.assertNotIn("Tùy biến", text)


if __name__ == "__main__":
    unittest.main()
