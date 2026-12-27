"""Migrations whose change a CaramOS package carries too ("superseded_by_package"; design 4.5 of
docs/caramos-1.7-packages): they do not run on a computer that runs on packages, whose ledger was seeded or whose
handover is done, and run everywhere else, also while the handover waits. The real registry, runner, CLI and checks
here, over small migrations and a computer of their own."""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from caramos_ota import apt, auto_update, manifest
from caramos_ota import state as ota_state
from caramos_ota.constants import EXIT_LATER, EXIT_OK, EXIT_PENDING
from caramos_ota.models import ReleaseInfo
from caramos_ota_notifier import state as notifier_state
from caramos_ota_update import cli as update_cli
from caramos_ota_update import desktop, ledger, registry, seed
from caramos_ota_update import runner as runner_module
from caramos_ota_update.registry import ANYTIME, NOBODY_LOGGED_IN, MigrationDescriptor, MigrationRegistryError
from caramos_ota_update.runner import DEADLINE_ENV
from computer_1x import on_noble as setUpModule  # noqa: F401

# The newest migration that the packages of 1.7.0 already carry, marked or not: a system built from them has it, and
# all before it, in its seed. Every newer migration must have the field.
SEEDED_UP_TO = "20261220120000_lunar_mark_orange"
# How many timestamp migrations have no field. It also finds one written before SEEDED_UP_TO and added later: its id is
# old, but no seed has it, so without the field it would run on systems built from packages.
WITHOUT_THE_FIELD = 99
# Each pull request that merges main into caramos-1.7-packages raises both, to main's newest migration and by the
# number of main's new ones, until 1.7.0 is released. After that neither moves.

# The newest migration of CaramOS 1.5.4.12, and those that computers with it still have to run. The first two have an older
# id than the newest one: they were written before it and came with CaramOS Looks in 1.6.0.
NEWEST_OF_1_5_4_12 = "20261215140000_hide_software_manager"
AFTER_1_5_4_12 = [
    "20261210100000_boot_screen_khe",
    "20261211160000_look_extension_for_everyone",
    "20261215150000_cinnamon_no_firmware_refresh",
    "20261215210000_lighten_cinnamon_session",
    "20261215220000_bluetooth_waits_flameshot_dbus",
    "20261216100000_invite_to_new_look",
    "20261216100100_start_menu_caramos_first",
    "20261216100200_whisker_caramos_first",
    "20261218100000_app_center_desktop_icon",
    "20261220120000_lunar_mark_orange",
]

FIELD = "superseded_by_package"
PACKAGE = "caramos-settings-cinnamon"
INSTALLED = "1.7.0"
TARGET = "1.7.0.1"
NOW = "2027-01-01T10:00:00+07:00"
BEFORE = "20270101100000_before_the_packages"
HANDOVER = "20270102100000_handover"
MARKED = "20270103100000_marked"
EVERYWHERE = "20270104100000_everywhere"
LEGACY = "v1_0_2"

WORKS = "pass"


def without_the_field(catalog: list[MigrationDescriptor], newest_seeded: str = "") -> list[str]:
    """The timestamp migrations that do not say whether a package has their change: those after this one, or all."""

    return [item.migration_id for item in catalog
            if not item.legacy and item.migration_id > newest_seeded
            and FIELD not in json.loads(Path(item.source).read_text(encoding="utf-8"))]


class SupersededTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.migrations = self.root / "migrations"
        self.ran_file = self.root / "ran"
        self.ledger_file = self.root / seed.LEDGER_PATH
        self.marker = self.root / seed.HANDOVER_DONE
        self.version = INSTALLED
        self.log: list[str] = []
        for patcher in (
            mock.patch.object(ota_state, "STATE_DIR", self.root / "state"),
            mock.patch.object(ota_state, "STATE_FILE", self.root / "state/state.json"),
            # One ledger under three names, as on a computer: the runner's, and what the seed and runs_on_packages read
            # below a root (an absolute path stays as it is there).
            mock.patch.object(ledger, "MIGRATION_LEDGER_FILE", self.ledger_file),
            mock.patch.object(seed, "LEDGER_PATH", self.ledger_file),
            mock.patch.object(seed, "HANDOVER_DONE", self.marker),
            mock.patch.object(runner_module, "discover_migrations", side_effect=self.catalog),
            mock.patch.object(runner_module, "log_info", side_effect=self.log.append),
            mock.patch("caramos_ota_update.context.write_version_metadata", side_effect=self.write_version),
            mock.patch.object(update_cli, "_current_release_values", return_value={}),
            mock.patch.object(update_cli, "init_log"),
            mock.patch.object(update_cli, "acquire_lock"),
            mock.patch.dict(os.environ, {"CARAMOS_OTA_DESKTOP": "cinnamon", DEADLINE_ENV: ""}),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def catalog(self) -> list[MigrationDescriptor]:
        return registry.discover_migrations(self.migrations)

    def write_version(self, version: str, *, dry_run: bool = False) -> list[Path]:
        self.version = version
        return []

    def migration(self, migration_id: str, body: str = WORKS, **fields) -> None:
        """A migration that notes that it ran, then does `body`; `fields` go into its manifest."""

        directory = self.migrations / migration_id
        directory.mkdir(parents=True, exist_ok=True)
        values = {"schema": 2, "codename": "noble", "unattended": ANYTIME, "title": migration_id, **fields}
        (directory / "manifest.json").write_text(json.dumps(values), encoding="utf-8")
        (directory / "migration.py").write_text(
            "from pathlib import Path\n\n"
            "from caramos_ota_update.pending import MigrationPending\n\n"
            f"DESCRIPTION = {migration_id!r}\n\n\n"
            "def run(context):\n"
            f"    with open({str(self.ran_file)!r}, 'a', encoding='utf-8') as ran:\n"
            f"        ran.write({migration_id + chr(10)!r})\n"
            f"    {body}\n", encoding="utf-8")

    def marked(self, **fields) -> None:
        """The migration that a package has too, written after the computer got its ledger."""

        self.migration(MARKED, **{FIELD: PACKAGE, **fields})

    def a_1x_computer(self) -> None:
        """Every migration there is so far ran on it."""

        ledger.save_ledger({"schema": 1, "applied_migrations": [
            {"id": item.migration_id, "applied_at": NOW, "source": item.source} for item in self.catalog()]})

    def handed_over(self) -> None:
        self.a_1x_computer()
        self.write_marker()

    def built_from_packages(self) -> None:
        self.assertEqual(seed.SEEDED, seed.seed_ledger(
            root=self.root, product_version=INSTALLED, descriptors=self.catalog(), by="caramos-settings-common",
            now=NOW))

    def write_marker(self) -> None:
        self.marker.parent.mkdir(parents=True, exist_ok=True)
        self.marker.touch()

    def update(self, target: str = TARGET) -> int:
        """caramos-ota-update to `target`: its exit code."""

        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            return update_cli.main(["--from", self.version, "--to", target, "--lock-fd", "9"])

    def ran(self) -> list[str]:
        return self.ran_file.read_text(encoding="utf-8").split() if self.ran_file.exists() else []

    def sources(self) -> dict[str, str]:
        """The migrations in the ledger, and what each record says it comes from."""

        records = json.loads(self.ledger_file.read_text(encoding="utf-8"))["applied_migrations"]
        return {record["id"]: record["source"] for record in records}

    def own_source(self, migration_id: str) -> str:
        return str(self.migrations / migration_id / "manifest.json")


class RunnerTests(SupersededTestCase):
    def assert_skipped(self) -> None:
        self.assertEqual(EXIT_OK, self.update())
        self.assertEqual([], self.ran())
        self.assertEqual("superseded-by-package", self.sources()[MARKED])
        self.assertEqual(TARGET, self.version)
        self.assertEqual([f"Skipping migration {MARKED}: {PACKAGE} does it"], self.log)
        transaction = ota_state.load_state()["transactions"][-1]
        self.assertEqual(("success", [MARKED]), (transaction["status"], transaction["completed_migrations"]))
        # Remembered: the next update has nothing left to do.
        self.assertEqual(EXIT_OK, self.update())
        self.assertEqual(1, len(ota_state.load_state()["transactions"]))

    def test_a_package_built_machine_skips_it_and_remembers(self) -> None:
        self.migration(BEFORE)
        self.built_from_packages()
        self.marked()
        self.assert_skipped()

    def test_a_handed_over_machine_skips_it(self) -> None:
        self.migration(BEFORE)
        self.handed_over()
        self.marked()
        self.assert_skipped()

    def test_a_1x_machine_runs_it(self) -> None:
        self.migration(BEFORE)
        self.a_1x_computer()
        self.marked()
        self.migration(EVERYWHERE, **{FIELD: None})
        self.assertEqual(EXIT_OK, self.update())
        self.assertEqual([MARKED, EVERYWHERE], self.ran())
        self.assertEqual(self.own_source(MARKED), self.sources()[MARKED])
        self.assertEqual(TARGET, self.version)

    def test_it_runs_while_the_handover_waits(self) -> None:
        self.migration(BEFORE)
        self.a_1x_computer()
        self.migration(HANDOVER, 'raise MigrationPending("rollout")', **{FIELD: None})
        self.marked()
        self.assertEqual(EXIT_PENDING, self.update())
        self.assertEqual([HANDOVER, MARKED], self.ran())
        self.assertEqual(self.own_source(MARKED), self.sources()[MARKED])
        self.assertNotIn(HANDOVER, self.sources())
        self.assertEqual(INSTALLED, self.version)

    def test_a_handover_in_the_same_update_counts(self) -> None:
        # The packages have the change as soon as the step before this one has installed them.
        self.migration(BEFORE)
        self.a_1x_computer()
        self.marker.parent.mkdir(parents=True)
        self.migration(HANDOVER, f"Path({str(self.marker)!r}).touch()", **{FIELD: None})
        self.marked()
        self.assertEqual(EXIT_OK, self.update())
        self.assertEqual([HANDOVER], self.ran())
        self.assertEqual(self.own_source(HANDOVER), self.sources()[HANDOVER])
        self.assertEqual("superseded-by-package", self.sources()[MARKED])

    def test_it_is_recorded_past_the_start_limit_too(self) -> None:
        # Like the other edition's migrations: there is nothing to run, so nothing to leave for the next start.
        self.migration(BEFORE)
        self.built_from_packages()
        self.marked()
        self.migration(EVERYWHERE, **{FIELD: None})
        with mock.patch.dict(os.environ, {DEADLINE_ENV: "1"}), mock.patch("caramos_ota_update.boot_guard.BootGuard"):
            self.assertEqual(EXIT_LATER, self.update())
        self.assertEqual([], self.ran())
        self.assertEqual("superseded-by-package", self.sources()[MARKED])
        self.assertNotIn(EVERYWHERE, self.sources())

    def test_a_1x_machine_leaves_it_past_the_start_limit(self) -> None:
        self.migration(BEFORE)
        self.a_1x_computer()
        self.marked()
        with mock.patch.dict(os.environ, {DEADLINE_ENV: "1"}), mock.patch("caramos_ota_update.boot_guard.BootGuard"):
            self.assertEqual(EXIT_LATER, self.update())
        self.assertEqual([], self.ran())
        self.assertNotIn(MARKED, self.sources())

    def test_null_runs_everywhere(self) -> None:
        for machine in (self.a_1x_computer, self.handed_over, self.built_from_packages):
            with self.subTest(machine=machine.__name__):
                shutil.rmtree(self.migrations, ignore_errors=True)
                for path in (self.ledger_file, self.marker, self.ran_file, self.root / seed.RELEASE_PATH):
                    path.unlink(missing_ok=True)
                self.version = INSTALLED
                self.migration(BEFORE)
                machine()
                self.migration(EVERYWHERE, **{FIELD: None})
                self.assertEqual(EXIT_OK, self.update())
                self.assertEqual([EVERYWHERE], self.ran())
                self.assertEqual(self.own_source(EVERYWHERE), self.sources()[EVERYWHERE])

    def test_a_later_seed_covers_null_ones_too(self) -> None:
        # A new system has nothing to repair.
        self.migration(BEFORE)
        self.marked()
        self.migration(EVERYWHERE, **{FIELD: None})
        self.built_from_packages()
        self.assertEqual(dict.fromkeys((BEFORE, MARKED, EVERYWHERE), "superseded-by-package"), self.sources())
        self.assertEqual(EXIT_OK, self.update())
        self.assertEqual([], self.ran())
        self.assertEqual(TARGET, self.version)


class UpdateTests(SupersededTestCase):
    """The daily check, the Update Center and the automatic update."""

    def setUp(self) -> None:
        super().setUp()
        self.info = ReleaseInfo(name="CaramOS", version=INSTALLED, codename="noble", channel="stable")
        for patcher in (
            mock.patch.object(manifest, "discover_migrations", side_effect=self.catalog),
            mock.patch.object(apt, "log_info"),
            mock.patch.object(notifier_state, "_read_release_info", return_value=self.info),
            mock.patch.object(notifier_state, "read_no_update_status", return_value={}),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.migration(BEFORE)

    def daily_check(self, target: str) -> tuple[list[str], dict | None]:
        """The rows of the daily check, and what it keeps for the Update Center."""

        state = ota_state.load_state()
        with mock.patch.object(manifest, "PRODUCT_VERSION", target):
            _manifest, updates = apt.detect_updates(self.info, state)
        return [update.name for update in updates], state["available_update"]

    def update_center(self, target: str) -> list[str]:
        with mock.patch.object(manifest, "PRODUCT_VERSION", target):
            found, _status = notifier_state.resolve_available_update_now()
        return [package["name"] for package in found["packages"]] if found else []

    def waits_for_desktops(self) -> list[str]:
        """The migrations that an automatic update leaves until nobody is logged in."""

        with mock.patch.object(manifest, "PRODUCT_VERSION", INSTALLED):
            return auto_update.changes_open_desktops(manifest.resolve_update_plan(self.info))

    def test_it_is_no_update_there(self) -> None:
        for machine in (self.built_from_packages, self.handed_over):
            with self.subTest(machine=machine.__name__):
                for path in (self.ledger_file, self.marker, self.root / seed.RELEASE_PATH):
                    path.unlink(missing_ok=True)
                shutil.rmtree(self.migrations / MARKED, ignore_errors=True)
                machine()
                self.marked(unattended=NOBODY_LOGGED_IN, size="Thanh tác vụ (dưới 1 MB)")
                self.assertFalse(desktop.applies_here(self.catalog()[-1]))
                self.assertEqual([], self.waits_for_desktops())
                # Nothing newer but this migration: no update.
                self.assertEqual(([], None), self.daily_check(INSTALLED))
                self.assertEqual([], self.update_center(INSTALLED))
                # A newer version: only its number is the update.
                rows, available = self.daily_check(TARGET)
                self.assertEqual(["CaramOS release metadata"], rows)
                self.assertNotIn("Thanh tác vụ", available["size"])
                self.assertNotIn(MARKED, available["title"] + "".join(available["release_notes_vi"]))
                self.assertEqual(["CaramOS release metadata"], self.update_center(TARGET))

    def test_it_is_an_update_on_a_1x_machine(self) -> None:
        self.a_1x_computer()
        self.marked(unattended=NOBODY_LOGGED_IN)
        self.assertTrue(desktop.applies_here(self.catalog()[-1]))
        self.assertEqual([MARKED], self.waits_for_desktops())
        self.assertEqual([MARKED], self.daily_check(INSTALLED)[0])
        self.assertEqual([MARKED], self.update_center(INSTALLED))

    def test_null_is_an_update_there(self) -> None:
        self.built_from_packages()
        self.migration(EVERYWHERE, **{FIELD: None})
        self.assertEqual([EVERYWHERE], self.daily_check(INSTALLED)[0])
        self.assertEqual([EVERYWHERE], self.update_center(INSTALLED))

    def test_the_edition_still_counts(self) -> None:
        self.a_1x_computer()
        self.marked(desktops=["xfce"])
        self.assertFalse(desktop.applies_here(self.catalog()[-1]))
        self.assertTrue(desktop.applies_here(self.catalog()[-1], "xfce"))

    def test_only_a_marked_migration_asks_about_the_packages(self) -> None:
        with mock.patch.object(seed, "runs_on_packages", return_value=True) as asked:
            self.assertTrue(desktop.applies_here(self.catalog()[0]))
            self.assertTrue(desktop.applies_here(SimpleNamespace(desktops=())), "an old descriptor")
            asked.assert_not_called()
            self.marked()
            self.assertFalse(desktop.applies_here(self.catalog()[-1]))
            asked.assert_called_once()


class ManifestFieldTests(SupersededTestCase):
    def test_the_field_is_checked(self) -> None:
        for value in ("", "firefox", "caramos-", "caramos", "Caramos-Branding", "caramos-branding; rm -rf /",
                      "caramos-branding\n", ["caramos-branding"], 1, True, False):
            with self.subTest(value=value):
                self.migration(MARKED, **{FIELD: value})
                with self.assertRaisesRegex(MigrationRegistryError, FIELD):
                    self.catalog()
        for value, expected in ((PACKAGE, PACKAGE), ("caramos-branding", "caramos-branding"), (None, "")):
            with self.subTest(value=value):
                self.migration(MARKED, **{FIELD: value})
                self.assertEqual([expected], [item.superseded_by for item in self.catalog()])
        self.migration(MARKED)
        self.assertEqual([""], [item.superseded_by for item in self.catalog()], "without the field: every computer")

    def test_a_legacy_migration_cannot_have_it(self) -> None:
        # The legacy ones are frozen, and a seed never has them.
        directory = self.migrations / LEGACY
        directory.mkdir(parents=True)
        (directory / "migration.py").write_text(
            'DESCRIPTION = "x"\nFROM_VERSION = "1.0.1"\nTO_VERSION = "1.0.2"\n\n\ndef run(context):\n    pass\n',
            encoding="utf-8")
        values = {"schema": 1, "codename": "noble", "version": "1.0.2", "from_version": "1.0.1"}
        (directory / "manifest.json").write_text(json.dumps(values), encoding="utf-8")
        self.assertEqual([""], [item.superseded_by for item in self.catalog()])
        for value in (PACKAGE, None):
            with self.subTest(value=value):
                (directory / "manifest.json").write_text(json.dumps({**values, FIELD: value}), encoding="utf-8")
                with self.assertRaisesRegex(MigrationRegistryError, FIELD):
                    self.catalog()


class BundledMigrationsTests(unittest.TestCase):
    """The migrations of this caramos-ota."""

    def test_new_migrations_say_whether_a_package_has_them(self) -> None:
        catalog = registry.discover_migrations()
        self.assertIn(SEEDED_UP_TO, [item.migration_id for item in catalog])
        what_to_do = (f'Add "{FIELD}" to the manifest.json of each migration you add, also when its id is old: the '
                      "caramos-desktop package with the same change, or null when every computer must run it "
                      "(MIGRATIONS.md). Only a pull request that merges main before 1.7.0 raises SEEDED_UP_TO and "
                      "WITHOUT_THE_FIELD instead.")
        self.assertEqual([], without_the_field(catalog, SEEDED_UP_TO), what_to_do)
        self.assertEqual(WITHOUT_THE_FIELD, len(without_the_field(catalog)),
                         f"the number of migrations without the field changed. {what_to_do}")

    def test_unmarked_old_migrations_are_unchanged(self) -> None:
        folders = {path.name for path in registry.migration_root().iterdir() if path.is_dir()}
        timestamps = sorted(name for name in folders if re.match(r"\d{14}_", name))
        installed = {name for name in folders if name.startswith("v")}
        later = [name for name in timestamps if name > NEWEST_OF_1_5_4_12 or name in AFTER_1_5_4_12]
        installed |= set(timestamps) - set(later)
        plan = registry.resolve_plan("1.5.4.12", applied_ids=installed, target_version=INSTALLED,
                                     descriptors=registry.discover_migrations())
        ids = [item.migration_id for item in plan.migrations]
        self.assertEqual(later, ids)
        self.assertEqual(AFTER_1_5_4_12, [name for name in ids if name in AFTER_1_5_4_12])


class NewMigrationsCheckTests(SupersededTestCase):
    def test_the_check_finds_a_migration_without_the_field(self) -> None:
        self.migration(BEFORE)
        self.migration(HANDOVER, **{FIELD: None})
        self.marked()
        self.migration(EVERYWHERE)
        self.assertEqual([EVERYWHERE], without_the_field(self.catalog(), BEFORE))
        self.assertEqual([BEFORE, EVERYWHERE], without_the_field(self.catalog()))


if __name__ == "__main__":
    unittest.main()
