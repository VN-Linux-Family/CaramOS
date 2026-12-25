"""The step that hands a CaramOS 1.x computer over to the packages (design 4.5).

A timestamp migration whose id ends with handover.STEP calls run(). It installs caramos-desktop-<edition> and the
packages of CaramOS that it needs, each by name (handover.set_names), which the automatic update downloaded the day
before (caramos_ota.handover_download), and then does what only the handover needs:
 1. a computer that runs on the packages already is left alone;
 2. not in a live session and not under overlayroot;
 3. the edition; a handover that was cut is repaired first (caramos_ota.unfinished);
 4. what to install. At a start only from apt's files, never a download: what was prepared, or what the record of a
    begun handover names; the rollout row is asked again. Else handover_download.prepare(), which asks every question
    of handover.check() and downloads. Nothing when the packages are whole: only the rest is missing;
 5. the last looks: another program that installs, an open desktop (never under one, unless its user asked for the
    update), a /boot that cannot be written or on which dpkg can replace no file;
 6. the record that the handover has begun (handover.begin), the install, the mark by which CaramOS Looks copies the
    system's applets again, the reinstall of packages whose files CaramOS does not know, after which dpkg is asked
    once more whether everything is whole, apt's marks as on a computer from the ISO;
 7. the old files of CaramOS 1.x go (leftovers);
 8. `dconf update`, at the next start when somebody is logged in;
 9. accounts.json, the done marker, and what the preparation left is deleted.

Until the record of 6 is there, no CaramOS package has changed (the preparation may have made room: apt's files, old
kernels), and an error is a MigrationRefused: the other migrations of the plan go on. From then on an error stops the
plan, a wait ends it too (MigrationPending.ends_plan), and the next start finishes what is left whatever the row and the
switch for automatic updates say. Every part can be cut and run again.

Both editions use it. It runs as root and writes nothing in a home folder.
"""

from __future__ import annotations

import errno
import hashlib
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from caramos_ota import auto_update
from caramos_ota.apt import (CONFIGURED_ENV, english_environment, finish_interrupted_dpkg, install_packages,
                             relation_clauses, repair_dpkg, run_command)
from caramos_ota.logging_utils import log_warn, now_iso

from . import accounts_file, deferred, leftovers, registry, runner, seed
from .ledger import load_ledger
from .pending import MigrationPending, MigrationRefused

# Not here: caramos_ota.handover, handover_download, unfinished and rollout. They are imported inside the calls, so a
# broken one refuses this step and the hotfix after it still installs.

# The computer; tests point it elsewhere.
ROOT = Path("/")
# The per-user runner of caramos-settings-common reads no more of accounts.json (caramos_user_steps/accounts.py), and
# apart from it nobody looks at the size.
ACCOUNTS_LIMIT = 4 * 1024 * 1024
DISK_FULL = frozenset((errno.ENOSPC, errno.EDQUOT))
# How apt says the same, asked in English (_run()).
NO_SPACE_WORDS = ("No space left on device", "Disk quota exceeded")
# Told as room to make when the disk is full: what the files of 8 and 9 need is far less.
ROOM_MIB = 50
# A migration that is dated later than this after the build of caramos-ota ran while the clock was wrong. The newest
# caramos-ota does the handover, so its build is seldom more than some weeks old.
CLOCK_LIMIT = timedelta(days=730)


@dataclass(frozen=True)
class _Work:
    """What the step installs: name=version for apt-get install (none when the packages are whole) and for
    --reinstall, everything the install brings in by name, and whether the metapackage is left out."""

    asked: tuple[str, ...]
    reinstall: tuple[str, ...]
    installs: Mapping[str, str]
    without_meta: bool


def run(context, release: str) -> None:
    """Hand the computer over to the packages of `release` (the step's HANDOVER_RELEASE). MigrationPending when it has
    to wait, MigrationRefused when it cannot and no package was changed; any other error once the handover has begun."""

    if seed.runs_on_packages(root=ROOT):
        context.log("This computer runs on the CaramOS packages already: nothing to hand over")
        if not context.dry_run:
            _tidy(context)
        return
    try:
        _hand_over(context, release)
    except MigrationPending as wait:
        wait.ends_plan = auto_update.handover_begun()
        raise
    except Exception as error:
        begun = auto_update.handover_begun()
        if isinstance(error, OSError) and error.errno in DISK_FULL:
            wait = _disk_full(context, error)
            wait.ends_plan = begun
            raise wait from error
        if begun:
            raise
        raise MigrationRefused(f"this computer cannot be handed over to the CaramOS packages now, and no CaramOS "
                               f"package was changed: {error or type(error).__name__}") from error


