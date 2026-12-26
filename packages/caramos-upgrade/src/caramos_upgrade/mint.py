"""Mint's own data for its upgrade to Linux Mint 27: which packages come, which go, which must stay. The table is made
from Mint's mintupgrade by tools/mint_data.py, and says from which version."""

from __future__ import annotations

import functools
import json
from pathlib import Path

_HERE = Path(__file__).resolve().parent
TABLE = (_HERE.parents[1] / "data" if _HERE.parent.name == "src" else _HERE.parents[2] / "share/caramos-upgrade") / "mint-27.json"


@functools.cache
def table() -> dict:
    return json.loads(TABLE.read_text(encoding="utf-8"))


# sysstat writes figures of the computer to the disk every ten minutes, and no program of the desktop reads them: the
# images of CaramOS 2.x leave it out too (scripts/packages.sh). A computer that has it already keeps it.
LEFT_OUT = ("sysstat",)


def additions(edition: str) -> list[str]:
    """What comes with Mint's upgrade besides the new versions of what is there."""
    return [name for name in (*table()["additions"]["all"], *table()["additions"][edition]) if name not in LEFT_OUT]


def removals(edition: str) -> list[str]:
    """What Mint's upgrade takes away when it is there."""
    return [*table()["removals"]["all"], *table()["removals"][edition]]
