"""The menu entry, the entry at the login and the Update Center start the program with options of their own. Each of them has
to be one that the program knows: else a click does nothing, and nobody sees why."""

from __future__ import annotations

import argparse
import configparser
import shlex
import unittest
from pathlib import Path
from unittest import mock

from caramos_upgrade import cli, window

DATA = Path(__file__).resolve().parents[1] / "data"
OTA = Path(__file__).resolve().parents[2] / "caramos-ota/usr/lib/python3/dist-packages/caramos_ota_notifier/way_back.py"


class Parsed(Exception):
    """The options were understood; nothing more is done."""


def understood(argv: list[str]) -> bool:
    real = argparse.ArgumentParser.parse_args

    def parse(self, args=None, namespace=None):
        real(self, args, namespace)
        raise Parsed

    with mock.patch.object(argparse.ArgumentParser, "parse_args", parse), mock.patch("sys.stderr"):
        try:
            cli.main(argv, euid=1000)
        except Parsed:
            return True
        except SystemExit:
            return False
    return False


class EntryTests(unittest.TestCase):
    def test_every_command_is_one_that_the_program_knows(self) -> None:
        commands = []
        for path in sorted(DATA.glob("*.desktop")):
            entry = configparser.RawConfigParser(interpolation=None)
            entry.optionxform = str
            entry.read(path, encoding="utf-8")
            commands.append((path.name, shlex.split(entry["Desktop Entry"]["Exec"])))
        commands += [(f"window.{name}", list(argv)) for name, argv in
                     (("AGAIN", window.AGAIN), ("DISARM", window.DISARM), ("GO_BACK", window.GO_BACK))]
        if OTA.exists():   # --window is behind the invitation of CaramOS 1.7 (upgrade_offer.py)
            commands += [(OTA.name, ["caramos-upgrade", option]) for option in ("--window", "--way-back")]
        for where, argv in commands:
            with self.subTest(where=where, argv=argv):
                self.assertEqual(Path(argv[0]).name, "caramos-upgrade")
                self.assertTrue(understood(argv[1:]), f"caramos-upgrade does not know {argv[1:]}")

    def test_the_taskbar_knows_the_window(self) -> None:
        """GTK names it after its file, `window`, and the taskbar of Xfce took the first entry with that word in its name: the
        icon of "Chuyển từ Windows"."""
        entry = configparser.RawConfigParser(interpolation=None)
        entry.read(DATA / "caramos-upgrade.desktop", encoding="utf-8")
        self.assertEqual(entry["Desktop Entry"]["StartupWMClass"], "caramos-upgrade")
        self.assertEqual((window.GLib.get_prgname(), window.Gdk.get_program_class()), ("caramos-upgrade", "caramos-upgrade"))


if __name__ == "__main__":
    unittest.main()
