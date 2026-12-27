"""The stage `mint`: a Linux Mint 22, 22.1 or 22.2 goes to 22.3 before CaramOS's packages come (design 4.6).

The steps, their order and the choice of the packages are Mint's own, read on 23/12/2026 in
/usr/lib/linuxmint/mintUpdate/rel_upgrade_root.py of mintupdate 7.1.4.1, the version that all four releases get. What comes
and what goes is in Mint's package mint-upgrade-info. The program itself cannot do it here: it needs a window and a
daemon of its own, reads the network in the middle, and says nothing when a step fails. What is different:

- every package is there before the first change, and every step can be done again after a power cut;
- Mint's old lists move aside instead of being deleted or written over;
- what Mint's upgrade takes away is said before the yes, and nothing else goes. A package of Mint's list `removals` that a
  program of the person needs stays;
- an addition of Mint's that would take away a program of the person, or that cannot come, is left out;
- the packages that make a 22.3 (NEEDED) are named also when the person holds them. Mint's program would leave them out and
  end between two releases. Here the checks say so before anything changes.

After an error the lists go back as long as no package has changed; only undo() here puts Mint's lists back. Later there is
no way back: with the list of an older release this computer would get no more updates, and apt would report no error.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from . import cut, install, locks, sources, support
from .journal import CARAMOS_STAGE, STATE, Journal, replace_file, sync_folder, temporary
from .journal import write as write_journal
from .offer import MINT
from .view import MINT_LISTS, View, ViewError, package_environment, without_credentials

log = logging.getLogger("caramos_convert")

CODENAME = "zena"
# The releases before it, all of which can be converted. Data that leads to one of them is older than 22.3, and so is data
# without a folder for one of them, until a later Mint leaves that folder out: look at _plan() when CODENAME changes.
BEFORE = ("wilma", "xia", "zara")
DATA = "mint-upgrade-info"
NEEDED = ("base-files", "mint-info-cinnamon", "mint-info-xfce", "cinnamon")
# What CaramOS's settings for Cinnamon are made for.
CINNAMON = (6, 6)
GRUB = (Path("/usr/sbin/update-grub"), Path("/usr/share/ubuntu-system-adjustments/systemd/adjust-grub-title"))
# -I leaves the folder of this package out of the path, and in a checkout it is in no other one.
LISTING = """\
import sys
sys.path.insert(0, sys.argv[1])
from caramos_convert.mint_upgrade import main
main(sys.argv[2:])
"""


class MintUpgradeError(Exception):
    """`code` is a problem before the yes, `mint-target` or `mint-mirror`, and later the result: `undone`, `upgraded-only`,
    `half`."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class MintUpgrade:
    """The plan, which goes into the journal: once the upgrade has begun, nobody could make it again. `sources` is the text
    of Mint's new list, `removals` what is here of Mint's list of that name. `replaced` are older parts of the packages
    that come (libcscreensaver0), which cannot stay beside the new ones: Mint's upgrade takes them without naming them.
    `before` stands for every package as it was."""

    codename: str
    sources: str
    upgrades: tuple[str, ...] = ()
    additions: tuple[str, ...] = ()
    removals: tuple[str, ...] = ()
    replaced: tuple[str, ...] = ()
    before: str = ""

    @property
    def names(self) -> list[str]:
        """What comes, for apt."""
        return [*self.upgrades, *self.additions]

    @property
    def arguments(self) -> list[str]:
        """Everything in one question to apt."""
        return [*self.names, *_without(self.removals)]

    def record(self) -> dict:
        """As it comes out of the journal."""
        return json.loads(json.dumps(asdict(self)))

    @classmethod
    def of(cls, record: dict) -> MintUpgrade:
        return cls(**{name: tuple(value) if isinstance(value, list) else value for name, value in record.items()})


def use(view: View, upgrade: MintUpgrade | None) -> None:
    """The view of a computer on which this upgrade is still to come, or none is. prepare() reads it."""
    view.upgrade = upgrade
    view.allowed_removals = (*upgrade.removals, *upgrade.replaced) if upgrade else ()


# -- before the yes -----------------------------------------------------------------------------------------------------
def plan(view: View, codename: str) -> MintUpgrade:
    """What Mint's upgrade does with this computer. The view, which knows the computer's own sources, has read Mint's new
    ones afterwards (view.updated) and has the plan, or none after an error: half a plan would pass for a whole one.

    mint-mirror  Mint's data is older than 22.3. It comes from the mirror of this computer, and another one can have it
    mint-target  the data leads to a release after 22.3
    ViewError    the data does not come, or apt finds no way"""
    try:
        return _plan(view, codename)
    except BaseException:
        use(view, None)
        raise


