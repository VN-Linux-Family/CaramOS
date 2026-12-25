"""On CaramOS 2 the way back to the release from before: a row of the Update Center, as long as caramos-upgrade keeps the
copy (30 days). The row only opens its window, which asks first."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

PROGRAM = Path("/usr/bin/caramos-upgrade")
# Everybody sees that the copy is there, and nobody but root what is in it.
COPY, WAY_BACK, SECONDS = Path("/var/lib/caramos-upgrade/before-2.0"), Path("/usr/lib/caramos-upgrade/way-back"), 5


def words(run=subprocess.run) -> tuple[str, str] | None:
    """The name of the row and until when, in the person's language, as caramos-upgrade says it. None when there is no way
    back: also on a computer that is only getting ready for the upgrade."""

    if not COPY.is_dir():
        return None
    try:
        said = json.loads(run([str(WAY_BACK), "--state"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=SECONDS,
                              check=True).stdout)
        return (str(said["title"]), str(said["until"])) if said["kind"] != "none" else None
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return None


def open_window(popen=subprocess.Popen) -> bool:
    """Start the question of the way back; it asks for the administrator's password itself. False when it did not start."""

    try:
        popen([str(PROGRAM), "--way-back"], stdin=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        return False
    return True