def _hand_over(context, release: str) -> None:
    from caramos_ota import handover

    # A start, before the login screen: nothing is downloaded, and no desktop is open. The same whether the step is
    # the only one left or an old computer's other migrations ran before it.
    at_start = bool(os.environ.get(runner.DEADLINE_ENV, "").strip())
    if auto_update.live_session():
        raise MigrationPending(auto_update.LIVE, "running from the live USB")
    if auto_update.overlay_root():
        raise MigrationPending(auto_update.OVERLAY, "/ is an overlay (overlayroot)")
    edition = handover.edition(ROOT)
    if context.dry_run:
        context.log(f"would install caramos-desktop-{edition} {release} and hand this computer over to the packages")
        return

    if handover.begun(ROOT):
        _repair_first(context, at_start)
    whole = _is_whole(edition)
    if whole:
        context.log(f"The CaramOS packages for {edition} are installed; the rest of the handover is left")
        work = _rest(release, edition)
    elif at_start:
        work = _from_apts_files(context, release, edition)
    else:
        work = _prepared(context, release)
    _last_looks(context, at_start, whole)

    _begin(release, work, whole)
    if not whole:
        _install(context, edition, work, at_start)
    _copy_the_looks_again()
    _reinstall(context, edition, work, at_start)
    _bring_back(context, at_start)
    _keep_the_packages(context, edition)

    result = leftovers.remove(ROOT, log=context.log)
    leftovers.after(result, context=context, root=ROOT)
    _tell_local_diversions(context, result)

    somebody_logged_in = auto_update.desktop_sessions() != []
    try:
        _update_dconf(context, somebody_logged_in)
        _write_done(context, release)
    finally:
        # Also when the disk was full: what is new shows only after a restart, and that start writes the marker.
        if somebody_logged_in and not context.unattended:
            _ask_for_restart(context)
    context.log(f"This computer runs on the CaramOS packages from now on ({release})")


def _disk_full(context, error: OSError) -> MigrationPending:
    from caramos_ota import handover_download

    context.log(f"The drive is full: {error.strerror or error}")
    return MigrationPending(auto_update.DISK, f"{handover_download._full_drive(error)} {ROOM_MIB}")


def _run(context, *args: str) -> Any:
    """A command whose words are read, here or in the log: in English, whatever the language of the computer."""

    return context.run_command(args, allow_fail=True, env=english_environment())


# The packages ----------------------------------------------------------------------------------------------------


def _names(edition: str) -> tuple[tuple[str, ...], str]:
    """The three packages that carry CaramOS, and the metapackage."""

    from caramos_ota import handover

    return (handover.COMMON, f"caramos-settings-{edition}", handover.BRANDING), f"caramos-desktop-{edition}"


def _is_installed(status: tuple[str, str] | None) -> bool:
    """Configured, with nothing left to do; also a package that somebody locked ("hi")."""

    return status is not None and status[0][1:2] == "i" and status[0][2:3] != "R"


def _is_whole(edition: str) -> bool:
    """The three packages are installed at one version, and so is the metapackage, unless the record of the begun
    handover says that this computer goes without it."""

    from caramos_ota import handover

    parts, meta = _names(edition)
    states = handover._states([*parts, meta], ROOT)
    if not all(_is_installed(states.get(name)) for name in parts):
        return False
    versions = {states[name][1] for name in parts}
    if len(versions) != 1:
        return False
    if _is_installed(states.get(meta)):
        return states[meta][1] in versions
    record = handover.begun_record()
    return record is not None and record.get("without_meta") is True and not handover._present(states.get(meta))


def _repair_first(context, at_start: bool) -> None:
    """A handover that was cut: dpkg's half-installed packages are finished before anything looks at them."""

    _repair(at_start)
    if not at_start and _unfinished_packages() and _forget_damaged_files(context):
        _repair(at_start)


def _repair(at_start: bool) -> None:
    """The repair of a check, and dpkg's own when that one has left it out: not twice in a row, since it runs the script
    of every unconfigured package again, a driver that builds for minutes among them."""

    from caramos_ota import unfinished

    before = os.environ.get(CONFIGURED_ENV)
    unfinished.repair(downloaded_only=at_start)
    if os.environ.get(CONFIGURED_ENV) == before and not auto_update.apt_busy():
        _finish_with_dpkg()


