"""Is this CaramOS a trial version, and which one?

debian/rules writes FILE into a test build of caramos-ota for a series that has series/<name>/TRIAL (series/README.md there).
The release has no such file, so a computer stops being a trial version with the update that brings the release.
"""

from __future__ import annotations

import re
from pathlib import Path

FILE = Path("usr/share/caramos-ota/trial")
NUMBER = re.compile(r"[0-9]{1,3}(?:\.[0-9]{1,3}){1,3}~test[0-9]{1,4}")


def number(root: Path = Path("/")) -> str:
    """The number of the trial version under `root`, such as 2.0.0~test2; "" when it is none. Never raises."""

    try:
        text = (Path(root) / FILE).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return ""
    return text if NUMBER.fullmatch(text) else ""
