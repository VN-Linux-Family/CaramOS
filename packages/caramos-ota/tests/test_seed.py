"""Seeding the migration ledger on a system built from packages (caramos_ota_update.seed, design 4.1.2).

A system built from the 1.7 packages has neither a ledger nor /etc/caramos-release. caramos-settings-common's postinst
calls `caramos-package-helper seed`, which writes a ledger with every timestamp migration marked "superseded by
package" and a record that it was seeded, then /etc/caramos-release. The ledger comes first, so a seed cut between the
two writes is finished by running the postinst again.
"""

from __future__ import annotations

import contextlib
import dataclasses
import errno
import io
import json
import os
import re
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update import seed
from caramos_ota_update.ledger import applied_ids, load_ledger
from caramos_ota_update.registry import discover_migrations, resolve_plan
from caramos_ota_update.seed import SEED_SOURCE, SeedPathError, is_seeded, seed_ledger
from caramos_ota_update.version_metadata import caramos_release_content
from computer_1x import on_noble as setUpModule  # noqa: F401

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

    def test_ledger_durable_before_release_file(self) -> None:
        # A power cut must never leave the release file on disk without the ledger: the ledger file is synced, renamed,
        # its folder synced, and only then is the release file renamed into place, its folder synced last.
        calls: list[tuple[str, Path]] = []
        real_replace, real_fsync = os.replace, os.fsync

        def recording_replace(source: object, target: object) -> None:
            calls.append(("rename", Path(os.path.realpath(target))))
            real_replace(source, target)

        def recording_fsync(fd: int) -> None:
            calls.append(("fsync", Path(os.readlink(f"/proc/self/fd/{fd}"))))
            real_fsync(fd)

        with mock.patch("os.replace", side_effect=recording_replace), mock.patch("os.fsync", side_effect=recording_fsync):
            self.assertEqual("seeded", self.seed())
        ledger = Path(os.path.realpath(self.ledger_path))
        release = Path(os.path.realpath(self.release_path))
        self.assertEqual(
            [
                ("fsync", ledger.with_name("migrations.json.tmp")),
                ("rename", ledger),
                ("fsync", ledger.parent),
                ("fsync", release.with_name(".caramos-release.caramos-seed")),
                ("rename", release),
                ("fsync", release.parent),
            ],
            calls,
        )

    def test_resume_is_durable(self) -> None:
        self.seed()
        self.release_path.unlink()
        calls: list[str] = []
        real_fsync = os.fsync

        def recording_fsync(fd: int) -> None:
            calls.append(os.readlink(f"/proc/self/fd/{fd}"))
            real_fsync(fd)

        with mock.patch("os.fsync", side_effect=recording_fsync):
            self.assertEqual("resumed", self.seed())
        self.assertEqual(os.path.realpath(self.release_path.parent), calls[-1])

    def test_folder_without_fsync_is_no_failure(self) -> None:
        # FUSE or 9p: fsync of a folder fails with EINVAL; the files are written and renamed all the same.
        real_fsync = os.fsync

        def fsync(fd: int) -> None:
            if os.path.isdir(f"/proc/self/fd/{fd}"):
                raise OSError(errno.EINVAL, os.strerror(errno.EINVAL))
            real_fsync(fd)

        with mock.patch("os.fsync", side_effect=fsync):
            self.assertEqual("seeded", self.seed())
        self.assertTrue(is_seeded(self.ledger()))
        self.assertEqual(caramos_release_content(VERSION), self.release_path.read_text(encoding="utf-8"))
        self.assertEqual(["caramos-release"], os.listdir(self.release_path.parent))

    def test_planted_release_tmp_link_is_not_followed(self) -> None:
        outside = self.outside_folder()
        (outside / "target").write_text("keep\n", encoding="utf-8")
        self.release_path.parent.mkdir(parents=True)
        self.release_path.with_name(".caramos-release.caramos-seed").symlink_to(outside / "target")
        self.assertEqual("seeded", self.seed())
        self.assertEqual(caramos_release_content(VERSION), self.release_path.read_text(encoding="utf-8"))
        self.assertFalse(self.release_path.is_symlink())
        self.assertEqual(["caramos-release"], os.listdir(self.release_path.parent))
        self.assertEqual("keep\n", (outside / "target").read_text(encoding="utf-8"))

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

    def assert_nothing_written(self, *outside: Path) -> None:
        for folder in outside:
            self.assertEqual([], sorted(path.name for path in folder.iterdir()))

    def outside_folder(self) -> Path:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-seed-outside-")
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name)

    def test_refuses_a_symlinked_ledger(self) -> None:
        # A link to a real ledger inside the root, and a dangling one: neither is "no ledger", neither is followed.
        self.ledger_path.parent.mkdir(parents=True)
        real = self.ledger_path.with_name("real.json")
        real.write_text(json.dumps(LEDGER_1_6) + "\n", encoding="utf-8")
        for target in (real, self.root / "nowhere.json"):
            with self.subTest(target=target.name):
                self.ledger_path.symlink_to(target)
                with self.assertRaisesRegex(SeedPathError, "symlink"):
                    self.seed()
                self.assertFalse(os.path.lexists(self.release_path))
                self.ledger_path.unlink()
        self.assertEqual(json.dumps(LEDGER_1_6) + "\n", real.read_text(encoding="utf-8"))
        self.assertFalse((self.root / "nowhere.json").exists())

    def test_refuses_a_symlinked_release_file(self) -> None:
        outside = self.outside_folder()
        self.release_path.parent.mkdir(parents=True)
        for target in (outside / "caramos-release", self.root / "etc/real-release"):
            with self.subTest(target=target.name):
                self.release_path.symlink_to(target)
                with self.assertRaisesRegex(SeedPathError, "symlink"):
                    self.seed()
                self.assertFalse(self.ledger_path.exists())
                self.release_path.unlink()
        self.assert_nothing_written(outside)

    def test_refuses_a_ledger_folder_leading_outside(self) -> None:
        outside = self.outside_folder()
        (self.root / "var/lib").mkdir(parents=True)
        (self.root / "var/lib/caramos-ota").symlink_to(outside)
        with self.assertRaisesRegex(SeedPathError, "outside"):
            self.seed()
        self.assert_nothing_written(outside)
        self.assertFalse(self.release_path.exists())

    def test_refuses_an_etc_leading_outside(self) -> None:
        outside = self.outside_folder()
        (self.root / "etc").symlink_to(outside)
        with self.assertRaisesRegex(SeedPathError, "outside"):
            self.seed()
        self.assert_nothing_written(outside)
        self.assertFalse(self.ledger_path.exists())

    def test_refuses_an_upper_folder_leading_outside(self) -> None:
        # A link higher up (var -> outside) counts as well: realpath resolves every folder that exists.
        outside = self.outside_folder()
        (self.root / "var").symlink_to(outside)
        with self.assertRaisesRegex(SeedPathError, "outside"):
            self.seed()
        self.assert_nothing_written(outside)

    def test_symlinked_folder_inside_the_root_is_fine(self) -> None:
        # A link that stays in the root (merged-/usr style) is no escape.
        (self.root / "data/var").mkdir(parents=True)
        (self.root / "var").symlink_to("data/var")
        self.assertEqual("seeded", self.seed())
        self.assertTrue((self.root / "data/var/lib/caramos-ota/migrations.json").is_file())

    def test_a_damaged_ledger_is_a_ledger(self) -> None:
        """It stays as it is and the package goes in: were this an error, the package would stay half-configured and apt
        would fail at every install. The warning names the file."""

        self.ledger_path.parent.mkdir(parents=True)
        twice = json.dumps({"schema": 1, "applied_migrations": [{"id": "x"}, {"id": "x"}]})
        for text in ("", "{not json", "[]", '{"schema": 1}', twice):
            with self.subTest(text=text), contextlib.redirect_stderr(io.StringIO()) as said:
                self.ledger_path.write_text(text, encoding="utf-8")
                self.assertEqual("ledger-exists", self.seed())
                self.assertEqual(text, self.ledger_path.read_text(encoding="utf-8"))
                self.assertFalse(self.release_path.exists())
                self.assertRegex(said.getvalue(), rf"^Warning: .*{re.escape(str(self.ledger_path))}")
                self.assertEqual(1, said.getvalue().count("\n"))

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
        # The plan has a migration added after the seed, whatever it says about packages: the runner decides whether it
        # runs on a seeded system or is only recorded (test_superseded.py).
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
