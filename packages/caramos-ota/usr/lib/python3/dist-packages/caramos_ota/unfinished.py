"""What a power cut or a killed dpkg left unfinished in the CaramOS packages is repaired first (design 4.1.3).

A cut while dpkg unpacks leaves that package half-installed ("iHR" in dpkg-query's ${db:Status-Abbrev}), its files a
mix of two versions. The packages of caramos-desktop depend on each other with (= version) and are unpacked in one dpkg
run, so a cut also leaves some of them new and some old; the same holds for the other sets of the PPA (fcitx5 with its
modules and libraries, Veyon in a school lab). apt then refuses every install, caramos-ota's own update included, and
`dpkg --configure -a` does nothing for a package that needs to be reinstalled. For a cut between two packages of a set
not even `dpkg --audit` says anything: only `apt-get check` sees it.

repair() runs at the start of a check, first with the files apt already has (no network is needed: after a power cut
they are still in /var/cache/apt/archives), and again in the new caramos-ota once it has updated itself, whose list of
versions counts. It may
- install, reinstall and upgrade packages of the PPA up to the version that the installed caramos-ota lists, with
  `apt-get --fix-broken install`, and bring in from Ubuntu or Mint what that needs, when `apt-get check` names no broken
  package but CaramOS's. While a handover has begun it brings in what any broken package needs;
- reinstall a package of the PPA that dpkg left half-installed while the dependencies are whole;
- reinstall the App Center from its signed release (app_center.py), with dpkg alone, which works while apt refuses.
It never removes a package, never changes caramos-ota or the App Center through apt, never goes above the list, never
changes anything outside the PPA while a package of someone else is broken too (that repair is not CaramOS's to
decide; except while a handover has begun, which brings in packages of Mint and Ubuntu itself and cannot end before apt
works), never undoes a removal (but for an App Center that dpkg itself wants installed again before it can go: apt
refuses everything until then), and does nothing while another program installs. No rollout gate is asked up to the
listed version: the computer had begun with that release, and the old version is no longer on the PPA.

What it may not do is left as it is, with one line in the log. When the next release can repair it (everything the
simulation asks for is fine once caramos-ota and the PPA's packages may go above the list), the result names those
packages: they go in together with caramos-ota's next version (cli.py), which then does not wait for its turn in the
rollout. Anything else is tried again at each check, and caramos-ota still updates itself by its last way in
(apt.install_alone), which uses nothing of this module.

cli.py loads this module inside a call with a time limit (cli.repair_unfinished): when it is broken, the self-update
that brings its fix still runs.

put_back() is the other half of a cut (design 4.5, H15). While a package of caramos-desktop is unpacked and not
configured, the files that its adoption took over (lib/adopt.sh) exist only as <file>.caramos-adopt: the input method's
login entries and profile, dconf's profile, the Lotus source. Whoever logs in then has no Vietnamese typing. put_back()
gives each of them a copy under its own name, and the package's postinst lets its own file take the place of an
unchanged copy. It runs at the end of every repair, and first at every start (auto_update.first_repair).
"""

from __future__ import annotations

import errno
import os
import re
import stat
import tempfile
from pathlib import Path

from . import app_center, auto_update, own_apps
from .apt import (configure_once, english_environment, finish_interrupted_dpkg, install_packages, is_installed,
                  run_command)
from .logging_utils import log_info, log_warn

ENGINE = "caramos-ota"
# The second letter of ${db:Status-Abbrev}: half-installed, unpacked, half-configured, triggers-awaited,
# triggers-pending. A third letter R: dpkg wants the package reinstalled.
UNFINISHED = frozenset("HUFWt")
# A line of `apt-get check` (and of apt-get install) about a package with an unmet dependency:
#     " caramos-desktop-cinnamon : Depends: caramos-settings-cinnamon (= 2) but 1 is installed"
CHECK_LINE_RE = re.compile(r"^ +(?P<name>[a-z0-9][a-z0-9+.-]*)(?::[a-z0-9-]+)? : ")

# apt's own options of every install here. Without waiting for dpkg's lock: what another program installs meanwhile was
# not simulated.
INSTALL_OPTIONS = own_apps.KEEP_UNNEEDED + own_apps.DO_NOT_WAIT

# The computer whose files put_back() looks at; tests point it elsewhere.
ROOT = Path("/")
# lib/adopt.sh of caramos-desktop: the name of a file that the adoption set aside before the unpack.
ADOPTED = ".caramos-adopt"
# The ending of put_back()'s temporary copy. With the dot in front of its name no program reads it in these folders
# (dconf's keyfile folders, autostart, profile.d, apt's sources), and the next put_back() deletes what a cut left.
STAGING = ".caramos-put-back"


