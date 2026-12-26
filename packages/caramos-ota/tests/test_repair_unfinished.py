"""cli.repair_unfinished itself, and the exact commands of the repair (design 4.1.3).

caramos-ota's next version is what brings the fix for a broken unfinished.py: whatever that module does, the check goes
on. The other tests fake simulate and install_packages as a whole; here is what they give apt-get."""

from __future__ import annotations

import contextlib
import importlib.abc
import importlib.util
import os
import signal
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

import caramos_ota
from caramos_ota import apt, auto_update, cli, own_apps, stopping, unfinished

NOT_REPAIRED = "Unfinished packages were not repaired"


class RepairUnfinishedTests(unittest.TestCase):
    def setUp(self) -> None:
        self.warnings: list[str] = []
        self.busy = False
        self.release = threading.Event()       # lets go of whatever a test left hanging
        for target, name, value in ((cli, "log_warn", self.warnings.append),
                                    (stopping, "log_warn", self.warnings.append),
                                    (cli, "GATE_SECONDS", 60), (cli, "REPAIR_SECONDS", 60),
                                    (cli, "REPAIR_GRACE_SECONDS", 0.1),
                                    (auto_update, "apt_busy", lambda *_locks: self.busy)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.end_threads)

    def end_threads(self) -> None:
        self.release.set()
        for thread in threading.enumerate():
            if thread.name == cli.REPAIR_THREAD:
                thread.join(60)
                self.assertFalse(thread.is_alive())

    def repair(self, does, **options: bool) -> tuple[bool, dict[str, str]]:
        with mock.patch.object(unfinished, "repair", side_effect=does) as repair:
            try:
                return cli.repair_unfinished(downloaded_only=True, **options)
            finally:
                repair.assert_called_once_with(downloaded_only=True)

    def test_its_answer(self) -> None:
        for answer in ((False, {}), (True, {}), (True, {"caramos-branding": "1.7.0.3-0caramos1"})):
            self.assertEqual(answer, self.repair(lambda answer=answer, **_options: answer))
        self.assertEqual([], self.warnings)

    def test_a_wrong_answer(self) -> None:
        for answer in (None, True, (True,), (True, None), (True, {"caramos-branding": None}), (True, {1: "2"})):
            with self.subTest(answer=answer):
                self.warnings.clear()
                self.assertEqual((False, {}), self.repair(lambda **_options: answer))
                self.assertEqual(1, len(self.warnings))
                self.assertIn(NOT_REPAIRED, self.warnings[0])

    def test_it_raises_or_ends_the_program(self) -> None:
        for error in (RuntimeError("made up"), SystemExit(3), KeyboardInterrupt()):
            with self.subTest(error=error):
                self.warnings.clear()
                self.assertEqual((False, {}), self.repair(error))
                self.assertEqual([f"{NOT_REPAIRED} ({type(error).__name__})"], self.warnings)

    def test_it_hangs_while_it_loads(self) -> None:
        test = self

        class Hangs(importlib.abc.MetaPathFinder, importlib.abc.Loader):
            def find_spec(self, name: str, path: object = None, target: object = None) -> object:
                return importlib.util.spec_from_loader(name, self) if name == "caramos_ota.unfinished" else None

            def exec_module(self, module: object) -> None:
                test.release.wait(60)
                raise ImportError("made up")

        with mock.patch.dict(sys.modules), mock.patch.object(sys, "meta_path", [Hangs(), *sys.meta_path]), \
                mock.patch.object(cli, "GATE_SECONDS", 0.2), contextlib.ExitStack() as stack:
            stack.callback(setattr, caramos_ota, "unfinished", unfinished)
            stack.callback(self.end_threads)
            del sys.modules["caramos_ota.unfinished"], caramos_ota.unfinished
            start = time.monotonic()
            self.assertEqual((False, {}), cli.repair_unfinished(downloaded_only=True))
            self.assertLess(time.monotonic() - start, 30, "REPAIR_SECONDS is for a module that has loaded")
            self.assertEqual([f"{NOT_REPAIRED} (no end in time)"], self.warnings)

    def test_it_never_ends(self) -> None:
        """The check goes on after REPAIR_SECONDS, and a second call does not start a second repair."""

        with mock.patch.object(cli, "REPAIR_SECONDS", 0.2):
            self.assertEqual((False, {}), self.repair(lambda **_options: self.release.wait(60)))
        self.assertEqual([f"{NOT_REPAIRED} (no end in time)"], self.warnings)
        with mock.patch.object(unfinished, "repair") as repair:
            self.assertEqual((False, {}), cli.repair_unfinished(downloaded_only=False))
        repair.assert_not_called()
        self.assertIn("an earlier repair has not ended", self.warnings[-1])

    def test_apt_that_is_still_at_work_is_waited_for(self) -> None:
        """When this program ends, systemd kills what is left of its unit: dpkg in the middle of an unpack."""

        self.busy = True

        def slow(**_options: object) -> tuple[bool, dict[str, str]]:
            end = time.monotonic() + 60
            while not self.warnings and time.monotonic() < end:
                time.sleep(0.01)
            self.busy = False
            return True, {}

        with mock.patch.object(cli, "REPAIR_SECONDS", 0.1):
            self.assertEqual((True, {}), self.repair(slow))
        self.assertEqual(1, len(self.warnings), self.warnings)
        self.assertIn("apt or dpkg is still at work", self.warnings[0])

    def test_a_repair_that_hangs_after_apt_has_ended(self) -> None:
        self.busy = True

        def hangs(**_options: object) -> None:
            time.sleep(0.4)
            self.busy = False
            self.release.wait(60)

        with mock.patch.object(cli, "REPAIR_SECONDS", 0.1):
            self.assertEqual((False, {}), self.repair(hangs))
        self.assertIn(f"{NOT_REPAIRED} (no end in time)", self.warnings)

    def test_a_shutdown_waits_until_it_is_done(self) -> None:
        done: list[str] = []

        def asked_to_stop(**_options: object) -> tuple[bool, dict[str, str]]:
            os.kill(os.getpid(), signal.SIGTERM)
            time.sleep(0.3)
            done.append("repaired")
            return True, {}

        def too_early(_signal: int, _frame: object) -> None:
            raise AssertionError("SIGTERM stopped caramos-ota in the middle of the repair")

        self.addCleanup(signal.signal, signal.SIGTERM, signal.signal(signal.SIGTERM, too_early))
        with self.assertRaises(SystemExit) as stopped:
            self.repair(asked_to_stop)
        self.assertEqual((["repaired"], 143), (done, stopped.exception.code))


