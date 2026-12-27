"""Background system updates, one run (`caramos-ota --system-update`, caramos-ota-system-update.service).

The rules of what installs are in system_update_plan, the APT side in system_update_apt; this module is the run:
when it may start, which phase, the commands, and what it leaves behind.

The setting
    SYSTEM_UPDATES=yes|no in /etc/caramos-ota/auto-update.conf (auto_update.SETTINGS_FILE): on when absent or yes,
    off when no. On by default, as automatic updates of CaramOS themselves.

When it waits (skip_reason, exit code 0)
    The switch is off; the computer is on battery (no Mains power supply online, while there is one: a desktop has
    none and counts as plugged in); the connection of the default route is metered (NetworkManager). Nothing else
    happens then, and the timer tries again the next day.

Phases
    STATE_FILE keeps {"last_phase", "last_run", "failures", "last_cleanup", "waits", "kernel_since", "no_room", "upgrade_since"}. A run does "security" when the last
    one did "rest" or there was none, else "rest": a computer with 500 packages waiting gets the security ones first and
    the rest a part at a time. When the phase of this run has nothing to install, the other one is tried.

The run
    apt-get update; dpkg --configure -a when dpkg --audit reports a package half configured; apt-get --fix-broken
    install when dpkg --audit still reports one or apt-get check finds one broken, within the limits of the daily
    check's own repair (_fix_broken); the plan; apt-get install of the plan (behind systemd-inhibit, as that repair:
    shutdown and sleep wait, nothing else does). apt-get install
    marks the packages it is given as manually installed, and an upgrade must not change that: the auto marks that
    the packages had are put back afterwards (apt-mark auto), or autoremove would never again find what they pulled
    in. When the install ends with exit code 100 (a conflict in the set, a package that does not unpack), the list is
    split and each part tried once, so one bad package does not hold back the others; the part that fails is logged.

Once a week (CLEANUP_DAYS), and at each run while a kernel waits for a driver
    apt-get autoremove -y and flatpak uninstall --unused: what Mint Update's launcher did. Not after a failed install.
    No autoremove while a handover to the CaramOS packages has begun and not ended (auto_update.handover_begun): a cut
    before apt unpacked the metapackage leaves the others marked as automatically installed with nothing that needs
    them, and autoremove would take CaramOS away. The Flatpak part runs then, and the old kernels that autoremove names
    go when nothing else goes with them (handover_download._remove_old_kernels), as new ones keep coming; the cleanup
    counts as not done, so the next day's run looks again. The same on a computer that Linux Mint's own tool moved to
    Mint 27 (release.moved_by_mint): that tool removed the metapackage.
    They are marked as manually installed again instead (auto_update.keep_handover_packages): the start can have found
    apt busy, and an apt-get that ran then writes its own marks over those of the start.

The kernel
    It waits, and the other packages go in, while a module that DKMS builds on this computer does not build for the new
    kernel (dkms_trial) or could not be tried with it, and while / or /boot has no room for it (shortage). When the system
    disk lacks room without the kernel too, the small packages for which there is room go in (what_fits) and the others
    are not begun at all: dpkg would stay broken. Before anything waits for room, the downloads of what is installed long
    since go (drop_used_archives), as they do after each install. Why something waits is in STATE_FILE ("waits"), for the
    Update Center.
    When it has waited for a driver for some months, the session's notifier says so once ("kernel_since" in STATE_FILE).
    A new version of a driver's own package waits in the same way, with what brings it, while DKMS cannot build it for
    the kernels that are here; and it never goes in together with a new kernel, which was tried with the old version.
    A kernel that an earlier version took all the same, and that such a module keeps from being finished, is finished
    without it, and the computer goes on starting the kernel it runs (old_kernel).
    When the kernel group was installed, NOTICE_FILE gets one line, the release of the new kernel, for the session's
    notifier. Nothing here restarts the computer.

Busy
    APT or dpkg kept its lock longer than the lock timeout, or somebody holds the CaramOS update lock (an update of
    CaramOS, or the conversion of a Linux Mint computer, which installs packages in several steps): exit code 75
    (EXIT_RETRY), and the unit tries again 15 minutes later, as it does for automatic updates. This run only asks for
    that lock: it takes up to two hours, and the Update Center would be shut for as long.
    The same while the upgrade to the next CaramOS is being prepared, whose trial run begins anew when a package changes.
    Its window holds that lock for as long as it is open, so this waits for UPGRADE_DAYS at most ("upgrade_since" in
    STATE_FILE).
"""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import signal
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import auto_update, diskspace, own_apps
from .constants import EXIT_APT, EXIT_ERROR, EXIT_OK, STATE_DIR
from .errors import Stopped
from .logging_utils import log_error, log_info, log_warn
from .release import UPGRADE_LOCK, between_two_bases, moved_by_mint, waits_for_the_upgrade
from .system_update_apt import (APT_GET, auto_installed, build_packages, builds_drivers, candidate_kernel_release,
                                command, needs, restore_auto_command,
                                sources_by_size, without)
from .system_update_plan import (DKMS_FAILS, DKMS_NO_PREBUILT, DKMS_NOT_TRIED, NO_ROOM, NO_ROOM_KERNEL, PHASE_REST,
                                 PHASE_SECURITY, WOULD_REMOVE, Pkg, Plan, is_kernel_package, is_security,
                                 plan as make_plan, without_modules)

STATE_FILE = STATE_DIR / "system-update.json"
NOTICE_FILE = STATE_DIR / "reboot-required-notice"
POWER_SUPPLY = Path("/sys/class/power_supply")

