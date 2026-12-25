"""What caramos-ota does on CaramOS 2.0 (resolute): nothing of CaramOS 1.x is offered, run or finished there, on a new
computer, on one that was upgraded from 1.x, and on one that lost its ledger."""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from caramos_ota import auto_update, handover, handover_download, manifest, own_apps, release, series
from caramos_ota.models import ReleaseInfo
from caramos_ota_update import cinnamon_patches, desktop, ledger, registry, seed
from caramos_ota_update.context import MigrationContext
from caramos_ota_update.runner import MigrationRunner

RESOLUTE = series.BY_UBUNTU["resolute"]
BEFORE, TARGET = "2.0.0", "2.0.0.1"
# A computer that was a 1.0.x one first, took one migration as 1.6, and was upgraded without the others.
FROM_1X = {"schema": 1, "applied_migrations": [
    {"id": "v1_0_2", "release": "1.0.2", "applied_at": None, "source": "legacy-version-bootstrap"},
    {"id": "20261203100000_start_menu_search", "applied_at": "2026-12-04T08:00:00+07:00", "source": "timestamp"}]}


class Computer2x(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="caramos-2x-")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.state = self.root / "var/lib/caramos-ota"
        self.state.mkdir(parents=True)
        self.ledger = self.state / "migrations.json"
        for module, name, value in ((series, "here", lambda root=Path("/"): RESOLUTE),
                                    (series, "base", lambda root=Path("/"): RESOLUTE),
                                    (ledger, "MIGRATION_LEDGER_FILE", self.ledger),
                                    (manifest, "PRODUCT_VERSION", TARGET),
                                    (seed, "LEDGER_PATH", str(self.ledger)),
                                    (seed, "HANDOVER_DONE", str(self.root / "handover-done"))):
            self.enterContext(mock.patch.object(module, name, value))

    def write(self, content: dict) -> bytes:
        self.ledger.write_text(json.dumps(content, indent=2), encoding="utf-8")
        return self.ledger.read_bytes()

    def plan(self) -> registry.MigrationPlan:
        return manifest.resolve_update_plan(ReleaseInfo("CaramOS", BEFORE, "resolute", "stable"))


