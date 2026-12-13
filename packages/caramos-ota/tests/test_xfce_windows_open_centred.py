"""CaramOS Xfce: new windows open in the middle of the screen. xfwm4's placement ratio becomes 100 in the system
default and for each account still at Mint's 20 with the windows centred."""

from __future__ import annotations

import importlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update.context import MigrationContext

migration = importlib.import_module(
    "caramos_ota_update.migrations.20261213200000_xfce_windows_open_centred.migration")
FOLDER = Path(migration.__file__).parent
REPO = Path(__file__).resolve().parents[3]
OVERLAY = REPO / "config/includes.chroot.xfce/etc/xdg/caramos-xfce/xfce4/xfconf/xfce-perchannel-xml/xfwm4.xml"

# The lines around the ratio in the xfwm4.xml of CaramOS 1.5.4 Xfce.
DEFAULTS_1_5_4 = """<?xml version="1.0" encoding="UTF-8"?>

<channel name="xfwm4" version="1.0">
  <property name="general" type="empty">
    <property name="move_opacity" type="int" value="100"/>
    <property name="placement_ratio" type="int" value="20"/>
    <property name="placement_mode" type="string" value="center"/>
  </property>
</channel>
"""


class DefaultsTests(unittest.TestCase):
    def test_the_old_default_becomes_100(self) -> None:
        self.assertEqual(DEFAULTS_1_5_4.replace('placement_ratio" type="int" value="20"',
                                                'placement_ratio" type="int" value="100"'),
                         migration.defaults_updated(DEFAULTS_1_5_4))

    def test_another_ratio_or_layout_stays(self) -> None:
        self.assertEqual("", migration.defaults_updated(DEFAULTS_1_5_4.replace('value="20"', 'value="35"')))
        self.assertEqual("", migration.defaults_updated(DEFAULTS_1_5_4.replace(
            '    <property name="placement_ratio" type="int" value="20"/>\n', "")))

    @unittest.skipUnless(OVERLAY.is_file(), "ISO tree is not in the source package")
    def test_the_iso_ships_100(self) -> None:
        text = OVERLAY.read_text(encoding="utf-8")
        self.assertIn('<property name="placement_ratio" type="int" value="100"/>', text)
        self.assertIn('<property name="placement_mode" type="string" value="center"/>', text)
        self.assertEqual("", migration.defaults_updated(text), "nothing left to change on a new install")

    def test_written_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "xfwm4.xml"
            path.write_text(DEFAULTS_1_5_4, encoding="utf-8")
            with mock.patch.object(MigrationContext, "log"):
                migration.xfce_defaults(MigrationContext(), path)
                first = path.read_text(encoding="utf-8")
                migration.xfce_defaults(MigrationContext(), path)
            self.assertIn('value="100"', first)
            self.assertEqual(first, path.read_text(encoding="utf-8"))

    def test_no_file_no_new_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "xfwm4.xml"
            with mock.patch.object(MigrationContext, "log"):
                migration.xfce_defaults(MigrationContext(), path)
            self.assertFalse(path.exists())


class UserTests(unittest.TestCase):
    def run_user(self, logged_in: bool, ratio: str | None, mode: str = "center", own_file: bool = True,
                 write_fails: bool = False) -> tuple[list, list]:
        commands: list[list[str]] = []
        logged: list[str] = []

        def run_command(argv, allow_fail=False, env=None):  # noqa: ANN001
            commands.append(list(argv))
            if "-s" in argv:
                return subprocess.CompletedProcess(argv, 1 if write_fails else 0, "", "no" if write_fails else "")
            value = ratio if argv[-1] == migration.RATIO else mode
            if value is None:
                return subprocess.CompletedProcess(argv, 1, "", "Property does not exist")
            return subprocess.CompletedProcess(argv, 0, value + "\n", "")

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            runtime = Path(tmp) / "run"
            if own_file:
                (home / migration.USER_SETTINGS).parent.mkdir(parents=True)
                (home / migration.USER_SETTINGS).write_text(DEFAULTS_1_5_4, encoding="utf-8")
            if logged_in:
                (runtime / "1000").mkdir(parents=True)
                (runtime / "1000" / "bus").touch()
            context = MigrationContext()
            with mock.patch.object(context, "run_command", side_effect=run_command), \
                    mock.patch.object(context, "log", side_effect=logged.append):
                migration.xfce_user(context, "minh", 1000, home, runtime_root=runtime)
        return commands, logged

    def test_a_running_session_changes_at_once(self) -> None:
        commands, logged = self.run_user(logged_in=True, ratio="20")
        self.assertTrue(all("dbus-run-session" not in command for command in commands))
        self.assertEqual(["runuser", "-u", "minh", "--", "xfconf-query", "-c", "xfwm4", "-p",
                          "/general/placement_ratio", "-n", "-t", "int", "-s", "100"], commands[-1])
        self.assertIn("in the middle from now on", logged[-1])

    def test_not_logged_in_through_a_session_of_its_own(self) -> None:
        commands, _logged = self.run_user(logged_in=False, ratio="20")
        self.assertTrue(all(command[4:6] == ["dbus-run-session", "--"] for command in commands))
        self.assertEqual(["-s", "100"], commands[-1][-2:])

    def test_a_ratio_chosen_stays(self) -> None:
        for ratio in ("0", "35", "100"):
            with self.subTest(ratio=ratio):
                commands, logged = self.run_user(logged_in=True, ratio=ratio)
                self.assertEqual(1, len(commands), "only read")
                self.assertIn("kept", logged[-1])

    def test_windows_under_the_mouse_stay(self) -> None:
        commands, logged = self.run_user(logged_in=True, ratio="20", mode="mouse")
        self.assertTrue(all("-s" not in command for command in commands))
        self.assertIn("'mouse', kept", logged[-1])

    def test_nothing_to_read(self) -> None:
        commands, logged = self.run_user(logged_in=False, ratio=None, own_file=False)
        self.assertEqual([], commands)
        self.assertIn("system default", logged[0])

    def test_a_failed_write_is_logged(self) -> None:
        _commands, logged = self.run_user(logged_in=True, ratio="20", write_fails=True)
        self.assertTrue(logged[-1].startswith("warning:"))

    def test_run_logged_in_users_before_the_default(self) -> None:
        """A session's xfconfd may already answer the new default while its xfwm4 holds 20; so the logged-in users
        are changed while the default file still says 20, and the others after it."""
        users = [("minh", 1000, Path("/home/minh")), ("lan", 1001, Path("/home/lan")), ("an", 1002, Path("/home/an"))]
        order: list[str] = []
        with mock.patch.object(migration.clipboard, "_desktop_users", return_value=users), \
                mock.patch.object(migration.clipboard, "_logged_in", side_effect=lambda uid, *a: uid == 1001), \
                mock.patch.object(migration, "xfce_defaults", side_effect=lambda *a: order.append("defaults")), \
                mock.patch.object(migration, "xfce_user", side_effect=lambda c, name, *a: order.append(name)), \
                mock.patch.object(MigrationContext, "log"):
            migration.run(MigrationContext())
            self.assertEqual(["lan", "defaults", "minh", "an"], order)
            order.clear()
            migration.run(MigrationContext(dry_run=True))
            self.assertEqual(["defaults"], order)

    def test_manifest(self) -> None:
        manifest = json.loads((FOLDER / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(["xfce"], manifest["desktops"])
        self.assertEqual("anytime", manifest["unattended"])


if __name__ == "__main__":
    unittest.main()
