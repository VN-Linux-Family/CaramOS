"""CaramOS: Linux Mint's Update Manager no longer starts at login (autostart entry with Hidden=true for Xfce and
Cinnamon) and is out of the menu (a copy in /usr/local/share/applications with NoDisplay=true). The package's own
files are never edited and a running mintUpdate is never stopped."""

from __future__ import annotations

import configparser
import importlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MIGRATION_ID = "20261213170000_hide_mint_update"
FOLDER = ROOT / "usr/lib/python3/dist-packages/caramos_ota_update/migrations" / MIGRATION_ID
migration = importlib.import_module(f"caramos_ota_update.migrations.{MIGRATION_ID}.migration")

# /usr/share/applications/mintupdate.desktop of the mintupdate package.
MINTUPDATE = """[Desktop Entry]
Name=Update Manager
Name[vi]=Quản lý cập nhật
Comment=Update your system
Exec=mintupdate
Icon=mintupdate
Terminal=false
Type=Application
Categories=System;
"""
AUTOSTART = ("etc/xdg/caramos-xfce/autostart/mintupdate.desktop", "etc/xdg/xdg-cinnamon/autostart/mintupdate.desktop")
MENU = "usr/local/share/applications/mintupdate.desktop"


def entry(text: str) -> dict[str, str]:
    """The keys of the [Desktop Entry] group; fails on a key that appears twice."""

    parser = configparser.ConfigParser(interpolation=None, strict=True)
    parser.optionxform = str  # type: ignore[assignment]
    parser.read_string(text)
    return dict(parser["Desktop Entry"])


class HideMintUpdateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.applications = self.root / "usr/share/applications"
        self.applications.mkdir(parents=True)
        self.source = self.applications / "mintupdate.desktop"
        self.source.write_text(MINTUPDATE, encoding="utf-8")
        self.context = mock.Mock(dry_run=False)

    def tearDown(self) -> None:
        shutil.rmtree(self.root)

    def run_migration(self) -> list[Path]:
        """Runs it against the temp root only (never the real /etc and /usr) and returns every path it wrote."""

        written: list[Path] = []
        original = migration.lighten._write

        def record(context: object, path: Path, *args: object, **kwargs: object) -> None:
            written.append(Path(path))
            original(context, path, *args, **kwargs)

        with mock.patch.object(migration.lighten, "_write", side_effect=record), \
                mock.patch.object(migration, "start_notice_unit"):
            migration.run(self.context, tuple(self.root / Path(path).parent for path in AUTOSTART),
                          self.applications, self.root / "usr/local/share/applications")
        return written

    def files(self) -> list[str]:
        return sorted(str(path.relative_to(self.root)) for path in self.root.rglob("*") if path.is_file())

    def logged(self) -> str:
        return "\n".join(str(call.args[0]) for call in self.context.log.call_args_list)

    def test_manifest(self) -> None:
        manifest = json.loads((FOLDER / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(2, manifest["schema"])
        self.assertEqual("anytime", manifest["unattended"])
        self.assertNotIn("desktops", manifest)  # both editions

    def test_the_tray_does_not_start_on_either_desktop(self) -> None:
        self.run_migration()
        for path in AUTOSTART:
            file = self.root / path
            values = entry(file.read_text(encoding="utf-8"))
            self.assertEqual("true", values["Hidden"])
            self.assertEqual("Application", values["Type"])
            self.assertEqual("Update Manager", values["Name"])
            self.assertEqual("mintupdate-launcher", values["Exec"])
            self.assertEqual(0o644, file.stat().st_mode & 0o777)

    def test_the_menu_entry_is_hidden_in_a_copy(self) -> None:
        self.run_migration()
        text = (self.root / MENU).read_text(encoding="utf-8")
        values = entry(text)
        self.assertEqual("true", values["NoDisplay"])
        # Everything else of the package's entry is kept, in Vietnamese too.
        for line in MINTUPDATE.splitlines()[1:]:
            self.assertIn(line + "\n", text)
        self.assertEqual(0o644, (self.root / MENU).stat().st_mode & 0o777)

    def test_the_packages_file_is_not_changed(self) -> None:
        self.run_migration()
        self.assertEqual(MINTUPDATE, self.source.read_text(encoding="utf-8"))

    def test_second_run_changes_nothing(self) -> None:
        self.run_migration()
        before = {name: (self.root / name).read_bytes() for name in self.files()}
        self.run_migration()
        self.assertEqual(before, {name: (self.root / name).read_bytes() for name in self.files()})
        self.assertEqual(1, (self.root / MENU).read_text(encoding="utf-8").count("NoDisplay="))

    def test_without_the_package_file_the_menu_is_skipped(self) -> None:
        self.source.unlink()
        written = self.run_migration()
        self.assertFalse((self.root / MENU).exists())
        self.assertEqual(sorted(AUTOSTART), self.files())  # the tray is hidden all the same
        self.assertEqual(2, len(written))
        self.assertIn("no ", self.logged())

    def test_an_existing_no_display_is_replaced(self) -> None:
        for original in (MINTUPDATE + "NoDisplay=false\n", MINTUPDATE.replace("Type=", "NoDisplay=false\nType="),
                         MINTUPDATE + "NoDisplay=true\n"):
            self.source.write_text(original, encoding="utf-8")
            self.run_migration()
            text = (self.root / MENU).read_text(encoding="utf-8")
            self.assertEqual(1, text.count("NoDisplay"))
            self.assertEqual("true", entry(text)["NoDisplay"])

    def test_no_display_goes_into_the_desktop_entry_group(self) -> None:
        original = "[Desktop Entry]\nName=X\nNoDisplay=false\nExec=x\n\n[Desktop Action New]\nName=New\nExec=x --new\n"
        text = migration.without_display(original)
        self.assertEqual("true", entry(text)["NoDisplay"])
        self.assertIn("\nNoDisplay=true\n\n[Desktop Action New]\nName=New\nExec=x --new\n", text)
        self.assertEqual(1, text.count("NoDisplay"))
        self.assertEqual("", migration.without_display("Name=X\nExec=x\n"))

    def test_nothing_is_written_outside_the_temp_root(self) -> None:
        written = self.run_migration()
        self.assertEqual(3, len(written))
        for path in written:
            self.assertTrue(path.is_relative_to(self.root), f"{path} is outside {self.root}")
        self.assertEqual(sorted([*AUTOSTART, MENU, "usr/share/applications/mintupdate.desktop"]), self.files())
        # No command runs (it never stops mintUpdate), and the context is the only thing it talks to.
        self.context.run_command.assert_not_called()

    def test_the_default_places(self) -> None:
        self.assertEqual((Path("/etc/xdg/caramos-xfce/autostart"), Path("/etc/xdg/xdg-cinnamon/autostart")),
                         migration.AUTOSTART_DIRS)
        self.assertEqual(Path("/usr/share/applications"), migration.APPLICATIONS)
        self.assertEqual(Path("/usr/local/share/applications"), migration.LOCAL_APPLICATIONS)


if __name__ == "__main__":
    unittest.main()


class StartNoticeUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.context = mock.Mock(dry_run=False)
        self.unit = mock.patch.object(migration, "NOTICE_UNIT_FILE", mock.Mock(exists=lambda: True))
        self.unit.start()

    def tearDown(self) -> None:
        self.unit.stop()

    def test_reloads_and_starts_for_each_running_user_manager(self) -> None:
        ok = mock.Mock(returncode=0, stderr="")
        menu = migration.files_new_menu
        with mock.patch.object(menu, "_desktop_users", return_value=[("ana", 1000), ("ben", 1001)]), \
                mock.patch.object(menu, "_user_manager_running", side_effect=lambda uid: uid == 1000), \
                mock.patch.object(menu, "_systemctl", return_value=ok) as systemctl:
            migration.start_notice_unit(self.context)
        self.assertEqual([mock.call("ana", 1000, "daemon-reload"),
                          mock.call("ana", 1000, "start", migration.NOTICE_UNIT)], systemctl.call_args_list)

    def test_a_failed_start_is_logged_only(self) -> None:
        bad = mock.Mock(returncode=1, stderr="Unit not found")
        menu = migration.files_new_menu
        with mock.patch.object(menu, "_desktop_users", return_value=[("ana", 1000)]), \
                mock.patch.object(menu, "_user_manager_running", return_value=True), \
                mock.patch.object(menu, "_systemctl", return_value=bad):
            migration.start_notice_unit(self.context)
        self.assertIn("next login", self.context.log.call_args[0][0])

    def test_dry_run_changes_nothing(self) -> None:
        self.context.dry_run = True
        with mock.patch.object(migration.files_new_menu, "_systemctl") as systemctl:
            migration.start_notice_unit(self.context)
        systemctl.assert_not_called()
