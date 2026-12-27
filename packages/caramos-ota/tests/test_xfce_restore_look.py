"""CaramOS Xfce keeps its own panel layout: migration 20261203110000_xfce_panel_first_start (a panel without settings
takes CaramOS's layout, not Xfce's bar and dock) and Settings > "Restore CaramOS Look" (caramos-restore-look)."""

from __future__ import annotations

import configparser
import importlib
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update.context import MigrationContext

import iso_1x

PACKAGE = Path(__file__).resolve().parents[1]
MIGRATION_DIR = (PACKAGE / "usr/lib/python3/dist-packages/caramos_ota_update/migrations"
                 / "20261203110000_xfce_panel_first_start")
SCRIPT = PACKAGE / "usr/share/caramos-ota/xfce/caramos-restore-look"
DESKTOP_FILE = PACKAGE / "usr/share/applications/caramos-restore-look.desktop"
OVERLAY = iso_1x.XFCE / "etc"

migration = importlib.import_module("caramos_ota_update.migrations.20261203110000_xfce_panel_first_start.migration")

def load_script():
    loader = importlib.machinery.SourceFileLoader("caramos_restore_look", str(SCRIPT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Context(MigrationContext):
    def __init__(self, dry_run: bool = False) -> None:
        super().__init__(dry_run=dry_run)
        self.logs: list[str] = []

    def log(self, message: str) -> None:
        self.logs.append(message)


class MigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.defaults = root / "caramos-xfce/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml"
        self.defaults.parent.mkdir(parents=True)
        self.defaults.write_text('<channel name="xfce4-panel" version="1.0"/>\n', encoding="utf-8")
        self.default_config = root / "caramos-xfce/xfce4/panel/default.xml"
        for name, value in (("PANEL_DEFAULTS", self.defaults), ("DEFAULT_CONFIG", self.default_config)):
            patcher = mock.patch.object(migration, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_migration(self, dry_run: bool = False) -> Context:
        context = Context(dry_run=dry_run)
        migration.run(context)
        return context

    def test_links_the_default_config(self) -> None:
        self.run_migration()
        self.assertTrue(self.default_config.is_symlink())
        self.assertEqual(migration.LINK_TARGET, os.readlink(self.default_config))
        self.assertEqual(self.defaults.read_text(encoding="utf-8"), self.default_config.read_text(encoding="utf-8"))

    def test_twice_changes_nothing_more(self) -> None:
        self.run_migration()
        context = self.run_migration()
        self.assertEqual(migration.LINK_TARGET, os.readlink(self.default_config))
        self.assertTrue(any("already" in line for line in context.logs), context.logs)

    def test_dry_run_changes_nothing(self) -> None:
        self.run_migration(dry_run=True)
        self.assertFalse(self.default_config.exists() or self.default_config.is_symlink())

    def test_someone_elses_file_stays(self) -> None:
        self.default_config.parent.mkdir(parents=True)
        self.default_config.write_text("<channel/>\n", encoding="utf-8")
        self.run_migration()
        self.assertFalse(self.default_config.is_symlink())
        self.assertEqual("<channel/>\n", self.default_config.read_text(encoding="utf-8"))

    def test_not_caramos_xfce(self) -> None:
        self.defaults.unlink()
        context = self.run_migration()
        self.assertFalse(self.default_config.exists() or self.default_config.is_symlink())
        self.assertTrue(any("missing" in line for line in context.logs), context.logs)

    def test_manifest(self) -> None:
        manifest = json.loads((MIGRATION_DIR / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(["xfce"], manifest["desktops"])
        self.assertEqual("anytime", manifest["unattended"])
        self.assertTrue(manifest["release_notes_vi"] and manifest["release_notes_en"])
        self.assertEqual(len(manifest["release_notes_vi"]), len(manifest["release_notes_en"]))


class IsoTests(unittest.TestCase):
    def test_the_iso_has_the_link(self) -> None:
        link = OVERLAY / "xdg/caramos-xfce/xfce4/panel/default.xml"
        self.assertTrue(link.is_symlink())
        self.assertEqual(migration.LINK_TARGET, os.readlink(link))
        target = OVERLAY / "xdg/caramos-xfce/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml"
        self.assertEqual(target.resolve(), link.resolve())
        self.assertIn('<property name="panels" type="array">', target.read_text(encoding="utf-8"))


class RestoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.script = load_script()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.plugins = self.home / ".config/xfce4/panel"
        (self.plugins / "launcher-17").mkdir(parents=True)
        (self.plugins / "docklike-4.rc").write_text("pinned=firefox\n", encoding="utf-8")
        self.calls: list[list[str]] = []
        self.spawned: list[tuple[list[str], dict]] = []
        self.running = True
        self.reset_code = 0

    def fake_run(self, command, **kwargs):
        self.calls.append(list(command))
        code = 0
        if command[0] == "pgrep":
            code = 0 if self.running else 1
        elif command[:2] == ["xfce4-panel", "--quit"]:
            self.running = False
        elif command[0] == "xfconf-query":
            self.assertFalse(self.running, "the panel must be gone before its settings go")
            code = self.reset_code
        return subprocess.CompletedProcess(command, code, "", "no channel" if code else "")

    def spawn(self, command, **kwargs):
        self.spawned.append((list(command), kwargs))

    def test_restores_and_starts_the_panel_again(self) -> None:
        problem = self.script.restore(self.home, run=self.fake_run, spawn=self.spawn, sleep=lambda _: None)
        self.assertEqual("", problem)
        self.assertIn(["xfconf-query", "-c", "xfce4-panel", "-p", "/", "-R", "-r"], self.calls)
        self.assertLess(self.calls.index(["xfce4-panel", "--quit"]),
                        self.calls.index(["xfconf-query", "-c", "xfce4-panel", "-p", "/", "-R", "-r"]))
        self.assertFalse(self.plugins.exists())
        self.assertTrue((self.home / ".config/xfce4").is_dir())
        self.assertEqual(1, len(self.spawned))
        command, options = self.spawned[0]
        self.assertEqual(["xfce4-panel"], command)
        self.assertTrue(options["start_new_session"])

    def test_a_panel_that_does_not_quit_is_stopped(self) -> None:
        def run(command, **kwargs):
            self.calls.append(list(command))
            if command[0] == "pgrep":
                return subprocess.CompletedProcess(command, 0 if self.running else 1)
            if command[0] == "pkill":
                self.running = False
            return subprocess.CompletedProcess(command, 0, "", "")

        self.script.restore(self.home, run=run, spawn=self.spawn, sleep=lambda _: None)
        self.assertTrue(any(call[0] == "pkill" and call[-1] == "xfce4-panel" for call in self.calls))
        self.assertEqual(1, len(self.spawned))

    def test_the_panel_comes_back_even_when_a_step_fails(self) -> None:
        self.reset_code = 1
        problem = self.script.restore(self.home, run=self.fake_run, spawn=self.spawn, sleep=lambda _: None)
        self.assertEqual("no channel", problem)
        self.assertEqual(1, len(self.spawned))

    def test_an_account_with_mints_look_gets_caramos_back_for_good(self) -> None:
        # caramos-restore-mint-look (caramos-settings-common) leaves this file, and with it the next login would show
        # Xfce without CaramOS's defaults again.
        mint_look = self.home / ".config/caramos/mint-look"
        mint_look.parent.mkdir()
        mint_look.write_text("", encoding="utf-8")
        for _ in range(2):  # with the file and without it
            self.running = True
            self.assertEqual("", self.script.restore(self.home, run=self.fake_run, spawn=self.spawn,
                                                     sleep=lambda _: None))
            self.assertFalse(mint_look.exists())

    def test_texts_follow_the_session_language(self) -> None:
        with mock.patch.object(self.script, "prefers_vietnamese", return_value=True):
            self.assertEqual("Khôi phục giao diện CaramOS?", self.script.texts()["title"])
        with mock.patch.object(self.script, "prefers_vietnamese", return_value=False):
            self.assertEqual("Restore the CaramOS look?", self.script.texts()["title"])
        self.assertEqual(set(self.script.TEXTS["vi"]), set(self.script.TEXTS["en"]))

    def test_yes_needs_no_window(self) -> None:
        with mock.patch.object(self.script, "restore", return_value="") as restore, \
                mock.patch.object(self.script, "ask", side_effect=AssertionError("asked")):
            self.assertEqual(0, self.script.main(["--yes"]))
        restore.assert_called_once()
        with mock.patch.object(self.script, "restore") as restore, \
                mock.patch.object(self.script, "ask", return_value=False):
            self.assertEqual(1, self.script.main([]))
        restore.assert_not_called()


    def test_a_look_of_tui_bien_goes_back_through_its_engine(self) -> None:
        engine = self.home / "engine.py"
        engine.write_text("", encoding="utf-8")
        active = self.home / ".config/caramos/look/active.json"
        active.parent.mkdir(parents=True)
        with mock.patch.object(self.script, "LOOK_ENGINE", str(engine)):
            self.assertFalse(self.script.look_in_use(self.home))  # never used CaramOS Looks
            active.write_text(json.dumps({"preset": "caramos", "restore": True}), encoding="utf-8")
            self.assertFalse(self.script.look_in_use(self.home))  # CaramOS's own
            active.write_text(json.dumps({"preset": "win-light", "variant": "light"}), encoding="utf-8")
            self.assertTrue(self.script.look_in_use(self.home))
            self.assertEqual("", self.script.back_to_caramos(run=self.fake_run, home=self.home))
            # Since 1.6.0 "caramos" is the new look: the way back is CaramOS cổ điển, the look before.
            self.assertEqual(["python3", "-I", str(engine), "preset", "caramos-classic", "--look-pins"],
                             self.calls[-1])
            for preset in ("caramos", "caramos-dark"):  # the new CaramOS look: written again, in its own half
                active.write_text(json.dumps({"preset": preset, "variant": "dark"}), encoding="utf-8")
                self.assertTrue(self.script.look_in_use(self.home))
                self.assertEqual("", self.script.back_to_caramos(run=self.fake_run, home=self.home))
                self.assertEqual(["python3", "-I", str(engine), "preset", preset, "--look-pins"], self.calls[-1])
            active.write_text(json.dumps({"preset": "caramos-classic", "restore": True}), encoding="utf-8")
            self.assertFalse(self.script.look_in_use(self.home))
            self.assertEqual("caramos-classic", self.script.caramos_preset(self.home))
        with mock.patch.object(self.script, "look_in_use", return_value=True), \
                mock.patch.object(self.script, "back_to_caramos", return_value="") as back, \
                mock.patch.object(self.script, "restore", side_effect=AssertionError("the look's bars reset")):
            self.assertEqual(0, self.script.main(["--yes"]))
        back.assert_called_once()


class SettingsTileTests(unittest.TestCase):
    def test_desktop_file(self) -> None:
        entry = configparser.RawConfigParser(strict=True)
        entry.optionxform = str
        entry.read(DESKTOP_FILE, encoding="utf-8")
        values = entry["Desktop Entry"]
        self.assertEqual("XFCE;", values["OnlyShowIn"])
        categories = values["Categories"].split(";")
        self.assertIn("X-XFCE-SettingsDialog", categories)
        self.assertIn("X-XFCE-PersonalSettings", categories)
        self.assertEqual("Khôi phục giao diện CaramOS", values["Name[vi]"])
        self.assertEqual(str(SCRIPT.relative_to(PACKAGE)), values["Exec"].lstrip("/"))
        self.assertTrue(os.access(SCRIPT, os.X_OK))

    def test_packaged(self) -> None:
        install = (PACKAGE / "debian/install").read_text(encoding="utf-8").splitlines()
        self.assertIn("usr/share/applications/caramos-restore-look.desktop usr/share/applications/", install)
        self.assertIn("usr/share/caramos-ota/xfce usr/share/caramos-ota/", install)

    def test_desktop_file_validates(self) -> None:
        validator = "/usr/bin/desktop-file-validate"
        if not os.path.exists(validator):
            self.skipTest("desktop-file-validate is not installed")
        result = subprocess.run([validator, str(DESKTOP_FILE)], capture_output=True, text=True, check=False)
        self.assertEqual("", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
