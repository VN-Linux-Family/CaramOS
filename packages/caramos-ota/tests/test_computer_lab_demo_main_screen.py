"""Migration 20261130120000_computer_lab_demo_main_screen: a teacher's computer gets Veyon 4.11.5+repack1-0caramos2,
whose Demo shares the main screen when the computer has more than one (a projector beside the monitor); the students'
computers do not change."""

from __future__ import annotations

import importlib
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update.context import MigrationContext

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_computer_lab_veyon_4_11 import FakeContext as VeyonContext, needs_dpkg  # noqa: E402

migration = importlib.import_module(
    "caramos_ota_update.migrations.20261130120000_computer_lab_demo_main_screen.migration")
veyon_4_11 = importlib.import_module("caramos_ota_update.migrations.20261126120000_computer_lab_veyon_4_11.migration")
FIRST_4_11 = veyon_4_11.VERSION
RECIPE = Path(__file__).parents[2] / "veyon" / "4.11"
PATCH = RECIPE / "debian" / "patches" / "1004_demo-shares-the-primary-screen-by-default.patch"
CONFIRM = ["veyon-cli", "config", "set", "Master/ConfirmUnsafeActions", "true"]


class FakeContext(VeyonContext):
    """The 4.11 test's context, plus veyon-cli (exit code veyon_exit)."""

    veyon_exit = 0

    def run_command(self, args, *, allow_fail=False, env=None):  # noqa: ANN001, ANN201 - the context's signature
        args = [str(part) for part in args]
        if args[0] == "veyon-cli":
            self.commands.append(args)
            return subprocess.CompletedProcess(args, self.veyon_exit, "", "")
        return super().run_command(args, allow_fail=allow_fail, env=env)


class LabState(unittest.TestCase):
    """Each test runs with a lab state file of its own (none unless it writes one)."""

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state = Path(directory.name) / "state.json"
        patcher = mock.patch.object(migration, "LAB_STATE", self.state)
        patcher.start()
        self.addCleanup(patcher.stop)

    def phong_may(self, role: str = "teacher", backend: str = "veyon") -> None:
        self.state.write_text(json.dumps({"role": role, "backend": backend, "room": "Lop 9A"}), encoding="utf-8")


class RunTests(LabState):
    def test_without_veyon(self) -> None:
        context = FakeContext({})
        migration.run(context)
        self.assertIsNone(context.installed)
        self.assertIn("not a teacher's computer", context.logs[-1])

    def test_a_student_computer_does_not_change(self) -> None:
        # Its Veyon would restart, ending a demo or a lock in progress, for a default only Veyon Master uses.
        student = {"libveyon-core": FIRST_4_11, "veyon-plugins": FIRST_4_11, "veyon-service": FIRST_4_11}
        context = FakeContext(student)
        migration.run(context)
        self.assertIsNone(context.installed)

    def test_a_teacher_computer_upgrades_all_its_veyon_packages(self) -> None:
        needs_dpkg(self)
        teacher = {package: FIRST_4_11 for package in migration.PACKAGES}
        context = FakeContext(teacher, auto=("libveyon-core", "veyon-plugins"), after=migration.VERSION)
        migration.run(context)
        packages, recommends, only_upgrade = context.installed
        self.assertEqual(list(migration.PACKAGES), packages, "the five packages of one source keep one version")
        self.assertFalse(recommends)
        self.assertTrue(only_upgrade)
        self.assertIn(["apt-mark", "auto", "libveyon-core", "veyon-plugins"], context.commands)
        self.assertTrue(any("main screen" in line for line in context.logs), context.logs)

    def test_a_teacher_computer_still_on_4_7_5_goes_straight_to_the_new_build(self) -> None:
        # A computer that skipped the earlier upgrades: --only-upgrade takes the PPA's newest Veyon.
        needs_dpkg(self)
        old = "4.7.5+repack1-1ubuntu5+caramos1"
        teacher = {package: old for package in migration.PACKAGES}
        context = FakeContext(teacher, after=migration.VERSION)
        migration.run(context)
        self.assertEqual(list(migration.PACKAGES), context.installed[0])

    def test_the_new_build_or_a_newer_one_stays(self) -> None:
        needs_dpkg(self)
        for version in (migration.VERSION, "4.11.5+repack1-0caramos3", "4.11.6+repack1-0caramos1"):
            context = FakeContext({"libveyon-core": version, "veyon-master": version})
            migration.run(context)
            self.assertIsNone(context.installed, version)
            self.assertTrue(any("already" in line for line in context.logs), context.logs)

    def test_an_apt_failure_is_logged_and_the_marks_come_back(self) -> None:
        needs_dpkg(self)
        teacher = {"libveyon-core": FIRST_4_11, "veyon-master": FIRST_4_11}
        context = FakeContext(teacher, auto=("libveyon-core",), apt_error="exit code 100")
        migration.run(context)  # does not raise: the rest of the update goes on
        self.assertTrue(any("could not upgrade Veyon" in line for line in context.logs), context.logs)
        self.assertIn(["apt-mark", "auto", "libveyon-core"], context.commands)

    def test_a_ppa_without_the_package_yet_is_a_warning(self) -> None:
        needs_dpkg(self)
        context = FakeContext({"libveyon-core": FIRST_4_11, "veyon-master": FIRST_4_11})
        migration.run(context)
        self.assertTrue(any(line.startswith("warning:") for line in context.logs), context.logs)

    def test_a_phong_may_teacher_asks_before_power_actions(self) -> None:
        needs_dpkg(self)
        self.phong_may()
        teacher = {package: FIRST_4_11 for package in migration.PACKAGES}
        context = FakeContext(teacher, after=migration.VERSION)
        migration.run(context)
        self.assertIn(CONFIRM, context.commands)
        self.assertIn("asks before Power down", context.logs[-1])

    def test_the_question_comes_also_when_veyon_is_new_already(self) -> None:
        needs_dpkg(self)
        self.phong_may()
        context = FakeContext({"libveyon-core": migration.VERSION, "veyon-master": migration.VERSION})
        migration.run(context)
        self.assertIsNone(context.installed)
        self.assertIn(CONFIRM, context.commands)

    def test_a_veyon_set_up_by_hand_keeps_its_settings(self) -> None:
        needs_dpkg(self)
        for state in (None, ("student", "veyon"), ("teacher", "epoptes")):
            if state is None:
                self.state.unlink(missing_ok=True)
            else:
                self.phong_may(*state)
            context = FakeContext({"libveyon-core": migration.VERSION, "veyon-master": migration.VERSION})
            migration.run(context)
            self.assertNotIn(CONFIRM, context.commands, state)
            self.assertIn("settings stay", context.logs[-1])

    def test_a_failed_setting_is_logged(self) -> None:
        needs_dpkg(self)
        self.phong_may()
        context = FakeContext({"libveyon-core": migration.VERSION, "veyon-master": migration.VERSION})
        context.veyon_exit = 1
        migration.run(context)  # does not raise
        self.assertIn("could not set Master/ConfirmUnsafeActions", context.logs[-1])

    def test_a_student_computer_keeps_its_settings_too(self) -> None:
        self.phong_may("student")
        context = FakeContext({"libveyon-core": FIRST_4_11, "veyon-service": FIRST_4_11})
        migration.run(context)
        self.assertEqual([], [c for c in context.commands if c[0] == "veyon-cli"])

    def test_a_dry_run_changes_nothing(self) -> None:
        context = MigrationContext(dry_run=True)
        with mock.patch.object(MigrationContext, "log"), mock.patch.object(MigrationContext, "apt_install") as apt:
            migration.run(context)
        apt.assert_not_called()


