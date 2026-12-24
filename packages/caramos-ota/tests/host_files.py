"""The files of the computer the tests run on that the engine would read: never those of the host.

A check reads /etc/caramos-release after the packages (cli.release_now). On a developer's computer from CaramOS that
file holds its own version, and a test then took the host's version for one that branding had just written (review
of before-1701e, m4)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock


def keep_host_files_out() -> None:
    """setUpModule of a test module that runs `caramos-ota --check` or `--upgrade`: notices.RELEASE_FILE is a file
    that does not exist, as on the computers of the pull request checks. A test that wants one patches it itself."""

    from caramos_ota import notices

    folder = tempfile.TemporaryDirectory(prefix="no-host-release-")
    patcher = mock.patch.object(notices, "RELEASE_FILE", Path(folder.name) / "caramos-release")
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)
    unittest.addModuleCleanup(folder.cleanup)
