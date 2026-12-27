"""caramos_ota.session_restart. On Cinnamon the button leads to the session manager's own question.

RequestReboot ends the session without a dialog: with unsaved text in a program nobody was asked, Start's Restart and Shut
down did nothing from then on, and a second press went past the session manager (systemctl reboot) and lost the text. The
session manager here is a stand-in that keeps the rules of cinnamon-session 6.6 and 6.8 (csm-manager.c): Reboot shows the
dialog, only in the running phase; Cancel of the dialog's interface brings a session that is stuck back to it."""

from __future__ import annotations

import re
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota import restart_question, session_restart
from caramos_ota_notifier import reboot_notice

SHARE = Path(__file__).parents[1] / "usr/share/caramos-ota"
DIALOG = "org.cinnamon.SessionManager.EndSessionDialog"


class RemoteError(Exception):
    def __init__(self, name: str = "") -> None:
        super().__init__(name)
        self.name = name


class SessionManager:
    """cinnamon-session, as a bus that knows this one name."""

    def __init__(self, *, unsaved: bool = False, stuck: bool = False, error: str | None = None) -> None:
        self.unsaved, self.running, self.error = unsaved, not stuck, error
        self.dialog = self.restarted = False
        self.calls: list[str] = []

    def call_sync(self, name, path, interface, method, *_rest):
        assert (name, path) == ("org.gnome.SessionManager", "/org/gnome/SessionManager")
        self.calls.append(method)
        if self.error is not None:
            raise RemoteError(self.error)
        if (interface, method) == (DIALOG, "Cancel"):
            self.running, self.dialog = True, False
            return None
        assert interface == "org.gnome.SessionManager"
        if not self.running:
            raise RemoteError("org.gnome.SessionManager.NotInRunning")
        if method == "Reboot":
            self.dialog = True
        elif method == "RequestReboot":   # no dialog: with unsaved work the session stays half ended
            self.running, self.restarted = False, not self.unsaved
        return None


def press(bus) -> tuple[bool, mock.Mock]:
    """(what restart_computer() answers, the popen it was given) with BUS as the session bus; None: there is no bus."""

    gio = types.SimpleNamespace(
        BusType=types.SimpleNamespace(SESSION=2), DBusCallFlags=types.SimpleNamespace(NO_AUTO_START=1),
        bus_get_sync=mock.Mock(return_value=bus, side_effect=None if bus else RemoteError()),
        DBusError=types.SimpleNamespace(get_remote_error=lambda error: getattr(error, "name", "") or None))
    popen = mock.Mock()
    repository = types.SimpleNamespace(Gio=gio)
    with mock.patch.dict(sys.modules, {"gi": types.SimpleNamespace(repository=repository), "gi.repository": repository}):
        return session_restart.restart_computer(popen, find=lambda: ("systemctl", "reboot")), popen


