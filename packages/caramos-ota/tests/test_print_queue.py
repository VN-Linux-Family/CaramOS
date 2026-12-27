"""Print Queue (ticket H-1251), migration 20261205100100: every print job of every printer in one window from the
menu (caramos-print-queue), and on Cinnamon the CaramOS Print Queue applet on the panel, shown only while something
prints."""

from __future__ import annotations

import gettext
import importlib
import importlib.machinery
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update import deferred
from caramos_ota_update.context import MigrationContext

import iso_1x

ROOT = Path(__file__).resolve().parents[1]
ISO_CINNAMON = iso_1x.COMMON / "etc/dconf/db/local.d/01-caramos-task17-panel"
SCRIPT = ROOT / "usr/bin/caramos-print-queue"
WORDS = ROOT / "po/caramos-print-queue"
APPLET = ROOT / "usr/share/caramos-ota/applets/caramos-printers@caramos"
DESKTOP_FILE = ROOT / "usr/share/applications/caramos-print-queue.desktop"
migration = importlib.import_module("caramos_ota_update.migrations.20261205100100_print_queue.migration")

# Cinnamon's enabled-applets on a fresh CaramOS 1.5.4 install (gaps where first-login migrations took applets out),
# and the ISO's defaults up to now (no gaps).
INSTALLED = ("['panel1:left:0:Cinnamenu@json:0', 'panel1:center:0:grouped-window-list@cinnamon.org:1', "
             "'panel1:right:0:systray@cinnamon.org:2', 'panel1:right:3:notifications@cinnamon.org:5', "
             "'panel1:right:5:calendar@cinnamon.org:7', 'panel1:right:6:caramos-control-center@caramos:0', "
             "'panel1:right:7:caramos-help@caramos:8', 'panel1:right:8:cornerbar@cinnamon.org:9']")
ISO_1_5_4 = ("['panel1:left:0:Cinnamenu@json:0', 'panel1:center:0:grouped-window-list@cinnamon.org:1', "
             "'panel1:right:0:systray@cinnamon.org:2', 'panel1:right:1:notifications@cinnamon.org:5', "
             "'panel1:right:2:calendar@cinnamon.org:7', 'panel1:right:3:caramos-control-center@caramos:0', "
             "'panel1:right:4:caramos-help@caramos:8', 'panel1:right:5:cornerbar@cinnamon.org:9']")


def applets(value: str) -> list[str]:
    return eval(value)  # noqa: S307 - a list of strings written by the test or the migration


