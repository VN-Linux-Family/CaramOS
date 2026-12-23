"""Automatic updates, the Update Center's side: the switches, why an update waited, and telling each user how an automatic
update went (caramos_ota_notifier.auto_update, ui, app)."""

from __future__ import annotations

import inspect
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from caramos_ota import auto_update as system
from caramos_ota_notifier import app, ui
from caramos_ota_notifier import auto_update as notifier

ROOT = Path(__file__).parents[1]
DIST = ROOT / "usr/lib/python3/dist-packages"
UI = DIST / "caramos_ota_notifier/ui.py"

UPDATE = {"release": "1.4.1", "current_version": "1.4.0", "migration_ids": ["20261123100000_automatic_updates"],
          "packages": [{"name": "CaramOS tự cập nhật", "name_en": "CaramOS updates itself",
                        "description": "Từ nay bản CaramOS mới tự cài khi có.",
                        "description_en": "From now on new CaramOS versions install by themselves."}]}
NOW = datetime(2026, 11, 23, 12, 0).astimezone()


def result(outcome: str = system.DONE, *, age_days: float = 0, restart: bool = False, now: datetime = NOW,
           **extra) -> dict:
    finished = now - timedelta(days=age_days)
    return dict({"schema": 1, "id": "20261123120000-abcd1234", "outcome": outcome, "exit_code": 0 if outcome == system.DONE else 1,
                 "started_at": (finished - timedelta(minutes=2)).isoformat(), "finished_at": finished.isoformat(),
                 "from_version": "1.4.0", "to_version": "1.4.1", "restart": restart, "update": UPDATE,
                 "update_key": system.update_key(UPDATE), "output": "Error: Migration update failed.\n"}, **extra)


def just_now(outcome: str = system.DONE) -> dict:
    """A result that has just finished by the real clock: notify_result() and at_login() read the clock, and a result
    older than MAX_AGE_DAYS is not shown."""

    return result(outcome, now=datetime.now().astimezone())


def builder_source(name: str) -> str:
    source = UI.read_text(encoding="utf-8")
    return source.split(f"def {name}", 1)[1].split("\ndef ", 1)[0]


class SwitchTests(unittest.TestCase):
    def test_flipping_the_switch_asks_pkexec_and_reads_the_setting_back(self) -> None:
        with mock.patch.object(notifier.subprocess, "run") as run, \
                mock.patch.object(notifier.auto_update, "is_enabled", return_value=False):
            self.assertFalse(notifier.change(False))
        self.assertEqual(["pkexec", system.HELPER, "off"], run.call_args.args[0])
        with mock.patch.object(notifier.subprocess, "run", side_effect=subprocess.TimeoutExpired("pkexec", 300)), \
                mock.patch.object(notifier.auto_update, "is_enabled", return_value=True):
            self.assertTrue(notifier.change(False))   # the window was left open: nothing changed

    def test_flipping_the_system_switch_asks_pkexec_and_reads_the_setting_back(self) -> None:
        with mock.patch.object(notifier.subprocess, "run") as run, \
                mock.patch.object(notifier.system_update, "is_enabled", return_value=False):
            self.assertFalse(notifier.change_system(False))
        self.assertEqual(["pkexec", system.HELPER, "system", "off"], run.call_args.args[0])
        with mock.patch.object(notifier.subprocess, "run", side_effect=subprocess.TimeoutExpired("pkexec", 300)), \
                mock.patch.object(notifier.system_update, "is_enabled", return_value=True):
            self.assertTrue(notifier.change_system(False))

    def test_why_the_update_waited(self) -> None:
        last = {"outcome": system.SKIPPED, "reason": system.METERED, "update": system.update_key(UPDATE)}
        with mock.patch.object(notifier, "enabled", return_value=True):
            self.assertEqual(system.METERED, notifier.waiting_reason(UPDATE, {system.STATUS_KEY: last}))
            self.assertEqual("", notifier.waiting_reason(dict(UPDATE, release="1.4.2"), {system.STATUS_KEY: last}))
            self.assertEqual("", notifier.waiting_reason(UPDATE, {}))
            self.assertEqual("", notifier.waiting_reason(None, {system.STATUS_KEY: last}))
            failed = dict(last, outcome=system.FAILED, reason="")
            self.assertEqual(system.FAILED_BEFORE, notifier.waiting_reason(UPDATE, {system.STATUS_KEY: failed}))
            unknown = dict(last, reason="cosmic rays")
            self.assertEqual("", notifier.waiting_reason(UPDATE, {system.STATUS_KEY: unknown}))
        with mock.patch.object(notifier, "enabled", return_value=False):
            self.assertEqual("", notifier.waiting_reason(UPDATE, {system.STATUS_KEY: last}))

    def test_a_failed_try_is_not_current_once_a_later_run_got_further(self) -> None:
        # The automatic try failed, then "Update now" installed that step and another one waits (exit code 11).
        failed_at = datetime(2026, 11, 23, 3, 0).astimezone().isoformat()
        later = datetime(2026, 11, 23, 9, 0).astimezone().isoformat()
        earlier = datetime(2026, 11, 23, 1, 0).astimezone().isoformat()
        failed = {"at": failed_at, "outcome": system.FAILED, "reason": "", "update": system.update_key(UPDATE)}
        with mock.patch.object(notifier, "enabled", return_value=True):
            for status, finished, expected in (("pending", later, ""), ("pending", earlier, system.FAILED_BEFORE),
                                               ("failed", later, system.FAILED_BEFORE),
                                               ("pending", "garbage", system.FAILED_BEFORE)):
                with self.subTest(status=status, finished=finished):
                    state = {system.STATUS_KEY: failed,
                             "transaction": {"status": status, "finished_at": finished}}
                    self.assertEqual(expected, notifier.waiting_reason(UPDATE, state))
        stale = {"outcome": system.FAILED, "finished_at": failed_at, "update_key": system.update_key(UPDATE)}
        state = {"available_update": UPDATE, "transaction": {"status": "pending", "finished_at": later}}
        self.assertFalse(notifier.relevant(dict(stale, finished_at=failed_at), state, datetime(2026, 11, 23, 12, 0).astimezone()))
        state["transaction"]["finished_at"] = earlier
        self.assertTrue(notifier.relevant(stale, state, datetime(2026, 11, 23, 12, 0).astimezone()))

    def test_every_reason_has_a_sentence(self) -> None:
        for reason in system.REASONS:
            with self.subTest(reason=reason):
                self.assertTrue(ui.waiting_text(reason))
        self.assertEqual("", ui.waiting_text(""))
        self.assertEqual(("Automatic updates",
                          "New versions of CaramOS install by themselves, and you are told when they are done."),
                         ui.auto_update_texts())
        self.assertEqual(
            ("Install system fixes automatically",
             "Security and bug fixes for Ubuntu, Firefox and the kernel, installed in the background while the "
             "computer is plugged in."),
            ui.system_update_texts(),
        )

    def test_a_running_update_is_not_a_retry_waiting(self) -> None:
        def answer(text):
            return mock.Mock(return_value=SimpleNamespace(stdout=text))

        self.assertTrue(notifier.service_running(answer("ActiveState=active\nSubState=running\n")))
        self.assertFalse(notifier.service_running(answer("ActiveState=activating\nSubState=auto-restart\n")))
        self.assertFalse(notifier.service_running(answer("ActiveState=inactive\nSubState=dead\n")))
        self.assertFalse(notifier.service_running(mock.Mock(side_effect=OSError)))


class PendingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.waiting = {"available_update": UPDATE}

    def test_an_installed_update_is_told_once(self) -> None:
        done = result()
        self.assertEqual(notifier.DONE_NOTIFICATION, notifier.pending(done, {}, {}, at_login=False, now=NOW))
        self.assertEqual(notifier.DONE_NOTIFICATION, notifier.pending(done, {}, {}, at_login=True, now=NOW))
        self.assertIsNone(notifier.pending(done, {}, {"notified": done["id"]}, at_login=True, now=NOW))
        self.assertIsNone(notifier.pending(result(age_days=20), {}, {}, at_login=True, now=NOW))
        self.assertIsNone(notifier.pending(None, {}, {}, at_login=True, now=NOW))

    def test_a_failure_shows_its_page_at_login_until_it_was_opened(self) -> None:
        failed = result(system.FAILED)
        self.assertEqual(notifier.FAILED_NOTIFICATION, notifier.pending(failed, self.waiting, {}, at_login=False, now=NOW))
        self.assertIsNone(notifier.pending(failed, self.waiting, {"notified": failed["id"]}, at_login=False, now=NOW))
        self.assertEqual(notifier.FAILED_PAGE,
                         notifier.pending(failed, self.waiting, {"notified": failed["id"]}, at_login=True, now=NOW))
        self.assertIsNone(notifier.pending(failed, self.waiting, {"opened": failed["id"]}, at_login=True, now=NOW))

    def test_a_failure_is_moot_once_the_update_is_installed(self) -> None:
        failed = result(system.FAILED)
        self.assertIsNone(notifier.pending(failed, {}, {}, at_login=True, now=NOW))
        other = {"available_update": dict(UPDATE, release="1.4.2")}
        self.assertIsNone(notifier.pending(failed, other, {}, at_login=True, now=NOW))

    def test_what_the_user_saw_is_kept_in_their_home(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-r", str(tmp)], check=False))
        self.assertEqual(tmp / "caramos/auto-update.json", notifier.seen_file({"XDG_STATE_HOME": str(tmp)}))
        path = tmp / "caramos/auto-update.json"
        done = result()
        self.assertTrue(notifier.mark(done, "notified", path=path))
        self.assertFalse(notifier.mark(done, "notified", path=path))   # another notifier was first
        self.assertTrue(notifier.mark(done, "notified", "opened", path=path))
        self.assertEqual({"notified": done["id"], "opened": done["id"]}, notifier.load_seen(path))
        self.assertEqual({}, notifier.load_seen(tmp / "missing.json"))


class NotificationTests(unittest.TestCase):
    def test_texts(self) -> None:
        self.assertEqual(("CaramOS updated to 1.4.1", "Some changes show after you log in again.", "See what's new"),
                         notifier.notification_texts(result()))
        self.assertEqual("Restart to finish.", notifier.notification_texts(result(restart=True))[1])
        self.assertEqual("CaramOS was updated", notifier.notification_texts(result(to_version="1.4.0"))[0])
        self.assertEqual(("CaramOS could not update itself",
                          "Open the Update Center to see what went wrong and to ask for help.", "View details"),
                         notifier.notification_texts(result(system.FAILED)))

    def test_the_vietnamese_words_the_owner_asked_for(self) -> None:
        """With the compiled catalog: "CaramOS đã cập nhật lên X.Y.Z", "Xem có gì mới", "Khởi động lại để hoàn tất"."""

        if subprocess.run(["which", "msgfmt"], capture_output=True).returncode != 0:
            self.skipTest("msgfmt is not installed")
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-r", str(tmp)], check=False))
        (tmp / "vi/LC_MESSAGES").mkdir(parents=True)
        subprocess.run(["msgfmt", "-o", str(tmp / "vi/LC_MESSAGES/caramos-ota.mo"), str(ROOT / "po/caramos-ota/vi.po")],
                       check=True)
        code = ("import json\n"
                "from caramos_ota_notifier import auto_update as n, ui\n"
                "done = {'outcome': 'done', 'from_version': '1.4.0', 'to_version': '1.4.1', 'restart': True}\n"
                "print(json.dumps([n.notification_texts(done), ui.auto_update_texts()]))\n")
        env = dict(os.environ, PYTHONPATH=str(DIST), CARAMOS_OTA_LOCALEDIR=str(tmp), LANGUAGE="vi", LANG="vi_VN.UTF-8")
        run = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(0, run.returncode, run.stderr)
        texts, switch = json.loads(run.stdout)
        self.assertEqual(["CaramOS đã cập nhật lên 1.4.1", "Khởi động lại để hoàn tất.", "Xem có gì mới"], texts)
        self.assertEqual("Tự động cập nhật", switch[0])

    def test_the_notification_is_shown_once_and_its_button_opens_the_update_center(self) -> None:
        done = just_now()
        with mock.patch.object(notifier.auto_update, "read_result", return_value=done), \
                mock.patch.object(notifier, "read_state", return_value={}), \
                mock.patch.object(notifier, "load_seen", return_value={}), \
                mock.patch.object(notifier, "mark", return_value=True) as mark, \
                mock.patch.object(notifier, "show_notification") as show:
            self.assertEqual(0, notifier.notify_result())
        mark.assert_called_once_with(done, "notified")
        title, body, button, on_open = show.call_args.args
        self.assertEqual(("CaramOS updated to 1.4.1", "See what's new"), (title, button))
        self.assertIs(notifier.open_update_center, on_open)
        with mock.patch.object(notifier.auto_update, "read_result", return_value=done), \
                mock.patch.object(notifier, "read_state", return_value={}), \
                mock.patch.object(notifier, "load_seen", return_value={"notified": done["id"]}), \
                mock.patch.object(notifier, "show_notification") as show:
            notifier.notify_result()
        show.assert_not_called()

    def fake_notify(self, server: str):
        """A stand-in for gi.repository.Notify that records the notification."""

        notes = []

        class Note:
            def __init__(self, title, body, icon) -> None:
                self.title, self.body, self.icon = title, body, icon
                self.actions, self.hints, self.image, self.timeout = [], {}, None, None
                notes.append(self)

            def set_image_from_pixbuf(self, image) -> None:
                self.image = image

            def set_hint(self, key, value) -> None:
                self.hints[key] = value

            def set_timeout(self, timeout) -> None:
                self.timeout = timeout

            def add_action(self, action, label, callback) -> None:
                self.actions.append((action, label))

            def connect(self, *_args) -> None:
                pass

            def show(self) -> None:
                pass

        fake = SimpleNamespace(init=lambda _name: True, uninit=lambda: None,
                               get_server_caps=lambda: ["actions", "body"],
                               get_server_info=lambda: (True, server, "vendor", "1.0", "1.2"),
                               Notification=SimpleNamespace(new=Note))
        return fake, notes

    def show_with(self, server: str, image=object()):
        fake, notes = self.fake_notify(server)
        loop = mock.Mock()
        glib = SimpleNamespace(MainLoop=lambda: loop, Variant=lambda kind, value: (kind, value),
                               timeout_add_seconds=lambda *_args: None, Error=Exception)
        repository = SimpleNamespace(Notify=fake, GLib=glib)
        # A stand-in for PyGObject as a whole: Launchpad's builders have none.
        fake_gi = SimpleNamespace(require_version=lambda *_args: None, repository=repository)
        with mock.patch.dict(sys.modules, {"gi": fake_gi, "gi.repository": repository}), \
                mock.patch.object(notifier, "logo_image", return_value=image):
            self.assertTrue(notifier.show_notification("CaramOS updated to 1.4.1", "Restart to finish.",
                                                       "See what's new", lambda: None))
        return notes[0]

    def test_one_button_on_every_desktop(self) -> None:
        cinnamon = self.show_with("cinnamon")
        self.assertEqual([("default", "See what's new"), ("open", "See what's new")], cinnamon.actions)
        xfce = self.show_with("Xfce Notify Daemon")   # shows every action as a button
        self.assertEqual([("open", "See what's new")], xfce.actions)

    def test_the_logo_is_a_small_picture_and_the_popup_stays_long_enough_to_press_it(self) -> None:
        image = object()
        note = self.show_with("Xfce Notify Daemon", image)
        self.assertIs(image, note.image)
        self.assertIsNone(note.icon)   # xfce4-notifyd drew the 512 px themed icon as it is
        self.assertEqual(notifier.POPUP_MS, note.timeout)
        self.assertEqual(("s", "caramos-update-center"), note.hints["desktop-entry"])
        self.assertEqual("caramos-update-center", self.show_with("cinnamon", image=None).icon)

    def test_the_logo_picture(self) -> None:
        with mock.patch.object(notifier, "ICON_FILE", ROOT / "missing.svg"), \
                mock.patch.object(notifier, "LOGO_FILE", ROOT / "usr/share/pixmaps/caramos-logo.png"):
            image = notifier.logo_image()
        if image is None:
            self.skipTest("GdkPixbuf is not available")
        self.assertEqual((notifier.IMAGE_SIZE, notifier.IMAGE_SIZE), (image.get_width(), image.get_height()))
        with mock.patch.object(notifier, "ICON_FILE", ROOT / "missing.svg"), \
                mock.patch.object(notifier, "LOGO_FILE", ROOT / "missing.png"):
            self.assertIsNone(notifier.logo_image())

    def test_the_picture_is_the_update_center_icon_when_it_can_be_read(self) -> None:
        self.assertEqual("/usr/share/icons/hicolor/64x64/apps/caramos-update-center.png", str(notifier.ICON_FILE))
        png = ROOT / str(notifier.ICON_FILE).lstrip("/")
        with mock.patch.object(notifier, "ICON_FILE", png), \
                mock.patch.object(notifier, "LOGO_FILE", ROOT / "missing.png"):
            image = notifier.logo_image()
        if image is None:
            self.skipTest("GdkPixbuf is not available")
        self.assertEqual((notifier.IMAGE_SIZE, notifier.IMAGE_SIZE), (image.get_width(), image.get_height()))

    def test_the_button_gets_a_scope_of_its_own_under_systemd(self) -> None:
        with mock.patch.dict(os.environ, {"INVOCATION_ID": "x"}), mock.patch.object(notifier.subprocess, "Popen") as popen:
            notifier.open_update_center()
        self.assertEqual(["systemd-run", "--user", "--scope", "--quiet", "--collect", "--",
                          "/usr/bin/caramos-ota-notifier", "--show-auto-update"], popen.call_args.args[0])

    def test_at_login(self) -> None:
        failed = just_now(system.FAILED)
        with mock.patch.object(notifier.auto_update, "read_result", return_value=failed), \
                mock.patch.object(notifier, "read_state", return_value={"available_update": UPDATE}), \
                mock.patch.object(notifier, "load_seen", return_value={}), \
                mock.patch.object(notifier, "mark") as mark:
            self.assertIs(failed, notifier.at_login())
        mark.assert_called_once_with(failed, "notified", "opened")
        done = just_now()
        with mock.patch.object(notifier.auto_update, "read_result", return_value=done), \
                mock.patch.object(notifier, "read_state", return_value={}), \
                mock.patch.object(notifier, "load_seen", return_value={}), \
                mock.patch.object(notifier.subprocess, "Popen") as popen:
            self.assertIsNone(notifier.at_login())
        self.assertEqual(["/usr/bin/caramos-ota-notifier", "--auto-update-result"], popen.call_args.args[0])

    def test_the_failure_detail_says_it_was_automatic(self) -> None:
        detail = notifier.failure_detail(result(system.FAILED))
        self.assertTrue(detail.startswith("Automatic update (caramos-ota --auto-upgrade), "))
        self.assertIn("exit code 1", detail.splitlines()[0])
        self.assertTrue(detail.endswith("Error: Migration update failed."))


class PageTests(unittest.TestCase):
    def test_the_pages_have_the_switch(self) -> None:
        # Under the changes, beside Details on a large screen (_changes).
        self.assertIn("extras = [_auto_update_list(Gtk, Adw, auto_update)] if auto_update is not None else []",
                      builder_source("build_update_page"))
        self.assertIn("_auto_update_list(Gtk, Adw, auto_update)", builder_source("build_no_update_page"))
        self.assertIn("extra=extra", builder_source("build_no_update_page"))
        page = builder_source("build_auto_updated_page")
        self.assertIn("extras = [_auto_update_list(Gtk, Adw, auto_update)] if auto_update is not None else []", page)
        self.assertIn("return _page(Gtk, Adw, children, buttons, hint=hint, wide=wide)", page)
        # Both switches are rows of a libadwaita boxed list: title, description, the control at the right.
        switch = builder_source("_auto_update_list")
        self.assertIn("Gtk.Switch(", switch)
        self.assertIn('switch.connect("state-set", state_set)', switch)
        self.assertIn("Adw.ActionRow(", switch)
        self.assertIn("row.add_suffix(switch)", switch)
        self.assertIn("Adw.PreferencesGroup()", switch)
        self.assertIn("auto_update_texts()", switch)
        self.assertIn("system_update_texts()", switch)

    def test_the_page_of_an_automatic_update(self) -> None:
        self.assertEqual(("Updated to CaramOS 1.4.1", "CaramOS installed this update by itself.",
                          "Some changes show after you log in again."), ui.auto_updated_texts(result()))
        self.assertEqual("Restart to finish.", ui.auto_updated_texts(result(restart=True))[2])
        # With Restart on the page, as Driver Check's after a driver.
        self.assertEqual("Restart to finish. Save your work first.",
                         ui.auto_updated_texts(result(restart=True), can_restart=True)[2])
        self.assertEqual("Some changes show after you log in again.",
                         ui.auto_updated_texts(result(), can_restart=True)[2])
        # A part waits: a restart does not finish the update, it brings what is installed (the notification's words).
        waiting = result(restart=True, waiting=True)
        self.assertEqual(("Part of the CaramOS update is installed", "The rest cannot install right now.",
                          "Restart the computer to use it."), ui.auto_updated_texts(waiting))
        self.assertEqual(notifier.notification_texts(waiting)[1], ui.auto_updated_texts(waiting)[2])
        self.assertEqual("Restart the computer to use it. Save your work first.",
                         ui.auto_updated_texts(waiting, can_restart=True)[2])

    def test_restart_only_when_a_restart_finishes_it(self) -> None:
        page = builder_source("build_auto_updated_page")
        self.assertIn('restart = bool(result.get("restart")) and on_restart is not None', page)
        self.assertIn('buttons = [close, _button(Gtk, _("Restart"), on_restart, suggested=True)]', page)
        self.assertIn('close = _button(Gtk, _("Later"), on_close)', page)
        self.assertIn('close.connect("map", lambda button: button.grab_focus())', page)


class RestartTests(unittest.TestCase):
    def test_the_desktop_restarts_the_computer(self) -> None:
        installed = lambda *names: (lambda name: f"/usr/bin/{name}" if name in names else None)   # noqa: E731
        self.assertEqual(("xfce4-session-logout", "--reboot"),
                         app.restart_command(installed("xfce4-session-logout", "systemctl")))
        self.assertEqual(("systemctl", "reboot"), app.restart_command(installed("systemctl")))
        self.assertIsNone(app.restart_command(installed()))
        # cinnamon-session-quit --reboot shows Cinnamon's Restart dialog, even with --no-prompt.
        self.assertNotIn("cinnamon-session-quit", [command[0] for command in app.RESTART_COMMANDS])

    def test_cinnamon_s_session_manager_first(self) -> None:
        popen = mock.Mock()
        self.assertTrue(app.restart_computer(popen, ask=lambda: True))
        popen.assert_not_called()
        with mock.patch.object(app, "restart_command", return_value=("xfce4-session-logout", "--reboot")):
            self.assertTrue(app.restart_computer(popen, ask=lambda: False))
        self.assertEqual(["xfce4-session-logout", "--reboot"], popen.call_args.args[0])
        self.assertTrue(popen.call_args.kwargs["start_new_session"])
        with mock.patch.object(app, "restart_command", return_value=None):
            self.assertFalse(app.restart_computer(popen, ask=lambda: False))
        with mock.patch.object(app, "restart_command", return_value=("systemctl", "reboot")):
            self.assertFalse(app.restart_computer(mock.Mock(side_effect=OSError("gone")), ask=lambda: False))

    def test_the_session_manager_is_asked_without_its_dialog(self) -> None:
        self.assertEqual(("org.gnome.SessionManager", "/org/gnome/SessionManager", "org.gnome.SessionManager"),
                         app.SESSION_MANAGER)
        source = inspect.getsource(app.ask_session_manager)
        self.assertIn('"RequestReboot"', source)   # Reboot shows the dialog
        self.assertIn("NO_AUTO_START", source)


class Page(str):
    """A page, named by its stack name."""


class FakeSwitchStack:
    def __init__(self) -> None:
        self.children = {}
        self.visible = None

    def add_named(self, child, name: str) -> None:
        self.children[name] = child

    def set_visible_child_name(self, name: str) -> None:
        self.visible = name

    def get_child_by_name(self, name: str):
        return self.children.get(name)

    def remove(self, child) -> None:
        self.children = {name: page for name, page in self.children.items() if page is not child}


class ControllerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.stack = FakeSwitchStack()
        self.window = mock.Mock()
        self.patches = [
            mock.patch.object(app, "build_update_window", return_value=(self.window, self.stack)),
            mock.patch.object(app, "build_update_page", return_value=Page("info")),
            mock.patch.object(app, "build_progress_page", return_value=(Page("progress"), mock.Mock(), mock.Mock(), mock.Mock())),
            mock.patch.object(app, "build_no_update_page", return_value=Page("no-update")),
            mock.patch.object(app, "build_auto_updated_page", return_value="auto-updated"),
            mock.patch.object(app, "build_result_page", return_value="result"),
            mock.patch.object(app.auto_update_ui, "enabled", return_value=True),
            mock.patch.object(app.auto_update_ui, "system_enabled", return_value=True),
        ]
        for patcher in self.patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def controller(self, update_info=None, auto_result=None):
        return app.UpdateWindowController(mock.Mock(), mock.Mock(), update_info, {"current_version": "1.4.0"},
                                          auto_result=auto_result)

    def test_the_update_page_has_the_switch_and_why_it_waited(self) -> None:
        with mock.patch.object(app.auto_update_ui, "waiting_reason", return_value=system.METERED):
            controller = self.controller(UPDATE)
        switch = app.build_update_page.call_args.kwargs["auto_update"]
        self.assertEqual((True, True, system.METERED), (switch.enabled, switch.system_enabled, switch.note))
        self.assertEqual(controller.toggle_auto_update, switch.on_toggle)
        self.assertEqual(controller.toggle_system_update, switch.on_system_toggle)

    def test_the_no_update_page_has_the_switch(self) -> None:
        self.controller()
        switch = app.build_no_update_page.call_args.kwargs["auto_update"]
        self.assertTrue(switch.enabled)
        self.assertTrue(switch.system_enabled)
        self.assertEqual("no-update", self.stack.visible)

    def test_what_an_automatic_update_installed(self) -> None:
        done = result()
        self.controller(auto_result=done)
        self.assertEqual("auto-updated", self.stack.visible)
        self.assertIs(done, app.build_auto_updated_page.call_args.args[0])
        switch = app.build_auto_updated_page.call_args.kwargs["auto_update"]
        self.assertTrue(switch.enabled)
        self.assertTrue(switch.system_enabled)

    def test_the_page_can_restart_the_computer(self) -> None:
        for command, expected in ((("systemctl", "reboot"), app.restart_computer), (None, None)):
            with self.subTest(command=command), mock.patch.object(app, "restart_command", return_value=command):
                self.controller(auto_result=result(restart=True))
                self.assertIs(expected, app.build_auto_updated_page.call_args.kwargs["on_restart"])

    def test_a_failed_automatic_update_shows_the_failure_page_with_ask_for_help(self) -> None:
        failed = result(system.FAILED)
        with mock.patch.object(app.problem, "help_available", return_value=True), \
                mock.patch.object(app.problem, "ask_for_help") as ask:
            controller = self.controller(auto_result=failed)
            outcome, detail, close, on_help, on_retry = app.build_result_page.call_args.args
            on_help()
        self.assertEqual((app.FAILED, controller.close, None), (outcome, close, on_retry))
        self.assertEqual(UPDATE, app.build_result_page.call_args.kwargs["update_info"])
        self.assertEqual("result", self.stack.visible)
        ask.assert_called_once_with(detail, UPDATE)
        self.assertIn("Error: Migration update failed.", detail)

    def test_flipping_the_switch_changes_the_setting_in_a_thread(self) -> None:
        controller = self.controller()
        finished = []
        with mock.patch.object(app.threading, "Thread") as thread, \
                mock.patch.object(app.auto_update_ui, "change", return_value=False) as change:
            controller.toggle_auto_update(False, finished.append)
            thread.call_args.kwargs["target"]()
        change.assert_called_once_with(False)
        controller.GLib.idle_add.assert_called_once_with(finished.append, False)

    def test_flipping_the_system_switch_changes_the_setting_in_a_thread(self) -> None:
        controller = self.controller()
        finished = []
        with mock.patch.object(app.threading, "Thread") as thread, \
                mock.patch.object(app.auto_update_ui, "change_system", return_value=False) as change_system:
            controller.toggle_system_update(False, finished.append)
            thread.call_args.kwargs["target"]()
        change_system.assert_called_once_with(False)
        controller.GLib.idle_add.assert_called_once_with(finished.append, False)


class LoginChoiceTests(unittest.TestCase):
    """An update that waits, at login, with automatic updates on: the Update Center opens only when the user must act."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.seen = Path(self.tmp.name) / "auto-update.json"
        for name, value in (("live_session", False), ("overlay_root", False)):
            patcher = mock.patch.object(notifier.auto_update, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for name, value in (("enabled", True), ("service_running", False)):
            patcher = mock.patch.object(notifier, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def state(self, reason: str = "", outcome: str = system.SKIPPED) -> dict:
        if not reason and outcome == system.SKIPPED:
            return {}
        return {system.STATUS_KEY: {"outcome": outcome, "reason": reason, "update": system.update_key(UPDATE)}}

    def choose(self, state: dict, now: datetime = NOW) -> str:
        return notifier.login_choice(UPDATE, state, now=now, path=self.seen)

    def test_reasons_that_retry_by_themselves_open_nothing(self) -> None:
        for reason in sorted(notifier.TRIES_AGAIN_BY_ITSELF) + [""]:
            with self.subTest(reason=reason):
                self.seen.unlink(missing_ok=True)
                self.assertEqual(notifier.LOGIN_SILENT, self.choose(self.state(reason)))

    def test_reasons_that_need_the_user_open_the_update_center(self) -> None:
        for reason in (system.GAVE_UP, system.DISK, system.FAILED_BEFORE):
            with self.subTest(reason=reason):
                self.assertEqual(notifier.LOGIN_WINDOW, self.choose(self.state(reason)))
        self.assertEqual(notifier.LOGIN_WINDOW, self.choose(self.state(outcome=system.FAILED)))

    def test_every_reason_is_sorted(self) -> None:
        needs_user = set(system.REASONS) - notifier.TRIES_AGAIN_BY_ITSELF - notifier.WAITS_ITS_TURN
        self.assertEqual({system.LIVE, system.OVERLAY, system.DISK, system.FAILED_BEFORE, system.GAVE_UP,
                          system.PPA_DISABLED, system.HELD}, needs_user)

    def test_waiting_its_turn_says_nothing_for_weeks(self) -> None:
        self.assertEqual({system.ROLLOUT, system.ROLLOUT_UNREACHABLE, system.NOT_PUBLISHED, system.NOT_DOWNLOADED},
                         notifier.WAITS_ITS_TURN)
        for reason in sorted(notifier.WAITS_ITS_TURN):
            with self.subTest(reason=reason):
                self.seen.unlink(missing_ok=True)
                state = self.state(reason)
                self.assertEqual(notifier.LOGIN_SILENT, self.choose(state))
                self.assertEqual(notifier.LOGIN_SILENT, self.choose(state, NOW + timedelta(days=3)))
                self.assertEqual(notifier.LOGIN_SILENT, self.choose(state, NOW + timedelta(days=30)))
                self.assertFalse(self.seen.exists())

    def test_a_notice_after_three_days_then_once_a_day(self) -> None:
        state = self.state(system.NO_NETWORK)
        self.assertEqual(notifier.LOGIN_SILENT, self.choose(state))
        self.assertEqual(notifier.LOGIN_SILENT, self.choose(state, NOW + timedelta(days=2, hours=23)))
        self.assertEqual(notifier.LOGIN_NOTICE, self.choose(state, NOW + timedelta(days=3)))
        self.assertEqual(notifier.LOGIN_SILENT, self.choose(state, NOW + timedelta(days=3, hours=5)))
        self.assertEqual(notifier.LOGIN_NOTICE, self.choose(state, NOW + timedelta(days=4, hours=1)))

    def test_a_newer_update_starts_its_own_wait(self) -> None:
        self.choose(self.state(system.METERED))
        newer = dict(UPDATE, release="1.4.2")
        self.assertEqual(notifier.LOGIN_SILENT,
                         notifier.login_choice(newer, {}, now=NOW + timedelta(days=5), path=self.seen))
        keys = [key for key in json.loads(self.seen.read_text()) if key.startswith(notifier.WAITING_SINCE)]
        self.assertEqual([notifier.WAITING_SINCE + system.update_key(newer)], keys)

    def test_installing_now_opens_nothing_and_off_opens_the_update_center(self) -> None:
        with mock.patch.object(notifier, "service_running", return_value=True):
            self.assertEqual(notifier.LOGIN_SILENT, self.choose(self.state(system.GAVE_UP)))
        with mock.patch.object(notifier, "enabled", return_value=False):
            self.assertEqual(notifier.LOGIN_WINDOW, self.choose({}))

    def test_nothing_opens_by_itself_on_the_live_usb_or_a_frozen_drive(self) -> None:
        for name in ("live_session", "overlay_root"):
            with self.subTest(name=name), mock.patch.object(notifier.auto_update, name, return_value=True), \
                    mock.patch.object(notifier, "enabled", return_value=False):
                self.assertEqual(notifier.LOGIN_SILENT, self.choose({}))

    def test_the_notice(self) -> None:
        title, body, button = notifier.waiting_notice_texts(UPDATE)
        self.assertEqual("CaramOS 1.4.1 is waiting to install", title)
        self.assertEqual("Update now", button)
        self.assertIn("by itself", body)
        with mock.patch.object(notifier, "show_notification") as show:
            self.assertEqual(0, notifier.notify_waiting(UPDATE))
        self.assertIs(notifier.open_update_window, show.call_args.args[3])
        with mock.patch.object(notifier.subprocess, "Popen") as popen, mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("INVOCATION_ID", None)
            notifier.open_update_window()
        self.assertEqual([notifier.NOTIFIER], popen.call_args.args[0])


class MainTests(unittest.TestCase):
    def run_main(self, argv, **patches):
        defaults = {"has_display": True, "read_available_update": None, "read_no_update_status": {},
                    "resolve_available_update_now": (None, {})}
        defaults.update(patches)
        stack = [mock.patch.object(app, name, return_value=value) for name, value in defaults.items()]
        # The test machine may itself run on an overlay (a container build).
        stack += [mock.patch.object(app.auto_update_ui.auto_update, name, return_value=False)
                  for name in ("live_session", "overlay_root")]
        stack.append(mock.patch.object(app.reboot_notice, "at_login"))
        stack.append(mock.patch.object(app, "import_gtk", return_value=(mock.Mock(), object(), mock.Mock())))
        controller = mock.patch.object(app, "UpdateWindowController")
        for patcher in stack:
            patcher.start()
            self.addCleanup(patcher.stop)
        with controller as built:
            code = app.main(argv)
        return code, built

    def test_the_user_unit_only_notifies(self) -> None:
        with mock.patch.object(app.auto_update_ui, "notify_result", return_value=0) as notify, \
                mock.patch.object(app, "import_gtk") as gtk:
            self.assertEqual(0, app.main(["--auto-update-result"]))
        notify.assert_called_once_with()
        gtk.assert_not_called()

    def test_the_reboot_notice_unit_only_notifies(self) -> None:
        with mock.patch.object(app.reboot_notice, "notify", return_value=0) as notify, \
                mock.patch.object(app, "import_gtk") as gtk:
            self.assertEqual(0, app.main(["--reboot-notice"]))
        notify.assert_called_once_with()
        gtk.assert_not_called()

    def test_a_failure_opens_its_page_at_login(self) -> None:
        failed = result(system.FAILED)
        with mock.patch.object(app.auto_update_ui, "at_login", return_value=failed):
            code, built = self.run_main(["--autostart"], read_available_update=UPDATE)
        self.assertEqual(0, code)
        self.assertIs(failed, built.call_args.kwargs["auto_result"])

    def test_no_update_page_at_login_while_the_automatic_update_installs_it(self) -> None:
        with mock.patch.object(app.auto_update_ui, "at_login", return_value=None), \
                mock.patch.object(app.auto_update_ui, "enabled", return_value=True), \
                mock.patch.object(app.auto_update_ui, "service_running", return_value=True):
            code, built = self.run_main(["--autostart"], read_available_update=UPDATE)
        self.assertEqual(0, code)
        built.assert_not_called()

    def test_with_automatic_updates_off_the_login_shows_the_update_as_before(self) -> None:
        with mock.patch.object(app.auto_update_ui, "at_login", return_value=None), \
                mock.patch.object(app.auto_update_ui, "enabled", return_value=False), \
                mock.patch.object(app.auto_update_ui, "service_running", return_value=True):
            _code, built = self.run_main(["--autostart"], read_available_update=UPDATE)
        self.assertIs(UPDATE, built.call_args.args[2])
        self.assertIsNone(built.call_args.kwargs["auto_result"])

    def test_an_update_that_installs_by_itself_opens_nothing_at_login(self) -> None:
        with mock.patch.object(app.auto_update_ui, "at_login", return_value=None), \
                mock.patch.object(app.auto_update_ui, "login_choice", return_value=app.auto_update_ui.LOGIN_SILENT):
            code, built = self.run_main(["--autostart"], read_available_update=UPDATE)
        self.assertEqual(0, code)
        built.assert_not_called()

    def test_an_update_waiting_for_days_gets_a_notification_not_a_window(self) -> None:
        with mock.patch.object(app.auto_update_ui, "at_login", return_value=None), \
                mock.patch.object(app.auto_update_ui, "login_choice", return_value=app.auto_update_ui.LOGIN_NOTICE), \
                mock.patch.object(app.auto_update_ui, "notify_waiting", return_value=0) as notify:
            code, built = self.run_main(["--autostart"], read_available_update=UPDATE)
        self.assertEqual(0, code)
        notify.assert_called_once_with(UPDATE)
        built.assert_not_called()

    def test_see_whats_new_opens_the_last_result(self) -> None:
        done = result()
        with mock.patch.object(app.auto_update_ui.auto_update, "read_result", return_value=done), \
                mock.patch.object(app.auto_update_ui, "mark") as mark:
            _code, built = self.run_main(["--show-auto-update"])
        mark.assert_called_once_with(done, "notified", "opened")
        self.assertIs(done, built.call_args.kwargs["auto_result"])


if __name__ == "__main__":
    unittest.main()
