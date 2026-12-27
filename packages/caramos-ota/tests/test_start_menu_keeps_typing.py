"""The Start menu's "Uninstall" keeps the Vietnamese input method (ticket H-1273): caramos-remove-application and
migration 20261215120000_start_menu_keeps_typing.

On CaramOS 1.5.4, "Uninstall" next to "Fcitx 5" in the Cinnamon menu removed fcitx5-lotus, fcitx5, fcitx5-data,
fcitx5-modules and libfcitx5core7 after one OK and the password.
"""

from __future__ import annotations

import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
GUARD_DIR = ROOT / "usr/share/caramos-ota/remove-application"
DESKTOP_CONTROLS = [REPO / f"packages/{name}/debian/control" for name in ("caramos-desktop", "caramos-artwork")]
APP_CENTER_PROTECTED = REPO / "packages/caramos-app-center/usr/share/caramos-app-center/protected.json"
MIGRATION_ID = "20261215120000_start_menu_keeps_typing"
FOLDER = ROOT / "usr/lib/python3/dist-packages/caramos_ota_update/migrations" / MIGRATION_ID
sys.path.insert(0, str(GUARD_DIR))

import caramos_remove_application as guard  # noqa: E402

migration = importlib.import_module(f"caramos_ota_update.migrations.{MIGRATION_ID}.migration")

# `apt-get -s remove fcitx5-lotus` on a CaramOS 1.5.4 Xfce VM (fcitx5 marked automatic), shortened.
REMOVE_LOTUS = """NOTE: This is only a simulation!
Reading package lists...
Building dependency tree...
Reading state information...
The following packages were automatically installed and are no longer required:
  fcitx5 fcitx5-data fcitx5-modules libfcitx5core7 libqt6network6t64
  libxcb-imdkit1
Use 'sudo apt autoremove' to remove them.
The following packages will be REMOVED:
  fcitx5-lotus
0 upgraded, 0 newly installed, 1 to remove and 0 not upgraded.
Remv fcitx5-lotus [7.0.3-1]
"""
REMOVE_CALCULATOR = """Reading package lists...
The following packages will be REMOVED:
  gnome-calculator
Remv gnome-calculator [1:46.1-1ubuntu1~24.04.1]
"""
AUTOREMOVE_NOTHING = "Reading package lists...\n0 upgraded, 0 newly installed, 0 to remove and 0 not upgraded.\n"
AUTOREMOVE_OLD_KERNEL = "Reading package lists...\nRemv linux-image-6.8.0-40-generic [6.8.0-40.40]\n"

CALCULATOR = "/usr/share/applications/org.gnome.Calculator.desktop"
# The entries caramos-settings-common hides, with the package of each program (Linux Mint 22.3 and Ubuntu 24.04).
HIDDEN = {
    "mintupdate": "mintupdate",
    "mintinstall": "mintinstall",
    "mintwelcome": "mintwelcome",
    "org.fcitx.Fcitx5": "fcitx5",
    "org.fcitx.fcitx5-migrator": "fcitx5-config-qt",
    "kbd-layout-viewer5": "fcitx5-config-qt",
}
# Entries it shows with other words (names and keywords), in the same folders: "Uninstall" there means the program too.
SHOWN = {"mintlocale-im": "mintlocale"}
LOCAL_FOLDER = "/usr/local/share/applications"
HIDING_FOLDERS = (*(f"/usr/share/{session}/applications" for session in ("cinnamon", "cinnamon2d", "xfce4")),
                  LOCAL_FOLDER)

# A part of the App Center's protected.json, for the source package build (no submodule there).
PROTECTED_PART = {
    "schema": 1,
    "packages": {"apt": "core", **{name: "caramos" for name in sorted(guard.FALLBACK)}},
    "package_patterns": {"nvidia-driver-*": "driver"},
    "session": {"X-Cinnamon": ["mint-meta-cinnamon", "cinnamon"], "XFCE": ["mint-meta-xfce", "xfce4-session"]},
}


