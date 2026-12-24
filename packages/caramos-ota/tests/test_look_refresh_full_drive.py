"""CaramOS Looks at the first login after an update, with a full drive: the account's applet copies stay, and the login
after there is room makes them again (TC-HO-07b, seen on a machine on 24/12/2026: the copies were taken away, could not be
written, and the refresh was marked as done, so the look's Start menu and taskbar never came back)."""

from __future__ import annotations

import os
import tempfile
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from test_customize_packaging import vendored


class FullDriveTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine, self.apply = vendored("engine"), vendored("apply")
        home = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-full-")))
        self.state = home / ".local/share/caramos/look"
        for module, name, value in (
            (self.apply, "HOME", home), (self.apply, "STATE", self.state), (self.apply, "REFRESHED", self.state / "refreshed"),
            (self.engine, "ACTIVE", home / "active.json"),
        ):
            self.enterContext(mock.patch.object(module, name, value))
        for module, name, back in (
            (self.engine, "xfce_beside", False), (self.engine, "desktop", "cinnamon"), (self.engine, "heights_again", None),
            (self.engine, "extension_files", None), (self.apply, "put_back_set_aside", None),
            (self.apply, "drop_mac_app_tiles", None), (self.apply, "mac_solid_tray", None), (self.apply, "round_app_icons", None),
        ):
            self.enterContext(mock.patch.object(module, name, return_value=back))
        self.copies = self.enterContext(mock.patch.object(self.apply, "refresh_copies", return_value=[]))

    def login(self, free: int) -> str:
        with mock.patch.object(os, "statvfs", return_value=SimpleNamespace(f_bavail=free // 4096, f_frsize=4096)), \
                redirect_stderr(StringIO()) as said:
            self.engine.refresh()
        return said.getvalue()

    def test_nothing_is_touched_and_the_next_login_tries_again(self) -> None:
        for free in (0, 20 * 1024 * 1024):
            self.assertIn("full", self.login(free))
            self.copies.assert_not_called()
            self.assertFalse(self.apply.REFRESHED.exists())

    def test_with_room_the_copies_are_made_and_the_refresh_is_done(self) -> None:
        self.assertEqual(self.login(500 * 1024 * 1024), "")
        self.copies.assert_called_once_with()
        self.assertTrue(self.apply.REFRESHED.exists())

    def test_a_home_that_cannot_be_asked_is_refreshed_as_before(self) -> None:
        """Launchpad builds without a home folder."""
        with mock.patch.object(os, "statvfs", side_effect=FileNotFoundError):
            self.engine.refresh()
        self.copies.assert_called_once_with()
        self.assertTrue(self.apply.REFRESHED.exists())


if __name__ == "__main__":
    unittest.main()
