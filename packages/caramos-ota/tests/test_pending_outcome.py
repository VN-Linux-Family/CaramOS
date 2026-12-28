"""A migration that says "not yet" (caramos_ota_update.pending; design 4.5 of docs/caramos-1.7-packages): it is not
recorded as done, the steps after it run, the version stays, and the next update runs it again. A failure is still a
failure. The real runner here, over three small migrations and a state folder of their own."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota import auto_update, cli, manifest
from caramos_ota import state as ota_state
from caramos_ota.constants import EXIT_ERROR, EXIT_LATER, EXIT_LOCK, EXIT_OK, EXIT_PENDING, TOOL_VERSION
from caramos_ota.models import ReleaseInfo
from caramos_ota_notifier import app
from caramos_ota_notifier import auto_update as notifier
from caramos_ota_update import cli as update_cli
from caramos_ota_update import ledger, registry
from caramos_ota_update import runner as runner_module
from caramos_ota_update.pending import MigrationPending
from caramos_ota_update.runner import DEADLINE_ENV
from computer_1x import on_noble
from host_files import keep_host_files_out


def setUpModule() -> None:  # noqa: N802 - unittest's name
    on_noble()
    keep_host_files_out()  # the engine never reads the host's /etc/caramos-release


INSTALLED = "1.6.0"
TARGET = "1.7.0"
LEGACY_TARGET = "1.6.1"
FIRST = "20270101100000_first"
SECOND = "20270101110000_second"
THIRD = "20270101120000_third"
LEGACY = "v1_6_1"
# The handover's step goes by the end of its id (caramos_ota.handover.STEP).
HANDOVER = "20270101130000_hand_over_to_packages"

WORKS = "pass"
FAILS = 'raise RuntimeError("the disk said no")'


REFUSED = 'raise MigrationRefused("this computer runs MATE; nothing was changed")'


def waits(reason: str, detail: str = "") -> str:
    return f"raise MigrationPending({reason!r}, {detail!r})"


def ends_the_plan(reason: str) -> str:
    return f"wait = MigrationPending({reason!r}); wait.ends_plan = True; raise wait"


class RunnerTestCase(unittest.TestCase):
    """The real runner over migrations of a temporary folder."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.migrations = self.tmp / "migrations"
        self.ledger_file = self.tmp / "state/migrations.json"
        self.ran_file = self.tmp / "ran"
        self.version = INSTALLED
        self.output = ""
        patches = [
            mock.patch.object(ota_state, "STATE_DIR", self.tmp / "state"),
            mock.patch.object(ota_state, "STATE_FILE", self.tmp / "state/state.json"),
            mock.patch.object(ledger, "MIGRATION_LEDGER_FILE", self.ledger_file),
            mock.patch.object(runner_module, "discover_migrations",
                              side_effect=lambda: registry.discover_migrations(self.migrations)),
            mock.patch("caramos_ota_update.context.write_version_metadata", side_effect=self.write_version),
            mock.patch.object(update_cli, "_current_release_values", return_value={}),
            mock.patch.object(update_cli, "init_log"),
            mock.patch.object(update_cli, "acquire_lock"),
            mock.patch.dict(os.environ, {"CARAMOS_OTA_DESKTOP": "cinnamon", DEADLINE_ENV: ""}),
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        # The errors of the runner and of its CLI, in one list.
        self.errors: list[str] = []
        for module in (runner_module, update_cli):
            patcher = mock.patch.object(module, "log_error", side_effect=self.errors.append)
            patcher.start()
            self.addCleanup(patcher.stop)

    def write_version(self, version: str, *, dry_run: bool = False) -> list[Path]:
        self.version = version
        return []

    def migration(self, migration_id: str, body: str, **more: object) -> None:
        """A migration that notes that it ran, then does `body`; more: other keys of its manifest."""

        directory = self.migrations / migration_id
        directory.mkdir(parents=True, exist_ok=True)
        manifest = {"schema": 2, "codename": "noble", "unattended": "anytime", **more}
        constants = f"DESCRIPTION = {migration_id!r}\n"
        if migration_id == LEGACY:
            manifest = {"schema": 1, "codename": "noble", "version": LEGACY_TARGET, "from_version": INSTALLED}
            constants += f"FROM_VERSION = {INSTALLED!r}\nTO_VERSION = {LEGACY_TARGET!r}\n"
        (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        (directory / "migration.py").write_text(
            "from caramos_ota_update.pending import MigrationPending\n"
            f"{'from caramos_ota_update.pending import MigrationRefused' if 'MigrationRefused' in body else ''}\n\n"
            f"{constants}\n\n"
            "def run(context):\n"
            f"    with open({str(self.ran_file)!r}, 'a', encoding='utf-8') as ran:\n"
            f"        ran.write({migration_id + chr(10)!r})\n"
            f"    {body}\n", encoding="utf-8")

    def three(self, first: str = WORKS, second: str = WORKS, third: str = WORKS) -> None:
        for migration_id, body in ((FIRST, first), (SECOND, second), (THIRD, third)):
            self.migration(migration_id, body)

    def update(self, target: str = TARGET, *more: str) -> int:
        """caramos-ota-update to `target`: its exit code; what it printed is in self.output."""

        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = update_cli.main(["--from", self.version, "--to", target, "--lock-fd", "9", *more])
        self.output = output.getvalue()
        return code

    def ran(self) -> list[str]:
        """The migrations that ran since the last call."""

        ids = self.ran_file.read_text(encoding="utf-8").split() if self.ran_file.exists() else []
        self.ran_file.unlink(missing_ok=True)
        return ids

    def done(self) -> list[str]:
        """The migrations in the ledger."""

        return [item["id"] for item in json.loads(self.ledger_file.read_text(encoding="utf-8"))["applied_migrations"]]

    def history(self) -> list[dict]:
        return ota_state.load_state()["transactions"]

    def transaction(self) -> dict:
        return self.history()[-1]


class PendingOutcomeTests(RunnerTestCase):
    def test_without_its_module_a_migration_that_would_wait_fails(self) -> None:
        """The runner does not load caramos_ota_update.pending, or a broken one would stop the engine that brings its
        fix. A migration that needs it then fails, as up to 1.6, and the next update tries it again."""

        for broken in (None, types.ModuleType("caramos_ota_update.pending")):    # cannot be loaded, or is empty
            with self.subTest(broken=broken), mock.patch.dict(sys.modules, {"caramos_ota_update.pending": broken}):
                self.three(second=waits("rollout"))
                self.assertEqual(EXIT_ERROR, self.update())
                self.assertEqual("failed", self.transaction()["status"])
                self.assertEqual(INSTALLED, self.version)

    def test_the_ledger_is_the_one_of_the_moment(self) -> None:
        # The path is read when a function is called, so that a test (and the chain test of the engine) can move it.
        self.three()
        catalog = registry.discover_migrations(self.migrations)
        self.assertIsNone(ledger.load_ledger())
        applied = ledger.bootstrap_ledger(INSTALLED, catalog)
        ledger.mark_applied(applied, catalog[0])
        self.assertEqual([FIRST], self.done())
        ledger.save_ledger({"schema": 1, "applied_migrations": []})
        self.assertEqual([], self.done())

    def test_the_steps_after_it_run(self) -> None:
        self.three(second=waits("rollout"))
        self.update()
        self.assertEqual([FIRST, SECOND, THIRD], self.ran())
        self.assertEqual([FIRST, THIRD], self.done())

    def test_the_version_stays(self) -> None:
        self.three(second=waits("rollout"))
        self.update()
        self.assertEqual(INSTALLED, self.version)
        state = ota_state.load_state()
        self.assertIsNone(state["installed_release"])
        self.assertIsNone(state["last_successful_upgrade"])

    def test_the_next_run_tries_it_again(self) -> None:
        self.three(second=waits("rollout"))
        self.assertEqual(EXIT_PENDING, self.update())
        self.ran()
        # Still not its turn: only the step that waited runs.
        self.assertEqual(EXIT_PENDING, self.update())
        self.assertEqual([SECOND], self.ran())
        self.migration(SECOND, WORKS)
        self.assertEqual(EXIT_OK, self.update())
        self.assertEqual([SECOND], self.ran())
        self.assertEqual({FIRST, SECOND, THIRD}, set(self.done()))
        self.assertEqual(TARGET, self.version)
        self.assertEqual("success", self.transaction()["status"])
        self.assertEqual(TARGET, ota_state.load_state()["installed_release"])

    def test_a_failure_after_it_wins(self) -> None:
        self.three(second=waits("rollout"), third=FAILS)
        self.assertEqual(EXIT_ERROR, self.update())
        self.assertEqual([FIRST], self.done())
        self.assertEqual(INSTALLED, self.version)
        self.assertEqual(("failed", THIRD), (self.transaction()["status"], self.transaction()["current_migration"]))
        self.assertIn("the disk said no", self.errors[0])
        self.assertNotIn("Waiting:", self.output)

    def test_a_failure_before_it_stops_the_plan(self) -> None:
        self.three(first=FAILS, second=waits("rollout"))
        self.assertEqual(EXIT_ERROR, self.update())
        self.assertEqual([FIRST], self.ran())
        self.assertEqual([], self.done())

    def test_the_time_limit_wins(self) -> None:
        self.three(second=waits("rollout"))
        with mock.patch.dict(os.environ, {DEADLINE_ENV: "100"}), \
                mock.patch.object(runner_module.time, "time", side_effect=[50, 50, 100]), \
                mock.patch("caramos_ota_update.boot_guard.BootGuard"):
            self.assertEqual(EXIT_LATER, self.update())
        self.assertEqual([FIRST, SECOND], self.ran())
        self.assertEqual([FIRST], self.done())
        self.assertEqual(INSTALLED, self.version)
        self.assertEqual("stopped", self.transaction()["status"])
        # Stopped between two steps: the one that waits is not the one that was running.
        self.assertIsNone(self.transaction()["current_migration"])

    def test_a_legacy_step_cannot_wait(self) -> None:
        # The versions are a chain: 1.0.x to the next, each from the one before. None of them can be skipped.
        self.migration(LEGACY, waits("rollout"))
        self.migration(FIRST, WORKS)
        self.assertEqual(EXIT_ERROR, self.update())
        self.assertEqual([LEGACY], self.ran())
        self.assertEqual([], self.done())
        self.assertEqual(INSTALLED, self.version)
        self.assertEqual(("failed", LEGACY), (self.transaction()["status"], self.transaction()["current_migration"]))
        self.assertIn("legacy migration cannot wait", self.errors[0])

    def test_an_unknown_code_is_a_bug(self) -> None:
        with self.assertRaises(ValueError):
            MigrationPending("later")
        self.three(second=waits("later"))
        self.assertEqual(EXIT_ERROR, self.update())
        self.assertEqual([FIRST, SECOND], self.ran())
        self.assertEqual("failed", self.transaction()["status"])
        self.assertIn("later", self.errors[0])

    def test_the_transaction_keeps_the_reason(self) -> None:
        self.three(second=waits("not-published", "caramos-branding 1.7.0.1"), third=waits("held"))
        self.update()
        transaction = self.transaction()
        self.assertEqual("pending", transaction["status"])
        self.assertEqual([{"id": SECOND, "reason": "not-published", "detail": "caramos-branding 1.7.0.1"},
                          {"id": THIRD, "reason": "held", "detail": ""}], transaction["pending"])
        self.assertIsNone(transaction["current_migration"])
        self.assertEqual([FIRST], transaction["completed_migrations"])
        self.assertTrue(transaction["finished_at"])
        # What the automatic update records and the statistics report.
        self.assertEqual("not-published", auto_update.pending_reason())

    def test_a_detail_that_is_not_text(self) -> None:
        # An exception as the detail is an easy slip: state.json could not take it, and the wait became a failure.
        self.three(second='raise MigrationPending("not-published", OSError("no caramos-branding 1.7.0.1"))')
        self.assertEqual(EXIT_PENDING, self.update())
        self.assertEqual([{"id": SECOND, "reason": "not-published", "detail": "no caramos-branding 1.7.0.1"}],
                         self.transaction()["pending"])
        self.assertEqual([], self.errors)

    def test_waiting_for_weeks_keeps_one_transaction(self) -> None:
        # The history is short: one transaction for each check that waits would push the last success and the failures
        # out of `caramos-ota --status` and of the help requests within three weeks.
        self.three(second=waits("rollout"))
        self.update()
        self.update()
        first, wait = self.history()
        self.assertEqual([FIRST, THIRD], first["completed_migrations"])
        self.assertEqual(([SECOND], wait["started_at"]), (wait["planned_migrations"], wait["waiting_since"]))
        self.migration(SECOND, waits("held"))
        for _check in range(3):
            self.assertEqual(EXIT_PENDING, self.update())
        self.assertEqual(first, self.history()[0])
        self.assertEqual(2, len(self.history()))
        # The newest check, with the reason of today, and when the wait began.
        latest = self.transaction()
        self.assertNotEqual(wait["id"], latest["id"])
        self.assertGreater(latest["started_at"], wait["finished_at"])
        self.assertEqual(wait["started_at"], latest["waiting_since"])
        self.assertEqual(latest, ota_state.load_state()["transaction"])
        self.assertEqual("held", auto_update.pending_reason())
        # What ends the wait is a transaction of its own.
        self.migration(SECOND, WORKS)
        self.assertEqual(EXIT_OK, self.update())
        self.assertEqual(["pending", "pending", "success"], [item["status"] for item in self.history()])

    def test_only_a_wait_for_the_same_plan_is_replaced(self) -> None:
        self.three(second=waits("rollout"))
        self.update()
        self.update()
        self.migration(SECOND, FAILS)
        self.update()
        self.migration(SECOND, waits("rollout"))
        self.update()   # after a failure
        self.update("1.7.0.1")   # a newer release
        self.assertEqual([("pending", TARGET), ("pending", TARGET), ("failed", TARGET), ("pending", TARGET),
                          ("pending", "1.7.0.1")],
                         [(item["status"], item["target_version"]) for item in self.history()])
        self.assertEqual(self.transaction()["started_at"], self.transaction()["waiting_since"])

    def test_exit_code_eleven(self) -> None:
        self.three(second=waits("rollout", "an error in the detail stays in the log"), third=waits("apt-busy"))
        self.assertEqual(EXIT_PENDING, self.update())
        self.assertIn(f"Waiting: {SECOND}: rollout\n", self.output)
        self.assertIn(f"Waiting: {THIRD}: apt-busy\n", self.output)
        # The Update Center takes a line with one of these words for the error of the update.
        for word in ("error", "failed"):
            self.assertNotIn(word, self.output.lower())
        self.assertEqual([], self.errors)

    def test_without_a_step_that_waits_nothing_changes(self) -> None:
        self.three()
        self.assertEqual(EXIT_OK, self.update())
        self.assertEqual([FIRST, SECOND, THIRD], self.done())
        self.assertEqual(TARGET, self.version)
        self.assertEqual("success", self.transaction()["status"])
        self.assertNotIn("pending", self.transaction())


class OnlyTests(RunnerTestCase):
    """`caramos-ota-update --only <id>`: one migration of the plan (plan 4b, Task 5)."""

    def test_only_leaves_the_version(self) -> None:
        self.three()
        self.assertEqual(EXIT_OK, self.update(TARGET, "--only", SECOND))
        self.assertEqual([SECOND], self.ran())
        self.assertEqual([SECOND], self.done())
        self.assertEqual(INSTALLED, self.version)
        # No success of the update: `caramos-ota --status` would name a version that is not installed.
        self.assertEqual(("stopped", [SECOND], [SECOND]), tuple(
            self.transaction()[key] for key in ("status", "planned_migrations", "completed_migrations")))
        self.assertIsNone(ota_state.load_state()["installed_release"])
        # The others run with the next update, and the version rises with the last of them.
        self.assertEqual(EXIT_OK, self.update(TARGET, "--only", FIRST))
        self.assertEqual(INSTALLED, self.version)
        self.assertEqual(EXIT_OK, self.update(TARGET, "--only", THIRD))
        self.assertEqual(([FIRST, THIRD], TARGET), (self.ran(), self.version))
        self.assertEqual("success", self.transaction()["status"])

    def test_only_that_waits_or_fails(self) -> None:
        for body, code, status in ((waits("disk"), EXIT_PENDING, "pending"), (FAILS, EXIT_ERROR, "failed")):
            with self.subTest(status=status):
                self.three(second=body)
                self.assertEqual(code, self.update(TARGET, "--only", SECOND))
                self.assertEqual([SECOND], self.ran())
                self.assertEqual((status, INSTALLED), (self.transaction()["status"], self.version))

    def test_only_what_the_plan_has(self) -> None:
        self.three()
        self.assertEqual(EXIT_OK, self.update(TARGET, "--only", FIRST))
        self.ran()
        for name in (FIRST, "20270101999999_unknown", ""):   # done, unknown, and an empty name is no "everything"
            with self.subTest(name=name):
                self.assertEqual(EXIT_ERROR, self.update(TARGET, "--only", name))
                self.assertEqual([], self.ran())
        self.assertEqual(INSTALLED, self.version)

    def test_only_and_a_dry_run(self) -> None:
        self.three()
        with mock.patch("caramos_ota_update.context.MigrationContext.update_release_file") as release_file:
            self.assertEqual(EXIT_OK, self.update(TARGET, "--only", SECOND, "--dry-run"))
        release_file.assert_not_called()
        self.assertEqual([], self.ran())
        self.assertEqual(INSTALLED, self.version)


class RefusedTests(RunnerTestCase):
    """The fourth outcome: this computer cannot do the change, and nothing was changed (MigrationRefused)."""

    def test_the_others_run_and_the_run_fails(self) -> None:
        self.three(second=REFUSED)
        self.assertEqual(EXIT_ERROR, self.update())
        self.assertEqual([FIRST, SECOND, THIRD], self.ran())
        self.assertEqual([FIRST, THIRD], self.done())
        self.assertEqual(INSTALLED, self.version)
        transaction = self.transaction()
        self.assertEqual(("failed", SECOND), (transaction["status"], transaction["current_migration"]))
        self.assertIn("this computer runs MATE; nothing was changed", transaction["message"])
        self.assertEqual([FIRST, THIRD], transaction["completed_migrations"])
        self.assertTrue(any("MATE" in error for error in self.errors), self.errors)
        self.assertIsNone(ota_state.load_state()["installed_release"])
        # Not done, so the next run asks it again; now it goes.
        self.migration(SECOND, WORKS)
        self.assertEqual(EXIT_OK, self.update())
        self.assertEqual([SECOND], self.ran())
        self.assertEqual(TARGET, self.version)

    def test_it_wins_over_one_that_waits(self) -> None:
        for bodies in ({"first": waits("rollout"), "second": REFUSED}, {"first": REFUSED, "second": waits("rollout")},
                       {"first": REFUSED, "third": ends_the_plan("disk")}):
            with self.subTest(bodies=bodies):
                shutil.rmtree(self.tmp / "state", ignore_errors=True)
                self.three(**bodies)
                self.assertEqual(EXIT_ERROR, self.update())
                self.assertEqual("failed", self.transaction()["status"])
                self.assertIn("MATE", self.transaction()["message"])

    def test_the_first_of_two_is_told(self) -> None:
        self.three(first='raise MigrationRefused("the first")', third='raise MigrationRefused("the third")')
        self.assertEqual(EXIT_ERROR, self.update())
        self.assertEqual([SECOND], self.done())
        self.assertEqual(FIRST, self.transaction()["current_migration"])
        self.assertIn("the first", self.transaction()["message"])

    def test_a_failure_after_it_wins(self) -> None:
        self.three(first=REFUSED, second=FAILS)
        self.assertEqual(EXIT_ERROR, self.update())
        self.assertEqual([FIRST, SECOND], self.ran())
        self.assertEqual(("failed", SECOND), (self.transaction()["status"], self.transaction()["current_migration"]))
        self.assertIn("the disk said no", self.transaction()["message"])

    def test_a_legacy_step_cannot_be_refused(self) -> None:
        self.migration(LEGACY, REFUSED)
        self.migration(FIRST, WORKS)
        self.assertEqual(EXIT_ERROR, self.update())
        self.assertEqual([LEGACY], self.ran())
        self.assertEqual([], self.done())
        self.assertIn("a legacy migration cannot be left out", self.errors[0])

    def test_without_its_class_the_migration_fails(self) -> None:
        """A migration whose caramos_ota_update.pending has no MigrationRefused fails and stops the plan, as every
        error did up to 1.6; the runner itself never needs the class."""

        older = types.ModuleType("caramos_ota_update.pending")
        older.MigrationPending = MigrationPending
        with mock.patch.dict(sys.modules, {"caramos_ota_update.pending": older}):
            self.three(second=REFUSED)
            self.assertEqual(EXIT_ERROR, self.update())
        self.assertEqual([FIRST], self.ran())
        self.assertEqual([FIRST], self.done())
        self.assertEqual(("failed", SECOND), (self.transaction()["status"], self.transaction()["current_migration"]))


class EndsThePlanTests(RunnerTestCase):
    """A wait after something has changed holds what comes after it (MigrationPending.ends_plan)."""

    def test_nothing_runs_after_it(self) -> None:
        self.assertFalse(MigrationPending("disk").ends_plan)
        self.three(second=ends_the_plan("disk"))
        self.assertEqual(EXIT_PENDING, self.update())
        self.assertEqual([FIRST, SECOND], self.ran())
        self.assertEqual([FIRST], self.done())
        self.assertEqual(INSTALLED, self.version)
        self.assertEqual("pending", self.transaction()["status"])
        self.assertEqual([{"id": SECOND, "reason": "disk", "detail": ""}], self.transaction()["pending"])
        # The next run goes on with it, then with the rest.
        self.migration(SECOND, WORKS)
        self.assertEqual(EXIT_OK, self.update())
        self.assertEqual([SECOND, THIRD], self.ran())


class LookMarkTests(RunnerTestCase):
    """CaramOS Looks makes its copies of the system's applets again at the next login when look-sources-changed is
    new. Up to 30 seconds for everybody with a look, so only when a migration may have changed those applets."""

    def setUp(self) -> None:
        super().setUp()
        self.mark = self.tmp / "look-sources-changed"
        patcher = mock.patch.object(runner_module, "LOOK_SOURCES_CHANGED", self.mark)
        patcher.start()
        self.addCleanup(patcher.stop)

    def touched(self, desktop: str = "cinnamon", superseded: bool = False) -> bool:
        """Whether an update of the migrations as they are now touches the mark."""

        shutil.rmtree(self.tmp / "state", ignore_errors=True)
        self.mark.write_text("", encoding="utf-8")
        os.utime(self.mark, (1000, 1000))
        with mock.patch.dict(os.environ, {"CARAMOS_OTA_DESKTOP": desktop}), \
                mock.patch.object(runner_module, "superseded_here", return_value=superseded):
            self.update()
        shutil.rmtree(self.migrations)
        return self.mark.stat().st_mtime != 1000

    def test_the_look_mark_needs_a_change(self) -> None:
        self.migration(FIRST, waits("rollout"))
        self.assertFalse(self.touched(), "one that waits")
        self.migration(FIRST, ends_the_plan("disk"))
        self.assertFalse(self.touched(), "one that waits and ends the plan")
        self.migration(FIRST, REFUSED)
        self.assertFalse(self.touched(), "one that is refused")
        self.migration(FIRST, FAILS)
        self.assertFalse(self.touched(), "one that failed did not run to its end")
        self.migration(FIRST, WORKS)
        self.assertFalse(self.touched(superseded=True), "one that a package has done")
        self.migration(FIRST, WORKS, desktops=["cinnamon"])
        self.assertFalse(self.touched(desktop="xfce"), "one for the other edition")

        self.migration(FIRST, WORKS)
        self.assertTrue(self.touched(), "one that ran")
        for other in (waits("rollout"), ends_the_plan("disk"), REFUSED, FAILS):
            with self.subTest(other=other):
                self.migration(FIRST, WORKS)
                self.migration(SECOND, other)
                self.assertTrue(self.touched())
                self.migration(FIRST, other)
                self.migration(SECOND, WORKS)
                self.assertEqual(other not in (ends_the_plan("disk"), FAILS), self.touched())

    def test_a_time_limit_after_a_change(self) -> None:
        self.three()
        with mock.patch.dict(os.environ, {DEADLINE_ENV: "100"}), \
                mock.patch.object(runner_module.time, "time", side_effect=[50, 100]), \
                mock.patch("caramos_ota_update.boot_guard.BootGuard"):
            self.assertTrue(self.touched())


# The real functions: EngineTests.setUp patches both.
REAL_SELF_UPDATE = cli.self_update_ota_if_needed
REAL_RUN = subprocess.run


class EngineTests(RunnerTestCase):
    """`caramos-ota --upgrade` around the same runner (design 4.5, plan 4b Task 10): a part that waits is not a failure
    anywhere, and an engine or a window that does not know exit code 11 never hears it."""

    def setUp(self) -> None:
        super().setUp()
        self.calls: list[list[str]] = []
        patches = [
            mock.patch.object(manifest, "discover_migrations",
                              side_effect=lambda: registry.discover_migrations(self.migrations)),
            mock.patch.object(manifest, "PRODUCT_VERSION", TARGET),
            mock.patch.object(cli, "require_root"),
            mock.patch.object(cli, "init_log"),
            mock.patch.object(cli, "acquire_lock"),
            mock.patch.object(cli, "current_lock_fd", return_value=9),
            mock.patch.object(cli, "detect_caramos", side_effect=lambda: ReleaseInfo(
                name="CaramOS", version=self.version, codename="noble", channel="stable")),
            mock.patch.object(cli, "banner"),
            mock.patch.object(cli, "repair_unfinished", return_value=(False, {})),
            mock.patch.object(cli, "verify_repo"),
            mock.patch.object(cli, "apt_update"),
            mock.patch.object(cli, "self_update_ota_if_needed"),
            mock.patch.object(cli, "finish_outside_packages"),
            mock.patch.object(cli, "update_own_apps"),
            mock.patch.object(cli.zalo_update, "resume_in_background"),
            mock.patch.object(cli.subprocess, "run", side_effect=self.runner),
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        environment = mock.patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop(cli.PARENT_ENV, None)

    def runner(self, command: list[str], **options):
        """/usr/bin/caramos-ota-update, run here by the real runner; versions are compared by dpkg."""

        if command[:2] == ["dpkg", "--compare-versions"]:
            return REAL_RUN(command, **options)
        self.calls.append(command)
        self.assertEqual("/usr/bin/caramos-ota-update", command[0])
        only = command[command.index("--only"):][:2] if "--only" in command else []
        return types.SimpleNamespace(returncode=self.update(command[command.index("--target") + 1], *only))

    def engine(self, *arguments: str) -> int:
        """`caramos-ota <arguments>`: its exit code."""

        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            try:
                code = cli.main(list(arguments))
            except SystemExit as stopped:
                code = stopped.code
        self.engine_output = output.getvalue()
        return code

    def offer(self) -> list[str] | None:
        """The migrations that state.json offers, read from the disk."""

        offered = json.loads(ota_state.STATE_FILE.read_text(encoding="utf-8")).get("available_update")
        return offered["migration_ids"] if offered else None

    def test_an_old_engine_hears_no_failure(self) -> None:
        # Restarted by an engine before 1.7 after its self-update: it does not set CARAMOS_OTA_PARENT. Its automatic
        # update knows 7 as "another run is busy" and tries again. A window of 1.6.0 knows no 11 and would say "Could
        # not update"; one that is open since before the self-update starts the new engine directly, so only a window
        # that says --knows-pending hears 11. The others end well: the next check offers the rest again.
        restarted, knows, unattended = "--skip-self-update", "--knows-pending", "--unattended"
        for arguments, parent, code in (
                # An automatic update.
                ((unattended,), None, EXIT_PENDING),
                ((restarted, unattended), "1.7.0", EXIT_PENDING),
                ((restarted, unattended), None, EXIT_LOCK),
                # A window of 1.7: its engine, and the newer engine that this one restarts into.
                ((knows,), None, EXIT_PENDING),
                ((restarted, knows), "1.7.0", EXIT_PENDING),
                # A window up to 1.6 and a person in a terminal: the same two, and restarted by an old engine.
                ((), None, EXIT_OK),
                ((restarted,), "1.7.0", EXIT_OK),
                ((restarted,), None, EXIT_OK),
                # An engine before 1.7 never passes the argument on; if one did, its window would still be an old one.
                ((restarted, knows), None, EXIT_OK)):
            with self.subTest(arguments=arguments, parent=parent):
                shutil.rmtree(self.tmp / "state", ignore_errors=True)
                self.ran()
                if parent is None:
                    os.environ.pop(cli.PARENT_ENV, None)
                else:
                    os.environ[cli.PARENT_ENV] = parent
                self.three(second=waits("disk"))
                self.assertEqual(code, self.engine("--upgrade", "--yes", *arguments))
                self.assertEqual([FIRST, SECOND, THIRD], self.ran())
                # Whatever the code, who reads the output reads that a part waits, and which one.
                self.assertIn("Part of this update is not installed yet", self.engine_output)
                self.assertIn(f"Waiting: {SECOND}: disk\n", self.output)
                self.assertNotIn("Update complete", self.engine_output)
                self.assertEqual([], self.errors)
                self.assertEqual([SECOND], self.offer())

    # What needs a network, or belongs to a check: a start with the handover's step alone does none of it.
    REACHES_OUT = ("verify_repo", "apt_update", "self_update_ota_if_needed", "finish_outside_packages",
                   "update_own_apps")

    def offline(self, *arguments: str) -> int:
        """`caramos-ota --upgrade --yes --unattended --offline` where nothing that reaches out may be called."""

        with contextlib.ExitStack() as stack:
            for name in self.REACHES_OUT:
                stack.enter_context(mock.patch.object(cli, name, side_effect=AssertionError(name)))
            stack.enter_context(mock.patch.object(cli.zalo_update, "resume_in_background",
                                                  side_effect=AssertionError("zalo_update")))
            stack.enter_context(mock.patch.object(cli.stats, "run_from_check", side_effect=AssertionError("stats")))
            return self.engine(*(arguments or ("--upgrade", "--yes", "--unattended", "--offline")))

    def test_offline_reaches_nothing(self) -> None:
        self.three()
        self.migration(HANDOVER, WORKS)
        self.assertEqual(EXIT_OK, self.offline(), self.engine_output + self.output)
        cli.repair_unfinished.assert_called_once_with(downloaded_only=True)
        self.assertEqual([HANDOVER], self.ran())
        self.assertEqual([["/usr/bin/caramos-ota-update", "--target", TARGET, "--unattended", "--lock-fd", "9",
                           "--only", HANDOVER]], self.calls)
        # The others are offered, not the step, and nobody reads of a version that is not installed.
        self.assertEqual([FIRST, SECOND, THIRD], self.offer())
        self.assertEqual(INSTALLED, self.version)
        self.assertNotIn(f"now on version {TARGET}", self.engine_output)
        # No check ran: the login trusts what the last one found (caramos_ota_notifier.auto_update).
        self.assertIsNone(ota_state.load_state()["last_check"])

    def test_offline_after_a_repair_that_never_ended(self) -> None:
        # The start left its own repair out, or it ran out of time (auto_update.first_repair): the step does not start
        # the same repair again, and configures what it needs itself.
        self.migration(HANDOVER, WORKS)
        with mock.patch.dict(os.environ, {auto_update.NO_REPAIR_ENV: "1"}):
            self.assertEqual(EXIT_OK, self.offline(), self.engine_output + self.output)
        cli.repair_unfinished.assert_not_called()
        self.assertEqual([HANDOVER], self.ran())

    def test_offline_with_nothing_else_left(self) -> None:
        self.migration(HANDOVER, WORKS)
        self.assertEqual(EXIT_OK, self.offline(), self.engine_output + self.output)
        self.assertEqual(TARGET, self.version)
        self.assertIsNone(self.offer())
        self.assertIn(f"now on version {TARGET}", self.engine_output)

    def test_offline_with_only_the_other_editions_left(self) -> None:
        # M3 of plan 4b's Task 5: a migration for Xfce beside the step changes nothing on Cinnamon. It is recorded along
        # with the step, and the version rises as with nothing else left.
        self.migration(FIRST, WORKS, desktops=["xfce"])
        self.migration(HANDOVER, WORKS)
        with mock.patch.dict(os.environ, {"CARAMOS_OTA_DESKTOP": "cinnamon"}):
            self.assertEqual(EXIT_OK, self.offline(), self.engine_output + self.output)
        self.assertEqual([HANDOVER], self.ran())
        self.assertEqual(TARGET, self.version)
        self.assertIsNone(self.offer())
        self.assertIn(f"now on version {TARGET}", self.engine_output)

    def test_offline_and_the_step_waits_or_fails(self) -> None:
        for body, code in ((waits("disk", "/ 740"), EXIT_PENDING), (FAILS, EXIT_ERROR)):
            with self.subTest(code=code):
                shutil.rmtree(self.tmp / "state", ignore_errors=True)
                self.migration(FIRST, WORKS)
                self.migration(HANDOVER, body)
                self.assertEqual(code, self.offline())
                self.assertEqual([HANDOVER], self.ran())
        self.assertEqual(INSTALLED, self.version)

    def test_offline_is_for_the_step_at_a_start(self) -> None:
        self.three()
        self.migration(HANDOVER, WORKS)
        whole = ("--upgrade", "--yes", "--unattended", "--offline")
        for left_out in ("--upgrade", "--yes", "--unattended"):
            with self.subTest(left_out=left_out):
                self.assertEqual(EXIT_ERROR, self.offline(*(item for item in whole if item != left_out)))
        for more in ("--dry-run", "--check"):
            with self.subTest(more=more):
                self.assertEqual(EXIT_ERROR, self.offline(*whole, more))
        cli.acquire_lock.assert_not_called()
        # Without the step in the plan.
        shutil.rmtree(self.migrations / HANDOVER)
        self.assertEqual(EXIT_ERROR, self.offline())
        self.assertEqual([], self.ran())
        self.assertNotIn("--offline", cli.build_parser().format_help())

    def window(self) -> tuple[str, list[str]]:
        """Update in the Update Center of this version: how the update ended for it, and its command."""

        commands = []

        def pkexec(command, **_options):
            commands.append(command)
            code = self.engine(*command[2:])
            return mock.Mock(stdout=iter(self.engine_output.splitlines(True)), wait=mock.Mock(return_value=code))

        # The window's own subprocess module: the engine here needs the real one for dpkg.
        stand_in = types.SimpleNamespace(Popen=pkexec, PIPE=subprocess.PIPE, STDOUT=subprocess.STDOUT,
                                         TimeoutExpired=subprocess.TimeoutExpired)
        with mock.patch.object(app, "subprocess", stand_in):
            outcome, _detail = app.run_upgrade_stream(lambda _line: None)
        return outcome, commands[0]

    def test_the_window_of_this_version_hears_that_a_part_waits(self) -> None:
        self.three(second=waits("disk"))
        outcome, command = self.window()
        self.assertEqual(app.PENDING, outcome)
        self.assertEqual(["pkexec", "/usr/bin/caramos-ota", "--upgrade", "--yes", "--knows-pending"], command)
        # The engine after the self-update is told the same, and answers the same.
        restart = cli.self_update_ota_if_needed.call_args.kwargs["reexec_args"]
        self.assertEqual(["caramos-ota", "--upgrade", "--yes", "--skip-self-update", "--knows-pending"], restart)
        os.environ[cli.PARENT_ENV] = TOOL_VERSION
        self.assertEqual(EXIT_PENDING, self.engine(*restart[1:]))
        # Only who passed it gets it passed on.
        for arguments in (["--upgrade", "--yes"], ["--upgrade", "--yes", "--unattended"]):
            self.engine(*arguments)
            self.assertNotIn("--knows-pending", cli.self_update_ota_if_needed.call_args.kwargs["reexec_args"])
        self.assertNotIn("--knows-pending", cli.build_parser().format_help())

    def test_the_engine_tells_the_one_it_starts(self) -> None:
        # The self-update restarts into the new engine with CARAMOS_OTA_PARENT: the new one knows that 11 is heard.
        seen = []
        with mock.patch.object(cli, "installed_version", side_effect=["1.6.0-0caramos1", "1.7.0-0caramos1"]), \
                mock.patch.object(cli, "self_update_gate", return_value=("1.7.0-0caramos1", True, "")), \
                mock.patch.object(cli, "ota_on_hold", return_value=False), mock.patch.object(cli, "gate"), \
                mock.patch.object(cli, "finish_interrupted_dpkg"), \
                mock.patch.object(cli, "finishing_before_stopping", return_value=contextlib.nullcontext()), \
                mock.patch.object(cli, "install_ota", return_value=""), mock.patch.object(cli, "log_info"), \
                mock.patch.object(cli, "update_installed_app_center"), \
                mock.patch.object(cli.os, "execv", side_effect=lambda path, argv: seen.append(
                    (path, argv, os.environ.get(cli.PARENT_ENV)))), \
                contextlib.redirect_stdout(io.StringIO()):
            REAL_SELF_UPDATE(skip_self_update=False,
                             reexec_args=["caramos-ota", "--upgrade", "--skip-self-update"])
        self.assertEqual([("/usr/bin/caramos-ota", ["caramos-ota", "--upgrade", "--skip-self-update"], TOOL_VERSION)],
                         seen)

    def test_finished_steps_leave_the_offer(self) -> None:
        self.three(second=waits("disk"))
        self.assertEqual(EXIT_PENDING, self.engine("--upgrade", "--yes", "--knows-pending"))
        self.assertEqual([FIRST, THIRD], self.done())
        self.assertEqual([SECOND], self.offer())
        # The next run offers and runs only what is left.
        self.three()
        self.ran()
        self.assertEqual(EXIT_OK, self.engine("--upgrade", "--yes"))
        self.assertEqual([SECOND], self.ran())
        self.assertIsNone(self.offer())
        self.assertEqual(TARGET, self.version)

    def test_an_earlier_failure_is_settled(self) -> None:
        # The automatic try failed at the update's one step; at "Update now" the step waits for room.
        self.migration(FIRST, FAILS)
        self.assertEqual(EXIT_ERROR, self.engine("--upgrade", "--yes", "--unattended"))
        failed_update = json.loads(ota_state.STATE_FILE.read_text(encoding="utf-8"))["available_update"]
        earlier = "2026-12-23T08:00:00+07:00"
        failure = {"schema": 1, "id": "20261223080000-abcd1234", "outcome": auto_update.FAILED, "exit_code": 1,
                   "started_at": earlier, "finished_at": earlier, "from_version": INSTALLED, "to_version": TARGET,
                   "restart": False, "update": failed_update, "update_key": auto_update.update_key(failed_update),
                   "output": "Error: Migration update failed.\n"}
        auto_update.write_result(failure, self.tmp / "auto-update.json")
        auto_update.record(auto_update.FAILED, failed_update)
        self.errors.clear()

        self.migration(FIRST, waits("disk"))
        self.assertEqual(EXIT_PENDING, self.engine("--upgrade", "--yes", "--knows-pending"))

        state = ota_state.load_state()
        offered = state["available_update"]
        # The login opens no failure page,
        with mock.patch.object(auto_update, "RESULT_FILE", self.tmp / "auto-update.json"), \
                mock.patch.object(notifier, "read_state", side_effect=ota_state.load_state), \
                mock.patch.object(notifier, "load_seen", return_value={}), \
                mock.patch.object(notifier, "mark", return_value=True), \
                mock.patch.object(notifier, "enabled", return_value=True):
            self.assertIsNone(notifier.at_login())
            self.assertNotEqual(auto_update.FAILED_BEFORE, notifier.waiting_reason(offered, state))
        # and the automatic updates try the rest again: the failure no longer holds them.
        checks = {"live_session": False, "overlay_root": False, "ota_busy": False, "apt_busy": False,
                  "metered": False, "battery_low": False, "low_disk": []}
        with mock.patch.multiple(auto_update, **{name: mock.Mock(return_value=value)
                                                 for name, value in checks.items()}):
            self.assertIsNone(auto_update.skip_reason(offered, types.SimpleNamespace(migrations=[]), state))
        self.assertEqual((auto_update.SKIPPED, auto_update.DISK, auto_update.update_key(offered)),
                         tuple(state[auto_update.STATUS_KEY][key] for key in ("outcome", "reason", "update")))


if __name__ == "__main__":
    unittest.main()
