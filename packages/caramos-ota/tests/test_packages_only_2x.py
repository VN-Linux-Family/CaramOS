"""Every version of CaramOS 2.x is packages only. What test_packages_only_release.py says of a 1.7 computer whose version
has no migration holds there too, first of all: with "Automatic updates" off it waits until somebody clicks Update."""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

import test_packages_only_release as of_1x
from caramos_ota import auto_update, cli, series
from caramos_ota import release as ota_release
from caramos_ota.models import ReleaseInfo
from caramos_ota_update import seed

REAL_ON_PACKAGES = seed.runs_on_packages
OLD, NEW = "2.0.0", "2.0.0.1"


def _begun_on_1x(self: unittest.TestCase) -> None:
    self.skipTest("a computer of 2.x has no migration, runs on packages and hands nothing over: test_computer_2x.py")


class PackagesOnly2xTests(of_1x.PackagesOnlyTests):
    def setUp(self) -> None:
        resolute = series.BY_UBUNTU["resolute"]
        for module, name, value in ((of_1x, "OLD", OLD), (of_1x, "NEW", NEW),
                                    (series, "here", lambda root=Path("/"): resolute)):
            self.enterContext(mock.patch.object(module, name, value))
        super().setUp()
        for module in (cli, ota_release):
            self.enterContext(mock.patch.object(module, "detect_caramos", side_effect=lambda: ReleaseInfo(
                name="CaramOS", version=self.version, codename="resolute", channel="stable")))
        # The computer says it itself, by its series.
        self.enterContext(mock.patch.object(seed, "runs_on_packages", REAL_ON_PACKAGES))
        self.enterContext(mock.patch.object(auto_update, "keep_desktop_packages"))   # its test: test_computer_2x.py

    test_on_with_a_migration_left_the_automatic_update_tells = _begun_on_1x
    test_off_a_computer_that_does_not_run_on_packages_is_as_before = _begun_on_1x
    test_a_begun_handover_goes_on_after_packages_that_fail = _begun_on_1x


def load_tests(loader: unittest.TestLoader, _tests: unittest.TestSuite, _pattern: str | None) -> unittest.TestSuite:
    return loader.loadTestsFromTestCase(PackagesOnly2xTests)


if __name__ == "__main__":
    unittest.main()
