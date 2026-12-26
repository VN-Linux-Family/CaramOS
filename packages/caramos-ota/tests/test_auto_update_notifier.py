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
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from caramos_ota import auto_update as system
from caramos_ota_notifier import app, ui
from caramos_ota_notifier import auto_update as notifier
from host_files import engine_of_this_series as setUpModule  # noqa: F401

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
        # With every kind of detail a wait can carry (Task 1 of plan 4b): none, the disk's, /boot's, package names,
        # and words that are none of these.
        details = ("", "/ 740", "/boot 12", "/boot read-only", "xfce4-whiskermenu-plugin",
                   "dconf-cli xfce4-whiskermenu-plugin", "caramos-desktop-xfce=1.7.0-0caramos1", "garbage; reboot")
        for reason in system.REASONS:
            for detail in details:
                with self.subTest(reason=reason, detail=detail):
                    self.assertTrue(ui.waiting_text(reason, detail))
                    self.assertEqual(ui.waiting_text(reason, detail), ui.waiting_text(reason, detail).strip())
        self.assertEqual("", ui.waiting_text(""))
        self.assertEqual("", ui.waiting_text("", "/ 740"))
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

    def test_a_login_after_the_update_is_not_asked_to_log_in_again(self) -> None:
        """An update at a start (the handover to the packages) ends before the login screen comes."""

        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-r", str(tmp)], check=False))
        ready = "It is ready to use. There is nothing more to do."
        again = "Some changes show after you log in again."
        done = result()
        ended = datetime.fromisoformat(done["finished_at"]).timestamp()

        def body(login: str | None, of: dict = done) -> tuple[str, str]:
            (tmp / "c2").write_text("UID=1000\n" + (f"REALTIME={login}\n" if login is not None else ""))
            with mock.patch.object(notifier, "SESSIONS", tmp), mock.patch.dict(os.environ, {"XDG_SESSION_ID": "c2"}):
                return notifier.notification_texts(of)[1], ui.auto_updated_texts(of)[2]

        self.assertEqual((ready, ready), body(str(int((ended + 5) * 1e6))))
        self.assertEqual((again, again), body(str(int((ended - 5) * 1e6))))   # it ended in this open session
        self.assertEqual(("Restart to finish.",) * 2, body(str(int((ended + 5) * 1e6)), result(restart=True)))
        for unknown in (None, "", "soon"):
            self.assertEqual((again, again), body(unknown), unknown)
        self.assertEqual((again, again), body(str(int((ended + 5) * 1e6)), result(finished_at="soon")))
        for number in ("", "../c2", "c9"):   # started by the user's systemd, a name that is no session, a session gone
            with mock.patch.object(notifier, "SESSIONS", tmp), mock.patch.dict(os.environ, {"XDG_SESSION_ID": number}):
                self.assertEqual(again, notifier.notification_texts(done)[1], number)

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

    def test_a_failure_during_the_wait_is_told_to_a_new_account_too(self) -> None:
        """The first login waits for the welcome with a result older than the account, which is not told; a later try
        that failed meanwhile is."""

        from caramos_ota import look_chooser

        with tempfile.TemporaryDirectory() as home:   # made now
            made = datetime.now().astimezone()
            old, failure = result(now=made, age_days=1), result(system.FAILED, now=made)
            with mock.patch.dict(os.environ, {"HOME": home}), mock.patch.object(look_chooser, "wait"), \
                    mock.patch.object(notifier.auto_update, "read_result", side_effect=[old, failure]), \
                    mock.patch.object(notifier, "read_state", return_value={"available_update": UPDATE}), \
                    mock.patch.object(notifier, "home_made", return_value=(made + timedelta(hours=1)).timestamp()), \
                    mock.patch.object(notifier, "load_seen", return_value={}), \
                    mock.patch.object(notifier, "mark", return_value=True), \
                    mock.patch.object(notifier, "show_notification") as show:
                notifier.notify_result()
        show.assert_called_once()

    def test_the_notification_waits_for_the_first_login_windows(self) -> None:
        """A fresh installation: the welcome and the chooser of CaramOS Looks first, also in a service that does not
        know its desktop; a result that tells nothing does not wait."""

        from caramos_ota import look_chooser

        done, order = just_now(), []
        for desktop, expected in (("XFCE", "XFCE"), ("", "X-Cinnamon")):
            with self.subTest(desktop=desktop), \
                    mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": desktop}), \
                    mock.patch.object(look_chooser, "wait", side_effect=lambda **k: order.append(("wait", k))), \
                    mock.patch.object(notifier.auto_update, "read_result", return_value=done), \
                    mock.patch.object(notifier, "read_state", return_value={}), \
                    mock.patch.object(notifier, "load_seen", return_value={}), \
                    mock.patch.object(notifier, "mark", side_effect=lambda *_a: order.append(("mark",)) or True), \
                    mock.patch.object(notifier, "show_notification", side_effect=lambda *_a: order.append(("show",))):
                order.clear()
                notifier.notify_result()
                self.assertEqual([("wait", {"desktop": expected}), ("mark",), ("show",)], order)
        with mock.patch.object(look_chooser, "wait", side_effect=OSError), \
                mock.patch.object(notifier.auto_update, "read_result", return_value=done), \
                mock.patch.object(notifier, "read_state", return_value={}), \
                mock.patch.object(notifier, "load_seen", return_value={}), \
                mock.patch.object(notifier, "mark", return_value=True), \
                mock.patch.object(notifier, "show_notification") as show:
            notifier.notify_result()
        show.assert_called_once()
        with mock.patch.object(look_chooser, "wait") as wait, \
                mock.patch.object(notifier.auto_update, "read_result", return_value=None):
            notifier.notify_result()
        wait.assert_not_called()

    def test_what_is_shown_after_the_wait_is_read_after_it(self) -> None:
        """The wait can last 15 minutes: a later try may have written another result by then, or another notifier
        may have told this one."""

        from caramos_ota import look_chooser

        done = just_now()
        later = dict(done, id=done["id"] + "-later", from_version="1.4.1", to_version="1.4.2")
        for after, seen, expected in ((later, {}, later), (done, {"notified": done["id"]}, None)):
            with self.subTest(after=after["to_version"], seen=seen), \
                    mock.patch.object(look_chooser, "wait"), \
                    mock.patch.object(notifier.auto_update, "read_result", side_effect=[done, after]), \
                    mock.patch.object(notifier, "read_state", return_value={}), \
                    mock.patch.object(notifier, "load_seen", side_effect=[{}, seen]), \
                    mock.patch.object(notifier, "mark", return_value=True) as mark, \
                    mock.patch.object(notifier, "show_notification") as show:
                notifier.notify_result()
                if expected is None:
                    show.assert_not_called()
                else:
                    mark.assert_called_once_with(expected, "notified")
                    self.assertEqual(notifier.notification_texts(expected)[0], show.call_args.args[0])

    def test_an_account_made_after_the_update_is_not_told_about_it(self) -> None:
        """Its first login would say "CaramOS updated to 1.4.1" to a person who never saw another version. A failure is
        still told: the computer needs somebody for it."""

        with tempfile.TemporaryDirectory() as home:   # made now
            made = datetime.now().astimezone()

            def told(of: dict, state: dict | None = None, seen: dict | None = None) -> bool:
                with mock.patch.dict(os.environ, {"HOME": home}), \
                        mock.patch.object(notifier.auto_update, "read_result", return_value=of), \
                        mock.patch.object(notifier, "read_state", return_value=state or {}), \
                        mock.patch.object(notifier, "load_seen", return_value=seen or {}), \
                        mock.patch.object(notifier, "mark", return_value=True) as mark, \
                        mock.patch.object(notifier, "show_notification") as show:
                    self.assertEqual(0, notifier.notify_result())
                mark.assert_called_once_with(of, "notified")   # so the next logins do not ask again
                return show.called

            if notifier.home_made() is None:
                self.skipTest("this file system does not keep when a folder was made")
            self.assertFalse(told(result(now=made, age_days=1)))
            self.assertTrue(told(result(now=made + timedelta(minutes=1))))
            self.assertTrue(told(result(system.FAILED, now=made, age_days=1), {"available_update": UPDATE}))
            with mock.patch.object(notifier, "home_made", return_value=None):   # nobody knows: as before
                self.assertTrue(told(result(now=made, age_days=1)))
        with mock.patch.dict(os.environ, {"HOME": "/nonexistent"}):
            self.assertIsNone(notifier.home_made())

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
            # "No updates" asks the site for the offer of CaramOS 2: never the real one from a test.
            mock.patch.object(app.UpdateWindowController, "_ask_for_offer"),
        ]
        for patcher in self.patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def controller(self, update_info=None, auto_result=None):
        return app.UpdateWindowController(mock.Mock(), mock.Mock(), update_info, {"current_version": "1.4.0"},
                                          auto_result=auto_result)

    def test_the_update_page_has_the_switch_and_why_it_waited(self) -> None:
        with mock.patch.object(app.auto_update_ui, "waiting", return_value=(system.METERED, "")):
            controller = self.controller(UPDATE)
        switch = app.build_update_page.call_args.kwargs["auto_update"]
        self.assertEqual((True, True, system.METERED), (switch.enabled, switch.system_enabled, switch.note))
        self.assertEqual(controller.toggle_auto_update, switch.on_toggle)
        self.assertEqual(controller.toggle_system_update, switch.on_system_toggle)
        self.assertIsNone(switch.on_help)

    def test_the_update_page_asks_for_help_only_where_its_words_say_so(self) -> None:
        for detail, offered in (("/boot read-only", True), ("/boot 12", True), ("/ 740", False)):
            with self.subTest(detail=detail), \
                    mock.patch.object(app.auto_update_ui, "waiting", return_value=(system.DISK, detail)), \
                    mock.patch.object(app.problem, "help_available", return_value=True), \
                    mock.patch.object(app.problem, "ask_for_help") as ask:
                self.controller(UPDATE)
                switch = app.build_update_page.call_args.kwargs["auto_update"]
                self.assertEqual(detail, switch.note_detail)
                self.assertEqual(offered, switch.on_help is not None)
                if offered:
                    switch.on_help()
                    text, info = ask.call_args.args
                    self.assertIs(UPDATE, info)
                    self.assertEqual("The update waits: disk\n" + ui.waiting_text(system.DISK, detail), text)
                    self.assertNotIn(detail, text)   # the detail never leaves the computer
        with mock.patch.object(app.auto_update_ui, "waiting", return_value=(system.HALF_INSTALLED, "2026-11-30 bluez")), \
                mock.patch.object(app.problem, "help_available", return_value=True):
            self.controller(UPDATE)
        self.assertIsNotNone(app.build_update_page.call_args.kwargs["auto_update"].on_help)
        with mock.patch.object(app.auto_update_ui, "waiting", return_value=(system.DISK, "/boot 12")), \
                mock.patch.object(app.problem, "help_available", return_value=False):
            self.controller(UPDATE)
        self.assertIsNone(app.build_update_page.call_args.kwargs["auto_update"].on_help)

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
        for reason in (system.GAVE_UP, system.FAILED_BEFORE):
            with self.subTest(reason=reason):
                self.assertEqual(notifier.LOGIN_WINDOW, self.choose(self.state(reason)))
        self.assertEqual(notifier.LOGIN_WINDOW, self.choose(self.state(outcome=system.FAILED)))

    def test_another_half_installed_program(self) -> None:
        """The next system update repairs it as a rule. When it does not, the person is told after three days."""

        self.assertIn(system.HALF_INSTALLED, notifier.TRIES_AGAIN_BY_ITSELF)
        since = datetime.now().date().isoformat()
        with mock.patch.object(ui.system_update, "is_enabled", return_value=True):
            self.assertIn("only partly installed", ui.waiting_text(system.HALF_INSTALLED, f"{since} bluez"))
            # Of a program only when dpkg --audit names one: apt can fail to read its own files as well.
            for detail in (since, "", "E: Unmet dependencies"):
                self.assertEqual("The software installer of this computer reports an error, so this update cannot "
                                 "install yet. The next check tries again.",
                                 ui.waiting_text(system.HALF_INSTALLED, detail))

    def test_every_reason_is_sorted(self) -> None:
        needs_user = set(system.REASONS) - notifier.TRIES_AGAIN_BY_ITSELF - notifier.WAITS_ITS_TURN
        self.assertEqual({system.LIVE, system.OVERLAY, system.DISK, system.FAILED_BEFORE, system.GAVE_UP,
                          system.PPA_DISABLED, system.HELD, system.BOOT_FAT}, needs_user)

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


