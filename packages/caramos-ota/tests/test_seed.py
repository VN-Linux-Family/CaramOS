"""Seeding the migration ledger on a system built from packages (caramos_ota_update.seed, design 4.1.2).

A system built from the 1.7 packages has neither a ledger nor /etc/caramos-release. caramos-settings-common's postinst
calls `caramos-package-helper seed`, which writes a ledger with every timestamp migration marked "superseded by
package" and a record that it was seeded, then /etc/caramos-release. The ledger comes first, so a seed cut between the
two writes is finished by running the postinst again.
"""

from __future__ import annotations

import dataclasses
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update import seed
from caramos_ota_update.ledger import applied_ids, load_ledger
from caramos_ota_update.registry import discover_migrations, resolve_plan
from caramos_ota_update.seed import SEED_SOURCE, is_seeded, seed_ledger
from caramos_ota_update.version_metadata import caramos_release_content

VERSION = "1.7.0~test0"
NOW = "2026-12-21T10:00:00+07:00"
BY = "caramos-settings-common"
LEDGER = "var/lib/caramos-ota/migrations.json"
RELEASE = "etc/caramos-release"

# A ledger as caramos-ota 1.6 leaves it: the legacy bootstrap of a 1.0.x install, then timestamp migrations it ran.
LEDGER_1_6 = {
    "schema": 1,
    "applied_migrations": [
        {"id": "v1_0_2", "release": "1.0.2", "applied_at": None, "source": "legacy-version-bootstrap"},
        {"id": "20261203100000_start_menu_search", "applied_at": "2026-12-04T08:00:00+07:00", "source": "timestamp"},
    ],
}

DESCRIPTORS = discover_migrations()


class SeedTestCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-seed-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ledger_path = self.root / LEDGER
        self.release_path = self.root / RELEASE

    def seed(self, descriptors: list | None = None) -> str:
        return seed_ledger(
            root=self.root,
            product_version=VERSION,
            descriptors=DESCRIPTORS if descriptors is None else descriptors,
            by=BY,
            now=NOW,
        )

    def ledger(self) -> dict:
        return json.loads(self.ledger_path.read_text(encoding="utf-8"))


