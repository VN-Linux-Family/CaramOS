"""The update at the next start (caramos_ota.auto_update.boot_run): an update that waited because someone was logged
in installs before the login screen. Computers on CaramOS 1.3.3 or older never updated by themselves before it."""

from __future__ import annotations

import json
import os
import resource
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from caramos_ota import auto_update, cli, handover, handover_download, manifest, own_apps, unfinished
from caramos_ota import state as ota_state
from caramos_ota.constants import EXIT_APT, EXIT_LATER, EXIT_PENDING, EXIT_REPO
from caramos_ota.diskspace import MIB, Shortage
from caramos_ota.models import ReleaseInfo
from caramos_ota_update import boot_guard
from caramos_ota_update import cli as update_cli
from caramos_ota_update import runner as runner_module
from caramos_ota_update.registry import ANYTIME, NOBODY_LOGGED_IN, MigrationDescriptor, MigrationPlan
from caramos_ota_update.runner import DEADLINE_ENV, MigrationRunner, MigrationsLeftForLater
from computer_1x import on_noble as setUpModule  # noqa: F401
from test_unfinished import TYPING, cut_in_the_unpack, login_finds

ROOT = Path(__file__).parents[1]

# A 1.3.3 computer: the update to the newest CaramOS includes migrations that wait for nobody to be logged in.
UPDATE = {"release": "1.5.2.1", "current_version": "1.3.3",
          "migration_ids": ["20261105120000_keep_lotus_settings", "20261126200100_xfce_notifications_bottom_right"],
          "packages": [{"name": "Bộ gõ giữ cài đặt của bạn"}]}


# The real ones, before any test patches them.
REAL_UNFINISHED, REAL_BEGUN = auto_update.handover_unfinished, auto_update.handover_begun
REAL_KEEP = auto_update.keep_handover_packages
REAL_LOAD, REAL_SAVE = ota_state.load_state, ota_state.save_state


def plan(*ids: str) -> SimpleNamespace:
    """A plan of these migrations: one whose id ends in _xfce_only is for the Xfce edition alone."""

    return SimpleNamespace(migrations=[SimpleNamespace(migration_id=item, unattended=NOBODY_LOGGED_IN,
                                                       desktops=("xfce",) if item.endswith("_xfce_only") else ())
                                       for item in ids], target_version="1.5.2.1")


