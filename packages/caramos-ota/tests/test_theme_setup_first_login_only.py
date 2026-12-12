"""Migration 20261212160000_theme_setup_first_login_only: CaramOS's theme setup starts at an account's first login
only, as meant.

/etc/xdg/autostart/caramos-theme.desktop came from the ISO with "AutostartCondition=unless-exists
.config/caramos-theme-applied". The session reads a relative path there from the account's config folder (~/.config),
so it looked for ~/.config/.config/caramos-theme-applied, which nothing writes, and started the entry at every login;
caramos-theme-apply then stopped at once on its own marker, ~/.config/caramos-theme-applied."""

from __future__ import annotations

import importlib
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update.context import MigrationContext

migration = importlib.import_module(
    "caramos_ota_update.migrations.20261212160000_theme_setup_first_login_only.migration")
FOLDER = Path(migration.__file__).parent
REPO_CONFIG = Path(__file__).resolve().parents[3] / "config"

# The file of CaramOS 1.5.4 (ISO), as on caram1.5.4.
ENTRY_1_5_4 = """[Desktop Entry]
Type=Application
Name=CaramOS Theme Applier
Comment=Apply custom themes on first boot
Exec=/usr/bin/caramos-theme-apply
AutostartCondition=unless-exists .config/caramos-theme-applied
X-GNOME-Autostart-Phase=Desktop
NoDisplay=true
# Cinnamon only: it writes Cinnamon settings. The Xfce edition gets its theme from /etc/xdg/caramos-xfce.
OnlyShowIn=X-Cinnamon;
"""


class FixedTests(unittest.TestCase):
    def test_the_condition_names_the_marker_itself(self) -> None:
        self.assertEqual(ENTRY_1_5_4.replace("unless-exists .config/caramos-theme-applied",
                                             "unless-exists caramos-theme-applied"),
                         migration.fixed(ENTRY_1_5_4))

    def test_only_that_line_changes(self) -> None:
        # An entry from before 1.4.0 (no OnlyShowIn) or with a change of someone's own keeps the rest as it is.
        own = ENTRY_1_5_4.replace("OnlyShowIn=X-Cinnamon;\n", "").replace("Phase=Desktop", "Phase=Applications")
        fixed = migration.fixed(own)
        self.assertIn("\nAutostartCondition=unless-exists caramos-theme-applied\n", fixed)
        self.assertEqual(own.replace(".config/caramos-theme-applied", "caramos-theme-applied"), fixed)

    def test_nothing_to_change(self) -> None:
        self.assertEqual("", migration.fixed(migration.fixed(ENTRY_1_5_4)))
        self.assertEqual("", migration.fixed(ENTRY_1_5_4.replace(
            "AutostartCondition=unless-exists .config/caramos-theme-applied\n", "")))
        # Another condition is someone's own choice.
        self.assertEqual("", migration.fixed(ENTRY_1_5_4.replace(".config/caramos-theme-applied", "my-marker")))


class RunTests(unittest.TestCase):
    def run_on(self, text: str | None) -> tuple[Path, list[str]]:
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = tmp / "etc/xdg/autostart/caramos-theme.desktop"
        if text is not None:
            path.parent.mkdir(parents=True)
            path.write_text(text, encoding="utf-8")
            path.chmod(0o644)
        logged: list[str] = []
        with mock.patch.object(migration, "ENTRY", path), \
                mock.patch.object(MigrationContext, "log", lambda self, message: logged.append(message)):
            migration.run(MigrationContext())
        return path, logged

    def test_the_iso_file_is_fixed(self) -> None:
        path, _ = self.run_on(ENTRY_1_5_4)
        self.assertEqual(migration.fixed(ENTRY_1_5_4), path.read_text(encoding="utf-8"))
        self.assertEqual(0o644, path.stat().st_mode & 0o777)

    def test_twice_is_once(self) -> None:
        path, _ = self.run_on(migration.fixed(ENTRY_1_5_4))
        self.assertEqual(migration.fixed(ENTRY_1_5_4), path.read_text(encoding="utf-8"))

    def test_no_file_no_change(self) -> None:
        path, logged = self.run_on(None)
        self.assertFalse(path.exists())
        self.assertTrue(logged)

    def test_dry_run_writes_nothing(self) -> None:
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = tmp / "caramos-theme.desktop"
        path.write_text(ENTRY_1_5_4, encoding="utf-8")
        with mock.patch.object(migration, "ENTRY", path), mock.patch.object(MigrationContext, "log"):
            migration.run(MigrationContext(dry_run=True))
        self.assertEqual(ENTRY_1_5_4, path.read_text(encoding="utf-8"))


class ManifestTests(unittest.TestCase):
    def test_cinnamon_only_and_safe_any_time(self) -> None:
        manifest = json.loads((FOLDER / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(["cinnamon"], manifest["desktops"])
        self.assertEqual("anytime", manifest["unattended"])
        self.assertTrue(manifest["release_notes_vi"] and manifest["release_notes_en"])


@unittest.skipUnless(REPO_CONFIG.is_dir(), "the source package has no config/")
class IsoEntryTests(unittest.TestCase):
    def test_the_iso_entry_checks_the_marker_the_script_writes(self) -> None:
        # The session resolves a relative AutostartCondition path from $XDG_CONFIG_HOME (~/.config).
        entry = (REPO_CONFIG / "includes.chroot/etc/xdg/autostart/caramos-theme.desktop").read_text(encoding="utf-8")
        condition = re.search(r"^AutostartCondition=unless-exists (\S+)$", entry, re.M)
        self.assertIsNotNone(condition)
        script = (REPO_CONFIG / "includes.chroot/usr/bin/caramos-theme-apply").read_text(encoding="utf-8")
        self.assertIn(f'touch "$HOME/.config/{condition.group(1)}"', script)
        self.assertIn(f'[ -f "$HOME/.config/{condition.group(1)}" ]', script)
        self.assertEqual("", migration.fixed(entry))


if __name__ == "__main__":
    unittest.main()
