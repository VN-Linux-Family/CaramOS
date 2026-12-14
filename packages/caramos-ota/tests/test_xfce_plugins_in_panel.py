"""CaramOS Xfce: the Whisker menu, Docklike and the notification area run inside the panel (no wrapper-2.0 each)."""

from __future__ import annotations

import importlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
MIGRATION_ID = "20261214100000_xfce_plugins_in_panel"
FOLDER = ROOT / "usr/lib/python3/dist-packages/caramos_ota_update/migrations" / MIGRATION_ID
migration = importlib.import_module(f"caramos_ota_update.migrations.{MIGRATION_ID}.migration")

# /usr/share/xfce4/panel/plugins/whiskermenu.desktop of xfce4-whiskermenu-plugin 2.8.3 (noble), shortened.
WHISKER = """[Xfce Panel]
Type=X-XFCE-PanelPlugin
Name=Whisker Menu
Comment=Show a menu to easily access installed applications
Icon=org.xfce.panel.whiskermenu
X-XFCE-Module=whiskermenu
X-XFCE-Internal=false
X-XFCE-Unique=false
X-XFCE-API=2.0
"""
SYSTRAY = WHISKER.replace("whiskermenu", "systray").replace("X-XFCE-Internal=false", "X-XFCE-Internal=FALSE")


class XfcePluginsInPanelTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.plugins = self.root / "usr/share/xfce4/panel/plugins"
        self.plugins.mkdir(parents=True)
        self.context = mock.Mock(dry_run=False)
        self.diversions: dict[str, str] = {}
        self.context.run_command.side_effect = self.fake_run

    def tearDown(self) -> None:
        shutil.rmtree(self.root)

    def fake_run(self, command, allow_fail=False, **kwargs):  # dpkg-divert as dpkg does it, on the temporary tree
        if command[:2] == ["dpkg-divert", "--list"]:
            return subprocess.CompletedProcess(command, 0, self.diversions.get(command[2], ""), "")
        if command[:3] == ["dpkg-divert", "--local", "--rename"]:
            path, diverted = Path(command[-1]), Path(command[4])
            path.rename(diverted)
            self.diversions[str(path)] = f"local diversion of {path} to {diverted}\n"
            return subprocess.CompletedProcess(command, 0, "", "")
        raise AssertionError(f"unexpected command {command}")

    def commands(self) -> list[list[str]]:
        return [list(call.args[0]) for call in self.context.run_command.call_args_list]

    def logged(self) -> str:
        return "\n".join(str(call.args[0]) for call in self.context.log.call_args_list)

    def write(self, name: str, text: str) -> Path:
        path = self.plugins / f"{name}.desktop"
        path.write_text(text, encoding="utf-8")
        return path

    def test_plugins_run_inside_the_panel(self) -> None:
        whisker = self.write("whiskermenu", WHISKER)
        systray = self.write("systray", SYSTRAY)
        self.write("docklike", WHISKER.replace("whiskermenu", "docklike"))
        migration.run(self.context, self.plugins)
        for path, original in ((whisker, WHISKER), (systray, SYSTRAY)):
            text = path.read_text(encoding="utf-8")
            self.assertIn("\nX-XFCE-Internal=true\n", text)
            self.assertNotIn("Internal=false", text.lower())
            self.assertIn(f"{path}.distrib, a local dpkg diversion", text)
            # Xfce's own file is kept, under a name the panel does not read (it reads only *.desktop).
            self.assertEqual(original, Path(f"{path}.distrib").read_text(encoding="utf-8"))
            self.assertEqual(0o644, path.stat().st_mode & 0o777)
        self.assertEqual(sorted(p.name for p in self.plugins.glob("*.desktop")),
                         ["docklike.desktop", "systray.desktop", "whiskermenu.desktop"])
        self.assertIn(["dpkg-divert", "--local", "--rename", "--divert", str(whisker) + ".distrib", "--add",
                       str(whisker)], self.commands())

    def test_running_again_changes_nothing(self) -> None:
        whisker = self.write("whiskermenu", WHISKER)
        migration.run(self.context, self.plugins)
        first = whisker.read_text(encoding="utf-8")
        self.context.run_command.reset_mock()
        migration.run(self.context, self.plugins)
        self.assertEqual(first, whisker.read_text(encoding="utf-8"))
        self.assertNotIn("--add", [arg for command in self.commands() for arg in command])

    def test_a_package_update_after_the_diversion(self) -> None:
        # dpkg writes a newer Xfce file to the diverted name; running again builds the copy from it.
        whisker = self.write("whiskermenu", WHISKER)
        migration.run(self.context, self.plugins)
        Path(f"{whisker}.distrib").write_text(WHISKER.replace("Whisker Menu", "Whisker Menu 2"), encoding="utf-8")
        migration.run(self.context, self.plugins)
        self.assertIn("Name=Whisker Menu 2\n", whisker.read_text(encoding="utf-8"))

    def test_someone_elses_diversion_is_left_alone(self) -> None:
        whisker = self.write("whiskermenu", WHISKER)
        self.diversions[str(whisker)] = f"diversion of {whisker} to /root/whisker by someone\n"
        migration.run(self.context, self.plugins)
        self.assertEqual(WHISKER, whisker.read_text(encoding="utf-8"))
        self.assertIn("whiskermenu: left alone", self.logged())

    def test_not_installed_or_not_a_panel_plugin(self) -> None:
        odd = self.write("systray", "[Desktop Entry]\nName=Something else\n")
        migration.run(self.context, self.plugins)
        self.assertEqual("[Desktop Entry]\nName=Something else\n", odd.read_text(encoding="utf-8"))
        self.assertIn("whiskermenu: not installed", self.logged())
        self.assertIn("systray: ", self.logged())
        self.assertNotIn("--add", [arg for command in self.commands() for arg in command])

    def test_a_file_without_the_key_gets_it(self) -> None:
        whisker = self.write("whiskermenu", WHISKER.replace("X-XFCE-Internal=false\n", ""))
        migration.run(self.context, self.plugins)
        self.assertTrue(whisker.read_text(encoding="utf-8").endswith("X-XFCE-Internal=true\n"))

    def test_dry_run_changes_nothing(self) -> None:
        whisker = self.write("whiskermenu", WHISKER)
        self.context.dry_run = True
        migration.run(self.context, self.plugins)
        self.assertEqual(WHISKER, whisker.read_text(encoding="utf-8"))
        self.assertNotIn("--add", [arg for command in self.commands() for arg in command])

    def test_the_real_plugin_folder_and_names(self) -> None:
        self.assertEqual(Path("/usr/share/xfce4/panel/plugins"), migration.PLUGIN_DIR)
        self.assertEqual(("whiskermenu", "docklike", "systray"), migration.PLUGINS)
        self.assertFalse(("x.desktop" + migration.DIVERTED_SUFFIX).endswith(".desktop"))

    @unittest.skipUnless((REPO / "packages/xfce4-caramos-plugin").is_dir(),
                         "the source package has only packages/caramos-ota")
    def test_the_control_center_plugin_says_internal_itself(self) -> None:
        entry = (REPO / "packages/xfce4-caramos-plugin/src/caramos-control-center.desktop").read_text(encoding="utf-8")
        self.assertIn("\nX-XFCE-Internal=true\n", entry)

    def test_manifest(self) -> None:
        manifest = json.loads((FOLDER / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(["xfce"], manifest["desktops"])
        self.assertEqual("anytime", manifest["unattended"])
        self.assertEqual(len(manifest["release_notes_vi"]), len(manifest["release_notes_en"]))


if __name__ == "__main__":
    unittest.main()
