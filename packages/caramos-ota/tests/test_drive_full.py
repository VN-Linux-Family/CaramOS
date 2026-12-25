"""A check on a computer whose drive is full says that, not "could not reach the CaramOS update server"."""

from __future__ import annotations

import contextlib
import io
import os
import subprocess
import unittest
from unittest import mock

from caramos_ota import apt
from caramos_ota.constants import EXIT_APT

MIB = 1024 * 1024
# apt 2.8 with a full /var/lib/apt/lists (LC_ALL=C.UTF-8).
NO_ROOM = (
    "W: Failed to fetch https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu/dists/noble/InRelease  "
    "Error writing to file - write (28: No space left on device)\n"
    "E: Failed to fetch http://archive.ubuntu.com/ubuntu/dists/noble/InRelease  "
    "Error writing to file - write (28: No space left on device)\n")


def room(free: int):
    return lambda _path: os.statvfs_result((4096, 4096, 1000, free // 4096, free // 4096, 9, 9, 9, 0, 255))


class DriveFullTests(unittest.TestCase):
    def update(self, stderr: str, code: int = 100) -> str:
        out = io.StringIO()
        with mock.patch.object(apt, "_apt_get_update",
                               return_value=subprocess.CompletedProcess([], code, "", stderr)), \
                mock.patch.object(apt, "disable_cdrom_sources"), \
                mock.patch.object(apt, "update_caramos_sources", return_value=False), \
                mock.patch.object(apt, "log_error"), contextlib.redirect_stdout(out), \
                self.assertRaises(SystemExit) as end:
            apt.apt_update()
        self.assertEqual(EXIT_APT, end.exception.code)
        return out.getvalue()

    def test_the_lists_do_not_fit(self) -> None:
        for code in (0, 100):   # apt-get update ends with 0 when it keeps the old lists
            with self.subTest(code=code):
                said = self.update(NO_ROOM, code)
                self.assertIn("Error: The drive is full.", said)
                self.assertNotIn("Could not reach", said)

    def test_no_network_is_told_as_before(self) -> None:
        said = self.update("W: Failed to fetch https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu/"
                           "dists/noble/InRelease  Temporary failure resolving 'ppa.launchpadcontent.net'\n", 0)
        self.assertIn("Could not reach the CaramOS update server", said)

    def test_an_install_that_failed_on_a_full_drive(self) -> None:
        # apt's own words are in the log only: the room that is left tells.
        self.assertTrue(apt.drive_full(statvfs=room(20 * MIB)))
        self.assertFalse(apt.drive_full(statvfs=room(2048 * MIB)))

    def test_a_folder_that_is_not_there_is_no_full_drive(self) -> None:
        self.assertFalse(apt.drive_full(statvfs=mock.Mock(side_effect=FileNotFoundError)))


if __name__ == "__main__":
    unittest.main()
