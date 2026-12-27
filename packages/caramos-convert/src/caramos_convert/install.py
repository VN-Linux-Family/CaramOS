"""The stage `caramos` of a conversion: the files that are in the way move aside, accounts.json is written, the packages
come from the private cache, and all of it is taken back when they do not (design 4.6).

Every function here can be called again after a power cut. The journal says what is to do; what is done already shows on
the disk and in dpkg's status.
"""

from __future__ import annotations

import itertools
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
from .texts import FULL
from .view import CARAMOS, LEFTOVERS, MINT_LISTS, OUR_FILES, OWN, View, ViewError, without_credentials

log = logging.getLogger("caramos_convert")

# Which package brings each of OUR_FILES.
OWNERS = {
    Path("/etc/apt/sources.list.d/caramos-ppa.sources"): "caramos-ota",
    Path("/usr/share/keyrings/caramos-archive-keyring.gpg"): "caramos-ota",
    Path("/etc/apt/sources.list.d/fcitx5-lotus.list"): "caramos-settings-common",
    Path("/etc/apt/keyrings/fcitx5-lotus.gpg"): "caramos-settings-common",
}
# What moves right before the packages come. MINT is not in it: with the list of the older release a computer that runs
# 22.3 by now would get no more updates, and nobody would be told.
ASIDE = {OWN, CARAMOS, STATE}
# The states of dpkg in which a package has no files here.
GONE = ("config-files", "not-installed")
# A computer with one of these is a CaramOS, or half of one. Every other package of CaramOS a Mint can have by itself, as
# support.sh sees it too: the App Center, or what stays when somebody removes a CaramOS and nothing else (caramos-gtk-trim,
# caramos-artwork).
MAKES_CARAMOS = re.compile(r"caramos-(?:ota|branding|settings-.+|desktop-.+)")
# What CaramOS cannot be without, of the names in the journal. The panel of the Xfce edition is only recommended because no
# other server than CaramOS's PPA has it. Every other name is an app, and the computer is a CaramOS without it.
NO_APP = re.compile(r"caramos-.+|mint-meta-.+|xfce4-(?:caramos|docklike)-plugin")
# In the private cache: the names of the packages that begin() found.
BEFORE = "packages-before"
# Beside it: those that were not there and that the conversion brings, with END as the last line. Without that line the list
# was cut short.
TO_COME, END = "packages-to-come", "# end"
# Nothing is wrong with the app, and another try can help: another program installs something, the file is not in the cache,
# or the disk is full (FULL).
PASSING = re.compile(rf"{locks.HELD.pattern}|E: Could not get lock |lock was locked by another process"
                     rf"|E: Unable to fetch some archives|{FULL.pattern}")
# With each of these dpkg turns to a package: what follows is said by this one's scripts.
TURNS = re.compile(r"\(Reading database |Selecting previously |Preparing to unpack |Unpacking |Setting up |Removing |Purging "
                   r"|Processing triggers ")
# dpkg's line about a package behind the unfinished one of a script, which ended without a line break.
GLUED = re.compile(r"(?<=[^\n])(?=dpkg: error processing (?:archive|package) \S+ \(--[a-z-]+\):$)", re.MULTILINE)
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
                   names=names, upgrade=upgrade, moves=sources.plan(root, list(items.items())), accounts=accounts.names(root))
    # Not when the journal was lost: packages may have come since the first list.
    if not os.path.lexists(root / JOURNAL):
        there = [name for name in states if not _is_gone(states, name)]
        (view.work / BEFORE).write_text("\n".join(there), encoding="utf-8")
        planned = view.simulate([*view.ahead, *wanted(names, edition)], sizes=False)
        come = [name for name in planned.installs if name not in there]
        (view.work / TO_COME).write_text("\n".join([*come, END]), encoding="utf-8")
    # After a cut the stage goes on from the lists, the packages and the sources of the view.
    view.sync()
    write_journal(root, made)
    return made


def stage_caramos(view: View, journal: Journal, root: Path, progress: Callable[[int, int], None]) -> str:
    """Install the packages that the journal names. The caller holds locks.ota(). `progress` gets the percent of the
    install and 100; a second try begins in the middle (halves). The result:

    converted      the packages are there, but for the apps in journal.left_out. The journal stays, for the stage `finish`
    undone         the computer is no CaramOS and has its files back. The journal is gone. Packages that came with the
                   install stay (fcitx5, Lotus, vlc): to take packages away is the greater risk
    upgraded-only  the same on a computer that Mint's own upgrade has brought to 22.3, which it stays
    half           packages of CaramOS are there, but not all of them, or dpkg is in the middle of some package. The journal
                   stays: call this again
    """
    if not journal.names and not begin_again(view, journal, root):
        return "half"
    try:
        journal.stage = CARAMOS_STAGE
        write_journal(root, journal)
        sources.move(root, journal, ASIDE)
        accounts.write(root, journal.id, journal.accounts)
        if _install(view, journal, root, progress):
            return "converted" if _bring_again(view, journal, root) and _mark(view, journal.edition, root) else "half"
    except (OSError, ViewError):
        log.exception("the install stopped")
    return undo(view, journal, root)


