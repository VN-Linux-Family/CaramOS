"""Restarting the machine from a window of ours, for the person in front of it."""

from __future__ import annotations

import subprocess


def restart_computer() -> None:
    """Through the session, as CaramOS's own windows do (caramos-ota): `systemctl reboot` goes past the session manager,
    and unsaved text was lost without a question. It stays the way on a machine whose caramos-ota does not have that yet."""

    try:
        from caramos_ota import session_restart

        if session_restart.restart_computer():
            return
    except ImportError:
        pass
    subprocess.Popen(["systemctl", "reboot"], start_new_session=True, stdin=subprocess.DEVNULL)
