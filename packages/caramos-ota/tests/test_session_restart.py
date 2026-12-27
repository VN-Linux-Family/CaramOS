"""caramos_ota.session_restart on Cinnamon: the button leads to the session manager's own question.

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

from caramos_ota import session_restart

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


if __name__ == "__main__":
    unittest.main()
