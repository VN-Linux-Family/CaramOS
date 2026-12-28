"""Automatic updates, the system's side: the setting, what makes an update wait, the unattended run, the CLI, the
migrations' "unattended" classification and the packaging (caramos_ota.auto_update)."""

from __future__ import annotations

import contextlib
import fcntl
import importlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from xml.etree import ElementTree

import caramos_ota
from caramos_ota import auto_update, cli, handover, handover_download, stats
from caramos_ota.constants import EXIT_APT, EXIT_PENDING, EXIT_REPO
from caramos_ota.diskspace import MIB, Shortage
from caramos_ota_notifier import auto_update as notifier
from caramos_ota_notifier import ui as notifier_ui
from caramos_ota_update import cli as update_cli
from caramos_ota_update import seed
from caramos_ota_update.registry import (
    ANYTIME,
    NOBODY_LOGGED_IN,
    MigrationPlan,
    MigrationRegistryError,
    _descriptor,
    discover_migrations,
)
from computer_1x import on_noble
from host_files import keep_host_files_out


def setUpModule() -> None:  # noqa: N802 - unittest's name
    on_noble()
    keep_host_files_out()  # the engine never reads the host's /etc/caramos-release


ROOT = Path(__file__).parents[1]
DIST = ROOT / "usr/lib/python3/dist-packages"
MIGRATIONS = DIST / "caramos_ota_update/migrations"

UPDATE = {"release": "1.4.1", "current_version": "1.4.0", "migration_ids": ["20261123100000_automatic_updates"],
          "packages": [{"name": "CaramOS tự cập nhật", "name_en": "CaramOS updates itself"}]}


# What CaramOS 1.5.1 brought to computers on 1.5.0.
RELEASE_1_5_1 = {
    "20261123120000_hidden_password_typing", "20261123120100_desktop_shortcuts_anywhere",
    "20261124100000_show_desktop_button", "20261124100100_xfce_super_d_super_e",
    "20261124100200_print_screen_to_clipboard", "20261124100300_xfce_event_sounds",
    "20261124120000_desktop_icon_labels", "20261124130000_install_fastfetch", "20261124140000_show_trash_on_desktop",
    "20261124170000_tray_icons_follow_theme", "20261124180000_tray_icons_keep_their_place",
    "20261125090000_fcitx5_tray_shows_input_method",
}


def plan(*migrations) -> SimpleNamespace:
    return SimpleNamespace(migrations=list(migrations), target_version="1.4.1")


def migration(migration_id: str, unattended: str = ANYTIME, desktops: tuple[str, ...] = ()) -> SimpleNamespace:
    return SimpleNamespace(migration_id=migration_id, unattended=unattended, desktops=desktops)


def waiting_transaction(*reasons: str) -> dict:
    """What the runner leaves in state.json when steps of the update wait (caramos_ota_update.state)."""

    return {"id": "t", "status": "pending", "completed_migrations": [], "current_migration": None,
            "pending": [{"id": f"2027010110000{index}_step", "reason": reason, "detail": ""}
                        for index, reason in enumerate(reasons)]}


# RunTests replaces it in the module.
REAL_SKIP_REASON = auto_update.skip_reason


class SettingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-r", str(self.tmp)], check=False))
        self.path = self.tmp / "etc/caramos-ota/auto-update.conf"

    def write(self, text: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(text, encoding="utf-8")

    def test_without_the_file_automatic_updates_are_on(self) -> None:
        self.assertIsNone(auto_update.read_setting(self.path))
        self.assertTrue(auto_update.is_enabled(self.path))

    def test_the_file_turns_them_off_or_on(self) -> None:
        for text, expected in (("AUTO_UPDATE=no\n", False), ("AUTO_UPDATE=yes\n", True), ('AUTO_UPDATE="No"\n', False),
                               ("# comment\nAUTO_UPDATE = off\n", False), ("AUTO_UPDATE=1\n", True),
                               ("AUTO_UPDATE=yes\nAUTO_UPDATE=no\n", False)):
            with self.subTest(text=text):
                self.write(text)
                self.assertIs(expected, auto_update.is_enabled(self.path))

    def test_a_value_it_cannot_read_leaves_them_on(self) -> None:
        for text in ("AUTO_UPDATE=maybe\n", "OTHER=no\n", "", "\xff"):
            with self.subTest(text=text):
                self.write(text)
                self.assertTrue(auto_update.is_enabled(self.path))

    def test_set_enabled_writes_a_file_everyone_can_read(self) -> None:
        auto_update.set_enabled(False, self.path)
        self.assertFalse(auto_update.is_enabled(self.path))
        self.assertEqual(0o644, self.path.stat().st_mode & 0o777)
        self.assertIn("AUTO_UPDATE=no\n", self.path.read_text(encoding="utf-8"))
        auto_update.set_enabled(True, self.path)
        self.assertTrue(auto_update.is_enabled(self.path))
        self.assertEqual(["auto-update.conf"], [entry.name for entry in self.path.parent.iterdir()])

    def test_change_setting_says_who_in_the_log(self) -> None:
        with mock.patch.object(auto_update, "log_info") as log:
            auto_update.change_setting(False, "caram (Update Center)", self.path)
        log.assert_called_once_with("Automatic updates turned off by caram (Update Center)")

    def test_the_caller_is_the_account_behind_pkexec_or_sudo(self) -> None:
        name = auto_update.pwd.getpwuid(os.getuid()).pw_name
        self.assertEqual(name, auto_update.caller({"PKEXEC_UID": str(os.getuid())}))
        self.assertEqual(name, auto_update.caller({"SUDO_UID": str(os.getuid())}))
        self.assertEqual("root", auto_update.caller({}))
        self.assertEqual("uid 4000000", auto_update.caller({"PKEXEC_UID": "4000000"}))

    def test_the_helper_takes_on_or_off_from_root_only(self) -> None:
        with mock.patch("builtins.print"):
            self.assertEqual(2, auto_update.helper_main([]))
            self.assertEqual(2, auto_update.helper_main(["maybe"]))
            with mock.patch.object(auto_update.os, "geteuid", return_value=1000):
                self.assertEqual(2, auto_update.helper_main(["off"]))
        with mock.patch.object(auto_update.os, "geteuid", return_value=0), \
                mock.patch("caramos_ota.logging_utils.init_log"), \
                mock.patch.object(auto_update, "SETTINGS_FILE", self.path), \
                mock.patch.dict(os.environ, {"PKEXEC_UID": str(os.getuid())}), \
                mock.patch.object(auto_update, "log_info") as log:
            self.assertEqual(0, auto_update.helper_main(["off"]))
            self.assertFalse(auto_update.is_enabled())
        self.assertFalse(auto_update.is_enabled(self.path))
        self.assertIn("(Update Center)", log.call_args.args[0])


class ConditionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-r", str(self.tmp)], check=False))

    def file(self, name: str, text: str) -> Path:
        path = self.tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_the_live_usb_and_an_overlay_root(self) -> None:
        self.assertTrue(auto_update.live_session(self.file("live", "BOOT_IMAGE=/casper/vmlinuz boot=casper quiet\n")))
        self.assertFalse(auto_update.live_session(self.file("disk", "BOOT_IMAGE=/boot/vmlinuz root=UUID=x ro\n")))
        self.assertFalse(auto_update.live_session(self.tmp / "missing"))
        frozen = "overlayroot / overlay rw,relatime,lowerdir=/media/root-ro 0 0\n/dev/vda1 /media/root-ro ext4 ro 0 0\n"
        self.assertTrue(auto_update.overlay_root(self.file("frozen", frozen)))
        self.assertFalse(auto_update.overlay_root(self.file("normal", "/dev/vda3 / ext4 rw,relatime 0 0\n")))

    def test_a_metered_connection(self) -> None:
        for output, expected in (("u 1\n", True), ("u 3\n", True), ("u 4\n", False), ("u 2\n", False), ("u 0\n", False)):
            with self.subTest(output=output):
                run = mock.Mock(return_value=SimpleNamespace(returncode=0, stdout=output))
                self.assertIs(expected, auto_update.metered(run))
        self.assertFalse(auto_update.metered(mock.Mock(return_value=SimpleNamespace(returncode=1, stdout=""))))
        self.assertFalse(auto_update.metered(mock.Mock(side_effect=OSError)))
        command = mock.Mock(return_value=SimpleNamespace(returncode=0, stdout="u 4\n"))
        auto_update.metered(command)
        self.assertEqual(["busctl", "get-property", "org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager",
                          "org.freedesktop.NetworkManager", "Metered"], command.call_args.args[0])

    def supply(self, name: str, **values: str) -> None:
        for key, value in values.items():
            self.file(f"power/{name}/{key}", value + "\n")

    def test_battery_under_half_without_the_charger(self) -> None:
        power = self.tmp / "power"
        self.assertFalse(auto_update.battery_low(power))   # no folder: a desktop computer
        self.supply("BAT0", type="Battery", status="Discharging", capacity="30")
        self.assertTrue(auto_update.battery_low(power))
        self.supply("AC", type="Mains", online="1")
        self.assertFalse(auto_update.battery_low(power))
        self.supply("AC", type="Mains", online="0")
        self.assertTrue(auto_update.battery_low(power))
        self.supply("BAT0", type="Battery", status="Discharging", capacity="60")
        self.assertFalse(auto_update.battery_low(power))
        self.supply("BAT0", type="Battery", status="Charging", capacity="10")
        self.assertFalse(auto_update.battery_low(power))

    def test_a_mouse_battery_does_not_count(self) -> None:
        self.supply("hidpp_battery_0", type="Battery", scope="Device", status="Discharging", capacity="5")
        self.assertFalse(auto_update.battery_low(self.tmp / "power"))
        self.supply("BAT1", type="Battery", status="Discharging", capacity="80")
        self.assertFalse(auto_update.battery_low(self.tmp / "power"))

    def hold(self, path: Path, how: str) -> subprocess.Popen:
        """A process of its own that holds the lock, as APT, dpkg or another caramos-ota does."""

        code = ("import fcntl, os, sys, time\n"
                "fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT)\n"
                + ("fcntl.lockf(fd, fcntl.LOCK_EX)\n" if how == "fcntl" else "fcntl.flock(fd, fcntl.LOCK_EX)\n")
                + "print('locked', flush=True)\ntime.sleep(30)\n")
        holder = subprocess.Popen([sys.executable, "-c", code, str(path)], stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.stop, holder)
        self.assertEqual("locked", holder.stdout.readline().strip())
        return holder

    @staticmethod
    def stop(holder: subprocess.Popen) -> None:
        holder.kill()
        holder.wait()
        holder.stdout.close()

    def test_apt_and_dpkg_locks(self) -> None:
        lock = self.file("lock-frontend", "")
        self.assertFalse(auto_update.apt_busy((lock, self.tmp / "missing")))
        holder = self.hold(lock, "fcntl")
        self.assertTrue(auto_update.apt_busy((self.tmp / "missing", lock)))
        holder.kill()
        holder.wait()
        self.assertFalse(auto_update.apt_busy((lock,)))
        self.assertFalse(auto_update.apt_busy(()))
        # Asking took nothing: another process can take the lock at once.
        fd = os.open(lock, os.O_RDWR)
        fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        os.close(fd)

    def test_the_window_asks_the_kernel_who_holds_the_locks_of_apt(self) -> None:
        """The lock files of apt and dpkg are root's alone, and the Update Center runs as the person."""
        lock, other, real = self.file("lock-frontend", ""), self.file("other", ""), os.open

        def refused(path, *args, **more):
            if path in (lock, other):
                raise PermissionError(13, "Permission denied")
            return real(path, *args, **more)

        with mock.patch.object(auto_update.os, "open", refused):
            self.assertFalse(auto_update.apt_busy((lock, other)))
            self.hold(lock, "fcntl")
            self.assertTrue(auto_update.apt_busy((other, lock)))
            self.assertFalse(auto_update.apt_busy((other,)))

    def test_the_ota_lock_of_another_run(self) -> None:
        lock = self.file("lock", "")
        self.assertFalse(auto_update.ota_busy(lock))
        self.assertFalse(auto_update.ota_busy(self.tmp / "missing"))
        self.hold(lock, "flock")
        self.assertTrue(auto_update.ota_busy(lock))

    def test_the_window_asks_the_kernel_who_holds_the_lock_of_root(self) -> None:
        lock, real = self.file("lock", ""), os.open

        def refused(path, *args, **more):
            if path == lock:
                raise PermissionError(13, "Permission denied")
            return real(path, *args, **more)

        with mock.patch.object(auto_update.os, "open", refused):
            self.assertFalse(auto_update.ota_busy(lock))
            self.hold(lock, "flock")
            self.assertTrue(auto_update.ota_busy(lock))
            self.assertFalse(auto_update.ota_busy(self.file("another", "")))

    def test_low_disk_uses_the_free_space_check_of_driver_check(self) -> None:
        with mock.patch.object(auto_update, "shortages", return_value=[Shortage("/", 1536 * MIB, 900 * MIB)]) as check:
            self.assertEqual([Shortage("/", 1536 * MIB, 900 * MIB)], auto_update.low_disk(Path("/var/cache/apt/archives")))
        check.assert_called_once_with(auto_update.OTA_NEEDS, "/var/cache/apt/archives", 0)
        with mock.patch.object(auto_update, "shortages", side_effect=OSError):
            self.assertEqual([], auto_update.low_disk())

    def test_open_desktops_are_graphical_sessions_of_users(self) -> None:
        sessions = {
            "c1": "Name=caram\nType=x11\nClass=user\nState=active\n",
            "c2": "Name=lightdm\nType=x11\nClass=greeter\nState=online\n",
            "3": "Name=caram\nType=tty\nClass=user\nState=active\n",
            "c4": "Name=minh\nType=x11\nClass=user\nState=closing\n",
            "c5": "Name=lan\nType=wayland\nClass=user\nState=online\n",
        }

        def run(args, **_kwargs):
            if args[1] == "list-sessions":
                return SimpleNamespace(returncode=0, stdout="".join(f"{sid} 1000 x seat0 tty7 active no -\n"
                                                                    for sid in sessions))
            return SimpleNamespace(returncode=0, stdout=sessions[args[2]])

        self.assertEqual(["caram", "lan"], auto_update.desktop_sessions(run))
        self.assertIsNone(auto_update.desktop_sessions(mock.Mock(return_value=SimpleNamespace(returncode=1, stdout=""))))
        self.assertIsNone(auto_update.desktop_sessions(mock.Mock(side_effect=OSError)))

    def test_changes_to_open_desktops_count_only_this_edition(self) -> None:
        pending = plan(migration("1_files", ANYTIME), migration("2_panel", NOBODY_LOGGED_IN, ("cinnamon",)),
                       migration("3_whisker", NOBODY_LOGGED_IN, ("xfce",)), migration("4_unknown", NOBODY_LOGGED_IN))
        self.assertEqual(["2_panel", "4_unknown"], auto_update.changes_open_desktops(pending, "cinnamon"))
        self.assertEqual(["3_whisker", "4_unknown"], auto_update.changes_open_desktops(pending, "xfce"))

    def test_update_key(self) -> None:
        self.assertEqual("1.4.1:20261123100000_automatic_updates", auto_update.update_key(UPDATE))
        self.assertEqual("?:", auto_update.update_key(None))
        self.assertEqual(auto_update.update_key(UPDATE), auto_update.update_key(dict(UPDATE, detected_at="manual")))

    def test_system_language_and_the_restart_marker(self) -> None:
        self.assertEqual("vi", auto_update.system_language(self.file("vi", 'LANG="vi_VN.UTF-8"\n')))
        self.assertEqual("en", auto_update.system_language(self.file("en", "LANG=en_US.UTF-8\nLC_PAPER=vi_VN.UTF-8\n")))
        self.assertEqual("en", auto_update.system_language(self.tmp / "missing"))
        marker = self.tmp / "reboot-required"
        self.assertIsNone(auto_update.reboot_marker(marker))
        self.file("reboot-required", "*** System restart required ***\n")
        self.assertEqual("", auto_update.reboot_marker(marker))
        self.file("reboot-required.pkgs", "linux-image-6.14.0-40-generic\n")
        self.assertEqual("linux-image-6.14.0-40-generic", auto_update.reboot_marker(marker))


class SkipReasonTests(unittest.TestCase):
    """Each reason, in the order skip_reason() asks; all the checks patched to "fine" first."""

    def setUp(self) -> None:
        self.checks = {"live_session": False, "overlay_root": False, "ota_busy": False, "apt_busy": False,
                       "metered": False, "battery_low": False, "low_disk": [], "desktop_sessions": ["caram"]}
        for name, value in self.checks.items():
            patcher = mock.patch.object(auto_update, name, return_value=value)
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)
        self.plan = plan(migration("20261123100000_automatic_updates"))

    def reason(self, state=None, pending=None):
        result = auto_update.skip_reason(UPDATE, pending or self.plan, state or {})
        return result[0] if result else None

    def test_nothing_stops_an_update_of_anytime_changes_while_someone_works(self) -> None:
        self.assertIsNone(self.reason())
        self.desktop_sessions.assert_not_called()

    def test_each_reason(self) -> None:
        for check, value, reason in (("live_session", True, auto_update.LIVE), ("overlay_root", True, auto_update.OVERLAY),
                                     ("ota_busy", True, auto_update.OTA_BUSY), ("apt_busy", True, auto_update.APT_BUSY),
                                     ("metered", True, auto_update.METERED), ("battery_low", True, auto_update.BATTERY),
                                     ("low_disk", [Shortage("/", 1536 * MIB, 512 * MIB)], auto_update.DISK)):
            with self.subTest(check=check):
                getattr(self, check).return_value = value
                self.assertEqual(reason, self.reason())
                getattr(self, check).return_value = self.checks[check]

    def test_the_conditions_of_every_download_nobody_started(self) -> None:
        """What the daily check asks before it installs CaramOS's packages (own_apps)."""

        self.assertIsNone(auto_update.conditions())
        for check, value, reason in (("low_disk", [Shortage("/", 1536 * MIB, 512 * MIB)], auto_update.DISK),
                                     ("battery_low", True, auto_update.BATTERY), ("metered", True, auto_update.METERED)):
            getattr(self, check).return_value = value    # the earlier ones stay: the order counts
            self.assertEqual(reason, auto_update.conditions()[0])
            self.assertEqual(auto_update.conditions(), auto_update.skip_reason(UPDATE, self.plan, {}))
        self.assertEqual(auto_update.BATTERY, auto_update.conditions(offline=True)[0])
        for check in ("live_session", "ota_busy", "apt_busy"):
            getattr(self, check).assert_called()
            getattr(self, check).reset_mock()
            auto_update.conditions()
            getattr(self, check).assert_not_called()

    def test_the_disk_detail_says_how_much_is_missing(self) -> None:
        self.low_disk.return_value = [Shortage("/", 1536 * MIB, 512 * MIB)]
        self.assertEqual((auto_update.DISK, "/: 512 MiB free, 1536 MiB needed"),
                         auto_update.skip_reason(UPDATE, self.plan, {}))

    def test_the_handover_alone_does_not_wait_for_the_estimate(self) -> None:
        """A 1.5.4 computer with 1198 MiB free after its old kernels were removed: the packages were on the disk and
        had room (handover.room), and the update waited for 1568 MiB at every check."""

        self.low_disk.return_value = [Shortage("/", 1568 * MIB, 1198 * MIB)]
        step, other = migration("20270105100000_hand_over_to_packages", NOBODY_LOGGED_IN), migration("20270106_other")

        def code(*migrations, **asked):
            update = MigrationPlan("1.7.0", "1.7.0.2", list(migrations))
            answer = auto_update.skip_reason(UPDATE, update, {}, **asked)
            return answer and answer[0]

        self.assertIsNone(code(step, step=step, at_start=True, offline=True))
        self.assertEqual(auto_update.IN_USE, code(step, step=step))
        self.assertEqual(auto_update.DISK, code(step, other, step=step, at_start=True))
        self.assertEqual(auto_update.DISK, code(step, at_start=True))
        self.battery_low.return_value = True
        self.assertEqual(auto_update.BATTERY, code(step, step=step, at_start=True, offline=True))

    def test_changes_to_open_desktops_wait_until_nobody_is_logged_in(self) -> None:
        pending = plan(migration("20261105120000_keep_lotus_settings", NOBODY_LOGGED_IN))
        self.assertEqual(auto_update.IN_USE, self.reason(pending=pending))
        self.desktop_sessions.return_value = []
        self.assertIsNone(self.reason(pending=pending))
        self.desktop_sessions.return_value = None   # logind cannot tell: wait
        self.assertEqual(auto_update.IN_USE, self.reason(pending=pending))

    def test_a_1_5_0_computer_in_use_takes_1_5_1_by_itself(self) -> None:
        # 1.5.1 had two migrations that waited for nobody to be logged in (Show desktop, the Trash): 1.5.0 computers
        # in use did not update by themselves. They leave the open desktop for each user's next login now
        # (caramos_ota_update.deferred), so the whole update installs while someone works.
        catalog = discover_migrations()
        pending = plan(*[item for item in catalog if item.migration_id in RELEASE_1_5_1])
        self.assertEqual(sorted(RELEASE_1_5_1), [item.migration_id for item in pending.migrations])
        for desktop in ("cinnamon", "xfce"):
            with self.subTest(desktop=desktop), mock.patch.dict(os.environ, {"CARAMOS_OTA_DESKTOP": desktop}):
                self.assertEqual([], auto_update.changes_open_desktops(pending))
                self.assertIsNone(self.reason(pending=pending))
        self.desktop_sessions.assert_not_called()

    def test_the_same_update_is_not_tried_again_after_it_failed(self) -> None:
        failed = {auto_update.STATUS_KEY: {"outcome": auto_update.FAILED, "update": auto_update.update_key(UPDATE)}}
        self.assertEqual(auto_update.FAILED_BEFORE, self.reason(failed))
        other = {auto_update.STATUS_KEY: {"outcome": auto_update.FAILED, "update": "1.4.0:x"}}
        self.assertIsNone(self.reason(other))
        skipped = {auto_update.STATUS_KEY: {"outcome": auto_update.SKIPPED, "update": auto_update.update_key(UPDATE)}}
        self.assertIsNone(self.reason(skipped))


