"""What the person has to know at a login: `caramos-upgrade --reminder`, from the entry in /etc/xdg/autostart. It runs as the
person and without a password, so it reads only what everybody may read, and leaves at once when there is nothing to say.

    armed       the next start upgrades: at every login, with the button that calls it off
    half        the upgrade is in the middle: at every login
    a result    of the upgrade, of a preparation whose end nobody has seen, or of the way back: once for each account
"""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

from . import arm, endings, journal
from .messages import DAYS
from .only_one import UNIT
from .wayback import FOLDER

PROGRAM = "/usr/bin/caramos-upgrade"
AGAIN, GO_ON = (PROGRAM, "--window"), (PROGRAM, "--go-on")
SEEN = Path(".local/state/caramos-upgrade/seen")


def needed(root: Path, home: Path, now: float | None = None) -> tuple[dict, str] | None:
    """The page, and the key of a result that is shown once."""
    told = _told(root)
    if arm.is_armed(root):
        return endings.result("armed", minutes=told.get("minutes", 0) if told.get("code") == "armed" else 0) | {"later": True}, ""
    if (root / journal.JOURNAL).exists():
        page = told if told.get("code") == "half" else endings.result("half", by_itself=False)
        return _with_the_way(root, page, now), ""
    if not told or told["code"] in ("half", "armed") or told["code"] == "gone" and _is_at_work():
        return None
    now = time.time() if now is None else now
    # An account that is made a year later has nothing to do with it.
    if now - told["time"] > DAYS * 86400:
        return None
    # Notes come to it later (after.online), and it is the same result all the same.
    key = f"{told['code']}-{told['time']}"
    try:
        seen = (home / SEEN).read_text(encoding="utf-8").split()
    except (OSError, UnicodeDecodeError):
        seen = []
    return None if key in seen else (_with_the_way(root, told, now), key)


def _is_at_work() -> bool:
    """Somebody has logged out and in again, or another account has, while the download goes on."""
    try:
        return subprocess.run(["systemctl", "--quiet", "is-active", UNIT], check=False).returncode == 0
    except OSError:
        return False


def _told(root: Path) -> dict:
    try:
        told = json.loads((root / endings.RESULT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    good = isinstance(told, dict) and isinstance(told.get("code"), str) and isinstance(told.get("time"), int)
    return {**told, "type": "result"} if good else {}


def _with_the_way(root: Path, page: dict, now: float | None) -> dict:
    """The button of the way back only while there is one. Its folder is for root alone, but everybody sees that it is there."""
    way = page.get("way")
    until = way.get("until") if isinstance(way, dict) else None
    there = isinstance(until, int) and (time.time() if now is None else now) < until and (root / FOLDER).is_dir()
    return page if there else {**page, "way": {"kind": "none"}}


def ask_back() -> int:
    """`--way-back`: the page with the question and nothing else, for the row of the Update Center."""
    from caramos_convert import window as base

    from . import window

    return base.show(endings.result("ask-back"), controller_class=window.Controller)


def run(root: Path, home: Path) -> int:
    if (need := needed(root, home)) is None:
        return 0
    page, key = need
    from caramos_convert import window as base   # GTK only when there is something to show

    from . import window

    again = GO_ON if page["code"] == "half" else AGAIN
    code = base.show(page, on_retry=lambda: subprocess.Popen(base.in_session(list(again)), start_new_session=True),
                     controller_class=window.Controller)
    if key and code == 0:
        # A home that cannot be written: the page comes again at the next login.
        try:
            path = home / SEEN
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as stream:
                stream.write(f"{key}\n")
        except OSError:
            pass
    return code
