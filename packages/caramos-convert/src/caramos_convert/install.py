"""The stage `caramos` of a conversion: the files that are in the way move aside, accounts.json is written, the packages
come from the private cache, and all of it is taken back when they do not (design 4.6).

Every function here can be called again after a power cut. The journal says what is to do; what is done already shows on
the disk and in dpkg's status.
"""

from __future__ import annotations

import logging
import os
import re
import uuid
from collections.abc import Callable
from pathlib import Path

from . import accounts, cut, locks, sources, support
from .journal import CARAMOS_STAGE, EDITIONS, JOURNAL, MINT_STAGE, Journal
from .journal import STATE as FOLDER
from .journal import remove as remove_journal
from .journal import write as write_journal
from .offer import MINT as MINT_RELEASE
from .offer import packages
from .sources import MINT, STATE
from .view import CARAMOS, MINT_LISTS, OUR_FILES, OWN, View, ViewError

log = logging.getLogger("caramos_convert")

# Which package brings each of OUR_FILES.
OWNERS = {
    Path("/etc/apt/sources.list.d/caramos-ppa.sources"): "caramos-ota",
    Path("/usr/share/keyrings/caramos-archive-keyring.gpg"): "caramos-ota",
    Path("/etc/apt/sources.list.d/fcitx5-lotus.list"): "caramos-settings-common",
    Path("/etc/apt/keyrings/fcitx5-lotus.gpg"): "caramos-settings-common",
}
# With one of them there the new caramos-ota does not seed its ledger, and refuses every later update or runs the
# migrations of 1.x over the packages.
LEFTOVERS = (Path("/etc/caramos-release"), Path("/var/lib/caramos-ota/migrations.json"))
# What moves right before the packages come. MINT is not in it: with the list of the older release a computer that runs
# 22.3 by now would get no more updates, and nobody would be told.
ASIDE = {OWN, CARAMOS, STATE}
# The states of dpkg in which a package has no files here.
GONE = ("config-files", "not-installed")
# A computer with one of these is a CaramOS, or half of one. Every other package of CaramOS a Mint can have by itself, as
# support.sh sees it too: the App Center, or what stays when somebody removes a CaramOS and nothing else (caramos-gtk-trim,
# caramos-artwork).
MAKES_CARAMOS = re.compile(r"caramos-(?:ota|branding|settings-.+|desktop-.+)")
# In the private cache: the names of the packages that begin() found, for the log.
BEFORE = "packages-before"
# What `dpkg --verify` says of a file with other bytes: `??5?????? c /etc/x`. The letter stands for a configuration file.
OTHER_BYTES = re.compile(r"^\S{9} +(?:[a-z] )?(/\S+)", re.MULTILINE)


def begin(view: View, names: list[str], edition: str, root: Path, upgrade: dict | None = None) -> Journal:
    """Write the first journal, with the whole list of the files that move. Nothing else changes yet. `upgrade` is the plan
    of Mint's own upgrade, for a computer below 22.3. ViewError, before anything is written, when a file has other sources
    too and cannot move."""
    states = view.states()
    items: dict[Path, str] = {}
    for aside in view.prepare(release=view.release):
        if aside.line is not None:
            raise ViewError(f"{aside.path}:{aside.line}")
        # After a journal that was lost: the package has brought this file, or keeps the one that is there.
        if aside.path not in OWNERS or _is_gone(states, OWNERS[aside.path]):
            items[aside.path] = aside.kind
    if _is_gone(states, "caramos-ota"):
        items |= {path: STATE for path in LEFTOVERS if _there(root, path)}
    if upgrade is not None:
        items |= {path: MINT for path in MINT_LISTS if _there(root, path)}
    made = Journal(id=str(uuid.uuid4()), stage=CARAMOS_STAGE if upgrade is None else MINT_STAGE, edition=edition,
                   names=names, upgrade=upgrade, moves=sources.plan(root, list(items.items())))
    # Not when the journal was lost: packages may have come since the first list.
    if not os.path.lexists(root / JOURNAL):
        there = [name for name in states if not _is_gone(states, name)]
        (view.work / BEFORE).write_text("\n".join(there), encoding="utf-8")
    # After a cut the stage goes on from the lists, the packages and the sources of the view.
    view.sync()
    write_journal(root, made)
    return made


