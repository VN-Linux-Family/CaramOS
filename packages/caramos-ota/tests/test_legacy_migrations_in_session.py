#!/usr/bin/env python3
"""The ten migrations that waited for nobody to be logged in until 1.5.4.2 run while people work.

A computer still on CaramOS 1.0.x installed them only at a start with the network up (caramos-ota-boot-update);
a start without it left the computer behind. In an automatic update (context.unattended) each one now changes what
it can at once and leaves what a logged-in user would see for their next login (caramos_ota_update.deferred):
`dconf update` waits for the next start, and the user's own step goes to their login queue.
"""

from __future__ import annotations

import importlib
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from caramos_ota_update import deferred
from caramos_ota_update.context import MigrationContext


def load(name: str):
    return importlib.import_module(f"caramos_ota_update.migrations.{name}.migration")


control_center = load("20260715090258_install_control_center")
three_dock = load("20260803120000_apply_three_dock_taskbar")
wallpaper = load("20260804223346_change_default_wallpaper")
pins = load("20260805111120_update_taskbar_pins_cleanup_desktop")
app_center = load("20261009120000_add_app_center_launcher")
help_applet = load("20261012180000_add_help_applet")
restore_taskbar = load("20261018120000_restore_taskbar_after_cinnamon_update")
keep_lotus = load("20261105120000_keep_lotus_settings")

UID = 1000
STOCK_APPLETS = ("['panel1:left:0:menu@cinnamon.org:0', 'panel1:center:0:grouped-window-list@cinnamon.org:1', "
                 "'panel1:right:0:systray@cinnamon.org:2', 'panel1:right:1:calendar@cinnamon.org:7']")
# A home without a look of CaramOS Looks (caramos_ota_update.look): the login steps do their work.
NO_LOOK = Path("/nonexistent/caram")


def done(stdout: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], 0, stdout, "")


