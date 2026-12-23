"""CaramOS Looks can make its Start menus from the Cinnamenu that caramos-settings-cinnamon ships (plan-phase-2d.md,
Task 11).

Four menus of CaramOS Looks are copies of the system's Cinnamenu in the home folder with some lines changed
(customize/apply.py, start_copy). A line that is not there exactly once stops the look, or its refresh at the login
after an update of the package. On 1.x the system's files are what the migrations left; the package has two patches more
(05 and 06), and a newer Cinnamenu will come with it.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PACKAGES = Path(__file__).resolve().parents[3] / "packages"
DESKTOP = PACKAGES / "caramos-desktop"
# Last, so that no name of these folders hides one of tools/qa.
sys.path += [str(DESKTOP / "tools"), str(PACKAGES / "caramos-ota/usr/share/caramos-ota/customize")]

import spices  # noqa: E402

# No bytecode beside the app: the package would ship it (packages/caramos-ota/tests/test_customize_packaging.py).
write, sys.dont_write_bytecode = sys.dont_write_bytecode, True
import apply  # noqa: E402

sys.dont_write_bytecode = write

SOURCE = DESKTOP / "vendor/spices"
UUID = "Cinnamenu@json"
# start_copy's switches in their order: the setting that turns each menu on, and the program it adds.
MENUS = (
    (apply.START_KEY, None),
    (apply.LP_KEY, "launchpad.js"),
    (apply.WS_KEY, "winstart.js"),
    (apply.LN_KEY, "launcher.js"),
)


class LooksMenuCopiesTest(unittest.TestCase):
    def test_every_menu_fits_the_packages_cinnamenu(self) -> None:
        with tempfile.TemporaryDirectory(prefix="caramos-looks-") as temporary:
            system, user = Path(temporary, "system", UUID), Path(temporary, "home", UUID)
            system.mkdir(parents=True)
            spices.unpack(SOURCE, UUID, system)
            for patch in spices.patch_files(SOURCE, UUID):
                spices.apply_patch(patch, system)
            places = {"CMENU_SYS": system, "CMENU_USER": user, "STATE": Path(temporary, "state")}
            with mock.patch.multiple(apply, **places):
                for number, (key, program) in enumerate(MENUS):
                    with self.subTest(menu=key):
                        self.assertTrue(apply.start_copy(*(number == other for other in range(len(MENUS)))))
                        self.assertIn(key, json.loads((user / "5.8/settings-schema.json").read_text(encoding="utf-8")))
                        self.assertIn(f"'{key}'", (user / "5.8/applet.js").read_text(encoding="utf-8"))
                        if program is not None:
                            self.assertTrue((user / "5.8" / program).is_file())


if __name__ == "__main__":
    unittest.main()
