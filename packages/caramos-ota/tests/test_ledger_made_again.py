"""A computer whose /var/lib/caramos-ota was deleted updates again, and no step runs a second time.

Without the ledger caramos-ota cannot see which timestamp steps ran, and it refused every later check with exit code 6,
for ever. The version of CaramOS (/etc/caramos-release) tells it: it rises only when every step up to it is done, so on
1.6.0 or newer every step that came with that release or an earlier one ran. Older computers are still refused.
"""

from __future__ import annotations

import dataclasses
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from caramos_ota import handover
from caramos_ota_update import ledger as ledger_module
from caramos_ota_update.ledger import MigrationLedgerError, applied_ids, bootstrap_ledger, load_ledger
from caramos_ota_update.registry import discover_migrations, resolve_plan
from caramos_ota_update.seed import HANDOVER_DONE, SEED_SOURCE, is_seeded, runs_on_packages

CATALOG = discover_migrations()
IDS = {item.migration_id for item in CATALOG}
HANDOVER = {migration_id for migration_id in IDS if migration_id.endswith(handover.STEP)}
BUILT = 1_766_500_000


class MadeAgainTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-again-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "var/lib/caramos-ota/migrations.json"
        self.units = self.root / "var/lib/caramos/units-switched-off"
        patcher = mock.patch.object(ledger_module, "UNITS_SWITCHED_OFF", self.units, create=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        # The marker that the handover of a 1.x computer writes last.
        self.handed_over = self.root / HANDOVER_DONE
        patcher = mock.patch.object(ledger_module, "HANDED_OVER", self.handed_over, create=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def built_from_packages(self, last: str = "# done") -> None:
        self.units.parent.mkdir(parents=True)
        self.units.write_text(f"kerneloops.service\n{last}\n", encoding="utf-8")
        os.utime(self.units, (BUILT, BUILT))

    def test_nothing_runs_again(self) -> None:
        for version in ("1.6.0", "1.6.0.1", "1.7.0"):
            with self.subTest(version=version):
                self.path.unlink(missing_ok=True)
                made = bootstrap_ledger(version, CATALOG, path=self.path)
                self.assertEqual(IDS - HANDOVER, applied_ids(made))
                plan = resolve_plan(version, applied_ids=applied_ids(made), target_version="1.7.1",
                                    descriptors=CATALOG)
                # The handover alone: this computer still has it before it.
                self.assertEqual(HANDOVER, {item.migration_id for item in plan.migrations})
                self.assertEqual(made, load_ledger(self.path))
                # Made again once: the next check reads it.
                self.assertEqual(made, bootstrap_ledger(version, CATALOG, path=self.path))

    def test_the_handover_does_not_come_back_where_it_was_done(self) -> None:
        """Without it the plan of a computer that runs on the packages would hold the handover once more."""

        self.handed_over.parent.mkdir(parents=True)
        self.handed_over.write_text("{}", encoding="utf-8")
        made = bootstrap_ledger("1.7.0.2", CATALOG, path=self.path)
        self.assertEqual(IDS, applied_ids(made))
        self.assertFalse(is_seeded(made))   # it came from 1.x: the marker says that it runs on the packages
        self.assertTrue(runs_on_packages(made, self.root))

    def test_a_step_of_a_later_release_still_runs(self) -> None:
        later = dataclasses.replace(next(item for item in CATALOG if not item.legacy),
                                    migration_id=f"20270101100000{handover.STEP}")
        made = bootstrap_ledger("1.7.0", [*CATALOG, later], path=self.path)
        self.assertNotIn(later.migration_id, applied_ids(made))

    def test_a_1x_computer_stays_one(self) -> None:
        made = bootstrap_ledger("1.7.0", CATALOG, path=self.path)
        self.assertFalse(is_seeded(made))
        self.assertFalse(runs_on_packages(made, self.root))
        # The sources are those of the steps: caramos-settings-cinnamon reads from them, at the handover, which login
        # entries a person deleted (40-session.preinst).
        sources = {record["id"]: record["source"] for record in made["applied_migrations"]}
        for item in CATALOG:
            if not item.legacy and item.migration_id not in HANDOVER:
                self.assertEqual(item.source, sources[item.migration_id])

    def test_a_computer_built_from_packages_stays_one(self) -> None:
        self.built_from_packages()
        made = bootstrap_ledger("1.7.0", CATALOG, path=self.path)
        self.assertTrue(is_seeded(made))
        self.assertTrue(all(record["source"] == SEED_SOURCE for record in made["applied_migrations"]))
        self.assertEqual({item.migration_id for item in CATALOG if not item.legacy}, applied_ids(made))
        # When it was built, not now: that time tells an account's old home from a new one (caramos_user_steps).
        self.assertEqual(BUILT, datetime.fromisoformat(made["seeded"]["at"]).timestamp())

    def test_packages_that_were_being_removed_do_not_count(self) -> None:
        self.built_from_packages(last="# removing")
        self.assertFalse(is_seeded(bootstrap_ledger("1.7.0", CATALOG, path=self.path)))

    def test_an_older_version_is_still_refused(self) -> None:
        for version in ("1.0.16", "1.5.4.12"):
            with self.subTest(version=version), self.assertRaises(MigrationLedgerError):
                bootstrap_ledger(version, CATALOG, path=self.path)
            self.assertFalse(self.path.exists())

    def test_a_damaged_ledger_is_not_replaced(self) -> None:
        self.path.parent.mkdir(parents=True)
        self.path.write_text("", encoding="utf-8")
        with self.assertRaises(MigrationLedgerError):
            bootstrap_ledger("1.7.0", CATALOG, path=self.path)
        self.assertEqual("", self.path.read_text(encoding="utf-8"))

    def test_a_dry_run_writes_nothing(self) -> None:
        self.assertEqual(IDS - HANDOVER, applied_ids(bootstrap_ledger("1.7.0", CATALOG, path=self.path, persist=False)))
        self.assertFalse(self.path.exists())

    def test_every_step_belongs_to_a_release(self) -> None:
        """A new step needs a row in ledger.RELEASED_STEPS: (the release that brings it, its 14 digits). Without one it
        would run twice on a computer whose ledger is made again. The handover's own step ends at once when it ran."""

        newest = max(stamp for _release, stamp in ledger_module.RELEASED_STEPS)
        self.assertEqual([], [item.migration_id for item in CATALOG if not item.legacy
                              and item.migration_id[:14] > newest and not item.migration_id.endswith(handover.STEP)])


if __name__ == "__main__":
    unittest.main()