def _finish_with_dpkg() -> None:
    """`dpkg --configure -a`, when it can finish a package of the handover. unfinished.repair() runs it once in a check
    (apt.configure_once()), and that may have been before what has to be finished now: the mark of it passes from the
    first repair of a start to its update. And nothing else finishes a package that waits for its trigger ("it"):
    apt-get install has nothing to do there, with --fix-broken neither. Not for a half-installed one: dpkg leaves it."""

    from caramos_ota import unfinished

    if not all(unfinished.needs_reinstall(status) for status, _version in _unfinished_packages().values()):
        repair_dpkg()


def _unfinished_packages() -> dict[str, tuple[str, str]]:
    """The packages of the handover, and those that it installs again, that dpkg did not finish, with their state."""

    from caramos_ota import handover, release_packages

    names = {*release_packages.load().with_this_release, handover.ARTWORK,
             *_recorded(handover.begun_record() or {}, "reinstall")}
    return {name: status for name, status in handover._states(names, ROOT).items() if handover._unfinished(status)}


def _forget_damaged_files(context) -> bool:
    """A repair in the daytime did not work. A downloaded file that dpkg cannot read may be the reason: apt looks at
    its size alone and keeps it for ever, and nobody compared the files that a start took by the record's names. So
    each file in apt's folder that is another than apt's lists say is deleted; whether any was. The good ones stay: the
    next start may have nothing else. So does one that the lists do not name, which apt would not install either. Only
    with a network, which brings a fresh file, and while no other program needs them."""

    from caramos_ota import handover, handover_download

    if auto_update.apt_busy() or not auto_update.wait_for_network(5):
        return False
    # path -> (name, version, architecture)
    files = {path: (*handover_download._package_of(path.name), path.stem.rpartition("_")[2])
             for path in sorted(handover_download.ARCHIVES.glob("*.deb"))
             if handover_download.DEB.fullmatch(path.name)}
    if not files:
        return False
    shown = run_command(["apt-cache", "show", *(f"{name}={version}" for name, version, _ in files.values())],
                        capture=True, allow_fail=True, env=english_environment())
    # A set each: two sources can have the same version of a package, packed at two times.
    known: dict[tuple[str, ...], set[str]] = {}
    for fields in handover._records(shown.stdout or ""):
        package = tuple(fields.get(key, "") for key in ("package", "version", "architecture"))
        known.setdefault(package, set()).add(fields.get("sha256", ""))
    damaged = [path for path, package in files.items()
               if all(known.get(package, [""])) and _sha256(path) not in known[package]]
    for path in damaged:
        handover_download._delete_damaged(path)
    return bool(damaged)


def _sha256(path: Path) -> str:
    """"" for a file that cannot be read."""

    try:
        with path.open("rb") as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()
    except OSError:
        return ""


def _step(release: str) -> Any:
    """The migration that carries this step, for prepare() and ready_files()."""

    from caramos_ota import handover

    for item in registry.discover_migrations():
        if item.migration_id.endswith(handover.STEP) and handover.release_of_step(item) == release:
            return item
    raise handover.HandoverError(f"no migration of this caramos-ota hands over to {release}")


def _rest(release: str, edition: str) -> _Work:
    """The packages are whole: only the packages to install again are left of what the install does."""

    from caramos_ota import handover, handover_download

    without_meta = (handover.begun_record() or {}).get("without_meta") is True
    names = handover.set_names(edition, without_meta=without_meta)
    states = handover._states(names, ROOT)
    return _Work(tuple(f"{name}={states[name][1]}" for name in names if name in states),
                 _to_reinstall(handover_download.ready_files(_step(release))), {}, without_meta)


def _to_reinstall(ready: Any) -> tuple[str, ...]:
    """name=version of the packages to install again: what is prepared (ready_files(), None without anything), and
    those of the begun handover's record, unless an update brought another version since. ready_files() alone does not
    do: it names none at all when a file of the set is gone."""

    from caramos_ota import handover

    found = {} if ready is None else dict(spec.split("=", 1) for spec in ready.reinstall)
    recorded = _recorded(handover.begun_record() or {}, "reinstall")
    for name, status in handover._states(recorded, ROOT).items():
        if handover._unfinished(status):
            found[name] = _offered_version(name, status[1])
        elif _is_installed(status) and status[1] == recorded[name]:
            found[name] = status[1]
    return tuple(f"{name}={version}" for name, version in sorted(found.items()))


