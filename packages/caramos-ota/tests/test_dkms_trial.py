"""Tests for caramos_ota.dkms_trial: which DKMS modules keep a new kernel away. The build itself needs root and a
network: it ran with the real packages of Ubuntu 24.04 in a container and on a computer with CaramOS 1.7."""

import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from caramos_ota import dkms_trial  # noqa: E402
from caramos_ota.errors import Stopped  # noqa: E402

OLD, NEW = "6.14.0-37-generic", "7.0.0-56-generic"


class TrialTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tree = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.commands: list[list[str]] = []
        self.logs: list[str] = []
        self.enterContext(patch.object(dkms_trial, "log_warn", self.logs.append))
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.dkms = self.tree.parent
        self.download, self.answer, self.status = 0, "", 0

    def known(self, module: str, *kernels: str, auto: bool = True) -> None:
        """A module as DKMS keeps it: its source, and what is built of it."""

        source = self.tree / module / "source"
        source.mkdir(parents=True)
        (source / "dkms.conf").write_text(f'PACKAGE_NAME="x"\n{"AUTOINSTALL=" + chr(34) + "yes" + chr(34) if auto else ""}\n')
        for kernel in kernels:
            folder = self.tree / module / kernel / "x86_64/module"
            folder.mkdir(parents=True)
            (folder / "x.ko.zst").touch()

    def run_(self, command, **options):
        self.commands.append(command)
        self.assertEqual("C", options["env"]["LC_ALL"])   # what apt says goes into the log
        if command[0] == "apt-get":
            return subprocess.CompletedProcess(command, self.download, "", "E: no")
        Path(command[command.index("-c") + 2]).write_text(self.answer)
        return subprocess.CompletedProcess(command, self.status, "", "")

    def failing(self) -> list[str]:
        return dkms_trial.failing(NEW, running=OLD, tree=self.tree, work=self.work, dkms=self.dkms, run=self.run_)

    def test_nothing_of_dkms_asks_nobody(self) -> None:
        self.assertEqual([], self.failing())
        self.assertEqual([], dkms_trial.failing(NEW, running=OLD, tree=self.tree / "missing", dkms=self.dkms, run=self.run_))
        self.assertEqual([], self.commands)

    def test_built_for_the_new_kernel_already(self) -> None:
        self.known("evdi/1.14", OLD, NEW)
        self.assertEqual([], self.failing())
        self.assertEqual([], self.commands)

    def test_one_builds_and_one_does_not(self) -> None:
        self.known("evdi/1.14", OLD)
        self.known("v4l2loopback/0.12.7", OLD)
        self.answer = "evdi/1.14 10\n"
        self.assertEqual(["evdi/1.14"], self.failing())
        self.assertIn(f"linux-headers-{NEW}", self.commands[0])
        self.assertEqual("unshare", self.commands[1][0])
        self.assertEqual(["evdi/1.14", "v4l2loopback/0.12.7"], self.commands[1][-2:])

    def test_a_module_that_was_never_built_breaks_the_kernel_too(self) -> None:
        self.known("rtl8812au/4.3.8")
        self.answer = "rtl8812au/4.3.8 10\n"
        self.assertEqual(["rtl8812au/4.3.8"], self.failing())

    def test_a_module_built_by_hand_counts_only_when_it_is_used(self) -> None:
        self.known("byhand/1", auto=False)
        self.assertEqual([], self.failing())
        self.known("used/1", OLD, auto=False)
        self.answer = "used/1 10\n"
        self.assertEqual(["used/1"], self.failing())

    def test_only_the_newest_version_is_tried_as_dkms_does(self) -> None:
        self.known("evdi/1.9.1", OLD)
        self.known("evdi/1.14.2+dfsg")
        self.failing()
        self.assertEqual(["evdi/1.14.2+dfsg"], self.commands[1][self.commands[1].index("-c") + 6:])

    def test_a_module_that_rules_the_kernel_out_itself(self) -> None:
        """dkms skips it (77) and dpkg stays whole: the kernel waits only when the computer uses the module."""

        self.known("spare/1")
        self.known("used/1", OLD)
        self.answer = "spare/1 77\nused/1 77\n"
        self.assertEqual(["used/1"], self.failing())

    def test_no_network_or_no_trial_and_the_kernel_waits(self) -> None:
        self.known("evdi/1.14", OLD)
        self.download = 100
        self.assertRaisesRegex(dkms_trial.NotTried, "no headers: E: no", self.failing)
        self.download, self.status = 0, 9
        self.assertRaises(dkms_trial.NotTried, self.failing)
        self.assertEqual([], list(self.work.iterdir()))

    def test_a_module_whose_source_is_gone_breaks_the_kernel_too(self) -> None:
        """dkms autoinstall ends with 4 for it, whichever other version is there."""

        self.known("evdi/1.9", OLD)
        (self.tree / "evdi/1.14").mkdir()
        (self.tree / "evdi/1.14/source").symlink_to(self.tree / "no-such-folder")
        self.answer = "evdi/1.14 4\n"
        self.assertEqual(["evdi/1.14"], self.failing())

    def test_what_only_the_command_of_the_kernel_package_finds(self) -> None:
        self.known("needs/1", OLD)
        self.answer = "* 11\n"
        self.assertEqual(["needs/1"], self.failing())

    def test_dkms_was_removed_and_left_its_folder(self) -> None:
        self.known("nvidia/470", OLD)
        self.dkms = self.tree / "no-dkms"
        self.assertEqual([], self.failing())
        self.assertEqual([], self.commands)

    def test_a_shutdown_ends_the_trial_and_leaves_nothing(self) -> None:
        self.known("evdi/1.14", OLD)
        children: list[subprocess.Popen] = []

        def build(command, **_options):
            children.append(subprocess.Popen(["sleep", "90"]))
            os.kill(os.getpid(), signal.SIGTERM)
            time.sleep(60)

        self.addCleanup(lambda: [(child.kill(), child.wait()) for child in children])
        before = signal.getsignal(signal.SIGTERM)
        self.run_ = build
        began = time.monotonic()
        self.assertRaises(Stopped, self.failing)
        self.assertLess(time.monotonic() - began, 30)
        self.assertEqual([], list(self.work.iterdir()))
        self.assertEqual(before, signal.getsignal(signal.SIGTERM))

    def failing_packages(self, *kernels: str) -> list[str]:
        return dkms_trial.failing_packages(["evdi-dkms", "virtualbox-dkms"], [OLD, *kernels], work=self.work,
                                           dkms=self.dkms, run=self.run_)

    def test_a_new_version_of_a_driver_is_tried_with_the_kernels_that_are_here(self) -> None:
        self.answer = "evdi-dkms 10\n"
        self.assertEqual(["evdi-dkms"], self.failing_packages(NEW))
        self.assertEqual(["evdi-dkms", "virtualbox-dkms"], self.commands[0][-2:])
        self.assertIn("--download-only", self.commands[0])
        self.assertEqual([OLD, NEW], self.commands[1][-2:])
        self.assertEqual([], list(self.work.iterdir()))

    def test_a_new_version_that_could_not_be_tried(self) -> None:
        self.download = 100
        self.assertRaises(dkms_trial.NotTried, self.failing_packages)
        self.download, self.status = 0, 9
        self.assertRaises(dkms_trial.NotTried, self.failing_packages)

    def test_no_trial_begins_when_the_computer_goes_off(self) -> None:
        self.known("evdi/1.14", OLD)
        self.assertRaises(Stopped, dkms_trial.failing, NEW, running=OLD, tree=self.tree, work=self.work, dkms=self.dkms,
                          stop_asked=lambda: True, run=self.run_)
        self.assertEqual([], self.commands)

    def test_what_a_power_cut_left_goes_and_a_running_trial_stays(self) -> None:
        old = self.work / "caramos-dkms-old"
        (old / "layers/usr").mkdir(parents=True)
        other = self.work / "other"
        other.mkdir()
        (self.work / "caramos-dkms-link").symlink_to(other)
        with dkms_trial._folder(self.work) as running:
            dkms_trial.sweep(self.work)
            self.assertEqual({running, other, self.work / "caramos-dkms-link"}, set(self.work.iterdir()))


if __name__ == "__main__":
    unittest.main()