class FakeSystem:
    """dpkg-query and apt-get answers for the guard."""

    def __init__(self, owners: dict[str, str], removals: dict[str, str], autoremove: str = AUTOREMOVE_NOTHING,
                 required: tuple[str, ...] = ()) -> None:
        self.owners = owners
        self.removals = removals
        self.autoremove = autoremove
        self.required = required
        self.commands: list[list[str]] = []

    def __call__(self, args):
        args = list(args)
        self.commands.append(args)
        if args[:2] == ["dpkg-query", "-S"]:
            package = self.owners.get(args[2])
            if package is None:
                return subprocess.CompletedProcess(args, 1, "", f"dpkg-query: no path found matching pattern {args[2]}\n")
            return subprocess.CompletedProcess(args, 0, f"{package}: {args[2]}\n", "")
        if args[:2] == ["dpkg-query", "-W"]:
            names = args[args.index("--") + 1:]
            lines = [f"{name}\t{'yes' if name in self.required else ''}\t"
                     f"{'required' if name in self.required else 'optional'}" for name in names]
            return subprocess.CompletedProcess(args, 0, "\n".join(lines) + "\n", "")
        if args[:2] == ["apt-get", "-s"]:
            if args[-1] == "autoremove":
                return subprocess.CompletedProcess(args, 0, self.autoremove, "")
            package = args[-1]
            if package not in self.removals:
                return subprocess.CompletedProcess(args, 100, "", f"E: Unable to locate package {package}\n")
            return subprocess.CompletedProcess(args, 0, self.removals[package], "")
        raise AssertionError(f"unexpected command {args}")


class GuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.protected = self.tmp / "protected.json"
        if APP_CENTER_PROTECTED.exists():
            shutil.copy(APP_CENTER_PROTECTED, self.protected)
        else:  # the source package has no App Center submodule: the parts of its list these tests use
            self.protected.write_text(json.dumps(PROTECTED_PART), encoding="utf-8")
        self.caramos_desktop = self.tmp / "caramos-settings-common"  # a computer of 1.7.0
        self.caramos_desktop.touch()
        self.execs: list[tuple[str, list[str]]] = []
        self.refusals: list[list[str]] = []

    def uninstall(self, desktop: str, system: FakeSystem) -> int:
        return guard.main(["cinnamon-remove-application", desktop], run=system,
                          execv=lambda path, argv: self.execs.append((path, argv)),
                          refuse=lambda locked: self.refusals.append(list(locked)), protected=self.protected,
                          caramos_desktop=self.caramos_desktop)

    def test_fcitx5_entry_is_refused(self) -> None:
        system = FakeSystem({"/usr/share/applications/org.fcitx.Fcitx5.desktop": "fcitx5"}, {})
        self.uninstall("/usr/share/applications/org.fcitx.Fcitx5.desktop", system)
        self.assertEqual([["fcitx5"]], self.refusals)
        self.assertEqual([], self.execs)
        self.assertIn("Vietnamese input method", guard.reason(["fcitx5"]))

    def test_lotus_settings_entry_is_refused(self) -> None:
        desktop = "/usr/share/applications/org.fcitx.Fcitx5.Addon.Lotus.Settings.desktop"
        self.uninstall(desktop, FakeSystem({desktop: "fcitx5-lotus"}, {"fcitx5-lotus": REMOVE_LOTUS}))
        self.assertEqual([["fcitx5-lotus"]], self.refusals)
        self.assertEqual([], self.execs)

    def test_removal_that_takes_fcitx5_along_is_refused(self) -> None:
        # An app of a package the App Center does not lock, whose removal leaves fcitx5 unused (marked automatic).
        desktop = "/usr/share/applications/some-tool.desktop"
        system = FakeSystem({desktop: "some-tool"},
                            {"some-tool": REMOVE_LOTUS.replace("fcitx5-lotus", "some-tool")})
        self.uninstall(desktop, system)
        self.assertEqual([["fcitx5", "fcitx5-data", "fcitx5-modules"]], self.refusals)
        self.assertIn("Vietnamese input method", guard.reason(self.refusals[0]))

    def test_other_apps_go_on_to_mint(self) -> None:
        desktop = "/usr/share/applications/org.gnome.Calculator.desktop"
        system = FakeSystem({desktop: "gnome-calculator"}, {"gnome-calculator": REMOVE_CALCULATOR},
                            autoremove=AUTOREMOVE_OLD_KERNEL)
        self.uninstall(desktop, system)
        self.assertEqual([], self.refusals)
        self.assertEqual([(guard.MINT_PROGRAM, [guard.MINT_PROGRAM, desktop])], self.execs)
        self.assertTrue(any(command[:2] == ["apt-get", "-s"] for command in system.commands))

    def test_unused_packages_from_before_do_not_count(self) -> None:
        desktop = "/usr/share/applications/org.gnome.Calculator.desktop"
        removal = REMOVE_CALCULATOR.replace("The following packages will", "The following packages were automatically "
                                            "installed and are no longer required:\n  linux-image-6.8.0-40-generic\n"
                                            "Use 'sudo apt autoremove' to remove them.\nThe following packages will")
        self.assertEqual({"gnome-calculator"},
                         guard.removal("gnome-calculator", FakeSystem({}, {"gnome-calculator": removal},
                                                                      autoremove=AUTOREMOVE_OLD_KERNEL)))
        self.uninstall(desktop, FakeSystem({desktop: "gnome-calculator"}, {"gnome-calculator": removal},
                                           autoremove=AUTOREMOVE_OLD_KERNEL))
        self.assertEqual([], self.refusals)

    def test_session_and_essential_packages_are_refused(self) -> None:
        desktop = "/usr/share/applications/cinnamon-settings.desktop"
        session = json.loads(self.protected.read_text(encoding="utf-8"))["session"]["X-Cinnamon"][0]
        self.uninstall(desktop, FakeSystem({desktop: session}, {}))
        desktop2 = "/usr/share/applications/bash-thing.desktop"
        self.uninstall(desktop2, FakeSystem({desktop2: "thing"}, {"thing": REMOVE_CALCULATOR.replace(
            "gnome-calculator", "thing") + "Remv bash [5.2.21-2ubuntu4]\n"}, required=("bash",)))
        self.assertEqual([[session], ["bash"]], self.refusals)
        self.assertNotIn("Vietnamese", guard.reason(["bash"]))
        self.assertEqual([], self.execs)

    def test_entries_of_no_package_go_on_to_mint(self) -> None:
        desktop = str(self.tmp / "my-shortcut.desktop")
        self.uninstall(desktop, FakeSystem({}, {}))
        self.assertEqual([(guard.MINT_PROGRAM, [guard.MINT_PROGRAM, desktop])], self.execs)

    def test_apps_the_app_center_unpacked_open_its_page(self) -> None:
        """Seafile's AppImage lies in /opt and its entry belongs to no package: Mint's program would delete the entry
        and leave the app."""

        catalog = self.tmp / "catalog.json"
        catalog.write_text(json.dumps({"apps": [
            {"id": "seafile", "install": {"recipe": "seafile"}}, {"id": "zalo-full", "install": {"recipe": "zalo-full"}},
            {"id": "vlc", "install": {"apt": ["vlc"]}}]}), encoding="utf-8")
        center = self.tmp / "caramos-app-center"
        system = FakeSystem({"/usr/share/applications/caramos-owned.desktop": "caramos-owned"}, {})

        def uninstall(entry: str) -> tuple[str, list[str]]:
            self.execs.clear()
            with mock.patch.object(guard, "APP_CENTER", str(center)):
                guard.main(["cinnamon-remove-application", entry], run=system,
                           execv=lambda path, args: self.execs.append((path, args)), refuse=self.refusals.append,
                           protected=self.protected, caramos_desktop=self.caramos_desktop, catalog=catalog)
            (path, args), = self.execs
            return path, args[1:]

        seafile = "/usr/share/applications/caramos-seafile.desktop"
        self.assertEqual((guard.MINT_PROGRAM, [seafile]), uninstall(seafile))   # no App Center on this computer
        center.touch()
        self.assertEqual((str(center), ["caramos-app://install/seafile"]), uninstall(seafile))
        self.assertEqual((str(center), ["caramos-app://install/zalo-full"]), uninstall("/usr/share/applications/zalo.desktop"))
        for other in ("/usr/share/applications/caramos-web-gmail.desktop", "/usr/share/applications/vlc.desktop",
                      "/usr/share/applications/caramos-vlc.desktop", "/home/lan/.local/share/applications/caramos-seafile.desktop",
                      "/usr/share/applications/caramos-.desktop"):
            with self.subTest(other):
                self.assertEqual((guard.MINT_PROGRAM, [other]), uninstall(other))
        catalog.write_text("[]", encoding="utf-8")
        self.assertEqual((guard.MINT_PROGRAM, [seafile]), uninstall(seafile))
        self.assertEqual([], self.refusals)

    def test_failed_simulation_still_checks_the_package_itself(self) -> None:
        desktop = "/usr/share/applications/org.gnome.Calculator.desktop"
        self.uninstall(desktop, FakeSystem({desktop: "gnome-calculator"}, {}))  # apt-get answers 100
        self.assertEqual([], self.refusals)
        self.assertEqual(1, len(self.execs))
        locked_desktop = "/usr/share/applications/fcitx5-configtool.desktop"
        self.uninstall(locked_desktop, FakeSystem({locked_desktop: "fcitx5"}, {}))
        self.assertEqual([["fcitx5"]], self.refusals)

    def test_without_the_app_center_list_fallback_still_locks_typing(self) -> None:
        for content in (None, "{", json.dumps({"schema": 2})):
            missing = self.tmp / "other.json"
            missing.unlink(missing_ok=True)
            if content is not None:
                missing.write_text(content, encoding="utf-8")
            locks = guard.read_locks(missing)
            self.assertEqual(guard.FALLBACK | guard.DESKTOP_PACKAGES, locks.packages)
            self.assertTrue(locks.locked("fcitx5-lotus"))
            self.assertFalse(locks.locked("gnome-calculator"))

    @unittest.skipUnless(APP_CENTER_PROTECTED.exists(), "the source package has no App Center submodule")
    def test_fallback_is_the_app_center_caramos_group(self) -> None:
        data = json.loads(APP_CENTER_PROTECTED.read_text(encoding="utf-8"))
        caramos = {name for name, why in data["packages"].items() if why == "caramos"}
        # From 1.4.6 on the App Center names the packages of the desktop too; the next test looks after those.
        self.assertEqual(caramos - guard.DESKTOP_PACKAGES, set(guard.FALLBACK))
        locks = guard.read_locks(APP_CENTER_PROTECTED)
        self.assertTrue(locks.locked("fcitx5-frontend-gtk3"))
        self.assertTrue(locks.locked("nvidia-driver-580"))  # a package pattern
        self.assertTrue(locks.locked("caramos-ota"))

    @unittest.skipUnless(DESKTOP_CONTROLS[0].exists(), "the source package has no other packages")
    def test_desktop_packages_are_those_of_the_control_files(self) -> None:
        """A package added to packages/caramos-desktop or packages/caramos-artwork must be locked here too."""
        built = set()
        for control in DESKTOP_CONTROLS:
            built |= set(re.findall(r"^Package: (\S+)$", control.read_text(encoding="utf-8"), re.MULTILINE))
        self.assertEqual(built, set(guard.DESKTOP_PACKAGES))

    def test_removal_that_takes_the_caramos_desktop_is_refused(self) -> None:
        taken = REMOVE_CALCULATOR + "Remv caramos-settings-common [1.7.0]\nRemv caramos-desktop-cinnamon [1.7.0]\n"
        for protected in (self.protected, self.tmp / "missing.json"):  # with and without the App Center's list
            with self.subTest(protected=protected.name):
                self.refusals.clear()
                self.protected = protected
                self.uninstall(CALCULATOR, FakeSystem({CALCULATOR: "gnome-calculator"}, {"gnome-calculator": taken}))
                self.assertEqual([["caramos-desktop-cinnamon", "caramos-settings-common"]], self.refusals)
                self.assertEqual([], self.execs)
        self.assertEqual("It is part of CaramOS: the computer needs it to work properly.",
                         guard.reason(self.refusals[0]))

    def test_hidden_entry_means_the_program(self) -> None:
        """"Uninstall" on a hidden entry that somebody has pinned: the program goes, never the CaramOS package that
        hides it (caramos-settings-common, from 1.7.0 on)."""
        for name, package in HIDDEN.items():
            program = f"/usr/share/applications/{name}.desktop"
            for folder in HIDING_FOLDERS:
                with self.subTest(name=name, folder=folder):
                    self.execs.clear()
                    self.refusals.clear()
                    entry = f"{folder}/{name}.desktop"
                    owners = {program: package}
                    if folder != LOCAL_FOLDER:
                        owners[entry] = "caramos-settings-common"
                    removal = REMOVE_CALCULATOR.replace("gnome-calculator", package)
                    self.uninstall(entry, FakeSystem(owners, {package: removal}))
                    if package.startswith("fcitx5"):  # locked, as it is from its own entry
                        self.assertEqual(([[package]], []), (self.refusals, self.execs))
                    else:
                        self.assertEqual([], self.refusals)
                        self.assertEqual([(guard.MINT_PROGRAM, [guard.MINT_PROGRAM, program])], self.execs)

    def test_hidden_entry_of_a_program_that_is_needed(self) -> None:
        """mintupdate and mintinstall take mint-meta-core along: refused, as they are from their own entries."""
        for folder in (*HIDING_FOLDERS, "/usr/share/applications"):
            with self.subTest(folder=folder):
                self.refusals.clear()
                removal = REMOVE_CALCULATOR.replace("gnome-calculator", "mintinstall") + "Remv mint-meta-core [22.3]\n"
                system = FakeSystem({"/usr/share/applications/mintinstall.desktop": "mintinstall"},
                                    {"mintinstall": removal})
                with mock.patch.object(guard, "read_locks", lambda path: guard.Locks(frozenset({"mint-meta-core"}))):
                    self.uninstall(f"{folder}/mintinstall.desktop", system)
                self.assertEqual([["mint-meta-core"]], self.refusals)
                self.assertEqual([], self.execs)

    def test_hidden_entry_without_its_program(self) -> None:
        """The program is gone. The entry of the package is a part of CaramOS; one in /usr/local is nobody's, and
        Mint's program offers to delete it."""
        for name in HIDDEN:
            for folder in HIDING_FOLDERS:
                with self.subTest(name=name, folder=folder):
                    self.execs.clear()
                    self.refusals.clear()
                    entry = f"{folder}/{name}.desktop"
                    if folder == LOCAL_FOLDER:
                        self.uninstall(entry, FakeSystem({}, {}))
                        self.assertEqual([], self.refusals)
                        self.assertEqual([(guard.MINT_PROGRAM, [guard.MINT_PROGRAM, entry])], self.execs)
                    else:
                        self.uninstall(entry, FakeSystem({entry: "caramos-settings-common"}, {}))
                        self.assertEqual(([["caramos-settings-common"]], []), (self.refusals, self.execs))

    def test_other_folders_keep_their_own_owner(self) -> None:
        entry = "/opt/applications/mintinstall.desktop"
        system = FakeSystem({entry: "other-tool", "/usr/share/applications/mintinstall.desktop": "mintinstall"}, {})
        self.uninstall(entry, system)
        self.assertEqual([(guard.MINT_PROGRAM, [guard.MINT_PROGRAM, entry])], self.execs)
        self.assertNotIn(["dpkg-query", "-S", "/usr/share/applications/mintinstall.desktop"], system.commands)

    def test_computers_of_1x_ask_as_before(self) -> None:
        """Without caramos-settings-common, a hidden entry (in /usr/local there) is nobody's, as it always was."""
        self.caramos_desktop = self.tmp / "missing"
        entry = f"{LOCAL_FOLDER}/mintinstall.desktop"
        self.uninstall(entry, FakeSystem({"/usr/share/applications/mintinstall.desktop": "mintinstall"}, {}))
        self.assertEqual([(guard.MINT_PROGRAM, [guard.MINT_PROGRAM, entry])], self.execs)

    def test_paths_of_caramos_settings_common(self) -> None:
        """The check and the package name the same folders, entries and program."""
        payload = REPO / "packages/caramos-desktop/payload/caramos-settings-common"
        if not payload.exists():
            self.skipTest("the source package has no other packages")
        self.assertTrue((payload / str(guard.CARAMOS_DESKTOP).lstrip("/")).is_file())
        folders = {f"/{path.parent.relative_to(payload)}" for path in payload.glob("usr/share/*/applications/*.desktop")}
        self.assertEqual(folders | {LOCAL_FOLDER}, set(guard.HIDING_FOLDERS))
        for folder in folders:
            self.assertEqual({f"{name}.desktop" for name in (*HIDDEN, *SHOWN)},
                             {path.name for path in (payload / folder.lstrip("/")).iterdir()})

    def test_desktop_path_as_mint_reads_it(self) -> None:
        entry = self.tmp / "app.desktop"
        entry.write_text("[Desktop Entry]\n", encoding="utf-8")
        self.assertEqual(str(entry), guard.desktop_path(str(entry)))
        self.assertEqual(str(entry), guard.desktop_path(str(self.tmp / "app")))
        self.assertEqual("/nowhere/x", guard.desktop_path("/nowhere/x"))

    def test_launcher_runs_main(self) -> None:
        launcher = GUARD_DIR / "caramos-remove-application"
        self.assertTrue(os.access(launcher, os.X_OK))
        text = launcher.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("#!/usr/bin/python3 -I\n"))
        self.assertIn('sys.path.insert(0, "/usr/share/caramos-ota/remove-application")', text)
        self.assertEqual(str(launcher), str(migration.GUARD).replace("/usr/share/caramos-ota", str(ROOT / "usr/share/caramos-ota")))
        self.assertEqual(guard.MINT_PROGRAM, f"{migration.PROGRAM}{migration.DIVERTED_SUFFIX}")
        install = (ROOT / "debian/install").read_text(encoding="utf-8").splitlines()
        self.assertIn("usr/share/caramos-ota/remove-application usr/share/caramos-ota/", install)

    def test_vietnamese_words(self) -> None:
        # msgmerge breaks a long line where it likes: the text without the breaks.
        po = (ROOT / "po/caramos-ota/vi.po").read_text(encoding="utf-8").replace('"\n"', "")
        for words in ("Không gỡ được ứng dụng này", "gỡ đi thì máy không gõ được tiếng Việt nữa"):
            self.assertIn(words, po)