def _offered_version(name: str, version: str) -> str:
    """The version by which dpkg's half-installed package is finished: its own, or, when no source offers that one any
    more, apt's candidate. apt does not install a version that its lists do not name."""

    from caramos_ota import handover, handover_download, own_apps

    if own_apps.simulate([f"{name}={version}"], reinstall=True, options=handover.NO_RECOMMENDS).ok:
        return version
    return handover_download._candidates([name]).get(name) or version


def _recorded(record: Mapping[str, Any], key: str) -> dict[str, str]:
    """name → version, from a list of name=version in the record of the begun handover. The versions are those of its
    own release, which can be an older one."""

    from caramos_ota import release_packages

    specs = record.get(key)
    found = [spec.partition("=") for spec in specs if isinstance(spec, str)] if isinstance(specs, list) else []
    return {name: version for name, _, version in found if release_packages.valid_name(name)}


def _prepared(context, release: str) -> _Work:
    """In the daytime: everything is asked and downloaded now."""

    from caramos_ota import handover, handover_download

    step = _step(release)
    answer = handover_download.prepare(step, manual=not context.unattended)
    if answer.error:
        raise handover.HandoverError(answer.error)
    if not answer.ready:
        raise MigrationPending(answer.reason, answer.detail)
    ready = handover_download.ready_files(step)
    if ready is None:
        raise MigrationPending(auto_update.NOT_DOWNLOADED, "the downloaded files are gone again")
    again = {spec.partition("=")[0] for spec in ready.reinstall}
    installs = dict(handover_download._package_of(name) for name, _size in ready.files)
    return _Work(ready.asked, ready.reinstall,
                 {name: version for name, version in installs.items() if name not in again}, ready.without_meta)


def _from_apts_files(context, release: str, edition: str) -> _Work:
    """At a start: only with the files that apt has. A handover that has begun needs neither its row nor the usual
    reserve of room, and when what was prepared is gone, the packages that its record names go in."""

    from caramos_ota import diskspace, handover, handover_download, own_apps, release_packages, rollout

    begun = handover.begun(ROOT)
    ready = handover_download.ready_files(_step(release))
    if ready is not None:
        asked, without_meta = ready.asked, ready.without_meta
    else:
        asked, without_meta = _recorded_set(edition) if begun else ((), False)
        if not asked:
            # On a drive that is full to the end apt-cache names no version either: the files may well be there.
            full = handover.nearly_full()
            if full:
                raise MigrationPending(auto_update.DISK, full)
            raise MigrationPending(auto_update.NOT_DOWNLOADED, "nothing is prepared for a start")
    if not begun:
        decision = rollout.decide(release, asker=rollout.HANDOVER, manual=not context.unattended)
        if not decision.go:
            raise MigrationPending(decision.reason or auto_update.ROLLOUT_UNREACHABLE, decision.why)

    # Not with --no-download: apt then says that a file is missing, but not of which package. Nothing is fetched here.
    change = own_apps.simulate(list(asked), options=handover.NO_RECOMMENDS)
    if not change.ok and begun:
        # What is unpacked can lack a package of Ubuntu that the install does not name (Xfce's Start menu, where
        # somebody had removed it), when that one's unpack failed. By name apt installs nothing then. What a repair
        # would bring in says why it waits.
        repair = own_apps.simulate([], fix_broken=True, options=handover.NO_RECOMMENDS)
        change = repair if repair.ok else change
    if not change.ok:
        held = handover._held_that_matter(list(asked))
        if held:
            raise MigrationPending(auto_update.HELD, " ".join(held))
        full = handover.nearly_full()
        if full:
            log_warn(f"The handover waits, the drive is full: {change.words}")
            raise MigrationPending(auto_update.DISK, full)
        half_installed = handover_download.others_half_installed()
        if half_installed:
            log_warn(f"The handover waits, other packages are not fully installed: {change.words}")
            raise MigrationPending(auto_update.HALF_INSTALLED, half_installed)
        raise handover.HandoverError(f"apt cannot install {' '.join(asked)}: {change.words}")
    # What was downloaded was enough the day before; an old computer's other migrations of this start may have removed
    # something that the packages need. And the PPA may offer a newer release by now, which the next check fetches with
    # its own caramos-ota: so this comes before the question whether these versions may go in.
    missing = handover_download._missing(change.installs, ready.files) if ready is not None else \
        [f"{name}={version}" for name, version in sorted(change.installs.items()) if not _has_file(name, version)]
    if missing:
        raise MigrationPending(auto_update.NOT_DOWNLOADED, f"apt has no file of {' '.join(missing)}")
    why = own_apps.refusal(change, {spec.partition("=")[0] for spec in asked}, release_packages.load(),
                           own_apps.installed_engine(), own_apps.ppa_candidates(change.installs))
    if why:
        raise handover.HandoverError(f"the handover may not install {' '.join(asked)}: {why}")
    shortages = [] if begun else handover.room(change.installs)
    if shortages:
        raise MigrationPending(auto_update.DISK, diskspace.detail(shortages))
    return _Work(tuple(asked), _to_reinstall(ready), change.installs, without_meta)