def _plan(view: View, codename: str) -> MintUpgrade:
    folder = view.unpack(DATA) / "usr/share" / DATA / codename
    info, new_list = _read(folder / "info"), _read(folder / MINT_LISTS[0].name)
    target = re.search(r"^\s*target_codename\s*=\s*(\S+)", info, re.MULTILINE)
    if not new_list or target is None or target[1] != CODENAME:
        log.error("%s leads from %s to %s", DATA, codename, target[1] if target else "nowhere")
        # Without a folder it is from the time before this computer's release.
        raise MintUpgradeError("mint-mirror" if not folder.is_dir() or target and target[1] in BEFORE else "mint-target")
    use(view, MintUpgrade(codename, new_list))
    view.prepare(release=view.release)
    view.update()
    _log_old_sources(view, codename)
    found = _ask_apt(view, _names(folder / "blacklist"))
    # One that the person holds is to stay.
    states = view.states()
    here = [name for name in _names(folder / "removals") if states.get(name) == ("install", "installed")]
    upgrades = found["upgrades"]
    additions = _bearable(view, upgrades, _names(folder / "additions"), {*here, *found["replaced"]})
    removals = _harmless(view, [*upgrades, *additions], here, found["replaced"])
    made = MintUpgrade(codename, new_list, tuple(upgrades), tuple(additions), tuple(removals), tuple(found["replaced"]),
                       _fingerprint(view))
    use(view, made)
    return made


def again(view: View, broken: Journal, root: Path) -> None:
    """Make the plan anew, and with it the journal, for a computer whose journal cannot be read and which is below 22.3 or
    had this stage begun. Mint's lists may be aside by now, which only that journal knew: without one of them nobody finds
    Mint's data. The older release is the one of that list: the repair below can already make a 22.3 of a computer whose
    other packages are still old. The view is ready to fetch afterwards. ViewError or MintUpgradeError when there is no new
    journal: then nothing can go on.

    This plan never leads to `undone` (`before` is empty): packages can have changed before it, and the list that is in
    place now can be Mint's new one."""
    ours = _place(root, MINT_LISTS[0])
    aside = sorted((root / STATE / sources.ASIDE / sources.FOLDERS[sources.MINT]).glob(f"{ours.name}*"))
    if not ours.exists() and aside:
        replace_file(ours, _read(aside[0]), folder=None)
    view.prepare(release=view.release)
    view.update()
    before = [name for name in BEFORE if re.search(rf"\b{name}\b", sources.older_mint(root))]
    codename = before[0] if before else support.release(root)[1]
    install.repair(view, root)
    use(view, replace(plan(view, codename), before=""))
    if not install.renew(view, broken, root):
        use(view, None)
        raise ViewError("no new journal")


def fetch(view: View, names: list[str], progress: Callable[[int, int], None]) -> None:
    """Download CaramOS's packages and those of an upgrade that is still to come. Then once more what that one needs by
    itself: it runs when none of CaramOS's packages is there yet to stand for something it can choose."""
    view.fetch([*view.ahead, *names], progress)
    if view.upgrade:
        view.fetch(view.ahead, progress)


def leads_to_target(view: View) -> bool:
    """Whether the sources of the view make a 22.3 of this computer. Not those of a mirror that is behind, or of a Mint that
    has moved on since its data was written."""
    return f"mint{MINT}." in view.candidates(["base-files"]).get("base-files", {}).get("Version", "")


def _log_old_sources(view: View, codename: str) -> None:
    """Mint's upgrade changes its own list and no other file, so a second one with Mint's repository keeps the old release.
    That does no harm here, and whoever helps this person later should find it."""
    for path in sorted(view.sources.iterdir()):
        if path.name != MINT_LISTS[0].name and re.search(rf"^[^#\n]*\b{codename}\b", _read(path), re.MULTILINE):
            log.warning("%s still names %s, also after the upgrade", path.name, codename)


def _bearable(view: View, upgrades: list[str], names: list[str], may_go: set[str]) -> list[str]:
    """Those of Mint's additions that come without taking away a program that is on no list: power-profiles-daemon
    conflicts with tlp. They are extras and do not make a 22.3."""
    def goes(some: list[str]) -> bool:
        simulation = view.simulate([*upgrades, *some], sizes=False)
        return not simulation.error and set(simulation.removals) <= may_go

    if not names or goes(names):
        return names
    # What goes because of the upgrades is not their doing. The checks tell the person.
    ground = view.simulate(upgrades, sizes=False)
    if ground.error:
        return names
    may_go = {*may_go, *ground.removals}
    return _one_by_one(names, goes, "is left out: it cannot come, or another program would have to go")


