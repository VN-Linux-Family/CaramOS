"""Tests for caramos_ota_notifier.reboot_notice: restart notification after a background kernel update."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "usr/lib/python3/dist-packages"
for _entry in (DIST, ROOT):
    if _entry.is_dir() and str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

from caramos_ota_notifier import app, auto_update as notifier, reboot_notice  # noqa: E402
from host_files import engine_of_this_series as setUpModule  # noqa: E402,F401

RUNNING_KERNEL = "6.14.0-35-generic"
NEW_KERNEL = "6.14.0-37-generic"
NEWER_KERNEL = "6.14.0-39-generic"


def fake_notify(server: str = "cinnamon"):
    """A stand-in for gi.repository.Notify that records notifications and their action callbacks."""

    notes = []

    class Note:
        def __init__(self, title, body, icon) -> None:
            self.title, self.body, self.icon = title, body, icon
            self.actions, self.callbacks, self.hints, self.image, self.timeout = [], {}, {}, None, None
            notes.append(self)

        def set_image_from_pixbuf(self, image) -> None:
            self.image = image

        def set_hint(self, key, value) -> None:
            self.hints[key] = value

        def set_timeout(self, timeout) -> None:
            self.timeout = timeout

        def add_action(self, action, label, callback) -> None:
            self.actions.append((action, label))
            self.callbacks[action] = callback

        def connect(self, *_args) -> None:
            pass

        def show(self) -> None:
            pass

    fake = SimpleNamespace(
        init=lambda _name: True,
        uninit=lambda: None,
        get_server_caps=lambda: ["actions", "body"],
        get_server_info=lambda: (True, server, "vendor", "1.0", "1.2"),
        Notification=SimpleNamespace(new=Note),
    )
    return fake, notes


class RebootNoticeTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.notice_file = self.root / "reboot-required-notice"
        self.state_home = self.root / "state"
        self.seen_path = self.state_home / "caramos" / "reboot-notice.json"
        self.running = RUNNING_KERNEL
        self.enterContext(mock.patch.object(reboot_notice, "NOTICE_FILE", self.notice_file))
        self.enterContext(mock.patch.object(reboot_notice.os, "uname", side_effect=lambda: SimpleNamespace(release=self.running)))
        self.enterContext(mock.patch.object(reboot_notice.system_update, "load_state", return_value={}))
        self.enterContext(mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(self.state_home)}, clear=False))

    def write_notice(self, content: str) -> None:
        self.notice_file.write_text(content, encoding="utf-8")


class NoticeDecisionTests(RebootNoticeTestCase):
    def test_seen_file_uses_xdg_state_home_or_local_state(self) -> None:
        self.assertEqual(self.seen_path, reboot_notice.seen_file({"XDG_STATE_HOME": str(self.state_home)}))
        default_seen = reboot_notice.seen_file({"XDG_STATE_HOME": ""})
        self.assertEqual(Path(".local/state/caramos/reboot-notice.json"), Path(*default_seen.parts[-4:]))

    def test_missing_or_empty_notice_file_does_nothing(self) -> None:
        with mock.patch.object(notifier, "show_notification") as show:
            self.assertEqual(0, reboot_notice.notify())
            self.write_notice("   \n")
            self.assertEqual(0, reboot_notice.notify())
        show.assert_not_called()
        self.assertFalse(self.seen_path.exists())

    def test_running_kernel_already_equal_does_nothing(self) -> None:
        self.running = NEW_KERNEL
        self.write_notice(f"{NEW_KERNEL}\n")
        with mock.patch.object(notifier, "show_notification") as show:
            self.assertEqual(0, reboot_notice.notify())
        show.assert_not_called()
        self.assertFalse(self.seen_path.exists())

    def test_shown_once_per_release_with_exact_vietnamese_texts(self) -> None:
        self.write_notice(f"{NEW_KERNEL}\n")
        with mock.patch.object(notifier, "show_notification") as show, \
                mock.patch.object(reboot_notice.subprocess, "run") as run:
            self.assertEqual(0, reboot_notice.notify())
            self.assertEqual(0, reboot_notice.notify())
        title, body, button = reboot_notice.notification_texts()
        show.assert_called_once_with(title, body, button, reboot_notice.reboot)
        run.assert_not_called()   # never restarts by itself
        self.assertEqual({"notified": NEW_KERNEL}, json.loads(self.seen_path.read_text(encoding="utf-8")))

    def test_a_newer_kernel_release_is_shown_once_more(self) -> None:
        self.write_notice(f"{NEW_KERNEL}\n")
        with mock.patch.object(notifier, "show_notification") as show:
            reboot_notice.notify()
            self.write_notice(f"{NEWER_KERNEL}\n")
            reboot_notice.notify()
            reboot_notice.notify()
        self.assertEqual(2, show.call_count)
        self.assertEqual({"notified": NEWER_KERNEL}, json.loads(self.seen_path.read_text(encoding="utf-8")))

    def test_corrupt_seen_file_does_not_block_the_notice(self) -> None:
        self.seen_path.parent.mkdir(parents=True, exist_ok=True)
        self.seen_path.write_text("{not-json", encoding="utf-8")
        self.write_notice(f"{NEW_KERNEL}\n")
        with mock.patch.object(notifier, "show_notification") as show:
            self.assertEqual(0, reboot_notice.notify())
        show.assert_called_once()
        self.assertEqual({"notified": NEW_KERNEL}, json.loads(self.seen_path.read_text(encoding="utf-8")))


class OldKernelTests(RebootNoticeTestCase):
    """Months on a kernel without security fixes: said once."""

    def setUp(self) -> None:
        super().setUp()
        self.system = {"waits": "dkms-does-not-build: evdi/1.14.2, virtualbox/7.0", "kernel_since": self.ago(100)}
        self.enterContext(mock.patch.object(reboot_notice.system_update, "load_state", side_effect=lambda: self.system))
        self.enterContext(mock.patch.object(reboot_notice.system_update, "is_enabled", side_effect=lambda: self.on))
        self.on = True

    def ago(self, days: int) -> str:
        return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")

    def shown(self) -> list:
        with mock.patch.object(notifier, "show_notification") as show:
            self.assertEqual(0, reboot_notice.notify())
        return show.call_args_list

    def test_said_once_with_the_drivers(self) -> None:
        with mock.patch.object(reboot_notice.subprocess, "Popen") as popen:
            reboot_notice.at_login()
            popen.assert_called_once()
            (call,) = self.shown()
            self.assertIn("evdi, virtualbox", call.args[1])
            self.assertEqual([], self.shown())
            reboot_notice.at_login()
            popen.assert_called_once()

    def test_said_again_when_it_happens_again(self) -> None:
        self.assertEqual(1, len(self.shown()))
        self.system["kernel_since"] = self.ago(95)
        self.assertEqual(1, len(self.shown()))

    def test_not_said(self) -> None:
        for change in ({"kernel_since": self.ago(30)}, {"kernel_since": "x"}, {"kernel_since": None}, {"waits": ""},
                       {"waits": "no-room-for-kernel: /boot 120"}):
            with self.subTest(change), mock.patch.dict(self.system, change):
                self.assertEqual([], self.shown())
        self.on = False   # nothing would come by itself
        self.assertEqual([], self.shown())

    def test_a_restart_goes_first(self) -> None:
        self.write_notice(f"{NEW_KERNEL}\n")
        self.assertEqual(reboot_notice.reboot, self.shown()[0].args[3])
        self.assertEqual(reboot_notice.ask_about_the_kernel, self.shown()[0].args[3])

    def test_the_button_asks_for_help(self) -> None:
        with mock.patch.dict(os.environ), mock.patch.object(reboot_notice.subprocess, "Popen") as popen:
            os.environ.pop("INVOCATION_ID", None)
            reboot_notice.ask_about_the_kernel()
        self.assertEqual("/usr/bin/caramos-help", popen.call_args.args[0][0])
        self.assertIn("evdi, virtualbox", popen.call_args.args[0][-1])

    def test_the_window_for_help_outlives_the_service_of_the_notice(self) -> None:
        with mock.patch.dict(os.environ, {"INVOCATION_ID": "x"}), \
                mock.patch.object(reboot_notice.subprocess, "Popen") as popen:
            reboot_notice.ask_about_the_kernel()
        self.assertEqual(["systemd-run", "--user", "--scope", "--quiet", "--collect", "--", "/usr/bin/caramos-help",
                          "--message"], popen.call_args.args[0][:-1])


class NotificationAndButtonTests(RebootNoticeTestCase):
    def show_with_fake_notify(self, server: str, *, click_button: bool = False):
        fake, notes = fake_notify(server)

        class Loop:
            def __init__(self) -> None:
                self.quits = 0

            def run(self) -> None:
                if click_button and notes:
                    notes[0].callbacks["open"](notes[0], "open")

            def quit(self) -> None:
                self.quits += 1

        loop = Loop()
        glib = SimpleNamespace(
            MainLoop=lambda: loop,
            Variant=lambda kind, value: (kind, value),
            timeout_add_seconds=lambda *_args: None,
            Error=Exception,
        )
        repository = SimpleNamespace(Notify=fake, GLib=glib)
        fake_gi = SimpleNamespace(require_version=lambda *_args: None, repository=repository)
        with mock.patch.dict(sys.modules, {"gi": fake_gi, "gi.repository": repository}), \
                mock.patch.object(notifier, "logo_image", return_value=object()), \
                mock.patch.object(reboot_notice.subprocess, "run") as run:
            self.assertEqual(0, reboot_notice.notify())
        return notes[0], run, loop

    def test_reuses_show_notification_without_restarting_by_itself(self) -> None:
        self.write_notice(f"{NEW_KERNEL}\n")
        note, run, _loop = self.show_with_fake_notify("cinnamon", click_button=False)
        title, body, button = reboot_notice.notification_texts()
        self.assertEqual(title, note.title)
        self.assertEqual(body, note.body)
        self.assertEqual([("default", button), ("open", button)], note.actions)
        run.assert_not_called()

    def test_xfce_shows_a_single_restart_button(self) -> None:
        self.write_notice(f"{NEW_KERNEL}\n")
        note, run, _loop = self.show_with_fake_notify("Xfce Notify Daemon", click_button=False)
        self.assertEqual([("open", reboot_notice.notification_texts()[2])], note.actions)
        run.assert_not_called()

    def test_pressing_the_button_restarts_through_the_session(self) -> None:
        """`systemctl reboot` went past the session manager: a text that was not saved was lost without a question."""
        self.write_notice(f"{NEW_KERNEL}\n")
        with mock.patch.object(reboot_notice.session_restart, "restart_computer") as restart:
            _note, run, loop = self.show_with_fake_notify("cinnamon", click_button=True)
        restart.assert_called_once()
        run.assert_not_called()
        self.assertGreaterEqual(loop.quits, 1)

    def test_the_restart_on_xfce_is_waited_for(self) -> None:
        """This program ends after the click, and systemd then stops all that its service started."""
        done = self.root / "asked-the-session"
        command = ("sh", "-c", f"sleep 0.3; touch '{done}'")
        with mock.patch.object(reboot_notice.session_restart.restart_computer, "__defaults__",
                               (subprocess.Popen, lambda: False, lambda: command)):
            reboot_notice.reboot()
        self.assertTrue(done.exists())


class LoginAndAppWiringTests(RebootNoticeTestCase):
    def test_at_login_spawns_reboot_notice_only_when_pending(self) -> None:
        with mock.patch.object(reboot_notice.subprocess, "Popen") as popen:
            reboot_notice.at_login()
            popen.assert_not_called()

            self.write_notice(f"{NEW_KERNEL}\n")
            reboot_notice.at_login()
            self.assertEqual(["/usr/bin/caramos-ota-notifier", "--reboot-notice"], popen.call_args.args[0])
            self.assertTrue(popen.call_args.kwargs["start_new_session"])

        # Already running that kernel: silent at login.
        self.running = NEW_KERNEL
        with mock.patch.object(reboot_notice.subprocess, "Popen") as popen:
            reboot_notice.at_login()
            popen.assert_not_called()

        # Different kernel, but already shown to this user: silent at login.
        self.running = RUNNING_KERNEL
        reboot_notice.mark(NEW_KERNEL)
        with mock.patch.object(reboot_notice.subprocess, "Popen") as popen:
            reboot_notice.at_login()
            popen.assert_not_called()

    def test_cli_flag_runs_reboot_notice_without_gtk(self) -> None:
        with mock.patch.object(app.reboot_notice, "notify", return_value=0) as notify, \
                mock.patch.object(app, "import_gtk") as gtk:
            self.assertEqual(0, app.main(["--reboot-notice"]))
        notify.assert_called_once_with()
        gtk.assert_not_called()

    def test_autostart_checks_reboot_notice_at_login(self) -> None:
        with mock.patch.object(app, "has_display", return_value=True), \
                mock.patch.object(app, "import_gtk", return_value=(mock.Mock(), object(), mock.Mock())), \
                mock.patch.object(app, "read_available_update", return_value=None), \
                mock.patch.object(app, "read_no_update_status", return_value={}), \
                mock.patch.object(app.auto_update_ui, "at_login", return_value=None) as auto_login, \
                mock.patch.object(app.reboot_notice, "at_login") as reboot_login, \
                mock.patch.object(app, "UpdateWindowController") as controller:
            self.assertEqual(0, app.main(["--autostart"]))
        auto_login.assert_called_once_with()
        reboot_login.assert_called_once_with()
        controller.assert_not_called()


if __name__ == "__main__":
    unittest.main()