def _recorded_set(edition: str) -> tuple[tuple[str, ...], bool]:
    """The set that the begun handover was to install, at the versions that apt's lists offer now, and whether the
    metapackage is left out; ((), False) without a record or when a package is not offered. The record says no more than
    with or without the metapackage: that of an older caramos-ota names the metapackage alone, or not caramos-artwork.
    A caramos-artwork that is in keeps its version: it has versions of its own, the others need no newer one, and a
    start has no file of it."""

    from caramos_ota import handover, own_apps

    parts, meta = _names(edition)
    recorded = _recorded(handover.begun_record() or {}, "asked")
    if not recorded.keys() & {*parts, meta}:
        return (), False
    without_meta = meta not in recorded
    names = handover.set_names(edition, without_meta=without_meta)
    try:
        offered = own_apps.ppa_candidates(names)
    except OSError:      # apt has no list of the PPA
        return (), False
    artwork = handover._states([handover.ARTWORK], ROOT).get(handover.ARTWORK)
    if _is_installed(artwork):
        offered[handover.ARTWORK] = artwork[1]
    if not all(name in offered for name in names):
        return (), False
    return tuple(f"{name}={offered[name]}" for name in names), without_meta


def _has_file(name: str, version: str) -> bool:
    """apt's folder has a file of that package, whatever its architecture."""

    from caramos_ota import handover_download

    beginning = f"{name}_{version.replace(':', '%3a')}_"
    try:
        return any(file.startswith(beginning) and file.endswith(".deb")
                   for file in os.listdir(handover_download.ARCHIVES))
    except OSError:
        return False


def _last_looks(context, at_start: bool, whole: bool) -> None:
    """What may have changed while everything was asked and downloaded; nothing has been installed yet."""

    from caramos_ota import handover

    if not auto_update.wait_for_apt():
        raise MigrationPending(auto_update.APT_BUSY, "another program is installing software")
    if context.unattended and not at_start:
        users = auto_update.desktop_sessions()
        if users != []:
            who = ", ".join(users) if users else "logind cannot tell who"
            raise MigrationPending(auto_update.IN_USE, f"{who} logged in")
    if handover.boot_read_only(ROOT):
        if not whole:
            raise MigrationPending(auto_update.DISK, handover.BOOT_READ_ONLY)
        # caramos-branding is through with it; only the rebuild of the initrd will fail, and that is one line.
        context.log("/boot cannot be written; the packages are installed, so the handover goes on")
    elif not whole and handover.boot_without_links(ROOT):
        raise MigrationPending(auto_update.BOOT_FAT, handover.BOOT_NO_LINKS)


# From here on the computer changes --------------------------------------------------------------------------------


def _begin(release: str, work: _Work, whole: bool) -> None:
    """The record, before apt starts: from now on a cut is finished at the next start. One of the same release stays,
    and with the packages in place one of any release; but not when it says something else about the metapackage
    (_is_whole() goes by it) or lacks a package that is now to be installed again (_to_reinstall())."""

    from caramos_ota import handover

    record = handover.begun_record()
    if record is not None and (whole or record.get("release") == release) and \
            (record.get("without_meta") is True) == work.without_meta and \
            {spec.partition("=")[0] for spec in work.reinstall} <= set(_recorded(record, "reinstall")):
        return
    # The panel's plugin of Xfce is upgraded in the same run and no package needs it: _bring_back().
    plugin = [f"{name}={version}" for name, version in work.installs.items() if name == handover.PLUGIN]
    handover.begin(release, asked=[*work.asked, *plugin], reinstall=work.reinstall, without_meta=work.without_meta)