def unit(path: Path) -> dict[str, list[str]]:
    values: dict[str, list[str]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            values.setdefault(key.strip(), []).append(value.strip())
    return values


class StateCase(unittest.TestCase):
    """state.json, the result and the flag files in a temporary folder; the update itself patched."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-r", str(self.tmp)], check=False))
        self.state = {"schema": 2, "available_update": dict(UPDATE), "transactions": []}
        self.messages: list[str] = []
        patches = [
            mock.patch.object(auto_update, "is_enabled", return_value=True),
            mock.patch("caramos_ota.state.load_state", side_effect=lambda: json.loads(json.dumps(self.state))),
            mock.patch("caramos_ota.state.save_state", side_effect=self.save),
            mock.patch("caramos_ota.release.detect_caramos",
                       return_value=SimpleNamespace(version="1.3.3", codename="noble", channel="stable")),
            mock.patch("caramos_ota.manifest.resolve_update_plan", return_value=plan(*UPDATE["migration_ids"])),
            mock.patch.object(auto_update, "skip_reason", return_value=None),
            mock.patch.object(auto_update, "wait_for_network", return_value=True),
            mock.patch.object(auto_update, "boot_message", side_effect=self.messages.append),
            mock.patch.object(auto_update, "system_language", return_value="vi"),
            mock.patch.object(auto_update, "RESULT_FILE", self.tmp / "auto-update.json"),
            mock.patch.object(auto_update, "REBOOT_REQUIRED", self.tmp / "reboot-required"),
            mock.patch.object(auto_update, "BOOT_FLAG", self.tmp / "boot-update-pending"),
            mock.patch.object(auto_update, "BOOT_GAVE_UP", self.tmp / "boot-update-gave-up"),
            mock.patch.object(auto_update, "BOOT_REPAIR", self.tmp / "boot-repair-begun"),
            mock.patch.object(auto_update, "log_info"),
            mock.patch.object(auto_update, "log_warn"),
            mock.patch.object(auto_update, "log_error"),
            mock.patch("builtins.print"),
            # Task 4's part of a start: nothing set aside, no handover begun (TypingFirstTests changes that).
            mock.patch.object(auto_update, "live_session", return_value=False),
            mock.patch.object(auto_update, "overlay_root", return_value=False),
            mock.patch.object(unfinished, "ROOT", self.tmp / "root"),
            mock.patch.object(auto_update, "handover_unfinished", return_value=False),
            mock.patch.object(auto_update, "handover_begun", return_value=False),
            mock.patch.object(auto_update, "finish_ended_handover", return_value=False),
            mock.patch.object(cli, "repair_unfinished", side_effect=AssertionError("nothing to repair")),
            # It asks dpkg and runs apt-mark (HandoverMarkTests).
            mock.patch.object(auto_update, "keep_handover_packages"),
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def save(self, state) -> None:
        self.state = json.loads(json.dumps(state))

    def last_try(self) -> dict:
        return self.state[auto_update.STATUS_KEY]

    def flag(self) -> dict | None:
        return auto_update.read_boot_flag()

    def leave_flag(self, tries: int = 0, update: dict | None = None) -> None:
        auto_update.write_boot_flag(update or UPDATE, tries)

    def result(self) -> dict:
        return json.loads((self.tmp / "auto-update.json").read_text(encoding="utf-8"))


class FullDriveTests(StateCase):
    """Not one byte more fits on the drive: files can be made and stay empty, as on ext4. The start goes on without its
    notes and says so, where it ended with a traceback of write_result() (qa-runs/phase-4b-rest.md, F6)."""

    def setUp(self) -> None:
        super().setUp()
        for patcher in (mock.patch("caramos_ota.state.STATE_DIR", self.tmp),
                        mock.patch("caramos_ota.state.STATE_FILE", self.tmp / "state.json"),
                        mock.patch("caramos_ota.state.load_state", REAL_LOAD),
                        mock.patch("caramos_ota.state.save_state", REAL_SAVE)):
            patcher.start()
            self.addCleanup(patcher.stop)
        REAL_SAVE(self.state)
        self.leave_flag(tries=1)
        self.limits = resource.getrlimit(resource.RLIMIT_FSIZE)
        self.addCleanup(self.make_room)

    def fill(self) -> None:
        resource.setrlimit(resource.RLIMIT_FSIZE, (0, self.limits[1]))

    def make_room(self) -> None:
        resource.setrlimit(resource.RLIMIT_FSIZE, self.limits)

    def files(self) -> dict[str, bytes]:
        return {path.name: path.read_bytes() for path in self.tmp.iterdir()}

    def said(self, level: str) -> str:
        return "\n".join(str(call.args[0]) for call in getattr(auto_update, level).call_args_list)

    def test_full_before_the_start(self) -> None:
        before = self.files()
        self.fill()
        with mock.patch.object(auto_update, "run_upgrade") as upgrade:
            self.assertEqual(0, auto_update.boot_run())
        upgrade.assert_not_called()   # a start that cannot be counted could hang at every start
        self.assertEqual(before, self.files())
        self.assertIn("waits: ", self.said("log_warn"))
        self.make_room()
        with mock.patch.object(auto_update, "run_upgrade", return_value=(0, "")) as upgrade:
            self.assertEqual(0, auto_update.boot_run())
        upgrade.assert_called_once()
        self.assertEqual(auto_update.DONE, self.result()["outcome"])

    def test_full_during_the_update(self) -> None:
        for code in (1, 0):
            with self.subTest(code=code):
                self.make_room()
                self.leave_flag(tries=1)

                def upgrade(*_arguments, code=code, **_options):
                    self.fill()
                    return code, "No space left on device"

                with mock.patch.object(auto_update, "run_upgrade", side_effect=upgrade):
                    self.assertEqual(code, auto_update.boot_run())
                self.assertEqual({"state.json"}, set(self.files()))   # no result, no flag, no piece of a file
                self.assertEqual(auto_update.RUNNING, REAL_LOAD()[auto_update.STATUS_KEY]["outcome"])
                self.assertIn("auto-update.json cannot be written", self.said("log_warn"))
                self.assertIn("not in state.json", self.said("log_warn"))
        self.assertIn("Update at start-up to 1.5.2.1 failed (exit code 1)", self.said("log_error"))


class LeaveForStartTests(StateCase):
    """caramos-ota --auto-upgrade while someone works."""

    def test_an_update_that_waits_for_open_desktops_is_left_for_the_next_start(self) -> None:
        auto_update.skip_reason.return_value = (auto_update.IN_USE, "keep_lotus would change open desktops")
        with mock.patch.object(auto_update, "run_upgrade") as upgrade:
            self.assertEqual(0, auto_update.run())
        upgrade.assert_not_called()
        self.assertEqual({"update": auto_update.update_key(UPDATE), "tries": 0}, {
            key: self.flag()[key] for key in ("update", "tries")})
        self.assertEqual((auto_update.SKIPPED, auto_update.IN_USE), (self.last_try()["outcome"],
                                                                      self.last_try()["reason"]))
        self.assertEqual(0o644, (self.tmp / "boot-update-pending").stat().st_mode & 0o777)

    def test_the_same_update_keeps_its_tries_and_a_new_one_starts_again(self) -> None:
        auto_update.skip_reason.return_value = (auto_update.IN_USE, "x")
        self.leave_flag(tries=2)
        auto_update.run()
        self.assertEqual(2, self.flag()["tries"])
        self.state["available_update"] = dict(UPDATE, release="1.5.2.2")
        auto_update.run()
        self.assertEqual((0, "1.5.2.2"), (self.flag()["tries"], self.flag()["release"]))

    def test_an_update_starts_gave_up_is_left_to_the_update_center(self) -> None:
        auto_update.skip_reason.return_value = (auto_update.IN_USE, "x")
        auto_update.give_up_at_start(UPDATE)
        auto_update.run()
        self.assertIsNone(self.flag())
        self.assertEqual(auto_update.GAVE_UP, self.last_try()["reason"])

    def test_other_reasons_leave_nothing_for_the_start(self) -> None:
        auto_update.skip_reason.return_value = (auto_update.METERED, "metered")
        auto_update.run()
        self.assertIsNone(self.flag())

    def test_an_update_installed_meanwhile_takes_the_flag_away(self) -> None:
        self.leave_flag()
        with mock.patch.object(auto_update, "run_upgrade", return_value=(0, "Update complete.\n")):
            self.assertEqual(0, auto_update.run())
        self.assertIsNone(self.flag())


class HandoverFlagTests(StateCase):
    """What the handover's step leaves for the next start (plan 4b, Task 3)."""

    STEP = "20270101120000_hand_over_to_packages"

    def setUp(self) -> None:
        super().setUp()
        # Somebody works on the computer: what changes open desktops waits, at a start nothing does.
        auto_update.skip_reason.side_effect = lambda _update, _plan, _state, *, at_start=False, **_more: \
            None if at_start else (auto_update.IN_USE, "x")
        for patcher in (mock.patch.object(handover, "begun", return_value=False),
                        mock.patch.object(handover_download, "prepare",
                                          return_value=handover_download.Readiness(False, auto_update.ROLLOUT, "5%"))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def offer(self, *ids: str) -> None:
        migrations = plan(*ids).migrations
        manifest.resolve_update_plan.return_value = MigrationPlan("1.3.3", "1.7.0.1", migrations)
        self.state["available_update"] = dict(UPDATE, release="1.7.0.1", migration_ids=list(ids))

    def test_old_migrations_and_a_waiting_step(self) -> None:
        old = UPDATE["migration_ids"][0]
        self.offer(old, self.STEP)
        self.assertEqual(0, auto_update.run())
        self.assertEqual(0, self.flag()["tries"])      # left for the old migration
        self.assertEqual((auto_update.SKIPPED, auto_update.IN_USE), (self.last_try()["outcome"],
                                                                      self.last_try()["reason"]))

        def upgrade(*_arguments, **_more):
            self.offer(self.STEP)
            self.state["transactions"] = [{"id": "t", "status": "pending", "pending": [
                {"id": self.STEP, "reason": auto_update.ROLLOUT, "detail": "5%"}]}]
            return EXIT_PENDING, ""

        with mock.patch.object(auto_update, "run_upgrade", side_effect=upgrade) as started:
            self.assertEqual(0, auto_update.boot_run())
            self.assertIsNone(self.flag())
            # Only the step is left: no more starts, whatever the checks find.
            for _day in range(3):
                self.assertEqual(0, auto_update.run())
                self.assertIsNone(self.flag())
                self.messages.clear()
                self.assertEqual(0, auto_update.boot_run())
                self.assertEqual([], self.messages)
                self.assertEqual((auto_update.ROLLOUT, "5%"), (self.last_try()["reason"], self.last_try()["detail"]))
        started.assert_called_once()
        self.assertFalse((self.tmp / "boot-update-gave-up").exists())

    def test_a_prepared_step_is_left_for_the_start(self) -> None:
        self.offer(self.STEP)
        handover_download.prepare.return_value = handover_download.Readiness(True)
        self.assertEqual(0, auto_update.run())
        with mock.patch.object(auto_update, "run_upgrade", return_value=(0, "")) as started, \
                mock.patch.object(handover_download, "ready_files", return_value=object()):
            self.assertEqual(0, auto_update.boot_run())
        started.assert_called_once()
        self.assertIsNone(self.flag())

    def test_a_full_disk_at_a_start_says_how_much(self) -> None:
        self.offer(self.STEP)
        self.leave_flag(update=self.state["available_update"])
        auto_update.skip_reason.side_effect = None
        auto_update.skip_reason.return_value = (auto_update.DISK, "x")
        with mock.patch.object(auto_update, "low_disk", return_value=[Shortage("/", need=740 * MIB, free=0)]):
            self.assertEqual(0, auto_update.boot_run())
        self.assertEqual((auto_update.DISK, "/ 740"), (self.last_try()["reason"], self.last_try()["detail"]))


class BootRunTests(StateCase):
    """caramos-ota --boot-update at a start."""

    def test_without_the_flag_nothing_happens(self) -> None:
        with mock.patch.object(auto_update, "run_upgrade") as upgrade:
            self.assertEqual(0, auto_update.boot_run())
        upgrade.assert_not_called()
        self.assertEqual([], self.messages)

    def test_automatic_updates_off_or_no_update_any_more_take_the_flag_away(self) -> None:
        for change in ("off", "none"):
            with self.subTest(change=change):
                self.leave_flag()
                auto_update.is_enabled.return_value = change != "off"
                self.state["available_update"] = None if change == "none" else dict(UPDATE)
                with mock.patch.object(auto_update, "run_upgrade") as upgrade:
                    self.assertEqual(0, auto_update.boot_run())
                upgrade.assert_not_called()
                self.assertIsNone(self.flag())

    def test_the_update_installs_before_the_login_screen(self) -> None:
        self.leave_flag()
        calls = []

        def upgrade(language, environment_extra=None, progress=None, guard=None, offline=False):
            self.assertFalse(offline)
            calls.append((language, environment_extra, progress, guard))
            return 0, "Update complete.\n"

        before = time.time()
        with mock.patch.object(auto_update, "run_upgrade", side_effect=upgrade):
            self.assertEqual(0, auto_update.boot_run())
        language, extra, progress, guard = calls[0]
        self.assertEqual("vi", language)
        limit = float(extra[DEADLINE_ENV])
        self.assertAlmostEqual(before + auto_update.BOOT_MINUTES * 60, limit, delta=5)
        self.assertTrue(callable(progress))
        # A systemctl that waits for the start itself is let go (caramos_ota_update.boot_guard).
        self.assertTrue(callable(guard))
        # Open desktops cannot stop it: nobody can be logged in yet.
        self.assertTrue(auto_update.skip_reason.call_args.kwargs["at_start"])
        self.assertEqual(auto_update.DONE, self.result()["outcome"])
        self.assertEqual(("1.3.3", "1.5.2.1"), (self.result()["from_version"], self.result()["to_version"]))
        self.assertEqual(auto_update.DONE, self.last_try()["outcome"])
        self.assertIsNone(self.flag())
        self.assertEqual([auto_update.boot_screen("vi", "preparing"), auto_update.BOOT_TEXTS["vi"]["done"]],
                         self.messages)

    def test_each_start_that_begins_counts_before_the_update_runs(self) -> None:
        self.leave_flag(tries=1)
        seen = []
        with mock.patch.object(auto_update, "run_upgrade",
                               side_effect=lambda *a, **k: seen.append(self.flag()["tries"]) or (EXIT_LATER, "")):
            auto_update.boot_run()
        self.assertEqual([2], seen)

    def test_the_time_limit_leaves_the_rest_for_the_next_start(self) -> None:
        self.leave_flag()
        with mock.patch.object(auto_update, "run_upgrade", return_value=(EXIT_LATER, "Stopped at the time limit")):
            self.assertEqual(0, auto_update.boot_run())
        self.assertEqual(1, self.flag()["tries"])
        self.assertEqual((auto_update.SKIPPED, auto_update.TIME_LIMIT), (self.last_try()["outcome"],
                                                                          self.last_try()["reason"]))
        self.assertFalse((self.tmp / "auto-update.json").exists())

    def test_no_network_or_no_ppa_leaves_it_for_the_next_start(self) -> None:
        self.leave_flag()
        auto_update.wait_for_network.return_value = False
        with mock.patch.object(auto_update, "run_upgrade") as upgrade:
            self.assertEqual(0, auto_update.boot_run())
        upgrade.assert_not_called()
        self.assertEqual((1, auto_update.NO_NETWORK), (self.flag()["tries"], self.last_try()["reason"]))
        auto_update.wait_for_network.return_value = True
        for code in (EXIT_REPO, EXIT_APT):
            with self.subTest(code=code), mock.patch.object(auto_update, "run_upgrade", return_value=(code, "")):
                self.assertEqual(0, auto_update.boot_run())
                self.assertEqual(auto_update.NO_NETWORK, self.last_try()["reason"])
                self.assertIsNotNone(self.flag())

    def test_a_failure_waits_for_the_update_center(self) -> None:
        self.leave_flag()
        with mock.patch.object(auto_update, "run_upgrade", return_value=(1, "Error: Migration update failed.")):
            self.assertEqual(1, auto_update.boot_run())
        self.assertEqual(auto_update.FAILED, self.result()["outcome"])
        self.assertIsNone(self.flag())

    def test_a_pending_step_at_start_leaves_no_flag(self) -> None:
        # The flag counts starts. One left by a step that only waits would show the update screen at every start and
        # end in "gave up" after three (design 4.5); the next daily check leaves a new one when it is time.
        for reason in (auto_update.ROLLOUT, auto_update.APT_BUSY):
            self.state["transactions"] = [{"id": "t", "status": "pending", "pending": [
                {"id": "20270101100000_handover", "reason": reason, "detail": ""}]}]
            for start in range(1, 5):
                with self.subTest(reason=reason, start=start):
                    auto_update.skip_reason.return_value = (auto_update.IN_USE, "x")
                    self.assertEqual(0, auto_update.run())   # the daily check, while someone works
                    self.assertEqual(0, self.flag()["tries"])
                    auto_update.skip_reason.return_value = None
                    with mock.patch.object(auto_update, "run_upgrade", return_value=(EXIT_PENDING, "")) as upgrade:
                        self.assertEqual(0, auto_update.boot_run())
                        upgrade.assert_called_once()
                        self.assertIsNone(self.flag())
                        # The start after it: no flag, so no update and no screen.
                        self.messages.clear()
                        self.assertEqual(0, auto_update.boot_run())
                        upgrade.assert_called_once()
                    self.assertEqual([], self.messages)
                    self.assertFalse((self.tmp / "boot-update-gave-up").exists())
                    self.assertEqual((auto_update.SKIPPED, reason), (self.last_try()["outcome"],
                                                                     self.last_try()["reason"]))
                    self.assertFalse((self.tmp / "auto-update.json").exists())
        auto_update.log_error.assert_not_called()

    def test_three_starts_without_the_update_finished_give_it_up(self) -> None:
        self.leave_flag(tries=auto_update.BOOT_TRIES)
        with mock.patch.object(auto_update, "run_upgrade") as upgrade:
            self.assertEqual(0, auto_update.boot_run())
        upgrade.assert_not_called()
        self.assertIsNone(self.flag())
        self.assertEqual(auto_update.update_key(UPDATE),
                         json.loads((self.tmp / "boot-update-gave-up").read_text(encoding="utf-8"))["update"])
        self.assertEqual(auto_update.GAVE_UP, self.last_try()["reason"])
        self.assertFalse(auto_update.leave_for_start(UPDATE))

    def test_a_flag_for_an_older_update_starts_counting_again(self) -> None:
        self.leave_flag(tries=auto_update.BOOT_TRIES, update=dict(UPDATE, release="1.5.2"))
        with mock.patch.object(auto_update, "run_upgrade", return_value=(0, "")) as upgrade:
            auto_update.boot_run()
        upgrade.assert_called_once()

    def test_reasons_to_wait_at_a_start(self) -> None:
        for reason, keeps in ((auto_update.METERED, True), (auto_update.BATTERY, True), (auto_update.APT_BUSY, True),
                              (auto_update.FAILED_BEFORE, False), (auto_update.LIVE, False),
                              (auto_update.OVERLAY, False)):
            with self.subTest(reason=reason):
                self.leave_flag()
                auto_update.skip_reason.return_value = (reason, "detail")
                with mock.patch.object(auto_update, "run_upgrade") as upgrade:
                    self.assertEqual(0, auto_update.boot_run())
                upgrade.assert_not_called()
                self.assertEqual(keeps, self.flag() is not None)
                if keeps:
                    self.assertEqual(0, self.flag()["tries"])   # nothing began: not a try
                self.assertEqual(reason, self.last_try()["reason"])
                auto_update.clear_boot_flag()


# StateCase patches it.
REAL_SKIP_REASON = auto_update.skip_reason


class PowerCut(BaseException):
    """The computer goes off: nothing after this point of the start runs."""


def power(folder: Path, level: int | None) -> None:
    """A laptop on battery at `level` percent; None: on mains."""

    battery = folder / "BAT0"
    battery.mkdir(parents=True, exist_ok=True)
    values = {"type": "Battery", "scope": "System", "status": "Discharging" if level is not None else "Charging",
              "capacity": str(level if level is not None else 100)}
    for name, value in values.items():
        (battery / name).write_text(f"{value}\n", encoding="utf-8")


class TypingFirstTests(StateCase):
    """A cut inside the handover's install left the files of the input method at <file>.caramos-adopt only (H15).
    Whatever holds the update at this start, the login that follows finds them (TC-HO-32)."""

    # name -> what is different at this start. Each one holds the update or part of it.
    CASES = ("battery 30%", "battery 5%", "no room", "another migration, no network", "the last try failed",
             "three starts used up", "automatic updates off", "apt busy", "apt's files gone", "a repair that raises",
             "a repair that ends in an error", "no flag, only the handover")
    # The repair itself waits here: under REPAIR_BATTERY, and while another program installs.
    REPAIR_WAITS = ("battery 5%", "apt busy")

    def setUp(self) -> None:
        super().setUp()
        self.root = self.tmp / "root"
        self.events: list[str] = []
        self.supply = self.tmp / "power_supply"
        write_flag = auto_update.write_boot_flag
        for patcher in (
                mock.patch.object(auto_update, "handover_unfinished", return_value=True),
                mock.patch.object(auto_update, "handover_begun", return_value=True),
                mock.patch.object(auto_update, "POWER_SUPPLY", self.supply),
                mock.patch.object(auto_update, "apt_busy", return_value=False),
                mock.patch.object(auto_update, "wait_for_apt", side_effect=lambda: not auto_update.apt_busy()),
                mock.patch.object(cli, "repair_unfinished", side_effect=self.repair),
                mock.patch.object(auto_update, "write_boot_flag",
                                  side_effect=lambda *a, **k: self.events.append("count") or write_flag(*a, **k)),
                mock.patch.object(auto_update, "run_upgrade", side_effect=self.upgrade)):
            patcher.start()
            self.addCleanup(patcher.stop)
        auto_update.skip_reason.side_effect = self.skip
        auto_update.wait_for_network.side_effect = self.network
        self.repair_result: object = (False, {})
        self.skip_result = None
        self.has_network = True
        self.upgrade_result = (0, "Update complete.\n")

    def repair(self, *, downloaded_only: bool) -> tuple[bool, dict[str, str]]:
        self.events.append(f"repair downloaded_only={downloaded_only}")
        if isinstance(self.repair_result, BaseException):
            raise self.repair_result
        return self.repair_result

    def skip(self, *_args, **_kwargs):
        self.events.append("skip_reason")
        return self.skip_result

    def network(self, *_args, **_kwargs) -> bool:
        self.events.append("network")
        return self.has_network

    def upgrade(self, *_args, **_kwargs):
        self.events.append("upgrade")
        return self.upgrade_result

    def start(self, case: str) -> None:
        """The computer starts after the cut, with `case`."""

        subprocess.run(["rm", "-rf", "--", str(self.root), str(self.supply)], check=True)
        cut_in_the_unpack(self.root)
        power(self.supply, None)
        auto_update.clear_boot_flag()
        (self.tmp / "boot-update-gave-up").unlink(missing_ok=True)
        auto_update.is_enabled.return_value = True
        auto_update.apt_busy.return_value = False
        self.state["available_update"] = dict(UPDATE)
        self.state.pop(auto_update.STATUS_KEY, None)
        self.repair_result, self.skip_result, self.has_network = (False, {}), None, True
        self.upgrade_result = (0, "Update complete.\n")
        self.messages.clear()
        if case != "no flag, only the handover":
            self.leave_flag()
        if case == "battery 30%":
            power(self.supply, 30)
            self.skip_result = (auto_update.BATTERY, "on battery under 50%")
        elif case == "battery 5%":
            power(self.supply, 5)
            self.skip_result = (auto_update.BATTERY, "on battery under 50%")
        elif case == "no room":
            self.skip_result = (auto_update.DISK, "/: 12 MiB free, 256 MiB needed")
        elif case == "another migration, no network":
            self.has_network = False
        elif case == "the last try failed":
            self.skip_result = (auto_update.FAILED_BEFORE, "the last automatic try of this update failed")
        elif case == "three starts used up":
            self.leave_flag(tries=auto_update.BOOT_TRIES)
        elif case == "automatic updates off":
            auto_update.is_enabled.return_value = False
        elif case == "apt busy":
            auto_update.apt_busy.return_value = True
            self.skip_result = (auto_update.APT_BUSY, "APT or dpkg is busy")
        elif case == "apt's files gone":
            self.repair_result = (True, {})
            self.upgrade_result = (EXIT_APT, "E: Unable to fetch some archives")
        elif case == "a repair that raises":
            self.repair_result = RuntimeError("broken module")
        elif case == "a repair that ends in an error":
            self.repair_result = (False, {})
            self.upgrade_result = (1, "Error: Migration update failed.")
        self.events.clear()

    def test_typing_is_there_whatever_holds_the_step(self) -> None:
        for case in self.CASES:
            with self.subTest(case=case):
                self.start(case)
                auto_update.boot_run()
                self.assertEqual(TYPING, login_finds(self.root))

    def test_the_repair_runs_first(self) -> None:
        for case in self.CASES:
            with self.subTest(case=case):
                self.start(case)
                auto_update.boot_run()
                if case in self.REPAIR_WAITS:
                    self.assertNotIn("repair downloaded_only=True", self.events)
                    continue
                self.assertEqual("repair downloaded_only=True", self.events[0], self.events)
                self.assertEqual(auto_update.boot_screen("vi", "handover"), self.messages[0])

    def test_the_files_are_back_before_the_repair_begins(self) -> None:
        # A repair that never ends (the unit's time limit stops it) or loses power leaves the files in place.
        self.start("battery 30%")

        def hangs(**_options):
            self.assertEqual(TYPING, login_finds(self.root))
            raise KeyboardInterrupt

        cli.repair_unfinished.side_effect = hangs
        with self.assertRaises(KeyboardInterrupt):
            auto_update.first_repair()

    def guards(self) -> list[threading.Thread]:
        return [thread for thread in threading.enumerate() if thread.name == "caramos-ota-boot-guard"]

    def test_the_guard_watches_during_the_repair(self) -> None:
        # A package script's `systemctl start` of a unit after multi-user.target waits for this start itself: the
        # guard lets it go, else nobody can log in until the time limit.
        def repair(**_options):
            seen.append(len(self.guards()))
            if fails:
                raise RuntimeError("dpkg")
            return False, {}

        for fails in (False, True):
            with self.subTest(fails=fails):
                self.start("battery 30%")
                seen: list[int] = []
                cli.repair_unfinished.side_effect = repair
                auto_update.first_repair()
                self.assertEqual([1], seen)
                self.assertEqual([], self.guards())

    def test_a_guard_that_fails_does_not_stop_the_repair(self) -> None:
        stop = boot_guard.BootGuard.stop

        def fails(name: str):
            def call(guard, *_args, **_options) -> None:
                if name == "stop":
                    stop(guard)   # no thread stays for the other tests
                raise RuntimeError(name)
            return call

        for name in ("__init__", "watch", "stop"):
            with self.subTest(name=name), mock.patch.object(boot_guard.BootGuard, name, fails(name)):
                self.start("battery 30%")
                auto_update.first_repair()
                self.assertIn("repair downloaded_only=True", self.events)
                self.assertEqual(TYPING, login_finds(self.root))
        with self.subTest("module"), mock.patch.dict(sys.modules, {"caramos_ota_update.boot_guard": None}):
            self.start("battery 30%")
            auto_update.first_repair()
            self.assertIn("repair downloaded_only=True", self.events)

    def test_live_and_overlay_write_nothing(self) -> None:
        for name in ("live_session", "overlay_root"):
            with self.subTest(name=name), mock.patch.object(auto_update, name, return_value=True):
                self.start("battery 30%")
                auto_update.first_repair()
                self.assertEqual({}, login_finds(self.root))
                self.assertEqual([], self.events)
                self.assertEqual([], self.messages)

    def test_nothing_unfinished_is_silent(self) -> None:
        self.start("battery 30%")
        auto_update.handover_unfinished.return_value = False
        auto_update.handover_begun.return_value = False     # with a begun handover the marks come (HandoverMarkTests)
        with mock.patch("subprocess.run", side_effect=AssertionError("a command ran")), \
                mock.patch("subprocess.Popen", side_effect=AssertionError("a command ran")):
            auto_update.first_repair()
        self.assertEqual([], self.events)
        self.assertEqual([], self.messages)
        auto_update.keep_handover_packages.assert_not_called()
        # The files come back all the same: a hand-made `apt install` may have been cut.
        self.assertEqual(TYPING, login_finds(self.root))

    def test_it_never_raises(self) -> None:
        self.start("battery 30%")
        for name in ("handover_unfinished", "live_session", "battery_low", "boot_message", "wait_for_apt"):
            with self.subTest(name=name), mock.patch.object(auto_update, name, side_effect=RuntimeError(name)):
                auto_update.first_repair()
        with mock.patch.object(unfinished, "put_back", side_effect=RuntimeError("put_back")):
            auto_update.first_repair()

    def test_the_files_come_back_again_after_the_repair(self) -> None:
        # The repair may end in a postrm that puts a file back, or remove nothing: what is still missing after it
        # gets its copy too.
        self.start("battery 30%")

        def removes_a_copy(**_options):
            (self.root / "etc/dconf/profile/user").unlink()
            return False, {}

        cli.repair_unfinished.side_effect = removes_a_copy
        auto_update.first_repair()
        self.assertEqual(TYPING, login_finds(self.root))


class Dpkg:
    """dpkg-query and apt-mark as the real ones answer, over a few packages: name -> [status, version, auto]. journal:
    the packages whose changes a killed dpkg left in its journal. dpkg-query reads that, apt-mark does not (2.8.3): it
    marks nothing, ends with 0, and neither showauto nor showmanual names such a package."""

    def __init__(self) -> None:
        self.packages: dict[str, list] = {}
        self.journal: set[str] = set()
        self.commands: list[list[str]] = []
        self.mark_fails: tuple[int, str] | None = None

    def run(self, args: list[str], *, capture: bool = False, allow_fail: bool = False, env=None, cwd=None):
        self.commands.append(list(args))
        if args[0] == "dpkg-query" and args[1] == "-W":
            known = [name for name in args[3:] if name in self.packages]
            out = "".join(f"{name}|{self.packages[name][0]}|{self.packages[name][1]}\n" for name in known)
            return subprocess.CompletedProcess(args, 0 if len(known) == len(args) - 3 else 1, out, "")
        seen = [name for name in args[2:] if name in self.packages and name not in self.journal]
        if args[0] == "apt-mark" and args[1] in ("showauto", "showmanual"):
            out = "".join(f"{name}\n" for name in seen if self.packages[name][2] == (args[1] == "showauto"))
            return subprocess.CompletedProcess(args, 0, out, "")
        if args[0] == "apt-mark" and args[1] in ("auto", "manual"):
            if self.mark_fails:
                return subprocess.CompletedProcess(args, self.mark_fails[0], "", self.mark_fails[1])
            missing = [name for name in args[2:] if name not in self.packages]
            if missing:
                return subprocess.CompletedProcess(args, 100, "", f"E: Unable to locate package {missing[0]}\n")
            for name in seen:
                self.packages[name][2] = args[1] == "auto"
            out = "".join(f"{name} can not be marked as it is not installed.\n" for name in args[2:]
                          if name not in seen)
            return subprocess.CompletedProcess(args, 0, out, "")
        raise AssertionError(f"not modelled: {args}")

    def auto(self) -> set[str]:
        return {name for name, (_status, _version, auto) in self.packages.items() if auto}

    def marked_manual(self) -> list[list[str]]:
        return [command[2:] for command in self.commands if command[:2] == ["apt-mark", "manual"]]


class MarkCase(StateCase):
    """caramos-ota's real functions for the marks over a model of dpkg and apt-mark."""

    VERSION = "1.7.0-0caramos1"
    # The cut of vm-cin1 (G, cut 2): settings-cinnamon half-installed, branding and common unpacked.
    CUT = {"caramos-artwork": "iU ", "caramos-settings-common": "iU ", "caramos-branding": "iU ",
           "caramos-settings-cinnamon": "iH "}
    SET = ["caramos-branding", "caramos-ota", "caramos-settings-cinnamon", "caramos-settings-common"]

    def setUp(self) -> None:
        super().setUp()
        self.dpkg = Dpkg()
        self.repairs = 0
        self.repair_ends = True
        for patcher in (
                mock.patch.object(auto_update, "handover_unfinished", REAL_UNFINISHED),
                mock.patch.object(auto_update, "handover_begun", REAL_BEGUN),
                mock.patch.object(auto_update, "keep_handover_packages", REAL_KEEP),
                mock.patch.object(handover, "BEGUN", self.tmp / "handover-begun"),
                mock.patch.object(handover.seed, "runs_on_packages", return_value=False),
                mock.patch.object(handover, "edition", return_value="cinnamon"),
                mock.patch.object(handover, "edition_here", return_value="cinnamon"),
                mock.patch.object(handover, "run_command", self.dpkg.run),
                mock.patch.object(own_apps, "run_command", self.dpkg.run),
                mock.patch.object(own_apps, "log_warn"),
                mock.patch.object(own_apps, "log_info"),
                mock.patch.object(auto_update, "log_info"),
                mock.patch.object(auto_update, "log_warn"),
                mock.patch.object(auto_update, "battery_low", return_value=False),
                mock.patch.object(auto_update, "wait_for_apt", return_value=True),
                mock.patch.object(auto_update, "_guarded_repair", side_effect=self.repair)):
            patcher.start()
            self.addCleanup(patcher.stop)
        (self.tmp / "root").mkdir()

    def repair(self) -> bool:
        """What unfinished.repair() does with each package: dpkg finishes it, and the automatic marks it had come back
        (own_apps.mark_auto), the last thing of the repair."""

        self.repairs += 1
        self.dpkg.journal.clear()
        was_auto = sorted(own_apps.auto_installed(list(self.CUT)))
        for name in self.CUT:
            self.dpkg.packages[name][0] = "ii "
        own_apps.mark_auto(was_auto)
        return self.repair_ends


class HandoverMarkTests(MarkCase):
    """apt unpacks caramos-desktop-<edition> last. A cut before it leaves the other packages of the handover marked as
    automatically installed with nothing that needs them, the repair puts those marks back, and any autoremove takes
    CaramOS away (vm-cin1, finding 1): first_repair() marks them as manually installed, with the real functions of
    caramos-ota over a model of dpkg and apt-mark. The step's own install names every package, so apt gives none of
    them an automatic mark: this is the guard for a handover that began in another way."""

    def cut(self, without_meta: bool = False) -> None:
        """caramos-ota 1.7.0 installed by hand earlier; the handover's install, which named the metapackage alone, cut
        before it. dpkg was killed: its journal is there."""

        self.dpkg.packages = {"caramos-ota": ["ii ", self.VERSION, False]}
        self.dpkg.packages.update({name: [status, self.VERSION, True] for name, status in self.CUT.items()})
        self.dpkg.journal = set(self.CUT)
        names = [name for name in self.SET if name != "caramos-ota"] if without_meta else ["caramos-desktop-cinnamon"]
        handover.begin("1.7.0", asked=[f"{name}={self.VERSION}" for name in names], reinstall=[],
                       without_meta=without_meta)

    def told(self, level: str) -> list[str]:
        """What the log says about the marks."""

        return [call.args[0] for call in getattr(auto_update, f"log_{level}").call_args_list
                if "marked as manually installed" in call.args[0]]

    def test_a_cut_before_the_metapackage_is_kept_after_the_repair(self) -> None:
        self.cut()
        self.assertTrue(auto_update.first_repair())
        self.assertEqual(1, self.repairs)
        self.assertEqual([self.SET], self.dpkg.marked_manual())   # the metapackage is not there: not named
        # caramos-artwork stays automatic: the others need it.
        self.assertEqual({"caramos-artwork"}, self.dpkg.auto())
        # The repair's own marks came first: the manual ones are the last word.
        marks = [command[1] for command in self.dpkg.commands
                 if command[0] == "apt-mark" and not command[1].startswith("show")]
        self.assertEqual(["auto", "manual"], marks)
        self.assertEqual([], self.told("warn"))

    def test_the_login_screens_files_come_back_before_the_marks(self) -> None:
        # The next cut may come between the two: without the files nobody types Vietnamese at the login.
        self.cut()
        order = []
        with mock.patch.object(auto_update, "_put_back", side_effect=lambda when: order.append(when)), \
                mock.patch.object(auto_update, "keep_handover_packages", side_effect=lambda: order.append("the marks")):
            auto_update.first_repair()
        self.assertEqual(["after the repair", "the marks"], order[-2:])

    def test_a_repair_left_out_by_its_note(self) -> None:
        # The repair of the start before had begun with dpkg, which merged its journal, and never ended.
        self.cut()
        self.dpkg.journal.clear()
        (self.tmp / "boot-repair-begun").write_text(json.dumps({"engine": auto_update.TOOL_VERSION}), encoding="utf-8")
        auto_update.first_repair()
        self.assertEqual(0, self.repairs)
        self.assertEqual([["caramos-artwork", *self.SET]], self.dpkg.marked_manual())
        self.assertEqual(set(), self.dpkg.auto())

    def test_what_apt_mark_cannot_mark_is_said(self) -> None:
        """On a low battery and while apt is busy nothing finishes what the killed dpkg left. apt-mark ends with 0 and
        has marked nothing: the log names those packages, and the next start or weekly cleanup marks them."""

        for case in ("battery", "apt busy"):
            for name in ("log_info", "log_warn"):
                getattr(auto_update, name).reset_mock()
            with self.subTest(case=case):
                self.cut()
                with mock.patch.object(auto_update, "battery_low", return_value=case == "battery"), \
                        mock.patch.object(auto_update, "wait_for_apt", return_value=case != "apt busy"):
                    auto_update.first_repair()
                self.assertEqual(set(self.CUT), self.dpkg.auto())
                said, warned = self.told("info"), self.told("warn")
                self.assertEqual(1, len(said))
                self.assertIn("caramos-ota marked as", said[0])
                self.assertNotIn("caramos-settings-common", said[0])
                self.assertEqual(1, len(warned))
                self.assertIn("caramos-branding, caramos-settings-cinnamon, caramos-settings-common could not be",
                              warned[0])
                self.assertNotIn("caramos-ota", warned[0])
                # dpkg finishes them in the daytime (the background update, a person); then the weekly cleanup.
                self.repair()
                auto_update.keep_handover_packages()
                self.assertEqual({"caramos-artwork"}, self.dpkg.auto())

    def test_the_pictures_alone(self) -> None:
        """caramos-artwork is unpacked first. While caramos-settings-common is not installed nothing needs it."""

        for common in (None, "iU ", "iHR"):
            with self.subTest(common=common):
                self.cut()
                self.dpkg.journal.clear()
                for name in self.CUT:
                    if name != "caramos-artwork":
                        del self.dpkg.packages[name]
                self.dpkg.packages["caramos-artwork"][0] = "ii "
                if common:
                    self.dpkg.packages["caramos-settings-common"] = [common, self.VERSION, True]
                auto_update.keep_handover_packages()
                self.assertEqual(set(), self.dpkg.auto())

    def test_not_while_a_repair_that_did_not_end_still_runs(self) -> None:
        # Its thread would put the automatic marks back after these. The next start leaves it out and marks them.
        self.cut()
        self.repair_ends = False
        with mock.patch.object(auto_update, "_note_repair",
                               side_effect=lambda: (self.tmp / "boot-repair-begun").write_text(
                                   json.dumps({"engine": auto_update.TOOL_VERSION}), encoding="utf-8")):
            self.assertFalse(auto_update.first_repair())
        self.assertEqual([], self.dpkg.marked_manual())
        for name in self.CUT:
            self.dpkg.packages[name][0] = "iU "      # the thread was stopped with the unit
        self.assertFalse(auto_update.first_repair())
        self.assertEqual(1, self.repairs)
        self.assertEqual([["caramos-artwork", *self.SET]], self.dpkg.marked_manual())   # common is not configured

    def test_marks_that_were_lost_come_back_at_the_next_start(self) -> None:
        # apt-mark takes no lock: an apt-get that ran meanwhile wrote its own marks when it ended. Nothing is
        # unfinished now (a set without the metapackage), the record is still there: the step waited.
        self.cut(without_meta=True)
        auto_update.first_repair()
        for name in ("caramos-branding", "caramos-settings-cinnamon", "caramos-settings-common"):
            self.dpkg.packages[name][2] = True
        self.dpkg.commands.clear()
        auto_update.first_repair()
        self.assertEqual(1, self.repairs)
        self.assertEqual([self.SET], self.dpkg.marked_manual())
        self.assertEqual({"caramos-artwork"}, self.dpkg.auto())

    def test_with_the_metapackage_it_is_named_too(self) -> None:
        self.cut()
        self.dpkg.packages["caramos-desktop-cinnamon"] = ["iU ", self.VERSION, False]
        auto_update.first_repair()
        self.assertEqual([sorted([*self.SET, "caramos-desktop-cinnamon"])], self.dpkg.marked_manual())

    def test_no_handover_no_marks(self) -> None:
        # A 1.x computer that only waits for an update: the packages are not there, nothing has begun.
        self.dpkg.packages = {"caramos-ota": ["ii ", "1.6.0-0caramos1", False]}
        auto_update.first_repair()
        self.assertEqual([], self.dpkg.marked_manual())
        # Handed over: the end of the handover set the marks it wants, and they stay as they are.
        self.cut()
        for name in self.CUT:
            self.dpkg.packages[name] = ["ii ", self.VERSION, name == "caramos-artwork"]
        self.dpkg.commands.clear()
        with mock.patch.object(handover.seed, "runs_on_packages", return_value=True):
            auto_update.first_repair()
        self.assertEqual([], self.dpkg.marked_manual())

    def test_a_failing_apt_mark_or_edition_never_stops_the_start(self) -> None:
        self.cut()
        self.dpkg.mark_fails = (100, "E: Write error - write (28: No space left on device)\n")
        self.assertTrue(auto_update.first_repair())
        self.assertTrue(any("No space left" in str(call) for call in own_apps.log_warn.call_args_list))
        self.dpkg.mark_fails = None
        with mock.patch.object(handover, "edition", side_effect=handover.HandoverError("LMDE")):
            auto_update.first_repair()
        # The packages of both editions that are there: those of Cinnamon.
        self.assertEqual(self.SET, self.dpkg.marked_manual()[-1])

    def test_marks_that_apt_mark_does_not_tell(self) -> None:
        self.cut()
        self.dpkg.journal.clear()
        real = self.dpkg.run

        def silent(args: list[str], **options):
            if args[:2] == ["apt-mark", "showmanual"]:
                return subprocess.CompletedProcess(args, 100, "", "E: something\n")
            return real(args, **options)

        with mock.patch.object(own_apps, "run_command", silent):
            auto_update.keep_handover_packages()
        self.assertEqual([], self.told("info"))
        self.assertEqual(1, len(self.told("warn")))


class DesktopMarkTests(MarkCase):
    """`apt install caramos-desktop-cinnamon` after a purge: apt marks what came with it as automatic (gate 14)."""

    ALL = sorted([*MarkCase.SET, "caramos-desktop-cinnamon"])

    def setUp(self) -> None:
        super().setUp()
        handover.seed.runs_on_packages.return_value = True
        self.dpkg.packages = {name: ["ii ", self.VERSION, name != "caramos-desktop-cinnamon"]
                              for name in (*self.ALL, "caramos-artwork")}

    def test_the_daily_check_marks_them_once(self) -> None:
        auto_update.keep_desktop_packages()
        self.assertEqual({"caramos-artwork"}, self.dpkg.auto())
        self.assertEqual([self.SET], self.dpkg.marked_manual())
        auto_update.keep_desktop_packages()
        self.assertEqual([self.SET], self.dpkg.marked_manual(), "nothing left to mark")

    def test_only_a_whole_desktop_is_marked(self) -> None:
        for name in self.ALL:       # one that somebody took out, or that dpkg has not finished
            for status in (None, "iU ", "rc "):
                with self.subTest(name=name, status=status):
                    before = dict(self.dpkg.packages)
                    if status:
                        self.dpkg.packages[name] = [status, self.VERSION, True]
                    else:
                        del self.dpkg.packages[name]
                    auto_update.keep_desktop_packages()
                    self.dpkg.packages = before
                    self.assertEqual([], self.dpkg.marked_manual())

    def test_a_module_that_ends_the_program_does_not_end_the_check(self) -> None:
        for name in ("handover_begun", "_load_handover"):
            with self.subTest(name=name), mock.patch.object(auto_update, name, side_effect=SystemExit(3)):
                auto_update.keep_desktop_packages()
                self.assertEqual([], self.dpkg.marked_manual())

    def test_the_mark_that_somebody_gave_the_metapackage_stays(self) -> None:
        self.dpkg.packages["caramos-desktop-cinnamon"][2] = True
        auto_update.keep_desktop_packages()
        self.assertEqual([], self.dpkg.marked_manual())

    def test_not_before_the_handover_has_ended(self) -> None:
        with mock.patch.object(auto_update, "handover_begun", return_value=True):
            auto_update.keep_desktop_packages()
        self.assertEqual([], self.dpkg.commands)

    def test_it_never_stops_the_check(self) -> None:
        self.dpkg.mark_fails = (100, "E: Write error\n")
        auto_update.keep_desktop_packages()
        with mock.patch.object(handover, "edition_here", side_effect=handover.HandoverError("LMDE")):
            auto_update.keep_desktop_packages()
        self.assertEqual(1, len(auto_update.log_warn.call_args_list))


class RepairNoteTests(StateCase):
    """A repair before the login that never ended is left out at the next start: one that hangs would cost its 55
    minutes at every start (plan 4b, Task 5)."""

    def setUp(self) -> None:
        super().setUp()
        self.note = self.tmp / "boot-repair-begun"
        self.repairs = 0
        self.outcome: BaseException | None = None
        auto_update.handover_unfinished.return_value = True
        for patcher in (mock.patch.object(auto_update, "battery_low", return_value=False),
                        mock.patch.object(auto_update, "wait_for_apt", return_value=True)):
            patcher.start()
            self.addCleanup(patcher.stop)
        cli.repair_unfinished.side_effect = self.repair

    def repair(self, *, downloaded_only: bool) -> tuple[bool, dict[str, str]]:
        self.assertTrue(self.note.exists())   # before the first repair, not after
        self.repairs += 1
        if self.outcome is not None:
            raise self.outcome
        return False, {}

    def start(self, outcome: BaseException | None = None) -> None:
        self.outcome = outcome
        cut_in_the_unpack(self.tmp / "root")
        try:
            auto_update.first_repair()
        except PowerCut:
            pass
        self.assertEqual(TYPING, login_finds(self.tmp / "root"))
        subprocess.run(["rm", "-r", "--", str(self.tmp / "root")], check=True)

    def test_a_repair_that_ended_leaves_no_note(self) -> None:
        # Well, badly, and stopped by a shutdown that waited for its end (cli.repair_unfinished: SystemExit).
        for number, outcome in enumerate((None, RuntimeError("dpkg")), start=1):
            with self.subTest(outcome=outcome):
                self.start(outcome)
                self.assertFalse(self.note.exists())
                self.assertEqual(number, self.repairs)
        with self.assertRaises(SystemExit):
            self.start(SystemExit(143))
        self.assertFalse(self.note.exists())

    def test_a_repair_that_never_ended_is_left_out(self) -> None:
        self.start(PowerCut())
        self.assertTrue(self.note.exists())
        self.messages.clear()
        for _start in range(2):
            self.start()
            self.assertEqual(1, self.repairs)
            self.assertEqual([], self.messages)

    def test_a_new_caramos_ota_tries_again(self) -> None:
        self.start(PowerCut())
        with mock.patch.object(auto_update, "TOOL_VERSION", "99.0-0caramos1"):
            self.start()
        self.assertEqual(2, self.repairs)
        self.assertFalse(self.note.exists())

    def test_a_whole_set_needs_no_note(self) -> None:
        self.start(PowerCut())
        auto_update.handover_unfinished.return_value = False
        self.start()
        self.assertFalse(self.note.exists())

    def test_no_note_without_a_repair(self) -> None:
        for name, value in (("battery_low", True), ("wait_for_apt", False)):
            with self.subTest(name=name), mock.patch.object(auto_update, name, return_value=value):
                self.start()
                self.assertFalse(self.note.exists())
        self.assertEqual(0, self.repairs)

    def test_a_note_that_cannot_be_read_or_written(self) -> None:
        self.note.write_text("{", encoding="utf-8")
        self.start()
        self.assertEqual(1, self.repairs)
        # A full disk: the repair may be what makes the login work.
        cli.repair_unfinished.side_effect = lambda **_options: setattr(self, "repairs", self.repairs + 1) or (False, {})
        with mock.patch("caramos_ota_update.ledger.replace_file", side_effect=OSError(28, "No space left on device")):
            self.start()
        self.assertEqual(2, self.repairs)


class HandoverStartTests(StateCase):
    """What a start does with the handover's step: before anything else and without a network when it has begun, from
    the prepared files when it is all that is left, with the other changes otherwise (plan 4b, Task 5)."""

    STEP = "20270101120000_hand_over_to_packages"
    HOTFIX = "20270201120000_hotfix"

    def setUp(self) -> None:
        super().setUp()
        self.supply = self.tmp / "power_supply"
        self.events: list[str] = []
        self.limits: list[float] = []
        self.environments: list[dict[str, str]] = []
        self.clock = 5000.0
        self.repair_minutes = 0
        self.begun = self.done = False
        self.ready = self.network = True
        # What becomes of the step and of the other changes: an exit code, or what is raised.
        self.step_ends: object = 0
        self.rest_ends: object = 0
        power(self.supply, None)
        auto_update.skip_reason.side_effect = REAL_SKIP_REASON
        auto_update.wait_for_network.side_effect = self.nm_online
        auto_update.boot_message.side_effect = lambda text: self.events.append("message") or self.messages.append(text)
        auto_update.handover_begun.side_effect = lambda: self.begun
        auto_update.handover_unfinished.side_effect = lambda: self.begun
        cli.repair_unfinished.side_effect = self.repair
        manifest.resolve_update_plan.side_effect = lambda *_a, **_k: MigrationPlan(
            "1.6.0", self.state["target"], plan(*self.state["left"]).migrations)
        clock = SimpleNamespace(monotonic=lambda: self.clock, time=lambda: 1_800_000_000 + self.clock, sleep=time.sleep)
        for patcher in (
                mock.patch.object(auto_update, "time", clock),
                mock.patch.object(auto_update, "POWER_SUPPLY", self.supply),
                mock.patch.object(auto_update, "ota_busy", return_value=False),
                mock.patch.object(auto_update, "apt_busy", return_value=False),
                mock.patch.object(auto_update, "wait_for_apt", side_effect=lambda: not auto_update.apt_busy()),
                mock.patch.object(auto_update, "metered", return_value=False),
                mock.patch.object(auto_update, "low_disk", return_value=[]),
                mock.patch.object(auto_update, "desktop_sessions", return_value=["caram"]),
                mock.patch.object(auto_update, "run_upgrade", side_effect=self.upgrade),
                mock.patch.object(handover, "begun", side_effect=lambda: self.begun),
                mock.patch.object(handover, "nearly_full", return_value=""),
                mock.patch("caramos_ota_update.seed.runs_on_packages", side_effect=lambda *_a, **_k: self.done),
                mock.patch.object(handover_download, "ready_files",
                                  side_effect=lambda _step: object() if self.ready else None),
                mock.patch.object(handover_download, "prepare",
                                  side_effect=lambda _step: handover_download.Readiness(True))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def offer(self, *ids: str, release: str = "1.7.0.1") -> None:
        """The daily check found these changes."""

        self.state.update(left=list(ids), target=release)
        self.detect()

    def detect(self) -> None:
        ids = self.state["left"]
        self.state["available_update"] = {"release": self.state["target"], "current_version": "1.6.0",
                                          "migration_ids": list(ids), "packages": [{"name": ids[0]}]} if ids else None

    def repair(self, *, downloaded_only: bool) -> tuple[bool, dict[str, str]]:
        self.events.append("repair")
        self.clock += 60 * self.repair_minutes
        return False, {}

    def nm_online(self, seconds: int = auto_update.NETWORK_WAIT_SECONDS) -> bool:
        self.events.append(f"network {seconds}")
        return self.network

    def upgrade(self, _language=None, *, environment_extra=None, progress=None, guard=None, offline=False):
        """`caramos-ota --upgrade`: the step alone, or everything."""

        self.events.append("step" if offline else "the rest")
        if offline:
            progress()   # no count of steps: the line on the screen stays
        self.limits.append(float((environment_extra or {}).get(DEADLINE_ENV, 0)))
        self.environments.append(dict(environment_extra or {}))
        ends = self.step_ends if offline else self.rest_ends
        if offline and self.begun is False and (ends == 0 or isinstance(ends, BaseException) or ends == 1):
            self.begun = True
        if isinstance(ends, BaseException):
            raise ends
        if ends == EXIT_PENDING:
            self.state["transactions"] = [{"id": "t", "status": "pending", "pending": [
                {"id": self.STEP, "reason": auto_update.DISK, "detail": "/ 740"}]}]
        if ends == 0:
            if offline or self.STEP in self.state["left"]:
                self.begun, self.done = False, True
            # The step alone records the other edition's migrations along (runner --only).
            self.state["left"] = [item for item in self.state["left"]
                                  if offline and item != self.STEP and not item.endswith("_xfce_only")]
            self.detect()
        return ends, "output\n"

    def start(self) -> list[str]:
        """One start of the computer: what it did, in order."""

        self.events.clear()
        self.messages.clear()
        self.limits.clear()
        self.environments.clear()
        try:
            auto_update.boot_run()
        except PowerCut:
            pass
        return list(self.events)

    def reason(self) -> str:
        return self.last_try()["reason"]

    # Prepared, and nothing else to do --------------------------------------------------------------------------------

    def prepared(self) -> None:
        self.offer(self.STEP)
        self.leave_flag(update=self.state["available_update"])

    def test_a_prepared_start_works_without_network(self) -> None:
        # TC-HO-24. The ten seconds give the step a chance to hear that the rollout was stopped.
        self.prepared()
        self.network = False
        self.assertEqual(["message", "network 10", "step", "message"], self.start())
        self.assertEqual([auto_update.boot_screen("vi", "handover"), auto_update.BOOT_TEXTS["vi"]["done"]],
                         self.messages)
        self.assertEqual((auto_update.DONE, "1.7.0.1"), (self.result()["outcome"], self.result()["to_version"]))
        self.assertEqual(auto_update.DONE, self.last_try()["outcome"])
        self.assertIsNone(self.flag())

    def test_the_other_editions_migration_does_not_count(self) -> None:
        # TC-HO-24 on Cinnamon with an Xfce-only migration beside the step (M3 of Task 5's review): nothing of it runs
        # here, so the step is still all that is left, and goes without a network.
        self.offer(self.STEP, "20270101110000_xfce_only")
        self.leave_flag(update=self.state["available_update"])
        self.network = False
        with mock.patch.dict(os.environ, {"CARAMOS_OTA_DESKTOP": "cinnamon"}):
            self.assertEqual(["message", "network 10", "step", "message"], self.start())
        self.assertEqual(auto_update.DONE, self.result()["outcome"])
        self.assertIsNone(self.flag())
        # On Xfce it is a change of its own: the step goes with the others, over the network.
        self.offer(self.STEP, "20270101110000_xfce_only")
        self.leave_flag(update=self.state["available_update"])
        with mock.patch.dict(os.environ, {"CARAMOS_OTA_DESKTOP": "xfce"}):
            self.assertNotIn("step", self.start())

    def test_missing_files_do_not_hold_the_login_screen(self) -> None:
        # TC-HO-27.
        self.prepared()
        self.ready = False
        self.assertEqual([], self.start())
        self.assertEqual((auto_update.SKIPPED, auto_update.NOT_DOWNLOADED), (self.last_try()["outcome"], self.reason()))
        self.assertIsNone(self.flag())
        # The question itself breaks: the same, and the start goes on.
        self.prepared()
        with mock.patch.object(handover_download, "ready_files", side_effect=OSError("Input/output error")):
            self.assertEqual([], self.start())
        self.assertEqual(auto_update.NOT_DOWNLOADED, self.reason())

    def test_a_drive_so_full_that_apt_says_nothing(self) -> None:
        """apt-cache cannot name the versions then, so ready_files() is None although every file is there."""

        self.prepared()
        self.ready = False
        with mock.patch.object(handover, "nearly_full", return_value="/ 1536"):
            self.assertEqual([], self.start())
        self.assertEqual((auto_update.DISK, "/ 1536"), (self.reason(), self.last_try()["detail"]))
        self.assertIsNone(self.flag())

    def test_not_begun_on_battery_waits(self) -> None:
        self.prepared()
        power(self.supply, 30)
        self.assertEqual([], self.start())
        self.assertEqual(auto_update.BATTERY, self.reason())
        self.assertEqual(0, self.flag()["tries"])

    def test_a_metered_connection_does_not_matter_offline(self) -> None:
        auto_update.metered.return_value = True
        self.prepared()
        self.assertIn("step", self.start())
        # With another change it does: that one needs apt's lists.
        self.done = False
        self.offer(self.HOTFIX, self.STEP)
        self.leave_flag(update=self.state["available_update"])
        self.assertEqual([], self.start())
        self.assertEqual(auto_update.METERED, self.reason())

    def test_a_failed_step_is_not_tried_again_before_it_began(self) -> None:
        self.prepared()
        self.state[auto_update.STATUS_KEY] = {"outcome": auto_update.FAILED, "release": "1.7.0.1", "step_failed": True,
                                              "update": f"1.7.0.1:{self.HOTFIX},{self.STEP}"}
        self.assertEqual([], self.start())
        self.assertEqual(auto_update.FAILED_BEFORE, self.reason())
        self.assertIsNone(self.flag())

    def test_the_step_waits_at_the_start(self) -> None:
        self.prepared()
        self.step_ends = EXIT_PENDING
        self.assertEqual(["message", "network 10", "step"], self.start())
        self.assertEqual((auto_update.DISK, "/ 740"), (self.reason(), self.last_try()["detail"]))
        self.assertIsNone(self.flag())

    def test_other_changes_take_the_old_path(self) -> None:
        self.offer(self.HOTFIX, self.STEP)
        self.leave_flag(update=self.state["available_update"])
        self.ready = False   # the step asks for itself at the end of that update
        self.assertEqual(["message", "network 30", "the rest", "message"], self.start())
        self.assertEqual(auto_update.boot_screen("vi", "preparing"), self.messages[0])

    def test_switched_off_and_not_begun_drops_the_flag(self) -> None:
        self.prepared()
        auto_update.is_enabled.return_value = False
        self.assertEqual([], self.start())
        self.assertIsNone(self.flag())
        self.assertNotIn(auto_update.STATUS_KEY, self.state)

    # Begun -----------------------------------------------------------------------------------------------------------

    def cut(self, *others: str) -> None:
        """The power went in the middle of the step's install, in a start or in an update by hand (no flag)."""

        self.begun, self.done = True, False
        self.offer(*others, self.STEP)
        auto_update.clear_boot_flag()

    def test_begun_goes_first_and_alone(self) -> None:
        self.cut(self.HOTFIX)
        self.network = False
        self.assertEqual(["message", "repair", "message", "step", "message", "network 30"], self.start())
        self.assertEqual(auto_update.boot_screen("vi", "handover"), self.messages[1])
        self.assertEqual([self.HOTFIX], self.state["left"])
        self.assertEqual((auto_update.NO_NETWORK, f"1.7.0.1:{self.HOTFIX}"), (self.reason(), self.last_try()["update"]))
        # The version has not risen, and nobody is told that it has.
        self.assertFalse((self.tmp / "auto-update.json").exists())
        self.assertNotIn(auto_update.BOOT_TEXTS["vi"]["done"], self.messages)
        # The next start brings the other change: the unit starts for its flag.
        self.assertEqual(1, self.flag()["tries"])
        self.network = True
        self.assertEqual(["message", "network 30", "the rest", "message"], self.start())
        self.assertEqual(auto_update.DONE, self.result()["outcome"])

    def test_begun_and_a_network(self) -> None:
        self.cut(self.HOTFIX)
        self.assertEqual(["message", "repair", "message", "step", "message", "network 30", "the rest", "message"],
                         self.start())
        self.assertEqual([], self.state["left"])
        self.assertEqual(auto_update.DONE, self.result()["outcome"])
        self.assertIsNone(self.flag())

    def test_begun_is_held_by_little(self) -> None:
        self.cut()
        power(self.supply, 30)
        auto_update.metered.return_value = True
        auto_update.low_disk.return_value = [Shortage("/", need=740 * MIB, free=0)]
        self.state[auto_update.STATUS_KEY] = {"outcome": auto_update.FAILED, "release": "1.7.0.1", "step_failed": True,
                                              "update": auto_update.update_key(self.state["available_update"])}
        self.assertIn("step", self.start())
        self.assertTrue(self.done)

        def low() -> None:
            power(self.supply, 5)

        def busy() -> None:
            auto_update.apt_busy.return_value = True

        def ota_busy() -> None:
            auto_update.apt_busy.return_value = False
            auto_update.ota_busy.return_value = True

        for holds, reason in ((low, auto_update.BATTERY), (busy, auto_update.APT_BUSY),
                              (ota_busy, auto_update.OTA_BUSY)):
            with self.subTest(reason=reason):
                self.cut(self.HOTFIX)
                power(self.supply, 30)
                holds()
                self.assertNotIn("step", self.start())
                self.assertNotIn("the rest", self.events)
                self.assertEqual(reason, self.reason())

    def test_begun_and_the_others_need_more(self) -> None:
        # The step ends at 30%; the hotfix asks what every update asks, and is left for a later start.
        self.cut(self.HOTFIX)
        power(self.supply, 30)
        self.assertEqual("step", self.start()[-1])
        self.assertEqual(auto_update.BATTERY, self.reason())
        self.assertEqual(0, self.flag()["tries"])

    def test_begun_and_waiting_holds_the_others(self) -> None:
        self.cut(self.HOTFIX)
        for ends in (EXIT_PENDING, EXIT_LATER, 1):
            with self.subTest(ends=ends):
                self.step_ends = ends
                self.assertEqual("step", self.start()[-1])
                self.assertEqual([self.HOTFIX, self.STEP], self.state["left"])
        # An end without the marker is no end.
        self.step_ends = 0
        with mock.patch.object(auto_update, "handover_done", return_value=False):
            self.assertNotIn("the rest", self.start())

    def test_begun_and_switched_off_is_finished(self) -> None:
        # A cut in an update by hand.
        auto_update.is_enabled.return_value = False
        self.cut(self.HOTFIX)
        self.assertEqual(["message", "repair", "message", "step"], self.start())
        self.assertEqual([self.HOTFIX], self.state["left"])
        self.assertIsNone(self.flag())
        self.assertEqual([], self.start())

    def test_the_daytime_leaves_it_when_switched_off(self) -> None:
        self.cut()
        auto_update.is_enabled.return_value = False
        auto_update.desktop_sessions.return_value = []
        with mock.patch.object(auto_update, "record_turn"):
            self.assertEqual(0, auto_update.run())
        self.assertEqual([], self.events)

    def test_switched_off_and_only_a_record_of_a_begun_handover(self) -> None:
        # The update has no step: nothing in it was begun, so nothing installs without being asked for.
        auto_update.is_enabled.return_value = False
        self.begun = True
        self.offer(self.HOTFIX)
        self.assertEqual(["message", "repair"], self.start())
        self.assertEqual([self.HOTFIX], self.state["left"])

    def test_begun_and_the_prepared_files_are_gone(self) -> None:
        # The packages may all be in already, and the step knows what is left.
        self.cut()
        self.ready = False
        self.assertIn("step", self.start())
        self.assertTrue(self.done)

    # The count of tries ----------------------------------------------------------------------------------------------

    def test_three_tries_then_only_the_repair(self) -> None:
        for name, ends in (("cut off", PowerCut()), ("failed", 1)):
            with self.subTest(name=name):
                self.cut(self.HOTFIX)
                (self.tmp / "boot-update-gave-up").unlink(missing_ok=True)
                self.step_ends = ends
                for number in range(1, 4):
                    self.assertIn("step", self.start(), number)
                    self.assertEqual(number, self.flag()["tries"])
                for _start in range(2):
                    self.assertEqual(["message", "repair"], self.start())
                    self.assertIsNone(self.flag())
                    self.assertEqual(auto_update.GAVE_UP, self.reason())
                # Not for a new release.
                self.offer(self.HOTFIX, self.STEP, release="1.7.0.2")
                self.assertIn("step", self.start())
                self.assertEqual(1, self.flag()["tries"])

    def gave_up(self, **ago: int) -> None:
        when = datetime.now().astimezone() - timedelta(**ago)
        (self.tmp / "boot-update-gave-up").write_text(json.dumps(
            {"update": auto_update.update_key(self.state["available_update"]), "at": when.isoformat()}), encoding="utf-8")

    def test_a_week_later_one_start_tries_again(self) -> None:
        # A school where only pupils log in: nobody could press Update, and the computer stayed there for good.
        self.cut()
        self.gave_up(days=6)
        self.assertEqual(["message", "repair"], self.start())
        self.gave_up(days=8)
        self.step_ends = 1
        self.assertIn("step", self.start())
        for _start in range(2):   # once, then another week of quiet starts
            self.assertEqual(["message", "repair"], self.start())
            self.assertEqual(auto_update.GAVE_UP, self.reason())
        self.gave_up(days=8)
        self.step_ends = 0
        self.assertIn("step", self.start())
        self.assertTrue(self.done)
        self.assertIsNone(self.flag())

    def test_a_week_later_an_open_desktop_leaves_it_for_a_start_again(self) -> None:
        self.offer(self.HOTFIX, self.STEP)
        self.gave_up(days=6)
        self.assertFalse(auto_update.leave_for_start(self.state["available_update"]))
        self.gave_up(days=8)
        self.assertTrue(auto_update.leave_for_start(self.state["available_update"]))
        self.assertEqual(2, self.flag()["tries"])
        # A clock that was set back, or a file without a time, as before: starts leave it alone.
        self.gave_up(days=-8)
        self.assertFalse(auto_update.leave_for_start(self.state["available_update"]))

    def test_what_a_later_start_leaves_alone(self) -> None:
        # The daily check goes on trying; a start does not write over what it found.
        self.cut()
        auto_update.give_up_at_start(self.state["available_update"])
        auto_update.record(auto_update.SKIPPED, self.state["available_update"], auto_update.NOT_DOWNLOADED)
        self.start()
        self.assertEqual(auto_update.NOT_DOWNLOADED, self.reason())

    def test_the_count_goes_by_the_release_once_begun(self) -> None:
        # The step begins at the end of an update with other changes and fails. The daily check then finds the step
        # alone, under another key: the same handover, so not three more starts.
        self.cut(self.HOTFIX)
        self.leave_flag(tries=2, update=self.state["available_update"])
        self.offer(self.STEP)
        self.step_ends = 1
        self.start()
        self.assertEqual(3, self.flag()["tries"])
        self.start()
        self.offer(self.HOTFIX, self.STEP)
        self.assertEqual(["message", "repair"], self.start())
        # Nor does an open desktop in the daytime promise a start that would not come.
        self.assertEqual(0, auto_update.run())
        self.assertEqual(auto_update.GAVE_UP, self.reason())

    def test_a_failure_in_the_daytime_keeps_the_count(self) -> None:
        self.cut()
        self.step_ends = 1
        self.start()
        self.start()
        auto_update.desktop_sessions.return_value = []
        self.rest_ends = 1
        self.assertEqual(1, auto_update.run())
        self.assertEqual(2, self.flag()["tries"])

    def test_a_failure_that_changed_nothing_waits_for_the_person(self) -> None:
        self.prepared()

        def refused(*_arguments, **_options):
            return 1, "Error"

        auto_update.run_upgrade.side_effect = refused
        self.start()
        self.assertFalse(self.begun)
        self.assertIsNone(self.flag())

    def test_a_step_that_waits_at_every_start_gives_up(self) -> None:
        # A full disk, a held package, a read-only /boot: the step's own checks, after the message. Such a start is a
        # try too, or the screen would come back at every start for as long as the disk stays full.
        self.cut()
        self.step_ends = EXIT_PENDING
        for number in range(1, 4):
            self.assertEqual("step", self.start()[-1], number)
            self.assertEqual((auto_update.DISK, number), (self.reason(), self.flag()["tries"]))
        self.assertEqual(["message", "repair"], self.start())
        self.assertEqual(auto_update.GAVE_UP, self.reason())
        # The room is made: the daily check goes on with it, and nothing of the release is held after its end.
        auto_update.desktop_sessions.return_value = []
        self.assertEqual(0, auto_update.run())
        self.assertEqual(["the rest"], self.events[-1:])
        self.assertTrue(self.done)
        self.assertIsNone(self.flag())
        self.offer(self.HOTFIX)
        self.assertTrue(auto_update.leave_for_start(self.state["available_update"]))
        self.assertEqual(0, self.flag()["tries"])

    def test_the_end_of_a_wait_clears_the_count(self) -> None:
        self.cut()
        self.step_ends = EXIT_PENDING
        self.start()
        self.start()
        self.assertEqual(2, self.flag()["tries"])
        auto_update.desktop_sessions.return_value = []
        self.assertEqual(0, auto_update.run())
        self.assertTrue(self.done)
        self.assertIsNone(self.flag())

    def test_a_daily_check_between_failing_starts_keeps_the_count(self) -> None:
        # The step fails at each start, and the daily check in between finds it not ready (a full disk after an apt
        # error), or cannot prepare it, or installs it with nobody logged in and it waits: still three starts.
        def full(_step):
            return handover_download.Readiness(False, auto_update.DISK, "/ 740")

        def broken(_step):
            return handover_download.Readiness(False, error="E: Write error (28: No space left on device)")

        for name in ("waits", "fails", "waits after it ran"):
            with self.subTest(name=name):
                self.cut()
                (self.tmp / "boot-update-gave-up").unlink(missing_ok=True)
                for number in range(1, 4):
                    self.step_ends = 1
                    self.assertEqual("step", self.start()[-1], number)
                    self.assertEqual(number, self.flag()["tries"])
                    self.events.clear()
                    if name == "waits":
                        with mock.patch.object(handover_download, "prepare", side_effect=full):
                            self.assertEqual(0, auto_update.run())
                        self.assertEqual(auto_update.DISK, self.reason())
                    elif name == "fails":
                        with mock.patch.object(handover_download, "prepare", side_effect=broken):
                            self.assertEqual(auto_update.EXIT_ERROR, auto_update.run())
                    else:
                        self.rest_ends = EXIT_PENDING
                        auto_update.desktop_sessions.return_value = []
                        self.assertEqual(0, auto_update.run())
                        auto_update.desktop_sessions.return_value = ["caram"]
                        self.assertEqual(["the rest"], self.events)
                    self.assertTrue(self.begun)
                    self.assertEqual(number, self.flag()["tries"])
                self.assertEqual(["message", "repair"], self.start())
                self.assertEqual(auto_update.GAVE_UP, self.reason())

    def test_a_step_that_ends_after_a_failure_is_no_failure(self) -> None:
        # The step failed at an earlier try of the release and ends now, with other changes left: a run by hand later
        # has no failure to settle (cli.offer_what_is_left).
        self.cut(self.HOTFIX)
        self.network = False
        self.state[auto_update.STATUS_KEY] = {"outcome": auto_update.FAILED, "release": "1.7.0.1", "step_failed": True,
                                              "update": auto_update.update_key(self.state["available_update"])}
        self.assertIn("step", self.start())
        self.assertTrue(self.done)
        self.assertEqual(auto_update.NO_NETWORK, self.reason())
        self.assertIs(False, self.last_try()["step_failed"])
        self.assertFalse(auto_update.has_failed(self.last_try()))

    def test_the_rest_takes_the_count_it_was_left_with(self) -> None:
        self.cut(self.HOTFIX)
        self.network = False

        def counted_before(update, **_options):
            auto_update.write_boot_flag(update, 2)
            return True

        with mock.patch.object(auto_update, "leave_for_start", side_effect=counted_before):
            self.start()
        self.assertEqual((f"1.7.0.1:{self.HOTFIX}", 3), (self.flag()["update"], self.flag()["tries"]))

    # A repair that never ended ---------------------------------------------------------------------------------------

    def test_a_repair_that_never_ended_is_not_run_again_by_the_step(self) -> None:
        self.cut()
        (self.tmp / "boot-repair-begun").write_text(json.dumps({"engine": auto_update.TOOL_VERSION}), encoding="utf-8")
        self.assertEqual(["message", "step", "message"], self.start())
        self.assertEqual("1", self.environments[0].get(auto_update.NO_REPAIR_ENV))
        # The note stays, so the next start leaves it out as well; a repair that ended (here without the note): the
        # step repairs as well.
        self.assertTrue((self.tmp / "boot-repair-begun").exists())
        (self.tmp / "boot-repair-begun").unlink()
        self.cut()
        self.assertEqual(["message", "repair", "message", "step", "message"], self.start())
        self.assertNotIn(auto_update.NO_REPAIR_ENV, self.environments[0])

    def test_a_repair_that_runs_out_of_time_is_not_run_again_by_the_step(self) -> None:
        # cli.repair_unfinished gave up waiting for it (REPAIR_SECONDS): its thread still runs, and so does dpkg.
        stop = threading.Event()
        self.addCleanup(stop.set)

        def hangs(*, downloaded_only: bool):
            self.events.append("repair")
            threading.Thread(target=stop.wait, name=cli.REPAIR_THREAD, daemon=True).start()
            return False, {}

        cli.repair_unfinished.side_effect = hangs
        self.cut()
        self.assertEqual(["message", "repair", "message", "step", "message"], self.start())
        self.assertEqual("1", self.environments[0].get(auto_update.NO_REPAIR_ENV))
        # It never ended: the next start leaves it out as well.
        self.assertTrue((self.tmp / "boot-repair-begun").exists())

    def test_too_little_time_left_for_the_network(self) -> None:
        # A step that has not begun waits ten seconds for a network first: with less time left, nothing begins.
        self.prepared()

        def slow() -> None:
            self.clock += 15 * 60 - 5

        with mock.patch.object(auto_update, "first_repair", side_effect=slow):
            self.assertEqual([], self.start())
        self.assertEqual(auto_update.TIME_LIMIT, self.reason())
        self.assertEqual(0, self.flag()["tries"])

    # One time limit --------------------------------------------------------------------------------------------------

    def test_one_limit_for_the_start(self) -> None:
        self.cut(self.HOTFIX)
        self.repair_minutes = 9
        begins = 1_800_000_000 + self.clock
        self.start()
        self.assertEqual([begins + 900, begins + 900], self.limits)
        self.assertEqual(6 * 60, self.limits[0] - auto_update.time.time())

        for others in ((), (self.HOTFIX,)):
            with self.subTest(others=others):
                self.cut(*others)
                self.repair_minutes = 16
                self.assertEqual(["message", "repair"], self.start())
                self.assertEqual(auto_update.TIME_LIMIT, self.reason())
        # Nothing began: no try is used up.
        self.assertIsNone(self.flag())

    def test_the_step_uses_the_time_up(self) -> None:
        self.cut(self.HOTFIX)

        def slow(*arguments, **options):
            self.clock += 16 * 60
            return self.upgrade(*arguments, **options)

        auto_update.run_upgrade.side_effect = slow
        self.assertEqual("step", self.start()[-1])
        self.assertEqual(auto_update.TIME_LIMIT, self.reason())
        self.assertEqual(0, self.flag()["tries"])   # for the other change, at the next start

    def test_a_clock_that_is_set_meanwhile(self) -> None:
        # A computer whose clock battery is dead starts in the past, and the network sets it: the time that is left
        # stays what it was.
        self.cut()

        def repair(**_options):
            self.clock += 60
            auto_update.time.time = lambda: 1_900_000_000 + self.clock
            return False, {}

        cli.repair_unfinished.side_effect = repair
        self.start()
        self.assertEqual([1_900_000_000 + self.clock + 14 * 60], self.limits)

    # Other ends ------------------------------------------------------------------------------------------------------

    def test_an_apt_error_offline_is_no_missing_network(self) -> None:
        self.cut()
        self.step_ends = EXIT_APT
        self.start()
        self.assertEqual(auto_update.FAILED, self.last_try()["outcome"])
        self.assertEqual(1, self.flag()["tries"])

    def test_a_restart_that_the_step_needs_is_told(self) -> None:
        self.cut(self.HOTFIX)
        self.network = False

        def upgrade(*arguments, **options):
            (self.tmp / "reboot-required").touch()
            return self.upgrade(*arguments, **options)

        auto_update.run_upgrade.side_effect = upgrade
        self.start()
        self.assertEqual((auto_update.DONE, True, True), tuple(self.result()[key] for key in ("outcome", "waiting",
                                                                                              "restart")))


class HandoverStateTests(unittest.TestCase):
    """Whether a handover has begun and which of its packages dpkg has not configured."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-r", str(self.tmp)], check=False))
        self.dpkg: dict[str, tuple[str, str]] = {}
        self.record: object = {"schema": 1, "release": "1.7.0.2", "without_meta": False,
                               "asked": ["caramos-desktop-cinnamon=1.7.0.2-0caramos1"], "reinstall": []}
        for patcher in (
                mock.patch.object(handover, "begun", return_value=True),
                mock.patch.object(handover, "begun_record", side_effect=lambda: self.record),
                mock.patch.object(handover, "_states", side_effect=lambda names, root=Path("/"): {
                    name: self.dpkg[name] for name in names if name in self.dpkg}),
                mock.patch.object(handover.release_packages, "load", return_value=SimpleNamespace(
                    with_this_release=frozenset({"caramos-settings-common", "caramos-settings-cinnamon",
                                                 "caramos-settings-xfce", "caramos-branding",
                                                 "caramos-desktop-cinnamon", "caramos-desktop-xfce"}))),
                mock.patch.object(auto_update, "log_warn")):
            patcher.start()
            self.addCleanup(patcher.stop)

    def installed(self, **states: str) -> None:
        names = ("caramos-settings-common", "caramos-settings-cinnamon", "caramos-branding",
                 "caramos-desktop-cinnamon", "caramos-artwork")
        self.dpkg = {name: (states.get(name.replace("-", "_"), "ii"), "1.7.0.2-0caramos1") for name in names}

    def test_all_configured_is_not_unfinished(self) -> None:
        self.installed()
        self.assertFalse(auto_update.handover_unfinished())

    def test_one_package_not_configured(self) -> None:
        for name in ("caramos_artwork", "caramos_settings_common", "caramos_desktop_cinnamon"):
            for abbreviation in ("iU", "iHR", "iF", "iW"):
                with self.subTest(name=name, state=abbreviation):
                    self.installed(**{name: abbreviation})
                    self.assertTrue(auto_update.handover_unfinished())

    def test_a_package_asked_for_and_not_there(self) -> None:
        self.installed()
        del self.dpkg["caramos-desktop-cinnamon"]
        self.assertTrue(auto_update.handover_unfinished())
        self.dpkg["caramos-desktop-cinnamon"] = ("un", "")
        self.assertTrue(auto_update.handover_unfinished())

    def test_the_other_edition_does_not_count(self) -> None:
        self.installed()
        self.dpkg["caramos-settings-xfce"] = ("un", "")
        self.assertFalse(auto_update.handover_unfinished())

    def test_a_record_of_another_form(self) -> None:
        # An old or broken record: its names are not trusted, the packages dpkg left unfinished still count.
        for record in (None, {"schema": 1}, {"schema": 1, "asked": "caramos-desktop-cinnamon"},
                       {"schema": 1, "asked": [3, None, "-x", "caramos-desktop-cinnamon=1.7.0.1-0caramos1"]}):
            with self.subTest(record=record):
                self.record = record
                self.installed()
                del self.dpkg["caramos-desktop-cinnamon"]
                self.assertEqual(isinstance(record, dict) and isinstance(record.get("asked"), list),
                                 auto_update.handover_unfinished())
                self.installed(caramos_settings_common="iU")
                self.assertTrue(auto_update.handover_unfinished())

    def test_not_begun(self) -> None:
        handover.begun.return_value = False
        self.installed(caramos_settings_common="iU")
        self.assertFalse(auto_update.handover_unfinished())

    def test_dpkg_cannot_tell(self) -> None:
        with mock.patch.object(handover, "_states", side_effect=OSError("dpkg-query failed")):
            self.assertTrue(auto_update.handover_unfinished())

    def test_without_the_module_the_file_answers(self) -> None:
        begun = self.tmp / "handover-begun"
        with mock.patch.object(auto_update, "HANDOVER_BEGUN", begun), \
                mock.patch.object(auto_update, "_load_handover", side_effect=ImportError("broken")):
            self.assertFalse(auto_update.handover_begun())
            self.assertFalse(auto_update.handover_unfinished())
            begun.write_text("{}", encoding="utf-8")
            self.assertTrue(auto_update.handover_begun())
            self.assertTrue(auto_update.handover_unfinished())

    def test_the_file_is_the_handovers(self) -> None:
        self.assertEqual(handover.BEGUN, auto_update.HANDOVER_BEGUN)

    def test_a_handover_that_ended_takes_its_record_away(self) -> None:
        """And what the preparation left, the downloaded files among it: the runner only records the step then."""

        begun, done = self.tmp / "handover-begun", self.tmp / "done"
        with mock.patch.object(handover, "BEGUN", begun), \
                mock.patch.object(handover_download, "forget", side_effect=lambda: self.assertTrue(begun.exists())), \
                mock.patch("caramos_ota_update.seed.runs_on_packages", side_effect=lambda: done.exists()):
            self.assertFalse(auto_update.finish_ended_handover())
            begun.write_text("{}", encoding="utf-8")
            self.assertFalse(auto_update.finish_ended_handover())
            self.assertTrue(begun.exists())
            handover_download.forget.assert_not_called()
            done.touch()
            self.assertTrue(auto_update.finish_ended_handover())
            self.assertFalse(begun.exists())
            handover_download.forget.assert_called_once()


class BootRunHandoverTests(StateCase):
    """The unit also starts for the handover's record alone."""

    def test_a_begun_handover_goes_on_without_a_flag(self) -> None:
        auto_update.handover_begun.return_value = True
        with mock.patch.object(auto_update, "run_upgrade", return_value=(0, "")) as upgrade:
            self.assertEqual(0, auto_update.boot_run())
        upgrade.assert_called_once()

    def test_an_ended_handover_ends_the_start(self) -> None:
        auto_update.finish_ended_handover.return_value = True
        # first_repair() asks it for its marks (HandoverMarkTests); after it, nothing does.
        with mock.patch.object(auto_update, "run_upgrade") as upgrade, \
                mock.patch.object(auto_update, "first_repair", return_value=True):
            self.assertEqual(0, auto_update.boot_run())
        upgrade.assert_not_called()
        auto_update.finish_ended_handover.assert_called_once()
        auto_update.handover_begun.assert_not_called()

    def test_first_of_all_the_repair(self) -> None:
        order = []
        with mock.patch.object(auto_update, "first_repair", side_effect=lambda: order.append("first_repair")), \
                mock.patch.object(auto_update, "read_boot_flag", side_effect=lambda *a: order.append("flag")), \
                mock.patch.object(auto_update, "_waiting_update", side_effect=lambda **k: order.append("waiting")):
            auto_update.boot_run()
        self.assertEqual("first_repair", order[0])


class StartConditionTests(unittest.TestCase):
    def test_open_desktops_do_not_count_at_a_start_and_apt_gets_a_minute(self) -> None:
        checks = {"live_session": False, "overlay_root": False, "ota_busy": False, "metered": False,
                  "battery_low": False, "low_disk": []}
        pending = plan("20261105120000_keep_lotus_settings")
        with mock.patch.multiple(auto_update, **{name: mock.Mock(return_value=value) for name, value in checks.items()}), \
                mock.patch.object(auto_update, "desktop_sessions", return_value=["caram"]) as sessions, \
                mock.patch.object(auto_update, "apt_busy", side_effect=[True, False]), \
                mock.patch.object(auto_update, "wait_for_apt", return_value=True) as wait_apt:
            self.assertIsNone(auto_update.skip_reason(UPDATE, pending, {}, at_start=True))
            sessions.assert_not_called()
            wait_apt.assert_called_once()
            self.assertEqual(auto_update.IN_USE, auto_update.skip_reason(UPDATE, pending, {})[0])

    def test_wait_for_apt(self) -> None:
        sleeps = []
        self.assertTrue(auto_update.wait_for_apt(60, busy=iter([True, True, False]).__next__, sleep=sleeps.append))
        self.assertEqual([3, 3], sleeps)
        self.assertFalse(auto_update.wait_for_apt(6, busy=lambda: True, sleep=lambda _s: None))


class StartScreenTests(unittest.TestCase):
    def test_the_line_under_the_start_up_animation(self) -> None:
        run = mock.Mock()
        with mock.patch("builtins.print") as printed:
            auto_update.boot_message("Đang cập nhật CaramOS", run=run)
        self.assertEqual(["plymouth", "display-message", "--text=Đang cập nhật CaramOS"], run.call_args.args[0])
        printed.assert_called_once_with("Đang cập nhật CaramOS", flush=True)
        with mock.patch("builtins.print"):
            auto_update.boot_message("x", run=mock.Mock(side_effect=FileNotFoundError("plymouth")))

    def test_the_screen_says_it_happens_only_once(self) -> None:
        self.assertEqual("Đang bắt đầu cập nhật CaramOS. Đừng tắt máy.\nViệc này diễn ra một lần duy nhất trên máy "
                         "dùng CaramOS cũ. Xong lần này, bạn sẽ không gặp lại màn hình này nữa.",
                         auto_update.boot_screen("vi", "preparing"))
        self.assertIn("only once", auto_update.boot_screen("en", "progress", done=1, total=2))

    def test_boot_texts_have_no_hook(self) -> None:
        # The initramfs's Ubuntu font has no combining hook above (U+0309): "chỉ", "để", "bản" showed boxes on the
        # VM's start-up screen. Letters with the other marks are drawn from the letter and its combining mark.
        import unicodedata

        for language, texts in auto_update.BOOT_TEXTS.items():
            for key, text in texts.items():
                with self.subTest(language=language, key=key):
                    hooked = [ch for ch in unicodedata.normalize("NFD", text) if ch == "\u0309"]
                    self.assertEqual([], hooked, text)
        self.assertEqual("Đang cập nhật CaramOS. Có máy mất 10 phút. Đừng tắt máy.",
                         auto_update.BOOT_TEXTS["vi"]["handover"])

    def test_texts_in_both_languages(self) -> None:
        self.assertEqual("Đang cập nhật CaramOS: xong 3/12 bước. Đừng tắt máy.",
                         auto_update.boot_text("vi", "progress", done=3, total=12))
        self.assertEqual("Updating CaramOS: 3 of 12 steps done. Do not turn off the computer.",
                         auto_update.boot_text("en", "progress", done=3, total=12))
        self.assertEqual(auto_update.BOOT_TEXTS["en"]["preparing"], auto_update.boot_text("fr", "preparing"))

    def test_progress_counts_the_ledger_and_shows_each_change_once(self) -> None:
        shown = []
        done = iter([0, 0, 1, 2])
        with mock.patch.object(auto_update, "migrations_done", side_effect=lambda ids: next(done)), \
                mock.patch.object(auto_update, "boot_message", side_effect=shown.append):
            update = auto_update.boot_progress(["a", "b"], "vi")
            for _ in range(4):
                update()
        once = auto_update.BOOT_TEXTS["vi"]["once"]
        self.assertEqual([f"Đang cập nhật CaramOS: xong {done}/2 bước. Đừng tắt máy.\n{once}" for done in (0, 1, 2)],
                         shown)

    def test_migrations_done_reads_the_ledger(self) -> None:
        ledger = {"schema": 1, "applied_migrations": [{"id": "a"}, {"id": "c"}]}
        with mock.patch("caramos_ota_update.ledger.load_ledger", return_value=ledger):
            self.assertEqual(1, auto_update.migrations_done(["a", "b"]))
        with mock.patch("caramos_ota_update.ledger.load_ledger", side_effect=RuntimeError("broken")):
            self.assertEqual(0, auto_update.migrations_done(["a"]))

    def test_network_through_nm_online(self) -> None:
        run = mock.Mock(return_value=SimpleNamespace(returncode=0))
        self.assertTrue(auto_update.wait_for_network(45, run=run))
        self.assertEqual(["nm-online", "-q", "-t", "45"], run.call_args.args[0])
        self.assertFalse(auto_update.wait_for_network(45, run=mock.Mock(return_value=SimpleNamespace(returncode=1))))
        self.assertFalse(auto_update.wait_for_network(45, run=mock.Mock(side_effect=FileNotFoundError("nm-online"))))

    def test_the_update_runs_with_its_time_limit_and_shows_progress(self) -> None:
        inhibitor = mock.Mock(pid=4242)
        child = mock.Mock()
        child.poll.side_effect = [None, None, 0]
        child.returncode = 0

        def popen(command, **kwargs):
            if command[0] == "systemd-inhibit":
                return inhibitor
            kwargs["stdout"].write("Update complete.\n")
            popen.env = kwargs["env"]
            popen.command = command
            return child

        progress = mock.Mock()
        with mock.patch.object(auto_update.subprocess, "Popen", side_effect=popen), \
                mock.patch.object(auto_update.os, "killpg"), mock.patch.object(auto_update.time, "sleep"):
            code, output = auto_update.run_upgrade("vi", environment_extra={DEADLINE_ENV: "123"}, progress=progress)
        self.assertEqual((0, "Update complete.\n"), (code, output))
        self.assertEqual(["/usr/bin/caramos-ota", "--upgrade", "--yes", "--unattended"], popen.command)
        self.assertEqual("123", popen.env[DEADLINE_ENV])
        self.assertEqual("noninteractive", popen.env["DEBIAN_FRONTEND"])
        self.assertEqual(3, progress.call_count)
        child.poll.side_effect = [0]
        with mock.patch.object(auto_update.subprocess, "Popen", side_effect=popen), \
                mock.patch.object(auto_update.os, "killpg"), mock.patch.object(auto_update.time, "sleep"):
            auto_update.run_upgrade("vi", progress=progress, offline=True)
        self.assertEqual(["/usr/bin/caramos-ota", "--upgrade", "--yes", "--unattended", "--offline"], popen.command)


class RunnerTimeLimitTests(unittest.TestCase):
    """caramos-ota-update stops between two migrations once the start-up update's time is up."""

    def descriptor(self, migration_id: str, desktops: tuple[str, ...] = ()) -> MigrationDescriptor:
        return MigrationDescriptor(migration_id=migration_id, release=None, description=migration_id, source="test",
                                   directory=Path("/nonexistent"), module_path=Path("/nonexistent/migration.py"),
                                   schema=2, codename="noble", channel="stable", severity="normal", size="",
                                   title=migration_id, summary="", release_notes_vi=[], release_notes_en=[],
                                   desktops=desktops, unattended=ANYTIME)

    def run_runner(self, migrations, environ, only=None):
        context = mock.MagicMock()
        context.dry_run = False
        runner = MigrationRunner(context=context)
        ran = []
        with mock.patch.object(runner_module, "bootstrap_ledger", return_value={"schema": 1,
                                                                                "applied_migrations": []}), \
                mock.patch.object(runner_module, "discover_migrations", return_value=migrations), \
                mock.patch.object(runner_module, "resolve_plan",
                                  return_value=MigrationPlan("1.3.3", "1.5.2.1", migrations)), \
                mock.patch.object(runner_module, "start_transaction", return_value="txn"), \
                mock.patch.object(runner_module, "mark_migration_running"), \
                mock.patch.object(runner_module, "mark_migration_complete"), \
                mock.patch.object(runner_module, "mark_applied", side_effect=lambda ledger, item: ran.append(
                    item.migration_id)), \
                mock.patch.object(runner_module, "mark_transaction_success") as success, \
                mock.patch.object(runner_module, "mark_transaction_stopped") as stopped, \
                mock.patch.object(runner, "_run_one"), \
                mock.patch.dict(os.environ, dict(environ, CARAMOS_OTA_DESKTOP="cinnamon"), clear=False):
            try:
                runner.run(current_version="1.3.3", target_version="1.5.2.1", only=only)
                left = None
            except MigrationsLeftForLater as exc:
                left = str(exc)
        return ran, left, success, stopped

    def test_without_a_limit_everything_runs(self) -> None:
        items = [self.descriptor("a"), self.descriptor("b")]
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(DEADLINE_ENV, None)
            ran, left, success, stopped = self.run_runner(items, {})
        self.assertEqual((["a", "b"], None), (ran, left))
        success.assert_called_once()
        stopped.assert_not_called()

    def test_past_the_limit_no_migration_starts_and_the_done_ones_stay_done(self) -> None:
        items = [self.descriptor("a"), self.descriptor("b")]
        ran, left, success, stopped = self.run_runner(items, {DEADLINE_ENV: str(time.time() - 1)})
        self.assertEqual([], ran)
        self.assertIn("2 migration(s) left", left)
        success.assert_not_called()
        stopped.assert_called_once()

    def test_the_other_editions_migrations_are_recorded_even_past_the_limit(self) -> None:
        items = [self.descriptor("xfce-only", ("xfce",)), self.descriptor("b")]
        ran, left, _success, _stopped = self.run_runner(items, {DEADLINE_ENV: str(time.time() - 1)})
        self.assertEqual(["xfce-only"], ran)
        self.assertIn("1 migration(s) left", left)

    def test_one_asked_for_takes_the_other_editions_with_it(self) -> None:
        """M3 of plan 4b's Task 5: the handover's step alone (--only) also records what is for the other edition, which
        has nothing to change here; only one with something to run is left for the next run."""

        os.environ.pop(DEADLINE_ENV, None)
        items = [self.descriptor("xfce-only", ("xfce",)), self.descriptor("step"), self.descriptor("b")]
        ran, left, success, stopped = self.run_runner(items, {}, only="step")
        self.assertEqual((["xfce-only", "step"], None), (ran, left))
        success.assert_not_called()
        self.assertIn("1 migration(s) left", stopped.call_args.kwargs["message"])
        ran, left, success, stopped = self.run_runner(items[:2], {}, only="step")
        self.assertEqual((["xfce-only", "step"], None), (ran, left))
        success.assert_called_once()
        stopped.assert_not_called()

    def test_a_broken_limit_is_no_limit(self) -> None:
        self.assertIsNone(runner_module.deadline({DEADLINE_ENV: "soon"}))
        self.assertIsNone(runner_module.deadline({}))
        self.assertEqual(12.0, runner_module.deadline({DEADLINE_ENV: "12"}))

    def test_the_runner_cli_says_the_rest_comes_later(self) -> None:
        with mock.patch.object(update_cli, "init_log"), mock.patch.object(update_cli, "acquire_lock"), \
                mock.patch.object(update_cli, "log_info"), \
                mock.patch.object(update_cli, "_read_current_version", return_value="1.3.3"), \
                mock.patch.object(update_cli, "_current_release_values", return_value={}), \
                mock.patch.object(update_cli, "MigrationRunner") as runner, mock.patch("builtins.print"):
            runner.return_value.run.side_effect = MigrationsLeftForLater("1 migration(s) left")
            self.assertEqual(EXIT_LATER, update_cli.main(["--lock-fd", "9"]))

    def test_the_upgrade_passes_the_code_on(self) -> None:
        with mock.patch.object(cli, "current_lock_fd", return_value=9), \
                mock.patch.object(cli.subprocess, "run", return_value=SimpleNamespace(returncode=EXIT_LATER)), \
                mock.patch.object(cli, "log_info"), mock.patch("builtins.print"):
            with self.assertRaises(SystemExit) as stopped:
                cli.run_migration_update("1.5.2.1", dry_run=False, unattended=True)
        self.assertEqual(EXIT_LATER, stopped.exception.code)


class CliTests(unittest.TestCase):
    def test_boot_update_runs_the_update_at_start_without_the_lock(self) -> None:
        parser = cli.build_parser()
        self.assertEqual("boot_update", cli.selected_action(parser.parse_args(["--boot-update"])))
        with mock.patch.object(cli, "require_root"), mock.patch.object(cli, "init_log"), \
                mock.patch.object(cli, "acquire_lock") as lock, mock.patch.object(cli, "log_info"), \
                mock.patch.object(cli.auto_update, "boot_run", return_value=0) as boot_run, \
                mock.patch.object(cli.auto_update, "run") as run:
            self.assertEqual(0, cli.main(["--boot-update"]))
        boot_run.assert_called_once()
        run.assert_not_called()
        lock.assert_not_called()


class PackagingTests(unittest.TestCase):
    def test_the_unit_runs_before_anyone_can_log_in(self) -> None:
        service = unit(ROOT / "lib/systemd/system/caramos-ota-boot-update.service")
        self.assertEqual(["!boot=casper"], service["ConditionKernelCommandLine"])
        self.assertEqual(["/usr/bin/caramos-ota --boot-update"], service["ExecStart"])
        before = " ".join(service["Before"]).split()
        for name in ("systemd-user-sessions.service", "display-manager.service", "caramos-ota-check.service",
                     "caramos-ota-auto-update.service", "caramos-ota-dconf-update.service"):
            self.assertIn(name, before)
        # Only the drives are in its order: what a start brings before it is waited for in ExecStartPre, which a start
        # without the flag never reaches (test_units_at_shutdown.py says why).
        self.assertEqual(["boot.mount boot-efi.mount home.mount"], service["After"])
        self.assertIn("NetworkManager.service", service["ExecStartPre"][0])
        self.assertEqual(["oneshot"], service["Type"])
        self.assertEqual(["mixed"], service["KillMode"])
        self.assertEqual(["multi-user.target"], service["WantedBy"])

    def test_the_unit_waits_long_enough(self) -> None:
        # The limit of the whole start, and the longest thing that can have begun just before it: caramos-artwork takes
        # 415 s to unpack at 120 IOPS, 517 s over the same files.
        service = unit(ROOT / "lib/systemd/system/caramos-ota-boot-update.service")
        minutes = int(service["TimeoutStartSec"][0].removesuffix("min"))
        self.assertGreaterEqual(minutes, auto_update.BOOT_MINUTES + 20)

    def test_the_unit_starts_for_either_file(self) -> None:
        # systemd: of the conditions with "|" one must hold, each of the others must.
        service = unit(ROOT / "lib/systemd/system/caramos-ota-boot-update.service")
        self.assertEqual([f"|{auto_update.BOOT_FLAG}", f"|{handover.BEGUN}"], service["ConditionPathExists"])
        self.assertEqual(["/var/lib/caramos-ota/boot-update-pending", "/var/lib/caramos-ota/handover-begun"],
                         [str(auto_update.BOOT_FLAG), str(handover.BEGUN)])
        self.assertEqual(["!boot=casper"], service["ConditionKernelCommandLine"])

    def test_the_package_enables_it_and_never_starts_or_stops_it(self) -> None:
        rules = (ROOT / "debian/rules").read_text(encoding="utf-8")
        self.assertIn("dh_installsystemd --no-start --no-stop-on-upgrade caramos-ota-boot-update.service\n", rules)
        install = (ROOT / "debian/install").read_text(encoding="utf-8")
        self.assertIn("lib/systemd/system/caramos-ota-boot-update.service lib/systemd/system/\n", install)

    def test_the_update_center_words_the_new_reasons(self) -> None:
        from caramos_ota_notifier import ui

        for reason in (auto_update.IN_USE, auto_update.NO_NETWORK, auto_update.TIME_LIMIT, auto_update.GAVE_UP):
            self.assertIn(reason, auto_update.REASONS)
            self.assertTrue(ui.waiting_text(reason))
        self.assertIn("next time the computer starts", ui.waiting_text(auto_update.IN_USE))


class HotfixNotesTests(unittest.TestCase):
    """A version that changes only CaramOS's own programs shows its own notes (release_metadata)."""

    def build(self, descriptors, current="1.5.2", target="1.5.2.1"):
        release = ReleaseInfo(name="CaramOS", version=current, codename="noble", channel="stable")
        with mock.patch.object(manifest, "PRODUCT_VERSION", "1.5.2.1"), \
                mock.patch.object(manifest, "RELEASE_TITLE_VI", "Máy cũ tự cập nhật lúc khởi động"), \
                mock.patch.object(manifest, "RELEASE_TITLE_EN", "Older computers update at start-up"), \
                mock.patch.object(manifest, "RELEASE_NOTES_VI", ("Ghi chú 1",)), \
                mock.patch.object(manifest, "RELEASE_NOTES_EN", ("Note 1",)), \
                mock.patch.dict(os.environ, {"CARAMOS_OTA_DESKTOP": "cinnamon"}):
            return manifest._manifest_from_descriptors(descriptors, release, target)

    def test_a_version_only_update_says_what_it_brings(self) -> None:
        built = self.build([])
        self.assertEqual("Máy cũ tự cập nhật lúc khởi động", built.title)
        self.assertEqual("Older computers update at start-up", built.title_en)
        self.assertEqual(["Ghi chú 1"], built.release_notes_vi)
        self.assertEqual(["Note 1"], built.release_notes_en)
        self.assertEqual("CaramOS đã được cập nhật", self.build([], current="1.5.2.1").title)
        self.assertEqual("Cập nhật CaramOS", self.build([], target="1.5.3").title)

    def test_the_shipped_metadata_is_consistent(self) -> None:
        from caramos_ota import release_metadata
        from caramos_ota_update.registry import version_lt

        self.assertEqual(bool(release_metadata.RELEASE_NOTES_VI), bool(release_metadata.RELEASE_TITLE_VI))
        self.assertEqual(len(release_metadata.RELEASE_NOTES_VI), len(release_metadata.RELEASE_NOTES_EN))
        # Newest first, none newer than this version, both languages for each entry.
        versions = [entry[0] for entry in release_metadata.RELEASE_HISTORY]
        for newer, older in zip(versions, versions[1:]):
            self.assertTrue(version_lt(older, newer), (newer, older))
        for version, title_vi, title_en, notes_vi, notes_en in release_metadata.RELEASE_HISTORY:
            self.assertFalse(version_lt(release_metadata.PRODUCT_VERSION, version), version)
            self.assertTrue(title_vi and title_en and notes_vi, version)
            self.assertEqual(len(notes_vi), len(notes_en), version)

    def test_version_entries_are_the_hotfixes_in_between(self) -> None:
        history = (("1.5.2.5", "T5", "E5", ("n5",), ("e5",)), ("1.5.2.4", "T4", "", ("n4",), ()),
                   ("1.5.2.3", "T3", "E3", ("n3",), ("e3",)))
        with mock.patch.object(manifest, "RELEASE_HISTORY", history):
            def versions(current, target):
                return [entry["version"] for entry in manifest.version_entries(current, target)]

            self.assertEqual(["1.5.2.5", "1.5.2.4", "1.5.2.3"], versions("1.5.2", "1.5.2.5"))
            self.assertEqual(["1.5.2.5", "1.5.2.4"], versions("1.5.2.3", "1.5.2.5"))
            self.assertEqual(["1.5.2.4"], versions("1.5.2.3", "1.5.2.4"))
            self.assertEqual([], versions("1.5.2.5", "1.5.2.5"))
            # A release after the hotfixes still lists the ones the computer skipped.
            self.assertEqual(["1.5.2.5"], versions("1.5.2.4", "1.5.3"))
            entry = manifest.version_entries("1.5.2.3", "1.5.2.4")[0]
            self.assertEqual(("T4", "T4", ["n4"], ["n4"]),
                             (entry["title"], entry["title_en"], entry["notes"], entry["notes_en"]))


if __name__ == "__main__":
    unittest.main()
