"""timeshift.py: whether a restore point can be made, and making it (design 4.6; TC-CONV-16)."""

from __future__ import annotations

import json
import logging
import os
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from caramos_convert import timeshift

NAME = "2026-12-23_10-30-01"
# What Timeshift 24 prints for a snapshot with rsync, and for one on btrfs.
RSYNC_OUTPUT = f"""Mounted '/dev/sda2' at '/run/timeshift/1234/backup'
Creating new snapshot...(RSYNC)
Saving to device: /dev/sda2, mounted at path: /run/timeshift/1234/backup
Syncing files with rsync...
Created control file: /run/timeshift/1234/backup/timeshift/snapshots/{NAME}/info.json
RSYNC Snapshot saved successfully (41s)
Tagged snapshot '{NAME}': ondemand
------------------------------------------------------------------------------
"""
BTRFS_OUTPUT = f"""Creating new backup...(BTRFS)
Saving to device: /dev/sda2, mounted at path: /run/timeshift/1234/backup
Created directory: /run/timeshift/1234/backup/timeshift-btrfs/snapshots/{NAME}
Created subvolume snapshot: /run/timeshift/1234/backup/timeshift-btrfs/snapshots/{NAME}/@
Created control file: /run/timeshift/1234/backup/timeshift-btrfs/snapshots/{NAME}/info.json
BTRFS Snapshot saved successfully (0s)
Tagged snapshot '{NAME}': ondemand
"""


class StateTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="caramos-convert-timeshift-")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def install(self) -> None:
        program = self.root / "usr/bin/timeshift"
        program.parent.mkdir(parents=True, exist_ok=True)
        program.write_text("#!/bin/sh\n", encoding="utf-8")
        program.chmod(0o755)

    def settings(self, text: str) -> None:
        path = self.root / "etc/timeshift/timeshift.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_state(self) -> None:
        self.assertEqual(timeshift.state(self.root), "missing")
        # Settings left behind by a Timeshift that was removed do not make one.
        self.settings(json.dumps({"backup_device_uuid": "0b6c0d3e-1f2a-4b5c-9d8e-7f6a5b4c3d2e"}))
        self.assertEqual(timeshift.state(self.root), "missing")
        self.install()
        self.assertEqual(timeshift.state(self.root), "ready")
        # Nobody set it up: the key is empty, or only default.json is there.
        self.settings(json.dumps({"backup_device_uuid": "", "do_first_run": "true"}))
        self.assertEqual(timeshift.state(self.root), "off")
        (self.root / "etc/timeshift/timeshift.json").unlink()
        (self.root / "etc/timeshift/default.json").write_text(json.dumps({"backup_device_uuid": ""}), encoding="utf-8")
        self.assertEqual(timeshift.state(self.root), "off")

    def test_broken_settings_are_off(self) -> None:
        self.install()
        for text in ('{"backup_device_uuid": "0b6c0d3e', "[1, 2]", '{"backup_device_uuid": 7}', "\xff", "null"):
            with self.subTest(text=text):
                self.settings(text)
                self.assertEqual(timeshift.state(self.root), "off")
        path = self.root / "etc/timeshift/timeshift.json"
        path.unlink()
        path.mkdir()
        self.assertEqual(timeshift.state(self.root), "off")


class CreateTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="caramos-convert-timeshift-")
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        (self.folder / "bin").mkdir()
        self.calls = self.folder / "calls"
        path = os.environ.get("PATH", "")
        os.environ["PATH"] = f"{self.folder / 'bin'}:{path}"
        self.addCleanup(os.environ.__setitem__, "PATH", path)
        self.log = logging.getLogger("caramos_convert.test_timeshift")

    def stub(self, output: str, status: int = 0, stderr: str = "") -> None:
        """A timeshift that notes its arguments and language, then answers as told."""
        (self.folder / "out").write_text(output, encoding="utf-8")
        (self.folder / "err").write_text(stderr, encoding="utf-8")
        program = self.folder / "bin/timeshift"
        program.write_text(
            "#!/bin/sh\n"
            f"for word in \"$@\"; do printf '%s\\n' \"$word\"; done > '{self.calls}'\n"
            f"printf 'LC_ALL=%s LANGUAGE=%s\\n' \"$LC_ALL\" \"${{LANGUAGE-unset}}\" >> '{self.calls}'\n"
            f"cat '{self.folder / 'out'}'\n"
            f"cat '{self.folder / 'err'}' >&2\n"
            f"exit {status}\n",
            encoding="utf-8",
        )
        program.chmod(0o755)

    def test_create_command(self) -> None:
        for output in (RSYNC_OUTPUT, BTRFS_OUTPUT):
            with self.subTest(output=output.splitlines()[0]):
                self.stub(output)
                with unittest.mock.patch.dict(os.environ, {"LANGUAGE": "vi", "LC_ALL": "vi_VN.UTF-8"}):
                    with self.assertLogs(self.log, logging.INFO) as logged:
                        timeshift.create(self.log)
                words = self.calls.read_text(encoding="utf-8").splitlines()
                self.assertEqual(words[:-1], ["--create", "--comments", "Trước khi chuyển sang CaramOS", "--tags", "O",
                                              "--scripted"])
                # Timeshift's words in English, which the name is read from.
                self.assertEqual(words[-1], "LC_ALL=C.UTF-8 LANGUAGE=unset")
                self.assertTrue(any(NAME in line for line in logged.output), logged.output)

    def test_failure_is_an_error(self) -> None:
        cases = (
            ("exit 1", RSYNC_OUTPUT.replace("Tagged", "Not tagged") + "E: Failed to create new snapshot\n", 1,
             "E: Failed to create new snapshot"),
            ("exit 0 without a snapshot", "Selected snapshot device is not mounted\nScheduled snapshots are disabled\n",
             0, "Scheduled snapshots are disabled"),
            ("message on stderr", "Creating new snapshot...(RSYNC)\n", 1, "E: Not enough disk space"),
            ("nothing at all", "", 0, ""),
        )
        for name, output, status, last in cases:
            with self.subTest(name):
                stderr = "E: Not enough disk space\n\n" if name == "message on stderr" else ""
                self.stub(output, status, stderr)
                with self.assertRaises(timeshift.TimeshiftError) as raised:
                    timeshift.create(self.log)
                if last:
                    self.assertEqual(str(raised.exception), last)
                else:
                    self.assertTrue(str(raised.exception))

    def test_missing_program_is_an_error(self) -> None:
        with unittest.mock.patch.dict(os.environ, {"PATH": str(self.folder / "bin")}):
            with self.assertRaises(timeshift.TimeshiftError):
                timeshift.create(self.log)


if __name__ == "__main__":
    unittest.main()