def _options() -> tuple[str, ...]:
    """As in every simulation of the handover: no recommended packages, and nothing removed as unneeded."""

    from caramos_ota import handover, own_apps

    return handover.NO_RECOMMENDS + own_apps.KEEP_UNNEEDED


def _install(context, edition: str, work: _Work, at_start: bool) -> None:
    from caramos_ota import handover, unfinished

    done = install_packages(list(work.asked), no_remove=True, downloaded_only=at_start, options=_options())
    if _is_whole(edition):
        if not done:
            # 100 also when any other package of the computer is left unconfigured: somebody's driver.
            context.log("apt-get could not finish everything, but the CaramOS packages are whole: going on")
        return

    def put_back() -> None:
        # The input method's files that the adoption set aside. In the daytime another program's dpkg may be between
        # its unpack and its configuration.
        if at_start or not auto_update.apt_busy():
            unfinished.put_back(unfinished.ROOT)

    context.log("The install did not finish the CaramOS packages")
    put_back()
    _wait_while_apt_works()
    _repair(at_start)
    if _is_whole(edition):
        context.log("The repair finished the CaramOS packages: going on")
        return
    put_back()
    _wait_while_apt_works()
    parts, meta = _names(edition)
    states = handover._states([handover.ARTWORK, *parts, meta], ROOT)
    _no_room({name: version for name, version in work.installs.items()
              if not (_is_installed(states.get(name)) and states[name][1] == version)})
    if _half_done(_package_names(work.reinstall)):
        return      # ours may wait for that one: _reinstall() comes next, and looks at everything again
    # apt's files stay, in the daytime too: their checksums were right a moment ago. The next check begins with the
    # repair, which looks at them again when it does not work.
    raise _did_not_go_in(edition, work)


def _did_not_go_in(edition: str, work: _Work) -> Exception:
    """The error that names the packages of the handover that are not whole, with dpkg's word."""

    from caramos_ota import handover

    parts, meta = _names(edition)
    names = [handover.ARTWORK, *parts, *(() if work.without_meta else (meta,)), *_package_names(work.reinstall)]
    states = handover._states(names, ROOT)
    return handover.HandoverError("the CaramOS packages did not go in: " + ", ".join(
        f"{name} {' '.join(states.get(name, ('missing',))).strip()}" for name in names
        if not _is_installed(states.get(name))))


def _package_names(specs: Iterable[str]) -> list[str]:
    return [spec.partition("=")[0] for spec in specs]


def _wait_while_apt_works() -> None:
    if auto_update.apt_busy():
        raise MigrationPending(auto_update.APT_BUSY, "another program is installing software")


def _no_room(installs: Mapping[str, str]) -> None:
    """A wait when the drives are too full for what is still missing: that is why the install failed. Not only when apt
    can say what it takes: on a drive that is full to the end it says nothing."""

    from caramos_ota import diskspace, handover

    try:
        detail = diskspace.detail(handover.room(installs))
    except (handover.HandoverError, OSError):     # without a full drive the first error is the one to tell
        detail = handover.nearly_full()
    if detail:
        raise MigrationPending(auto_update.DISK, detail)


def _copy_the_looks_again() -> None:
    """The packages changed the applets that CaramOS Looks copies. Once for each handover, not again at each try that
    ends in a wait: the copying costs everybody with a look up to 30 seconds at the login."""

    from caramos_ota import handover

    try:
        if runner.LOOK_SOURCES_CHANGED.stat().st_mtime_ns >= handover.BEGUN.stat().st_mtime_ns:
            return
    except FileNotFoundError:
        pass
    runner.look_sources_changed()