class OtherProgram(Exception):
    """Another program installs software now: what was seen can be the middle of its work."""


def is_root() -> bool:
    return os.geteuid() == 0


def states() -> dict[str, tuple[str, str]]:
    """package → (${db:Status-Abbrev}, recorded version) of the packages dpkg did not finish: second letter one of
    HUFWt, or third letter R. From one dpkg-query; a name's architecture is dropped. The recorded version of a
    half-installed package is the one it had before."""

    result = run_command(["dpkg-query", "-W", "-f=${binary:Package}|${db:Status-Abbrev}|${Version}\\n"],
                         capture=True, allow_fail=True)
    if result.returncode != 0:
        raise OSError(f"dpkg-query failed (exit code {result.returncode})")
    found: dict[str, tuple[str, str]] = {}
    for line in (result.stdout or "").splitlines():
        parts = line.split("|")
        if len(parts) != 3:
            continue
        name, abbreviation, version = parts[0].split(":")[0], parts[1].rstrip(), parts[2].strip()
        if len(abbreviation) >= 2 and abbreviation[1] in UNFINISHED or abbreviation[2:3] == "R":
            found.setdefault(name, (abbreviation, version))
    return found


def needs_reinstall(abbreviation: str) -> bool:
    """dpkg left the package half-installed: only a reinstall finishes it."""

    return abbreviation[1:2] == "H" or abbreviation[2:3] == "R"


def dependencies() -> tuple[bool, frozenset[str]]:
    """(whether `apt-get check` is content, the packages whose dependencies it says are unmet). Without APT's locks:
    it changes nothing, and runs while another program holds them too."""

    result = run_command(["apt-get", "-o", "Debug::NoLocking=1", "check"], capture=True, allow_fail=True,
                         env=english_environment())
    names = frozenset(match["name"] for line in f"{result.stdout or ''}\n{result.stderr or ''}".splitlines()
                      if (match := CHECK_LINE_RE.match(line)))
    return result.returncode == 0, names


def repair(*, downloaded_only: bool) -> tuple[bool, dict[str, str]]:
    """(whether to look again later in this check: something of CaramOS was broken, or it could not look, what has to
    go in together with caramos-ota's next version: name → version). It cannot look while another program installs, or
    while APT has no readable list of the PPA, which apt-get update fetches later in the same check. downloaded_only:
    with the package files apt already has, and without the App Center (no network). Never raises."""

    try:
        return _repair(downloaded_only)
    except OtherProgram:
        log_info("CaramOS packages not repaired now: another program is installing software")
    except Exception as error:  # noqa: BLE001 - a repair that fails is tried again
        log_warn(f"CaramOS packages not repaired: {error or type(error).__name__}")
    finally:
        _put_back_unless_busy()
    return True, {}


def _put_back_unless_busy() -> None:
    """put_back() at the end of a repair, whatever happened in it. Not while another program installs: its dpkg may be
    between the unpack and the configuration, and a copy would make it ask about a file that nobody edited. The next
    repair, or the next start, looks again."""

    try:
        if not is_root() or auto_update.apt_busy():
            return
        put_back(ROOT)
    except Exception as error:  # noqa: BLE001 - never more than a line in the log
        log_warn(f"Set-aside files not put back: {error or type(error).__name__}")


def put_back(root: Path = Path("/")) -> list[str]:
    """For each <file>.caramos-adopt below /etc whose <file> is not there (no file and no link): a copy at <file>,
    with its content, mode and owner (a temporary name, fsync, then the name; never over a file that came meanwhile).
    The .caramos-adopt stays: it tells the package that the file is CaramOS's old one. A link to a folder is not
    followed, /etc itself neither. Returns the paths that got a copy, as on the computer. A path that fails is logged
    and the others go on; no apt, no dpkg, no lock. Never raises."""

    root = Path(root)
    etc = root / "etc"
    done: list[str] = []
    try:
        if etc.is_symlink() or not etc.is_dir():
            return done
        folders = list(os.walk(etc, followlinks=False))
    except OSError as error:
        log_warn(f"Set-aside files not put back: {error}")
        return done
    for folder, _subfolders, names in folders:
        names = set(names)
        for name in sorted(names):
            if not name.endswith(ADOPTED) or name == ADOPTED:
                continue
            target = Path(folder) / name.removesuffix(ADOPTED)
            shown = f"/{target.relative_to(root)}"
            try:
                _remove_staging(Path(folder), target.name, names)
                if os.path.lexists(target):
                    continue
                if _copy(Path(folder) / name, target):
                    done.append(shown)
                    log_info(f"Put back {shown}: a copy of {shown}{ADOPTED}, which a cut install left")
            except OSError as error:
                log_warn(f"Set-aside file not put back: {shown} ({error})")
    return done


