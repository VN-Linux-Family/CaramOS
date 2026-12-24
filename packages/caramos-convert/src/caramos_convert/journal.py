"""The journal of a conversion, /var/lib/caramos/converting: it is there from the first change to the end, and says how far
the conversion is and everything that is needed to go on without asking anybody (design 4.6).

That it exists is what the others ask for: the boot unit goes on with the conversion then, the runner converts no account,
the prerm keeps this package, and support.sh lets a new version of it in. So the file appears whole or not at all.
"""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import cut

log = logging.getLogger("caramos_convert")

# Below the root, like every path here that does not begin with /.
STATE = Path("var/lib/caramos")
JOURNAL = STATE / "converting"
SCHEMA = 1
# The stages that change something, in their order.
MINT_STAGE, CARAMOS_STAGE, FINISH_STAGE = "mint", "caramos", "finish"
STAGES = (MINT_STAGE, CARAMOS_STAGE, FINISH_STAGE)
EDITIONS = ("cinnamon", "xfce")
IDENT = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
# Where a file goes that moves aside: below STATE.
ASIDE = re.compile(r"before-caramos/[a-z-]+/[^/]+")


@dataclass(frozen=True)
class Move:
    """A file that moves aside. `source` is its path on the computer, `to` the one below /var/lib/caramos; `kind` says
    whose it is (sources.py)."""

    source: str
    to: str
    kind: str


@dataclass
class Journal:
    """`id` is that of accounts.json, `names` are the packages to install, `starts` the starts of the computer that went on
    with it, `upgrade` is the plan of Mint's own upgrade (None on 22.3), `moves` the files that move aside. `left_out` has
    the recommended apps that could not be installed, each with the reason: they are not in `names` any more, so no later
    try begins with them again. `accounts` are those that were there at the beginning, uid -> name: a network drive may be
    away when accounts.json is written. Without `names` it is what read() makes of a journal that cannot be read."""

    id: str
    stage: str
    edition: str
    names: list[str]
    starts: int = 0
    upgrade: dict | None = None
    moves: list[Move] = field(default_factory=list)
    left_out: dict[str, str] = field(default_factory=dict)
    accounts: dict[int, str] = field(default_factory=dict)


def read(root: Path) -> Journal | None:
    """None when nothing is being converted. A journal that cannot be read gets the stage `caramos` and no names: the
    packages may be half there, so "nothing" would be the worst answer. install.begin_again makes a new one of it."""
    try:
        text = (root / JOURNAL).read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as error:
        log.error("%s: %s", JOURNAL, error)
        return Journal("", CARAMOS_STAGE, "", [])
    data: object = None
    try:
        data = json.loads(text)
        return _parse(data)
    except (AttributeError, KeyError, RecursionError, TypeError, ValueError) as error:
        log.error("%s cannot be used: %r", JOURNAL, error)
    starts = data.get("starts") if isinstance(data, dict) else 0
    return Journal("", CARAMOS_STAGE, "", [], starts=starts if type(starts) is int else 0)


def _parse(data: dict) -> Journal:
    """AttributeError, KeyError, TypeError or ValueError when it is not what write() makes of a journal with names. One of
    1.0.0 has no `accounts`: the list is made of who is there now, as that version did."""
    from .mint_upgrade import MintUpgrade  # not above: these modules need this one
    from .sources import FOLDERS

    moves = [Move(move["from"], move["to"], move["kind"]) for move in data["moves"]]
    found = Journal(data["id"], data["stage"], data["edition"], data["names"], data["starts"], data["upgrade"], moves,
                    data["left_out"], {int(uid): user for uid, user in data.get("accounts", {}).items()})
    if not (
        data["schema"] == SCHEMA
        and IDENT.fullmatch(found.id)
        and found.stage in STAGES
        and found.edition in EDITIONS
        and isinstance(found.names, list) and found.names and all(isinstance(name, str) for name in found.names)
        and type(found.starts) is int
        and isinstance(found.upgrade, dict | None)
        and isinstance(found.left_out, dict) and all(isinstance(why, str) for why in found.left_out.values())
        and all(isinstance(user, str) for user in found.accounts.values())
        # A file of a kind that nobody knows would never move, and nobody would say so.
        and all(move.source.startswith("/") and ASIDE.fullmatch(move.to) and move.kind in FOLDERS for move in moves)
    ):
        raise ValueError("a field has no value that it can have")
    if found.stage == MINT_STAGE:
        MintUpgrade.of(found.upgrade)
    return found


def write(root: Path, journal: Journal) -> None:
    """Replace the journal. After a power cut there is the old one or the new one."""
    data = {
        "schema": SCHEMA,
        "id": journal.id,
        "stage": journal.stage,
        "edition": journal.edition,
        "names": journal.names,
        "starts": journal.starts,
        "upgrade": journal.upgrade,
        "moves": [{"from": move.source, "to": move.to, "kind": move.kind} for move in journal.moves],
        "left_out": journal.left_out,
        "accounts": {str(uid): user for uid, user in journal.accounts.items()},
    }
    cut.point("journal", root)
    replace_file(root / JOURNAL, json.dumps(data, indent=1) + "\n")


def remove(root: Path) -> None:
    """The conversion is over, or was taken back. The caller has the point for a cut."""
    path = root / JOURNAL
    for old in (path, temporary(path)):
        old.unlink(missing_ok=True)
    if path.parent.is_dir():
        sync_folder(path.parent)


def replace_file(path: Path, text: str, folder: int | None = 0o755) -> None:
    """Write a file of ours that everybody can read: whole and on the disk before it has its name. `folder` is the mode of
    the one it is in; None for one that is not ours and stays as it is."""
    if folder is not None:
        make_folder(path.parent, folder)
    part = temporary(path)
    with open(part, "w", encoding="utf-8") as file:
        file.write(text)
        os.fchmod(file.fileno(), 0o644)
        file.flush()
        os.fsync(file.fileno())
    os.replace(part, path)
    sync_folder(path.parent)


def temporary(path: Path) -> Path:
    """The name a file has while it is written: always the same, so a cut leaves one at most, and the next write takes it."""
    return path.with_name(f".{path.name}.new")


def make_folder(path: Path, mode: int) -> None:
    """A folder with exactly this mode, whatever the umask is and whoever made it."""
    if not path.is_dir():
        path.mkdir(mode=mode, parents=True)
        sync_folder(path.parent)
    path.chmod(mode)


def sync_folder(path: Path) -> None:
    """The names in it are on the disk afterwards."""
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
