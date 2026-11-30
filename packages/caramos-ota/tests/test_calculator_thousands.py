"""Calculator (gnome-calculator) groups the digits of long numbers by default (ticket H-1235): the package's gschema
override makes org.gnome.calculator show-thousands true. GNOME's default is false, and someone who set the key keeps
their choice, because an override only changes the default."""

from __future__ import annotations

import configparser
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
OVERRIDE = ROOT / "usr/share/glib-2.0/schemas/60_caramos-ota.gschema.override"
ISO_OVERRIDE = REPO / "config/includes.chroot/usr/share/glib-2.0/schemas/99_caramos.gschema.override"
SCHEMA = "org.gnome.calculator"

# gnome-calculator's schema for the key (Ubuntu 24.04): its default does not group the digits.
SCHEMA_XML = f"""<?xml version="1.0" encoding="UTF-8"?>
<schemalist>
  <schema id="{SCHEMA}" path="/org/gnome/calculator/">
    <key type="b" name="show-thousands"><default>false</default><summary></summary></key>
  </schema>
</schemalist>
"""


def parser(path: Path) -> configparser.ConfigParser:
    config = configparser.ConfigParser(interpolation=None, strict=False)
    config.read(path, encoding="utf-8")
    return config


class CalculatorThousandsTests(unittest.TestCase):
    def test_the_package_groups_the_digits(self) -> None:
        self.assertEqual("true", parser(OVERRIDE)[SCHEMA]["show-thousands"])

    @unittest.skipUnless(ISO_OVERRIDE.exists(), "the source package has no config/")
    def test_the_iso_does_not_take_it_back(self) -> None:
        # 99_caramos sorts after 60_caramos-ota, so a value there would win.
        self.assertNotIn(SCHEMA, parser(ISO_OVERRIDE))

    @unittest.skipUnless(shutil.which("glib-compile-schemas") and shutil.which("gsettings"), "GLib tools unavailable")
    def test_glib_reads_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / f"{SCHEMA}.gschema.xml").write_text(SCHEMA_XML, encoding="utf-8")
            groups = OVERRIDE.read_text(encoding="utf-8").split("\n[")
            ours = "[" + next(group for group in groups if group.startswith(SCHEMA + "]"))
            (directory / "60_caramos-ota.gschema.override").write_text(ours, encoding="utf-8")
            subprocess.run(["glib-compile-schemas", "--strict", str(directory)], check=True, capture_output=True)
            env = dict(os.environ, GSETTINGS_SCHEMA_DIR=str(directory), GSETTINGS_BACKEND="memory")
            value = subprocess.run(["gsettings", "get", SCHEMA, "show-thousands"], env=env, check=True, text=True,
                                   capture_output=True).stdout.strip()
            self.assertEqual("true", value)


if __name__ == "__main__":
    unittest.main()
