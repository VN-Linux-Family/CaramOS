"""`caramos-ota --repair` goes on until everything is installed, or says what is not.

Seen by the support answers for 1.7.0: after a power cut in the middle of caramos-ota's own update, --repair printed a
tick and ended with 0 while caramos-ota was still half installed.
"""

from __future__ import annotations

import contextlib
import io
import unittest
from unittest import mock

from caramos_ota import apt, cli, old_kernel, unfinished
from caramos_ota.constants import EXIT_APT, EXIT_APT_BUSY, EXIT_OK

ENGINE = {"caramos-ota": ("iHR", "1.6.0.1-0caramos2")}
DRIVER = {"nvidia-dkms-580": ("iF", "580.1")}
TICK = "Repair finished"
REAL_REPAIR_APT = apt.repair_apt   # setUp plays it


class RepairTests(unittest.TestCase):
    """dpkg and apt are played: `self.states` is what dpkg did not finish, and each step may change it."""

    def setUp(self) -> None:
        self.states: dict[str, tuple[str, str]] = {}
        self.whole = True
        self.locked = False     # another program holds dpkg's lock
        self.full = False
        self.steps: list[str] = []
        self.cures: dict[str, set[str]] = {}   # a step -> the packages that it finishes
        for target, name, step in (
                (cli, "mend_package_scripts", "mend"), (cli, "repair_dpkg", "dpkg"), (cli, "repair_apt", "apt"),
                (cli, "verify_repo", "source"), (cli, "apt_update", "lists"),
                (cli, "self_update_ota_if_needed", "engine"), (cli, "repair_unfinished", "set")):
            self.patch(mock.patch.object(target, name, side_effect=self.step(step)))
        self.patch(mock.patch.object(unfinished, "states", side_effect=lambda: dict(self.states)))
        self.patch(mock.patch.object(unfinished, "dependencies", side_effect=lambda: (self.whole, frozenset())))
        self.patch(mock.patch.object(cli.auto_update, "apt_busy", side_effect=lambda *_locks: self.locked))
        self.patch(mock.patch.object(cli, "drive_full", side_effect=lambda: self.full))
        self.moved = self.patch(mock.patch.object(cli, "moved_by_mint", return_value=False))
        self.upgrading = self.patch(mock.patch.object(cli, "waits_for_the_upgrade", return_value=False))
        self.hold = self.patch(mock.patch.object(old_kernel, "hold", return_value=False))
        for name in ("log_info", "log_error", "log_warn"):
            self.patch(mock.patch.object(cli, name))

    def patch(self, patcher) -> mock.Mock:
        self.addCleanup(patcher.stop)
        return patcher.start()

    def step(self, name: str):
        def run(*_args, **_options) -> bool:
            self.steps.append(name)
            for package in self.cures.get(name, ()):
                self.states.pop(package, None)
            return not self.locked

        return run

    def repair(self, **options) -> int:
        self.out = io.StringIO()
        with contextlib.redirect_stdout(self.out):
            try:
                cli.do_repair(**options)
            except SystemExit as end:
                return end.code
        return EXIT_OK

    def test_a_whole_computer_is_done_after_the_two_steps(self) -> None:
        self.assertEqual(EXIT_OK, self.repair())
        self.assertEqual(["mend", "dpkg", "apt"], self.steps)
        self.assertIn(TICK, self.out.getvalue())

    def test_a_half_installed_engine_goes_on_as_the_check_does(self) -> None:
        self.states = dict(ENGINE)
        self.cures = {"engine": {"caramos-ota"}}
        self.assertEqual(EXIT_OK, self.repair())
        self.assertEqual(["mend", "dpkg", "apt", "source", "lists", "engine"], self.steps)
        self.assertIn(TICK, self.out.getvalue())

    def test_what_stays_half_installed_is_named_and_is_no_success(self) -> None:
        for states in (ENGINE, DRIVER, ENGINE | DRIVER):
            with self.subTest(states=sorted(states)):
                self.states = dict(states)
                self.assertEqual(EXIT_APT, self.repair())
                last = self.out.getvalue().strip().splitlines()
                self.assertTrue(any(all(name in line for name in states) for line in last[-4:]), last)
                self.assertNotIn(TICK, self.out.getvalue())

    def test_another_package_is_fetched_again(self) -> None:
        # "The package git needs to be reinstalled, but I can't find an archive for it": the lists were cut too.
        self.states = {"git": ("iHR", "1")}
        with mock.patch.object(cli, "repair_apt", side_effect=lambda: self.steps.append("apt") or (
                self.states.clear() if "lists" in self.steps else None)):
            self.assertEqual(EXIT_OK, self.repair())
        self.assertEqual(["mend", "dpkg", "apt", "source", "lists", "set", "apt"], self.steps)

    def test_a_driver_that_does_not_build_is_not_built_a_third_time(self) -> None:
        self.states = dict(DRIVER)
        self.assertEqual(EXIT_APT, self.repair())
        self.assertEqual(1, self.steps.count("dpkg"))
        self.assertEqual(1, self.steps.count("apt"))

    def test_after_the_restart_into_the_new_engine_nothing_is_fetched_again(self) -> None:
        self.states = dict(ENGINE)
        self.assertEqual(EXIT_APT, self.repair(skip_self_update=True))
        self.assertEqual(["mend", "dpkg", "apt", "set", "apt"], self.steps)

    def test_a_computer_that_updates_do_not_touch_gets_no_new_files(self) -> None:
        """Moved to Mint 27 by Mint's own tool: a check installs nothing there, so the repair
        does not either. What dpkg and apt can finish with the files they have is still finished."""

        for where, words in ((self.moved, cli.moved_sentence()), (self.upgrading, cli.upgrade_sentence())):
            for options in ({}, {"skip_self_update": True}):
                with self.subTest(words=words[:30], options=options):
                    where.return_value, self.states, self.steps = True, ENGINE | DRIVER, []
                    self.assertEqual(EXIT_APT, self.repair(**options))
                    self.assertEqual(["mend", "dpkg", "apt"], self.steps)
                    self.assertIn(words, self.out.getvalue())
                    self.assertIn("caramos-ota, nvidia-dkms-580", self.out.getvalue())
                    self.assertNotIn("Looking for new files", self.out.getvalue())
                    self.states, self.cures = dict(ENGINE), {"dpkg": {"caramos-ota"}}
                    self.assertEqual(EXIT_OK, self.repair(**options))
                    self.assertIn(TICK, self.out.getvalue())
                    self.cures = {}
            where.return_value = False

    def test_apt_fetches_nothing_on_a_computer_that_updates_do_not_touch(self) -> None:
        # Seen on a machine: --fix-broken fetched the package before the repair said that nothing is fetched here. With
        # a dependency missing it would also have installed one.
        for why in (self.moved, self.upgrading):
            why.return_value = True
            with self.subTest(moved=self.moved.return_value), mock.patch.object(cli, "repair_apt", REAL_REPAIR_APT), \
                    mock.patch.object(apt, "run_command", return_value=mock.Mock(returncode=0)) as run:
                self.repair()
                self.assertIn("--no-download", run.call_args.args[0])
            why.return_value = False
        with mock.patch.object(cli, "repair_apt", REAL_REPAIR_APT), \
                mock.patch.object(apt, "run_command", return_value=mock.Mock(returncode=0)) as run:
            self.repair()
            self.assertNotIn("--no-download", run.call_args.args[0])

    def test_another_program_at_work_is_no_repair_and_no_fault(self) -> None:
        # dpkg and apt could not run at all, and what is unpacked may be the other program's, in the middle of its work.
        for states in ({}, {"firefox": ("iU", "1")}):
            with self.subTest(states=sorted(states)):
                self.states, self.locked, self.steps = dict(states), True, []
                self.assertEqual(EXIT_APT_BUSY, self.repair())
                self.assertEqual(["mend", "dpkg", "apt"], self.steps)
                self.assertIn("Another program is installing", self.out.getvalue())
                self.assertNotIn(TICK, self.out.getvalue())
                self.assertNotIn("firefox", self.out.getvalue())

    def test_a_kernel_stuck_on_a_driver_is_finished_as_by_the_system_update(self) -> None:
        # Seen on CaramOS 2.0 (25/12/2026): evdi and VirtualBox do not build on 7.3. The background run freed the
        # computer, this command left it as it was.
        kernel = {"linux-image-7.3.0-23-generic": ("iF", "7.3"), "linux-headers-7.3.0-23-generic": ("iF", "7.3")}

        def dpkg() -> bool:
            self.steps.append("dpkg")
            if "free" in self.steps:
                self.states.clear()
            return not self.states

        def free(_run) -> bool:
            self.steps.append("free")
            return True

        with mock.patch.object(cli, "repair_dpkg", side_effect=dpkg), \
                mock.patch.object(old_kernel, "free", side_effect=free):
            self.states = dict(kernel)
            self.assertEqual(EXIT_OK, self.repair())
            self.assertEqual(["mend", "dpkg", "free", "dpkg", "apt"], self.steps)
            self.assertIn(TICK, self.out.getvalue())
            self.assertNotIn("dpkg configure had errors", self.out.getvalue())
            for name, state in (("another program is in the middle of the kernel", {"locked": True}),
                                ("moved by Mint's own tool", {"moved": True})):
                with self.subTest(name):
                    self.states, self.steps = dict(kernel), []
                    self.locked, self.moved.return_value = state.get("locked", False), state.get("moved", False)
                    self.assertNotEqual(EXIT_OK, self.repair())
                    self.assertNotIn("free", self.steps)

    def test_a_kernel_finished_by_hand_without_its_driver_is_not_started_next(self) -> None:
        # UP-3 of batch 1: "RELEASE_UPGRADE_IN_PROGRESS=1 dpkg --configure -a" first, then this command.
        self.assertEqual(EXIT_OK, self.repair())
        self.hold.assert_called_once()
        self.hold.reset_mock()
        self.moved.return_value = True
        self.repair()
        self.hold.assert_not_called()
        self.moved.return_value = False
        self.hold.side_effect = OSError("broken")
        self.assertEqual(EXIT_OK, self.repair())
        self.assertIn(TICK, self.out.getvalue())

    def test_a_fault_in_freeing_the_kernel_does_not_stop_the_repair(self) -> None:
        self.states = dict(DRIVER)
        with mock.patch.object(cli, "repair_dpkg", return_value=False), \
                mock.patch.object(old_kernel, "free", side_effect=ValueError("broken")):
            self.assertEqual(EXIT_APT, self.repair())
        self.assertIn("apt", self.steps)

    def test_another_program_that_starts_later_is_no_fault_either(self) -> None:
        self.states = dict(DRIVER)
        with mock.patch.object(cli, "repair_unfinished", side_effect=lambda **_: setattr(self, "locked", True)):
            self.assertEqual(EXIT_APT_BUSY, self.repair())

    def test_apt_that_waited_for_the_other_program_is_a_repair(self) -> None:
        with mock.patch.object(cli, "repair_dpkg", return_value=False):   # dpkg does not wait for its lock, apt does
            self.assertEqual(EXIT_OK, self.repair())
        self.assertIn(TICK, self.out.getvalue())

    def test_a_full_drive_is_named_beside_what_is_left(self) -> None:
        self.states, self.full = dict(DRIVER), True
        self.assertEqual(EXIT_APT, self.repair())
        self.assertIn("The drive is full", self.out.getvalue())
        self.assertIn("nvidia-dkms-580", self.out.getvalue().split("The repair is not finished", 1)[1])

    def test_an_error_of_apt_without_a_name_is_no_success(self) -> None:
        self.whole = False
        self.assertEqual(EXIT_APT, self.repair())
        self.assertIn("sudo apt-get check", self.out.getvalue())

    def test_a_broken_module_of_the_repair_still_tells(self) -> None:
        with mock.patch.object(unfinished, "states", side_effect=ImportError("cut")), \
                mock.patch.object(cli, "broken_packages", return_value=["caramos-ota"]):
            self.assertEqual(EXIT_APT, self.repair())
        self.assertIn("caramos-ota", self.out.getvalue())


if __name__ == "__main__":
    unittest.main()