def _one_by_one(names: list[str], goes: Callable[[list[str]], bool], otherwise: str) -> list[str]:
    kept: list[str] = []
    for name in names:
        if goes([*kept, name]):
            kept.append(name)
        else:
            log.warning("%s %s", name, otherwise)
    return kept


def _harmless(view: View, coming: list[str], names: list[str], replaced: list[str]) -> list[str]:
    """Those of Mint's list that can go without a program that is on no list."""
    def goes(some: list[str]) -> bool:
        simulation = view.simulate([*coming, *_without(some)], sizes=False)
        return not simulation.error and set(simulation.removals) <= {*names, *replaced}

    if not names or goes(names):
        return names
    return _one_by_one(names, goes, "stays: another program needs it")


def _ask_apt(view: View, blacklist: list[str]) -> dict[str, list[str]]:
    """main() in a process of its own: an apt cache keeps the settings with which its process began."""
    files = [str(view.work / name) for name in ("apt.conf", "look.conf")]
    command = [sys.executable, "-IBc", LISTING, str(Path(__file__).resolve().parents[1]), " ".join(blacklist), *files]
    done = subprocess.run(command, env=view.environment(), stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          errors="replace", check=False)
    if done.returncode != 0:
        said = without_credentials(done.stderr.strip()) or f"python3: {done.returncode}"
        log.error("the list of Mint's upgrade: %s", said)
        raise ViewError(said.splitlines()[-1])
    found = json.loads(done.stdout)
    log.info("Mint's upgrade: %s", found)
    return found


def main(argv: list[str]) -> None:
    """Print which packages Mint's upgrade brings, as its program chooses them, and which older parts of them go."""
    import apt
    import apt_pkg

    blacklist, *files = argv
    for file in files:
        apt_pkg.read_config_file(apt_pkg.config, file)
    cache = apt.Cache()
    cache.upgrade(True)
    changes = cache.get_changes()
    coming = [pkg for pkg in changes if pkg.is_installed and pkg.marked_upgrade and _is_mints(pkg, blacklist.split())]
    names = {pkg.name for pkg in coming}
    # apt leaves out what is held.
    coming += [cache[name] for name in NEEDED
               if name not in names and name in cache and cache[name].is_upgradable and _is_mints(cache[name], [])]
    parts = {pkg.installed.source_name for pkg in coming}
    gone = [pkg.name for pkg in changes if pkg.marked_delete and pkg.installed.source_name in parts]
    print(json.dumps({"upgrades": [pkg.name for pkg in coming], "replaced": gone}))


def _is_mints(pkg: object, blacklist: list[str]) -> bool:
    """The filter of Mint's program. romeo is Mint's place for packages that are still being tested."""
    new = pkg.candidate
    return (
        new.source_name not in blacklist
        and new.version != pkg.installed.version
        and pkg.name != "linux-kernel-generic"
        and any(origin.origin == "linuxmint" and origin.component != "romeo" for origin in new.origins)
    )