def repair(view: View, root: Path, bar: Callable[[int], None] | None = None) -> bool:
    """Bring the packages in order after an install that failed or was cut, from the files that are in the cache. True when
    each one is there completely and has what it depends on. `bar` gets the percent of what dpkg has to finish: after a cut
    late in the install that takes minutes."""
    try:
        cut.point("before-repair", root)
        # Only what locks.dpkg itself says: a script that calls apt gets no lock either, each time.
        waiting = len(unclean(view.states())) if bar else 0
        held = locks.OURS in locks.dpkg(root, ["--configure", "-a"], bar=bar, packages=waiting).stderr
        cut.point("before-repair", root)
        # Who has waited for the lock in vain does not wait for it again.
        held = held or locks.HELD.search(why_not(view, [], "--fix-broken"))
        # apt does not count a package that dpkg itself asks for again as broken.
        broken = [name for name, (_, state) in view.states().items() if state in ("half-installed", "reinstreq")]
        if broken and not held:
            cut.point("before-repair", root)
            apt(view, broken, "--reinstall")
        return not unclean(view.states()) and not view.check()
    except (OSError, ViewError):
        log.exception("the repair stopped")
        return False


def unclean(states: dict[str, tuple[str, str]]) -> list[str]:
    """The packages that are neither there nor gone: dpkg stopped in the middle of them."""
    return [name for name, (_, state) in states.items() if state not in ("installed", *GONE)]


def is_app(name: str) -> bool:
    """Whether CaramOS only recommends this one of the names in the journal."""
    return not NO_APP.fullmatch(name)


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
    for field in ("id", "stage", "edition", "names", "upgrade", "moves", "accounts"):
        setattr(broken, field, getattr(again, field))
    return True


def _install(view: View, journal: Journal, root: Path, progress: Callable[[int, int], None]) -> bool:
    """All together twice at most, then without the apps that keep it from getting through. The repair after the last time is
    for the packages of Ubuntu and Mint that came: they stay."""
    names = wanted(journal.names, journal.edition)
    for again in (0, 1):
        why = _bring(view, names, root, *halves(progress, again))
        if not why:
            return True
        # At a start of the computer nobody can log in meanwhile: ten minutes once, and not for each try.
        if locks.HELD.search(why):
            return False
    return _without_broken_apps(view, journal, root)