class CinnamonTests(unittest.TestCase):
    def test_the_session_manager_asks(self) -> None:
        manager = SessionManager(unsaved=True)
        answer, popen = press(manager)
        self.assertTrue(answer)
        self.assertTrue(manager.dialog, "its question is on the screen")
        self.assertTrue(manager.running, "until the person answers, nothing ends")
        popen.assert_not_called()

    def test_a_second_press_never_goes_past_the_session_manager(self) -> None:
        manager = SessionManager(unsaved=True)
        press(manager)
        answer, popen = press(manager)
        self.assertTrue(answer)
        popen.assert_not_called()

    def test_a_session_that_an_older_version_left_stuck_asks_again(self) -> None:
        manager = SessionManager(unsaved=True, stuck=True)
        answer, popen = press(manager)
        self.assertTrue(answer)
        self.assertEqual(["Reboot", "Cancel", "Reboot"], manager.calls)
        self.assertTrue(manager.running and manager.dialog)
        popen.assert_not_called()

    def test_an_answer_that_says_no_or_never_comes(self) -> None:
        """Logging out is locked for this account, or the call timed out: the session manager is there all the same."""

        for error in ("org.gnome.SessionManager.LockedDown", ""):
            with self.subTest(error=error):
                answer, popen = press(SessionManager(error=error))
                self.assertTrue(answer)
                popen.assert_not_called()

    def test_without_cinnamon_s_session_manager(self) -> None:
        for bus in (None, *(SessionManager(error=f"org.freedesktop.DBus.Error.{name}")
                            for name in ("ServiceUnknown", "NameHasNoOwner", "UnknownMethod"))):
            with self.subTest(bus=bus and bus.error):
                answer, popen = press(bus)
                self.assertTrue(answer)
                self.assertEqual(["systemctl", "reboot"], popen.call_args.args[0])

    def test_no_menu_logs_out_without_the_question(self) -> None:
        """cinnamon-session-quit --logout --no-prompt ends the session as RequestReboot does. With --reboot and
        --power-off, Cinnamon's question comes all the same."""

        files = [*(SHARE / "customize").glob("*.js"), *(SHARE / "applets").glob("*/*.js")]
        calls = [(path.name, call) for path in files
                 for call in re.findall(r"cinnamon-session-quit[^\n]*--logout[^\n]*", path.read_text(encoding="utf-8"))]
        self.assertIn("winstart.js", [name for name, _call in calls])
        self.assertEqual([], [(name, call) for name, call in calls if "--no-prompt" in call])


class XfceTests(unittest.TestCase):
    """xfce4-session-logout --reboot asks nothing. Since 4.20 the session manager says whether a program has unsaved work."""

    def press(self, inhibited: bool | None) -> list[str]:
        def call_sync(name, _path, _interface, method, *_rest):
            if name != "org.xfce.SessionManager":
                raise RemoteError("org.freedesktop.DBus.Error.ServiceUnknown")
            self.assertEqual("IsInhibited", method)
            if inhibited is None:   # Xfce 4.18
                raise RemoteError("org.freedesktop.DBus.Error.UnknownMethod")
            return mock.Mock(**{"unpack.return_value": (inhibited,)})

        gio = mock.Mock(**{"bus_get_sync.return_value.call_sync": call_sync,
                           "DBusError.get_remote_error": lambda error: error.name})
        repository = types.SimpleNamespace(Gio=gio, GLib=mock.Mock())
        popen = mock.Mock()
        with mock.patch.dict(sys.modules, {"gi": types.SimpleNamespace(repository=repository), "gi.repository": repository}):
            self.assertTrue(session_restart.restart_computer(popen, find=lambda: ("xfce4-session-logout", "--reboot")))
        return popen.call_args.args[0]

    def test_unsaved_work_is_asked_about_first(self) -> None:
        self.assertEqual(["-m", "caramos_ota.restart_question"], self.press(True)[1:])

    def test_nothing_unsaved_restarts_at_once(self) -> None:
        for inhibited in (False, None):
            with self.subTest(inhibited):
                self.assertEqual(["xfce4-session-logout", "--reboot"], self.press(inhibited))

    def test_only_yes_restarts(self) -> None:
        for answer in (True, False):
            with self.subTest(answer), mock.patch.object(restart_question, "ask", return_value=answer), \
                    mock.patch.object(restart_question.subprocess, "run") as run:
                run.return_value.returncode = 0
                self.assertEqual(0, restart_question.main())
                self.assertEqual([mock.call(("xfce4-session-logout", "--reboot"), check=False)] if answer else [], run.call_args_list)

    def test_the_notice_leaves_time_to_answer(self) -> None:
        """What the notice started ends with it: after thirty seconds the open question was gone."""

        with mock.patch.object(reboot_notice.subprocess, "run") as run:
            reboot_notice._run_to_the_end(["question"])
        self.assertGreaterEqual(run.call_args.kwargs["timeout"], 600)


if __name__ == "__main__":
    unittest.main()