class CinnamonPanelTests(unittest.TestCase):
    def test_after_the_tray_in_a_free_place(self) -> None:
        new = migration.add_printers(INSTALLED)
        expected = applets(INSTALLED)
        expected.insert(3, "panel1:right:1:caramos-printers@caramos:10")
        self.assertEqual(expected, applets(new), "position 1 is free: nothing else moves")
        self.assertEqual(new, migration.add_printers(new), "once")
        self.assertEqual(new, migration.add_printers("@as " + new))

    def test_the_applets_after_it_move_on_when_the_place_is_taken(self) -> None:
        self.assertEqual(
            ["panel1:left:0:Cinnamenu@json:0", "panel1:center:0:grouped-window-list@cinnamon.org:1",
             "panel1:right:0:systray@cinnamon.org:2", "panel1:right:1:caramos-printers@caramos:10",
             "panel1:right:2:notifications@cinnamon.org:5", "panel1:right:3:calendar@cinnamon.org:7",
             "panel1:right:4:caramos-control-center@caramos:0", "panel1:right:5:caramos-help@caramos:8",
             "panel1:right:6:cornerbar@cinnamon.org:9"],
            applets(migration.add_printers(ISO_1_5_4)))

    def test_without_a_tray_it_goes_first(self) -> None:
        value = ISO_1_5_4.replace("'panel1:right:0:systray@cinnamon.org:2', ", "")
        new = applets(migration.add_printers(value))
        self.assertEqual("panel1:right:0:caramos-printers@caramos:10", new[2])
        self.assertIn("panel1:right:1:notifications@cinnamon.org:5", new, "position 0 was the tray's: free")
        taken = ISO_1_5_4.replace("'panel1:right:0:systray@cinnamon.org:2', ", "").replace("right:1:notif", "right:0:notif")
        self.assertIn("panel1:right:1:notifications@cinnamon.org:5", applets(migration.add_printers(taken)))

    def test_only_the_panel_with_feedback_and_help_changes(self) -> None:
        value = ISO_1_5_4[:-1] + ", 'panel2:right:0:systray@cinnamon.org:11', 'panel2:right:1:sound@cinnamon.org:12']"
        new = applets(migration.add_printers(value))
        self.assertIn("panel1:right:1:caramos-printers@caramos:13", new)
        self.assertIn("panel2:right:1:sound@cinnamon.org:12", new, "the other panel keeps its places")

    def test_a_panel_that_has_it_already(self) -> None:
        for applet in ("caramos-printers@caramos", "printers@cinnamon.org"):
            value = INSTALLED[:-1] + f", 'panel1:left:1:{applet}:12']"
            self.assertEqual(value, migration.add_printers(value), "Cinnamon's printers applet put there by hand too")

    def test_no_feedback_and_help_no_printer(self) -> None:
        value = INSTALLED.replace(", 'panel1:right:7:caramos-help@caramos:8'", "")
        self.assertEqual(value, migration.add_printers(value), "a panel changed by hand stays")

    def test_values_it_does_not_know(self) -> None:
        for value in ("", "nonsense", "['a:b']", "[1, 2]",
                      INSTALLED.replace("panel1:right:3:notifications", "panel1:right:x:notifications")):
            self.assertIsNone(migration.add_printers(value), value)

    def test_the_next_applet_id(self) -> None:
        self.assertEqual(10, migration.next_id(INSTALLED))
        self.assertEqual(0, migration.next_id("@as []"))
        self.assertIsNone(migration.next_id("nonsense"))

    def test_the_defaults_file(self) -> None:
        source = f"[org/cinnamon]\nenabled-applets={ISO_1_5_4}\npanels-height=['1:48']\n\n[org/other]\nx=1\n"
        new = migration.updated_defaults(source)
        self.assertIn(f"enabled-applets={migration.add_printers(ISO_1_5_4)}\nnext-applet-id=11\n", new)
        self.assertTrue(new.endswith("panels-height=['1:48']\n\n[org/other]\nx=1\n"))
        self.assertEqual(new, migration.updated_defaults(new), "once")
        self.assertIsNone(migration.updated_defaults(f"[org/other]\nenabled-applets={ISO_1_5_4}\n"))
        for kept, value in ((False, 3), (True, 40)):
            with self.subTest(next_applet_id=value):
                text = migration.updated_defaults(source.replace("panels-height", f"next-applet-id={value}\n"
                                                                                  "panels-height"))
                self.assertIn(f"next-applet-id={value if kept else 11}\n", text)
                self.assertEqual(1, text.count("next-applet-id="))

    def test_new_installs_have_it(self) -> None:
        iso = ISO_CINNAMON.read_text(encoding="utf-8")
        self.assertIn(f"enabled-applets={migration.add_printers(ISO_1_5_4)}\nnext-applet-id=11\n", iso)
        self.assertEqual(iso, migration.updated_defaults(iso), "nothing left for the migration to add")

    def test_dconf_update_waits_for_people_logged_in(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "01-caramos-task17-panel"
            path.write_text(f"[org/cinnamon]\nenabled-applets={ISO_1_5_4}\n", encoding="utf-8")
            flag = Path(tmp) / "dconf-update-pending"
            context = MigrationContext()
            with mock.patch.object(context, "run_command") as run, mock.patch.object(context, "log"), \
                    mock.patch.object(migration.help_applet, "_session_bus", return_value=Path(tmp) / "bus"), \
                    mock.patch.object(deferred, "DCONF_FLAG", flag):
                (Path(tmp) / "bus").touch()
                migration.cinnamon_defaults(context, [("minh", 1000, Path(tmp))], path)
                run.assert_not_called()
                self.assertIn("caramos-printers@caramos", path.read_text(encoding="utf-8"))
                self.assertTrue(flag.is_file(), "dconf update at the next start, before anyone logs in")
                flag.unlink()
                (Path(tmp) / "bus").unlink()
                path.write_text(f"[org/cinnamon]\nenabled-applets={ISO_1_5_4}\n", encoding="utf-8")
                migration.cinnamon_defaults(context, [("minh", 1000, Path(tmp))], path)
                run.assert_called_once_with(["dconf", "update"], allow_fail=True)


class GSettings:
    """gsettings of one user: get and set org.cinnamon keys in a table."""

    def __init__(self, enabled: str, next_applet_id: str = "0") -> None:
        self.values = {"enabled-applets": enabled, "next-applet-id": next_applet_id}
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        self.calls.append(list(args))
        if args[0] == "get":
            return subprocess.CompletedProcess(args, 0, self.values[args[2]] + "\n", "")
        self.values[args[2]] = args[3]
        return subprocess.CompletedProcess(args, 0, "", "")

    def sets(self) -> list[str]:
        return [call[2] for call in self.calls if call[0] == "set"]


class UserPanelTests(unittest.TestCase):
    def test_a_user_gets_the_applet_and_a_next_applet_id_after_it(self) -> None:
        gsettings = GSettings(INSTALLED)
        messages: list[str] = []
        migration.printers_for(gsettings, messages.append, "minh")
        self.assertEqual(["enabled-applets", "next-applet-id"], gsettings.sets())
        self.assertEqual(migration.add_printers(INSTALLED), gsettings.values["enabled-applets"])
        self.assertEqual("11", gsettings.values["next-applet-id"])
        self.assertIn("the panel of minh shows a printer while something prints", messages)

    def test_nothing_to_set_when_it_is_there(self) -> None:
        gsettings = GSettings(migration.add_printers(INSTALLED), "11")
        migration.printers_for(gsettings, lambda _message: None, "minh")
        self.assertEqual([], gsettings.sets())

    def test_a_next_applet_id_from_the_old_panels_is_fixed_too(self) -> None:
        gsettings = GSettings(migration.add_printers(INSTALLED), "int32 0")
        migration.printers_for(gsettings, lambda _message: None, "minh")
        self.assertEqual(["next-applet-id"], gsettings.sets())

    def test_a_higher_next_applet_id_stays(self) -> None:
        gsettings = GSettings(INSTALLED, "25")
        migration.printers_for(gsettings, lambda _message: None, "minh")
        self.assertEqual(["enabled-applets"], gsettings.sets())

    def test_a_panel_it_cannot_read_stays(self) -> None:
        for answer in (subprocess.CompletedProcess([], 1, "", "no bus"), subprocess.CompletedProcess([], 0, "x\n", "")):
            calls = []
            migration.printers_for(lambda args, answer=answer: calls.append(args) or answer, lambda _m: None, "minh")
            self.assertEqual(1, len(calls))

    def test_through_the_users_gsettings(self) -> None:
        gsettings = GSettings(INSTALLED)
        with mock.patch.object(migration.help_applet, "_user_environment", return_value={}) as environment, \
                mock.patch.object(migration.help_applet, "_gsettings",
                                  side_effect=lambda _user, _env, args: gsettings(args)), \
                mock.patch.object(MigrationContext, "log"):
            migration.cinnamon_user(MigrationContext(), "minh", 1000, Path("/home/minh"))
        environment.assert_called_once_with("minh", 1000, Path("/home/minh"))
        self.assertEqual(["enabled-applets", "next-applet-id"], gsettings.sets())


class Session(deferred.Session):
    """A login whose commands answer from a table instead of running."""

    def __init__(self, desktop: str, gsettings: GSettings) -> None:
        super().__init__("minh", 1000, Path("/home/minh"), desktop, environ={})
        self.answer = gsettings
        self.commands: list[list[str]] = []

    def run(self, args, timeout=deferred.COMMAND_TIMEOUT):  # noqa: ANN001
        self.commands.append(list(args))
        return self.answer(list(args)[1:])

    def log(self, message: str) -> None:
        self.messages.append(message)


class RunTests(unittest.TestCase):
    """While someone works, their panel waits for their next login; every other account changes at once."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.queue = self.root / "login-actions"
        self.runtime = self.root / "run/user"
        (self.runtime / "1000").mkdir(parents=True)
        (self.runtime / "1000/bus").touch()   # minh is logged in, lan is not
        for name, value in (("QUEUE_DIR", self.queue), ("RUNTIME_ROOT", self.runtime),
                            ("DCONF_FLAG", self.root / "dconf-update-pending")):
            patcher = mock.patch.object(deferred, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.users = [("minh", 1000, self.root / "minh"), ("lan", 1001, self.root / "lan")]
        self.applet = self.root / "caramos-printers@caramos"
        self.applet.mkdir()
        (self.applet / "applet.js").touch()

    def run_cinnamon(self, unattended: bool) -> list[str]:
        context = MigrationContext(unattended=unattended)
        with mock.patch.object(migration, "PRINTERS_DIR", self.applet), \
                mock.patch.object(migration.help_applet, "_desktop_users", return_value=self.users), \
                mock.patch.object(migration, "cinnamon_defaults"), \
                mock.patch.object(migration, "cinnamon_user") as user, mock.patch.object(context, "log"):
            migration.run(context, "cinnamon")
        return [call.args[1] for call in user.call_args_list]

    def queued(self, uid: int = 1000) -> list[str]:
        data = json.loads(deferred.queue_file(uid).read_text(encoding="utf-8"))
        return [f"{entry['migration']}/{entry['action']}" for entry in data["actions"]]

    def test_an_automatic_update_leaves_a_logged_in_panel_for_the_next_login(self) -> None:
        self.assertEqual(["lan"], self.run_cinnamon(unattended=True))
        self.assertEqual([f"{migration.MIGRATION}/printers-applet"], self.queued())
        self.assertFalse(deferred.queue_file(1001).exists())

    def test_the_update_center_changes_every_panel_at_once(self) -> None:
        self.assertEqual(["minh", "lan"], self.run_cinnamon(unattended=False))
        self.assertFalse(self.queue.exists())

    def test_the_system_defaults_come_before_the_users(self) -> None:
        order: list[str] = []
        context = MigrationContext()
        with mock.patch.object(migration, "PRINTERS_DIR", self.applet), \
                mock.patch.object(migration.help_applet, "_desktop_users", return_value=self.users), \
                mock.patch.object(migration, "cinnamon_defaults", side_effect=lambda *_a: order.append("system")), \
                mock.patch.object(migration, "cinnamon_user", side_effect=lambda *_a: order.append("user")), \
                mock.patch.object(context, "log"):
            migration.run(context, "cinnamon")
        self.assertEqual(["system", "user", "user"], order)

    def test_no_applet_no_change(self) -> None:
        context = MigrationContext()
        with mock.patch.object(migration, "PRINTERS_DIR", self.root / "missing"), \
                mock.patch.object(migration, "cinnamon_user") as user, mock.patch.object(context, "log"):
            migration.run(context, "cinnamon")
        user.assert_not_called()

    def test_xfce_has_the_menu_entry_only(self) -> None:
        context = MigrationContext()
        with mock.patch.object(migration, "run_cinnamon") as cinnamon, mock.patch.object(context, "log") as log:
            migration.run(context, "xfce")
        cinnamon.assert_not_called()
        self.assertIn("Print Queue is in the menu", log.call_args.args[0])

    def test_the_next_login_adds_it_before_cinnamon_starts(self) -> None:
        gsettings = GSettings(INSTALLED)
        session = Session("cinnamon", gsettings)
        migration.LOGIN_ACTIONS["printers-applet"](session)
        self.assertTrue(all(command[0] == "gsettings" for command in session.commands), "as the user: no runuser")
        self.assertEqual(["enabled-applets", "next-applet-id"], gsettings.sets())
        session = Session("xfce", GSettings(INSTALLED))
        migration.LOGIN_ACTIONS["printers-applet"](session)
        self.assertEqual([], session.commands)


class PrintQueueWindowTests(unittest.TestCase):
    """caramos-print-queue: system-config-printer's job list, for every printer."""

    def run_script(self, main_loop=None) -> tuple[mock.MagicMock, mock.MagicMock]:
        jobviewer = types.ModuleType("jobviewer")
        jobviewer.JobViewer = mock.MagicMock()
        config = types.ModuleType("config")
        config.PACKAGE, config.localedir = "system-config-printer", "/usr/share/locale"
        gi = types.ModuleType("gi")
        gi.require_version = mock.MagicMock()
        repository = types.ModuleType("gi.repository")
        repository.Gdk, repository.GLib, repository.Gtk = mock.MagicMock(), mock.MagicMock(), mock.MagicMock()
        repository.Gtk.main.side_effect = main_loop
        gi.repository = repository
        cups = types.ModuleType("cups")
        cups.setUser, cups.getUser = mock.MagicMock(), mock.MagicMock(return_value="minh")
        glib_loop = types.ModuleType("dbus.mainloop.glib")
        glib_loop.DBusGMainLoop = mock.MagicMock()
        modules = {"jobviewer": jobviewer, "config": config, "gi": gi, "gi.repository": repository, "cups": cups,
                   "dbus": types.ModuleType("dbus"), "dbus.mainloop": types.ModuleType("dbus.mainloop"),
                   "dbus.mainloop.glib": glib_loop}
        loader = importlib.machinery.SourceFileLoader("caramos_print_queue", str(SCRIPT))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        with mock.patch.dict(sys.modules, modules), mock.patch.object(sys, "path", list(sys.path)), \
                mock.patch("gettext.install") as install, mock.patch("locale.setlocale"), \
                mock.patch("builtins._", str, create=True):
            self.assertEqual(0, module.main())
            self.assertEqual(module.PKGDATA, sys.path[0], "system-config-printer's modules come first")
        install.assert_called_once_with(domain="system-config-printer", localedir="/usr/share/locale")
        repository.GLib.set_prgname.assert_called_once_with("caramos-print-queue")
        return jobviewer.JobViewer, repository.Gtk

    def test_every_job_of_every_printer(self) -> None:
        viewer, gtk = self.run_script()
        viewer.assert_called_once_with(None, None, my_jobs=False, specific_dests=None)
        viewer.return_value.connect.assert_called_once_with("finished", gtk.main_quit)
        gtk.main.assert_called_once_with()

    def test_its_window_is_print_queue(self) -> None:
        with mock.patch("gettext.dgettext", side_effect=lambda domain, text: f"{domain}:{text}") as dgettext:
            viewer, _gtk = self.run_script()
        viewer.return_value.JobsWindow.set_title.assert_called_once_with("caramos-ota:Print Queue")
        viewer.return_value.job_ui_manager.get_action.assert_called_once_with("/close")
        viewer.return_value.job_ui_manager.get_action.return_value.set_label.assert_called_once_with("caramos-ota:Close")
        self.assertEqual([mock.call("caramos-ota", "Print Queue"), mock.call("caramos-ota", "Close")], dgettext.call_args_list)

    def test_its_words_are_vietnamese_without_ubuntus_language_pack(self) -> None:
        """Job, User, Document: a computer installed without a network has no language-pack-gnome-vi, where
        system-config-printer's Vietnamese is. What CaramOS does not say itself still comes from there."""
        if shutil.which("msgfmt") is None:
            self.skipTest("msgfmt not installed")
        words = {}

        def main_loop() -> None:
            words.update({text: _(text) for text in ("Job", "User", "Document", "Pending", "Only in the pack")})  # noqa: F821

        with tempfile.TemporaryDirectory() as folder:
            messages = Path(folder) / "vi/LC_MESSAGES"
            messages.mkdir(parents=True)
            subprocess.run(["msgfmt", "--check", "-o", str(messages / "caramos-print-queue.mo"), str(WORDS / "vi.po")], check=True)
            pack = 'msgid ""\nmsgstr "Content-Type: text/plain; charset=UTF-8\\n"\nmsgid "Job"\nmsgstr "Công việc"\n' \
                   'msgid "Only in the pack"\nmsgstr "Chỉ có trong gói"\n'
            subprocess.run(["msgfmt", "-o", str(messages / "system-config-printer.mo"), "-"], input=pack, text=True, check=True)
            find = gettext.find
            for language, expected in (("vi_VN.UTF-8", ["Số", "Người in", "Tài liệu", "Đang chờ", "Chỉ có trong gói"]),
                                       ("en_US.UTF-8", ["Job", "User", "Document", "Pending", "Only in the pack"])):
                with self.subTest(language=language), mock.patch.dict("os.environ", {"LANGUAGE": language}), \
                        mock.patch("gettext.find", side_effect=lambda domain, localedir=None, languages=None, all=False:
                                   find(domain, folder, languages, all)):
                    self.run_script(main_loop)
                    self.assertEqual(expected, list(words.values()))

    def test_every_word_of_the_window_has_vietnamese(self) -> None:
        if shutil.which("msgmerge") is None:
            self.skipTest("msgmerge not installed")
        merged = subprocess.run(["msgmerge", "--no-fuzzy-matching", "-o", "-", str(WORDS / "vi.po"), str(WORDS / "caramos-print-queue.pot")],
                                capture_output=True, text=True, check=True).stdout
        for state in ("--untranslated", "--only-obsolete", "--only-fuzzy"):
            left = subprocess.run(["msgattrib", state, "--no-wrap", "-"], input=merged, capture_output=True, text=True, check=True)
            self.assertNotIn("msgid \"", left.stdout.partition("\n\n")[2], state)

    def test_the_words_of_its_ui_file_are_vietnamese_too(self) -> None:
        """GtkBuilder asks C's gettext for them, in system-config-printer's own domain."""
        catalog = (ROOT / "po/system-config-printer/vi_VN.po").read_text(encoding="utf-8")
        for text in ("Refresh job list", "_Refresh", "Show completed jobs", "Show _completed jobs"):
            self.assertRegex(catalog, rf'\nmsgid "{text}"\nmsgstr ".+"\n')
        # The window of the printers: "Printers - localhost" and "Add" were English (no Vietnamese in the language pack).
        self.assertIn('\nmsgid "Printers - %s"\nmsgstr "Máy in - %s"\n', catalog)
        self.assertIn('\nmsgid "Add"\nmsgstr "Thêm"\n', catalog)
        self.assertIn('\nmsgid "Connect"\nmsgstr "Kết nối"\n', catalog)

    def test_the_menu_entry(self) -> None:
        text = DESKTOP_FILE.read_text(encoding="utf-8")
        for line in ("Name=Print Queue", "Name[vi]=Hàng đợi in", "Exec=caramos-print-queue",
                     "StartupWMClass=caramos-print-queue", "Icon=caramos-print-queue"):
            self.assertIn(line + "\n", text)
        self.assertNotIn("OnlyShowIn", text, "both editions")
        self.assertIn("TryExec=system-config-printer\n", text, "the window is system-config-printer's job list")
        control = (ROOT / "debian/control").read_text(encoding="utf-8")
        recommends = control.split("\nRecommends:", 1)[1].split("\nSuggests:", 1)[0]
        self.assertIn("system-config-printer", [name.strip(" ,") for name in recommends.split("\n")])
        keywords = next(line for line in text.splitlines() if line.startswith("Keywords="))
        for word in ("hủy in", "lệnh in", "hàng đợi", "cancel", "queue"):
            self.assertIn(word, keywords)
        install = (ROOT / "debian/install").read_text(encoding="utf-8").splitlines()
        self.assertIn("usr/bin/caramos-print-queue usr/bin/", install)
        self.assertIn("usr/share/applications/caramos-print-queue.desktop usr/share/applications/", install)
        self.assertTrue(SCRIPT.stat().st_mode & 0o111, "executable")


class AppletTests(unittest.TestCase):
    """The panel applet: a printer and the number of jobs while there are jobs; a click opens Print Queue."""

    def test_the_applet(self) -> None:
        metadata = json.loads((APPLET / "metadata.json").read_text(encoding="utf-8"))
        self.assertEqual(migration.PRINTERS, metadata["uuid"])
        self.assertEqual(1, metadata["max-instances"])
        code = (APPLET / "applet.js").read_text(encoding="utf-8")
        for needle in ("const ICON = 'printer-symbolic';", "const LPSTAT = '/usr/bin/lpstat';",
                       "{argv: [LPSTAT, '-o']}", "const PRINT_QUEUE = 'caramos-print-queue';",
                       "Util.spawn([PRINT_QUEUE]);", "'org.cups.cupsd.Notifier'", "'/org/cups/cupsd/Notifier'",
                       "Gio.DBus.system.signal_unsubscribe(this._cupsSignal);", "this.actor.hide();",
                       "const TEXT_DOMAIN = 'caramos-ota';"):
            self.assertIn(needle, code)
        self.assertNotIn("timeout_add_seconds", code, "nothing asks CUPS between its signals")
        install = (ROOT / "debian/install").read_text(encoding="utf-8").splitlines()
        self.assertIn("usr/share/caramos-ota/applets/caramos-printers@caramos usr/share/cinnamon/applets/", install)

    def test_its_words_are_translated(self) -> None:
        catalog = (ROOT / "po/caramos-ota/vi.po").read_text(encoding="utf-8")
        self.assertIn('msgid "Print Queue"\nmsgstr "Hàng đợi in"\n', catalog)
        self.assertIn('msgstr[0] "Có %d lệnh in đang chờ. Bấm để xem hoặc hủy lệnh in."\n', catalog)


class ManifestTests(unittest.TestCase):
    def test_manifest(self) -> None:
        manifest = json.loads((Path(migration.__file__).parent / "manifest.json").read_text(encoding="utf-8"))
        self.assertNotIn("desktops", manifest, "both editions: Print Queue is in both menus")
        self.assertEqual("anytime", manifest["unattended"],
                         "an automatic update leaves a logged-in user's panel for their next login")
        self.assertIn("lần đăng nhập sau", manifest["release_notes_vi"][-1])
        self.assertIn("Hàng đợi in", manifest["release_notes_vi"][0])
        self.assertEqual(len(manifest["release_notes_vi"]), len(manifest["release_notes_en"]))


if __name__ == "__main__":
    unittest.main()