class RunTests(unittest.TestCase):
    """caramos-ota --auto-upgrade with its state, result and the update itself in a temporary folder."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-r", str(self.tmp)], check=False))
        self.state = {"schema": 2, "available_update": dict(UPDATE), "transactions": []}
        self.saved = []
        self.patches = [
            mock.patch.object(auto_update, "is_enabled", return_value=True),
            mock.patch("caramos_ota.state.load_state", side_effect=lambda: json.loads(json.dumps(self.state))),
            mock.patch("caramos_ota.state.save_state", side_effect=self.save),
            mock.patch("caramos_ota.release.detect_caramos",
                       return_value=SimpleNamespace(version="1.4.0", codename="noble", channel="stable")),
            mock.patch("caramos_ota.manifest.resolve_update_plan",
                       return_value=plan(migration("20261123100000_automatic_updates"))),
            mock.patch.object(auto_update, "skip_reason", return_value=None),
            mock.patch.object(auto_update, "RESULT_FILE", self.tmp / "auto-update.json"),
            mock.patch.object(auto_update, "REBOOT_REQUIRED", self.tmp / "reboot-required"),
            mock.patch.object(auto_update, "BOOT_FLAG", self.tmp / "boot-update-pending"),
            mock.patch.object(auto_update, "log_info"),
            mock.patch.object(auto_update, "log_warn"),
            mock.patch.object(auto_update, "log_error"),
            mock.patch("builtins.print"),
        ]
        for patcher in self.patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def save(self, state) -> None:
        self.state = json.loads(json.dumps(state))
        self.saved.append(self.state)

    def last_try(self) -> dict:
        return self.state[auto_update.STATUS_KEY]

    def test_off_does_nothing(self) -> None:
        auto_update.is_enabled.return_value = False
        with mock.patch.object(auto_update, "run_upgrade") as upgrade:
            self.assertEqual(0, auto_update.run())
        upgrade.assert_not_called()
        self.assertEqual([], self.saved)
        self.assertFalse((self.tmp / "auto-update.json").exists())

    def test_without_a_waiting_update_it_ends(self) -> None:
        self.state["available_update"] = None
        with mock.patch.object(auto_update, "run_upgrade") as upgrade:
            self.assertEqual(0, auto_update.run())
        upgrade.assert_not_called()

    def test_a_reason_to_wait_is_recorded_and_the_update_left_to_the_update_center(self) -> None:
        auto_update.skip_reason.return_value = (auto_update.METERED, "the connection is metered")
        with mock.patch.object(auto_update, "run_upgrade") as upgrade:
            self.assertEqual(0, auto_update.run())
        upgrade.assert_not_called()
        self.assertEqual(auto_update.SKIPPED, self.last_try()["outcome"])
        self.assertEqual(auto_update.METERED, self.last_try()["reason"])
        self.assertEqual(auto_update.update_key(UPDATE), self.last_try()["update"])
        self.assertFalse((self.tmp / "auto-update.json").exists())

    def test_apt_busy_tries_again_later(self) -> None:
        auto_update.skip_reason.return_value = (auto_update.APT_BUSY, "APT or dpkg is busy")
        self.assertEqual(auto_update.EXIT_RETRY, auto_update.run())
        auto_update.skip_reason.return_value = (auto_update.OTA_BUSY, "another run")
        self.assertEqual(auto_update.EXIT_RETRY, auto_update.run())

    def test_an_installed_update_tells_the_users(self) -> None:
        def upgrade():
            (self.tmp / "reboot-required").write_text("*** System restart required ***\n", encoding="utf-8")
            (self.tmp / "reboot-required.pkgs").write_text("linux-image-6.14.0-40-generic\n", encoding="utf-8")
            return 0, "Update complete.\n"

        with mock.patch.object(auto_update, "run_upgrade", side_effect=upgrade):
            self.assertEqual(0, auto_update.run())
        result = json.loads((self.tmp / "auto-update.json").read_text(encoding="utf-8"))
        self.assertEqual(auto_update.DONE, result["outcome"])
        self.assertEqual(("1.4.0", "1.4.1"), (result["from_version"], result["to_version"]))
        self.assertTrue(result["restart"])
        self.assertEqual(UPDATE, result["update"])
        self.assertEqual(auto_update.update_key(UPDATE), result["update_key"])
        self.assertTrue(result["id"])
        self.assertEqual(0o644, (self.tmp / "auto-update.json").stat().st_mode & 0o777)
        # What the update said is beside it, for the administrators.
        self.assertNotIn("output", result)
        self.assertEqual(0o640, (self.tmp / auto_update.OUTPUT_NAME).stat().st_mode & 0o777)
        self.assertEqual({**result, "output": "Update complete.\n"}, auto_update.read_result())
        for other in ("", "another-id\nThe output of another update\n"):
            (self.tmp / auto_update.OUTPUT_NAME).write_text(other, encoding="utf-8")
            self.assertEqual(result, auto_update.read_result())
        (self.tmp / auto_update.OUTPUT_NAME).unlink()
        self.assertEqual(result, auto_update.read_result())
        self.assertEqual([auto_update.RUNNING, auto_update.DONE], [state[auto_update.STATUS_KEY]["outcome"]
                                                                  for state in self.saved])

    def test_a_restart_needed_before_the_update_is_not_its_restart(self) -> None:
        (self.tmp / "reboot-required").write_text("*** System restart required ***\n", encoding="utf-8")
        with mock.patch.object(auto_update, "run_upgrade", return_value=(0, "")):
            auto_update.run()
        self.assertFalse(json.loads((self.tmp / "auto-update.json").read_text(encoding="utf-8"))["restart"])

    def test_a_failed_update_leaves_its_output_for_the_failure_page(self) -> None:
        with mock.patch.object(auto_update, "run_upgrade", return_value=(1, "x" * (auto_update.OUTPUT_LIMIT + 5))):
            self.assertEqual(1, auto_update.run())
        result = json.loads((self.tmp / "auto-update.json").read_text(encoding="utf-8"))
        self.assertEqual(auto_update.FAILED, result["outcome"])
        self.assertEqual(1, result["exit_code"])
        self.assertEqual(auto_update.OUTPUT_LIMIT, len(auto_update.read_result()["output"]))
        self.assertEqual(auto_update.FAILED, self.last_try()["outcome"])

    def test_a_manual_update_that_took_the_lock_first_means_try_again(self) -> None:
        with mock.patch.object(auto_update, "run_upgrade", return_value=(7, "Another operation")):
            self.assertEqual(auto_update.EXIT_RETRY, auto_update.run())
        self.assertFalse((self.tmp / "auto-update.json").exists())
        self.assertEqual(auto_update.OTA_BUSY, self.last_try()["reason"])

    def test_another_program_installing_means_try_again(self) -> None:
        # Mint's Update Manager kept APT's lock while the update waited (ticket H-1272): not a failed update.
        with mock.patch.object(auto_update, "run_upgrade", return_value=(auto_update.EXIT_APT_BUSY, "Another program")):
            self.assertEqual(auto_update.EXIT_RETRY, auto_update.run())
        self.assertFalse((self.tmp / "auto-update.json").exists())
        self.assertEqual(auto_update.SKIPPED, self.last_try()["outcome"])
        self.assertEqual(auto_update.APT_BUSY, self.last_try()["reason"])

    def test_three_checks_in_a_row_that_wait(self) -> None:
        # TC-OTA-07: a step of the update says "not yet" (exit code 11), three days in a row. No failure anywhere, so
        # each check tries it again, and nobody is told anything.
        self.state["transactions"] = [waiting_transaction(auto_update.ROLLOUT)]
        auto_update.skip_reason.side_effect = REAL_SKIP_REASON
        checks = {"live_session": False, "overlay_root": False, "ota_busy": False, "apt_busy": False, "metered": False,
                  "battery_low": False, "low_disk": []}
        with mock.patch.multiple(auto_update, **{name: mock.Mock(return_value=value)
                                                 for name, value in checks.items()}), \
                mock.patch.object(auto_update, "run_upgrade", return_value=(EXIT_PENDING, "Waiting: x: rollout\n")) \
                as upgrade:
            for check in range(1, 4):
                with self.subTest(check=check):
                    self.assertEqual(0, auto_update.run())
                    self.assertEqual(check, upgrade.call_count)
                    self.assertEqual((auto_update.SKIPPED, auto_update.ROLLOUT, auto_update.update_key(UPDATE)),
                                     tuple(self.last_try()[key] for key in ("outcome", "reason", "update")))
                    self.assertFalse((self.tmp / "auto-update.json").exists())
        # Nothing in between either: a computer that looks at state.json never finds a failure, and the update is
        # still there, for the version the computer has.
        self.assertEqual({auto_update.RUNNING, auto_update.SKIPPED},
                         {state[auto_update.STATUS_KEY]["outcome"] for state in self.saved})
        self.assertEqual(UPDATE, self.state["available_update"])
        self.assertIsNone(self.state.get("installed_release"))
        auto_update.log_error.assert_not_called()

    def test_a_busy_apt_is_tried_in_fifteen_minutes(self) -> None:
        self.state["transactions"] = [waiting_transaction(auto_update.APT_BUSY, auto_update.ROLLOUT)]
        with mock.patch.object(auto_update, "run_upgrade", return_value=(EXIT_PENDING, "")):
            self.assertEqual(auto_update.EXIT_RETRY, auto_update.run())
        self.assertEqual((auto_update.SKIPPED, auto_update.APT_BUSY), (self.last_try()["outcome"],
                                                                       self.last_try()["reason"]))
        self.assertFalse((self.tmp / "auto-update.json").exists())

    def test_a_restart_is_told_though_a_part_waits(self) -> None:
        # The first steps installed a new kernel, the last one waits for room on the disk: the restart is told, as
        # part of an update that is installed, not as an update that is done or failed.
        self.state["transactions"] = [waiting_transaction(auto_update.DISK)]

        def upgrade():
            (self.tmp / "reboot-required").write_text("*** System restart required ***\n", encoding="utf-8")
            return EXIT_PENDING, "Part of this update waits: disk.\n"

        with mock.patch.object(auto_update, "run_upgrade", side_effect=upgrade):
            self.assertEqual(0, auto_update.run())
        result = json.loads((self.tmp / "auto-update.json").read_text(encoding="utf-8"))
        self.assertEqual((auto_update.DONE, True, True, EXIT_PENDING),
                         (result["outcome"], result["waiting"], result["restart"], result["exit_code"]))
        self.assertEqual(auto_update.update_key(UPDATE), result["update_key"])
        # The update still waits, and says why.
        self.assertEqual((auto_update.SKIPPED, auto_update.DISK), (self.last_try()["outcome"], self.last_try()["reason"]))
        auto_update.log_error.assert_not_called()

        title, body, button = notifier.notification_texts(result)
        self.assertEqual("Part of the CaramOS update is installed. Restart the computer to use it.", f"{title}. {body}")
        self.assertEqual("See what's new", button)
        self.assertEqual(title, notifier_ui.auto_updated_texts(result)[0])
        if subprocess.run(["which", "msgfmt"], capture_output=True).returncode == 0:
            catalog = self.tmp / "locale/vi/LC_MESSAGES"
            catalog.mkdir(parents=True)
            subprocess.run(["msgfmt", "-o", str(catalog / "caramos-ota.mo"), str(ROOT / "po/caramos-ota/vi.po")],
                           check=True)
            code = ("import json, sys\n"
                    "from caramos_ota_notifier import auto_update as n\n"
                    "print(json.dumps(n.notification_texts(json.loads(sys.argv[1]))))\n")
            env = dict(os.environ, PYTHONPATH=str(DIST), CARAMOS_OTA_LOCALEDIR=str(self.tmp / "locale"), LANGUAGE="vi",
                       LANG="vi_VN.UTF-8")
            run = subprocess.run([sys.executable, "-c", code, json.dumps(result)], env=env, capture_output=True,
                                 text=True, timeout=60)
            self.assertEqual(0, run.returncode, run.stderr)
            title, body, _button = json.loads(run.stdout)
            self.assertEqual("CaramOS đã cài một phần bản cập nhật. Bạn khởi động lại máy để dùng nhé.",
                             f"{title}. {body}")

        # Without a new restart nothing is told: the update page says why the rest waits.
        (self.tmp / "auto-update.json").unlink()
        with mock.patch.object(auto_update, "run_upgrade", return_value=(EXIT_PENDING, "")):
            self.assertEqual(0, auto_update.run())
        self.assertFalse((self.tmp / "auto-update.json").exists())

    def test_what_is_left_is_the_update_that_waits(self) -> None:
        # The run left only its last step: the try is recorded for what state.json offers now, so that the Update
        # Center finds why it waits.
        left = dict(UPDATE, migration_ids=["20270101120000_third"])
        self.state["transactions"] = [waiting_transaction(auto_update.ROLLOUT)]

        def upgrade():
            self.state["available_update"] = left
            return EXIT_PENDING, ""

        with mock.patch.object(auto_update, "run_upgrade", side_effect=upgrade):
            self.assertEqual(0, auto_update.run())
        self.assertEqual((auto_update.SKIPPED, auto_update.ROLLOUT, auto_update.update_key(left)),
                         tuple(self.last_try()[key] for key in ("outcome", "reason", "update")))

    def test_the_reason_is_the_first_waiting_step_of_the_newest_update(self) -> None:
        waits, done = waiting_transaction(auto_update.HELD, auto_update.DISK), {"id": "u", "status": "success"}
        for transactions, reason in (([done, waits], auto_update.HELD), ([waits, done], ""), ([], ""),
                                     ([waiting_transaction("a-code-of-a-later-version")], ""),
                                     ([waiting_transaction()], ""), ([dict(waits, pending="held")], ""),
                                     ([dict(waits, pending=["held"])], ""), (["broken"], "")):
            with self.subTest(transactions=transactions):
                self.state["transactions"] = transactions
                self.assertEqual(reason, auto_update.pending_reason())

    def test_nothing_left_to_install(self) -> None:
        with mock.patch("caramos_ota.manifest.resolve_update_plan", return_value=SimpleNamespace(migrations=[],
                                                                                                 target_version="1.4.0")), \
                mock.patch.object(auto_update, "run_upgrade") as upgrade:
            self.assertEqual(0, auto_update.run())
        upgrade.assert_not_called()

    def test_status_lines(self) -> None:
        lines = auto_update.status_lines({auto_update.STATUS_KEY: {"at": "2026-11-23T10:00", "outcome": "skipped",
                                                                   "reason": "metered", "release": "1.4.1"}})
        self.assertEqual(["Automatic updates:    on",
                          "Last automatic try:   2026-11-23T10:00 skipped (metered), CaramOS 1.4.1"], lines)


# The handover's step and changes around it.
OLD, STEP, HOTFIX = "20250101120000_old", "20270101120000_hand_over_to_packages", "20270102120000_hotfix"
READY = handover_download.Readiness(True)
NOT_ITS_TURN = "this computer's turn has not come (5%)"


def waits(reason: str, detail: str = "") -> handover_download.Readiness:
    return handover_download.Readiness(False, reason, detail)


def error(text: str = "apt cannot install caramos-branding") -> handover_download.Readiness:
    return handover_download.Readiness(False, error=text)


class HandoverRunTests(unittest.TestCase):
    """caramos-ota --auto-upgrade with the handover's step in the plan. The conditions, the step's answers and the
    update are made up; the update removes what it installed from the plan and from state.json, as the next check
    does."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-r", str(self.tmp)], check=False))
        self.state: dict = {"schema": 2, "transactions": []}
        self.conditions = {"live_session": False, "overlay_root": False, "ota_busy": False, "apt_busy": False,
                           "metered": False, "battery_low": False, "low_disk": [], "desktop_sessions": []}
        self.begun = False
        # A 1.x computer; {"seeded": {...}} is one that was built from packages (superseded_here() is the real one).
        self.ledger: dict = {"schema": 1, "applied_migrations": []}
        self.log: list[str] = []
        self.offer(STEP)
        say = lambda text: self.log.append(text)   # noqa: E731
        self.prepare = mock.Mock(return_value=READY)
        self.check = mock.Mock(side_effect=AssertionError("only asked while automatic updates are off"))
        self.upgrade = mock.Mock(side_effect=AssertionError("nothing may install"))
        for patcher in (
                mock.patch.object(auto_update, "is_enabled", return_value=True),
                mock.patch("caramos_ota.state.load_state", side_effect=lambda: json.loads(json.dumps(self.state))),
                mock.patch("caramos_ota.state.save_state", side_effect=self.save),
                mock.patch("caramos_ota.release.detect_caramos",
                           return_value=SimpleNamespace(version="1.7.0", codename="noble", channel="stable")),
                mock.patch("caramos_ota.manifest.resolve_update_plan", side_effect=lambda *_a, **_k: self.plan),
                mock.patch("caramos_ota_update.desktop.current_desktop", return_value="cinnamon"),
                mock.patch.object(seed, "load_ledger", side_effect=lambda _path: self.ledger),
                mock.patch.object(seed, "HANDOVER_DONE", self.tmp / "handover-done"),
                mock.patch.multiple(auto_update, **{name: mock.Mock(side_effect=lambda name=name: self.conditions[name])
                                                    for name in self.conditions}),
                mock.patch.object(auto_update, "RESULT_FILE", self.tmp / "auto-update.json"),
                mock.patch.object(auto_update, "REBOOT_REQUIRED", self.tmp / "reboot-required"),
                mock.patch.object(auto_update, "BOOT_FLAG", self.tmp / "boot-update-pending"),
                mock.patch.object(auto_update, "BOOT_GAVE_UP", self.tmp / "boot-update-gave-up"),
                mock.patch.object(auto_update, "log_info", side_effect=say),
                mock.patch.object(auto_update, "log_warn", side_effect=say),
                mock.patch.object(auto_update, "log_error", side_effect=say),
                mock.patch.object(auto_update, "run_upgrade", self.upgrade),
                mock.patch.object(handover_download, "prepare", self.prepare),
                mock.patch.object(handover, "check", self.check),
                mock.patch.object(handover, "begun", side_effect=lambda: self.begun),
                mock.patch("builtins.print")):
            patcher.start()
            self.addCleanup(patcher.stop)

    def save(self, state) -> None:
        self.state = json.loads(json.dumps(state))

    def offer(self, *ids: str, release: str = "1.7.0.1", anytime: tuple[str, ...] = (HOTFIX,)) -> None:
        """What the daily check found."""

        self.plan = MigrationPlan("1.7.0", release, [
            migration(name, ANYTIME if name in anytime else NOBODY_LOGGED_IN) for name in ids])
        for item in self.plan.migrations:
            item.superseded_by = "caramos-settings-common" if item.migration_id == STEP else ""
        self.state["available_update"] = {"release": release, "current_version": "1.7.0", "migration_ids": list(ids),
                                          "packages": [{"name": "x"}]}

    def installs(self, *left: str, code: int = 0, pending: tuple[str, str] | None = None, failed: str = "",
                 release: str | None = None) -> None:
        """From now on an update may run; `left` is what it does not install, `failed` the migration that failed.
        Without one a failed update ended before any migration: APT or the PPA could not be reached. What is left is
        offered for `release`, by default the release that is offered when the update runs."""

        def upgrade():
            if failed:
                self.state.setdefault("transactions", []).append({
                    "id": f"failed-{self.upgrade.call_count}", "status": "failed", "current_migration": failed,
                    "message": "why"})
            if pending:
                self.state["transactions"] = [{"id": "t", "status": "pending", "pending": [
                    {"id": STEP, "reason": pending[0], "detail": pending[1]}]}]
            if left and code == EXIT_PENDING:
                self.offer(*left, release=release or self.plan.target_version)
            return code, "output of the update\n"

        self.upgrade.reset_mock()
        self.upgrade.side_effect = upgrade

    def last_try(self) -> tuple[str, str, str]:
        last = self.state[auto_update.STATUS_KEY]
        return last["outcome"], last["reason"], last["detail"]

    def result(self) -> dict | None:
        return auto_update.read_result()

    def flag(self) -> bool:
        return auto_update.BOOT_FLAG.exists()

    # Not asked --------------------------------------------------------------------------------------

    def test_a_plan_without_the_step_asks_nothing(self) -> None:
        self.offer(HOTFIX)
        self.installs()
        self.assertEqual(0, auto_update.run())
        handover.begun.assert_not_called()
        self.prepare.assert_not_called()
        self.upgrade.assert_called_once_with()

    def test_what_stops_every_update_comes_before_the_step(self) -> None:
        for name, reason in (("live_session", auto_update.LIVE), ("overlay_root", auto_update.OVERLAY),
                             ("metered", auto_update.METERED), ("battery_low", auto_update.BATTERY),
                             ("ota_busy", auto_update.OTA_BUSY), ("apt_busy", auto_update.APT_BUSY)):
            for ids in ((STEP,), (STEP, HOTFIX)):
                with self.subTest(reason=reason, ids=ids), mock.patch.dict(self.conditions, {name: True}):
                    self.offer(*ids)
                    self.assertEqual(auto_update.EXIT_RETRY if reason in auto_update.RETRY else 0, auto_update.run())
                    self.assertEqual((auto_update.SKIPPED, reason, ""), self.last_try())
        self.prepare.assert_not_called()

    def test_without_the_module(self) -> None:
        self.installs()
        attribute = caramos_ota.handover
        self.addCleanup(setattr, caramos_ota, "handover", attribute)
        del caramos_ota.handover
        with mock.patch.dict(sys.modules, {"caramos_ota.handover": None}):
            self.assertEqual(0, auto_update.run())
        self.upgrade.assert_called_once_with()
        self.assertEqual(1, len([line for line in self.log if "andover" in line]), self.log)
        self.prepare.assert_not_called()

    def test_a_computer_on_packages_waits_for_no_handover(self) -> None:
        # Installed from an ISO that was built from packages, or cut between the done marker and the ledger: the runner
        # only records the step as done and writes the new version, and the step's row has nothing to say about it.
        self.prepare.side_effect = AssertionError("nothing to prepare")   # and self.check raises as well
        for name in ("seeded", "marker"):
            with self.subTest(name=name):
                if name == "seeded":
                    self.ledger = {"schema": 1, "seeded": {"by": "caramos-settings-common"}, "applied_migrations": []}
                else:
                    self.ledger = {"schema": 1, "applied_migrations": []}
                    seed.HANDOVER_DONE.write_text("{}\n", encoding="utf-8")
                self.offer(STEP)
                self.installs()
                # Somebody works there: a step that changes nothing waits for no start.
                self.conditions["desktop_sessions"] = ["lan"]
                self.assertEqual(0, auto_update.run())
                self.upgrade.assert_called_once_with()
                self.assertEqual(auto_update.DONE, self.last_try()[0])
                self.assertFalse(self.flag())
                # With automatic updates off no wait is recorded: the login offers the version as every other.
                self.state.pop(auto_update.STATUS_KEY)
                with mock.patch.object(auto_update, "is_enabled", return_value=False):
                    self.assertEqual(0, auto_update.run())
                self.assertNotIn(auto_update.STATUS_KEY, self.state)
        self.prepare.assert_not_called()
        self.check.assert_not_called()

    # Ready ------------------------------------------------------------------------------------------

    def test_ready_and_nobody_logged_in(self) -> None:
        self.installs()
        self.assertEqual(0, auto_update.run())
        self.upgrade.assert_called_once_with()
        self.assertEqual(auto_update.DONE, self.last_try()[0])

    def test_ready_and_someone_logged_in(self) -> None:
        # TC-HO-24
        self.conditions["desktop_sessions"] = ["lan"]
        self.assertEqual(0, auto_update.run())
        self.prepare.assert_called_once()
        self.assertTrue(self.flag())
        # Who is logged in is for the log only.
        self.assertEqual((auto_update.SKIPPED, auto_update.IN_USE, ""), self.last_try())

    def test_someone_logs_in_while_it_downloads(self) -> None:
        # The packages take minutes: what was asked before them counts no more.
        self.offer(OLD, STEP)

        def prepare(_step):
            self.conditions["desktop_sessions"] = ["lan"]
            return READY

        self.prepare.side_effect = prepare
        self.assertEqual(0, auto_update.run())
        self.assertEqual(auto_update.IN_USE, self.last_try()[1])
        self.assertTrue(self.flag())

    # Waiting ----------------------------------------------------------------------------------------

    def test_a_step_that_waits_does_not_hold_the_others(self) -> None:
        self.offer(STEP, HOTFIX)
        self.conditions["desktop_sessions"] = ["lan"]
        self.prepare.return_value = waits(auto_update.ROLLOUT, NOT_ITS_TURN)
        self.installs(STEP, code=EXIT_PENDING, pending=(auto_update.ROLLOUT, NOT_ITS_TURN))
        self.assertEqual(0, auto_update.run())
        self.upgrade.assert_called_once_with()
        self.assertFalse(self.flag())
        # What the step itself said in that run, with its detail (exit code 11).
        self.assertEqual((auto_update.SKIPPED, auto_update.ROLLOUT, NOT_ITS_TURN), self.last_try())
        self.assertIsNone(self.result())

    def test_only_the_step_left_and_waiting(self) -> None:
        for sessions in ([], ["lan"]):
            for reason, detail in ((auto_update.ROLLOUT, NOT_ITS_TURN), (auto_update.HELD, "xfce4-whiskermenu-plugin"),
                                   (auto_update.DISK, "/boot read-only"), (auto_update.PPA_DISABLED, "off"),
                                   (auto_update.NOT_DOWNLOADED, "")):
                with self.subTest(reason=reason, sessions=sessions):
                    self.conditions["desktop_sessions"] = sessions
                    self.prepare.return_value = waits(reason, detail)
                    auto_update.write_boot_flag(self.state["available_update"], 2)
                    for _check in range(3):
                        self.assertEqual(0, auto_update.run())
                        self.assertFalse(self.flag())
                        self.assertFalse(auto_update.BOOT_GAVE_UP.exists())
                        self.assertEqual((auto_update.SKIPPED, reason, detail), self.last_try())
        self.upgrade.assert_not_called()
        self.assertIsNone(self.result())

    def test_a_step_that_waits_for_apt_is_tried_in_fifteen_minutes(self) -> None:
        self.prepare.return_value = waits(auto_update.APT_BUSY)
        self.assertEqual(auto_update.EXIT_RETRY, auto_update.run())
        self.assertEqual((auto_update.SKIPPED, auto_update.APT_BUSY, ""), self.last_try())

    def test_the_others_wait_for_a_start_as_ever(self) -> None:
        self.offer(OLD, STEP)
        self.conditions["desktop_sessions"] = ["lan"]
        for answer in (waits(auto_update.ROLLOUT), error()):
            with self.subTest(answer=answer):
                self.prepare.return_value = answer
                self.assertEqual(0, auto_update.run())
                self.assertTrue(self.flag())
                self.assertEqual((auto_update.SKIPPED, auto_update.IN_USE, ""), self.last_try())
                self.assertIsNone(self.result())
                auto_update.clear_boot_flag()

    # Room -------------------------------------------------------------------------------------------

    def full(self, *_step) -> None:
        self.conditions["low_disk"] = [Shortage("/", need=2000 * MIB, free=1260 * MIB)]

    def test_a_full_disk_when_it_is_its_turn(self) -> None:
        """The step alone asks for its own room: before, the estimate for updates of any kind came after that, and a
        drive that had room for the handover waited for 400 MiB more than the Update Center had told to free."""

        self.full()
        self.installs()
        self.assertEqual(0, auto_update.run())
        self.prepare.assert_called_once()
        self.upgrade.assert_called_once_with()

        # It is not enough for the step: its own number is told.
        self.offer(STEP)
        self.state.pop(auto_update.STATUS_KEY)
        self.prepare.return_value = waits(auto_update.DISK, "/ 342")
        self.assertEqual(0, auto_update.run())
        self.assertEqual((auto_update.SKIPPED, auto_update.DISK, "/ 342"), self.last_try())
        # An error is one of its own: prepare() has looked at the drive (test_a_drive_so_full_that_apt_says_nothing).
        self.prepare.return_value = error()
        self.assertEqual(1, auto_update.run())
        self.assertEqual(auto_update.FAILED, self.last_try()[0])
        self.assertEqual(1, self.upgrade.call_count)

    def test_a_full_disk_before_its_turn(self) -> None:
        self.full()
        self.prepare.return_value = waits(auto_update.ROLLOUT, NOT_ITS_TURN)
        self.assertEqual(0, auto_update.run())
        self.assertEqual((auto_update.SKIPPED, auto_update.ROLLOUT, NOT_ITS_TURN), self.last_try())
        # The other changes need that room.
        self.offer(STEP, HOTFIX)
        self.assertEqual(0, auto_update.run())
        self.assertEqual((auto_update.SKIPPED, auto_update.DISK, "/ 740"), self.last_try())

    def test_a_full_disk_without_the_step(self) -> None:
        self.offer(HOTFIX)
        self.full()
        self.assertEqual(0, auto_update.run())
        self.assertEqual((auto_update.SKIPPED, auto_update.DISK, "/ 740"), self.last_try())
        self.prepare.assert_not_called()

    # Errors -----------------------------------------------------------------------------------------

    def test_an_error_of_the_only_step_is_told_once(self) -> None:
        self.prepare.return_value = error("no packages for MATE")
        for sessions in ([], ["lan"]):
            with self.subTest(sessions=sessions):
                self.conditions["desktop_sessions"] = sessions
                self.state.pop(auto_update.STATUS_KEY, None)
                auto_update.RESULT_FILE.unlink(missing_ok=True)
                auto_update.write_boot_flag(self.state["available_update"], 1)
                self.prepare.reset_mock()
                self.assertEqual(1, auto_update.run())
                self.assertEqual(auto_update.FAILED, self.last_try()[0])
                self.assertFalse(self.flag())
                told = self.result()
                self.assertEqual((auto_update.FAILED, "no packages for MATE", "1.7.0.1", False),
                                 (told["outcome"], told["output"], told["to_version"], told["restart"]))
                # Every later check of this release asks again and tells nothing.
                for _check in range(3):
                    self.assertEqual(1, auto_update.run())
                    self.assertEqual(auto_update.FAILED, self.last_try()[0])
                self.assertEqual(told, self.result())
                self.assertEqual(4, self.prepare.call_count)
                # The next release says it once more, also when it brings nothing else.
                self.offer(STEP, release="1.7.0.2")
                self.assertEqual(1, auto_update.run())
                self.assertEqual("1.7.0.2", self.result()["to_version"])
                self.offer(STEP)

    def test_a_passing_error_does_not_end_the_handover(self) -> None:
        # dpkg-query failed once, or apt's lists were half written: the next check finds everything in order.
        self.prepare.side_effect = [error("dpkg-query failed"), READY]
        self.assertEqual(1, auto_update.run())
        self.installs()
        self.assertEqual(0, auto_update.run())
        self.upgrade.assert_called_once_with()
        self.assertEqual(auto_update.DONE, self.last_try()[0])

    def test_a_fault_of_the_network_does_not_end_the_handover(self) -> None:
        # The step is ready, and Launchpad did not answer `--upgrade`: no migration has run.
        for code in (EXIT_REPO, EXIT_APT):
            with self.subTest(code=code):
                self.state.pop(auto_update.STATUS_KEY, None)
                auto_update.RESULT_FILE.unlink(missing_ok=True)
                # An older failure of the step, of another release, is not this one's.
                self.state["transactions"] = [{"id": "old", "status": "failed", "current_migration": STEP}]
                self.installs(code=code)
                self.assertEqual(code, auto_update.run())
                told = self.result()
                self.assertEqual(auto_update.FAILED, told["outcome"])
                self.assertEqual(code, auto_update.run())
                self.assertEqual(2, self.upgrade.call_count)
                self.assertEqual(told, self.result(), "told once")
                self.installs()
                self.assertEqual(0, auto_update.run())
                self.upgrade.assert_called_once_with()
                self.offer(STEP)

    def test_the_step_that_failed_itself_is_not_tried_again(self) -> None:
        self.installs(code=1, failed=STEP)
        self.assertEqual(1, auto_update.run())
        told = self.result()
        for check in range(4):
            # An evening under overlayroot in between changes nothing.
            frozen = check == 1
            with self.subTest(check=check), mock.patch.dict(self.conditions, {"overlay_root": frozen}):
                self.assertEqual(0, auto_update.run())
                self.assertEqual((auto_update.SKIPPED, auto_update.OVERLAY if frozen else auto_update.FAILED_BEFORE,
                                  ""), self.last_try())
        self.upgrade.assert_called_once_with()
        self.prepare.assert_called_once()
        self.assertEqual(told, self.result())
        self.offer(STEP, release="1.7.0.2")
        self.assertEqual(1, auto_update.run())
        self.assertEqual(2, self.upgrade.call_count)
        self.assertEqual("1.7.0.2", self.result()["to_version"])

    def test_a_migration_for_the_other_edition_does_not_bring_the_failed_step_back(self) -> None:
        """It is only recorded as done here, so the step is alone all the same."""

        self.offer(STEP, HOTFIX)
        self.plan.migrations[1].desktops = ("xfce",)
        self.installs(code=1, failed=STEP)
        with mock.patch("caramos_ota_update.desktop.current_desktop", return_value="cinnamon"):
            self.assertEqual(1, auto_update.run())
            for check in range(4):
                with self.subTest(check=check):
                    self.assertEqual(0, auto_update.run())
                    self.assertEqual((auto_update.SKIPPED, auto_update.FAILED_BEFORE, ""), self.last_try())
        self.upgrade.assert_called_once_with()

    def test_a_failure_of_the_step_counts_for_its_release_only(self) -> None:
        self.installs(code=1, failed=STEP)
        self.assertEqual(1, auto_update.run())
        # The first check of the next release only finds a frozen drive.
        self.offer(STEP, release="1.7.0.2")
        with mock.patch.dict(self.conditions, {"overlay_root": True}):
            self.assertEqual(0, auto_update.run())
        self.installs()
        self.assertEqual(0, auto_update.run())
        self.upgrade.assert_called_once_with()

    def test_a_step_that_waits_after_its_failure_is_tried_again(self) -> None:
        # The hotfix beside it could not install either, so the update stayed the same: the checks after it skip it
        # until the next release brings another one, in which the step waits for its turn.
        self.offer(STEP, HOTFIX)
        self.installs(code=1, failed=STEP)
        self.assertEqual(1, auto_update.run())
        for _check in range(3):
            self.assertEqual(0, auto_update.run())
            self.assertEqual((auto_update.SKIPPED, auto_update.FAILED_BEFORE, ""), self.last_try())
        self.upgrade.assert_called_once_with()
        self.offer(STEP, HOTFIX, release="1.7.0.2")
        self.installs(STEP, code=EXIT_PENDING, pending=(auto_update.ROLLOUT, NOT_ITS_TURN))
        self.assertEqual(0, auto_update.run())
        self.assertEqual((auto_update.SKIPPED, auto_update.ROLLOUT, NOT_ITS_TURN), self.last_try())
        self.assertEqual("1.7.0.2", self.state[auto_update.STATUS_KEY]["release"])
        self.installs()
        self.assertEqual(0, auto_update.run())
        self.upgrade.assert_called_once_with()
        self.assertEqual(("1.7.0.2", auto_update.DONE),
                         (self.state[auto_update.STATUS_KEY]["release"], self.last_try()[0]))

    def test_an_updater_that_was_killed_in_the_step_is_no_failure_of_it(self) -> None:
        # Out of memory: the transaction still says "running", and nobody knows what the step would have said.
        self.installs(code=1, failed=STEP)
        killed = self.upgrade.side_effect

        def upgrade():
            answer = killed()
            self.state["transactions"][-1]["status"] = "running"
            return answer

        self.upgrade.side_effect = upgrade
        self.assertEqual(1, auto_update.run())
        self.assertEqual(1, auto_update.run())
        self.assertEqual(2, self.upgrade.call_count)

    def test_a_failure_of_the_step_is_told_after_a_passing_one(self) -> None:
        # The page of the failure that ends the automatic handover has its own log, not that of an evening without a
        # network; a passing error after it adds nothing.
        self.prepare.return_value = error("dpkg-query failed")
        self.assertEqual(1, auto_update.run())
        first = self.result()
        self.prepare.return_value = READY
        self.begun = True       # what has begun is tried again whatever happened
        self.installs(code=1, failed=STEP)
        self.assertEqual(1, auto_update.run())
        second = self.result()
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual("output of the update\n", second["output"])
        self.prepare.return_value = error("dpkg-query failed")
        self.assertEqual(1, auto_update.run())
        self.prepare.return_value = READY
        self.assertEqual(1, auto_update.run())
        self.assertEqual(second, self.result())

    def test_a_failure_of_a_hotfix_is_not_the_steps(self) -> None:
        self.offer(STEP, HOTFIX)
        self.prepare.return_value = waits(auto_update.ROLLOUT, NOT_ITS_TURN)
        self.installs(code=1, failed=HOTFIX)
        self.assertEqual(1, auto_update.run())
        hotfix = self.result()
        self.assertEqual(0, auto_update.run())
        self.assertEqual((auto_update.SKIPPED, auto_update.FAILED_BEFORE, ""), self.last_try())

        # "Update now" in the Update Center: the hotfix installs, the step waits for its turn.
        self.offer(STEP)
        self.state["transactions"].append({"id": "by hand", "status": "pending", "pending": [
            {"id": STEP, "reason": auto_update.ROLLOUT, "detail": NOT_ITS_TURN}]})
        with mock.patch.object(cli, "load_state", side_effect=lambda: json.loads(json.dumps(self.state))), \
                mock.patch.object(cli, "detect_caramos"), mock.patch.object(cli, "detect_updates"), \
                mock.patch.object(cli, "log_info"):
            cli.offer_what_is_left(unattended=False)
        self.assertEqual((auto_update.SKIPPED, auto_update.ROLLOUT, NOT_ITS_TURN), self.last_try())
        with mock.patch.object(notifier, "enabled", return_value=True):
            self.assertEqual(notifier.LOGIN_SILENT, notifier.login_choice(
                self.state["available_update"], self.state, path=self.tmp / "seen.json"))
        self.assertEqual(0, auto_update.run())
        self.assertEqual((auto_update.SKIPPED, auto_update.ROLLOUT, NOT_ITS_TURN), self.last_try())

        # An error of the step is told although the hotfix's was, for the same release: it has another log.
        self.prepare.return_value = error("no packages for MATE")
        self.assertEqual(1, auto_update.run())
        self.assertNotEqual(hotfix["id"], self.result()["id"])
        self.assertEqual("no packages for MATE", self.result()["output"])
        self.assertEqual(auto_update.update_key(self.state["available_update"]), self.result()["update_key"])

        # Its turn comes.
        self.prepare.return_value = READY
        self.installs()
        self.assertEqual(0, auto_update.run())
        self.upgrade.assert_called_once_with()

    def test_a_hotfix_that_failed_and_came_by_hand_leaves_the_step_its_turn(self) -> None:
        # As above, but nothing settled the record: the next check found the step alone.
        self.offer(STEP, HOTFIX)
        self.installs(code=1, failed=HOTFIX)
        self.assertEqual(1, auto_update.run())
        self.assertEqual(0, auto_update.run())
        self.offer(STEP)
        self.installs()
        self.assertEqual(0, auto_update.run())
        self.upgrade.assert_called_once_with()

    def test_a_run_by_hand_settles_a_step_that_failed(self) -> None:
        # The step failed, and by hand it waits: the automatic update tries it again.
        self.installs(code=1, failed=STEP)
        self.assertEqual(1, auto_update.run())
        self.assertEqual(0, auto_update.run())
        with mock.patch.dict(self.conditions, {"overlay_root": True}):
            self.assertEqual(0, auto_update.run())
        self.state["transactions"].append({"id": "by hand", "status": "pending", "pending": [
            {"id": STEP, "reason": auto_update.DISK, "detail": "/ 740"}]})
        with mock.patch.object(cli, "load_state", side_effect=lambda: json.loads(json.dumps(self.state))), \
                mock.patch.object(cli, "detect_caramos"), mock.patch.object(cli, "detect_updates"), \
                mock.patch.object(cli, "log_info"):
            cli.offer_what_is_left(unattended=False)
        self.assertEqual((auto_update.SKIPPED, auto_update.DISK, "/ 740"), self.last_try())
        self.installs()
        self.assertEqual(0, auto_update.run())
        self.upgrade.assert_called_once_with()

    def test_an_error_after_a_part_that_installed_is_told(self) -> None:
        # The users heard that a part of this release is installed and needs a restart, not that something failed.
        self.offer(STEP, HOTFIX)
        self.prepare.return_value = waits(auto_update.ROLLOUT, NOT_ITS_TURN)
        self.installs(STEP, code=EXIT_PENDING, pending=(auto_update.ROLLOUT, NOT_ITS_TURN))
        installed = self.upgrade.side_effect

        def upgrade():
            auto_update.REBOOT_REQUIRED.write_text("*** System restart required ***\n", encoding="utf-8")
            return installed()

        self.upgrade.side_effect = upgrade
        self.assertEqual(0, auto_update.run())
        self.assertEqual((auto_update.DONE, True), (self.result()["outcome"], self.result()["waiting"]))
        self.prepare.return_value = error()
        self.assertEqual(1, auto_update.run())
        self.assertEqual(auto_update.FAILED, self.result()["outcome"])

    def test_an_error_does_not_hold_the_others(self) -> None:
        for sessions in ([], ["lan"]):
            with self.subTest(sessions=sessions):
                self.state.pop(auto_update.STATUS_KEY, None)
                self.prepare.return_value = error()
                self.offer(OLD, STEP, HOTFIX, anytime=(OLD, HOTFIX))
                self.conditions["desktop_sessions"] = sessions
                self.installs(code=1, failed=STEP)      # as the runner marks a plan whose step is refused
                self.assertEqual(1, auto_update.run())
                self.upgrade.assert_called_once_with()
                self.assertEqual(auto_update.FAILED, self.last_try()[0])
                told = self.result()
                state = json.loads(json.dumps(self.state))
                self.assertEqual(0, auto_update.run())
                self.assertEqual(auto_update.FAILED_BEFORE, self.last_try()[1])

                # The real next check finds the step alone, so the update has another key. Its release is the same.
                self.state = state
                self.offer(STEP)
                for _check in range(3):
                    self.assertEqual(0, auto_update.run())
                    self.assertEqual(auto_update.FAILED_BEFORE, self.last_try()[1])
                self.upgrade.assert_called_once_with()
                self.assertEqual(told, self.result())

                # The next release: its hotfix installs, and the step says its error once more.
                self.offer(STEP, "20270103120000_hotfix", release="1.7.0.2", anytime=("20270103120000_hotfix",))
                self.assertEqual(1, auto_update.run())
                self.assertEqual(2, self.upgrade.call_count)
                self.assertNotEqual(told["id"], self.result()["id"])

    def test_a_failure_of_another_change_is_tried_as_before(self) -> None:
        # Not only the step is left: the failure counts for the same update only.
        self.offer(OLD, STEP, HOTFIX, anytime=(OLD, HOTFIX))
        self.installs(code=1)
        self.assertEqual(1, auto_update.run())
        self.offer(STEP, HOTFIX)
        self.assertEqual(1, auto_update.run())
        self.assertEqual(2, self.upgrade.call_count)

    # An ordinary update that failed (design 4.5: tried again only by a person, or when another update comes) ------

    def report(self) -> str | None:
        """What the daily count sends to the site as `wait` (stats.waiting), from the state.json of now."""

        saved = self.tmp / "state.json"
        saved.write_text(json.dumps(self.state), encoding="utf-8")
        return stats.waiting("1.7.0", saved, rollout_file=self.tmp / "no-rollout.json")

    def fails_once(self) -> dict:
        """A hotfix whose migration fails: the first check installs, fails and tells it."""

        self.offer(HOTFIX)
        self.installs(code=1, failed=HOTFIX)
        self.assertEqual(1, auto_update.run())
        told = self.result()
        self.assertEqual(auto_update.FAILED, told["outcome"])
        self.assertEqual(auto_update.FAILED, self.report())
        return told

    def test_three_checks_after_a_failure_install_once(self) -> None:
        # The fault seen in the engine's VM run (qa-4a 20-ota-07): every second check ran the broken update again.
        told = self.fails_once()
        for check in (2, 3):
            with self.subTest(check=check):
                self.assertEqual(0, auto_update.run())
                self.assertEqual((auto_update.SKIPPED, auto_update.FAILED_BEFORE, ""), self.last_try())
                self.assertEqual(auto_update.FAILED, self.report())
        self.upgrade.assert_called_once_with()
        self.assertEqual(told, self.result(), "one notification for one failed update")

    def test_five_checks_with_other_reasons_in_between(self) -> None:
        # A frozen drive, a battery, a metered connection and the rollout's turn do not wipe the failure out.
        told = self.fails_once()
        update = self.state["available_update"]
        between = {
            2: lambda: self.conditions.update(overlay_root=True),
            3: lambda: auto_update.record(auto_update.SKIPPED, update, auto_update.BATTERY),
            4: lambda: auto_update.record(auto_update.SKIPPED, update, auto_update.METERED),
            5: lambda: auto_update.record(auto_update.SKIPPED, update, auto_update.ROLLOUT, NOT_ITS_TURN),
        }
        for check in range(2, 7):
            with self.subTest(check=check):
                self.conditions["overlay_root"] = False
                if check in between:
                    between[check]()
                self.assertEqual(0, auto_update.run())
                self.assertEqual(auto_update.FAILED, self.report())
        self.assertEqual((auto_update.SKIPPED, auto_update.FAILED_BEFORE, ""), self.last_try())
        self.upgrade.assert_called_once_with()
        self.assertEqual(told, self.result())
        with mock.patch.object(notifier, "enabled", return_value=True):
            self.assertEqual((auto_update.FAILED_BEFORE, ""), notifier.waiting(update, self.state))

    def test_another_update_is_tried(self) -> None:
        told = self.fails_once()
        self.assertEqual(0, auto_update.run())
        auto_update.record(auto_update.SKIPPED, self.state["available_update"], auto_update.BATTERY)
        # The next release has a fix: its key is another one.
        self.offer(HOTFIX, release="1.7.0.2")
        self.installs()
        self.assertEqual(0, auto_update.run())
        self.upgrade.assert_called_once_with()
        self.assertEqual(auto_update.DONE, self.last_try()[0])
        self.assertNotEqual(told["id"], self.result()["id"])
        self.assertIsNone(self.report())

    def test_a_run_by_hand_in_between_lets_it_be_tried_again(self) -> None:
        self.fails_once()
        self.assertEqual(0, auto_update.run())
        auto_update.record(auto_update.SKIPPED, self.state["available_update"], auto_update.METERED)
        # "Update now" in the Update Center gets past the failing migration; a step of the same update waits.
        self.state["transactions"].append({"id": "by hand", "status": "pending", "pending": [
            {"id": HOTFIX, "reason": auto_update.DISK, "detail": "/ 740"}]})
        with mock.patch.object(cli, "load_state", side_effect=lambda: json.loads(json.dumps(self.state))), \
                mock.patch.object(cli, "detect_caramos"), mock.patch.object(cli, "detect_updates"), \
                mock.patch.object(cli, "log_info"):
            cli.offer_what_is_left(unattended=False)
        self.assertEqual((auto_update.SKIPPED, auto_update.DISK, "/ 740"), self.last_try())
        self.assertEqual(auto_update.DISK, self.report())
        self.installs()
        self.assertEqual(0, auto_update.run())
        self.upgrade.assert_called_once_with()
        self.assertEqual(auto_update.DONE, self.last_try()[0])

    def test_a_state_file_of_a_released_version_keeps_the_failure(self) -> None:
        # Written by caramos-ota 1.6.0: the check after the failure, without the field that remembers it.
        self.offer(HOTFIX)
        update = self.state["available_update"]
        self.state[auto_update.STATUS_KEY] = {
            "at": "2026-12-23T17:01:11+07:00", "outcome": auto_update.SKIPPED, "reason": auto_update.FAILED_BEFORE,
            "update": auto_update.update_key(update), "release": "1.7.0.1", "detail": "", "step_failed": False}
        self.assertEqual(auto_update.FAILED, self.report())
        for check in range(3):
            with self.subTest(check=check):
                self.conditions["battery_low"] = check == 1
                self.assertEqual(0, auto_update.run())
                self.assertEqual(auto_update.FAILED, self.report())
        self.upgrade.assert_not_called()
        self.assertIsNone(self.result())
        # Another update's old record is not this one's.
        self.state[auto_update.STATUS_KEY]["update"] = "1.7.0.1:20261223200000_other"
        self.installs()
        self.assertEqual(0, auto_update.run())
        self.upgrade.assert_called_once_with()

    def test_the_handover_alone_keeps_its_own_rule(self) -> None:
        # Its failure counts for the release, through skips; a failure of the preparation does not end it.
        self.installs(code=1, failed=STEP)
        self.assertEqual(1, auto_update.run())
        told = self.result()
        update = self.state["available_update"]
        for check in range(5):
            with self.subTest(check=check):
                if check == 2:
                    auto_update.record(auto_update.SKIPPED, update, auto_update.BATTERY)
                self.assertEqual(0, auto_update.run())
                self.assertEqual((auto_update.SKIPPED, auto_update.FAILED_BEFORE, ""), self.last_try())
        self.upgrade.assert_called_once_with()
        self.assertEqual(told, self.result())
        # Another release: the preparation fails, and each check asks the step again.
        self.offer(STEP, release="1.7.0.2")
        self.prepare.return_value = error()
        for _check in range(3):
            self.assertEqual(1, auto_update.run())
        self.assertEqual(4, self.prepare.call_count)
        self.assertEqual(auto_update.FAILED, self.report())
        # Then it waits for its turn: nothing has failed in that try, and the site hears why it waits.
        self.prepare.return_value = waits(auto_update.ROLLOUT, NOT_ITS_TURN)
        self.assertEqual(0, auto_update.run())
        self.assertEqual(auto_update.ROLLOUT, self.report())
        self.prepare.return_value = READY
        self.installs()
        self.assertEqual(0, auto_update.run())
        self.upgrade.assert_called_once_with()

    def test_a_run_cut_after_the_done_marker_follows_a_failure(self) -> None:
        # The preparation failed once (a mirror for a moment); the next check installs the handover alone and is cut
        # between the done marker and the ledger. That try is decided by its own end, not by the failure before it:
        # the next check finishes the update (the runner records the step), as without that failure.
        self.prepare.return_value = error()
        self.assertEqual(1, auto_update.run())
        self.assertEqual(auto_update.FAILED, self.last_try()[0])
        self.prepare.return_value = READY

        class Cut(BaseException):
            pass

        def cut():
            seed.HANDOVER_DONE.write_text("{}\n", encoding="utf-8")
            raise Cut()

        self.upgrade.side_effect = cut
        with self.assertRaises(Cut):
            auto_update.run()
        self.assertEqual(auto_update.RUNNING, self.last_try()[0])
        self.assertIsNone(self.report(), "a try that runs is no failure yet")
        self.installs()
        for check in range(2):
            with self.subTest(check=check):
                self.assertEqual(0, auto_update.run())
                self.assertEqual(auto_update.DONE, self.last_try()[0])
        self.assertEqual(2, self.upgrade.call_count, "the harness keeps offering it after DONE")
        self.assertEqual(2, self.prepare.call_count, "a computer past the marker prepares nothing")

    def test_a_handover_alone_that_waits_for_a_lock_after_a_failure_is_no_failure(self) -> None:
        # The records that install() writes after its try began are of that try: a lock it waits for is reported as a
        # lock, not as the failure of the try before it.
        self.prepare.return_value = error()
        self.assertEqual(1, auto_update.run())
        self.prepare.return_value = READY
        for code, reason in ((auto_update.EXIT_LOCK, auto_update.OTA_BUSY),
                             (auto_update.EXIT_APT_BUSY, auto_update.APT_BUSY)):
            with self.subTest(reason=reason):
                self.installs(code=code)
                self.assertEqual(auto_update.EXIT_RETRY, auto_update.run())
                self.assertEqual((auto_update.SKIPPED, reason, ""), self.last_try())
                self.assertEqual(reason, self.report())

    # Begun ------------------------------------------------------------------------------------------

    def test_begun_is_not_held_by_a_failure(self) -> None:
        self.begun = True
        self.offer(OLD, STEP, anytime=(OLD,))
        self.installs(code=1)
        self.assertEqual(1, auto_update.run())
        told = self.result()
        self.assertEqual(auto_update.FAILED, told["outcome"])
        # The same update, and the one that is left of it: tried again, told once.
        self.assertEqual(1, auto_update.run())
        self.offer(STEP)
        self.assertEqual(1, auto_update.run())
        self.assertEqual(3, self.upgrade.call_count)
        self.assertEqual(told, self.result())
        # An error of prepare() neither.
        self.prepare.return_value = error()
        self.assertEqual(1, auto_update.run())
        self.assertEqual(auto_update.FAILED, self.last_try()[0])
        self.assertEqual(told, self.result())
        self.assertEqual(3, self.upgrade.call_count)
        # Another release tells it again, and an end is told.
        self.offer(STEP, release="1.7.0.2")
        self.assertEqual(1, auto_update.run())
        self.assertNotEqual(told["id"], self.result()["id"])
        self.prepare.return_value = READY
        self.installs()
        self.assertEqual(0, auto_update.run())
        self.assertEqual(auto_update.DONE, self.result()["outcome"])

    def test_two_failures_of_other_updates_are_both_told(self) -> None:
        # Once per release is the rule of a handover that has begun only.
        for ids in ((STEP, HOTFIX), (HOTFIX,)):
            with self.subTest(ids=ids):
                self.offer(*ids)
                self.installs(code=1)
                auto_update.run()
                told = self.result()
                self.state.pop(auto_update.STATUS_KEY)
                auto_update.run()
                self.assertNotEqual(told["id"], self.result()["id"])

    def test_begun_holds_the_others(self) -> None:
        self.begun = True
        self.offer(STEP, HOTFIX)
        self.prepare.return_value = waits(auto_update.DISK, "/var 120")
        self.assertEqual(0, auto_update.run())
        self.assertEqual((auto_update.SKIPPED, auto_update.DISK, "/var 120"), self.last_try())
        self.prepare.return_value = error("dpkg --configure failed")
        self.assertEqual(1, auto_update.run())
        self.assertEqual(auto_update.FAILED, self.last_try()[0])
        self.assertEqual("dpkg --configure failed", self.result()["output"])
        self.upgrade.assert_not_called()

    # Automatic updates off --------------------------------------------------------------------------

    def test_automatic_updates_off(self) -> None:
        auto_update.is_enabled.return_value = False
        for reason in sorted(auto_update.WAITS_ITS_TURN):
            with self.subTest(reason=reason):
                self.check.side_effect = [handover.Wait(reason, "why")]
                self.assertEqual(0, auto_update.run())
                self.assertEqual((auto_update.SKIPPED, reason, "why"), self.last_try())
        self.assertIs(self.plan.migrations[0], self.check.call_args.args[0])
        self.assertEqual({"manual": False}, self.check.call_args.kwargs)

        # Its turn has come, or it is something that the person has to do or to read: offered as every update.
        chosen = handover.Set("cinnamon", ("caramos-desktop-cinnamon=1.7.0-0caramos1",), {}, False)
        for answer in (chosen, handover.Wait(auto_update.HELD, "x"), handover.Wait(auto_update.DISK, "/ 740"),
                       handover.HandoverError("no packages for MATE"), RuntimeError("broken")):
            with self.subTest(answer=answer):
                self.state.pop(auto_update.STATUS_KEY, None)
                self.check.side_effect = [answer]
                self.assertEqual(0, auto_update.run())
                self.assertNotIn(auto_update.STATUS_KEY, self.state)
        # Nothing is fetched or installed.
        self.prepare.assert_not_called()
        self.upgrade.assert_not_called()
        self.assertFalse(self.flag())

    def test_automatic_updates_off_asks_for_the_step_alone(self) -> None:
        auto_update.is_enabled.return_value = False   # self.check raises when it is asked
        for ids in ((HOTFIX,), (STEP, HOTFIX), (OLD, STEP)):
            with self.subTest(ids=ids):
                self.offer(*ids)
                self.assertEqual(0, auto_update.run())
        self.offer(STEP)
        for name in ("live_session", "overlay_root"):
            with self.subTest(name=name), mock.patch.dict(self.conditions, {name: True}):
                self.assertEqual(0, auto_update.run())
        self.state["available_update"] = None
        self.assertEqual(0, auto_update.run())
        self.check.assert_not_called()
        self.assertNotIn(auto_update.STATUS_KEY, self.state)

    def check_by_hand(self, at: str, *arguments: str) -> None:
        """`caramos-ota --check` at that time, as the timer and the Update Center run it."""

        offered = self.state["available_update"]

        def detect(_release, state):
            state["available_update"] = offered
            self.save(state)
            return SimpleNamespace(release=(offered or {}).get("release")), ["x"] if offered else []

        with contextlib.ExitStack() as stack:
            for name in ("require_root", "init_log", "acquire_lock", "log_info", "banner", "verify_repo", "apt_update",
                         "self_update_ota_if_needed", "finish_outside_packages", "update_own_apps"):
                stack.enter_context(mock.patch.object(cli, name))
            for patcher in (mock.patch.object(cli, "load_state",
                                              side_effect=lambda: json.loads(json.dumps(self.state))),
                            mock.patch.object(cli, "save_state", side_effect=self.save),
                            mock.patch.object(cli, "detect_caramos", return_value=SimpleNamespace(version="1.7.0")),
                            mock.patch.object(cli, "repair_unfinished", return_value=(False, {})),
                            mock.patch.object(cli, "detect_updates", side_effect=detect),
                            mock.patch.object(cli.stats, "run_from_check"),
                            mock.patch.object(cli.zalo_update, "resume_in_background"),
                            mock.patch.object(cli, "now_iso", return_value=at),
                            mock.patch.object(auto_update, "now_iso", return_value=at)):
                stack.enter_context(patcher)
            self.assertEqual(0, cli.main(["--check", *arguments]))
        self.assertEqual(at, self.state["last_check"])

    def login(self, at: str) -> str:
        with mock.patch.object(notifier, "enabled", side_effect=lambda: auto_update.is_enabled()):
            return notifier.login_choice(self.state["available_update"], self.state,
                                         now=datetime.fromisoformat(at), path=self.tmp / "seen.json")

    def test_a_check_by_hand_records_the_wait_too(self) -> None:
        # The Update Center that somebody opens runs --check and nothing after it: without a record of its own, its
        # last_check would make the record of the daily check look old, and the login would open the window.
        auto_update.is_enabled.return_value = False
        self.check.side_effect = None
        self.check.return_value = handover.Wait(auto_update.ROLLOUT, NOT_ITS_TURN)
        self.check_by_hand("2027-01-04T08:20:00+07:00")
        with mock.patch.object(auto_update, "now_iso", return_value="2027-01-04T08:20:30+07:00"):
            self.assertEqual(0, auto_update.run())     # after the daily check
        self.assertEqual("2027-01-04T08:20:30+07:00", self.state[auto_update.STATUS_KEY]["at"])
        self.check_by_hand("2027-01-04T13:30:00+07:00")
        self.assertEqual("2027-01-04T13:30:00+07:00", self.state[auto_update.STATUS_KEY]["at"])
        self.assertEqual(notifier.LOGIN_SILENT, self.login("2027-01-04T14:00:00+07:00"))
        # Its turn comes: the next daily check leaves the record as it is, and the login offers the update.
        self.check.return_value = handover.Set("cinnamon", (), {}, False)
        self.check_by_hand("2027-01-05T08:20:00+07:00")
        self.assertEqual("2027-01-04T13:30:00+07:00", self.state[auto_update.STATUS_KEY]["at"])
        self.assertEqual(notifier.LOGIN_WINDOW, self.login("2027-01-05T09:00:00+07:00"))

    def test_the_check_asks_only_with_the_switch_off(self) -> None:
        self.check_by_hand("2027-01-04T08:20:00+07:00")   # self.check raises when it is asked
        auto_update.is_enabled.return_value = False
        self.check_by_hand("2027-01-04T08:20:00+07:00", "--dry-run")
        self.state["available_update"] = None
        self.check_by_hand("2027-01-04T08:20:00+07:00")
        self.check.assert_not_called()

    # The detail -------------------------------------------------------------------------------------

    def test_the_detail_is_not_reported(self) -> None:
        self.prepare.return_value = waits(auto_update.HELD, "xfce4-whiskermenu-plugin")
        self.assertEqual(0, auto_update.run())
        self.assertEqual("xfce4-whiskermenu-plugin", self.last_try()[2])
        path = self.tmp / "state.json"
        path.write_text(json.dumps(self.state), encoding="utf-8")
        self.assertEqual(auto_update.HELD, stats.waiting("1.7.0", path, self.tmp / "no-rollout.json"))
        self.assertNotIn("whisker", " ".join(auto_update.status_lines(self.state)))

    def test_a_run_by_hand_that_waits_keeps_the_detail(self) -> None:
        # cli.offer_what_is_left settles a failed automatic try with why the step waits now.
        self.state["transactions"] = [{"id": "t", "status": "pending", "pending": [
            {"id": STEP, "reason": auto_update.DISK, "detail": "/ 740"}]}]
        auto_update.record(auto_update.FAILED, self.state["available_update"])
        with mock.patch.object(cli, "load_state", side_effect=lambda: json.loads(json.dumps(self.state))), \
                mock.patch.object(cli, "detect_caramos"), mock.patch.object(cli, "detect_updates"), \
                mock.patch.object(cli, "log_info"):
            cli.offer_what_is_left(unattended=False)
        self.assertEqual((auto_update.SKIPPED, auto_update.DISK, "/ 740"), self.last_try())

    def test_a_run_by_hand_that_leaves_the_step_opens_no_window(self) -> None:
        # "Update now" with automatic updates off: everything but the step installs.
        auto_update.is_enabled.return_value = False
        self.check.side_effect = None
        self.check.return_value = handover.Wait(auto_update.ROLLOUT, NOT_ITS_TURN)
        self.state["last_check"] = "2027-01-04T13:30:00+07:00"
        with mock.patch.object(cli, "load_state", side_effect=lambda: json.loads(json.dumps(self.state))), \
                mock.patch.object(cli, "detect_caramos"), mock.patch.object(cli, "detect_updates"), \
                mock.patch.object(auto_update, "now_iso", return_value="2027-01-04T13:31:00+07:00"):
            cli.offer_what_is_left(unattended=True)
            self.assertNotIn(auto_update.STATUS_KEY, self.state)
            cli.offer_what_is_left(unattended=False)
        self.assertEqual((auto_update.SKIPPED, auto_update.ROLLOUT, NOT_ITS_TURN), self.last_try())
        self.assertEqual(notifier.LOGIN_SILENT, self.login("2027-01-04T14:00:00+07:00"))

    def test_without_leaves_the_plan_alone(self) -> None:
        self.offer(OLD, STEP, HOTFIX)
        step = handover.step_in(self.plan)
        others = auto_update.without(self.plan, step)
        self.assertEqual([OLD, HOTFIX], [item.migration_id for item in others.migrations])
        self.assertEqual(self.plan.target_version, others.target_version)
        self.assertEqual(3, len(self.plan.migrations))


