"""The tests that need dpkg, dpkg-dev or make skip without them on a workstation, and fail in CI instead."""

from __future__ import annotations

import os
import shutil
import unittest
from unittest import mock

from .support import require_tools


class RequireToolsTests(unittest.TestCase):
    def test_skip_on_a_workstation(self) -> None:
        with mock.patch.object(shutil, "which", return_value=None), mock.patch.dict(os.environ):
            os.environ.pop("CI", None)
            with self.assertRaisesRegex(unittest.SkipTest, "not installed: dpkg, make"):
                require_tools("dpkg", "make")

    def test_fail_in_ci(self) -> None:
        with mock.patch.object(shutil, "which", return_value=None), mock.patch.dict(os.environ, {"CI": "true"}):
            with self.assertRaisesRegex(AssertionError, "not installed: dpkg: .* must run in CI"):
                require_tools("dpkg")

    def test_nothing_missing(self) -> None:
        with mock.patch.object(shutil, "which", return_value="/usr/bin/dpkg"), mock.patch.dict(os.environ, {"CI": "1"}):
            require_tools("dpkg")


if __name__ == "__main__":
    unittest.main()