def _reinstall(context, edition: str, work: _Work, at_start: bool) -> None:
    """Clean files in place of those in a form that CaramOS does not know, so that its patches go on. One that fails
    and leaves its package installed keeps the file as it is, and the patch waits for its package's next update.

    But a reinstall can leave more behind. When a write fails (a full drive), dpkg puts the package back, and ours,
    whose trigger is on that file, stays "it": no old file under its condition would go (leftovers.waits()), and once
    the marker is there nobody comes back to them. When dpkg is killed, the package itself is half-installed. So dpkg
    is asked again. What cannot be finished now is a wait when the next check can bring what is missing, else an error,
    of which three starts are enough: both are tried again at the next check, and neither writes the marker."""

    for spec in work.reinstall:
        if not install_packages([spec], no_remove=True, reinstall=True, downloaded_only=at_start, options=_options()):
            context.log(f"{spec} was not installed again; its files stay as they are")
    if not work.reinstall or _is_finished(edition, work):
        return
    context.log("The reinstall left packages unfinished")
    _wait_while_apt_works()
    _finish_with_dpkg()
    if _is_finished(edition, work):
        context.log("dpkg finished them: going on")
        return
    _wait_while_apt_works()
    wanted = dict(spec.split("=", 1) for spec in work.reinstall)
    _no_room(wanted)
    gone = [f"{name}={wanted[name]}" for name in _half_done(wanted) if not _has_file(name, wanted[name])]
    if gone:
        # A start has no network, and what apt cannot fetch today another check may get. Ours can be unfinished because
        # of it: dpkg runs no trigger of a package while one that it depends on is half-installed.
        raise MigrationPending(auto_update.NOT_DOWNLOADED, f"half-installed, and apt has no file of {' '.join(gone)}")
    raise _did_not_go_in(edition, work)


def _bring_back(context, at_start: bool) -> None:
    """What the record names, no package needs, and is not there: the panel's plugin of Xfce, and what is new on the ISO
    (handover.NEW_ON_THE_ISO). After a cut in its unpack and with a damaged file dpkg calls it half-installed without
    wanting it again, and apt, whatever somebody installs then, takes it away. A start without its file waits for the
    next check. A check that cannot bring it goes on: the handover must not hang on it."""

    from caramos_ota import handover

    recorded = _recorded(handover.begun_record() or {}, "asked")
    for name in (handover.PLUGIN, handover.TRIM):
        if name not in recorded or handover._present(handover._states([name], ROOT).get(name)):
            continue
        spec = f"{name}={_offered_version(name, recorded[name])}"
        if install_packages([spec], no_remove=True, downloaded_only=at_start, options=_options()):
            continue
        _wait_while_apt_works()
        if at_start:
            raise MigrationPending(auto_update.NOT_DOWNLOADED, f"{spec} is not there")
        context.log(f"{spec} could not be installed; the handover goes on without it")


def _is_finished(edition: str, work: _Work) -> bool:
    return _is_whole(edition) and not _half_done(_package_names(work.reinstall))


def _half_done(names: Iterable[str]) -> list[str]:
    """Those of the names that dpkg did not finish."""

    from caramos_ota import handover

    return sorted(name for name, status in handover._states(names, ROOT).items() if handover._unfinished(status))


def _needs(context, package: str) -> list[str]:
    """The installed packages that this installed one names in its Depends."""

    from caramos_ota import handover

    done = _run(context, "dpkg-query", "-W", "-f=${Depends}", package)
    if done.returncode != 0:
        raise OSError(f"dpkg-query failed (exit code {done.returncode})")
    names = list(dict.fromkeys(alternative.split()[0].partition(":")[0] for clause in relation_clauses(done.stdout or "")
                               for alternative in clause.split(" | ") if alternative))
    states = handover._states(names, ROOT)
    return [name for name in names if _is_installed(states.get(name))]


def _keep_the_packages(context, edition: str) -> None:
    """apt's marks as on a computer from the ISO (design 4.1). The packages of CaramOS as installed by somebody: without
    that mark the next `apt autoremove` could take them away. The install named them, so they have it already, but not
    those of a handover that an older caramos-ota began. And with the metapackage also what it needs, the Vietnamese
    typing above all: who removes an app of Mint removes the metapackage with it. caramos-artwork, which the others need,
    as brought in by them: until here it counts as somebody's too, so a cut before this line costs nothing, and the next
    start comes here again, also when the repair finished the packages. It is no reason to fail."""

    from caramos_ota import handover, own_apps

    # A dpkg that was killed after its last package leaves its journal, and apt-mark does not read that: it would mark
    # nothing and end with 0.
    finish_interrupted_dpkg()
    parts, meta = _names(edition)
    names = [*parts, "caramos-ota"]
    if _is_installed(handover._states([meta], ROOT).get(meta)):
        names += [meta, *(name for name in _needs(context, meta) if name not in {*names, f"mint-meta-{edition}"})]
    done = _run(context, "apt-mark", "manual", *names)
    if done.returncode == 0:
        own_apps.mark_auto([handover.ARTWORK])
        return
    words = " ".join((done.stderr or "").split())
    if any(text in words for text in NO_SPACE_WORDS):
        raise _disk_full(context, OSError(errno.ENOSPC, words))
    raise handover.HandoverError(f"apt-mark manual failed (exit code {done.returncode}): {words}")