class UnattendedRunTests(unittest.TestCase):
    def test_the_update_runs_without_questions_and_holds_off_shutdown(self) -> None:
        inhibitor = mock.Mock(pid=4242)
        with mock.patch.object(auto_update.subprocess, "Popen", return_value=inhibitor) as popen, \
                mock.patch.object(auto_update.subprocess, "run",
                                  return_value=SimpleNamespace(returncode=0, stdout="Update complete.\n")) as run, \
                mock.patch.object(auto_update.os, "killpg") as killpg:
            self.assertEqual((0, "Update complete.\n"), auto_update.run_upgrade("vi"))
        argv = popen.call_args.args[0]
        self.assertEqual(["systemd-inhibit", "--what=shutdown", "--mode=block", "--who=CaramOS"], argv[:4])
        self.assertIn(f"--why={auto_update.INHIBIT_WHY['vi']}", argv)
        self.assertEqual(["/usr/bin/caramos-ota", "--upgrade", "--yes", "--unattended"], run.call_args.args[0])
        env = run.call_args.kwargs["env"]
        for name, value in auto_update.UNATTENDED_ENV.items():
            self.assertEqual(value, env[name])
        self.assertIs(subprocess.DEVNULL, run.call_args.kwargs["stdin"])
        killpg.assert_called_once_with(4242, auto_update.signal.SIGTERM)

    def test_without_logind_the_update_still_runs(self) -> None:
        with mock.patch.object(auto_update.subprocess, "Popen", side_effect=OSError("no systemd-inhibit")), \
                mock.patch.object(auto_update.subprocess, "run",
                                  return_value=SimpleNamespace(returncode=0, stdout="")), \
                mock.patch.object(auto_update, "log_warn"):
            self.assertEqual((0, ""), auto_update.run_upgrade("en"))

    def test_dpkg_keeps_configuration_files_an_administrator_changed(self) -> None:
        self.assertEqual("noninteractive", auto_update.UNATTENDED_ENV["DEBIAN_FRONTEND"])
        shipped = ROOT / auto_update.APT_CONFIG.lstrip("/")
        text = shipped.read_text(encoding="utf-8")
        self.assertIn('"--force-confdef";', text)
        self.assertIn('"--force-confold";', text)
        if subprocess.run(["which", "apt-config"], capture_output=True).returncode == 0:
            dump = subprocess.run(["apt-config", "dump"], env=dict(os.environ, APT_CONFIG=str(shipped)),
                                  capture_output=True, text=True).stdout
            self.assertIn('DPkg::Options:: "--force-confold";', dump)