APT_GET = ["apt-get", "-o", "Dpkg::Options::=--force-confdef", "-o", "Dpkg::Options::=--force-confold",
           "-o", "DPkg::Lock::Timeout=120"]


class CommandTests(unittest.TestCase):
    def command(self, module: object, call, returncode: int = 0) -> list[str]:
        """The one command that `call` runs."""

        with mock.patch.object(module, "run_command",
                               return_value=subprocess.CompletedProcess([], returncode, "", "")) as run:
            call()
        self.assertEqual(1, run.call_count)
        return run.call_args.args[0]

    def test_install_packages(self) -> None:
        options = own_apps.KEEP_UNNEEDED + own_apps.DO_NOT_WAIT
        own = ["-o", "APT::Get::AutomaticRemove=false", "-o", "DPkg::Lock::Timeout=0"]
        for packages, flags, expected in (
                (["a=1", "b"], {}, ["install", "--yes", "--", "a=1", "b"]),
                (["a=1"], dict(no_remove=True), ["install", "--yes", "--no-remove", "--", "a=1"]),
                (["a=1"], dict(no_remove=True, reinstall=True, options=options),
                 ["install", "--yes", "--no-remove", "--reinstall", *own, "--", "a=1"]),
                ([], dict(no_remove=True, fix_broken=True, options=options),
                 ["install", "--yes", "--no-remove", "--fix-broken", *own, "--"]),
                ([], dict(no_remove=True, fix_broken=True, downloaded_only=True, options=options),
                 ["install", "--yes", "--no-remove", "--no-download", "--fix-broken", *own, "--"])):
            with self.subTest(flags=flags):
                self.assertEqual([*APT_GET, *expected],
                                 self.command(apt, lambda: apt.install_packages(packages, **flags)))
        with self.assertRaises(ValueError):
            apt.install_packages(["a"], fix_broken=True)

    def test_simulate(self) -> None:
        start = ["apt-get", "-s", "install", "--yes"]
        own = ["-o", "APT::Get::AutomaticRemove=false", "--"]
        for specs, flags, expected in (
                (["a=1"], {}, [*start, *own, "a=1"]),
                (["a=1"], dict(reinstall=True), [*start, "--reinstall", *own, "a=1"]),
                ([], dict(fix_broken=True), [*start, "--fix-broken", *own]),
                ([], dict(fix_broken=True, downloaded_only=True), [*start, "--no-download", "--fix-broken", *own])):
            with self.subTest(flags=flags):
                self.assertEqual(expected, self.command(own_apps, lambda: own_apps.simulate(specs, **flags)))

    def test_apt_get_update_accepts_a_new_label_only(self) -> None:
        """Not Origin or Suite: a source that changes them is not the one that was added."""

        with mock.patch.object(apt.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 0, "", "")) as run, \
                mock.patch.object(apt, "log_info"):
            apt._apt_get_update(["-o", "More=1"])
        self.assertEqual(["apt-get", "update", "-qq", "-o", "Acquire::AllowReleaseInfoChange::Label=true",
                          "-o", "More=1"], run.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
