"""How CaramOS's windows restart the computer: the Update Center and Driver Check.

The desktop's session manager ends the session first, as its menu's Restart does, so that programs can still say they
have unsaved work, but it does not ask again: the person just clicked Restart. Cinnamon's over D-Bus (RequestReboot:
its Reboot, and cinnamon-session-quit --reboot even with --no-prompt, show Cinnamon's Restart dialog), Xfce's with
xfce4-session-logout, logind's reboot elsewhere. None of them asks for a password while only one person is logged in.
"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable

SESSION_MANAGER = ("org.gnome.SessionManager", "/org/gnome/SessionManager", "org.gnome.SessionManager")
RESTART_COMMANDS = (
    ("xfce4-session-logout", "--reboot"),
    ("systemctl", "reboot"),
)


def restart_command(which=shutil.which) -> tuple[str, ...] | None:
    """The first of RESTART_COMMANDS that is installed; None for none."""

    for command in RESTART_COMMANDS:
        if which(command[0]):
            return command
    return None


def ask_session_manager() -> bool:
    """Ask Cinnamon's session manager to end the session and restart; False where there is none (Xfce)."""

    try:
        from gi.repository import Gio

        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync(*SESSION_MANAGER, "RequestReboot", None, None, Gio.DBusCallFlags.NO_AUTO_START, 10000, None)
    except Exception:   # noqa: BLE001 - no session manager of that name, or no session bus
        return False
    return True


def restart_computer(popen=subprocess.Popen, ask: Callable[[], bool] = ask_session_manager,
                     find: Callable[[], tuple[str, ...] | None] = restart_command) -> bool:
    """Start restarting the computer without waiting; False when that could not start."""

    if ask():
        return True
    command = find()
    if command is None:
        return False
    try:
        popen(list(command), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
              start_new_session=True)
    except OSError:
        return False
    return True