# The unit's RestartForceExitStatus (as in auto_update): APT, dpkg or another CaramOS update was busy, try again later.
EXIT_RETRY = 75
APT_FAILED = 100   # apt-get's exit code for any error: a conflict, a broken package, a lock it could not take
CLEANUP_DAYS = 7
UPGRADE_DAYS = 3   # a window of the upgrade that is left open keeps the fixes away for no longer
DEFAULT_INITRAMFS = 128 * diskspace.MIB   # when that of the running kernel cannot be read
# Room kept on / without a new kernel. diskspace's own margin (1 GiB) is for a driver or a kernel: it would keep a security
# fix of 5 MB away from a computer with 900 MB free.
MARGIN = 256 * diskspace.MIB
# Room kept on a /var of its own, beyond the download: dpkg's status and lists of files, apt's caches.
VAR_MARGIN = 128 * diskspace.MIB
# Room kept beside the largest package while dpkg has its old and its new files on the disk.
UNPACK_MARGIN = 64 * diskspace.MIB
_stop_asked = False   # SIGTERM came in this run
OUTPUT_LINES = 12   # lines of a failed command's output that go to the log

# What apt and dpkg say when the lock timeout ran out.
LOCK_MESSAGES = ("Could not get lock", "Unable to acquire the dpkg frontend lock", "Unable to lock directory",
                 "frontend lock was locked by another process", "status database area is locked by another process")

# Shutting down or sleeping waits while the packages install; nothing else is held.
INHIBIT = ("systemd-inhibit", "--what=shutdown:sleep", "--who=CaramOS", "--why=Đang cài bản cập nhật hệ thống",
           "--mode=block")
DPKG_CONFIGURE = ("dpkg", "--configure", "-a", "--force-confdef", "--force-confold")
# apt's repair of what a killed dpkg left. New recommended packages do not come along: the handover to the CaramOS
# packages leaves them out on purpose, and this may finish a handover that was cut.
NO_RECOMMENDS = ("--no-install-recommends",)
REPAIR_OPTIONS = (*NO_RECOMMENDS, *own_apps.KEEP_UNNEEDED, *own_apps.DO_NOT_WAIT)
FLATPAK_UNUSED = ("flatpak", "uninstall", "--unused", "-y", "--noninteractive")

# The run without anyone to answer (as auto_update's UNATTENDED_ENV, without its APT_CONFIG: APT_GET has the options),
# and LC_ALL=C so that nmcli and apt speak the words that this module looks for.
COMMAND_ENV = {
    "DEBIAN_FRONTEND": "noninteractive",
    "DEBCONF_NONINTERACTIVE_SEEN": "true",
    "APT_LISTCHANGES_FRONTEND": "none",
    "UCF_FORCE_CONFFOLD": "1",
    "NEEDRESTART_SUSPEND": "1",
    "LC_ALL": "C",
}


class AptBusy(Exception):
    """APT or dpkg kept its lock for the whole lock timeout."""


@dataclass
class Snapshot:
    """What APT's cache says after apt-get update: the packages for the plan, the auto marks, the new kernel."""

    packages: list[Pkg]
    auto: set[str]
    kernel_release: str | None
    kernel_waits: str | None = None   # what choose() found out about the kernel; None when it did not come to it


# The setting -------------------------------------------------------------------------------------


def is_enabled(path: Path | None = None) -> bool:
    """System updates are on unless SYSTEM_UPDATES=no in /etc/caramos-ota/auto-update.conf."""

    return auto_update.setting_enabled(auto_update.SYSTEM_UPDATES_KEY, path)


def set_enabled(enabled: bool, path: Path | None = None) -> None:
    """Turn the updates on or off (root) in /etc/caramos-ota/auto-update.conf."""

    auto_update.write_setting(auto_update.SYSTEM_UPDATES_KEY, enabled, path)


def change_setting(enabled: bool, who: str = "", path: Path | None = None) -> None:
    """Turn background system updates on or off (root) and record who did it in the OTA log."""

    set_enabled(enabled, path)
    by = f" by {who}" if who else ""
    log_info(f"Background system updates turned {'on' if enabled else 'off'}{by} ({path or auto_update.SETTINGS_FILE})")


# Files -------------------------------------------------------------------------------------------


def _write_text(path: Path, text: str) -> None:
    """A new file renamed over the old one, readable by everyone."""

    path.parent.mkdir(parents=True, exist_ok=True)
    fd, staging = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(staging, 0o644)
        os.replace(staging, path)
    except BaseException:
        Path(staging).unlink(missing_ok=True)
        raise


