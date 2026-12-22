"""Updates leave a look chosen in CaramOS Looks alone (caramos_ota_update.look, MIGRATIONS.md "Kiểu người dùng chọn trong
CaramOS Looks"): migrations that change one person's panel, theme or icons skip people with their own look."""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update import deferred, look
from caramos_ota_update.desktop import CINNAMON

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT / "usr/lib/python3/dist-packages/caramos_ota_update/migrations"
# The login steps that change the panel: each must leave a look alone.
PANEL_STEPS = {
    "20260715090258_install_control_center": "control-center",
    "20260803120000_apply_three_dock_taskbar": "three-zones",
    "20261012180000_add_help_applet": "help-applet",
    "20261018120000_restore_taskbar_after_cinnamon_update": "middle-icon-size",
    "20261124100000_show_desktop_button": "corner-bar",
    "20261205100100_print_queue": "printers-applet",
}
XFCE_PANEL_STEPS = {"20261124100000_show_desktop_button": "xfce-strip"}
# Keys of one person's panel, theme, icons and cursor: Cinnamon's, then Xfce's (xfconf channels and properties).
LOOK_KEYS = re.compile(r"enabled-applets|panels-height|panel-zone-icon-sizes|panel-zone-symbolic-icon-sizes|"
                       r"icon-theme|gtk-theme|cursor-theme|org\.cinnamon\.theme|"
                       r"xfce4-panel|/Net/ThemeName|/Net/IconThemeName|/Gtk/CursorThemeName|/general/theme")
# Read only: it finds the taskbar's instances to pin two apps, which every look's taskbar takes as well.
NOT_LAYOUT = {
    "20260805111120_update_taskbar_pins_cleanup_desktop",
    # Changes the Xfce panel plugins' own .desktop files for the whole machine (they run inside the panel), not
    # anyone's panel: a look's bars load the same plugins.
    "20261214100000_xfce_plugins_in_panel",
    # Swaps Bibata-Modern-Classic for Bibata-Modern-Classic-CaramOS, the same pointer with a smooth busy one: CaramOS
    # Looks counts both as CaramOS's own pointer (caramos-looks #89, apply.same_cursor, engine.same_keys), so a look
    # and a locked look for all accounts stay as they were, and their busy pointer turns evenly too.
    "20261215130000_smooth_busy_cursor",
}
# CaramOS Looks comes with the version after this: from then on a person may have a look when any migration runs.
FIRST_WITH_LOOKS = "20261211000000"
WINDOWS = {"schema": 1, "preset": "win-light", "restore": False, "variant": "light",
           "modules": {"taskbar": {"use": "bar", "align": "center"}}}


class Home(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)

    def write(self, data) -> Path:
        path = self.home / look.ACTIVE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return path


class UserHasCustomLookTests(Home):
    def test_a_look_counts(self) -> None:
        self.write(WINDOWS)
        self.assertTrue(look.user_has_custom_look(self.home))

    def test_caramos_own_look_and_no_caramos_looks_do_not(self) -> None:
        self.assertFalse(look.user_has_custom_look(self.home))
        self.write({**WINDOWS, "preset": "caramos", "restore": True})
        self.assertFalse(look.user_has_custom_look(self.home))

    def test_anything_else_is_not_a_look(self) -> None:
        for data in ("", "{", "[]", "null", json.dumps({"preset": "win-light"}), "\udcff"):
            with self.subTest(data=data):
                self.write(data.encode("utf-8", "surrogateescape").decode("utf-8", "replace"))
                self.assertFalse(look.user_has_custom_look(self.home))
        self.write("{" + " " * (look.MAX_SIZE + 10) + "}")
        self.assertFalse(look.user_has_custom_look(self.home), "too big for a look")

    def test_root_does_not_follow_links_or_wait_on_a_pipe(self) -> None:
        target = self.home / "elsewhere.json"
        target.write_text(json.dumps(WINDOWS), encoding="utf-8")
        path = self.home / look.ACTIVE
        path.parent.mkdir(parents=True)
        path.symlink_to(target)
        self.assertFalse(look.user_has_custom_look(self.home))
        path.unlink()
        os.mkfifo(path)
        self.assertFalse(look.user_has_custom_look(self.home))

    def test_the_migration_loop_logs_whom_it_skips(self) -> None:
        context = mock.Mock()
        self.assertFalse(look.keeps_custom_look(context, "minh", self.home))
        self.write(WINDOWS)
        self.assertTrue(look.keeps_custom_look(context, "minh", self.home))
        self.assertIn("minh", context.log.call_args.args[0])