class MigrationTests(Computer2x):
    def test_there_are_migrations_to_leave_out(self) -> None:
        every = registry.discover_migrations()
        self.assertGreater(len(every), 100)
        self.assertEqual({"noble"}, {item.codename for item in every})
        self.assertEqual([], registry.for_this_series(every))

    def test_no_ledger_offers_and_runs_one(self) -> None:
        for name, content in (("new", None), ("from 1.x", FROM_1X), ("lost", None),
                              ("empty", {"schema": 1, "applied_migrations": []})):
            with self.subTest(name):
                self.ledger.unlink(missing_ok=True)
                if name == "new":
                    seed.seed_ledger(root=self.root, product_version=BEFORE, by="caramos-settings-common",
                                     now="2027-01-10T10:00:00+07:00", descriptors=registry.discover_migrations())
                elif content is not None:
                    self.write(content)
                plan = self.plan()
                self.assertEqual(([], TARGET), (plan.migrations, plan.target_version))
                run = MigrationRunner(context=MigrationContext(dry_run=True))
                self.assertEqual([], run.resolve_path(BEFORE, TARGET).migrations)

    def test_the_update_says_only_its_own_notes(self) -> None:
        shown = manifest.parse_manifest(ReleaseInfo("CaramOS", BEFORE, "resolute", "stable"))
        self.assertEqual((TARGET, "resolute"), (shown.release, shown.codename))
        self.assertNotRegex(" ".join(shown.release_notes_vi + shown.release_notes_en), r"\d{14}_")

    def test_its_release_file_is_accepted(self) -> None:
        """Also the one of 1.x, until the packages' postinst has written the new names."""

        found = self.root / "caramos-release"
        for codename, accepted in (("resolute", True), ("noble", True), ("jammy", False)):
            found.write_text(f'NAME="CaramOS"\nVERSION="{BEFORE}"\nUBUNTU_CODENAME="{codename}"\nCHANNEL="stable"\n',
                             encoding="utf-8")
            with self.subTest(codename), mock.patch.object(release, "RELEASE_FILE", found), \
                    contextlib.redirect_stdout(io.StringIO()) as said:
                if accepted:
                    self.assertEqual(codename, release.detect_caramos().codename)
                    continue
                with self.assertRaises(SystemExit):
                    release.detect_caramos()
                self.assertIn("only supports codename 'noble' and 'resolute'", said.getvalue())

    def test_the_ledger_of_an_upgraded_computer_stays_a_true_record(self) -> None:
        before = self.write(FROM_1X)
        self.plan()
        self.assertEqual(before, self.ledger.read_bytes())

    def test_it_runs_on_packages_whatever_the_ledger_says(self) -> None:
        for content in (None, FROM_1X):
            if content:
                self.write(content)
            self.assertTrue(seed.runs_on_packages())
            self.assertTrue(seed.runs_on_packages(content, self.root))
        self.ledger.write_text("{ not json", encoding="utf-8")
        self.assertTrue(seed.runs_on_packages())

    def test_a_new_computer_is_seeded_as_on_1x(self) -> None:
        """caramos-settings-common asks for it on every series. Marked are the migrations of 1.x, though none is
        offered: a caramos-ota that took this computer for a noble one would still find nothing to do."""

        done = seed.seed_ledger(root=self.root, product_version=BEFORE, by="caramos-settings-common",
                                now="2027-01-10T10:00:00+07:00", descriptors=registry.discover_migrations())
        self.assertEqual(seed.SEEDED, done)
        known = ledger.applied_ids(ledger.load_ledger(self.ledger))
        self.assertEqual({item.migration_id for item in registry.discover_migrations() if not item.legacy}, known)
        self.assertIn('UBUNTU_CODENAME="resolute"', (self.root / "etc/caramos-release").read_text(encoding="utf-8"))

    def test_a_superseded_migration_stays_away(self) -> None:
        self.assertTrue(desktop.superseded_here(SimpleNamespace(superseded_by="caramos-settings-common")))

    def test_cinnamons_files_are_the_packages(self) -> None:
        """The migrations' own patches were made for noble's Cinnamon."""

        with mock.patch.object(cinnamon_patches, "restore") as restore, \
                mock.patch.object(cinnamon_patches.os, "geteuid", return_value=0), \
                mock.patch.object(cinnamon_patches, "init_log"):
            self.write(FROM_1X)
            self.assertEqual(0, cinnamon_patches.main())
        restore.assert_not_called()


