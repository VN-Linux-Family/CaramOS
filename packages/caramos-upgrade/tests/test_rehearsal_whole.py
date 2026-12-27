"""A whole rehearsal through rehearse.command(), as `caramos-upgrade --rehearse` starts it: the process in its namespaces, the
overlays, the real apt and dpkg in the copy, an account, the verdict. On a small CaramOS that is made for it
(small_caramos.py) and is the / of these processes.

It needs root and real mounts, and runs only with CARAMOS_CONVERT_TRIAL=1, as the same tests of caramos-convert do.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path


@unittest.skipUnless(os.environ.get("CARAMOS_CONVERT_TRIAL") == "1", "needs root and real mounts: only with CARAMOS_CONVERT_TRIAL=1")
class WholeTests(unittest.TestCase):
    maxDiff = None

    def rehearse(self, postinst: str = ":") -> dict:
        """`postinst`: what the new version of an app does."""
        done = subprocess.run(["unshare", "--mount", "--propagation", "private", sys.executable, "-B",
                               str(Path(__file__).with_name("small_caramos.py")), json.dumps({"postinst": postinst})],
                              capture_output=True, text=True, check=False)
        self.assertTrue(done.stdout.strip(), done.stderr)
        said = json.loads(done.stdout.splitlines()[-1])
        self.assertEqual([], said["changed"], "the computer itself")
        self.assertFalse(said["left"])
        return said

    def test_all_is_well(self) -> None:
        said = self.rehearse("/usr/lib/grub/grub-multi-install --target=x86_64-efi")
        log = "\n".join(said["log"])
        self.assertEqual([], said["lines"], log)
        self.assertEqual(100, said["bar"][1])
        self.assertGreater(said["numbers"]["written"], 0)
        self.assertIn("the copy stands: /", log)
        self.assertIn("the boot loader, in the copy only: /usr/sbin/update-grub", log)
        self.assertIn("the boot loader, in the copy only: /usr/lib/grub/grub-multi-install --target=x86_64-efi", log)
        self.assertIn("the account lan: 1 settings, ", log)

    def test_what_a_package_can_do(self) -> None:
        said = self.rehearse("rm -f /usr/share/applications/firefox.desktop /srv/family/photos.txt /home/lan/Documents/thesis.odt")
        self.assertEqual(["lost-app lan firefox.desktop", "place lan /home/lan/Documents/thesis.odt", "system /srv/family/photos.txt",
                          "system /usr/share/applications/firefox.desktop"], sorted(said["lines"]), "\n".join(said["log"]))

    def test_a_package_that_fails(self) -> None:
        said = self.rehearse("echo it says no >&2; exit 3")
        self.assertEqual(["package app"], said["lines"])
        self.assertIn("it says no", "\n".join(said["log"]))


if __name__ == "__main__":
    unittest.main()
