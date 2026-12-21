"""Mùng 1 and rằm in CaramOS orange in the Cinnamon calendar.

20261120100200_lunar_calendar painted them red (#d1493f), while the date pill of the CaramOS look, the Xfce calendar
and the design system (caramos-looks docs/design-system.md) use CaramOS orange #e8930c. The owner chose orange for
every place (20/12). The lunar migration now writes orange; this one turns the red of a calendar it patched before.
Only that one style string changes; a calendar without it stays as it is.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from caramos_ota_update.context import MigrationContext

DESCRIPTION = "Mùng 1 and rằm in CaramOS orange in the Cinnamon calendar"

CALENDAR_DIR = Path("/usr/share/cinnamon/applets/calendar@cinnamon.org")
RED = "' color: #d1493f;'"
ORANGE = "' color: #e8930c;'"


def restore(context: MigrationContext, directory: Path = CALENDAR_DIR) -> None:
    path = directory / "calendar.js"
    if path.is_symlink() or not path.is_file():
        context.log(f"no Cinnamon calendar in {directory}; nothing to change")
        return
    text = path.read_text(encoding="utf-8")
    if RED not in text:
        context.log("the calendar has no red lunar mark")
        return
    context.log("mùng 1 and rằm in orange in the calendar")
    if context.dry_run:
        return
    fd, staging = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text.replace(RED, ORANGE))
        os.chmod(staging, path.stat().st_mode & 0o777)
        os.replace(staging, path)
    except BaseException:
        Path(staging).unlink(missing_ok=True)
        raise


def run(context: MigrationContext) -> None:
    restore(context)