class HandoverTests(Computer2x):
    """The handover from migrations to packages is history on 2.0."""

    def test_it_never_begins(self) -> None:
        (self.state / "handover-begun").write_text('{"schema": 1}', encoding="utf-8")
        with mock.patch.object(handover, "BEGUN", self.state / "handover-begun"):
            self.assertFalse(handover.begun())
        release = self.root / "usr/lib"
        release.mkdir(parents=True)
        (release / "os-release").write_text("UBUNTU_CODENAME=resolute\n", encoding="utf-8")
        with self.assertRaisesRegex(handover.HandoverError, "not based on Ubuntu noble"):
            handover.edition(self.root)

    def test_the_daily_marks_know_its_edition(self) -> None:
        """No autoremove takes the desktop (auto_update.keep_desktop_packages), though there is nothing to hand over."""

        info = self.root / "etc/linuxmint/info"
        info.parent.mkdir(parents=True)
        (self.root / "usr/lib").mkdir(parents=True)
        (self.root / "usr/lib/os-release").write_text("UBUNTU_CODENAME=resolute\n", encoding="utf-8")
        real = handover.edition_here
        for name, edition in (("Cinnamon", "cinnamon"), ("Xfce", "xfce")):
            info.write_text(f'RELEASE=27\nEDITION="{name}"\n', encoding="utf-8")
            whole = {package: ("ii ", BEFORE) for package in (handover.COMMON, handover.BRANDING, "caramos-ota",
                                                              f"caramos-settings-{edition}", f"caramos-desktop-{edition}")}
            automatic = {handover.COMMON, f"caramos-settings-{edition}"}
            with self.subTest(name), mock.patch.object(auto_update, "handover_begun", return_value=False), \
                    mock.patch.object(handover, "edition_here", lambda: real(self.root)), \
                    mock.patch.object(handover, "_states", side_effect=lambda names, root=None: {
                        one: whole[one] for one in names if one in whole}), \
                    mock.patch.object(own_apps, "auto_installed", return_value=automatic), \
                    mock.patch.object(own_apps, "mark_manual", side_effect=set) as mark, \
                    mock.patch.object(auto_update, "log_info"), mock.patch.object(auto_update, "log_warn") as warned:
                auto_update.keep_desktop_packages()
                mark.assert_called_once_with(sorted(automatic))
                warned.assert_not_called()

    def test_no_step_is_in_the_plan(self) -> None:
        self.write(FROM_1X)
        self.assertIsNone(handover.step_in(self.plan()))
        self.assertEqual((None, False), auto_update._handover_step(self.plan()))

    def test_the_step_of_1_7_0_2(self) -> None:
        """20270105100000_hand_over_to_packages. A new 2.0 is made from packages: its ledger has the step as done by
        them, and none is offered or run. A computer that comes from 1.7.x went through it: the record stays. One that
        came without it (Mint's own tool, or 1.x before the handover) is not handed over by a 2.0 either: CaramOS's
        packages came with the upgrade."""

        [step] = [item for item in registry.discover_migrations() if item.migration_id.endswith(handover.STEP)]
        self.assertEqual(("20270105100000_hand_over_to_packages", "noble"), (step.migration_id, step.codename))
        self.assertEqual("1.7.0.2", handover.release_of_step(step))
        through = {"schema": 1, "applied_migrations": [
            {"id": step.migration_id, "applied_at": "2027-01-06T08:00:00+07:00", "source": "timestamp"}]}
        for name, content, known in (("new", None, "superseded-by-package"), ("from 1.7.x", through, "timestamp"),
                                     ("without it", FROM_1X, None)):
            with self.subTest(name), mock.patch("caramos_ota_update.handover_step.run") as run:
                self.ledger.unlink(missing_ok=True)
                if content is None:
                    seed.seed_ledger(root=self.root, product_version=BEFORE, by="caramos-settings-common",
                                     now="2027-01-10T10:00:00+07:00", descriptors=registry.discover_migrations())
                else:
                    self.write(content)
                before = self.ledger.read_bytes()
                self.assertEqual([], self.plan().migrations)
                runner = MigrationRunner(context=MigrationContext(dry_run=True))
                with contextlib.redirect_stdout(io.StringIO()):
                    runner.run(current_version=BEFORE, target_version=TARGET)
                run.assert_not_called()
                self.assertEqual(before, self.ledger.read_bytes())
                records = {item["id"]: item["source"] for item in json.loads(before)["applied_migrations"]}
                self.assertEqual(known, records.get(step.migration_id))
                self.assertFalse(handover.begun())
                self.assertTrue(seed.runs_on_packages())

    def test_a_record_that_the_upgrade_left_is_cleared(self) -> None:
        begun = self.state / "handover-begun"
        begun.write_text('{"schema": 1}', encoding="utf-8")
        with mock.patch.object(handover, "BEGUN", begun), \
                mock.patch.object(auto_update, "BOOT_REPAIR", self.state / "boot-repair-begun"), \
                mock.patch.object(handover_download, "forget") as forget:
            self.assertTrue(auto_update.finish_ended_handover())
            self.assertFalse(os.path.lexists(begun))
            self.assertFalse(auto_update.finish_ended_handover())
        forget.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