class Deferred(unittest.TestCase):
    """Temporary deferred state: the login queue, the dconf flag and /run/user with UID logged in."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.queue = self.root / "queue"
        self.flag = self.root / "dconf-update-pending"
        self.runtime = self.root / "run"
        for name, value in (("QUEUE_DIR", self.queue), ("DCONF_FLAG", self.flag), ("RUNTIME_ROOT", self.runtime)):
            patcher = mock.patch.object(deferred, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def log_in(self, uid: int = UID) -> None:
        (self.runtime / str(uid)).mkdir(parents=True, exist_ok=True)
        (self.runtime / str(uid) / "bus").touch()

    def queued(self, uid: int = UID) -> list[tuple[str, str]]:
        path = self.queue / f"{uid}.json"
        if not path.exists():
            return []
        return [(entry["migration"], entry["action"]) for entry in json.loads(path.read_text(encoding="utf-8"))["actions"]]

    def context(self, unattended: bool = True) -> MigrationContext:
        context = MigrationContext(unattended=unattended)
        patcher = mock.patch.object(context, "log")
        patcher.start()
        self.addCleanup(patcher.stop)
        return context


class EveryStepIsFound(unittest.TestCase):
    def test_each_queued_step_has_its_function(self) -> None:
        for module in (control_center, three_dock, pins, app_center, help_applet, restore_taskbar, keep_lotus):
            with self.subTest(migration=module.MIGRATION):
                self.assertIs(module.LOGIN_ACTIONS[module.LOGIN_STEP],
                              deferred.find_action(module.MIGRATION, module.LOGIN_STEP))


class ControlCenterTests(Deferred):
    def run_migration(self, context: MigrationContext) -> tuple[mock.Mock, mock.Mock]:
        with mock.patch.object(control_center, "_install_applet"), \
                mock.patch.object(control_center, "_update_system_defaults", return_value=True), \
                mock.patch.object(control_center, "_desktop_users", return_value=[("caram", UID, self.root)]), \
                mock.patch.object(control_center, "_apply_to_user") as apply, \
                mock.patch.object(context, "run_command") as run_command:
            control_center.run(context)
        return apply, run_command

    def test_a_logged_in_panel_waits_for_the_next_login_and_dconf_for_the_next_start(self) -> None:
        self.log_in()
        apply, run_command = self.run_migration(self.context())
        apply.assert_not_called()
        run_command.assert_not_called()
        self.assertTrue(self.flag.exists())
        self.assertEqual([(control_center.MIGRATION, "control-center")], self.queued())

    def test_nobody_logged_in_changes_at_once(self) -> None:
        apply, run_command = self.run_migration(self.context())
        apply.assert_called_once()
        run_command.assert_called_once_with(["dconf", "update"], allow_fail=True)
        self.assertEqual([], self.queued())

    def test_the_update_center_changes_an_open_panel_but_never_runs_dconf_update_under_it(self) -> None:
        self.log_in()
        apply, run_command = self.run_migration(self.context(unattended=False))
        apply.assert_called_once()
        run_command.assert_not_called()
        self.assertTrue(self.flag.exists())

    def test_the_login_step(self) -> None:
        session = mock.Mock(desktop="cinnamon", username="caram", home=NO_LOOK)
        session.gsettings.side_effect = [done(STOCK_APPLETS), done(), done("['AutoConnect', 'StatusIcon']"), done()]
        control_center.LOGIN_ACTIONS["control-center"](session)
        applets = session.gsettings.call_args_list[1].args
        self.assertEqual(("set", "org.cinnamon", "enabled-applets"), applets[:3])
        self.assertIn(control_center.APPLET_UUID, applets[3])


class ThreeDockTests(Deferred):
    def run_migration(self, context: MigrationContext) -> tuple[mock.Mock, mock.Mock]:
        with mock.patch.object(three_dock, "_remove_old_css"), \
                mock.patch.object(three_dock, "_install_cinnamenu_dynamic_scale"), \
                mock.patch.object(three_dock, "_install_systray_hover"), \
                mock.patch.object(three_dock, "_install_running_dot", return_value=None), \
                mock.patch.object(three_dock, "_remove_bad_dconf", return_value=False), \
                mock.patch.object(three_dock, "_update_system_defaults", return_value=True), \
                mock.patch.object(three_dock, "_install_dock_shell_css", return_value=False), \
                mock.patch.object(three_dock, "_live_desktop_users", return_value=[("caram", UID, self.root)]), \
                mock.patch.object(three_dock, "_apply_layout") as apply, \
                mock.patch.object(context, "run_command") as run_command:
            three_dock.run(context)
        return apply, run_command

    def test_a_logged_in_panel_waits_for_the_next_login_and_dconf_for_the_next_start(self) -> None:
        self.log_in()
        apply, run_command = self.run_migration(self.context())
        apply.assert_not_called()
        run_command.assert_not_called()
        self.assertTrue(self.flag.exists())
        self.assertEqual([(three_dock.MIGRATION, "three-zones")], self.queued())

    def test_the_update_center_no_longer_runs_dconf_update_under_a_session(self) -> None:
        self.log_in()
        apply, run_command = self.run_migration(self.context(unattended=False))
        apply.assert_called_once()
        run_command.assert_not_called()
        self.assertTrue(self.flag.exists())

    def test_the_login_step_runs_as_the_user_without_runuser(self) -> None:
        commands = []

        def run(args):
            commands.append(args)
            if args[:2] == ["gsettings", "get"]:
                return done({"panels-height": "['1:32']", "enabled-applets": STOCK_APPLETS}.get(args[3], "@as []"))
            return done()

        session = SimpleNamespace(desktop="cinnamon", username="caram", home=NO_LOOK, run=run, log=mock.Mock())
        three_dock.LOGIN_ACTIONS["three-zones"](session)
        self.assertTrue(all(command[0] == "gsettings" for command in commands))
        self.assertIn(["gsettings", "set", "org.cinnamon", "panels-height", three_dock.DOCK_PANEL_HEIGHT], commands)


class WallpaperTests(Deferred):
    def run_migration(self, context: MigrationContext) -> mock.Mock:
        with mock.patch.object(wallpaper, "_validate_payloads"), \
                mock.patch.object(wallpaper, "_install_filesystem", return_value=True), \
                mock.patch.object(wallpaper, "_live_desktop_users", return_value=[("caram", UID, self.root)]), \
                mock.patch.object(wallpaper, "_apply_to_live_user") as apply:
            wallpaper.run(context)
        return apply

    def test_an_open_desktop_keeps_its_wallpaper_in_an_automatic_update(self) -> None:
        self.run_migration(self.context()).assert_not_called()

    def test_the_update_center_forces_sage_mist_as_before(self) -> None:
        self.run_migration(self.context(unattended=False)).assert_called_once()


class PinsTests(Deferred):
    def setUp(self) -> None:
        super().setUp()
        self.home = self.root / "home/caram"
        (self.home / "Desktop").mkdir(parents=True)
        self.shortcut = self.home / "Desktop" / next(iter(pins.DESKTOP_SHORTCUT_FINGERPRINTS))
        self.shortcut.write_text("\n".join(pins.DESKTOP_SHORTCUT_FINGERPRINTS[self.shortcut.name]), encoding="utf-8")

    def run_migration(self, context: MigrationContext) -> tuple[mock.Mock, mock.Mock]:
        users = [("caram", UID, self.home)]
        with mock.patch.object(pins, "_effective_stock_pins", return_value=list(pins.TARGET_PINNED_APPS)), \
                mock.patch.object(pins, "_updated_dconf_text", side_effect=lambda text, apps: text + "x"), \
                mock.patch.object(pins, "_atomic_write_text"), \
                mock.patch.object(pins, "DCONF_FILES", (self.root / "00-caramos-theme",)), \
                mock.patch.object(pins, "SKEL_DESKTOP", self.root / "skel/Desktop"), \
                mock.patch.object(pins, "_all_desktop_users", return_value=users), \
                mock.patch.object(pins, "_live_desktop_users", return_value=users), \
                mock.patch.object(pins, "_apply_live_user") as apply, \
                mock.patch.object(context, "run_command") as run_command:
            (self.root / "00-caramos-theme").write_text("", encoding="utf-8")
            pins.run(context)
        return apply, run_command

    def test_a_logged_in_desktop_and_taskbar_wait_for_the_next_login(self) -> None:
        self.log_in()
        apply, run_command = self.run_migration(self.context())
        apply.assert_not_called()
        run_command.assert_not_called()
        self.assertTrue(self.flag.exists())
        self.assertTrue(self.shortcut.exists())
        self.assertEqual([(pins.MIGRATION, "pins-and-desktop")], self.queued())

    def test_nobody_logged_in_changes_at_once(self) -> None:
        apply, run_command = self.run_migration(self.context())
        run_command.assert_called_once_with(["dconf", "update"], allow_fail=True)
        self.assertFalse(self.shortcut.exists())
        apply.assert_called_once()

    def test_the_login_step_cleans_the_desktop_and_pins_before_cinnamon_starts(self) -> None:
        session = SimpleNamespace(desktop="cinnamon", username="caram", uid=os.getuid(), home=self.home,
                                  log=mock.Mock(), run=lambda args: done(STOCK_APPLETS))
        # A login step runs as the user, never as root (the package build runs the tests as root).
        with mock.patch.object(pins, "_effective_stock_pins", return_value=list(pins.TARGET_PINNED_APPS)), \
                mock.patch.object(pins.os, "geteuid", return_value=1000), \
                mock.patch.object(pins.shutil, "chown") as chown:
            pins.LOGIN_ACTIONS["pins-and-desktop"](session)
        chown.assert_not_called()
        self.assertFalse(self.shortcut.exists())
        config = self.home / ".config/cinnamon/spices/grouped-window-list@cinnamon.org/1.json"
        pinned = json.loads(config.read_text(encoding="utf-8"))["pinned-apps"]["value"]
        self.assertTrue(set(pins.REQUIRED_NEW_PINS) <= set(pinned))


class AppCenterTests(Deferred):
    def setUp(self) -> None:
        super().setUp()
        self.launcher = self.root / "caramos-app-center.desktop"
        self.launcher.write_text("[Desktop Entry]\nName=App Center\n", encoding="utf-8")
        self.home = self.root / "home/an"
        (self.home / "Desktop").mkdir(parents=True)
        self.user = SimpleNamespace(pw_name="an", pw_uid=os.getuid(), pw_gid=os.getgid(), pw_dir=str(self.home))
        for name, value in (("SYSTEM_LAUNCHER", self.launcher), ("SKEL_DESKTOP", self.root / "skel/Desktop"),
                            ("_desktop_users", lambda: [self.user])):
            patcher = mock.patch.object(app_center, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_a_logged_in_desktop_gets_the_launcher_at_the_next_login(self) -> None:
        self.log_in(os.getuid())
        app_center.run(self.context())
        self.assertTrue((self.root / "skel/Desktop/caramos-app-center.desktop").exists())
        self.assertFalse((self.home / "Desktop/caramos-app-center.desktop").exists())
        self.assertEqual([(app_center.MIGRATION, "desktop-launcher")], self.queued(os.getuid()))

        session = SimpleNamespace(home=self.home, uid=os.getuid(), log=mock.Mock())
        app_center.LOGIN_ACTIONS["desktop-launcher"](session)
        placed = self.home / "Desktop/caramos-app-center.desktop"
        self.assertEqual(self.launcher.read_text(encoding="utf-8"), placed.read_text(encoding="utf-8"))
        self.assertEqual(0o755, placed.stat().st_mode & 0o777)

    def test_the_update_center_places_it_at_once(self) -> None:
        self.log_in(os.getuid())
        app_center.run(self.context(unattended=False))
        self.assertTrue((self.home / "Desktop/caramos-app-center.desktop").exists())
        self.assertEqual([], self.queued(os.getuid()))


class KeepLotusTests(Deferred):
    CARAMOS_PROFILE = ("[Groups/0]\nName=Default\nDefault Layout=us\nDefaultIM=lotus\n\n"
                       "[Groups/0/Items/0]\nName=lotus\nLayout=\n\n"
                       "[Groups/0/Items/1]\nName=keyboard-us\nLayout=\n\n"
                       "[GroupOrder]\n0=Default\n")

    def setUp(self) -> None:
        super().setUp()
        self.home = self.root / "home/minh"
        self.profile = self.home / keep_lotus.PROFILE
        self.profile.parent.mkdir(parents=True)
        self.profile.write_text(self.CARAMOS_PROFILE, encoding="utf-8")
        self.user = SimpleNamespace(pw_name="minh", pw_uid=os.getuid(), pw_gid=os.getgid(), pw_dir=str(self.home))

    def test_fcitx_is_not_stopped_under_someone_typing(self) -> None:
        self.log_in(os.getuid())
        with mock.patch.object(keep_lotus, "_fcitx_pids", return_value=[4242]), \
                mock.patch.object(keep_lotus, "_stop") as stop:
            keep_lotus._update_user(self.context(), self.user, True)
        stop.assert_not_called()
        self.assertEqual(self.CARAMOS_PROFILE, self.profile.read_text(encoding="utf-8"))
        self.assertEqual([(keep_lotus.MIGRATION, "vietnamese-first")], self.queued(os.getuid()))

    def test_the_login_step_puts_the_keyboard_layout_first(self) -> None:
        session = SimpleNamespace(home=self.home, uid=os.getuid(), username="minh", log=mock.Mock(), run=mock.Mock())
        with mock.patch.object(keep_lotus, "_fcitx_pids", return_value=[]):
            keep_lotus.LOGIN_ACTIONS["vietnamese-first"](session)
        text = self.profile.read_text(encoding="utf-8")
        self.assertLess(text.index("Name=keyboard-us"), text.index("Name=lotus"))
        session.run.assert_not_called()

    def test_a_fcitx_already_started_at_login_quits_first_and_starts_again(self) -> None:
        session = SimpleNamespace(home=self.home, uid=os.getuid(), username="minh", log=mock.Mock(), run=mock.Mock())
        with mock.patch.object(keep_lotus, "_fcitx_pids", return_value=[4242]), \
                mock.patch.object(keep_lotus, "_stop", return_value=True) as stop:
            keep_lotus.LOGIN_ACTIONS["vietnamese-first"](session)
        stop.assert_called_once_with([4242])
        self.assertLess(self.profile.read_text(encoding="utf-8").index("Name=keyboard-us"),
                        self.profile.read_text(encoding="utf-8").index("Name=lotus"))
        session.run.assert_called_once_with(["fcitx5", "-d"])

    def test_someone_elses_profile_stays(self) -> None:
        own = self.CARAMOS_PROFILE.replace("Name=keyboard-us\nLayout=", "Name=keyboard-us\nLayout=vn")
        self.profile.write_text(own, encoding="utf-8")
        session = SimpleNamespace(home=self.home, uid=os.getuid(), username="minh", log=mock.Mock(), run=mock.Mock())
        keep_lotus.LOGIN_ACTIONS["vietnamese-first"](session)
        self.assertEqual(own, self.profile.read_text(encoding="utf-8"))


class RestoreTaskbarLoginStep(unittest.TestCase):
    def test_the_middle_icons_get_32_px(self) -> None:
        session = mock.Mock(desktop="cinnamon", username="caram", home=NO_LOOK)
        session.gsettings.side_effect = [done("'[{\"panelId\": 1, \"left\": 32, \"right\": 18}]'\n"), done()]
        restore_taskbar.LOGIN_ACTIONS[restore_taskbar.LOGIN_STEP](session)
        self.assertEqual(("set", "org.cinnamon", restore_taskbar.KEY, repr(restore_taskbar.ICON_SIZES)),
                         session.gsettings.call_args_list[1].args)


if __name__ == "__main__":
    unittest.main()
