"""CaramOS Looks' sets for every account update with the daily check.

Mọi tài khoản in CaramOS Looks (caramos-looks) installs the icon sets, themes, cursors and wallpapers of a look for every account
in /usr/share/icons/caramos-*, /usr/share/themes/caramos-* and /usr/share/caramos/look/caramos-*. `engine.py system
sets` downloads again those that have a new archive in the caramos-looks release, checked against the release key
that ships with CaramOS Looks, and prints each one. It never touches CaramOS's own sets (Tela-circle, Cinnamon-Delight,
Bibata) and needs no network when there are none. A failure never stops the OTA run.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from .logging_utils import log_info, log_warn
from .own_apps import automatic_conditions

ENGINE = Path("/usr/share/caramos-ota/customize/engine.py")
TIMEOUT = 15 * 60  # seconds: a set is a few MB, a slow line takes minutes


def update_look_sets(engine: Path = ENGINE, run=subprocess.run, *, by_hand: bool = False) -> list[str]:
    """Run `engine.py system sets` (as root, from the daily check) -> the sets it updated. by_hand: somebody started this
    run and does not wait for a better moment (a metered connection, a low battery, a full disk)."""

    if not engine.is_file():
        return []
    try:
        wait = None if by_hand else automatic_conditions()
    except Exception as exc:  # noqa: BLE001 - the next check tries again
        log_warn(f"CaramOS Looks sets for every account not updated: {exc}")
        return []
    if wait:
        log_info(f"CaramOS Looks sets for every account wait: {wait[0]} ({wait[1]})")
        return []
    try:
        result = run(["/usr/bin/python3", "-I", str(engine), "system", "sets"], capture_output=True, text=True,
                     timeout=TIMEOUT, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        log_warn(f"CaramOS Looks sets for every account not updated: {exc}")
        return []
    updated = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    for key in updated:
        log_info(f"CaramOS Looks set for every account updated: {key}")
    if result.returncode != 0:
        log_warn(f"CaramOS Looks sets for every account not updated (exit {result.returncode}): "
                 f"{result.stderr.strip()[-300:]}")
    return updated