def _remove_staging(folder: Path, name: str, names: set[str]) -> None:
    """Delete the temporary copies of `name` that a cut left in `folder`."""

    for other in names:
        if other.startswith(f".{name}.") and other.endswith(STAGING):
            (folder / other).unlink(missing_ok=True)


def _copy(source: Path, target: Path) -> bool:
    """A copy of the regular file `source` at `target`; False when `source` is no regular file."""

    try:
        reader = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    except OSError as error:
        if error.errno == errno.ELOOP:   # a link
            return False
        raise
    try:
        info = os.fstat(reader)
        if not stat.S_ISREG(info.st_mode):
            return False
        fd, staging = tempfile.mkstemp(prefix=f".{target.name}.", suffix=STAGING, dir=target.parent)
        try:
            try:
                while chunk := os.read(reader, 1 << 16):
                    # On an almost full disk write() can take a part only, and the next call then fails.
                    while chunk:
                        chunk = chunk[os.write(fd, chunk):]
                # The owner first: a change of owner drops the set-user-id bits.
                os.fchown(fd, info.st_uid, info.st_gid)
                os.fchmod(fd, stat.S_IMODE(info.st_mode))
                os.fsync(fd)
            finally:
                os.close(fd)
            published = _publish(Path(staging), target)
        except BaseException as error:
            if isinstance(error, Exception):
                Path(staging).unlink(missing_ok=True)
            raise
    finally:
        os.close(reader)
    if not published:
        return False
    fd = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return True


def _publish(staging: Path, target: Path) -> bool:
    """Give the copy its name, unless something took that name meanwhile (the package's own file): a second name and
    the first one removed, which fails rather than replaces. On a file system without hard links, a rename after a
    last look. False when the name was taken."""

    try:
        os.link(staging, target)
    except FileExistsError:
        staging.unlink(missing_ok=True)
        return False
    except OSError as error:
        if error.errno not in (errno.EPERM, errno.EOPNOTSUPP, errno.EMLINK):
            raise
        if os.path.lexists(target):
            staging.unlink(missing_ok=True)
            return False
        os.rename(staging, target)
        return True
    staging.unlink()
    return True


def _stop_when_busy() -> None:
    """Asked before the look and again before each step that relies on it. A person's apt that starts in between makes
    a healthy set look cut."""

    if auto_update.apt_busy():
        raise OtherProgram


def _to_be_removed(abbreviation: str) -> bool:
    """Someone's removal ("r") or purge ("p") was cut: installing the package again would undo it."""

    return abbreviation[:1] in ("r", "p")


def _repair(downloaded_only: bool) -> tuple[bool, dict[str, str]]:
    if not is_root():
        return False, {}
    _stop_when_busy()
    finish_interrupted_dpkg()
    seen = states()
    app_center_broken = app_center.PACKAGE in seen and needs_reinstall(seen[app_center.PACKAGE][0])
    if app_center_broken and _to_be_removed(seen[app_center.PACKAGE][0]) and seen[app_center.PACKAGE][0][2:3] != "R":
        # apt finishes this removal itself. With R it cannot: dpkg refuses the removal until the package is installed
        # again, apt finds no archive for it and refuses everything else, so then it does go in again.
        _not_repaired([app_center.PACKAGE], "it is to be removed")
        app_center_broken = False
    if app_center_broken and not downloaded_only:
        _stop_when_busy()
        try:
            app_center.update_app_center(reinstall=True)
        except Exception as error:  # noqa: BLE001 - whatever it is, the set is repaired all the same
            log_warn(f"The App Center was not repaired: {error or type(error).__name__}")
        seen = states()
    whole, named = dependencies()
    if not seen and whole:
        return app_center_broken, {}
    ppa = own_apps.ppa_package_names()
    if not ppa:
        raise OSError("APT has no package list of the CaramOS PPA")

    def ours(names: set[str] | frozenset[str]) -> set[str]:
        return {name for name in names if name == ENGINE or name in ppa}

    if not ours(set(seen) | named):
        # Someone else's package (a driver whose module never builds) is not tried again at every check.
        return app_center_broken, {}
    _stop_when_busy()
    configure_once()
    seen = states()
    whole, named = dependencies()
    _stop_when_busy()
    broken = sorted(ours(set(seen) | named))
    if not broken:
        log_info("dpkg --configure -a finished the CaramOS packages")
        return True, {}
    others = sorted((set(seen) | named) - ours(set(seen) | named) - {app_center.PACKAGE})
    from .release_packages import load

    packages, engine = load(), own_apps.installed_engine()
    if not whole:
        return True, _repair_set(broken, others, packages, engine, ppa, downloaded_only)
    result = _reinstall_each(seen, packages, engine, ppa, downloaded_only)
    return True, result


