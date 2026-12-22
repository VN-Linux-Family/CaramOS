"""Run the fixes the Driver Check window offers. They open the Linux Mint tools made for each job; Restart restarts the
computer as the Update Center does (caramos_ota/session_restart.py), on Cinnamon and Xfce alike."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Sequence

from caramos_ota import session_restart

from .analysis import DRIVER_MANAGER, FINGERPRINTS, REBOOT, UPDATE_MANAGER, WIFI_ON

# The first command that exists is used.
COMMANDS: dict[str, tuple[tuple[str, ...], ...]] = {
    # Driver Manager installs NVIDIA and Broadcom drivers; offline it installs from the CaramOS USB.
    DRIVER_MANAGER: (("driver-manager",), ("mintdrivers",)),
    UPDATE_MANAGER: (("mintupdate",),),
    WIFI_ON: (("nmcli", "radio", "wifi", "on"),),
    # Fingwit, Linux Mint's fingerprint setup.
    FINGERPRINTS: (("fingwit",),),
}


def command_for(kind: str, which=shutil.which) -> tuple[str, ...] | None:
    for command in COMMANDS.get(kind, ()):
        if which(command[0]):
            return command
    return None


def available(kind: str) -> bool:
    if kind == REBOOT:
        return True   # the session manager, or systemctl
    return command_for(kind) is not None


def run(kind: str, popen=subprocess.Popen, restart=session_restart.restart_computer) -> bool:
    """Start the tool for an action without waiting; False when it is not installed. Restart asks no more: the person
    just clicked Restart (cinnamon-session-quit --reboot showed Cinnamon's dialog again, and did nothing on Xfce)."""

    if kind == REBOOT:
        return restart(popen)
    command = command_for(kind)
    if command is None:
        return False
    try:
        popen(list(command), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
              start_new_session=True)
    except OSError:
        return False
    return True


def open_url(url: str, popen=subprocess.Popen) -> bool:
    try:
        popen(["xdg-open", url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
              start_new_session=True)
    except OSError:
        return False
    return True


def open_app(command: str, popen=subprocess.Popen) -> bool:
    """Start a CaramOS program in its own session (CaramOS's welcome opens Driver Check for a help request)."""
    try:
        popen([command], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
              start_new_session=True)
    except OSError:
        return False
    return True


def open_path(path: str, popen=subprocess.Popen) -> bool:
    return open_url(path, popen)


def commands_for(kinds: Sequence[str]) -> dict[str, bool]:
    return {kind: available(kind) for kind in kinds}