def stage_caramos(view: View, journal: Journal, root: Path, progress: Callable[[int, int], None]) -> str:
    """Install the packages that the journal names. The caller holds locks.ota(). `progress` gets the percent of the
    install and 100; a second try begins at 0 again. The result:

    converted      the packages are there. The journal stays, for the stage `finish`
    undone         the computer is no CaramOS and has its files back. The journal is gone. Packages that came with the
                   install stay (fcitx5, Lotus, vlc): to take packages away is the greater risk
    upgraded-only  the same on a computer that Mint's own upgrade has brought to 22.3, which it stays
    half           packages of CaramOS are there, but not everything. The journal stays: call this again
    """
    if not journal.names and not begin_again(view, journal, root):
        return "half"
    try:
        journal.stage = CARAMOS_STAGE
        write_journal(root, journal)
        sources.move(root, journal, ASIDE)
        accounts.write(root, journal.id)
        if _install(view, journal, root, progress):
            return "converted" if _bring_again(view, journal, root) and _mark(view, journal.edition, root) else "half"
    except (OSError, ViewError):
        log.exception("the install stopped")
    return undo(view, journal, root)


def repair(view: View, root: Path) -> bool:
    """Bring the packages in order after an install that failed or was cut, from the files that are in the cache. True when
    each one is there completely and has what it depends on."""
    try:
        cut.point("before-repair", root)
        locks.dpkg(root, ["--configure", "-a"])
        cut.point("before-repair", root)
        apt(view, [], "--fix-broken")
        # apt does not count a package that dpkg itself asks for again as broken.
        broken = [name for name, (_, state) in view.states().items() if state in ("half-installed", "reinstreq")]
        if broken:
            cut.point("before-repair", root)
            apt(view, broken, "--reinstall")
        states = view.states()
    except (OSError, ViewError):
        log.exception("the repair stopped")
        return False
    return all(state in ("installed", *GONE) for _, state in states.values()) and not view.check()


def wanted(names: list[str], edition: str) -> list[str]:
    """What apt gets by name, for the download as for the install: what only one of them asks for would not be in the cache.
    apt marks these as "manual" at once. _mark() comes too late for a computer that stays half: there an autoremove, which
    caramos-ota runs by itself, would take CaramOS's own away."""
    return [*names, *_by_name(edition)]


def changed_files(root: Path) -> list[str]:
    """Which of the four files of our sources are gone or have other bytes than in the package. Not compared with the
    copies in apt/ of this package, which can be older."""
    where = [] if root == Path("/") else [f"--root={root}"]
    said = locks.run(["dpkg", *where, "--verify", *sorted(set(OWNERS.values()))], os.environ | {"LC_ALL": "C.UTF-8"}).stdout
    changed = set(OTHER_BYTES.findall(said))
    # It says so of one that is gone too, but not when the package does not have the file any more.
    return [str(path) for path in OWNERS if str(path) in changed or not _there(root, path)]


def begin_again(view: View, broken: Journal, root: Path) -> bool:
    """renew(), for the stage `caramos`. Not on a computer below 22.3, whatever plan the view has, and not on one with the
    list of an older Mint aside, which can say 22.3 and have old packages: both go through the stage `mint` first, for
    which mint_upgrade.again() makes the journal."""
    release = support.release(root)[0]
    if release != MINT_RELEASE or sources.older_mint(root):
        log.error("this is a Linux Mint %s, on which CaramOS's packages cannot come", release)
        return False
    return renew(view, broken, root)


def renew(view: View, broken: Journal, root: Path) -> bool:
    """Make a journal of one that could not be read, in place, with the upgrade that the view has. Its files moved aside
    stay where they are: only that journal knew their old places."""
    repair(view, root)
    try:
        states = view.states()
        # Not /etc/linuxmint/info: it can be CaramOS's by now. dpkg lets only one of these packages in.
        edition = next((name for name in EDITIONS if not _is_gone(states, f"mint-info-{name}")), "")
        if not edition:
            log.error("no edition of Linux Mint that can be converted")
            return False
        upgrade = view.upgrade.record() if view.upgrade else None
        again = begin(view, packages(view, edition)[0], edition, root, upgrade)
    except (OSError, ViewError):
        log.exception("no new journal")
        return False
    for field in ("id", "stage", "edition", "names", "upgrade", "moves"):
        setattr(broken, field, getattr(again, field))
    return True


