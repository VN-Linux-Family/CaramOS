"""The invitation to CaramOS 2 on the page that says CaramOS is up to date, and what its button does.

Who is invited is decided in caramos_ota.upgrade_offer. The button brings caramos-upgrade if it is not here yet, then opens
its window, which looks at the computer, says what the upgrade would do, and asks. Nothing is upgraded before that yes.

app.py loads this where it is used: a mistake in here must not keep the Update Center from opening."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from caramos_ota import upgrade_offer as offer
from caramos_ota.logging_utils import log_info

from .constants import APT_BUSY, APT_LOCKED, BUSY, CANCELLED, DONE, FAILED, OPENED, OTA_BUSY, OTA_COMMAND, \
    PENDING, PKEXEC_COMMAND, PKEXEC_REFUSED, UPDATE_PENDING

PROGRAM = Path("/usr/bin/caramos-upgrade")
GET_SECONDS = 1800


def invited() -> str:
    """upgrade_offer.THIS_COMPUTER, THE_LAB, or "" also when anything goes wrong. Takes seconds: not for GTK's thread."""

    try:
        return offer.invitation()
    except Exception as error:   # noqa: BLE001 - no invitation is always right
        log_info(f"The offer of the next CaramOS: skipped ({type(error).__name__})")
        return offer.NOBODY


def get(run=subprocess.run) -> tuple[str, str]:
    """caramos-upgrade in its newest version: (DONE, OPENED, CANCELLED, BUSY, APT_BUSY, PENDING or FAILED, what was said).
    Asks for an administrator's password when something has to be installed, and with that one its window opens too:
    OPENED. DONE: it was here already, and open_window() asks. PENDING: the site has closed the offer."""

    if os.access(PROGRAM, os.X_OK) and offer.program_is_ready():
        return DONE, ""
    try:
        done = run([PKEXEC_COMMAND, OTA_COMMAND, "--get-upgrade", "--open"], stdin=subprocess.DEVNULL,
                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                   timeout=GET_SECONDS, check=False)
    except (OSError, subprocess.SubprocessError) as error:
        return FAILED, str(error)
    outcome = {0: OPENED, OTA_BUSY: BUSY, APT_LOCKED: APT_BUSY, UPDATE_PENDING: PENDING,
               **dict.fromkeys(PKEXEC_REFUSED, CANCELLED)}
    return outcome.get(done.returncode, FAILED), done.stdout or ""


def open_window(popen=subprocess.Popen) -> bool:
    """Start the window of the upgrade, which asks for the password itself. False when it did not start."""

    try:
        popen([str(PROGRAM), "--window"], stdin=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        return False
    return True