# -- the stage ----------------------------------------------------------------------------------------------------------
def run(upgrade: MintUpgrade, view: View, journal: Journal, root: Path, progress: Callable[[int, int], None]) -> None:
    """Bring the computer to 22.3 with what is in the cache, whatever an earlier try has done of it. Afterwards the journal
    has the stage `caramos`, and its packages can come. MintUpgradeError otherwise:

    undone         no package has changed. The lists are back, and the journal is gone
    upgraded-only  this is a plain Linux Mint 22.3 now. The journal is gone
    half           between the two. The journal stays: call this again
    """
    use(view, upgrade)
    try:
        sources.move(root, journal, {sources.MINT})
        cut.point("before-upgrade", root)
        replace_file(_place(root, MINT_LISTS[0]), upgrade.sources, folder=None)
        there = _bring(upgrade.names, view, root, lambda percent, whole: progress(percent * 9 // 10, whole))
        if there:
            _bring_again(upgrade.names, view, root)
        if there and _is_target(view, root):
            _remove(upgrade.removals, view, root)
            _title(root)
            progress(100, 100)
            journal.stage = CARAMOS_STAGE
            write_journal(root, journal)
            cut.point("stage-caramos", root)
            use(view, None)
            simulation = view.simulate(journal.names, sizes=False)
            if not simulation.error and not simulation.removals:
                return
            log.error("CaramOS cannot come: %s", simulation.error or f"{' '.join(simulation.removals)} would have to go")
    except (OSError, ViewError):
        log.exception("Mint's upgrade stopped")
        there = False
    raise MintUpgradeError(_end(upgrade, view, journal, root, there))


def _bring(names: list[str], view: View, root: Path, progress: Callable[[int, int], None]) -> bool:
    """Twice at most, with a repair after each. Whether every package is there in its new version."""
    for again in (0, 1):
        bar, repair_bar = install.halves(progress, again)
        cut.point("before-upgrade", root)
        done = install.apt(view, names, bar=bar)
        cut.point("after-upgrade", root)
        # apt also fails when a program of the person does after the install.
        if done or install.repair(view, root, repair_bar) and _nothing_left(view, names):
            return True
    return False


def _bring_again(names: list[str], view: View, root: Path) -> None:
    """The packages with a configuration file whose checksum dpkg has not noted, because of a power cut right before. It
    never does so later: the file would count as changed by the person, and stay as it is at every upgrade to come."""
    again = view.without_checksum(names)
    if not again:
        return
    cut.point("before-upgrade", root)
    if not install.apt(view, again, "--reinstall"):
        install.repair(view, root)


def _nothing_left(view: View, names: list[str]) -> bool:
    simulation = view.simulate(names, sizes=False)
    return not (simulation.error or simulation.installs or simulation.upgrades)


def _is_target(view: View, root: Path) -> bool:
    """What support.sh says, and not only the packages: whoever has changed /etc/linuxmint/info keeps it."""
    # dpkg still has a version of one that was removed and not purged.
    here = view.states().get("cinnamon", ("", ""))[1] == "installed"
    found, cinnamon = support.release(root), view.versions().get("cinnamon", "") if here else ""
    number = re.match(r"(?:\d+:)?(\d+)\.(\d+)", cinnamon)
    if found == (MINT, CODENAME) and (number is None or (int(number[1]), int(number[2])) >= CINNAMON):
        return True
    log.error("this is Linux Mint %s with Cinnamon %s", " ".join(found), cinnamon or "missing")
    return False


def _remove(removals: Sequence[str], view: View, root: Path) -> None:
    """What Mint's upgrade takes away. One that does not go is no reason to stop."""
    states = view.states()
    names = [name for name in removals if states.get(name, ("", ""))[1] == "installed"]
    cut.point("after-upgrade", root)
    if names and not install.apt(view, _without(names)):
        install.repair(view, root)
    cut.point("after-removals", root)


def _title(root: Path) -> None:
    """The boot menu names the release. Mint's program does the same at its end."""
    for program in GRUB:
        if _place(root, program).exists():
            try:
                locks.run([str(_place(root, program))], package_environment(root))
            except OSError as error:
                log.warning("%s: %s", program, error)


def _end(upgrade: MintUpgrade, view: View, journal: Journal, root: Path, there: bool) -> str:
    """The code of a stage that did not get through. `there`: every package of the upgrade is."""
    if there:
        return install.undo(view, journal, root)
    try:
        if _fingerprint(view) != upgrade.before:
            return "half"
        undo(upgrade, journal, root)
    except (OSError, ViewError):
        log.exception("the way back stopped")
        return "half"
    return "undone"


def undo(upgrade: MintUpgrade, journal: Journal, root: Path) -> None:
    """Give a computer whose packages have not changed its lists back."""
    ours = _place(root, MINT_LISTS[0])
    cut.point("put-back", root)
    # Of a write that found no room.
    temporary(ours).unlink(missing_ok=True)
    if _read(ours) == upgrade.sources:
        cut.point("put-back", root)
        ours.unlink()
        sync_folder(ours.parent)
    install.take_back(root, journal, {sources.MINT})


def _fingerprint(view: View) -> str:
    states = view.states()
    packages = sorted((name, version, *states.get(name, ())) for name, version in view.versions().items())
    return hashlib.sha256(json.dumps(packages).encode()).hexdigest()


def _without(names: Sequence[str]) -> list[str]:
    """As apt-get install takes them for packages to remove."""
    return [f"{name}-" for name in names]


def _place(root: Path, path: Path) -> Path:
    return root / path.relative_to("/")


def _read(path: Path) -> str:
    """Empty when there is none."""
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def _names(path: Path) -> list[str]:
    """A list of Mint's: a name on each line."""
    lines = [line.strip() for line in _read(path).splitlines()]
    return [line for line in lines if line and not line.startswith("#")]