class WaitingForYouTests(unittest.TestCase):
    """An update that waits for the person (plan 4b, Task 8): what they read, and how often they are told."""

    WHISKER = "xfce4-whiskermenu-plugin"

    def setUp(self) -> None:
        # Whatever the sources of the computer that runs the tests say (waiting() asks them about ppa-disabled).
        source = mock.patch("caramos_ota.handover.source_state", return_value="off")
        source.start()
        self.addCleanup(source.stop)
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

    def state(self, reason: str, detail: str | None = None, update: dict = UPDATE, at: object = NOW.isoformat(),
              last_check: object = NOW.isoformat()) -> dict:
        last = {"at": at, "outcome": system.SKIPPED, "reason": reason, "update": system.update_key(update)}
        if detail is not None:
            last["detail"] = detail
        return {"last_check": last_check, system.STATUS_KEY: last}

    def choose(self, state: dict, now: datetime = NOW, update: dict = UPDATE) -> str:
        return notifier.login_choice(update, state, now=now, path=self.seen)

    def test_a_hold_names_the_package_and_the_command(self) -> None:
        self.assertEqual("xfce4-whiskermenu-plugin is locked to its current version on this computer, which keeps "
                         "the update from installing. To unlock it, run this in a terminal:",
                         ui.waiting_text(system.HELD, self.WHISKER))
        self.assertEqual("sudo apt-mark unhold xfce4-whiskermenu-plugin", ui.unhold_command(self.WHISKER))
        two = "dconf-cli xfce4-whiskermenu-plugin"
        self.assertEqual("dconf-cli, xfce4-whiskermenu-plugin are locked to their current versions on this computer, "
                         "which keeps the update from installing. To unlock them, run this in a terminal:",
                         ui.waiting_text(system.HELD, two))
        self.assertEqual("sudo apt-mark unhold dconf-cli xfce4-whiskermenu-plugin", ui.unhold_command(two))
        # The command is for a hold only, and the person reads it on the page, with a button that copies it.
        actions = builder_source("_waiting_actions")
        self.assertIn("selectable=True", actions)
        self.assertIn('_("Copy the command")', actions)
        self.assertIn("get_clipboard()", actions)
        self.assertFalse(ui.needs_help(system.HELD, self.WHISKER))

    def test_what_to_do_stands_under_the_version(self) -> None:
        # Where the notification's See what to do brings the person: under the version, before the changes. So does
        # why a computer whose turn has not come did not update; the other waits stay dim under the switches.
        self.assertIn("children.insert(1, _waiting_block(Gtk, Adw, auto_update))", builder_source("build_update_page"))
        for reason, expected in ((system.HELD, True), (system.DISK, True), (system.PPA_DISABLED, True),
                                 (system.METERED, False), (system.ROLLOUT, False), ("", False)):
            with self.subTest(reason=reason):
                model = ui.AutoUpdateSwitch(True, lambda wanted, finish: None, note=reason, note_detail=self.WHISKER)
                self.assertEqual(expected, ui._waits_for_you(model))
        self.assertFalse(ui._waits_for_you(ui.AutoUpdateSwitch(False, lambda wanted, finish: None, note=system.HELD)))
        self.assertFalse(ui._waits_for_you(None))
        for reason, expected in ((system.HELD, True), (system.ROLLOUT, True), (system.ROLLOUT_UNREACHABLE, True),
                                 (system.NOT_PUBLISHED, True), (system.METERED, False), ("", False)):
            with self.subTest(at_the_top=reason):
                model = ui.AutoUpdateSwitch(True, lambda wanted, finish: None, note=reason, note_detail=self.WHISKER)
                self.assertEqual(expected, ui._said_at_the_top(model))
        self.assertFalse(ui._said_at_the_top(ui.AutoUpdateSwitch(False, lambda wanted, finish: None, note=system.ROLLOUT)))
        self.assertFalse(ui._said_at_the_top(None))
        self.assertIn("notes = [note] if note and not _said_at_the_top(model) else []", builder_source("_auto_update_list"))

    def test_disk_says_how_much(self) -> None:
        self.assertEqual("This update needs about 850 MB more free space. Try emptying the Trash and your Downloads "
                         "folder; the update then installs by itself after the next check.",
                         ui.waiting_text(system.DISK, "/ 740"))
        self.assertIn("about 1300 MB", ui.waiting_text(system.DISK, "/home 1200"))
        general = "It did not update by itself this time: the disk is almost full."
        for detail in ("", "/", "/ 0", "/ -3", "/ many", "740", "/ 7.5"):
            with self.subTest(detail=detail):
                self.assertEqual(general, ui.waiting_text(system.DISK, detail))
                self.assertFalse(ui.needs_help(system.DISK, detail))

    def test_a_read_only_boot_is_not_called_full(self) -> None:
        read_only = ui.waiting_text(system.DISK, "/boot read-only")
        self.assertEqual("The boot partition (/boot) is read-only, so this update cannot be installed. Click Ask for "
                         "help and we will sort it out with you.", read_only)
        self.assertNotIn("full", read_only)
        self.assertNotIn("MB", read_only)
        self.assertEqual("The boot partition (/boot) is too full for this update. Click Ask for help and we will sort "
                         "it out with you.", ui.waiting_text(system.DISK, "/boot 12"))
        for detail in ("/boot read-only", "/boot 12"):
            self.assertTrue(ui.needs_help(system.DISK, detail))
        self.assertFalse(ui.needs_help(system.HELD, "/boot read-only"))
        self.assertFalse(ui.needs_help(system.DISK, "/ 740"))

    def test_a_boot_on_fat_has_its_own_words(self) -> None:
        """Not those of a failed update, nor of a full disk: the person cannot do anything alone."""

        self.assertEqual("The boot partition (/boot) of this computer is formatted as FAT, so this update cannot be "
                         "installed. Click Ask for help and we will sort it out with you.",
                         ui.waiting_text(system.BOOT_FAT, "/boot has no hard links"))
        self.assertTrue(ui.needs_help(system.BOOT_FAT, ""))
        self.assertEqual("The boot partition (/boot) of this computer is formatted as FAT, so this update cannot be "
                         "installed.", notifier.waiting_notice_texts(UPDATE, system.BOOT_FAT)[1])
        self.assertEqual([notifier.LOGIN_NOTICE, notifier.LOGIN_SILENT, notifier.LOGIN_NOTICE],
                         self.logins((0, system.BOOT_FAT, ""), (2, system.BOOT_FAT, ""), (7, system.BOOT_FAT, "")))

    def test_a_program_that_stays_half_installed(self) -> None:
        """Help after three days, or at once when the background system update, which would finish it, is off; the wait
        is then one for the person, at the login and in the window."""

        def days_ago(days: int, names: str = " bluez cups") -> str:
            return (datetime.now().date() - timedelta(days=days)).isoformat() + names

        reason, program, installer = system.HALF_INSTALLED, "Another program on this computer is only partly " \
            "installed, so this update cannot install", "The software installer of this computer reports an error, so " \
            "this update cannot install"
        help_us = ". Click Ask for help and we will sort it out with you."
        for on, detail, first, helped in (
                (True, days_ago(0), program, False), (True, days_ago(2), program, False),
                (True, days_ago(3), program, True), (True, days_ago(40), program, True),
                (True, days_ago(-9), program, True),        # the clock was wrong on that day
                (True, days_ago(2, ""), installer, False), (True, days_ago(3, ""), installer, True),
                (True, "", installer, False), (True, "bluez cups", installer, False),
                (False, days_ago(0), program, True), (False, "", installer, True)):
            with self.subTest(on=on, detail=detail), \
                    mock.patch.object(ui.system_update, "is_enabled", return_value=on):
                self.assertEqual(helped, ui.needs_help(reason, detail))
                text = ui.waiting_text(reason, detail)
                self.assertTrue(text.startswith(first + (help_us if helped else " yet. ")), text)
                self.assertNotIn("bluez", text)
                model = ui.AutoUpdateSwitch(True, lambda wanted, finish: None, note=reason, note_detail=detail)
                self.assertEqual(helped, ui._waits_for_you(model))
                title, body, button = notifier.waiting_notice_texts(UPDATE, reason, detail)
                if helped:
                    self.assertEqual(("CaramOS 1.4.1 cannot install yet", f"{first}.", "See what to do"),
                                     (title, body, button))
                    self.assertEqual([notifier.LOGIN_NOTICE, notifier.LOGIN_SILENT, notifier.LOGIN_NOTICE],
                                     self.logins((0, reason, detail), (6, reason, detail), (7, reason, detail)))
                else:
                    self.assertEqual(("CaramOS 1.4.1 is waiting to install", "Update now"), (title, button))
                    self.assertEqual([notifier.LOGIN_SILENT] * 2, self.logins((0, reason, detail), (2, reason, detail)))

    def test_packages_from_detail_are_names(self) -> None:
        general = "Some software is held at its old version (apt-mark hold), so this update cannot install."
        for detail in ("", " ", "xfce4-whiskermenu-plugin; reboot", "$(reboot)", "Xfce4-whiskermenu-plugin",
                       "-y xfce4-whiskermenu-plugin", "xfce4-whiskermenu-plugin=4.18.4-1", "a", "x" * 201,
                       "xfce4-whiskermenu-plugin `id`", "xfce4-whiskermenu-plugin\nreboot now!", "/boot read-only"):
            with self.subTest(detail=detail):
                self.assertEqual(general, ui.waiting_text(system.HELD, detail))
                self.assertEqual("", ui.unhold_command(detail))
                self.assertEqual([], ui.held_packages(detail))
        self.assertEqual(["libc6", "g++-13", "python3.12"], ui.held_packages("libc6 g++-13 python3.12"))

    def test_every_other_reason_keeps_its_sentence_whatever_the_detail(self) -> None:
        for reason in set(system.REASONS) - {system.DISK, system.HELD}:
            with self.subTest(reason=reason):
                self.assertEqual(ui.waiting_text(reason), ui.waiting_text(reason, "/boot read-only"))
                self.assertEqual(ui.waiting_text(reason), ui.waiting_text(reason, self.WHISKER))
        self.assertEqual("The CaramOS update source is turned off on this computer, so new versions cannot arrive.",
                         ui.waiting_text(system.PPA_DISABLED))

    def test_the_detail_comes_with_the_reason(self) -> None:
        self.assertEqual((system.HELD, self.WHISKER), notifier.waiting(UPDATE, self.state(system.HELD, self.WHISKER)))
        # Before Task 3 the state has no detail: the general sentence.
        self.assertEqual((system.DISK, ""), notifier.waiting(UPDATE, self.state(system.DISK)))
        self.assertEqual((system.DISK, ""), notifier.waiting(UPDATE, self.state(system.DISK, ["/ 740"])))
        self.assertEqual(("", ""), notifier.waiting(UPDATE, self.state("cosmic rays", "/ 740")))

    def test_a_full_drive_is_told_though_nothing_could_be_written_down(self) -> None:
        """TC-HO-07b on 24/12/2026: with 0 bytes left the try stayed "running" in state.json, and the Update Center
        offered the update without a word about the drive."""

        cut = {system.STATUS_KEY: {"outcome": system.RUNNING, "reason": "", "detail": "", "update": system.update_key(UPDATE)}}
        with mock.patch.object(notifier.auto_update, "_nearly_full", return_value="/ 612") as full, \
                mock.patch.object(notifier, "service_running", return_value=False) as service:
            for state in (cut, {}):
                self.assertEqual((system.DISK, "/ 612"), notifier.waiting(UPDATE, state))
            # What a try did write down stays, and one that runs now is not waiting.
            self.assertEqual((system.HELD, self.WHISKER), notifier.waiting(UPDATE, self.state(system.HELD, self.WHISKER)))
            service.return_value = True
            self.assertEqual(("", ""), notifier.waiting(UPDATE, cut))
            service.return_value = False
            full.return_value = ""
            self.assertEqual(("", ""), notifier.waiting(UPDATE, cut))
            full.return_value = "/ 612"
            with mock.patch.object(notifier, "enabled", return_value=False):
                self.assertEqual(("", ""), notifier.waiting(UPDATE, cut))
            self.assertEqual(("", ""), notifier.waiting(None, cut))
        self.assertEqual(system.HELD, notifier.waiting_reason(UPDATE, self.state(system.HELD, self.WHISKER)))

    def test_a_notice_a_week(self) -> None:
        for reason, detail in ((system.DISK, "/ 740"), (system.DISK, "/boot read-only"), (system.PPA_DISABLED, ""),
                               (system.HELD, self.WHISKER)):
            with self.subTest(reason=reason, detail=detail):
                self.seen.unlink(missing_ok=True)
                state = self.state(reason, detail)
                # The first login after the wait began, then at most once in 7 days; never the window.
                self.assertEqual(notifier.LOGIN_NOTICE, self.choose(state))
                self.assertEqual(notifier.LOGIN_SILENT, self.choose(state, NOW + timedelta(hours=1)))
                self.assertEqual(notifier.LOGIN_SILENT, self.choose(state, NOW + timedelta(days=6, hours=23)))
                self.assertEqual(notifier.LOGIN_NOTICE, self.choose(state, NOW + timedelta(days=7)))
                self.assertEqual(notifier.LOGIN_SILENT, self.choose(state, NOW + timedelta(days=8)))
                self.assertEqual(notifier.LOGIN_NOTICE, self.choose(state, NOW + timedelta(days=14, hours=1)))
        # The three-day count of an update that waits by itself is not touched: it goes on from the first day, and its
        # notice comes as soon as the week of the hold's is over.
        self.assertEqual([notifier.LOGIN_SILENT, notifier.LOGIN_NOTICE, notifier.LOGIN_SILENT, notifier.LOGIN_NOTICE],
                         self.logins((0, system.METERED, ""), (1, system.HELD, self.WHISKER), (4, system.METERED, ""),
                                     (8, system.METERED, "")))

    def logins(self, *steps: tuple) -> list[str]:
        """What the logins of a new account show: (day, reason, detail[, update]) each."""

        self.seen.unlink(missing_ok=True)
        return [self.choose(self.state(reason, detail, *update) if reason else {}, NOW + timedelta(days=day), *update)
                for day, reason, detail, *update in steps]

    def notices(self) -> set[str]:
        return {key.removeprefix(notifier.WAITING_FOR_YOU) for key in json.loads(self.seen.read_text())
                if key.startswith(notifier.WAITING_FOR_YOU)}

    def test_a_laptop_on_battery_some_days_is_told_of_a_hold_once_a_week(self) -> None:
        # The daily check finds the hold on some days, and a reason that ends by itself on others (or no answer yet).
        notice, silent = notifier.LOGIN_NOTICE, notifier.LOGIN_SILENT
        for between in sorted(notifier.TRIES_AGAIN_BY_ITSELF | notifier.WAITS_ITS_TURN) + [""]:
            for reason, detail in ((system.HELD, self.WHISKER), (system.DISK, "/ 740"), (system.PPA_DISABLED, "")):
                with self.subTest(between=between, reason=reason):
                    week = [(0, reason, detail), (1, reason, detail), (2, between, ""), (3, reason, detail),
                            (4, between, ""), (5, reason, detail)]
                    self.assertEqual([notice] + [silent] * 5, self.logins(*week))
                    # Over eight days: the second one a week after the first.
                    self.assertEqual([notice] + [silent] * 6 + [notice, silent],
                                     self.logins(*week, (6, reason, detail), (7, reason, detail), (8, reason, detail)))
        # A login that opens the window (three starts gave up) does not forget either.
        self.assertEqual([notice, notifier.LOGIN_WINDOW, silent], self.logins(
            (0, system.HELD, self.WHISKER), (1, system.GAVE_UP, ""), (2, system.HELD, self.WHISKER)))

    def test_a_hold_and_the_battery_in_turn_give_one_notice_a_week_of_each_kind(self) -> None:
        # "Installs by itself when the computer can" is untrue while a hold is behind the battery: it is not said in the
        # week after a notice of what waits for the person.
        for reason, detail in ((system.HELD, self.WHISKER), (system.DISK, "/boot 12"), (system.PPA_DISABLED, "")):
            for between in (system.BATTERY, ""):
                with self.subTest(reason=reason, between=between):
                    shown = self.logins(*((day, between, "") if day % 2 else (day, reason, detail) for day in range(22)))
                    self.assertNotIn(notifier.LOGIN_WINDOW, shown)
                    days = [day for day, choice in enumerate(shown) if choice == notifier.LOGIN_NOTICE]
                    self.assertEqual([0, 8, 16], [day for day in days if not day % 2])
                    self.assertEqual([7, 15], [day for day in days if day % 2])
        # The hold is lifted and the battery stays: its own notice is back after that week, once a day as before.
        self.assertEqual([notifier.LOGIN_NOTICE] + [notifier.LOGIN_SILENT] * 6 + [notifier.LOGIN_NOTICE] * 2,
                         self.logins((0, system.HELD, self.WHISKER), *((day, system.BATTERY, "") for day in range(1, 9))))
        # A date that cannot be, or cannot be read, silences this notice as little as the other.
        for written in ((NOW + timedelta(days=400)).isoformat(), "yesterday", ""):
            with self.subTest(written=written):
                self.seen.write_text(json.dumps({
                    f"{notifier.WAITING_FOR_YOU}held {self.WHISKER}": written,
                    notifier.WAITING_SINCE + system.update_key(UPDATE): (NOW - timedelta(days=4)).isoformat()}))
                self.assertEqual(notifier.LOGIN_NOTICE, self.choose(self.state(system.BATTERY)))

    def test_a_newer_update_with_the_same_wait_is_no_new_wait(self) -> None:
        newer = dict(UPDATE, release="1.4.2", migration_ids=["20261201100000_hotfix"])
        for reason, detail in ((system.HELD, self.WHISKER), (system.DISK, "/ 740"), (system.PPA_DISABLED, "")):
            with self.subTest(reason=reason):
                self.assertEqual([notifier.LOGIN_NOTICE, notifier.LOGIN_SILENT, notifier.LOGIN_SILENT,
                                  notifier.LOGIN_NOTICE],
                                 self.logins((0, reason, detail), (2, reason, detail, newer),
                                             (6.9, reason, detail, newer), (7, reason, detail, newer)))

    def test_something_else_to_do_is_told_at_once(self) -> None:
        notice, silent = notifier.LOGIN_NOTICE, notifier.LOGIN_SILENT
        two = "dconf-cli " + self.WHISKER
        for name, first, second, expected in (
                ("another reason", (system.HELD, self.WHISKER), (system.DISK, "/ 740"), notice),
                ("another package", (system.HELD, self.WHISKER), (system.HELD, "dconf-cli"), notice),
                ("one package more", (system.HELD, self.WHISKER), (system.HELD, two), notice),
                ("/boot instead of the disk", (system.DISK, "/ 740"), (system.DISK, "/boot 12"), notice),
                ("/boot read-only, not full", (system.DISK, "/boot 12"), (system.DISK, "/boot read-only"), notice),
                # Nothing else to do: the figure moves at every check, and one of two is unlocked already.
                ("other MB", (system.DISK, "/ 740"), (system.DISK, "/ 512"), silent),
                ("one package less", (system.HELD, two), (system.HELD, self.WHISKER), silent)):
            with self.subTest(name):
                self.assertEqual([notice, expected, silent],
                                 self.logins((0, *first), (1, *second), (2, *second)))
        # Each wait has a week of its own: two that take turns are told once each.
        held, full = (system.HELD, self.WHISKER), (system.DISK, "/boot 12")
        self.assertEqual([notice, notice, silent, silent, notice, notice],
                         self.logins((0, *held), (1, *full), (2, *held), (3, *full), (7, *held), (8, *full)))

    def test_the_memory_of_the_notices_stays_small(self) -> None:
        self.logins((0, system.HELD, self.WHISKER), (3, system.DISK, "/boot read-only"), (4, system.BATTERY, ""))
        self.assertEqual({f"held {self.WHISKER}", "disk /boot read-only"}, self.notices())
        # What is a week old counts no more and goes; what is no name or no drive is not written down.
        self.choose(self.state(system.HELD, "$(reboot)"), NOW + timedelta(days=8))
        self.assertEqual({"held", "disk /boot read-only"}, self.notices())
        self.assertIn(notifier.WAITING_SINCE + system.update_key(UPDATE), json.loads(self.seen.read_text()))
        # A date that cannot be, or cannot be read, silences nothing.
        for written in ((NOW + timedelta(days=400)).isoformat(), "yesterday", ""):
            with self.subTest(written=written):
                self.seen.write_text(json.dumps({f"{notifier.WAITING_FOR_YOU}held {self.WHISKER}": written}))
                self.assertEqual(notifier.LOGIN_NOTICE, self.choose(self.state(system.HELD, self.WHISKER)))
                self.assertEqual(notifier.LOGIN_SILENT, self.choose(self.state(system.HELD, self.WHISKER)))

    def test_switched_off_and_waiting_its_turn_is_silent(self) -> None:
        with mock.patch.object(notifier, "enabled", return_value=False):
            for reason in sorted(notifier.WAITS_ITS_TURN):
                with self.subTest(reason=reason):
                    self.assertEqual(reason, notifier.waiting_reason(UPDATE, self.state(reason), now=NOW))
                    self.assertEqual(notifier.LOGIN_SILENT, self.choose(self.state(reason)))
            # Every other update still opens the window there, as before.
            for reason in (system.DISK, system.HELD, system.PPA_DISABLED, system.METERED, system.FAILED_BEFORE):
                with self.subTest(reason=reason):
                    self.assertEqual("", notifier.waiting_reason(UPDATE, self.state(reason, "/ 740"), now=NOW))
                    self.assertEqual(notifier.LOGIN_WINDOW, self.choose(self.state(reason, "/ 740")))
            self.assertEqual(notifier.LOGIN_WINDOW, self.choose({}))
            self.assertEqual(notifier.LOGIN_WINDOW, self.choose(self.state(system.ROLLOUT, update=dict(UPDATE, release="1.4.2"))))
            failed = {system.STATUS_KEY: {"at": NOW.isoformat(), "outcome": system.FAILED, "reason": system.ROLLOUT,
                                          "update": system.update_key(UPDATE)}}
            self.assertEqual(notifier.LOGIN_WINDOW, self.choose(failed))
        self.assertFalse(self.seen.exists())

    def test_switched_off_the_wait_for_its_turn_holds_until_a_later_check(self) -> None:
        # The check writes last_check, then the wait, anew every day while it lasts, and nothing when the turn has come:
        # a check that is later than the record found the turn, and the update is offered as any other with the switch
        # off. How long the computer was off does not count.
        friday, monday = NOW - timedelta(days=3, hours=3, minutes=40), NOW - timedelta(hours=4)
        self.assertEqual(["Fri 08:20", "Mon 08:00"], [day.strftime("%a %H:%M") for day in (friday, monday)])
        silent, window = notifier.LOGIN_SILENT, notifier.LOGIN_WINDOW
        seconds, minutes, hours = timedelta(seconds=5), timedelta(minutes=20), timedelta(hours=7)
        with mock.patch.object(notifier, "enabled", return_value=False):
            for name, last_check, at, login, expected in (
                    ("the same day", friday, friday + seconds, friday + timedelta(hours=2), silent),
                    ("off at the weekend", friday, friday + seconds, monday, silent),
                    ("ten days off", friday, friday + seconds, friday + timedelta(days=10), silent),
                    ("Monday's check found the turn", monday + minutes, friday + seconds, monday + 2 * minutes, window),
                    ("and the login after it", monday + minutes, friday + seconds, monday + timedelta(days=1), window),
                    ("still waiting on Monday", monday + minutes, monday + minutes + seconds, monday + 2 * minutes, silent),
                    ("the turn came the next day", friday + timedelta(days=1), friday, friday + timedelta(days=2), window),
                    ("a second check soon after", friday + timedelta(hours=3), friday, monday, silent),
                    ("a check long after", friday + timedelta(hours=3, minutes=1), friday, monday, window),
                    # Windows on the same computer leaves the clock in local time, seven hours ahead until the network
                    # sets it: at the login, or while the check wrote.
                    ("a clock seven hours ahead", friday, friday + seconds, friday + minutes + hours, silent),
                    ("and set right since", friday + hours, friday + hours + seconds, friday + minutes, silent)):
                with self.subTest(name):
                    state = self.state(system.ROLLOUT, at=at.isoformat(), last_check=last_check.isoformat())
                    self.assertEqual(expected, self.choose(state, login))
                    self.assertEqual(system.ROLLOUT if expected == silent else "",
                                     notifier.waiting_reason(UPDATE, state, now=login))
            # Another time zone is the same moment.
            utc = friday.astimezone(timezone.utc).isoformat()
            self.assertEqual(silent, self.choose(self.state(system.ROLLOUT, at=friday.isoformat(), last_check=utc), monday))
            self.assertEqual(silent, self.choose(self.state(system.ROLLOUT, at=utc, last_check=friday.isoformat()), monday))
            # A record or a last check that is missing, unreadable or in the future says nothing about today.
            for wrong in ("last Monday", "", None, 1766480000, (NOW + timedelta(days=400)).isoformat(),
                          (NOW + timedelta(days=1, minutes=1)).isoformat()):
                for which in (("at",), ("last_check",), ("at", "last_check")):
                    with self.subTest(wrong=wrong, which=which):
                        self.assertEqual(window, self.choose(self.state(system.ROLLOUT, **dict.fromkeys(which, wrong))))
            without = self.state(system.ROLLOUT)
            del without["last_check"]
            self.assertEqual(window, self.choose(without))
            without = self.state(system.ROLLOUT)
            del without[system.STATUS_KEY]["at"]
            self.assertEqual(window, self.choose(without))
        # With automatic updates on the turn's record keeps its silence, whatever its age: the check goes on by itself.
        self.assertEqual(silent, self.choose(self.state(system.ROLLOUT, at=(NOW - timedelta(days=60)).isoformat())))

    def test_the_notice_says_what_waits(self) -> None:
        title, body, button = notifier.waiting_notice_texts(UPDATE, system.HELD, self.WHISKER)
        self.assertEqual(("CaramOS 1.4.1 cannot install yet", "See what to do"), (title, button))
        self.assertEqual("xfce4-whiskermenu-plugin is locked to its current version on this computer, which keeps "
                         "the update from installing.", body)
        self.assertEqual("The disk is too full for this update.",
                         notifier.waiting_notice_texts(UPDATE, system.DISK, "/ 740")[1])
        self.assertEqual("The boot partition (/boot) is read-only, so this update cannot be installed.",
                         notifier.waiting_notice_texts(UPDATE, system.DISK, "/boot read-only")[1])
        self.assertEqual("The boot partition (/boot) is too full for this update.",
                         notifier.waiting_notice_texts(UPDATE, system.DISK, "/boot 12")[1])
        self.assertEqual(ui.waiting_text(system.PPA_DISABLED),
                         notifier.waiting_notice_texts(UPDATE, system.PPA_DISABLED)[1])
        self.assertEqual("Some software is held at its old version (apt-mark hold), so this update cannot install.",
                         notifier.waiting_notice_texts(UPDATE, system.HELD, "$(reboot)")[1])
        self.assertEqual("A CaramOS update cannot install yet", notifier.waiting_notice_texts({}, system.HELD)[0])
        # A wait that ends by itself keeps its notice.
        self.assertEqual(notifier.waiting_notice_texts(UPDATE), notifier.waiting_notice_texts(UPDATE, system.METERED))
        with mock.patch.object(notifier, "read_state", return_value=self.state(system.HELD, self.WHISKER)), \
                mock.patch.object(notifier, "show_notification") as show:
            self.assertEqual(0, notifier.notify_waiting(UPDATE))
        self.assertEqual(("CaramOS 1.4.1 cannot install yet", "See what to do"),
                         (show.call_args.args[0], show.call_args.args[2]))
        self.assertIs(notifier.open_update_window, show.call_args.args[3])

    def test_the_page_after_update_now_says_why(self) -> None:
        state = {"transactions": [{"status": "pending", "pending": [
            {"id": "x", "reason": system.HELD, "detail": self.WHISKER},
            {"id": "y", "reason": system.ROLLOUT, "detail": ""}]}]}
        self.assertEqual((system.HELD, self.WHISKER), system.pending_wait(state))
        self.assertEqual(("", ""), system.pending_wait({}))
        self.assertEqual(("", ""), system.pending_wait({"transactions": [{"pending": [{"reason": "cosmic"}]}]}))
        self.assertEqual((system.DISK, ""), system.pending_wait({"transactions": [{"pending": [
            {"reason": system.DISK, "detail": 740}]}]}))
        title, text = ui.result_texts(app.PENDING, UPDATE, can_ask_for_help=False, reason=system.HELD,
                                      detail=self.WHISKER)
        self.assertEqual(("Part of this update has to wait", ui.waiting_text(system.HELD, self.WHISKER)), (title, text))
        # Without a reason: the words of 4a.
        self.assertEqual(("Part of this update has to wait", "The rest cannot install right now.\nOpen Details to see why."),
                         ui.result_texts(app.PENDING, UPDATE, can_ask_for_help=False))
        # A disk without its figure: 4a's sentence speaks of an automatic try, and here the person clicked Update.
        self.assertEqual("The rest cannot install right now.\nOpen Details to see why.",
                         ui.result_texts(app.PENDING, UPDATE, can_ask_for_help=False, reason=system.DISK)[1])
        self.assertEqual(ui.waiting_text(system.DISK, "/ 740"),
                         ui.result_texts(app.PENDING, UPDATE, can_ask_for_help=False, reason=system.DISK,
                                         detail="/ 740")[1])
        page = builder_source("build_result_page")
        self.assertIn("_waiting_actions(Gtk, reason, wait_detail, on_enable_source=on_enable_source,", page)

    def test_the_room_asked_for_is_round_and_has_some_to_spare(self) -> None:
        for short, asked in ((1, 150), (49, 150), (50, 150), (51, 200), (404, 550), (1568, 1700)):
            self.assertEqual(asked, ui.megabytes_to_free(short))
            self.assertIn(f"about {asked} MB more", ui.waiting_text(system.DISK, f"/ {short}"))

    def test_the_vietnamese_words(self) -> None:
        """With the compiled catalog: the plan's sentences, word for word."""

        if subprocess.run(["which", "msgfmt"], capture_output=True).returncode != 0:
            self.skipTest("msgfmt is not installed")
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-r", str(tmp)], check=False))
        (tmp / "vi/LC_MESSAGES").mkdir(parents=True)
        subprocess.run(["msgfmt", "-c", "-o", str(tmp / "vi/LC_MESSAGES/caramos-ota.mo"),
                        str(ROOT / "po/caramos-ota/vi.po")], check=True)
        code = ("import json\n"
                "from caramos_ota_notifier import auto_update as n, ui\n"
                "w = 'xfce4-whiskermenu-plugin'\n"
                "print(json.dumps([ui.waiting_text('disk', '/ 740'), ui.waiting_text('disk', '/boot 12'),\n"
                "    ui.waiting_text('disk', '/boot read-only'), ui.waiting_text('ppa-disabled'),\n"
                "    ui.waiting_text('held', w), ui.unhold_command(w), ui.waiting_text('held', 'dconf-cli ' + w),\n"
                "    list(n.waiting_notice_texts({'release': '1.7.0'}, 'held', w)), ui._('Ask for help'),\n"
                "    ui._('Copy the command'), ui.waiting_text('boot-fat'),\n"
                "    n.waiting_notice_texts({'release': '1.7.0'}, 'boot-fat')[1]]))\n")
        env = dict(os.environ, PYTHONPATH=str(DIST), CARAMOS_OTA_LOCALEDIR=str(tmp), LANGUAGE="vi", LANG="vi_VN.UTF-8")
        run = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(0, run.returncode, run.stderr)
        texts = json.loads(run.stdout)
        self.assertEqual([
            "Ổ đĩa sắp đầy nên bản cập nhật chưa cài được. Bạn xóa bớt khoảng 850 MB là được, chẳng hạn trong thư mục "
            "Tải về và Thùng rác. Lần kiểm tra sau máy sẽ tự cài.",
            # The button is called "Nhờ giúp đỡ" in the Update Center (the plan wrote "Nhờ hỗ trợ"): the words name
            # the button the person sees.
            "Phân vùng khởi động (/boot) còn quá ít chỗ nên bản cập nhật chưa cài được. Bạn bấm Nhờ giúp đỡ để bọn "
            "mình hỗ trợ nhé.",
            "Phân vùng khởi động (/boot) đang bị khóa ghi nên bản cập nhật chưa cài được. Bạn bấm Nhờ giúp đỡ để bọn "
            "mình hỗ trợ nhé.",
            "Nguồn cập nhật của CaramOS đang tắt trên máy này, nên máy không nhận được bản mới.",
            "Phiên bản của xfce4-whiskermenu-plugin đang bị khóa trên máy này, nên bản cập nhật chưa cài được. Muốn "
            "mở khóa, bạn mở Trình dòng lệnh rồi chạy lệnh dưới đây.",
            "sudo apt-mark unhold xfce4-whiskermenu-plugin",
            "Phiên bản của dconf-cli, xfce4-whiskermenu-plugin đang bị khóa trên máy này, nên bản cập nhật chưa cài "
            "được. Muốn mở khóa, bạn mở Trình dòng lệnh rồi chạy lệnh dưới đây.",
            ["CaramOS 1.7.0 chưa cài được", "Phiên bản của xfce4-whiskermenu-plugin đang bị khóa trên máy này, nên "
             "bản cập nhật chưa cài được.", "Xem cách làm"],
            "Nhờ giúp đỡ",
            "Chép lệnh",
            "Phân vùng khởi động (/boot) của máy này có định dạng FAT nên bản cập nhật chưa cài được. Bạn bấm Nhờ giúp "
            "đỡ để bọn mình hỗ trợ nhé.",
            "Phân vùng khởi động (/boot) của máy này có định dạng FAT nên bản cập nhật chưa cài được.",
        ], texts)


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
        stack.append(mock.patch.object(app.one_window, "raise_open_window", return_value=False))
        stack.append(mock.patch.object(app.one_window, "answer_for"))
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