class CliTests(unittest.TestCase):
    def test_the_options(self) -> None:
        parser = cli.build_parser()
        self.assertEqual("off", parser.parse_args(["--auto-update", "off"]).auto_update)
        self.assertEqual("auto_update", cli.selected_action(parser.parse_args(["--auto-update", "on"])))
        self.assertEqual("auto_upgrade", cli.selected_action(parser.parse_args(["--auto-upgrade"])))
        self.assertEqual("upgrade", cli.selected_action(parser.parse_args(["--upgrade", "--yes", "--unattended"])))
        with self.assertRaises(SystemExit), mock.patch("sys.stderr"):
            parser.parse_args(["--auto-update", "maybe"])

    def test_auto_update_changes_the_setting_without_the_ota_lock(self) -> None:
        with mock.patch.object(cli, "require_root"), mock.patch.object(cli, "init_log"), \
                mock.patch.object(cli, "acquire_lock") as lock, \
                mock.patch.object(cli.auto_update, "change_setting") as change, mock.patch("builtins.print"):
            self.assertEqual(0, cli.main(["--auto-update", "off"]))
        lock.assert_not_called()
        self.assertIs(False, change.call_args.args[0])

    def test_auto_upgrade_runs_the_automatic_update_without_the_lock(self) -> None:
        with mock.patch.object(cli, "require_root"), mock.patch.object(cli, "init_log"), \
                mock.patch.object(cli, "acquire_lock") as lock, mock.patch.object(cli, "log_info"), \
                mock.patch.object(cli.auto_update, "run", return_value=75):
            self.assertEqual(75, cli.main(["--auto-upgrade"]))
        lock.assert_not_called()

    def test_an_unattended_update_tells_the_migration_runner(self) -> None:
        with mock.patch.object(cli, "current_lock_fd", return_value=9), \
                mock.patch.object(cli.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run, \
                mock.patch.object(cli, "log_info"):
            cli.run_migration_update("1.4.1", dry_run=False, unattended=True)
            self.assertIn("--unattended", run.call_args.args[0])
            cli.run_migration_update("1.4.1", dry_run=False)
            self.assertNotIn("--unattended", run.call_args.args[0])

    def test_the_codes_of_design_4_5(self) -> None:
        codes = ("rollout", "rollout-unreachable", "not-published", "not-downloaded", "ppa-disabled", "held")
        constants = (auto_update.ROLLOUT, auto_update.ROLLOUT_UNREACHABLE, auto_update.NOT_PUBLISHED,
                     auto_update.NOT_DOWNLOADED, auto_update.PPA_DISABLED, auto_update.HELD)
        self.assertEqual(codes, constants)
        for code in (*codes, "boot-fat", "half-installed"):
            self.assertIn(code, auto_update.REASONS)
        self.assertEqual(len(auto_update.REASONS), len(set(auto_update.REASONS)))
        self.assertFalse(auto_update.RETRY & set(codes))

    def test_a_waiting_step_is_no_failure(self) -> None:
        # What is left is offered again in state.json; not this computer's (tests/test_pending_outcome.py has that).
        self.enterContext(mock.patch.object(cli, "offer_what_is_left"))
        with mock.patch.object(cli, "current_lock_fd", return_value=9), \
                mock.patch.object(cli.subprocess, "run", return_value=SimpleNamespace(returncode=11)), \
                mock.patch.object(cli, "log_info"), mock.patch.object(cli, "log_error") as log_error, \
                mock.patch.object(cli, "load_state", return_value={}), \
                mock.patch.object(cli.auto_update, "pending_wait", return_value=("held", "")), \
                mock.patch("builtins.print") as printed:
            with self.assertRaises(SystemExit) as stopped:
                cli.run_migration_update("1.7.0", dry_run=False, unattended=True)
        self.assertEqual(11, stopped.exception.code)
        log_error.assert_not_called()
        said = " ".join(str(call.args[0]) for call in printed.call_args_list)
        # The reason, not a promise: a held package or a switched-off source waits for the person (plan 4b, Task 8).
        self.assertIn("Part of this update is not installed yet. Some software is held at its old version", said)
        self.assertNotIn("tries again by itself", said)
        self.assertNotIn("try again", said)
        self.assertNotIn("Update complete", said)
        with mock.patch.object(cli, "current_lock_fd", return_value=9), \
                mock.patch.object(cli.subprocess, "run", return_value=SimpleNamespace(returncode=11)), \
                mock.patch.object(cli, "log_info"), mock.patch.object(cli, "log_error"), \
                mock.patch.object(cli, "load_state", return_value={}), \
                mock.patch.object(cli.auto_update, "pending_wait", return_value=("", "")), \
                mock.patch("builtins.print") as printed, self.assertRaises(SystemExit):
            cli.run_migration_update("1.7.0", dry_run=False, unattended=True)
        self.assertIn("Part of this update is not installed yet.",
                      " ".join(str(call.args[0]) for call in printed.call_args_list))
        # state.json that cannot be read or written: the words go, the exit code stays.
        with mock.patch.object(cli, "current_lock_fd", return_value=9), \
                mock.patch.object(cli.subprocess, "run", return_value=SimpleNamespace(returncode=11)), \
                mock.patch.object(cli, "log_info"), mock.patch.object(cli, "log_error"), \
                mock.patch.object(cli, "log_warn") as log_warn, \
                mock.patch.object(cli, "load_state", return_value={}), \
                mock.patch.object(cli.auto_update, "pending_wait", side_effect=PermissionError(13, "denied")), \
                mock.patch("builtins.print") as printed, self.assertRaises(SystemExit) as stopped:
            cli.run_migration_update("1.7.0", dry_run=False, unattended=True)
        self.assertEqual(11, stopped.exception.code)
        self.assertIn("Part of this update is not installed yet.",
                      " ".join(str(call.args[0]) for call in printed.call_args_list))
        log_warn.assert_called_once()

    def test_an_upgrade_with_a_waiting_step_ends_with_its_code(self) -> None:
        # The whole `caramos-ota --upgrade --yes --unattended` that the automatic update starts, down to the runner.
        release = SimpleNamespace(version="1.4.0")
        updates = [SimpleNamespace(name="x", current_version="", available_version="1.4.1")]
        # Why it waits is read from state.json; not this computer's.
        self.enterContext(mock.patch.object(cli, "load_state", return_value={}))
        self.enterContext(mock.patch.object(cli.auto_update, "pending_wait", return_value=("held", "")))
        self.enterContext(mock.patch.object(cli, "offer_what_is_left"))
        with mock.patch.object(cli, "require_root"), mock.patch.object(cli, "init_log"), \
                mock.patch.object(cli, "acquire_lock"), mock.patch.object(cli, "log_info"), \
                mock.patch.object(cli, "log_error") as log_error, \
                mock.patch.object(cli, "current_lock_fd", return_value=9), \
                mock.patch.object(cli, "load_state", return_value={}), \
                mock.patch.object(cli, "save_state") as save_state, \
                mock.patch.object(cli, "detect_caramos", return_value=release), mock.patch.object(cli, "banner"), \
                mock.patch.object(cli, "verify_repo"), mock.patch.object(cli, "apt_update"), \
                mock.patch.object(cli, "self_update_ota_if_needed"), \
                mock.patch.object(cli, "finish_outside_packages"), mock.patch.object(cli, "update_own_apps"), \
                mock.patch.object(cli.zalo_update, "resume_in_background"), \
                mock.patch.object(cli, "detect_updates", return_value=(SimpleNamespace(release="1.4.1"), updates)), \
                mock.patch.object(cli.subprocess, "run", return_value=SimpleNamespace(returncode=EXIT_PENDING),
                                  side_effect=lambda *_a, **_k: save_state.reset_mock() or mock.DEFAULT) as runner, \
                mock.patch("builtins.print") as printed:
            with self.assertRaises(SystemExit) as stopped:
                cli.main(["--upgrade", "--yes", "--unattended"])
        self.assertEqual(EXIT_PENDING, stopped.exception.code)
        self.assertEqual("/usr/bin/caramos-ota-update", runner.call_args.args[0][0])
        log_error.assert_not_called()
        # The runner wrote why it waits into state.json: this process must not write its older copy over it.
        save_state.assert_not_called()
        said = " ".join(str(call.args[0]) for call in printed.call_args_list if call.args)
        self.assertNotIn("Update complete", said)
        self.assertNotIn("is now on version", said)

    def test_the_restart_after_the_self_update_keeps_unattended(self) -> None:
        release = SimpleNamespace(version="1.4.0")
        with mock.patch.object(cli, "require_root"), mock.patch.object(cli, "init_log"), \
                mock.patch.object(cli, "acquire_lock"), mock.patch.object(cli, "log_info"), \
                mock.patch.object(cli, "load_state", return_value={}), mock.patch.object(cli, "save_state"), \
                mock.patch.object(cli, "detect_caramos", return_value=release), mock.patch.object(cli, "banner"), \
                mock.patch.object(cli, "verify_repo"), mock.patch.object(cli, "apt_update"), \
                mock.patch.object(cli.zalo_update, "resume_in_background"), \
                mock.patch.object(cli, "self_update_ota_if_needed") as self_update, \
                mock.patch.object(cli, "detect_updates", return_value=(SimpleNamespace(release="1.4.1"), ["x"])), \
                mock.patch.object(cli, "do_upgrade") as upgrade, mock.patch("builtins.print"):
            cli.main(["--upgrade", "--yes", "--unattended"])
        self.assertEqual(["caramos-ota", "--upgrade", "--yes", "--skip-self-update", "--unattended"],
                         self_update.call_args.kwargs["reexec_args"])
        self.assertTrue(upgrade.call_args.kwargs["unattended"])

    def test_the_migration_runner_passes_it_to_the_migrations(self) -> None:
        contexts = []
        with mock.patch.object(update_cli, "init_log"), mock.patch.object(update_cli, "acquire_lock"), \
                mock.patch.object(update_cli, "log_info"), \
                mock.patch.object(update_cli, "_read_current_version", return_value="1.4.0"), \
                mock.patch.object(update_cli, "_current_release_values", return_value={}), \
                mock.patch.object(update_cli, "MigrationRunner",
                                  side_effect=lambda context: contexts.append(context) or mock.Mock()):
            update_cli.main(["--unattended", "--lock-fd", "9"])
            update_cli.main(["--lock-fd", "9"])
        self.assertEqual([True, False], [context.unattended for context in contexts])


class ClassificationTests(unittest.TestCase):
    """Which migrations an automatic update runs while people work (the manifests' "unattended")."""

    # Until 1.5.4.2 ten migrations (20260715090258 .. 20261105120000) waited for nobody to be logged in, so a computer
    # still on 1.0.x installed them only at a start with the network up, and a start without it left the computer
    # behind for good. They run while people work now and leave what shows for the next login
    # (caramos_ota_update.deferred). So does the legacy v1_0_12 (Lotus helpers only); the older legacy migrations
    # (CaramOS 1.0.2 .. 1.0.11) still wait, for computers older than 1.0.11.
    CONVERTED = (
        "20260715090258_install_control_center",
        "20260803120000_apply_three_dock_taskbar",
        "20260804223346_change_default_wallpaper",
        "20260805111120_update_taskbar_pins_cleanup_desktop",
        "20260808090000_restore_power_profiles_daemon",
        "20261009120000_add_app_center_launcher",
        "20261010120100_lighten_desktop_session",
        "20261012180000_add_help_applet",
        "20261018120000_restore_taskbar_after_cinnamon_update",
        "20261105120000_keep_lotus_settings",
    )

    def test_every_timestamp_migration_says_when_it_may_run(self) -> None:
        for manifest in sorted(MIGRATIONS.glob("2*/manifest.json")):
            with self.subTest(migration=manifest.parent.name):
                raw = json.loads(manifest.read_text(encoding="utf-8"))
                self.assertIn(raw.get("unattended"), (ANYTIME, NOBODY_LOGGED_IN))

    def test_no_timestamp_migration_waits_for_nobody_to_be_logged_in(self) -> None:
        # The update at start-up (caramos-ota-boot-update.service) is left to computers older than 1.0.12. A migration
        # leaves what shows for the next login instead (caramos_ota_update.deferred, MIGRATIONS.md). The one exception:
        # nothing installs the CaramOS packages under an open desktop by itself (plan 4b, the handover's step).
        catalog = {item.migration_id: item for item in discover_migrations()}
        waiting = [migration_id for migration_id, item in catalog.items()
                   if not item.legacy and item.unattended == NOBODY_LOGGED_IN]
        self.assertEqual([], [migration_id for migration_id in waiting if not migration_id.endswith(handover.STEP)])
        self.assertEqual(ANYTIME, catalog["v1_0_12"].unattended)
        self.assertTrue(all(item.unattended == NOBODY_LOGGED_IN for item in catalog.values()
                            if item.legacy and item.migration_id != "v1_0_12"))
        for migration_id in self.CONVERTED:
            self.assertEqual(ANYTIME, catalog[migration_id].unattended, migration_id)

    def test_the_converted_migrations_leave_open_desktops_for_the_next_login(self) -> None:
        # Each one that changes a user's own settings queues a login step for a logged-in user (its LOGIN_ACTIONS);
        # the others change only system files, services, or nothing a running session shows.
        system_only = {"20260804223346_change_default_wallpaper", "20260808090000_restore_power_profiles_daemon",
                       "20261010120100_lighten_desktop_session"}
        for migration_id in self.CONVERTED:
            with self.subTest(migration=migration_id):
                source = (MIGRATIONS / migration_id / "migration.py").read_text(encoding="utf-8")
                self.assertIn("1.5.4.2", source)
                if migration_id in system_only:
                    continue
                self.assertIn("deferred.wait_for_login(", source)
                self.assertIn("LOGIN_ACTIONS = {LOGIN_STEP:", source)

    def test_a_manifest_without_it_waits_and_a_wrong_value_is_refused(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-r", str(tmp)], check=False))
        folder = tmp / "20991231000000_test"
        folder.mkdir()
        (folder / "migration.py").write_text('DESCRIPTION = "test"\n\ndef run(context):\n    pass\n', encoding="utf-8")
        manifest = {"schema": 2, "codename": "noble", "title": "t", "summary": "s"}
        (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        self.assertEqual(NOBODY_LOGGED_IN, _descriptor(folder).unattended)
        (folder / "manifest.json").write_text(json.dumps(dict(manifest, unattended=ANYTIME)), encoding="utf-8")
        self.assertEqual(ANYTIME, _descriptor(folder).unattended)
        (folder / "manifest.json").write_text(json.dumps(dict(manifest, unattended="sometimes")), encoding="utf-8")
        with self.assertRaises(MigrationRegistryError):
            _descriptor(folder)


def load_migration(name: str):
    return importlib.import_module(f"caramos_ota_update.migrations.{name}.migration")


class DeferredSessionStepTests(unittest.TestCase):
    """What "anytime" migrations leave for the next login in an automatic update."""

    def context(self, unattended: bool):
        return SimpleNamespace(dry_run=False, unattended=unattended, log=mock.Mock())

    def test_the_start_menu_is_not_reloaded_under_someone_at_work(self) -> None:
        composing = load_migration("20261105120100_search_menu_while_composing")
        with mock.patch.object(composing.start_fcitx, "_desktop_users") as users, \
                mock.patch.object(composing.subprocess, "run") as run:
            composing._reload_in_sessions(self.context(True))
        users.assert_not_called()
        run.assert_not_called()
        # The two later Start Menu migrations reload through the same function.
        for name in ("20261105120200_start_menu_file_search_without_freeze", "20261111090000_start_menu_ctrl_scroll_icon_size"):
            source = (MIGRATIONS / name / "migration.py").read_text(encoding="utf-8")
            self.assertIn("composing._reload_in_sessions(context)", source)
            self.assertNotIn("ReloadXlet", source)

    def test_the_start_menu_is_reloaded_after_an_update_from_the_update_center(self) -> None:
        composing = load_migration("20261105120100_search_menu_while_composing")
        user = SimpleNamespace(pw_name="caram", pw_uid=1000)
        with mock.patch.object(composing.start_fcitx, "_desktop_users", return_value=[user]), \
                mock.patch.object(composing.start_fcitx, "session_environment", return_value={"DISPLAY": ":0"}), \
                mock.patch.object(composing.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run, \
                mock.patch.object(composing.time, "sleep"):
            composing._reload_in_sessions(self.context(False))
        self.assertIn("org.Cinnamon.ReloadXlet", run.call_args.args[0])

    def test_fcitx_is_not_started_in_open_sessions(self) -> None:
        start_fcitx = load_migration("20261022120000_start_fcitx_at_login")
        for unattended, calls in ((True, 0), (False, 1)):
            with self.subTest(unattended=unattended), \
                    mock.patch.object(start_fcitx, "_write_helper"), \
                    mock.patch.object(start_fcitx, "SYSTEMD_RUNTIME", ROOT), \
                    mock.patch.object(start_fcitx, "_start_in_sessions") as start:
                start_fcitx.run(self.context(unattended))
            self.assertEqual(calls, start.call_count)


class AutomaticUpdatesMigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.migration = load_migration("20261123100000_automatic_updates")
        self.context = SimpleNamespace(dry_run=False, log=mock.Mock())

    def test_the_notification_unit_starts_in_the_open_sessions(self) -> None:
        files = self.migration.files_new_menu
        calls = []
        with mock.patch.object(self.migration, "UNIT_FILE", ROOT / "usr/lib/systemd/user" / self.migration.UNIT), \
                mock.patch.object(files, "_desktop_users", return_value=[("caram", 1000), ("minh", 1001)]), \
                mock.patch.object(files, "_user_manager_running", side_effect=lambda uid: uid == 1000), \
                mock.patch.object(files, "_systemctl",
                                  side_effect=lambda *args: calls.append(args) or SimpleNamespace(returncode=0, stderr="")):
            self.migration.run(self.context)
        self.assertEqual([("caram", 1000, "daemon-reload"),
                          ("caram", 1000, "start", "caramos-ota-auto-update-notify.path")], calls)

    def test_dry_run_and_a_missing_unit_change_nothing(self) -> None:
        files = self.migration.files_new_menu
        with mock.patch.object(files, "_systemctl") as systemctl:
            self.migration.run(SimpleNamespace(dry_run=True, log=mock.Mock()))
            with mock.patch.object(self.migration, "UNIT_FILE", Path("/nonexistent/unit.path")):
                self.migration.run(self.context)
        systemctl.assert_not_called()

    def test_its_notes_say_how_to_turn_it_off(self) -> None:
        raw = json.loads((MIGRATIONS / "20261123100000_automatic_updates/manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(ANYTIME, raw["unattended"])
        self.assertIn("Tự động cập nhật", raw["summary"])
        self.assertIn("Automatic updates", raw["summary_en"])
        self.assertNotIn("desktops", raw)


def unit(path: Path) -> dict[str, list[str]]:
    values: dict[str, list[str]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            values.setdefault(key.strip(), []).append(value.strip())
    return values


class PackagingTests(unittest.TestCase):
    def test_the_daily_check_starts_the_automatic_update(self) -> None:
        check = unit(ROOT / "lib/systemd/system/caramos-ota-check.service")
        self.assertEqual(["caramos-ota-auto-update.service"], check["OnSuccess"])
        self.assertEqual(["/usr/bin/caramos-ota --check"], check["ExecStart"])
        # A shutdown during its install: SIGTERM to caramos-ota alone, which lets dpkg finish (stopping.py).
        self.assertEqual(["mixed"], check["KillMode"])
        self.assertEqual(["15min"], check["TimeoutStopSec"])
        # A check that never ends would keep every later one from starting; when it is stopped, dpkg still finishes.
        self.assertEqual(["12h"], check["TimeoutStartSec"])
        # The upgrade that check runs must not restart the check or its timer: that restart waited for the check's
        # own stop, and the stop for it (debian/rules).
        rules = (ROOT / "debian/rules").read_text(encoding="utf-8")
        self.assertIn("dh_installsystemd --no-start --no-stop-on-upgrade caramos-ota-check.service "
                      "caramos-ota-check.timer\n", rules)
        postinst = (ROOT / "debian/postinst").read_text(encoding="utf-8")
        self.assertIn("systemctl --no-block start caramos-ota-check.timer", postinst)
        self.assertNotRegex(postinst, r"systemctl (re)?start caramos-ota-check")

    def test_no_unit_that_installs_packages_has_a_sandbox(self) -> None:
        """The daily check installs CaramOS's packages too (own_apps). A 32-bit program in a script or a trigger of any
        package of the same dpkg run (Steam, Wine) died under SystemCallArchitectures=native, at each check again; a
        script writes where it has to, the home folders and the real /tmp too."""

        units = [path for folder in ("lib", "usr/lib") for path in (ROOT / folder / "systemd/system").glob("*.service")
                 if any("caramos-ota" in command for command in unit(path).get("ExecStart", []))]
        self.assertLessEqual({f"caramos-ota-{name}.service" for name in ("check", "auto-update", "boot-update", "system-update")},
                             {path.name for path in units})
        for path in units:
            with self.subTest(path.name):
                self.assertEqual([], [key for key in unit(path) if re.match(
                    r"(Private|Protect|Restrict|SystemCall|Lock|ReadOnly|Inaccessible|Capability|NoNew|MemoryDeny)", key)])

    def test_a_removal_stops_every_timer_that_the_postinst_starts(self) -> None:
        # A timer that is still on when its file goes stays behind as a failed unit until the next start.
        # --no-block: a timer's stop waits for its service's stop, and a removal run by that very service, or one during
        # a shutdown that is stopping it, would wait up to TimeoutStopSec (15 minutes) and then be killed with dpkg.
        started = re.findall(r"systemctl --no-block start (\S+)", (ROOT / "debian/postinst").read_text(encoding="utf-8"))
        self.assertEqual(["caramos-ota-check.timer", "caramos-ota-system-update.timer"], started)
        self.assertIn(f"for timer in {' '.join(started)}; do\n                systemctl --no-block stop \"$timer\" || true\n"
                      "                systemctl disable \"$timer\" || true\n",
                      (ROOT / "debian/prerm").read_text(encoding="utf-8"))

    def test_neither_timer_runs_on_the_live_usb(self) -> None:
        # The live session of the ISO forgets everything at shutdown: a check that installs a new caramos-ota there, or
        # an update of 500 packages into the memory of the USB session, only slows the trial down.
        for name in ("caramos-ota-check.timer", "caramos-ota-system-update.timer"):
            with self.subTest(name):
                timer = unit(ROOT / "lib/systemd/system" / name)
                self.assertEqual(["!boot=casper"], timer.get("ConditionKernelCommandLine"))

    def test_the_check_runs_every_day_and_soon_after_each_start(self) -> None:
        # CaramOS 1.5.2.3: a computer that is never on at midnight, or one just installed from an older ISO, checks
        # 10 to 20 minutes after it starts instead of waiting for a midnight or for the next start.
        timer = unit(ROOT / "lib/systemd/system/caramos-ota-check.timer")
        self.assertEqual(["daily"], timer["OnCalendar"])
        self.assertEqual(["10min"], timer["OnBootSec"])
        self.assertEqual(["10min"], timer["RandomizedDelaySec"])
        # The check after a start stands for a missed midnight: a catch-up as well would check twice.
        self.assertNotIn("Persistent", timer)
        self.assertEqual(["timers.target"], timer["WantedBy"])

    def test_the_automatic_update_unit(self) -> None:
        service = unit(ROOT / "lib/systemd/system/caramos-ota-auto-update.service")
        self.assertEqual(["/usr/bin/caramos-ota --auto-upgrade"], service["ExecStart"])
        self.assertEqual(["exec"], service["Type"])   # systemd refuses RestartForceExitStatus for oneshot
        self.assertEqual([str(auto_update.EXIT_RETRY)], service["RestartForceExitStatus"])
        self.assertEqual(["mixed"], service["KillMode"])
        self.assertNotIn("WantedBy", service)
        rules = (ROOT / "debian/rules").read_text(encoding="utf-8")
        self.assertNotIn("caramos-ota-auto-update", rules)   # package upgrades neither enable nor start it

    def test_each_users_notification_units(self) -> None:
        path = unit(ROOT / "usr/lib/systemd/user/caramos-ota-auto-update-notify.path")
        self.assertEqual([str(auto_update.RESULT_FILE)], path["PathChanged"])
        self.assertEqual(["default.target"], path["WantedBy"])
        service = unit(ROOT / "usr/lib/systemd/user/caramos-ota-auto-update-notify.service")
        self.assertEqual(["/usr/bin/caramos-ota-notifier --auto-update-result"], service["ExecStart"])
        self.assertEqual(["|DISPLAY", "|WAYLAND_DISPLAY"], service["ConditionEnvironment"])

    def test_debian_install_ships_them(self) -> None:
        install = (ROOT / "debian/install").read_text(encoding="utf-8")
        for line in ("lib/systemd/system/caramos-ota-auto-update.service lib/systemd/system/",
                     "usr/lib/systemd/user/caramos-ota-auto-update-notify.path usr/lib/systemd/user/",
                     "usr/lib/systemd/user/caramos-ota-auto-update-notify.service usr/lib/systemd/user/",
                     "usr/share/caramos-ota/auto-update usr/share/caramos-ota/"):
            self.assertIn(line + "\n", install)

    def test_only_an_administrator_changes_the_setting(self) -> None:
        tree = ElementTree.parse(ROOT / "usr/share/polkit-1/actions/net.vietnamlinuxfamily.caramos-ota.policy")
        action = next(item for item in tree.getroot() if item.get("id") == "net.vietnamlinuxfamily.caramos-ota.auto-update")
        annotations = {item.get("key"): item.text for item in action.findall("annotate")}
        self.assertEqual(auto_update.HELPER, annotations["org.freedesktop.policykit.exec.path"])
        defaults = {item.tag: item.text for item in action.find("defaults")}
        self.assertEqual({"allow_any": "no", "allow_inactive": "no", "allow_active": "auth_admin_keep"}, defaults)
        helper = ROOT / auto_update.HELPER.lstrip("/")
        self.assertTrue(os.access(helper, os.X_OK))
        source = helper.read_text(encoding="utf-8")
        self.assertTrue(source.startswith("#!/usr/bin/python3 -I\n"))
        self.assertIn("from caramos_ota.auto_update import helper_main", source)

    def test_the_helper_runs(self) -> None:
        helper = ROOT / auto_update.HELPER.lstrip("/")
        env = dict(os.environ, PYTHONPATH=str(DIST))
        result = subprocess.run([sys.executable, str(helper), "maybe"], env=env, capture_output=True, text=True,
                                timeout=60)
        self.assertEqual(2, result.returncode, result.stderr)
        self.assertIn("on|off", result.stdout)


if __name__ == "__main__":
    unittest.main()
