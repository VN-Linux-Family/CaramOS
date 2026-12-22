"""A migration that says "not yet" (caramos_ota_update.pending; design 4.5 of docs/caramos-1.7-packages): it is not
recorded as done, the steps after it run, the version stays, and the next update runs it again. A failure is still a
failure. The real runner here, over three small migrations and a state folder of their own."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota import auto_update
from caramos_ota import state as ota_state
from caramos_ota.constants import EXIT_ERROR, EXIT_LATER, EXIT_OK, EXIT_PENDING
from caramos_ota_update import cli as update_cli
from caramos_ota_update import ledger, registry
from caramos_ota_update import runner as runner_module
from caramos_ota_update.pending import MigrationPending
from caramos_ota_update.runner import DEADLINE_ENV

INSTALLED = "1.6.0"
TARGET = "1.7.0"
LEGACY_TARGET = "1.6.1"
FIRST = "20270101100000_first"
SECOND = "20270101110000_second"
THIRD = "20270101120000_third"
LEGACY = "v1_6_1"

WORKS = "pass"
FAILS = 'raise RuntimeError("the disk said no")'


def waits(reason: str, detail: str = "") -> str:
    return f"raise MigrationPending({reason!r}, {detail!r})"


class PendingOutcomeTests(unittest.TestCase):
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

    def write_version(self, version: str) -> list[Path]:
        self.version = version
        return []

    def migration(self, migration_id: str, body: str) -> None:
        """A migration that notes that it ran, then does `body`."""

        directory = self.migrations / migration_id
        directory.mkdir(parents=True, exist_ok=True)
        manifest = {"schema": 2, "codename": "noble", "unattended": "anytime"}
        constants = f"DESCRIPTION = {migration_id!r}\n"
        if migration_id == LEGACY:
            manifest = {"schema": 1, "codename": "noble", "version": LEGACY_TARGET, "from_version": INSTALLED}
            constants += f"FROM_VERSION = {INSTALLED!r}\nTO_VERSION = {LEGACY_TARGET!r}\n"
        (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        (directory / "migration.py").write_text(
            "from caramos_ota_update.pending import MigrationPending\n\n"
            f"{constants}\n\n"
            "def run(context):\n"
            f"    with open({str(self.ran_file)!r}, 'a', encoding='utf-8') as ran:\n"
            f"        ran.write({migration_id + chr(10)!r})\n"
            f"    {body}\n", encoding="utf-8")

    def three(self, first: str = WORKS, second: str = WORKS, third: str = WORKS) -> None:
        for migration_id, body in ((FIRST, first), (SECOND, second), (THIRD, third)):
            self.migration(migration_id, body)

    def update(self, target: str = TARGET) -> int:
        """caramos-ota-update to `target`: its exit code; what it printed is in self.output."""

        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = update_cli.main(["--from", self.version, "--to", target, "--lock-fd", "9"])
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


if __name__ == "__main__":
    unittest.main()
