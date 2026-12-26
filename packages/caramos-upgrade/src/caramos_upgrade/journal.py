"""The journal of the real upgrade, /var/lib/caramos/upgrading, as caramos-convert has one: it is there from `arm` to the
first start of CaramOS 2 that was looked at and found well. It has everything that a start of the computer needs to go on
without a person, a network, or a file of /var/cache but the packages themselves.

    arm       the way back is made, and the computer has not started since. Nothing has changed: disarm() ends it whole
    offline   the packages are being changed
    finish    they are there, and the first start of CaramOS 2 has to look at them
    back      the person wants CaramOS 1.x back, and the next start brings it (wayback.py)
"""

from __future__ import annotations

import dataclasses
import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from caramos_convert.journal import STATE, make_folder, sync_folder, temporary

from . import cuts

log = logging.getLogger("caramos_upgrade")

JOURNAL = STATE / "upgrading"
SCHEMA = 1
STAGES = ARM, OFFLINE, FINISH, BACK = ("arm", "offline", "finish", "back")
EDITIONS = ("cinnamon", "xfce")


@dataclass
class Journal:
    """`names`, `off`, `before`, `state` and `files` are those of the order that was rehearsed (stages.Order). `starts` are
    the starts of the computer that have worked on the packages, `sessions` what each account chose at the login, `told`
    what belongs to the result for the person, `growth` how many bytes more the new packages take. Without
    an edition it is what read() makes of a journal that cannot be read."""

    stage: str
    edition: str
    names: list[str]
    off: list[str]
    before: dict
    state: str = ""
    files: dict[str, list] = field(default_factory=dict)
    sessions: dict[str, str] = field(default_factory=dict)
    told: dict = field(default_factory=dict)
    growth: int = 0
    starts: int = 0
    # The sources that go to another address: old -> new (sources.MOVED).
    moved: dict[str, str] = field(default_factory=dict)
    # The person's files that the upgrade would overwrite, and that are put aside before it begins (aside.py).
    saved: list[str] = field(default_factory=list)


def read(root: Path) -> Journal | None:
    """None when there is no upgrade. One that cannot be read is in the middle of the packages: "nothing" would be the
    worst answer, and nothing can be done with it but to go back."""
    try:
        data = json.loads((root / JOURNAL).read_text(encoding="utf-8"))
        schema = data.pop("schema")
        made = Journal(**data)
        if schema != SCHEMA or made.stage not in STAGES or made.edition not in EDITIONS or type(made.starts) is not int \
                or not isinstance(made.names, list) or not made.names or not isinstance(made.before, dict):
            raise ValueError("a field has no value that it can have")
        return made
    except FileNotFoundError:
        return None
    except (AttributeError, KeyError, OSError, RecursionError, TypeError, ValueError) as error:
        log.error("%s cannot be used: %r", JOURNAL, error)
        return Journal(OFFLINE, "", [], [], {})


def write(root: Path, made: Journal) -> None:
    """Replace it. After a power cut there is the old one or the new one."""
    keep(root / JOURNAL, {"schema": SCHEMA, **dataclasses.asdict(made)}, root, "journal", mode=0o755)


def remove(root: Path) -> None:
    cuts.point("journal-removed", root)
    path = root / JOURNAL
    for old in (path, temporary(path)):
        old.unlink(missing_ok=True)
    if path.parent.is_dir():
        sync_folder(path.parent)


def keep(path: Path, data: dict, root: Path, point: str, *, mode: int | None = None, readable: bool = False) -> None:
    """The whole file or none. Only root reads it, for it has names of accounts and what they use, unless it is `readable`.
    `mode` is that of the folder, when it is one that this program answers for."""
    cuts.point(point, root)
    if mode is None:
        path.parent.mkdir(parents=True, exist_ok=True)
    else:
        make_folder(path.parent, mode)
    new = temporary(path)
    new.unlink(missing_ok=True)
    with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=True)
        os.fchmod(file.fileno(), 0o644 if readable else 0o600)
        file.flush()
        os.fsync(file.fileno())
    cuts.point(point, root)
    os.replace(new, path)
    sync_folder(path.parent)
