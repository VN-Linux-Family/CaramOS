"""How CaramOS's windows restart the computer: the Update Center and Driver Check.

The desktop's session manager ends the session, so that programs can still say they have unsaved work. Cinnamon's is
called as its menu's Restart does (Reboot): its question comes, and it names the programs with unsaved work. RequestReboot,
which shows no question of its own, ends the session just the same, but nobody sees that a program holds it up: the button
seems dead, and so are the menu's Restart and Shut down from then on. Xfce's is called with xfce4-session-logout, which asks
nothing: when a program has unsaved work, restart_question.py asks first. logind's reboot elsewhere. None of them asks for a
password while only one person is logged in.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Callable

SESSION_MANAGER = ("org.gnome.SessionManager", "/org/gnome/SessionManager", "org.gnome.SessionManager")
END_SESSION_DIALOG = "org.cinnamon.SessionManager.EndSessionDialog"
# What the bus answers where no Cinnamon session manager is. Any other error comes from one that is there.
NOT_THERE = frozenset(f"org.freedesktop.DBus.Error.{name}" for name in (
    "ServiceUnknown", "NameHasNoOwner", "UnknownMethod", "UnknownObject", "UnknownInterface"))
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
    """Let Cinnamon's session manager ask, and restart; False where there is none (Xfce).

    True also when it refuses or does not answer in time: going past it (`systemctl reboot`) loses unsaved work.
    """

    try:
        from gi.repository import Gio

        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    except Exception:   # noqa: BLE001 - no session bus
        return False

    def call(method: str, interface: str = SESSION_MANAGER[2]) -> str | None:
        """The name of the error, "" for one of this side (no answer in time); None when it went well."""

        try:
            bus.call_sync(*SESSION_MANAGER[:2], interface, method, None, None, Gio.DBusCallFlags.NO_AUTO_START, 30000, None)
        except Exception as error:   # noqa: BLE001
            return Gio.DBusError.get_remote_error(error) or ""
        return None

    error = call("Reboot")
    if error in NOT_THERE:
        return False
    if error:   # an end of the session has begun already, without a question where RequestReboot began it: take that back
        call("Cancel", END_SESSION_DIALOG)
        call("Reboot")
    return True


def unsaved_work_on_xfce() -> bool:
    """Whether a program told Xfce's session manager of something unsaved (Xfce 4.20; 4.18 has no such call: False)."""

    try:
        from gi.repository import Gio, GLib

        reply = Gio.bus_get_sync(Gio.BusType.SESSION, None).call_sync(
            "org.xfce.SessionManager", "/org/xfce/SessionManager", "org.xfce.Session.Manager", "IsInhibited",
            GLib.Variant("(u)", (1,)), None, Gio.DBusCallFlags.NO_AUTO_START, 1000, None)
        return bool(reply.unpack()[0])
    except Exception:   # noqa: BLE001 - no bus, no Xfce, no such call
        return False


def restart_computer(popen=subprocess.Popen, ask: Callable[[], bool] = ask_session_manager,
                     find: Callable[[], tuple[str, ...] | None] = restart_command) -> bool:
    """Start restarting the computer without waiting; False when that could not start."""

    if ask():
        return True
    command = find()
    if command is None:
        return False
    if command[0] == "xfce4-session-logout" and unsaved_work_on_xfce():
        command = (sys.executable or "/usr/bin/python3", "-m", "caramos_ota.restart_question")
    try:
        popen(list(command), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
              start_new_session=True)
    except OSError:
        return False
    return True
