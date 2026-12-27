"""The points at which a test cuts the power (caramos_convert.cut): one before every step that writes. Until the stage
`arm`, all of them write only below the folder of the view."""

from __future__ import annotations

from pathlib import Path

from caramos_convert import cut

POINTS = ("fetch-tidy", "fetch", "fetch-sync", "order", "report",
          # arm.py and journal.py; wayback.py has its own
          "journal", "link", "way-back", "journal-removed",
          # steps.py and offline.py
          "aside", "services", "before-apt", "before-repair", "sources", "initrd", "grub", "restart",
          # after.py
          "sessions", "result", "to-do", "downloads", "to-do-removed")
cut.POINTS += tuple(name for name in POINTS if name not in cut.POINTS)


def point(name: str, root: Path) -> None:
    cut.point(name, root)
