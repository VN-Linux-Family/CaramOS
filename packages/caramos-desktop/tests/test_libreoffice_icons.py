"""LibreOffice's icons on Cinnamon can be read, on a light and on a dark background.

cinnamon-session sets GNOME_DESKTOP_SESSION_ID, and LibreOffice takes the session for GNOME. There it wants the icon sets
"elementary" (light) and "sukapura_dark" (dark), which Ubuntu does not install with it, and takes the first set that the
file system lists, the same one in both modes: B, I and U black on a dark bar on one computer, white on a light one on
another. In a session it knows as Xfce it takes "colibre" and "colibre_dark", which it always has, and follows the mode.

Ubuntu's /usr/lib/libreoffice/program/soffice reads the file `ooenv` beside it, if there is one, before it starts.
"""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

ENVIRONMENT = (Path(__file__).resolve().parents[1]
               / "payload/caramos-settings-cinnamon/usr/lib/libreoffice/program/ooenv")
# The lines of Ubuntu's soffice (24.2.7 and 26.2.7) that read the file, and the program that it starts.
SOFFICE = """#!/bin/sh
sd_prog=$(dirname "$0")
if [ -e "${sd_prog}/ooenv" ] ; then
    . "${sd_prog}/ooenv"
fi
exec "$sd_prog/oosplash" "$@"
"""
GNOME = {"GNOME_DESKTOP_SESSION_ID": "this-is-deprecated"}


class LibreOfficeIconTests(unittest.TestCase):
    def session(self, **environ: str) -> str:
        """The desktop that LibreOffice is told, "" for none."""
        folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-libreoffice-")))
        for name, text in (("soffice", SOFFICE), ("oosplash", '#!/bin/sh\necho "$1: ${OOO_FORCE_DESKTOP-}"\n')):
            (folder / name).write_text(text, encoding="utf-8")
            (folder / name).chmod(0o755)
        (folder / "ooenv").symlink_to(ENVIRONMENT)
        done = subprocess.run([folder / "soffice", "--writer"], env={"PATH": "/usr/bin:/bin", **environ},
                              capture_output=True, text=True, timeout=30, check=True)
        self.assertEqual("", done.stderr)
        word, _, desktop = done.stdout.rstrip("\n").partition(": ")
        self.assertEqual("--writer", word)
        return desktop

    def test_on_cinnamon_it_takes_the_icons_it_has(self) -> None:
        for desktop in ("X-Cinnamon", "X-Cinnamon:GNOME"):  # "cinnamon2d" and Wayland have the first name too
            with self.subTest(desktop=desktop):
                self.assertEqual("xfce", self.session(XDG_CURRENT_DESKTOP=desktop, **GNOME))

    def test_other_desktops_are_left_alone(self) -> None:
        for environ in ({"XDG_CURRENT_DESKTOP": "XFCE"}, {"XDG_CURRENT_DESKTOP": "GNOME", **GNOME}, {}):
            with self.subTest(environ=environ):
                self.assertEqual("", self.session(**environ))

    def test_what_a_person_has_set_stays(self) -> None:
        self.assertEqual("gnome", self.session(XDG_CURRENT_DESKTOP="X-Cinnamon", OOO_FORCE_DESKTOP="gnome", **GNOME))


if __name__ == "__main__":
    unittest.main()
