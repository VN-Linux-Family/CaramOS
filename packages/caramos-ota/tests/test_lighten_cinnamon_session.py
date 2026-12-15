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
wait = importlib.import_module("caramos_ota_update.migrations.20261215220000_bluetooth_waits_flameshot_dbus.migration")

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
        self.cinnamon2d = self.root / "etc/xdg/xdg-cinnamon2d/autostart"
        self.wrapper = self.root / "usr/local/libexec/caramos-blueman-applet"
        self.context = mock.Mock(dry_run=False)

    def tearDown(self) -> None:
        shutil.rmtree(self.root)

    def run_migration(self, homes: list[tuple[Path, int]] | None = None) -> None:
        # Never the real /etc, /usr, /etc/skel and /home.
        migration.run(self.context, self.system, (self.cinnamon, self.cinnamon2d), self.wrapper, homes=homes or [])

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
        # Xsession.d/60x11-common_xdg_path: /etc/xdg/xdg-$DESKTOP_SESSION, "cinnamon" or "cinnamon2d" (Software
        # Rendering).
        self.assertEqual((Path("/etc/xdg/xdg-cinnamon/autostart"), Path("/etc/xdg/xdg-cinnamon2d/autostart")),
                         migration.CINNAMON_AUTOSTART_DIRS)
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
        # The wrapper that waits for a late adapter (its behaviour: test_bluetooth_waits_flameshot_dbus).
        self.assertEqual(wait.BLUEMAN_WRAPPER_SCRIPT, self.wrapper.read_text(encoding="utf-8"))
        # The software rendering session gets the same entry.
        self.assertEqual(override, (self.cinnamon2d / "blueman.desktop").read_text(encoding="utf-8"))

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
        # cinnamon2d.session (Cinnamon, Software Rendering) requires it too.
        self.assertEqual(entry, (self.cinnamon2d / "cinnamon-killer-daemon.desktop").read_text(encoding="utf-8"))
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

    def test_dry_run_makes_no_autostart_folder(self) -> None:
        (self.system / "mintreport.desktop").write_text(MINTREPORT, encoding="utf-8")
        home = self.root / "home/an"
        (home / ".config").mkdir(parents=True)
        self.context = mock.Mock(dry_run=True)
        self.run_migration([(home, os.getuid())])
        self.assertEqual([], list((home / ".config").iterdir()))
        self.assertIn(f"would stop System Reports from starting at login: {home}/.config/autostart/mintreport.desktop",
                      self.logged())

    def test_new_folder_and_copy_belong_to_the_user(self) -> None:
        # The migration runs as root in another user's home: what it makes is given to that user (and the group of
        # their ~/.config). os.fchown is recorded, as these tests do not run as root.
        (self.system / "mintreport.desktop").write_text(MINTREPORT, encoding="utf-8")
        home = self.root / "home/an"
        (home / ".config").mkdir(parents=True)
        group = (home / ".config").stat().st_gid
        with mock.patch.object(migration.os, "fchown") as fchown:
            self.run_migration([(home, os.getuid())])
        self.assertTrue((home / ".config/autostart/mintreport.desktop").is_file())
        self.assertEqual([mock.call(mock.ANY, os.getuid(), group), mock.call(mock.ANY, os.getuid(), group)],
                         fchown.call_args_list)
        # An autostart folder that was there already is not given away again; only the new copy is.
        other = self.home("binh", None)
        with mock.patch.object(migration.os, "fchown") as fchown:
            self.run_migration([(other, os.getuid())])
        self.assertEqual(1, fchown.call_count)

    def test_a_flameshot_entry_of_another_owner_is_skipped(self) -> None:
        # Say root owns ~/.config/autostart/flameshot.desktop in the user's own folder: left alone.
        home = self.home("an")
        real_fstat = os.fstat

        def fstat(fd: int) -> os.stat_result:
            info = real_fstat(fd)
            if os.readlink(f"/proc/self/fd/{fd}").endswith("/flameshot.desktop"):
                fields = list(info)
                fields[4] = info.st_uid + 1  # st_uid
                return os.stat_result(fields)
            return info

        with mock.patch.object(migration.os, "fstat", side_effect=fstat):
            self.run_migration([(home, os.getuid())])
        self.assertEqual(FLAMESHOT, (home / ".config/autostart/flameshot.desktop").read_text(encoding="utf-8"))
        self.assertIn("not a file of its user", self.logged())

    def test_homes_are_skel_and_the_desktop_users(self) -> None:
        (self.system / "mintreport.desktop").write_text(MINTREPORT, encoding="utf-8")
        skel = self.root / "etc/skel"
        (skel / ".config/autostart").mkdir(parents=True)
        user = self.home("an")
        info = mock.Mock(pw_dir=str(user), pw_uid=os.getuid())
        with mock.patch.object(migration, "SKEL", skel), \
                mock.patch.object(migration.lighten, "_desktop_users", return_value=[info]):
            migration.run(self.context, self.system, (self.cinnamon, self.cinnamon2d), self.wrapper)
        # /etc/skel is taken as root's (uid 0): written when these tests run as root (the ISO build's CI), skipped
        # otherwise, never written as another user's.
        self.assertIn(f"{skel}/.config/autostart/mintreport.desktop", self.logged())
        if os.getuid() == 0:
            self.assertTrue((skel / ".config/autostart/mintreport.desktop").is_file())
        else:
            self.assertIn(f"skip {skel}/.config/autostart/flameshot.desktop", self.logged())
            self.assertEqual([], list((skel / ".config/autostart").iterdir()))
        self.assertTrue((user / ".config/autostart/mintreport.desktop").is_file())
        self.assertTrue((user / ".config/autostart/flameshot.desktop").read_text(encoding="utf-8")
                        .endswith("X-GNOME-Autostart-enabled=false\n"))

    def test_running_again_keeps_the_system_reports_copy(self) -> None:
        (self.system / "mintreport.desktop").write_text(MINTREPORT, encoding="utf-8")
        home = self.home("an")
        self.run_migration([(home, os.getuid())])
        copy = home / ".config/autostart/mintreport.desktop"
        first = copy.read_text(encoding="utf-8")
        inode = copy.stat().st_ino
        self.context.log.reset_mock()
        self.run_migration([(home, os.getuid())])
        self.assertEqual((first, inode), (copy.read_text(encoding="utf-8"), copy.stat().st_ino))
        self.assertIn(f"{copy}: already off, or the user's own; left alone", self.logged())

    def test_switched_off_stays_in_the_desktop_entry_group(self) -> None:
        entry = "[Desktop Entry]\nName=X\nExec=x\nX-GNOME-Autostart-enabled=true\n\n[Desktop Action New]\nExec=x -n\n"
        self.assertEqual("[Desktop Entry]\nName=X\nExec=x\n# why\nX-GNOME-Autostart-enabled=false\n\n"
                         "[Desktop Action New]\nExec=x -n\n", migration.switched_off(entry, ("Exec=x",), ("why",)))
        self.assertEqual("", migration.switched_off("[Desktop Entry]\nExec=y\n", ("Exec=x",), ("why",)))
        self.assertEqual("", migration.switched_off("[Desktop Entry]\nExec=x\nHidden = false\n", ("Exec=x",),
                                                    ("why",)))
        self.assertEqual("", migration.switched_off("Exec=x\n", ("Exec=x",), ("why",)))

    @unittest.skipUnless(ISO_FLAMESHOT.is_file(), "the repository's config/ (not in the source package)")
    def test_the_isos_entry_is_already_off(self) -> None:
        # make overlay / make quick copy the overlay again after the migrations ran in the ISO build: the overlay's
        # entry must already be the switched-off one, not turn Flameshot on again in /etc/skel.
        self.assertEqual(FLAMESHOT_OFF, ISO_FLAMESHOT.read_text(encoding="utf-8"))
        home = self.home("iso", ISO_FLAMESHOT.read_text(encoding="utf-8"))
        self.run_migration([(home, os.getuid())])
        self.assertIn("already off, or the user's own; left alone", self.logged())

    @unittest.skipUnless(ISO_SCREENSHOT_KEYS.is_file(), "the repository's config/ (not in the source package)")
    def test_super_shift_s_still_runs_flameshot_gui(self) -> None:
        # flameshot gui takes the screenshot without a Flameshot already running; Print Screen does not use it.
        text = ISO_SCREENSHOT_KEYS.read_text(encoding="utf-8")
        self.assertIn("command='flameshot gui'\nbinding=['<Super><Shift>s']", text)
        self.assertIn("command='caramos-print-screen'\nbinding=['Print']", text)


if __name__ == "__main__":
    unittest.main()
