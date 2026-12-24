"""Tests for caramos_ota.dkms_trial: which DKMS modules keep a new kernel away. The build itself needs root and a
network: it ran with the real packages of Ubuntu 24.04 in a container and on a computer with CaramOS 1.7."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from caramos_ota import dkms_trial  # noqa: E402

OLD, NEW = "6.14.0-37-generic", "7.0.0-56-generic"


class TrialTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tree = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.commands: list[list[str]] = []
        self.logs: list[str] = []
        self.enterContext(patch.object(dkms_trial, "log_warn", self.logs.append))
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

    def run_(self, command, **_options):
        self.commands.append(command)
        if command[0] == "apt-get":
            return subprocess.CompletedProcess(command, self.download, "", "E: no")
        Path(command[7]).write_text(self.answer)
        return subprocess.CompletedProcess(command, self.status, "", "")

    def failing(self) -> list[str]:
        return dkms_trial.failing(NEW, running=OLD, tree=self.tree, run=self.run_)

    def test_nothing_of_dkms_asks_nobody(self) -> None:
        self.assertEqual([], self.failing())
        self.assertEqual([], dkms_trial.failing(NEW, running=OLD, tree=self.tree / "missing", run=self.run_))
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
        self.assertEqual(["evdi/1.14.2+dfsg"], self.commands[1][11:])

    def test_a_module_that_rules_the_kernel_out_itself(self) -> None:
        """dkms skips it (77) and dpkg stays whole: the kernel waits only when the computer uses the module."""

        self.known("spare/1")
        self.known("used/1", OLD)
        self.answer = "spare/1 77\nused/1 77\n"
        self.assertEqual(["used/1"], self.failing())

    def test_no_network_or_no_trial_and_the_kernel_waits(self) -> None:
        self.known("evdi/1.14", OLD)
        self.download = 100
        self.assertEqual(["evdi/1.14"], self.failing())
        self.download, self.status = 0, 9
        self.assertEqual(["evdi/1.14"], self.failing())
        self.assertEqual(2, len(self.logs))


if __name__ == "__main__":
    unittest.main()
