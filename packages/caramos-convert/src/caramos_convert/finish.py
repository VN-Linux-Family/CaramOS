"""The stage `finish`: whether this computer really is CaramOS, then the end of this package (design 4.6).

Until the journal goes everything here can be done again, and is done again after a power cut. From then on it is CaramOS,
the runner converts the accounts at their next login, and nothing would ever come back to this package: what fails from
there is logged and never keeps the next step from being done.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
from collections.abc import Callable, Iterable
from pathlib import Path

from . import cut, locks, series, sources, stopping, support, texts, way_back
from . import journal as journal_file
from .install import changed_files, unclean
from .journal import CARAMOS_STAGE, STATE, Journal
from .view import LEFTOVERS, OWN, View, ViewError

log = logging.getLogger("caramos_convert")

CACHE = Path("var/cache/caramos-convert")
# The runner leaves the accounts alone until the computer has restarted when it sees this.
MARK = Path("run/caramos-convert/converted")
# caramos-ota runs `dconf update` at a start that finds it. Never here: that ends the session of a running Cinnamon.
FLAG = Path("var/lib/caramos-ota/dconf-update-pending")
# Has the next check of caramos-ota install the App Center from its signed release (caramos_ota/app_center.py). Not installed
# here: without a network, or after a cut, that check simply tries again, and this computer is CaramOS already.
APP_CENTER = Path("var/lib/caramos-ota/app-center-wanted")
WAY_BACK = STATE / sources.ASIDE / "CACH-QUAY-LAI.txt"
RELEASE, LEDGER = LEFTOVERS
# What a login on a terminal shows (pam_motd), until the restart that it asks for has emptied /run.
LOGIN_NOTE = Path("run/motd.d/50-caramos-convert")
FIELDS = r"${Package}\t${db:Status-Status} ${db:Status-Eflag}\t${Provides}\t${Pre-Depends}, ${Depends}\n"
NAME = re.compile(r"\s*([a-z0-9][a-z0-9+.-]*)")


class Host:
    """What the engine has around this stage. Without one nobody is there who could see the end, and nothing is held."""

    def load(self) -> None:
        """Have a window that needs no file of the package any more."""

    def let_go(self) -> None:
        """No inhibitor and no lock from here on."""

    def show(self, message: dict) -> None:
        """The result."""

    def before_restart(self) -> None:
        """At a start: the last words on the boot screen."""

    def tell_login(self, root: Path) -> None:
        """For somebody who comes back over ssh."""
        tell_next_login(root)

    def lists(self, root: Path) -> None:
        """Have the computer know its new sources."""
        _update(root)


def run(journal: Journal, root: Path, *, boot: bool, host: Host | None = None) -> str:
    """`converted`, or `half` with the journal still there and the reason as the last line of the log."""
    host = host or Host()
    try:
        # From the journal's end to the purge there is nobody who would finish it after a cut. So what can take long comes
        # before that: another program that installs something, and a window that has to open again.
        locks.wait_for_dpkg(root)
        missing = what_is_missing(journal.edition, root)
        if missing:
            # The next try has to install again.
            journal.stage = CARAMOS_STAGE
            journal_file.write(root, journal)
            log.error("not CaramOS yet: %s", "; ".join(missing))
            return "half"
        if not boot:
            _try(host.load)
        text = _leave_behind(journal, root)
        _try(lambda: _without_downloads(root))
        cut.point("journal-removed", root)
        journal_file.remove(root)
    except (OSError, ViewError):
        log.exception("the end of the conversion stopped")
        return "half"
    with stopping.to_the_end():
        cut.point("before-purge", root)
        _try(lambda: locks.dpkg(root, ["--purge", "caramos-convert"]))
        # With the inhibitor there logind would ask the person who restarts for an administrator's password.
        _try(host.let_go)
        if boot:
            _try(host.before_restart)
            cut.point("before-restart", root)
            _try(lambda: locks.run(["systemctl", "--no-block", "reboot"], dict(os.environ)))
            return "converted"
        _try(lambda: host.tell_login(root))
        cut.point("before-result", root)
        _try(lambda: host.show(result("converted", way_back=text, left_out=journal.left_out)))
    try:
        # A restart is worth more than the lists, which caramos-ota renews at its next check.
        with stopping.at_once():
            _try(lambda: host.lists(root))
    except stopping.Stopped:
        log.info("the computer restarts, or the unit was stopped: no update of the lists")
    return "converted"


def tell_next_login(root: Path) -> None:
    """Whoever was cut off from a conversion over ssh and comes back finds no `caramos-convert --status` any more, for the
    package is gone: the login says that it went well, and what is left to do. In both languages, as nobody asks here for
    whom."""
    note = root / LOGIN_NOTE
    note.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    note.write_text("\n".join(f"{texts.word(lang, 'login-note')}" for lang in texts.LANGUAGES) + "\n", encoding="utf-8")
    note.chmod(0o644)


def result(code: str, detail: str = "", way_back: str = "", left_out: Iterable[str] = ()) -> dict:
    """The message for the window and status.json. `left_out`: the recommended apps that could not be installed."""
    return {"type": "result", "ok": code == "converted", "code": code, "detail": detail, "way_back": way_back,
            "left_out": list(left_out)}


def _try(step: Callable[[], object]) -> None:
    try:
        step()
    except Exception:
        log.exception("a step of the end failed")


# -- the checks -------------------------------------------------------------------------------------------------------
def what_is_missing(edition: str, root: Path) -> list[str]:
    """What speaks against this computer being CaramOS, each in a few words for the log."""
    found = [f"{name} is not installed" for name in _not_installed(root, f"caramos-desktop-{edition}")]
    found += [f"{path} is not as its package brings it" for path in changed_files(root)]
    if not _is_seeded(root):
        found.append(f"{LEDGER} has no record `seeded`")
    if not (root / RELEASE.relative_to("/")).exists():
        found.append(f"{RELEASE} is not there")
    if _system(root) != "caramos":
        found.append("/etc/os-release does not say ID=caramos")
    view = View(root, root / CACHE)
    states = view.states()
    # Whoever's package it is: with one of them the next update of the computer fails.
    found += [f"{name} is {states[name][1]}" for name in unclean(states)]
    unmet = view.check()
    if unmet:
        found.append(f"apt-get check: {unmet}")
    return found


def _not_installed(root: Path, package: str) -> list[str]:
    """Which of the package and everything that it depends on, directly or not, dpkg does not have as installed."""
    command = ["dpkg-query", f"--admindir={root / 'var/lib/dpkg'}", "--show", f"--showformat={FIELDS}"]
    shown = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", check=False)
    needs: dict[str, str] = {}
    provided: dict[str, str] = {}
    for line in shown.stdout.splitlines():
        name, state, provides, depends = line.split("\t")
        if state == "installed ok":
            needs[name] = depends
            for virtual in _names(provides, ","):
                provided.setdefault(virtual, name)
    missing: list[str] = []
    seen, todo = set(), [package]
    while todo:
        relation = todo.pop()
        choices = _names(relation, "|")
        found = next((name for choice in choices for name in (choice, provided.get(choice)) if name in needs), None)
        if found is None:
            missing.append(choices[0])
        elif found not in seen:
            seen.add(found)
            todo += [part for part in needs[found].split(",") if part.strip()]
    return sorted(set(missing))


def _names(text: str, between: str) -> list[str]:
    """Without versions, and `python3:any` as `python3`."""
    return [match[1] for part in text.split(between) if (match := NAME.match(part))]


def _is_seeded(root: Path) -> bool:
    """As caramos_ota_update/seed.py asks it."""
    try:
        ledger = json.loads((root / LEDGER.relative_to("/")).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(ledger, dict) and isinstance(ledger.get("seeded"), dict)


def _system(root: Path) -> str:
    """ID of /etc/os-release. That is a link, and below another root than / a link of that computer would lead out of it."""
    path = "/etc/os-release"
    for _ in range(10):
        place = root / path.lstrip("/")
        if not place.is_symlink():
            break
        path = os.path.normpath(os.path.join(os.path.dirname(path), os.readlink(place)))
    try:
        found = re.findall(r"^ID=(.*)$", place.read_text(encoding="utf-8"), re.MULTILINE)
    except (OSError, UnicodeDecodeError):
        return ""
    return found[-1].strip().strip("\"'") if found else ""


# -- what stays, and the lists -----------------------------------------------------------------------------------------
def _leave_behind(journal: Journal, root: Path) -> str:
    """The flag for dconf, the wish for the App Center, the text about the way back, which is also returned and names the apps that are missing, and the
    mark."""
    if not os.path.lexists(root / FLAG):
        cut.point("flag", root)
        (root / FLAG).touch()
    own = [(f"/{STATE / move.to}", move.source) for move in journal.moves
           if move.kind == OWN and os.path.lexists(sources.place(root, move))]
    release = support.release(root)[0]
    if series.of(release).app_center:
        (root / APP_CENTER).touch()
    text = way_back.text(own, release=release)
    cut.point("way-back", root)
    journal_file.make_folder(root / STATE, 0o755)
    journal_file.replace_file(root / WAY_BACK, text, folder=0o711)
    if journal.left_out:
        # After a start of the computer nothing else names them but the log. Not worth a conversion that is not finished.
        try:
            longer = way_back.text(own, list(journal.left_out), release)
            cut.point("way-back", root)
            journal_file.replace_file(root / WAY_BACK, longer, folder=0o711)
            text = longer
        except Exception:
            log.exception("%s does not name the apps that are missing", WAY_BACK)
            journal_file.temporary(root / WAY_BACK).unlink(missing_ok=True)
    cut.point("converted-mark", root)
    (root / MARK).parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    (root / MARK).touch()
    return text


def _without_downloads(root: Path) -> None:
    """The packages in the private cache (archives/, and Mint's data for its upgrade), more than a gigabyte from 22.1. The
    purge takes the whole cache, but after a cut right before it nothing of ours would come back. So they go while the
    journal is there, and a cut in between finds them gone at the next start, which does this again. The lists and the
    settings of the cache stay for the checks."""
    for path in (root / CACHE).rglob("*.deb"):
        path.unlink(missing_ok=True)


def _update(root: Path) -> None:
    """Have the computer know its new sources."""
    where = [] if root == Path("/") else ["-o", f"Dir={root}/"]
    done = subprocess.run(["apt-get", *where, "update"], env=os.environ | locks.UNATTENDED, stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    log.info("apt-get update: %s", done.returncode)
