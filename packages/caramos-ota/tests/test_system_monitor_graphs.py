"""System Monitor (gnome-system-monitor) moves its Resources graphs every 200 ms over 30 points, not GNOME's 100 ms
over 60: the same last minute, half the frames. Without a graphics card driver each frame costs the desktop CPU.
Someone who set the keys keeps their choice: an override only changes the default."""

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
SCHEMA = "org.gnome.gnome-system-monitor"

# gnome-system-monitor 46's schema for the key (Ubuntu 24.04).
SCHEMA_XML = f"""<?xml version="1.0" encoding="UTF-8"?>
<schemalist>
  <schema id="{SCHEMA}" path="/org/gnome/gnome-system-monitor/">
    <key type="i" name="graph-update-interval"><range min="50" max="10000"/><default>100</default></key>
    <key type="i" name="graph-data-points"><range min="30" max="600"/><default>60</default></key>
  </schema>
</schemalist>
"""


def parser(path: Path) -> configparser.ConfigParser:
    config = configparser.ConfigParser(interpolation=None, strict=False)
    config.read(path, encoding="utf-8")
    return config


class SystemMonitorGraphTests(unittest.TestCase):
    def test_the_graphs_still_cover_a_minute_with_half_the_frames(self) -> None:
        keys = parser(OVERRIDE)[SCHEMA]
        interval, points = int(keys["graph-update-interval"]), int(keys["graph-data-points"])
        self.assertEqual(200, interval, "5 frames a second, half of GNOME's 10")
        # gsm-graph.cpp reads new values every 10 frames; load-graph.cpp spans interval * points * 10 ms.
        self.assertEqual(60, interval * points * 10 // 1000)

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
            values = [subprocess.run(["gsettings", "get", SCHEMA, key], env=env, check=True, text=True,
                                     capture_output=True).stdout.strip()
                      for key in ("graph-update-interval", "graph-data-points")]
            self.assertEqual(["200", "30"], values)


if __name__ == "__main__":
    unittest.main()