class SeedTests(SeedTestCase):
    def test_seeds_every_timestamp_migration(self) -> None:
        self.assertEqual("seeded", self.seed())
        ledger = self.ledger()
        timestamps = sorted(item.migration_id for item in DESCRIPTORS if not item.legacy)
        legacy = {item.migration_id for item in DESCRIPTORS if item.legacy}
        self.assertTrue(timestamps and legacy, "the real registry has both kinds")
        records = ledger["applied_migrations"]
        self.assertEqual(timestamps, [record["id"] for record in records])
        for record in records:
            self.assertEqual({"id": record["id"], "applied_at": NOW, "source": SEED_SOURCE}, record)
        self.assertEqual("superseded-by-package", SEED_SOURCE)
        self.assertFalse(legacy & applied_ids(ledger))
        self.assertEqual(1, ledger["schema"])
        self.assertTrue(is_seeded(ledger))
        self.assertEqual({"at": NOW, "by": BY, "version": VERSION}, ledger["seeded"])

    def test_writes_release_file(self) -> None:
        self.seed()
        self.assertEqual(caramos_release_content(VERSION), self.release_path.read_text(encoding="utf-8"))
        self.assertEqual(0o644, stat.S_IMODE(self.release_path.stat().st_mode))
        self.assertEqual(0o644, stat.S_IMODE(self.ledger_path.stat().st_mode))
        # Nothing else: no temporary file left next to either.
        self.assertEqual(["caramos-release"], sorted(path.name for path in self.release_path.parent.iterdir()))
        self.assertEqual(["migrations.json"], sorted(path.name for path in self.ledger_path.parent.iterdir()))

    def test_release_file_mode_ignores_umask(self) -> None:
        old = os.umask(0o077)
        try:
            self.seed()
        finally:
            os.umask(old)
        self.assertEqual(0o644, stat.S_IMODE(self.release_path.stat().st_mode))

    def test_ledger_written_before_release_file(self) -> None:
        targets: list[Path] = []
        real_replace = os.replace

        def recording(source: object, target: object) -> None:
            targets.append(Path(target))
            real_replace(source, target)

        with mock.patch("os.replace", side_effect=recording):
            self.seed()
        self.assertEqual([self.ledger_path, self.release_path], targets)

    def test_cut_after_ledger_resumes(self) -> None:
        real_replace = os.replace

        def cut_at_release(source: object, target: object) -> None:
            if Path(target) == self.release_path:
                raise OSError("power cut")
            real_replace(source, target)

        with mock.patch("os.replace", side_effect=cut_at_release):
            with self.assertRaises(OSError):
                self.seed()
        self.assertTrue(is_seeded(self.ledger()))
        self.assertFalse(self.release_path.exists())
        seeded = self.ledger_path.read_bytes()

        self.assertEqual("resumed", self.seed())
        self.assertEqual(caramos_release_content(VERSION), self.release_path.read_text(encoding="utf-8"))
        self.assertEqual(0o644, stat.S_IMODE(self.release_path.stat().st_mode))
        self.assertEqual(seeded, self.ledger_path.read_bytes())
        self.assertEqual(["caramos-release"], sorted(path.name for path in self.release_path.parent.iterdir()))
        # Once both files are there, a third run changes nothing.
        self.assertEqual("ledger-exists", self.seed())

    def test_second_seed_changes_nothing(self) -> None:
        self.seed()
        ledger = self.ledger_path.read_bytes()
        release = self.release_path.read_bytes()
        self.assertEqual("ledger-exists", self.seed())
        self.assertEqual(ledger, self.ledger_path.read_bytes())
        self.assertEqual(release, self.release_path.read_bytes())

    def test_seed_skips_existing_ledger(self) -> None:
        # TC-MS-13: a machine updated from 1.6 keeps its ledger as it is, and gets no release file from the seed.
        self.ledger_path.parent.mkdir(parents=True)
        self.ledger_path.write_text(json.dumps(LEDGER_1_6, indent=2) + "\n", encoding="utf-8")
        before = self.ledger_path.read_bytes()
        self.assertEqual("ledger-exists", self.seed())
        self.assertEqual(before, self.ledger_path.read_bytes())
        self.assertFalse(self.release_path.exists())

    def test_seed_skips_existing_ledger_with_release_file(self) -> None:
        self.ledger_path.parent.mkdir(parents=True)
        self.ledger_path.write_text(json.dumps(LEDGER_1_6) + "\n", encoding="utf-8")
        self.release_path.parent.mkdir(parents=True)
        self.release_path.write_text(caramos_release_content("1.6.0"), encoding="utf-8")
        before = (self.ledger_path.read_bytes(), self.release_path.read_bytes())
        self.assertEqual("ledger-exists", self.seed())
        self.assertEqual(before, (self.ledger_path.read_bytes(), self.release_path.read_bytes()))

    def test_seed_skips_existing_release_file(self) -> None:
        # A 1.0.x machine: a release file and no ledger. caramos-ota's own legacy bootstrap handles it; a seed would
        # mark migrations it never ran as done.
        self.release_path.parent.mkdir(parents=True)
        self.release_path.write_text(caramos_release_content("1.0.11"), encoding="utf-8")
        before = self.release_path.read_bytes()
        self.assertEqual("release-file-exists", self.seed())
        self.assertEqual(before, self.release_path.read_bytes())
        self.assertFalse(self.ledger_path.exists())
        self.assertFalse(self.ledger_path.parent.exists())

    def test_unreadable_ledger_is_an_error(self) -> None:
        self.ledger_path.parent.mkdir(parents=True)
        self.ledger_path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(RuntimeError):
            self.seed()
        self.assertEqual("{not json", self.ledger_path.read_text(encoding="utf-8"))
        self.assertFalse(self.release_path.exists())

    def test_seeded_ledger_loads(self) -> None:
        self.seed()
        ledger = load_ledger(self.ledger_path)
        self.assertIsNotNone(ledger)
        assert ledger is not None
        self.assertTrue(is_seeded(ledger))

    def test_seeded_plan_is_empty(self) -> None:
        self.seed()
        ledger = load_ledger(self.ledger_path)
        assert ledger is not None
        plan = resolve_plan(VERSION, applied_ids=applied_ids(ledger), target_version=VERSION, descriptors=DESCRIPTORS)
        self.assertEqual([], [item.migration_id for item in plan.migrations if not item.legacy])

    def test_new_migration_after_seed_is_pending(self) -> None:
        # Today's behaviour, until the runner honours "superseded by package" (design 4.5): a migration added after the
        # seed (a merge from main) still runs on a seeded system.
        self.seed()
        ledger = load_ledger(self.ledger_path)
        assert ledger is not None
        template = next(item for item in DESCRIPTORS if not item.legacy)
        added = dataclasses.replace(template, migration_id="29991231000000_added_after_seed")
        plan = resolve_plan(
            VERSION, applied_ids=applied_ids(ledger), target_version=VERSION, descriptors=[*DESCRIPTORS, added]
        )
        self.assertEqual(["29991231000000_added_after_seed"], [item.migration_id for item in plan.migrations])


class IsSeededTests(unittest.TestCase):
    def test_is_seeded(self) -> None:
        self.assertTrue(is_seeded({"schema": 1, "applied_migrations": [], "seeded": {"at": NOW}}))
        self.assertFalse(is_seeded(LEDGER_1_6))
        self.assertFalse(is_seeded({"schema": 1, "applied_migrations": [], "seeded": True}))
        self.assertFalse(is_seeded({"schema": 1, "applied_migrations": [], "seeded": None}))

    def test_module_paths(self) -> None:
        self.assertEqual(Path(LEDGER), seed.LEDGER_PATH)
        self.assertEqual(Path(RELEASE), seed.RELEASE_PATH)


if __name__ == "__main__":
    unittest.main()