def _install(view: View, journal: Journal, root: Path, progress: Callable[[int, int], None]) -> bool:
    """Twice at most. The repair after the second time is for the packages of Ubuntu and Mint that came: they stay."""
    names = wanted(journal.names, journal.edition)
    for _ in range(2):
        cut.point("before-apt", root)
        done = apt(view, names, bar=lambda percent: progress(percent, 100))
        cut.point("after-apt", root)
        if done:
            return True
        if repair(view, root):
            # apt also fails when a program of the person does after the install (DPkg::Post-Invoke), and does so each time.
            states = view.states()
            if all(states.get(name, ("", ""))[1] == "installed" for name in names):
                return True
    return False


def apt(view: View, names: list[str], *options: str, bar: Callable[[int], None] | None = None) -> bool:
    """Install from the cache. Only what Mint's own upgrade takes away may go (view.allowed_removals): the person agreed to
    no other removal. apt knows "nothing" and "whatever it takes", so for some it is asked first."""
    command = view.install_command(names)
    if view.allowed_removals:
        planned = view.simulate(names, options=options, sizes=False)
        others = sorted(set(planned.removals) - set(view.allowed_removals))
        if planned.error or others:
            log.error("apt is not called: %s", planned.error or f"it would remove {' '.join(others)}")
            return False
    else:
        command.append("--no-remove")
    return locks.run([*command, *options], view.environment() | locks.UNATTENDED, bar).returncode == 0


def _bring_again(view: View, journal: Journal, root: Path) -> bool:
    """The packages that need a second time, although dpkg has them as installed:

    - One of the four files of our sources is not there, or not as it came. dpkg remembers the file of a package that was
      removed and not purged, and takes the empty place for the wish of the person.
    - A power cut came right after dpkg had put a configuration file in its place, and before it had noted the checksum.
      It never does so later. The file counts as changed by the person from then on, and no update would reach it.

    A file that a person has really changed stays as it is."""
    owners = {OWNERS[Path(path)] for path in changed_files(root)}
    owners |= set(view.without_checksum([f"caramos-desktop-{journal.edition}", *_by_name(journal.edition)]))
    if not owners:
        return True
    cut.point("before-reinstall", root)
    if not apt(view, sorted(owners), "--reinstall", "-o", "DPkg::Options::=--force-confmiss") and not repair(view, root):
        return False
    missing = [str(path) for path in OUR_FILES if not _there(root, path)]
    if missing:
        log.error("still not there: %s", ", ".join(missing))
    return not missing


def _by_name(edition: str) -> list[str]:
    """CaramOS's packages that stay when the desktop package goes one day, as if the person had installed each by name."""
    return ["caramos-settings-common", f"caramos-settings-{edition}", "caramos-branding", "caramos-ota"]


def _mark(view: View, edition: str, root: Path) -> bool:
    """At the end, whatever way the packages came."""
    cut.point("marked-manual", root)
    command = ["apt-mark", "-c", str(view.work / "apt.conf"), "manual", *_by_name(edition)]
    return locks.run(command, view.environment()).returncode == 0


def undo(view: View, journal: Journal, root: Path) -> str:
    """Take the stage back, unless a package of CaramOS is there: then the sources that it brought have to stay. The
    result."""
    try:
        states = view.states()
        if any(MAKES_CARAMOS.fullmatch(name) and not _is_gone(states, name) for name in states):
            return "half"
        _log_what_stays(view, states)
        take_back(root, journal, ASIDE)
    except (OSError, ViewError):
        log.exception("the way back stopped")
        return "half"
    return "undone" if journal.upgrade is None else "upgraded-only"


def take_back(root: Path, journal: Journal, kinds: set[str]) -> None:
    """The files of these kinds go back to their places, and everything goes that is ours, the journal last."""
    sources.put_back(root, journal, kinds)
    cut.point("put-back", root)
    accounts.remove(root, journal.id)
    cut.point("put-back", root)
    locks.remove_ota(root)
    cut.point("put-back", root)
    remove_journal(root)
    if not os.listdir(root / FOLDER):
        (root / FOLDER).rmdir()


def _log_what_stays(view: View, states: dict[str, tuple[str, str]]) -> None:
    """The packages that came since begin()."""
    try:
        before = (view.work / BEFORE).read_text(encoding="utf-8").split()
    except (OSError, ValueError) as error:
        log.warning("nobody knows which packages came: %s", error)
        return
    came = sorted(name for name in states if name not in before and not _is_gone(states, name))
    log.info("these packages came and stay: %s", " ".join(came) or "none")


def _is_gone(states: dict[str, tuple[str, str]], name: str) -> bool:
    return name not in states or states[name][1] in GONE


def _there(root: Path, path: Path) -> bool:
    return os.path.lexists(root / path.relative_to("/"))
