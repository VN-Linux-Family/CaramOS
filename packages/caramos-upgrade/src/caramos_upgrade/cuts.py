"""The points at which a test cuts the power (caramos_convert.cut): one before every step of the download and of the
rehearsal that writes. Until the real upgrade begins, all of them write only below the folder of the view."""

from __future__ import annotations

from pathlib import Path

from caramos_convert import cut

POINTS = ("fetch-tidy", "fetch", "fetch-sync", "order", "report")
cut.POINTS += tuple(name for name in POINTS if name not in cut.POINTS)


def point(name: str, root: Path) -> None:
    cut.point(name, root)
