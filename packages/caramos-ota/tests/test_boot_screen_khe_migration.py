"""The boot screen "Khế động": Plymouth theme caramos-khe (this package) and migration 20261210100000."""

from __future__ import annotations

import configparser
import importlib.util
import os
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from caramos_ota_update.context import MigrationContext

ROOT = Path(__file__).parents[1]
THEME = ROOT / "usr/share/plymouth/themes/caramos-khe"
MIGRATION_PATH = (ROOT / "usr/lib/python3/dist-packages/caramos_ota_update/migrations"
                  / "20261210100000_boot_screen_khe/migration.py")


def load_migration():
    spec = importlib.util.spec_from_file_location("boot_screen_khe_test", MIGRATION_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


migration = load_migration()


def png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()[:24]
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise AssertionError(f"not a PNG file: {path}")
    return struct.unpack(">II", data[16:24])


class ThemeTests(unittest.TestCase):
    def test_the_theme_reads_its_own_folder_with_two_step(self) -> None:
        theme = configparser.ConfigParser(interpolation=None)
        theme.read(THEME / "caramos-khe.plymouth", encoding="utf-8")
        self.assertEqual("two-step", theme["Plymouth Theme"]["ModuleName"])
        self.assertEqual("/usr/share/plymouth/themes/caramos-khe", theme["two-step"]["ImageDir"])
        self.assertEqual(str(migration.MOVING), "/usr/share/plymouth/themes/caramos-khe/caramos-khe.plymouth")
        for mode in ("boot-up", "shutdown", "reboot"):
            self.assertEqual("false", theme[mode]["UseEndAnimation"])

    def test_sixty_frames_loop_in_two_seconds_and_stay_small(self) -> None:
        # Plymouth's two-step loops throbber-*.png over 2 s and redraws 30 times a second: 60 frames show each once.
        # Without an animation-*.png it takes the throbber frames as its end animation and drops the throbber.
        frames = sorted(THEME.glob("throbber-*.png"))
        self.assertEqual([f"throbber-{n:04d}.png" for n in range(1, 61)], [f.name for f in frames])
        self.assertEqual(["animation-0001.png"], [f.name for f in THEME.glob("animation-*.png")])
        self.assertFalse(list(THEME.glob("progress-*.png")))
        self.assertFalse((THEME / "watermark.png").exists())
        for frame in frames + [THEME / "animation-0001.png"]:
            self.assertEqual((240, 240), png_size(frame), frame.name)
        for prompt in ("entry.png", "bullet.png", "lock.png"):  # the password prompt of an encrypted disk
            self.assertTrue((THEME / prompt).is_file(), prompt)
        self.assertLess(sum(f.stat().st_size for f in THEME.iterdir()), 1024 * 1024)

    def test_the_package_installs_it(self) -> None:
        install = (ROOT / "debian/install").read_text(encoding="utf-8").splitlines()
        self.assertIn("usr/share/plymouth/themes/caramos-khe usr/share/plymouth/themes/", install)


class MigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        themes = Path(tmp.name) / "themes"
        for name in ("caramos/caramos.plymouth", "caramos-khe/caramos-khe.plymouth", "bgrt/bgrt.plymouth"):
            (themes / name).parent.mkdir(parents=True)
            (themes / name).write_text("[Plymouth Theme]\n", encoding="utf-8")
        self.themes = themes
        for key, value in (("THEMES", themes), ("LINK", themes / "default.plymouth"),
                           ("STILL", themes / "caramos/caramos.plymouth"),
                           ("MOVING", themes / "caramos-khe/caramos-khe.plymouth")):
            patcher = patch.object(migration, key, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.commands: list[list[str]] = []
        self.initramfs = 0

    def run_migration(self, *, dry_run: bool = False) -> None:
        def fake(args, *, allow_fail=False, env=None):
            self.commands.append(list(args))
            code = self.initramfs if args[0] == "update-initramfs" else 0
            if code and not allow_fail:
                raise AssertionError("a failing command without allow_fail")
            return subprocess.CompletedProcess(args, code, "", "update-initramfs: /boot is full")

        context = MigrationContext(dry_run=dry_run)
        with patch.object(context, "run_command", side_effect=fake):
            migration.run(context)

    def point_to(self, name: str) -> None:
        os.symlink(self.themes / name, self.themes / "default.plymouth")

    def test_the_still_khe_moves(self) -> None:
        self.point_to("caramos/caramos.plymouth")
        self.run_migration()
        link, moving = str(migration.LINK), str(migration.MOVING)
        self.assertEqual([
            ["update-alternatives", "--install", link, "default.plymouth", moving, "100"],
            ["update-alternatives", "--set", "default.plymouth", moving],
            ["update-initramfs", "-u"],
        ], self.commands)

    def test_a_boot_screen_someone_chose_stays(self) -> None:
        for chosen in ("bgrt/bgrt.plymouth", "caramos-khe/caramos-khe.plymouth"):
            with self.subTest(chosen=chosen):
                (self.themes / "default.plymouth").unlink(missing_ok=True)
                self.point_to(chosen)
                self.run_migration()
                self.assertEqual([], self.commands)

    def test_no_plymouth_or_no_theme_does_nothing(self) -> None:
        self.run_migration()  # no default.plymouth: Plymouth was removed
        self.point_to("caramos/caramos.plymouth")
        (self.themes / "caramos-khe/caramos-khe.plymouth").unlink()
        self.run_migration()
        self.assertEqual([], self.commands)

    def test_a_full_boot_does_not_stop_the_update(self) -> None:
        self.point_to("caramos/caramos.plymouth")
        self.initramfs = 1
        self.run_migration()
        self.assertEqual(["update-initramfs", "-u"], self.commands[-1])


if __name__ == "__main__":
    unittest.main()
