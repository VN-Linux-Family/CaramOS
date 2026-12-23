"""How the ISO build ties in the App Center (repository VN-Linux-Family/CaramOS-app-center).

Updates from its GitHub releases are tested in test_app_center_update.py. Since 1.7.0 the ISO installs the App Center
as a package like the others (tools/build, Task 1 of phase 2e), and caramos-settings-common ships
/etc/skel/.linuxmint/mintwelcome/norun.flag (packages/caramos-desktop/tests/test_menu.py).
"""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
REPO = ROOT.parents[1]


@unittest.skipUnless((REPO / "config").is_dir(), "ISO tree is not in the source package")
class IsoIntegrationTests(unittest.TestCase):
    def test_submodule_points_at_the_app_center_repository(self) -> None:
        gitmodules = (REPO / ".gitmodules").read_text(encoding="utf-8")
        self.assertIn("path = packages/caramos-app-center", gitmodules)
        self.assertIn("url = https://github.com/VN-Linux-Family/CaramOS-app-center.git", gitmodules)

    def test_iso_enables_the_first_run_picker(self) -> None:
        self.assertTrue((REPO / "config/includes.chroot/etc/caramos-app-center/first-run").is_file())

    def test_ci_checks_out_the_submodule(self) -> None:
        workflow = (REPO / ".github/workflows/build.yml").read_text(encoding="utf-8")
        self.assertIn("submodules: true", workflow)

    def test_wps_and_chrome_are_no_longer_preinstalled(self) -> None:
        self.assertFalse((REPO / "config/hooks/live/0250-wps-office.hook.chroot").exists())
        hook = (REPO / "config/hooks/live/0100-caramos-setup.hook.chroot").read_text(encoding="utf-8")
        self.assertNotIn("google-chrome-stable_current_amd64.deb", hook)


if __name__ == "__main__":
    unittest.main()