def load_state(path: Path | None = None) -> dict[str, Any]:
    try:
        data = json.loads((path or STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(state: dict[str, Any], path: Path | None = None) -> None:
    _write_text(path or STATE_FILE, json.dumps(state, indent=2) + "\n")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp() -> str:
    return _now().isoformat(timespec="seconds")


def _age(stamp: Any) -> timedelta | None:
    """How long ago a stamp of this module was; None when it is missing or unreadable."""

    try:
        return _now() - datetime.fromisoformat(str(stamp))
    except ValueError:
        return None


# The commands ------------------------------------------------------------------------------------


def run_command(command_line: list[str], *, timeout: int | None = None) -> tuple[int, str]:
    """(exit code, output with stderr) of a command: the one place where this module starts a process."""

    try:
        result = subprocess.run(command_line, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, errors="replace", timeout=timeout,
                                env={**os.environ, **COMMAND_ENV}, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        return EXIT_ERROR, str(exc)
    return result.returncode, result.stdout or ""


def _tail(output: str) -> str:
    return " | ".join(output.strip().splitlines()[-OUTPUT_LINES:])


def _step(command_line: list[str], what: str) -> tuple[int, str]:
    """run_command for the steps that need dpkg's lock: AptBusy when the lock timeout ran out."""

    code, output = run_command(command_line)
    if code != 0 and any(message in output for message in LOCK_MESSAGES):
        raise AptBusy(what)
    return code, output


# What stops a run now ----------------------------------------------------------------------------


def on_ac_power(root: Path | None = None) -> bool:
    """Plugged in: any Mains supply is online, or there is no Mains supply at all (a desktop computer)."""

    try:
        supplies = sorted((root or POWER_SUPPLY).iterdir())
    except OSError:
        return True
    mains = []
    for supply in supplies:
        try:
            if (supply / "type").read_text(encoding="utf-8").strip() == "Mains":
                mains.append((supply / "online").read_text(encoding="utf-8").strip() == "1")
        except (OSError, UnicodeDecodeError):
            continue
    return not mains or any(mains)


def _default_devices(output: str) -> set[str]:
    """The devices of the default routes (`ip -o route show default`: "default via 10.0.0.1 dev wlan0 ...")."""

    devices = set()
    for line in output.splitlines():
        fields = line.split()
        if "dev" in fields and fields.index("dev") + 1 < len(fields):
            devices.add(fields[fields.index("dev") + 1])
    return devices


def metered() -> bool:
    """NetworkManager says the connection of the default route is metered ("yes", also the guessed one).

    False when nmcli fails (no NetworkManager) or there is no default route.
    """

    code, output = run_command(["nmcli", "-t", "-f", "GENERAL.DEVICE,GENERAL.METERED", "dev", "show"], timeout=10)
    if code != 0:
        return False
    states: dict[str, str] = {}
    device = ""
    for line in output.splitlines():
        key, _, value = line.partition(":")
        if key == "GENERAL.DEVICE":
            device = value.strip()
        elif key == "GENERAL.METERED" and device:
            states[device] = value.strip().lower()
    if not any("yes" in state for state in states.values()):
        return False
    code, routes = run_command(["ip", "-o", "route", "show", "default"], timeout=10)
    if code != 0:
        return False
    return any("yes" in states.get(device, "") for device in _default_devices(routes))


UPGRADE_WAITS = "this computer is about to be upgraded to the next CaramOS"


def skip_reason() -> str | None:
    """Why this run does nothing (for the log); None when it can go on."""

    if waits_for_the_upgrade():
        return UPGRADE_WAITS
    if not is_enabled():
        return f"system updates are off ({auto_update.SETTINGS_FILE})"
    if not on_ac_power():
        return "the computer is on battery"
    if metered():
        return "the connection is metered"
    if between_two_bases():
        return "Linux Mint's upgrade tool changed the package sources to Mint 27 and did not finish"
    return None


# The plan ----------------------------------------------------------------------------------------


def read_cache() -> Snapshot:
    """Open APT's cache (after apt-get update) and read what the plan and the run need."""

    import apt

    cache = apt.Cache()
    return Snapshot(build_packages(cache), auto_installed(cache), candidate_kernel_release(cache))


def _skipped_text(pkg: Pkg, reason: str) -> str:
    """A skipped package for the log: "openssl [security] (would-remove: needs opensc from the CaramOS PPA)"."""

    if reason == WOULD_REMOVE:
        # Pkg.removes has the packages that would go, or one sentence in brackets (system_update_apt).
        sentence = pkg.removes[0].startswith("(")
        reason += ": " + (pkg.removes[0].strip("()") if sentence else "removes " + ", ".join(pkg.removes))
    return f"{pkg.name}{' [security]' if is_security(pkg) else ''} ({reason})"


def _log_plan(phase: str, result: Plan, packages: list[Pkg]) -> None:
    log_info(f"System update ({phase}): {len(result.install)} to install, {len(result.deferred)} for a later run, "
             f"{len(result.skipped)} skipped")
    if result.skipped:
        by_name = {pkg.name: pkg for pkg in packages}
        log_info("System update skipped: " + ", ".join(_skipped_text(by_name[name], reason)
                                                       for name, reason in sorted(result.skipped.items())))


def reckon(names: list[str]) -> diskspace.Needs | None:
    """What the install of these packages takes; None when nobody can tell."""

    try:
        import apt

        return needs(apt.Cache(), names)
    except Exception as exc:  # noqa: BLE001
        log_warn(f"System update: could not reckon what the install takes ({type(exc).__name__}: {exc})")
        return None


def shortage(need: diskspace.Needs | None) -> list[diskspace.Shortage]:
    """The file systems without room for the install. None when nobody can tell: a wrong estimate must not keep the
    security updates away."""

    if need is None:
        return []
    try:
        archives = str(archives_folder())
        try:
            initramfs = os.stat(f"/boot/initrd.img-{os.uname().release}").st_size
        except OSError:
            initramfs = DEFAULT_INITRAMFS
        # A new version of a driver that DKMS builds takes the room of a kernel: the build and the linked modules, which
        # are in no Installed-Size (about 200 MB for NVIDIA 580).
        large = need.kernels or need.drivers
        margin = max(diskspace.ROOT_MARGIN if large else MARGIN, need.twice + UNPACK_MARGIN)
        if not large:
            # A small fix can make the start image of the running kernel again: the old one stays until the new one is
            # whole, and its files lie in /var/tmp meanwhile, 1.4 times as much. That comes after the unpacking, in the
            # room of the margin, so only what the margin lacks is asked for on top (diskspace adds it to /boot, which
            # counts here when it is on the same disk as /). The whole image on top kept every fix away below 367 MB. Not
            # less than that for a large image either: above some 195 MB that ran out of room in the middle.
            initramfs = max(0, initramfs * 5 // 2 + UNPACK_MARGIN - margin)
        return [one for one in diskspace.shortages(need, archives, initramfs, margin=margin, archives_margin=VAR_MARGIN)
                if need.kernels or one.path != "/boot"]
    except Exception as exc:  # noqa: BLE001
        log_warn(f"System update: could not look at the free space ({type(exc).__name__}: {exc})")
        return []


def archives_folder() -> Path:
    import apt_pkg

    return Path(apt_pkg.config.find_dir("Dir::Cache::Archives") or "/var/cache/apt/archives")


def drop_used_archives(folder: Path | None = None) -> int:
    """Delete the downloads in apt's folder whose very version is installed, and return their bytes. apt-get keeps what
    it has installed, so on a nearly full computer the fixes themselves used up the room for the next ones. Not
    `apt-get clean`: what a handover has downloaded for the next start lies there too, and it is not installed yet. Nor
    is what a cut left half installed, which the repair needs. And nothing that a prepared handover counts on, also when
    it is installed by now: it installs some packages again, and does not begin with one file less. apt's own lock is held meanwhile; when another program
    has it, nothing goes. Never raises."""

    freed = 0
    try:
        folder = folder or archives_folder()
        code, output = run_command(["dpkg-query", "-W", "-f=${db:Status-Status}\t${Package}_${Version}_${Architecture}\n"])
        if code != 0:
            return 0
        done = {name.replace(":", "%3a") + ".deb" for status, _tab, name in
                (line.partition("\t") for line in output.splitlines()) if status == "installed"}
        from . import handover_download   # only here, as in handover_prepared()

        done -= handover_download.prepared_files()
        with open(folder / "lock", "a", encoding="utf-8") as lock:
            fcntl.lockf(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            for path in sorted(folder.glob("*.deb")):
                if path.name in done and path.is_file() and not path.is_symlink():
                    size = path.stat().st_size
                    path.unlink()
                    freed += size
    except Exception as exc:  # noqa: BLE001 - without it the run goes on as before
        log_warn(f"System update: the downloads of installed packages stay ({type(exc).__name__}: {exc})")
    if freed:
        log_info(f"System update: {freed // diskspace.MIB} MiB of downloads that are installed already removed")
    return freed


def lacking_room(names: list[str], need: diskspace.Needs | None) -> list[diskspace.Shortage]:
    """shortage(), asked again when the downloads of installed packages could go, and once more when apt's whole cache
    could be emptied after that (empty_apt_cache). `need` is reckon(names); it leaves out what apt had fetched already,
    so it is reckoned anew once that is gone and has to be fetched again."""

    lacking = shortage(need)
    if lacking and drop_used_archives():
        lacking = shortage(need)
    if lacking and empty_apt_cache():
        lacking = shortage(reckon(names))
    return lacking


def empty_apt_cache() -> bool:
    """apt-get clean, before a run says that there is no room: apt-get keeps every file it fetched, and each run left
    some for good. True when there was something to empty and it went. Not while the handover to
    the CaramOS packages has begun, nor on a computer that Mint's own tool is moving: those fetch their packages first
    and install them later. Nor while a handover is downloaded and not begun
    (handover_prepared): its packages wait in the same folder for the next start."""

    if auto_update.handover_begun() or handover_prepared() or moved_by_mint() or between_two_bases():
        return False
    try:
        archives = archives_folder()
        if not any(archives.glob("*.deb")):
            return False
        code, output = _step([*APT_GET, "clean"], "apt-get clean")
    except AptBusy:
        return False
    except Exception as exc:  # noqa: BLE001
        log_warn(f"System update: could not look at apt's cache ({type(exc).__name__}: {exc})")
        return False
    if code != 0:
        log_warn(f"System update: apt-get clean failed (exit code {code}): {_tail(output)}")
        return False
    log_info("System update: apt's cache emptied, as there was not room enough")
    return True


def handover_prepared() -> bool:
    """The handover to the CaramOS packages is downloaded for the next start (handover_download.STATE is there). True
    when that cannot be told, so that its downloads stay."""

    try:
        from . import handover_download

        return handover_download.STATE.exists()
    except Exception:  # noqa: BLE001
        return True


def what_fits(names: list[str]) -> list[str]:
    """Of these packages, for which together the disk has no room, as many as it has room for, the small ones first: on
    a computer with 300 MB free a fix of 1 MB does not wait for the 200 MB of an office suite. [] when none fits or
    nobody can tell."""

    try:
        import apt

        groups = sources_by_size(apt.Cache(), names)
    except Exception as exc:  # noqa: BLE001
        log_warn(f"System update: could not reckon what fits on the disk ({type(exc).__name__}: {exc})")
        return []

    def fits(count: int) -> bool:
        need = reckon([name for group in groups[:count] for name in group])
        return need is not None and not shortage(need)

    low, high = 0, len(groups)   # the first `low` groups fit, all `high` do not
    while high - low > 1:
        middle = (low + high) // 2
        low, high = (middle, high) if fits(middle) else (low, middle)
    return sorted(name for group in groups[:low] for name in group)


def _trial() -> Any:
    """dkms_trial, loaded only here: this module loads before caramos-ota updates itself, and a fault in a new file must
    not keep that update away (test_self_update_gate)."""

    from . import dkms_trial

    return dkms_trial


def _old_kernel(step: str, *args: Any, default: Any = None) -> Any:
    """A function of old_kernel, loaded only here for the same reason as dkms_trial. When it fails, the run goes on as
    without it."""

    try:
        from . import old_kernel

        return getattr(old_kernel, step)(*args)
    except Exception as exc:  # noqa: BLE001
        log_warn(f"System update: old_kernel.{step} failed ({type(exc).__name__}: {exc})")
        return default


def _sweep() -> None:
    """What a trial left that was killed."""

    try:
        _trial().sweep()
    except Exception as exc:  # noqa: BLE001
        log_warn(f"System update: old trials of DKMS modules cannot be removed ({type(exc).__name__}: {exc})")


def kernel_waits_for(snapshot: Snapshot, names: list[str]) -> str:
    """Why the kernel of this plan has to wait (Plan.skipped), or "": what cannot be seen from the packages alone."""

    kernel = [name for name in names if is_kernel_package(name)]
    if not kernel:
        return ""
    need = reckon(kernel)
    if lacking := lacking_room(kernel, need):   # before the trial, which needs room itself
        return f"{NO_ROOM_KERNEL}: {diskspace.detail(lacking)}"
    # The kernels that really come: a computer on Ubuntu's first list (6.8) does not get the one of the HWE list.
    releases = need.kernels if need else tuple(filter(None, [snapshot.kernel_release]))
    if releases:
        snapshot.kernel_release = releases[-1]   # what the log and the restart notice name
    try:
        failing = sorted({module for release in releases for module in _trial().failing(
            release, apt_get=APT_GET, stop_asked=lambda: _stop_asked)})
    except Stopped:
        raise
    except Exception as why:  # noqa: BLE001 - dkms_trial.NotTried, or that module is broken itself
        return f"{DKMS_NOT_TRIED}: {why or type(why).__name__}"
    return f"{DKMS_FAILS}: {', '.join(failing)}" if failing else ""


def _drivers_wait(result: Plan) -> Plan:
    """The plan without the new versions of drivers that DKMS cannot build for the kernels that are here."""

    try:
        if not result.install or not _trial().AUTOINSTALLER.exists():
            return result
        import apt

        cache = apt.Cache()
        drivers = builds_drivers(cache, result.install)
        if not drivers:
            return result
        if any(is_kernel_package(name) for name in result.install):
            out, why = drivers, f"{DKMS_NOT_TRIED}: with the new kernel, a later run"
        else:
            running, newest = os.uname().release, _old_kernel("_newest", default="")
            # With DKMS's switch the newest one is skipped when a driver does not build: this version may be the cure.
            skips = _old_kernel("skips", default=False)
            kernels = [running, *([newest] if newest and newest != running and not skips else [])]
            try:
                out = _trial().failing_packages(drivers, kernels, apt_get=APT_GET, stop_asked=lambda: _stop_asked)
                why = DKMS_FAILS
            except Stopped:
                raise
            except Exception as error:  # noqa: BLE001 - dkms_trial.NotTried
                out, why = drivers, f"{DKMS_NOT_TRIED}: {error or type(error).__name__}"
        if out:
            rest = without(cache, result.install, out)
            result.skipped.update({name: why if name in out else f"needs {', '.join(out)}"
                                   for name in result.install if name not in rest})
            result.install = rest
    except Stopped:
        raise
    except Exception as error:  # noqa: BLE001
        log_warn(f"System update: the new versions of drivers cannot be looked at ({type(error).__name__}: {error})")
    return result


def choose(snapshot: Snapshot, last_phase: Any) -> tuple[str, Plan] | None:
    """(phase, plan) of this run: "security" after "rest" or a first run, else "rest"; the other phase when the
    first has nothing to install; None when neither has."""

    first = PHASE_REST if last_phase == PHASE_SECURITY else PHASE_SECURITY
    other = PHASE_SECURITY if first == PHASE_REST else PHASE_REST
    running = os.uname().release
    for phase in (first, other):
        result = make_plan(snapshot.packages, phase=phase, running_kernel=running)
        if any(is_kernel_package(name) for name in result.install):
            snapshot.kernel_waits = kernel_waits_for(snapshot, result.install)
            if snapshot.kernel_waits:
                result = make_plan(snapshot.packages, phase=phase, running_kernel=running,
                                   kernel_waits_for=snapshot.kernel_waits)
        elif any(is_kernel_package(name) for name in result.skipped):
            # For a reason of the packages (held, NVIDIA): what an earlier run found is over.
            nvidia = [name.removeprefix("nvidia-dkms-") for name in without_modules(snapshot.packages)]
            snapshot.kernel_waits = f"{DKMS_NO_PREBUILT}: {', '.join(f'NVIDIA {one}' for one in nvidia)}" if nvidia else ""
        result = _drivers_wait(result)
        _log_plan(phase, result, snapshot.packages)
        if result.install:
            return phase, result
    return None


# The install -------------------------------------------------------------------------------------


def split_for_retry(names: list[str]) -> list[list[str]]:
    """The parts of an install that failed with exit code 100: the other packages in two halves, and the kernel group,
    which is never split (a kernel without its modules left dpkg broken), as a part of its own."""

    kernel = [name for name in names if is_kernel_package(name)]
    others = [name for name in names if not is_kernel_package(name)]
    middle = (len(others) + 1) // 2
    return [part for part in (others[:middle], others[middle:], kernel) if part]


def _install(names: list[str]) -> int:
    code, output = _step([*INHIBIT, *command(Plan(install=list(names)))], "apt-get install")
    if code != 0:
        log_warn(f"System update: apt-get install of {len(names)} package(s) failed (exit code {code}): {_tail(output)}")
    return code


def install_all(names: list[str], installed: list[str]) -> list[str]:
    """Install the plan; the names that did were added to `installed`, the names that failed are returned."""

    if not names:
        return []
    code = _install(names)
    if code == 0:
        installed.extend(names)
        return []
    if code != APT_FAILED:
        log_error(f"System update: the install failed (exit code {code}); no retry")
        return list(names)
    parts = split_for_retry(names)
    if len(parts) < 2:
        log_error(f"System update: the install failed (exit code {code}) and cannot be split: {', '.join(names)}")
        return list(names)
    log_warn(f"System update: the install failed (exit code {code}); trying {len(parts)} parts, once each")
    failed: list[str] = []
    for part in parts:
        part_code = _install(part)
        if part_code == 0:
            installed.extend(part)
        else:
            log_error(f"System update: this part failed (exit code {part_code}): {', '.join(part)}")
            failed.extend(part)
    return failed


def restore_auto_marks(installed: list[str], auto: set[str]) -> None:
    """apt-get install marked what it was given as manual: the packages that were auto before are auto again."""

    names = sorted(set(installed) & auto)
    if not names:
        return
    code, output = run_command(restore_auto_command(names))
    if code != 0:
        log_warn(f"System update: could not restore the auto marks of {len(names)} package(s) "
                 f"(exit code {code}): {_tail(output)}")


def write_reboot_notice(plan: Plan, installed: list[str], release: str | None, path: Path | None = None) -> None:
    """When the whole kernel group is in, one line with the new release for the session's notifier."""

    group = [name for name in plan.install if is_kernel_package(name)]
    if not (plan.reboot_needed_if_installed and group and set(group) <= set(installed)):
        return
    if not release:
        log_warn("System update: the kernel group was installed but the release of the new kernel is not known; "
                 "no restart notice")
        return
    _write_text(path or NOTICE_FILE, release + "\n")
    log_info(f"System update: kernel {release} installed; a restart finishes it")


# Before the plan and after it --------------------------------------------------------------------


def _unfinished() -> bool:
    """dpkg --audit names a package that is not completely installed."""

    return bool(run_command(["dpkg", "--audit"])[1].strip())


def prepare() -> int | None:
    """apt-get update, and what puts right a dpkg that was cut off: None when the run can go on, else its exit code."""

    code, output = _step([*APT_GET, "update"], "apt-get update")
    if code != 0:
        # apt-get update exits 100 when any one source fails (a third-party repository that is down, a Release file
        # "not valid yet" just after it was published): the lists of the other sources are fresh and the failed one
        # keeps its old list, so the run goes on, as unattended-upgrades does.
        log_warn(f"System update: apt-get update reported errors (exit code {code}); going on with the lists there "
                 f"are: {_tail(output)}")
    unconfigured = False
    if _unfinished():
        log_warn("System update: dpkg is left half configured; running dpkg --configure -a first")
        code, output = _step(list(DPKG_CONFIGURE), "dpkg --configure -a")
        # Not on Mint 27, where Mint's own tool moved the computer: this caramos-ota pins no kernel of another base.
        if code != 0 and not moved_by_mint() and _old_kernel("free", run_command):
            code, output = _step([*INHIBIT, *DPKG_CONFIGURE], "dpkg --configure -a")
        if code != 0:
            # Also when a package was unpacked and what it needs is still old or half installed: apt's repair is the way
            # out of that.
            log_warn(f"System update: dpkg --configure -a failed (exit code {code}): {_tail(output)}")
            unconfigured = True
    why = _fix_broken()
    if why:
        # Not a failure: another part of CaramOS gets the computer out of it. The plan waits too, since any apt-get
        # install would bring the refused packages along, or be refused itself.
        log_warn(f"System update waits: packages are left half installed, and this run may not repair them: {why}. "
                 "The daily check repairs those of CaramOS, together with caramos-ota's next version if they need it")
        return EXIT_OK
    if unconfigured and _unfinished():
        log_error("System update: dpkg cannot finish the packages that are left half configured; nothing is installed")
        return EXIT_ERROR
    return None


def _fix_broken() -> str:
    """Repair what a dpkg killed in the middle of a package left (a power cut, a shutdown that waited too long): that
    package half installed, others in two versions. Until --fix-broken has run, apt refuses every install, those of
    CaramOS too. "" when there is nothing to repair or it was tried, else why this run may not do it.

    dpkg --audit and apt-get check are both asked: the first is silent about two versions side by side, the second
    about a half-installed package that apt has an archive for.

    What apt would do is simulated first, and has to be within the limits of the daily check's repair (unfinished.py):
    no package removed, caramos-ota left to its self-update, and no package of the CaramOS PPA above the version that
    the installed caramos-ota lists. The PPA may have a release already whose turn has not come here, or that was
    stopped. Such a computer is repaired by the daily check, which takes caramos-ota's next version and those packages
    together, or by this run once caramos-ota has gone up."""

    if not _unfinished() and _step([*APT_GET, "check"], "apt-get check")[0] == 0:
        return ""
    simulation = own_apps.simulate([], fix_broken=True, options=NO_RECOMMENDS)
    if not simulation.ok:
        log_warn(f"System update: apt cannot repair the packages that are left half installed: {simulation.words}")
        return ""
    if not simulation.installs and not simulation.removes:
        return ""
    why = _refusal(simulation)
    if why:
        return why
    log_warn("System update: packages are left half installed; running apt-get --fix-broken install first: "
             + ", ".join(f"{name} {version}" for name, version in sorted(simulation.installs.items())))
    code, output = _step([*INHIBIT, *APT_GET, *REPAIR_OPTIONS, "--fix-broken", "install", "--no-remove", "-y"],
                         "apt-get --fix-broken install")
    if code != 0:
        log_error(f"System update: apt-get --fix-broken install failed (exit code {code}): {_tail(output)}")
    return ""


def _refusal(simulation: own_apps.Simulation) -> str:
    """own_apps.refusal of a repair; also the reason why it cannot be asked."""

    try:
        from .release_packages import load   # as in own_apps: a broken list stops this step only

        # Without a list of the PPA apt has nothing from there, and Ubuntu's packages can be repaired.
        candidates = own_apps.ppa_candidates(simulation.installs) if own_apps.ppa_package_names() else {}
        return own_apps.refusal(simulation, set(), load(), own_apps.installed_engine(), candidates)
    except Exception as error:  # noqa: BLE001 - what cannot be judged is not installed
        return str(error) or type(error).__name__


def cleanup_due(state: dict[str, Any]) -> bool:
    if str(state.get("waits") or "").startswith(f"{DKMS_FAILS}: "):
        return True   # the driver can be what an app left that was removed (VirtualBox): without it the kernel comes
    age = _age(state.get("last_cleanup"))
    return age is None or age > timedelta(days=CLEANUP_DAYS)


def cleanup(state: dict[str, Any]) -> None:
    """The weekly cleanup; last_cleanup is set when autoremove worked, else the next run tries again."""

    begun = auto_update.handover_begun()
    no_autoremove = begun or moved_by_mint()
    if no_autoremove:
        why = ("while the handover to the CaramOS packages has not ended" if begun
               else "on a computer that Linux Mint's own tool moved to Mint 27")
        log_info(f"System update: no apt-get autoremove {why}: it could remove them")
        if begun:
            auto_update.keep_handover_packages()
        # Only the old kernels that autoremove names, when nothing else goes with them: this update goes on installing
        # new ones, and a handover that never ends would fill a small /boot.
        try:
            from . import handover_download

            handover_download._remove_old_kernels(who="System update")
        except SystemExit:
            # A shutdown asked meanwhile, and apt-get is done (stopping.py). This update finishes first, as in run().
            log_warn("System update: asked to stop; finishing first")
        except Exception as error:  # noqa: BLE001 - the rest of the cleanup goes on
            log_warn(f"System update: the old kernels cannot be removed ({error or type(error).__name__})")
    else:
        # apt keeps the running kernel and the newest other one. The one that the boot menu starts because of a driver is
        # neither, when the person has started a newer one this once.
        kept = _old_kernel("kept", default="")
        keep = ["-o", "APT::NeverAutoRemove::=^linux-.*-" + kept.replace(".", r"\.") + "$"] if kept else []
        code, output = _step([*APT_GET, *keep, "autoremove", "-y"], "apt-get autoremove")
        if code != 0:
            log_warn(f"System update: apt-get autoremove failed (exit code {code}): {_tail(output)}")
            return
        log_info("System update: apt-get autoremove done")
    if shutil.which("flatpak"):
        code, output = run_command(list(FLATPAK_UNUSED))
        if code != 0:
            log_warn(f"System update: flatpak uninstall --unused failed (exit code {code}): {_tail(output)}")
        else:
            log_info("System update: unused Flatpak runtimes removed")
    if not no_autoremove:
        state["last_cleanup"] = _stamp()


# The run -----------------------------------------------------------------------------------------


def _upgrade_at_work() -> bool:
    """The upgrade is being prepared or its window is open, and this has not waited for it for UPGRADE_DAYS already."""

    if not auto_update.ota_busy(UPGRADE_LOCK):
        return False
    state = load_state()
    age = _age(state.get("upgrade_since"))
    if age is None:
        state["upgrade_since"] = _stamp()
        try:
            save_state(state)
        except OSError as exc:
            log_warn(f"System update: cannot write {STATE_FILE} ({exc})")
        return True
    return timedelta(0) <= age < timedelta(days=UPGRADE_DAYS)


def _finish(state: dict[str, Any], failed: bool) -> int:
    state["last_run"] = _stamp()
    state["failures"] = int(state.get("failures") or 0) + 1 if failed else 0
    try:
        save_state(state)
    except OSError as exc:
        log_warn(f"System update: cannot write {STATE_FILE} ({exc})")
    return EXIT_ERROR if failed else EXIT_OK


def _note_waits(state: dict[str, Any], snapshot: Snapshot) -> None:
    """state["waits"]: why the kernel waits. A run of the other phase does not come to the kernel; what the last one
    found stands then, as long as a new kernel is there. When no kernel waits, the one that is there can still be kept
    back for a driver (old_kernel). state["kernel_since"]: since when it waits, for whatever reason."""

    why = snapshot.kernel_waits
    kernel_there = any(is_kernel_package(pkg.name) and pkg.candidate != pkg.installed for pkg in snapshot.packages)
    not_asked = why is None and kernel_there
    if why is None:
        why = str(state.get("waits") or "")
        if not (kernel_there and why.startswith((f"{DKMS_FAILS}: ", f"{DKMS_NO_PREBUILT}: ", f"{NO_ROOM_KERNEL}: "))):
            why = ""
    if not why and (kept_for := _old_kernel("waiting_for", default=[])):
        why = f"{DKMS_FAILS}: {', '.join(kept_for)}"
    state["waits"] = why
    if why:
        state.setdefault("kernel_since", _stamp())
    elif not not_asked:
        state.pop("kernel_since", None)


def _room_waits(state: dict[str, Any], phase: str, why: str = "") -> None:
    """state["no_room"]: {phase: "no-room: / 740"}, the kinds of fixes that wait for room, so that a run of the other kind
    that fits does not take the reason away: up to 1.7.0.3 the Update Center told of a waiting security fix only every
    other day. state["waits"] shows one of them, also when the kernel waits for a reason of its own: the words for that
    one end with "Other fixes still install as usual"."""

    waiting = state.get("no_room") if isinstance(state.get("no_room"), dict) else {}
    waiting = {key: str(value) for key, value in waiting.items() if key != phase and value}
    if why:
        waiting[phase] = why
    if waiting:
        state["no_room"] = waiting
    else:
        state.pop("no_room", None)
    if waiting or str(state.get("waits") or "").startswith(f"{NO_ROOM}: "):
        state["waits"] = why or next(iter(waiting.values()), "")


def _update() -> int:
    state = load_state()
    state.pop("upgrade_since", None)
    _sweep()
    stopped = prepare()
    if stopped is not None:
        _finish(state, stopped != EXIT_OK)
        return stopped
    if waits_for_the_upgrade():   # somebody clicked while the lists came
        log_info(f"System update stops: {UPGRADE_WAITS}")
        return _finish(state, failed=False)
    if not moved_by_mint():
        _old_kernel("hold", run_command)    # a kernel finished by hand without the driver of the running one
    _old_kernel("look_again", run_command)
    snapshot = read_cache()
    failed = False
    chosen = choose(snapshot, state.get("last_phase"))
    _note_waits(state, snapshot)
    if chosen is None:
        log_info("System update: nothing to install")
        state.pop("no_room", None)
    else:
        phase, result = chosen
        if phase != (PHASE_REST if state.get("last_phase") == PHASE_SECURITY else PHASE_SECURITY):
            _room_waits(state, PHASE_REST if phase == PHASE_SECURITY else PHASE_SECURITY)   # it had nothing to install
        lacking = lacking_room(result.install, reckon(result.install))
        if lacking and any(is_kernel_package(name) for name in result.install):
            # The kernel is the largest part of it: without it the security fixes may fit.
            state["waits"] = f"{NO_ROOM_KERNEL}: {diskspace.detail(lacking)}"
            result = make_plan(snapshot.packages, phase=phase, running_kernel=os.uname().release,
                               kernel_waits_for=state["waits"])
            result = _drivers_wait(result)
            _log_plan(phase, result, snapshot.packages)
            lacking = shortage(reckon(result.install)) if result.install else []
        _room_waits(state, phase, f"{NO_ROOM}: {diskspace.detail(lacking)}" if lacking else "")
        if lacking:
            some = what_fits(result.install)
            log_error(f"System update: no room for {len(result.install)} package(s) ({diskspace.detail(lacking)} MiB "
                      f"missing); {len(some) or 'nothing'} of them {'go in' if some else 'is installed'}")
            if not some:
                state["last_phase"] = phase   # the next run looks at the other one: its small fixes may fit
                if cleanup_due(state):
                    try:
                        cleanup(state)
                    except AptBusy:     # the turn above is written down all the same
                        log_info("System update: APT is busy, the cleanup waits for the next run")
                return _finish(state, failed=True)
            result.install = some
            result.reboot_needed_if_installed = False
        installed: list[str] = []
        try:
            failed = bool(install_all(result.install, installed))
        finally:
            restore_auto_marks(installed, snapshot.auto)
        if installed:
            drop_used_archives()   # apt-get keeps them: more than 1 GB after one large run
        if any(is_kernel_package(name) for name in installed):
            _old_kernel("look_again", run_command)     # the restart that the notice asks for starts this kernel then
            _note_waits(state, snapshot)
        state["last_phase"] = phase
        write_reboot_notice(result, installed, snapshot.kernel_release)
        log_info(f"System update ({phase}): {len(installed)} package(s) installed"
                 + (", some failed" if failed else ""))
    if not failed and cleanup_due(state):
        try:
            cleanup(state)
        except AptBusy:
            log_info("System update: APT is busy, the cleanup waits for the next run")
    return _finish(state, failed)


def run() -> int:
    """`caramos-ota --system-update` (caramos-ota-system-update.service, root, init_log done)."""

    why = skip_reason()
    if why is not None:
        log_info(f"System update skipped: {why}")
        print(f"System update skipped: {why}")
        return EXIT_OK
    if auto_update.ota_busy():
        log_info("System update waits: another program holds the CaramOS update lock; trying again in 15 minutes")
        return EXIT_RETRY
    if _upgrade_at_work():
        log_info("System update waits: the upgrade to the next CaramOS is being prepared; trying again in 15 minutes")
        return EXIT_RETRY
    # Shutting down now (systemctl sends SIGTERM to this process only, KillMode=mixed): the install finishes first,
    # within the unit's TimeoutStopSec, as an interrupted dpkg would break later updates.
    global _stop_asked

    def asked_to_stop(*_args: Any) -> None:
        global _stop_asked
        _stop_asked = True   # no trial begins any more
        log_warn("System update: asked to stop; finishing first")

    _stop_asked = False
    previous = signal.signal(signal.SIGTERM, asked_to_stop)
    try:
        return _update()
    except Stopped:
        log_info("System update: the computer goes off while the drivers are tried with the new kernel; nothing is "
                 "installed, the next run tries again")
        return EXIT_OK
    except AptBusy as exc:
        log_info(f"System update waits: APT or dpkg is busy ({exc}); trying again in 15 minutes")
        return EXIT_RETRY
    finally:
        signal.signal(signal.SIGTERM, previous)
