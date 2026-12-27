"""The first start of CaramOS 2, and what is left to do then.

look() and accept() run before the login of that start: whether the computer is CaramOS 2 and whole, now that it runs the
new kernel, and then the end of the journal. From there on it is an ordinary computer. What needs a network comes later
(online), from a timer that looks for TO_DO and tries again until it went through:

    - the lists of the new sources, and whether something waits in them already. What is CaramOS's and touches nothing else
      is installed. Of everything else the person hears a number, and Update Manager does it with them.
    - `caramos-ota --check`

The package itself stays as long as there is a way back, which needs it. wayback.forget() ends that, and then it may go.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
from pathlib import Path

from caramos_convert import checks as convert_checks
from caramos_convert import locks
from caramos_convert.journal import STATE, replace_file
from caramos_convert.view import CARAMOS, OWN, _changes, whose

from . import arm, aside, cuts, endings, finish, journal, steps, system, wayback
from .finish import SESSIONS
from .journal import Journal
from .view import WORK, UpgradeView

log = logging.getLogger("caramos_upgrade")

TO_DO = STATE / "after-upgrade"
# Then it is no question of the network any more, and the person is told.
TRIES = 20
DONE, LATER = 0, 1
LOCK_SECONDS = 60


# -- before the login ---------------------------------------------------------------------------------------------------
def look(view: UpgradeView, made: Journal) -> list[str]:
    return finish.look(view, finish.Before(**made.before))


def accept(view: UpgradeView, made: Journal, found: list[str]) -> None:
    """Can be done again after a cut, until the journal is gone."""
    root = view.root
    notes = list(found)
    new, runs = steps.new_kernel(root), running_kernel()
    if runs != new:
        notes.append(f"kernel {runs}")
    if no_loader(root):
        notes.append("grub-disk")
    if names := keep_sessions(root, made):
        notes.append(f"session {' '.join(names)}")
    notes += [f"saved {name}" for name in aside.different(root, made.saved)]
    for note in notes:
        log.warning("to be told: %s", note)
    endings.keep(root, endings.result("upgraded", notes=notes, **{
        "off": made.off, "grub_failed": "grub-disk" in notes, "way": endings.way(arm.wayback.exists(root)), **made.told}))
    journal.keep(root / TO_DO, {"edition": made.edition, "tries": 0}, root, "to-do", mode=0o755)
    journal.remove(root)
    log.info("this computer is CaramOS 2")


def running_kernel() -> str:
    return os.uname().release


def no_loader(root: Path) -> bool:
    """A computer with a BIOS whose GRUB knows no disk: steps._without_the_loader() had to take the name away, or it had
    none before. What is on the disk starts the computer, and no later version of GRUB gets there."""
    if (root / "sys/firmware/efi").exists():
        return False
    states = UpgradeView(root, root / WORK.relative_to("/")).states()
    return states.get("grub-pc", ("", ""))[1] == "installed" \
        and not steps._debconf(root, f"GET {steps.LOADER_PLACES[0]}").partition(" ")[2].strip()


def keep_sessions(root: Path, made: Journal) -> list[str]:
    """Every account that used X11 goes on with it (decision D7): the steps of CaramOS at a login run only there. One whose
    session is gone would get whatever LightDM takes first, and that can be a Wayland one. Returns those."""
    x11, wayland = (({path.stem for path in (root / "usr/share" / folder).glob("*.desktop")}) for folder in ("xsessions", "wayland-sessions"))
    now, changed = arm.sessions(root), []
    for name, before in made.sessions.items():
        if before in wayland - x11:
            # Their own choice.
            continue
        wanted = before if before in x11 else SESSIONS[made.edition].removesuffix(".desktop")
        if now.get(name) != wanted:
            _choose(root, name, wanted)
            changed.append(name)
    return changed


def _choose(root: Path, name: str, session: str) -> None:
    path = root / "var/lib/AccountsService/users" / name
    text = path.read_text(encoding="utf-8", errors="replace") if path.exists() else "[User]\nSystemAccount=false\n"
    lines = [line for line in text.splitlines() if not re.match(r"(X?Session|SessionType)=", line)]
    place = lines.index("[User]") + 1 if "[User]" in lines else 0
    lines[place:place] = ([] if place else ["[User]"]) + [f"Session={session}", f"XSession={session}"]
    cuts.point("sessions", root)
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    replace_file(path, "\n".join(lines) + "\n", folder=None)
    path.chmod(mode)


# -- with a network ------------------------------------------------------------------------------------------------------
def online(root: Path) -> int:
    """LATER: the timer comes again."""
    try:
        to_do = json.loads((root / TO_DO).read_text(encoding="utf-8"))
        tries = int(to_do.get("tries", 0))
    except FileNotFoundError:
        return DONE
    except (AttributeError, OSError, TypeError, ValueError):
        to_do, tries = {}, TRIES
    view = UpgradeView(root, root / WORK.relative_to("/"))
    # The downloads, some gigabytes that nobody needs any more. order.json and the lists go with them.
    if view.work.exists():
        cuts.point("downloads", root)
        view.forget()
    if convert_checks.busy(root):
        return LATER
    with locks.ota(root, LOCK_SECONDS):
        view._configure()
        lists = _apt(view, "update")
        if UNREADABLE.search(lists.stdout):
            log.warning("the lists of apt are damaged: they are fetched anew")
            _forget_lists(root)
            lists = _apt(view, "update")
        failed = lists.returncode != 0 or re.search(r"^(?:Err:|W: (?:Failed to fetch|Some index files failed))", lists.stdout, re.MULTILINE)
        if failed and tries < TRIES:
            journal.keep(root / TO_DO, {**to_do, "tries": tries + 1}, root, "to-do", mode=0o755)
            return LATER
        notes = ["lists"] if failed else _waiting(view)
    checked = locks.run(["caramos-ota", "--check"], os.environ | {"LC_ALL": "C.UTF-8"}, together=True)
    if checked.returncode:
        said = [line.strip() for line in checked.stdout.splitlines() if line.strip()] or [str(checked.returncode)]
        notes.append(f"ota {next((line for line in said if line.lower().startswith('error')), said[-1])}")
    _tell_too(root, notes)
    view.forget()
    # The new lists are in the memory only, for up to half a minute.
    os.sync()
    cuts.point("to-do-removed", root)
    (root / TO_DO).unlink(missing_ok=True)
    return DONE


# A list that lost its end in a power cut. apt takes it for the right one as long as its source has nothing newer, and until
# then installs nothing and looks for nothing. Seen on a machine whose power went a minute after the first start.
UNREADABLE = re.compile(r"^E: (?:Problem with MergeList|The package lists or status file could not be parsed)", re.MULTILINE)


def _forget_lists(root: Path) -> None:
    for path in (root / "var/lib/apt/lists").iterdir():
        if path.is_file() and path.name != "lock":
            path.unlink()


def _apt(view: UpgradeView, *words: str) -> subprocess.CompletedProcess[str]:
    """apt-get of the computer itself, with its own sources and settings."""
    return locks.run(["apt-get", *words], view.environment() | locks.UNATTENDED, together=True)


def _waiting(view: UpgradeView) -> list[str]:
    """What the sources of the computer have already that is newer than what came. While the rehearsal, the way back and the
    upgrade went by, hours or days, something can have come out."""
    plan = _changes(_apt(view, "-s", "dist-upgrade").stdout)
    known = view.known(sorted(set(plan.upgrades)), here=True) if plan.upgrades else {}
    # apt brings the very same version once more when its source describes it in other words. That is nothing new.
    known = {name: one for name, one in known.items() if one.installed != one.candidate}
    names = [*known, *plan.installs]
    ours = sorted(name for name, one in known.items()
                  if any(whose(address) in (CARAMOS, OWN) for offer in one.offers if offer.version == one.candidate
                         for address in offer.addresses))
    notes = []
    if ours:
        command = ["install", "--only-upgrade", *ours]
        would = _changes(_apt(view, "-s", *command).stdout)
        if would.removals or would.installs or set(would.upgrades) - set(ours) \
                or _apt(view, *FORCE, "-y", *command).returncode:
            notes.append(f"ours {' '.join(ours)}")
        else:
            log.info("newer versions of ours came: %s", " ".join(ours))
            names = [name for name in names if name not in ours]
    if others := [name for name in names if name not in ours]:
        notes.append(f"waiting {len(others)}")
    return notes


# As caramos-ota does it: a file that the person has changed stays.
FORCE = ("-o", "Dpkg::Options::=--force-confdef", "-o", "Dpkg::Options::=--force-confold")


def _tell_too(root: Path, notes: list[str]) -> None:
    """To the result of the upgrade, which is there since the first start."""
    try:
        told = json.loads((root / endings.RESULT).read_text(encoding="utf-8"))
        if (root / wayback.FOLDER).is_dir() and told.get("way", {}).get("kind") == "copy":
            # For the Update Center, which cannot look into the copy (Timeshift's own snapshot stays Timeshift's). It takes a while, so not before the login.
            told["way"]["bytes"] = system.size_of(root / wayback.FOLDER)
        told["notes"] = [*told["notes"], *(note for note in notes if note not in told["notes"])]
    except (OSError, KeyError, TypeError, ValueError):
        told = endings.result("upgraded", notes=notes)
    endings.keep(root, told)


def main(argv: list[str], *, root: Path = Path("/")) -> int:
    from .offline import start_log   # not above: that module needs this one

    start_log(root)
    try:
        return online(root)
    except Exception:
        log.exception("the end of the upgrade stopped; it is tried again")
        return LATER