def _not_repaired(names: list[str], why: str) -> None:
    log_warn(f"CaramOS packages are broken ({', '.join(names)}); not repaired now: {why}")


def _repair_set(broken: list[str], others: list[str], packages: object, engine: str, ppa: set[str],
                downloaded_only: bool) -> dict[str, str]:
    """The dependencies are broken: what `apt-get --fix-broken install` would do, when it may."""

    simulation = own_apps.simulate([], fix_broken=True, downloaded_only=downloaded_only)
    if simulation.ok and not simulation.installs and not simulation.removes:
        _not_repaired(broken, "apt-get --fix-broken install finds nothing to do")
        return {}
    candidates = own_apps.ppa_candidates(simulation.installs)
    why = own_apps.refusal(simulation, set(), packages, engine, candidates)
    outside = sorted(name for name, version in simulation.installs.items() if candidates.get(name) != version)
    if not why and others and outside and not auto_update.handover_begun():
        why = f"it would change {', '.join(outside)} while {', '.join(others)} is broken too"
    _stop_when_busy()
    if not why:
        log_info("Repairing the CaramOS packages that an interrupted install left broken: "
                 + ", ".join(f"{name} {version}" for name, version in sorted(simulation.installs.items())))
        done = install_packages([], fix_broken=True, no_remove=True, downloaded_only=downloaded_only,
                                options=INSTALL_OPTIONS)
        whole, _named = dependencies()
        if not done:
            log_warn("apt-get --fix-broken install failed; CaramOS packages are "
                     + ("whole again, another package is not" if whole else "still broken"))
        elif not whole:
            log_warn("apt-get --fix-broken install did not repair every CaramOS package")
        return {}
    _not_repaired(broken, why)
    if others or not simulation.ok:
        return {}
    free = frozenset({ENGINE, *ppa})
    if own_apps.refusal(simulation, set(), packages, engine, candidates, free=free):
        return {}
    result = {name: version for name, version in simulation.installs.items() if name != ENGINE}
    log_info("They go in with caramos-ota's next version: "
             + ", ".join(f"{name} {version}" for name, version in sorted(result.items())))
    return result


def _reinstall_each(seen: dict[str, tuple[str, str]], packages: object, engine: str, ppa: set[str],
                    downloaded_only: bool) -> dict[str, str]:
    """The dependencies are whole: each package of the PPA that dpkg left half-installed is installed again, alone."""

    result: dict[str, str] = {}
    held: set[str] | None = None
    for name, (abbreviation, recorded) in sorted(seen.items()):
        if name not in ppa and name != ENGINE or not needs_reinstall(abbreviation):
            continue
        offered = own_apps.ppa_candidates([name]).get(name)
        if name == ENGINE:
            # Left to the self-update, which reinstalls it (cli.install_ota).
            if offered and offered != recorded:
                result[name] = offered
            continue
        if held is None:
            held = own_apps.held_packages()
        if name in held or abbreviation.startswith("h"):
            _not_repaired([name], "it is held")
            continue
        if _to_be_removed(abbreviation):
            _not_repaired([name], "it is to be removed")
            continue
        if not offered:
            _not_repaired([name], "the CaramOS PPA does not offer the version apt would install")
            continue
        spec = f"{name}={offered}"
        simulation = own_apps.simulate([spec], reinstall=True, downloaded_only=downloaded_only)
        why = own_apps.refusal(simulation, {name}, packages, engine, own_apps.ppa_candidates(simulation.installs),
                               free=frozenset({name}))
        if why:
            _not_repaired([name], why)
            continue
        was_auto = own_apps.auto_installed([name])
        _stop_when_busy()
        log_info(f"Installing {name} {offered} again: dpkg left {recorded} half-installed")
        done = install_packages([spec], no_remove=True, reinstall=True, downloaded_only=downloaded_only,
                                options=INSTALL_OPTIONS)
        if not done and not is_installed(name, offered):
            log_warn(f"{name} {offered} was not installed again: apt-get failed")
        if was_auto:
            own_apps.mark_auto(sorted(was_auto))
    return result