def halves(progress: Callable[[int, int], None], again: int) -> list[Callable[[int], None]]:
    """The bar of an install and that of the repair behind it. After a cut the first install fails at once: the first half is
    the repair's then, and the second one of the next try, for the bar never goes back."""
    return [lambda percent: progress(50 + percent // 2 if again else percent, 100), lambda percent: progress(percent // 2, 100)]


def _bring(view: View, names: list[str], root: Path, bar: Callable[[int], None] | None = None,
           repair_bar: Callable[[int], None] | None = None) -> str:
    """Install these, with a repair when that fails. Empty when each one is there and dpkg is clean, else the reason."""
    cut.point("before-apt", root)
    why = why_not(view, names, bar=bar)
    cut.point("after-apt", root)
    if locks.HELD.search(why):
        # The repair would wait as long again.
        return why
    # apt also fails when a program of the person does after the install (DPkg::Post-Invoke), and does so each time.
    return why if why and not (repair(view, root, repair_bar) and _are_installed(view, names)) else ""


def _without_broken_apps(view: View, journal: Journal, root: Path) -> bool:
    """After all of them together did not come: first what CaramOS cannot be without, then each app by itself. One that
    cannot be installed goes from the names in the journal to `left_out`, so no later start tries it again. False when
    something else is wrong, when dpkg does not get clean, or when a later try can bring the app: that one stays in the
    names, and the others are not tried now."""
    apps = [name for name in journal.names if is_app(name)]
    needed = wanted([name for name in journal.names if name not in apps], journal.edition)
    if not apps or not _take_out_broken(view, needed, root):
        return False
    if not _are_installed(view, needed) and _bring(view, needed, root):
        return False
    for name in apps:
        why = "" if _are_installed(view, [name]) else _bring(view, [name], root)
        if not why:
            continue
        if locks.HELD.search(why) or not _take_out_broken(view, needed, root) or PASSING.search(why):
            return False
        log.warning("%s is left out: %s", name, why)
        journal.names = [other for other in journal.names if other != name]
        journal.left_out[name] = why
        write_journal(root, journal)
    return True


def _take_out_broken(view: View, needed: list[str], root: Path) -> bool:
    """Remove the packages in the middle of which dpkg stopped, when they came with this conversion and CaramOS can be there
    without them. All of them or none: what the person had before, or has installed since, is not ours to remove. Whether
    dpkg is clean then."""
    broken = unclean(view.states())
    if broken:
        came = _names_to_come(view) - (_names_before(view) or set())
        others = [name for name in broken if name not in came]
        if others:
            log.error("not taken out, because they did not come with CaramOS, or nobody knows: %s", " ".join(others))
            return False
        planned = view.simulate([*needed, *(f"{name}-" for name in broken)], sizes=False, options=["--fix-broken"])
        if planned.error or not set(planned.removals) <= set(broken):
            log.error("CaramOS cannot be without %s: %s", " ".join(broken), planned.error or " ".join(planned.removals))
            return False
        log.info("these packages stopped in the middle and are taken out: %s", " ".join(broken))
        cut.point("before-removal", root)
        # Not with --purge: a package that was removed before the conversion can have left settings of the person.
        locks.dpkg(root, ["--force-remove-reinstreq", "--remove", *broken])
    return not unclean(view.states()) and not view.check()


def _are_installed(view: View, names: list[str]) -> bool:
    states = view.states()
    return all(states.get(name, ("", ""))[1] == "installed" for name in names)


def apt(view: View, names: list[str], *options: str, bar: Callable[[int], None] | None = None) -> bool:
    """why_not(), for those who need no reason."""
    return not why_not(view, names, *options, bar=bar)


def why_not(view: View, names: list[str], *options: str, bar: Callable[[int], None] | None = None) -> str:
    """Install from the cache: empty, or in one line why it failed. Only what Mint's own upgrade takes away may go
    (view.allowed_removals): the person agreed to no other removal. apt knows "nothing" and "whatever it takes", so for some
    it is asked first."""
    command = view.install_command(names)
    if view.allowed_removals:
        planned = view.simulate(names, options=options, sizes=False)
        others = sorted(set(planned.removals) - set(view.allowed_removals))
        if planned.error or others:
            why = planned.error or f"it would remove {' '.join(others)}"
            log.error("apt is not called: %s", why)
            return " ".join(why.split())
    else:
        command.append("--no-remove")
    result = locks.run([*command, *options], view.environment() | locks.UNATTENDED, bar, together=True)
    return _reason(result.stdout) if result.returncode else ""


def _reason(said: str) -> str:
    """The first thing that went wrong, but before that what passes. dpkg names the package in one line and the reason in the
    next one, and of a script it only says that it failed: the script itself has said "No space left on device".

    A line counts as passing only when it is apt's or dpkg's own, or of the package that failed. Every program that a script
    or the person's settings of apt start can say the same, and an apt in there gets no lock at any try."""
    lines = [line.strip() for line in GLUED.sub("\n", said).splitlines()]
    passing, after, errors = [], [], []
    # The lines since dpkg has turned to this package. apt's own trouble with a lock or a file comes before the first one.
    block: list[str] = []
    begun = any(line.startswith("E: Problem executing scripts ") for line in lines)
    for line, following in itertools.zip_longest(lines, lines[1:], fillvalue=""):
        if TURNS.match(line):
            begun, block = True, []
        elif line.startswith("dpkg: error processing "):
            passing += filter(FULL.search, [*block, following])
            after.append(following)
            begun, block = True, []
        else:
            block.append(line)
            if line.startswith(("E: ", "dpkg: ")):
                passing += filter(FULL.search, [line, following])
                passing += [line] if not begun and PASSING.search(line) else []
            if line.startswith("E: ") and not PASSING.search(line):
                errors.append(line)
    # Never empty, which would mean that all is well.
    return without_credentials(next(filter(None, [*passing, *after, *errors, "apt does not say why"])))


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
    """At the end, whatever way the packages came: also what else the desktop package needs, the Vietnamese typing above
    all. Whoever removes an app of Mint removes mint-meta-<edition> with it, and so the desktop package."""
    cut.point("marked-manual", root)
    needs = [name for name in view.needs(f"caramos-desktop-{edition}") if name != f"mint-meta-{edition}"]
    command = ["apt-mark", "-c", str(view.work / "apt.conf"), "manual", *dict.fromkeys([*_by_name(edition), *needs])]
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
    before = _names_before(view)
    if before is None:
        return
    came = sorted(name for name in states if name not in before and not _is_gone(states, name))
    log.info("these packages came and stay: %s", " ".join(came) or "none")


def _names_before(view: View) -> set[str] | None:
    """The packages that begin() found. None when that list is gone."""
    try:
        return set((view.work / BEFORE).read_text(encoding="utf-8").split())
    except (OSError, ValueError) as error:
        log.warning("nobody knows which packages came: %s", error)
        return None


def _names_to_come(view: View) -> set[str]:
    """The packages that this conversion brings. Empty when that list is gone or damaged, as after a power cut."""
    try:
        *names, end = (view.work / TO_COME).read_text(encoding="utf-8").split("\n")
    except (OSError, ValueError):
        return set()
    return set(names) if end == END else set()


def _is_gone(states: dict[str, tuple[str, str]], name: str) -> bool:
    return name not in states or states[name][1] in GONE


def _there(root: Path, path: Path) -> bool:
    return os.path.lexists(root / path.relative_to("/"))