# Linux Mint's /usr/bin/mint-remove-application (mint-common 3.0.x), shortened.
MINT = """#!/usr/bin/python3
import aptkit.simpleclient

class MintRemoveWindow:
    pass
"""
FCITX5_ENTRY = """[Desktop Entry]
Name=Fcitx 5
Name[vi]=Fcitx 5
GenericName=Input Method
Exec=/usr/bin/fcitx5
Icon=fcitx
Type=Application
Categories=System;Utility;
X-KDE-StartupNotify=false
"""
MIGRATOR_ENTRY = """[Desktop Entry]
Name=Fcitx 5 Migration Wizard
Exec=fcitx5-migrator
Icon=fcitx
Type=Application
NoDisplay=false
Categories=Settings;

[Desktop Action Other]
Name=Other
Exec=fcitx5-migrator --other
"""


class MigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.program = self.root / "usr/bin/mint-remove-application"
        self.program.parent.mkdir(parents=True)
        self.applications = self.root / "usr/share/applications"
        self.local = self.root / "usr/local/share/applications"
        self.applications.mkdir(parents=True)
        self.context = mock.Mock(dry_run=False)
        self.diversions: dict[str, str] = {}
        self.auto = {"fcitx5"}
        self.installed = {"fcitx5", "fcitx5-lotus"}
        self.context.run_command.side_effect = self.fake_run

    def fake_run(self, command, allow_fail=False, **kwargs):
        command = [str(part) for part in command]
        if command[:2] == ["dpkg-divert", "--list"]:
            return subprocess.CompletedProcess(command, 0, self.diversions.get(command[2], ""), "")
        if command[:3] == ["dpkg-divert", "--local", "--rename"]:
            path, diverted = Path(command[-1]), Path(command[4])
            path.rename(diverted)
            self.diversions[str(path)] = f"local diversion of {path} to {diverted}\n"
            return subprocess.CompletedProcess(command, 0, "", "")
        if command[0] == "dpkg-query":
            package = command[-1]
            status = "ii 5.1.7-1build3+caramos2" if package in self.installed else ""
            return subprocess.CompletedProcess(command, 0 if status else 1, status, "")
        if command[:2] == ["apt-mark", "showauto"]:
            return subprocess.CompletedProcess(command, 0, "\n".join(p for p in command[2:] if p in self.auto), "")
        if command[:2] == ["apt-mark", "manual"]:
            self.auto -= set(command[2:])
            return subprocess.CompletedProcess(command, 0, "", "")
        raise AssertionError(f"unexpected command {command}")

    def commands(self) -> list[list[str]]:
        return [[str(part) for part in call.args[0]] for call in self.context.run_command.call_args_list]

    def logged(self) -> str:
        return "\n".join(str(call.args[0]) for call in self.context.log.call_args_list)

    def run_migration(self) -> None:
        migration.run(self.context, self.program, self.applications, self.local)

    def test_uninstall_goes_through_the_guard(self) -> None:
        self.program.write_text(MINT, encoding="utf-8")
        self.program.chmod(0o755)
        self.run_migration()
        diverted = Path(f"{self.program}.distrib")
        self.assertEqual(MINT, diverted.read_text(encoding="utf-8"))
        text = self.program.read_text(encoding="utf-8")
        self.assertEqual(migration.wrapper(diverted), text)
        self.assertIn(f"exec {migration.GUARD} \"$@\"", text)
        self.assertEqual(0o755, self.program.stat().st_mode & 0o777)
        first = self.commands()
        # dpkg-divert speaks the session's language (Vietnamese); the migration reads its English words.
        listing = next(call for call in self.context.run_command.call_args_list
                       if list(call.args[0][:2]) == ["dpkg-divert", "--list"])
        self.assertEqual("C.UTF-8", listing.kwargs["env"]["LC_ALL"])
        self.run_migration()  # again: the diversion is there, nothing is diverted twice
        self.assertEqual(text, self.program.read_text(encoding="utf-8"))
        diverts = [c for c in self.commands() if c[:2] == ["dpkg-divert", "--local"]]
        self.assertEqual(1, len(diverts))
        self.assertTrue(first)

    def test_wrapper_runs_mint_without_caramos_ota(self) -> None:
        mint = self.root / "mint"
        out = self.root / "out"
        mint.write_text(f"#!/bin/sh\necho \"$@\" > {out}\n", encoding="utf-8")
        mint.chmod(0o755)
        script = self.root / "wrapper"
        script.write_text(migration.wrapper(mint).replace(str(migration.GUARD), str(self.root / "no-guard")),
                          encoding="utf-8")
        script.chmod(0o755)
        subprocess.run([str(script), "/usr/share/applications/x y.desktop"], check=True)
        self.assertEqual("/usr/share/applications/x y.desktop\n", out.read_text(encoding="utf-8"))

    def test_foreign_diversion_and_other_programs_left_alone(self) -> None:
        self.program.write_text(MINT, encoding="utf-8")
        self.diversions[str(self.program)] = f"diversion of {self.program} to {self.program}.real by someone\n"
        self.run_migration()
        self.assertEqual(MINT, self.program.read_text(encoding="utf-8"))
        self.assertIn("left alone", self.logged())
        self.diversions.clear()
        self.program.write_text("#!/bin/sh\necho something else\n", encoding="utf-8")
        self.run_migration()
        self.assertEqual("#!/bin/sh\necho something else\n", self.program.read_text(encoding="utf-8"))
        self.program.unlink()
        self.run_migration()
        self.assertIn("not installed", self.logged())
        self.assertFalse([c for c in self.commands() if c[:2] == ["dpkg-divert", "--local"]])

    def test_fcitx5_marked_manual_once(self) -> None:
        self.run_migration()
        self.assertIn(["apt-mark", "manual", "fcitx5"], self.commands())
        self.assertEqual(set(), self.auto)
        before = len([c for c in self.commands() if c[:2] == ["apt-mark", "manual"]])
        self.run_migration()
        self.assertEqual(before, len([c for c in self.commands() if c[:2] == ["apt-mark", "manual"]]))
        self.installed.clear()
        self.auto = {"fcitx5"}
        self.run_migration()
        self.assertEqual(before, len([c for c in self.commands() if c[:2] == ["apt-mark", "manual"]]))

    def test_three_entries_leave_the_menu(self) -> None:
        (self.applications / "org.fcitx.Fcitx5.desktop").write_text(FCITX5_ENTRY, encoding="utf-8")
        (self.applications / "org.fcitx.fcitx5-migrator.desktop").write_text(MIGRATOR_ENTRY, encoding="utf-8")
        (self.applications / "fcitx5-configtool.desktop").write_text(FCITX5_ENTRY.replace("Fcitx 5", "Fcitx 5 "
                                                                                           "Configuration"))
        self.run_migration()
        hidden = (self.local / "org.fcitx.Fcitx5.desktop").read_text(encoding="utf-8")
        self.assertTrue(hidden.startswith(FCITX5_ENTRY.rstrip("\n")))
        self.assertTrue(hidden.endswith("\nNoDisplay=true\n"))
        migrator = (self.local / "org.fcitx.fcitx5-migrator.desktop").read_text(encoding="utf-8")
        self.assertNotIn("NoDisplay=false", migrator)
        head, action = migrator.split("[Desktop Action Other]")
        self.assertIn("NoDisplay=true\n", head)
        self.assertNotIn("NoDisplay", action)
        self.assertFalse((self.local / "kbd-layout-viewer5.desktop").exists())  # not installed here
        self.assertFalse((self.local / "fcitx5-configtool.desktop").exists())  # stays in the menu
        self.assertEqual(FCITX5_ENTRY, (self.applications / "org.fcitx.Fcitx5.desktop").read_text(encoding="utf-8"))

    def test_kept_entries_are_not_hidden(self) -> None:
        for name in ("fcitx5-configtool.desktop", "org.fcitx.Fcitx5.Addon.Lotus.Settings.desktop"):
            self.assertNotIn(name, migration.HIDDEN_ENTRIES)

    def test_manifest(self) -> None:
        manifest = json.loads((FOLDER / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual("anytime", manifest["unattended"])
        self.assertNotIn("desktops", manifest)  # both editions
        self.assertIn("bộ gõ", manifest["title"])


if __name__ == "__main__":
    unittest.main()
