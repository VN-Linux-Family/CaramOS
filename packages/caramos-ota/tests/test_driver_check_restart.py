"""Driver Check's Restart restarts the computer as the Update Center does, on Cinnamon and on Xfce
(caramos_ota/session_restart.py): Cinnamon's session manager, xfce4-session-logout --reboot, then systemctl reboot."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1] / "usr/share/caramos-ota/driver-check"))

from caramos_driver_check import actions  # noqa: E402
from caramos_driver_check.analysis import DRIVER_MANAGER, REBOOT  # noqa: E402

from caramos_ota import session_restart  # noqa: E402


class RestartTests(unittest.TestCase):
    def test_restart_goes_to_the_session_restart(self) -> None:
        restart = mock.Mock(return_value=True)
        popen = mock.Mock()
        self.assertTrue(actions.run(REBOOT, popen, restart=restart))
        restart.assert_called_once_with(popen)
        popen.assert_not_called()
        self.assertFalse(actions.run(REBOOT, popen, restart=mock.Mock(return_value=False)))

    def test_the_default_is_the_update_center_s(self) -> None:
        self.assertIs(session_restart.restart_computer, actions.run.__defaults__[1])
        self.assertTrue(actions.available(REBOOT))
        self.assertNotIn(REBOOT, actions.COMMANDS)

    def test_no_cinnamon_session_quit(self) -> None:
        source = Path(actions.__file__).read_text(encoding="utf-8")
        self.assertNotIn('("cinnamon-session-quit"', source)

    def test_on_xfce_xfce4_session_logout(self) -> None:
        """No Cinnamon session manager on the bus: xfce4-session-logout --reboot, in a session of its own."""

        popen = mock.Mock()
        installed = {"xfce4-session-logout", "systemctl"}
        find = lambda: session_restart.restart_command(lambda name: name in installed or None)   # noqa: E731
        self.assertTrue(session_restart.restart_computer(popen, ask=lambda: False, find=find))
        self.assertEqual(["xfce4-session-logout", "--reboot"], popen.call_args.args[0])
        self.assertTrue(popen.call_args.kwargs["start_new_session"])
        installed.discard("xfce4-session-logout")
        self.assertTrue(session_restart.restart_computer(popen, ask=lambda: False, find=find))
        self.assertEqual(["systemctl", "reboot"], popen.call_args.args[0])

    def test_on_cinnamon_only_the_session_manager(self) -> None:
        popen = mock.Mock()
        self.assertTrue(session_restart.restart_computer(popen, ask=lambda: True))
        popen.assert_not_called()

    def test_other_tools_as_before(self) -> None:
        popen = mock.Mock()
        with mock.patch.object(actions, "command_for", return_value=("driver-manager",)):
            self.assertTrue(actions.run(DRIVER_MANAGER, popen))
        self.assertEqual(["driver-manager"], popen.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