class PackagingTests(unittest.TestCase):
    def test_the_same_packages_as_the_earlier_veyon_upgrades(self) -> None:
        self.assertEqual(veyon_4_11.PACKAGES, migration.PACKAGES)
        self.assertIn(migration.MASTER_PACKAGE, migration.PACKAGES)

    def test_runs_after_the_4_11_upgrade(self) -> None:
        self.assertGreater(migration.__name__.split(".")[-2], veyon_4_11.__name__.split(".")[-2])

    def test_newer_than_the_first_4_11_build(self) -> None:
        needs_dpkg(self)
        result = subprocess.run(["dpkg", "--compare-versions", migration.VERSION, "gt", FIRST_4_11], check=False)
        self.assertEqual(0, result.returncode)

    def test_packages_veyon_4_11_builds_this_version_or_a_newer_one_with_the_patch(self) -> None:
        needs_dpkg(self)
        changelog = RECIPE / "debian" / "changelog"
        if not changelog.exists():
            self.skipTest("packages/veyon/4.11 is not next to this package")
        first = changelog.read_text(encoding="utf-8").splitlines()[0]
        recipe = re.match(r"veyon \(([^)]+)\) (?:noble|UNRELEASED);", first).group(1)
        result = subprocess.run(["dpkg", "--compare-versions", recipe, "ge", migration.VERSION], check=False)
        self.assertEqual(0, result.returncode, f"packages/veyon/4.11 builds {recipe}, older than {migration.VERSION}")
        series = (RECIPE / "debian" / "patches" / "series").read_text(encoding="utf-8").split()
        self.assertIn(PATCH.name, series, "a newer upstream release without the patch would bring All screens back")
        self.assertIn("primaryScreenSelection", PATCH.read_text(encoding="utf-8"))

    def test_manifest(self) -> None:
        manifest = json.loads((Path(migration.__file__).parent / "manifest.json").read_text(encoding="utf-8"))
        self.assertNotIn("desktops", manifest)
        self.assertEqual("anytime", manifest["unattended"], "a no-op outside labs: must not hold back updates")
        self.assertEqual(len(manifest["release_notes_vi"]), len(manifest["release_notes_en"]))
        self.assertIn("Demo", manifest["summary"])
        self.assertIn("Demo", manifest["summary_en"])


if __name__ == "__main__":
    unittest.main()