# The rest ---------------------------------------------------------------------------------------------------------


def _tell_local_diversions(context, result: leftovers.Result) -> None:
    """Somebody diverted a file to a path of CaramOS with dpkg-divert --local: the old file stays, and who looks for
    the reason finds the diversion in the log. One of a package is that package's."""

    kept = {path for path, why in result.kept if why == leftovers.DIVERTED_HERE}
    if not kept:
        return
    done = _run(context, "dpkg-divert", "--list")
    for line in (done.stdout or "").splitlines():
        if line.startswith("local diversion of ") and line.rpartition(" to ")[2] in kept:
            context.log(f"left as it is: {line}")


def _update_dconf(context, somebody_logged_in: bool) -> None:
    """The system's defaults that the packages brought. A running Cinnamon crashes under `dconf update`: then, and when
    it fails, caramos-ota-dconf-update.service does it at the next start."""

    if somebody_logged_in:
        deferred.dconf_update_at_next_start(context)
        return
    done = _run(context, "dconf", "update")
    if done.returncode == 0:
        deferred.DCONF_FLAG.unlink(missing_ok=True)
        return
    log_warn(f"dconf update ended with {done.returncode}: {' '.join((done.stderr or '').split())}")
    context.log("dconf update did not work; it runs again at the next start")
    deferred.DCONF_FLAG.write_text("dconf update\n", encoding="utf-8")


def _write_done(context, release: str) -> None:
    ledger = load_ledger()
    now = _now(context, ledger)
    accounts_file.write(ROOT, ledger=ledger, now=now)
    size = (ROOT / accounts_file.ACCOUNTS).stat().st_size
    if size > ACCOUNTS_LIMIT:
        context.log(f"/{accounts_file.ACCOUNTS} has {size} bytes: a login reads no more than {ACCOUNTS_LIMIT}, so the "
                    "changes for existing accounts wait")
    accounts_file.write_done(ROOT, release=release, now=now)
    _tidy(context)


def _now(context, ledger: Mapping[str, Any] | None) -> str:
    """The time of the handover. A computer whose clock battery is empty may start years back: an account of a
    directory server counts as old when its home is older than the marker, so with such a time every teacher's own
    settings would be taken for a new account's. No handover is earlier than the newest migration here. But a clock that
    once ran ahead dated a migration years from now: such a date does not count (CLOCK_LIMIT), or every new account
    would be taken for an old one until then."""

    now = now_iso()
    # dpkg gives the module the time of its build.
    limit = datetime.fromtimestamp(os.stat(__file__).st_mtime).astimezone() + CLOCK_LIMIT
    newest = None
    for record in (ledger or {}).get("applied_migrations", []):
        try:
            when = datetime.fromisoformat(str(record.get("applied_at"))).astimezone()
        except (ValueError, OverflowError, OSError):
            continue
        if when <= limit and (newest is None or when > newest):
            newest = when
    if newest is None or datetime.fromisoformat(now) >= newest:
        return now
    context.log(f"The clock runs behind: it says {now}, and a migration ran at {newest.isoformat()}; that is taken for "
                "the time of the handover")
    return newest.isoformat()


def _tidy(context) -> None:
    """Delete what the preparation and the record left. The marker is there: nothing of it is needed any more, and an
    error here changes nothing."""

    try:
        from caramos_ota import handover, handover_download

        handover_download.forget()
        handover.finished()
    except Exception as error:  # noqa: BLE001 - the handover is done
        context.log(f"What the handover left was not deleted: {error or type(error).__name__}")


def _ask_for_restart(context) -> None:
    """As Ubuntu's packages do (update-notifier-common's notify-reboot-required): the Update Center asks for it."""

    marker = auto_update.REBOOT_REQUIRED
    packages = marker.with_name(f"{marker.name}.pkgs")
    try:
        marker.write_text("*** System restart required ***\n", encoding="utf-8")
        text = packages.read_text(encoding="utf-8", errors="replace") if packages.exists() else ""
        if "caramos-desktop" not in text.splitlines():
            gap = "" if not text or text.endswith("\n") else "\n"
            packages.write_text(f"{text}{gap}caramos-desktop\n", encoding="utf-8")
    except OSError as error:
        context.log(f"The restart is not asked for: {error}")
