"""CaramOS Cinnamon: System Reports, Flameshot and cinnamon-killer-daemon no longer start at login, and the Bluetooth
applet only where there is Bluetooth, as on the Xfce edition (cinnamon lighter, step 2; the owner, 2026-12-13, for
cinnamon-killer-daemon)."""

from __future__ import annotations

import importlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MIGRATION_ID = "20261215210000_lighten_cinnamon_session"
FOLDER = ROOT / "usr/lib/python3/dist-packages/caramos_ota_update/migrations" / MIGRATION_ID
migration = importlib.import_module(f"caramos_ota_update.migrations.{MIGRATION_ID}.migration")

BLUEMAN = """[Desktop Entry]
Name[vi]=Blueman
Name=Blueman Applet
Comment=Blueman Bluetooth Manager
Icon=blueman
Exec=blueman-applet
Terminal=false
Type=Application
Categories=
"""
# /etc/xdg/autostart/mintreport.desktop of mintreport 1.6.0 (most translations left out).
MINTREPORT = """[Desktop Entry]
Encoding=UTF-8
Name=System Reports
Name[vi]=Báo cáo hệ thống
Comment=Troubleshoot problems
Comment[vi]=Xử lý các vấn đề
Exec=mintreport-tray
Icon=mintreport
Terminal=false
Type=Application
Categories=
X-GNOME-Autostart-Delay=40
X-MATE-Autostart-Delay=40
"""
# /etc/skel/.config/autostart/flameshot.desktop of the ISO (config/includes.chroot), copied into every home.
FLAMESHOT = """[Desktop Entry]
Name=Flameshot
Comment=Screenshot tool
# Flameshot paints with QPainter; Qt's OpenGL integration would load Mesa and LLVM (~22 MiB).
Exec=env QT_XCB_GL_INTEGRATION=none /usr/bin/flameshot
Terminal=false
Type=Application
X-GNOME-Autostart-enabled=true
"""
FLAMESHOT_OFF = """[Desktop Entry]
Name=Flameshot
Comment=Screenshot tool
# Flameshot paints with QPainter; Qt's OpenGL integration would load Mesa and LLVM (~22 MiB).
Exec=env QT_XCB_GL_INTEGRATION=none /usr/bin/flameshot
Terminal=false
Type=Application
# CaramOS (caramos-ota): Flameshot does not wait in the background from login (~26 MiB). Super+Shift+S
# starts it when it is needed. Startup Applications can switch this on again.
X-GNOME-Autostart-enabled=false
"""


def parse(text: str) -> dict[str, str]:
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line and not line.startswith("#"))


ISO_FLAMESHOT = ROOT.parents[1] / "config/includes.chroot/etc/skel/.config/autostart/flameshot.desktop"
ISO_SCREENSHOT_KEYS = ROOT.parents[1] / "config/includes.chroot/etc/dconf/db/local.d/02-caramos-screenshot-keys"


class LightenCinnamonTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.system = self.root / "etc/xdg/autostart"
        self.system.mkdir(parents=True)
        self.cinnamon = self.root / "etc/xdg/xdg-cinnamon/autostart"
        self.wrapper = self.root / "usr/local/libexec/caramos-blueman-applet"
        self.context = mock.Mock(dry_run=False)

    def tearDown(self) -> None:
        shutil.rmtree(self.root)

    def run_migration(self, homes: list[tuple[Path, int]] | None = None) -> None:
        # Never the real /etc, /usr, /etc/skel and /home.
        migration.run(self.context, self.system, self.cinnamon, self.wrapper, homes=homes or [])

    def home(self, name: str, entry: str | None = FLAMESHOT) -> Path:
        home = self.root / "home" / name
        (home / ".config/autostart").mkdir(parents=True)
        if entry is not None:
            path = home / ".config/autostart/flameshot.desktop"
            path.write_text(entry, encoding="utf-8")
            path.chmod(0o644)
        return home

    def logged(self) -> str:
        return "\n".join(str(call.args[0]) for call in self.context.log.call_args_list)

    def test_only_on_cinnamon_and_at_any_time(self) -> None:
        manifest = json.loads((FOLDER / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(["cinnamon"], manifest["desktops"])
        self.assertEqual("anytime", manifest["unattended"])
        self.assertEqual(len(manifest["release_notes_vi"]), len(manifest["release_notes_en"]))

    def test_the_overrides_go_where_cinnamon_looks_first(self) -> None:
        self.assertEqual(Path("/etc/xdg/xdg-cinnamon/autostart"), migration.CINNAMON_AUTOSTART)
        self.assertEqual(Path("/usr/local/libexec/caramos-blueman-applet"), migration.BLUEMAN_WRAPPER)

    def test_system_reports_switched_off_in_startup_applications(self) -> None:
        (self.system / "mintreport.desktop").write_text(MINTREPORT, encoding="utf-8")
        homes = [self.home("an"), self.home("binh", None)]
        self.run_migration([(home, os.getuid()) for home in homes])
        expected = (MINTREPORT + "# CaramOS (caramos-ota): a copy of /etc/xdg/autostart/mintreport.desktop, switched "
                    "off as Startup Applications\n# does it. The System Reports tray icon (~30 MiB) does not start at "
                    "login; System Reports is in the menu.\n# Switching it on again in Startup Applications removes "
                    "this file.\nX-GNOME-Autostart-enabled=false\n")
        for home in homes:
            copy = home / ".config/autostart/mintreport.desktop"
            self.assertEqual(expected, copy.read_text(encoding="utf-8"))
            self.assertEqual(0o644, copy.stat().st_mode & 0o777)
            self.assertEqual(os.getuid(), copy.stat().st_uid)
            self.assertEqual([], [p.name for p in copy.parent.iterdir() if p.name.startswith(".")])
        # Not in /etc/xdg/xdg-cinnamon/autostart: Startup Applications could not switch that one on again.
        self.assertFalse((self.cinnamon / "mintreport.desktop").exists())
        # Switching it on in Startup Applications gives the package's entry again, which it then deletes.
        switched_on = expected.replace("X-GNOME-Autostart-enabled=false", "X-GNOME-Autostart-enabled=true")
        self.assertEqual({k: v for k, v in parse(MINTREPORT).items()},
                         {k: v for k, v in parse(switched_on).items() if k != "X-GNOME-Autostart-enabled"})
        self.run_migration([(home, os.getuid()) for home in homes])
        self.assertEqual(expected, (homes[0] / ".config/autostart/mintreport.desktop").read_text(encoding="utf-8"))

    def test_system_reports_of_the_user_are_left_alone(self) -> None:
        (self.system / "mintreport.desktop").write_text(MINTREPORT, encoding="utf-8")
        own = MINTREPORT + "X-GNOME-Autostart-enabled=true\n"
        home = self.home("an")
        (home / ".config/autostart/mintreport.desktop").write_text(own, encoding="utf-8")
        self.run_migration([(home, os.getuid())])
        self.assertEqual(own, (home / ".config/autostart/mintreport.desktop").read_text(encoding="utf-8"))

    def test_system_reports_autostart_folder_made_when_missing(self) -> None:
        (self.system / "mintreport.desktop").write_text(MINTREPORT, encoding="utf-8")
        home = self.root / "home/an"
        (home / ".config").mkdir(parents=True)
        bare = self.root / "home/bare"
        bare.mkdir(parents=True)
        self.run_migration([(home, os.getuid()), (bare, os.getuid())])
        self.assertTrue((home / ".config/autostart/mintreport.desktop").is_file())
        self.assertEqual(0o755, (home / ".config/autostart").stat().st_mode & 0o777)
        self.assertFalse((bare / ".config").exists(), "no ~/.config: nothing is made")

    def test_system_reports_changed_by_someone_is_left_alone(self) -> None:
        home = self.home("an", None)
        for changed in (MINTREPORT.replace("Exec=mintreport-tray", "Exec=mintreport-tray --debug"),
                        MINTREPORT + "X-GNOME-Autostart-enabled=false\n", MINTREPORT + "Hidden=true\n"):
            (self.system / "mintreport.desktop").write_text(changed, encoding="utf-8")
            self.run_migration([(home, os.getuid())])
            self.assertFalse((home / ".config/autostart/mintreport.desktop").exists())
        (self.system / "mintreport.desktop").unlink()
        self.run_migration([(home, os.getuid())])
        self.assertIn(f"no {self.system / 'mintreport.desktop'}", self.logged())

    def test_bluetooth_applet_only_with_an_adapter(self) -> None:
        (self.system / "blueman.desktop").write_text(BLUEMAN, encoding="utf-8")
        self.run_migration()
        override = (self.cinnamon / "blueman.desktop").read_text(encoding="utf-8")
        self.assertIn("Exec=/usr/local/libexec/caramos-blueman-applet\n", override)
        self.assertIn("Name=Blueman Applet\n", override)
        self.assertNotIn("Exec=blueman-applet", override)
        self.assertNotIn("X-GNOME-Autostart-enabled", override)  # on in Startup Applications
        self.assertTrue(os.access(self.wrapper, os.X_OK))
        # The wrapper against a fake /sys/class/bluetooth and a fake blueman-applet that leaves a mark.
        sysfs, bin_dir = self.root / "sys-bluetooth", self.root / "bin"
        sysfs.mkdir()
        bin_dir.mkdir()
        mark = self.root / "started"
        applet = bin_dir / "blueman-applet"
        applet.write_text(f"#!/bin/sh\necho \"$@\" > {mark}\n", encoding="utf-8")
        applet.chmod(0o755)
        script = self.root / "wrapper.sh"
        script.write_text(self.wrapper.read_text(encoding="utf-8").replace("/sys/class/bluetooth", str(sysfs)),
                          encoding="utf-8")

        def start() -> int:
            return subprocess.run(["/bin/sh", str(script), "--x"], env={"PATH": str(bin_dir)},
                                  timeout=10).returncode

        self.assertEqual(0, start())
        self.assertFalse(mark.exists(), "no adapter: no applet")
        (sysfs / "hci0").mkdir()
        self.assertEqual(0, start())
        self.assertEqual("--x\n", mark.read_text(encoding="utf-8"), "an adapter: the applet starts")

    def test_unexpected_bluetooth_entry_is_left_alone(self) -> None:
        (self.system / "blueman.desktop").write_text(BLUEMAN.replace("Exec=blueman-applet", "Exec=other"),
                                                    encoding="utf-8")
        self.run_migration()
        self.assertFalse((self.cinnamon / "blueman.desktop").exists())
        self.assertFalse(self.wrapper.exists())

    def test_killer_daemon_hidden_where_cinnamon_session_finds_it_first(self) -> None:
        self.run_migration()
        entry = (self.cinnamon / "cinnamon-killer-daemon.desktop").read_text(encoding="utf-8")
        self.assertEqual(migration.KILLER_ENTRY, entry)
        lines = entry.splitlines()
        self.assertEqual("[Desktop Entry]", lines[0])
        for line in ("Hidden=true", "NoDisplay=true", "Exec=cinnamon-killer-daemon", "Type=Application"):
            self.assertIn(line, lines)

    def test_flameshot_switched_off_in_every_home(self) -> None:
        old = FLAMESHOT.replace("Exec=env QT_XCB_GL_INTEGRATION=none /usr/bin/flameshot", "Exec=/usr/bin/flameshot")
        without_key = FLAMESHOT.replace("X-GNOME-Autostart-enabled=true\n", "")
        homes = {name: self.home(name, entry) for name, entry in
                 (("an", FLAMESHOT), ("binh", old), ("chi", without_key))}
        self.run_migration([(home, os.getuid()) for home in homes.values()])
        for name, home in homes.items():
            path = home / ".config/autostart/flameshot.desktop"
            text = path.read_text(encoding="utf-8")
            self.assertTrue(text.endswith("X-GNOME-Autostart-enabled=false\n"), name)
            self.assertEqual(1, text.count("X-GNOME-Autostart-enabled"), name)
            self.assertEqual(0o644, path.stat().st_mode & 0o777)
            self.assertEqual([], [p.name for p in path.parent.iterdir() if p.name != "flameshot.desktop"])
        self.assertEqual(FLAMESHOT_OFF, (homes["an"] / ".config/autostart/flameshot.desktop").read_text("utf-8"))
        self.assertIn("Exec=/usr/bin/flameshot\n", (homes["binh"] / ".config/autostart/flameshot.desktop")
                      .read_text(encoding="utf-8"))
        # Again: nothing changes.
        self.context.log.reset_mock()
        self.run_migration([(homes["an"], os.getuid())])
        self.assertEqual(FLAMESHOT_OFF, (homes["an"] / ".config/autostart/flameshot.desktop").read_text("utf-8"))
        self.assertIn("already off, or the user's own; left alone", self.logged())

    def test_flameshot_entries_of_the_user_are_left_alone(self) -> None:
        entries = {
            "own-command": FLAMESHOT.replace("/usr/bin/flameshot", "/usr/bin/flameshot --debug"),
            "removed": FLAMESHOT + "Hidden=true\n",
            "switched-off": FLAMESHOT.replace("enabled=true", "enabled=false"),
        }
        for name, entry in entries.items():
            home = self.home(name, entry)
            self.run_migration([(home, os.getuid())])
            self.assertEqual(entry, (home / ".config/autostart/flameshot.desktop").read_text(encoding="utf-8"))
        nothing = self.home("nothing", None)
        self.run_migration([(nothing, os.getuid())])
        self.assertEqual([], list((nothing / ".config/autostart").iterdir()))

    def test_flameshot_follows_no_link_and_only_the_users_files(self) -> None:
        elsewhere = self.home("elsewhere")
        linked = self.root / "home" / "linked"
        (linked / ".config").mkdir(parents=True)
        (linked / ".config/autostart").symlink_to(elsewhere / ".config/autostart")
        self.run_migration([(linked, os.getuid()), (self.home("other-user"), os.getuid() + 1)])
        for home in (elsewhere, self.root / "home/other-user"):
            self.assertEqual(FLAMESHOT, (home / ".config/autostart/flameshot.desktop").read_text(encoding="utf-8"))
        self.assertIn("(a symbolic link?)", self.logged())

    def test_dry_run_changes_nothing(self) -> None:
        (self.system / "mintreport.desktop").write_text(MINTREPORT, encoding="utf-8")
        (self.system / "blueman.desktop").write_text(BLUEMAN, encoding="utf-8")
        home = self.home("an")
        self.context = mock.Mock(dry_run=True)
        self.run_migration([(home, os.getuid())])
        self.assertEqual(FLAMESHOT, (home / ".config/autostart/flameshot.desktop").read_text(encoding="utf-8"))
        self.assertFalse((home / ".config/autostart/mintreport.desktop").exists())
        self.assertFalse(self.cinnamon.exists())
        self.assertFalse(self.wrapper.exists())

    def test_switched_off_stays_in_the_desktop_entry_group(self) -> None:
        entry = "[Desktop Entry]\nName=X\nExec=x\nX-GNOME-Autostart-enabled=true\n\n[Desktop Action New]\nExec=x -n\n"
        self.assertEqual("[Desktop Entry]\nName=X\nExec=x\n# why\nX-GNOME-Autostart-enabled=false\n\n"
                         "[Desktop Action New]\nExec=x -n\n", migration.switched_off(entry, ("Exec=x",), ("why",)))
        self.assertEqual("", migration.switched_off("[Desktop Entry]\nExec=y\n", ("Exec=x",), ("why",)))
        self.assertEqual("", migration.switched_off("[Desktop Entry]\nExec=x\nHidden = false\n", ("Exec=x",),
                                                    ("why",)))
        self.assertEqual("", migration.switched_off("Exec=x\n", ("Exec=x",), ("why",)))

    @unittest.skipUnless(ISO_FLAMESHOT.is_file(), "the repository's config/ (not in the source package)")
    def test_the_isos_entry_is_recognised(self) -> None:
        home = self.home("iso", ISO_FLAMESHOT.read_text(encoding="utf-8"))
        self.run_migration([(home, os.getuid())])
        self.assertTrue((home / ".config/autostart/flameshot.desktop").read_text(encoding="utf-8")
                        .endswith("X-GNOME-Autostart-enabled=false\n"))

    @unittest.skipUnless(ISO_SCREENSHOT_KEYS.is_file(), "the repository's config/ (not in the source package)")
    def test_super_shift_s_still_runs_flameshot_gui(self) -> None:
        # flameshot gui takes the screenshot without a Flameshot already running; Print Screen does not use it.
        text = ISO_SCREENSHOT_KEYS.read_text(encoding="utf-8")
        self.assertIn("command='flameshot gui'\nbinding=['<Super><Shift>s']", text)
        self.assertIn("command='caramos-print-screen'\nbinding=['Print']", text)


if __name__ == "__main__":
    unittest.main()
