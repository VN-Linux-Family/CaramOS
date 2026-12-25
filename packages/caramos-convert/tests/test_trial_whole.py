"""A whole rehearsal through rehearse.command(), as the engine starts it (design 4.6; TC-CONV-18, TC-CONV-19): the process in
its namespaces, the overlays, the real apt and dpkg in the copy, an account that logs in and goes back, the verdict. On a
small Linux Mint that is made for it (small_mint.py) and is the / of these processes.

As RealTests in test_trial.py it needs root and real mounts, and runs only with CARAMOS_CONVERT_TRIAL=1.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

import whole
from test_trial import REAL

SMALL_MINT = Path(__file__).with_name("small_mint.py")


@unittest.skipUnless(REAL, "needs root and real mounts: only with CARAMOS_CONVERT_TRIAL=1")
class WholeTests(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        if os.geteuid() != 0:
            raise AssertionError("CARAMOS_CONVERT_TRIAL=1 needs root")

    def rehearse(self, postinst: str = "", real: bool = False) -> dict:
        """`postinst`: what the one of caramos-branding does besides its work. `real`: CaramOS's own packages instead."""
        done = subprocess.run(["unshare", "--mount", "--propagation", "private", sys.executable, "-B", str(SMALL_MINT),
                               json.dumps({"postinst": postinst, "real": real})], capture_output=True, text=True, check=False)
        self.assertTrue(done.stdout.strip(), done.stderr)
        said = json.loads(done.stdout.splitlines()[-1])
        self.assertEqual([], said["changed"], "the computer itself")
        self.assertFalse(said["left"])
        return said

    def assert_well(self, said: dict) -> str:
        log = "\n".join(said["log"])
        self.assertIsNone(said["result"], log)
        self.assertEqual(100, said["bar"][1])
        self.assertIn("the copy stands: /", log)
        for what in ("convert", "back"):
            self.assertRegex(log, rf"the account lan, {what}: [0-9.]+ seconds: well")
        # It really was converted: its own files were saved first, and then its panel went.
        self.assertRegex(log, r"removed: /home/lan/\.config/xfce4/panel/launcher-1/1\.desktop")
        self.assertRegex(log, r"added: /home/lan/\.local/share/caramos/before-caramos/info\.json")
        return log

    def test_all_is_well(self) -> None:
        self.assertIn("the boot loader, in the copy only: /usr/sbin/update-grub", self.assert_well(self.rehearse()))

    def test_the_signed_grub_of_a_computer_with_uefi(self) -> None:
        """Its postinst calls this program, which looks for the partition that the computer starts from. The copy has none."""
        call = "/usr/lib/grub/grub-multi-install --target=x86_64-efi"
        self.assertTrue(os.path.exists(call.split()[0]), "this machine has no grub-common")
        self.assertIn(f"the boot loader, in the copy only: {call}", self.assert_well(self.rehearse(call)))

    def test_caramos_s_own_packages(self) -> None:
        """The .deb files of this checkout with their real scripts, caramos-ota's too: no false alarm."""
        # Their own numbers, which no stand-in of small_mint.py has: 2.0.0~test0 in a noble build of a tree of 2.x.
        debs = {name: next(whole.given(whole.DESKTOP_DEBS).glob(f"{name}_*_all.deb"))
                for name in ("caramos-branding", "caramos-settings-common")}
        debs["caramos-ota"] = whole.given(whole.OTA_DEB)
        log = self.assert_well(self.rehearse(real=True))
        for name, deb in debs.items():
            self.assertIn(f"Setting up {name} ({whole.control(deb, 'Version')}) ...", log)

    def test_a_package_that_fails(self) -> None:
        said = self.rehearse("echo it says no >&2\nexit 3")
        self.assertEqual(("rehearsal", "package caramos-branding"), (said["result"]["code"], said["result"]["detail"]))
        self.assertIn("it says no", "\n".join(said["log"]))

    def test_a_package_that_deletes_what_is_somebodys(self) -> None:
        said = self.rehearse("rm -f /home/lan/Documents/thesis.odt /srv/family/photos.txt")
        self.assertIsNotNone(said["result"], "\n".join(said["log"]))
        self.assertEqual(["place lan /home/lan/Documents/thesis.odt", "system /srv/family/photos.txt"],
                         sorted(said["result"]["detail"].splitlines()))


if __name__ == "__main__":
    unittest.main()