class LoginStepTests(Home):
    def session(self) -> deferred.Session:
        made = deferred.Session("minh", 1000, self.home, CINNAMON)
        made.run = mock.Mock(return_value=subprocess.CompletedProcess([], 1, "", "no session in a test"))
        made.log = mock.Mock()
        return made

    def test_a_waiting_panel_step_leaves_a_look_alone(self) -> None:
        for migration, step in PANEL_STEPS.items():
            with self.subTest(migration=migration):
                action = deferred.find_action(migration, step)
                self.assertIsNotNone(action, step)
                session = self.session()
                action(session)
                self.assertTrue(session.run.called, "without a look the step does its work")
                self.write(WINDOWS)
                session = self.session()
                action(session)
                session.run.assert_not_called()
                self.assertIn("CaramOS Looks", session.log.call_args.args[0])
                (self.home / look.ACTIVE).unlink()

    def test_an_xfce_login_leaves_a_look_alone_too(self) -> None:
        # CaramOS Looks lays out Xfce as well: the strip must not land in the panel of a macOS look.
        for migration, step in XFCE_PANEL_STEPS.items():
            with self.subTest(migration=migration):
                action = deferred.find_action(migration, step)
                self.assertIsNotNone(action, step)
                (self.home / ".config/xfce4/xfconf/xfce-perchannel-xml").mkdir(parents=True, exist_ok=True)
                (self.home / ".config/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml").write_text(
                    "<channel/>", encoding="utf-8")
                session = self.session()
                session.desktop = "xfce"
                action(session)
                self.assertTrue(session.run.called, "without a look the step does its work")
                self.write(WINDOWS)
                session = self.session()
                session.desktop = "xfce"
                action(session)
                session.run.assert_not_called()
                self.assertIn("CaramOS Looks", session.log.call_args.args[0])
                (self.home / look.ACTIVE).unlink()


def login_actions(text: str) -> list[ast.expr]:
    """The values of a migration's LOGIN_ACTIONS dict."""

    for node in ast.parse(text).body:
        if isinstance(node, ast.Assign) and [ast.unparse(t) for t in node.targets] == ["LOGIN_ACTIONS"]:
            assert isinstance(node.value, ast.Dict)
            return list(node.value.values)
    raise AssertionError("no LOGIN_ACTIONS")


class RuleTests(unittest.TestCase):
    def test_migrations_that_change_a_persons_panel_or_theme_skip_their_look(self) -> None:
        for source in sorted(MIGRATIONS.glob("2*/migration.py")):
            name = source.parent.name
            text = source.read_text(encoding="utf-8")
            if name in NOT_LAYOUT or not LOOK_KEYS.search(text):
                continue
            waits = "deferred.wait_for_login(" in text
            if not waits and name < FIRST_WITH_LOOKS:
                continue  # ran before anyone could choose a look
            with self.subTest(migration=name):
                self.assertIn("look.keeps_custom_look(context, ", text)
                if waits:
                    # Every step it leaves for the next login, Cinnamon's and Xfce's.
                    for step in login_actions(text):
                        self.assertIsInstance(step, ast.Call, ast.unparse(step))
                        self.assertEqual("look.unless_custom_look", ast.unparse(step.func))

    def test_the_skip_comes_before_the_wait(self) -> None:
        # Nothing is queued for someone whose look stays: the check is the first thing in the loop.
        for migration in PANEL_STEPS:
            text = (MIGRATIONS / migration / "migration.py").read_text(encoding="utf-8")
            with self.subTest(migration=migration):
                self.assertRegex(text, r"if look\.keeps_custom_look\(context, \w+, home\):\n\s+continue\n"
                                       r"\s+if deferred\.wait_for_login\(")


if __name__ == "__main__":
    unittest.main()
