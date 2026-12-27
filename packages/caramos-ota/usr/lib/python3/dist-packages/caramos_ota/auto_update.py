"""Automatic updates ("Tự động cập nhật"): new CaramOS versions install by themselves, and every user who is logged in
is told afterwards. On by default; the Update Center has the switch.

The setting
    SETTINGS_FILE, AUTO_UPDATE=yes or no, which `sudo caramos-ota --auto-update on|off` writes, and the Update Center's
    switch through pkexec and HELPER (polkit action net.vietnamlinuxfamily.caramos-ota.auto-update: administrators
    only). Without the file, or with a value it cannot read, automatic updates are on: new installs and computers that
    update to this version have them on.

When an update installs
    caramos-ota-check.timer runs caramos-ota-check.service once a day (`caramos-ota --check`, which finds the update
    and writes it into state.json). When that check succeeds, its OnSuccess= starts UNIT, which runs
    `caramos-ota --auto-upgrade` (run() below) as root: migrations change the settings of each user, as an update from
    the Update Center does. With automatic updates on and an update waiting, run() starts
    `caramos-ota --upgrade --yes --unattended`, the Update Center's own update, without questions (UNATTENDED_ENV: no
    debconf questions, dpkg keeps configuration files an administrator changed), at a low priority (see the unit),
    while a logind lock asks anyone who shuts the computer down to wait.

When it waits (skip_reason)
    On the live USB; when / is an overlay (CaramOS Doanh nghiệp's frozen shared computers); on a metered connection
    (NetworkManager); on battery under MIN_BATTERY percent; when the disks lack room (caramos_ota.diskspace, Driver
    Check's check); when APT or dpkg is busy, or another caramos-ota run holds the lock (an update started in the
    Update Center): then systemd tries again 15 minutes later (EXIT_RETRY, see the unit); when the last automatic try
    that ran of the same update failed, however many checks skipped it since and why, until a run by hand gets past it
    (cli.offer_what_is_left) or another update comes (record's failed); when the update changes open desktops and
    someone is logged in to one (below). Nothing else happens then. At the next login the Update Center opens on the
    update, with its Update button and why it waited, only when the user must act (the last try failed, the starts gave
    up, the disk is full); for the reasons that pass by themselves the login says nothing, and a notification after
    three days (caramos_ota_notifier, since 1.5.2.8). On the live USB and a frozen drive nothing opens by itself.

    A step of the update can wait too, for a reason only it knows (caramos_ota_update.pending: its turn in the rollout
    has not come, its packages are not published yet). The other steps install, the update ends with EXIT_PENDING, and
    the try is recorded as skipped with that step's reason (pending_reason): no failure, no result for the users, and
    the next daily check tries again (when APT is busy, 15 minutes later). At a start BOOT_FLAG is removed: it counts
    starts, so each would show the update screen, and three that only waited would give the update up.

    The step that hands the computer over to the packages (caramos_ota.handover) is asked before a start is promised:
    run() lets it put everything on the disk (handover_download.prepare), after the conditions above, except that a
    full disk is asked again once the step has made room. A step that waits or has an error does not hold the other
    changes. When it is the only one left, its reason is recorded and nothing runs, or its error is told, once per
    release, and each check asks it again: a mirror or the network may only have failed for a moment. When the step
    itself failed in an update, this release does not try it again by itself (failed_before). After its installation
    has begun (handover.begun), nothing else of the plan runs before its end, and a failure does not keep the next
    check from trying it again. With automatic updates off nothing is fetched; a step that waits for its turn is
    recorded at every check (record_turn), so that the login does not offer it yet. On a computer that runs on
    packages already the step does nothing, and the update goes as one without it.

Open desktops
    A migration that would change what someone sees on an open desktop (the panel rebuilt, the wallpaper, Fcitx
    restarted, `dconf update`, which Cinnamon 6.6 does not survive) has "unattended": "nobody-logged-in" in its
    manifest (registry.NOBODY_LOGGED_IN; the default, and every legacy migration): an automatic update that includes
    it waits until no one has a desktop open: then it leaves BOOT_FLAG, and the next start installs it before the login
    screen (below). The others say "anytime": what they change applies from the next login,
    or cannot be seen; in an automatic update they leave out the reloads that would show (context.unattended: the
    Start Menu is not reloaded, Fcitx is not started), so nothing moves on the screen while someone works. A
    migration whose visible part concerns each user's own settings changes the system at once and leaves that part
    for the next login of each user who is logged in (caramos_ota_update.deferred), and says "anytime" too: Show
    desktop and the Trash on the desktop (both from 1.5.1) do. Since 1.5.4.2 so do the ten timestamp migrations of
    CaramOS 1.0.13 .. 1.3.4 that waited for nobody (a start without the network left 1.0.x computers behind for
    good); only the legacy migrations (CaramOS 1.0.2 .. 1.0.12) still wait.

At the next start (boot_run)
    Every migration up to CaramOS 1.3.4 waited for nobody to be logged in (until 1.5.4.2: now only the legacy ones,
    for computers older than 1.0.12), and the daily check runs while someone works (at midnight or soon after the
    computer starts): computers on 1.3.3 or older never updated by themselves, and on 2026-11-27 they were 70 of the
    177 computers counted. So an update that waited for open desktops leaves BOOT_FLAG,
    and BOOT_UNIT runs `caramos-ota --boot-update` at the next start, after NetworkManager starts and before the login
    screen or any other login (systemd-user-sessions): nobody can be logged in. A line under the start-up animation
    says "Đang cập nhật CaramOS … Đừng tắt máy" with the steps done (Plymouth's two-step theme). Network within
    NETWORK_WAIT_SECONDS or nothing; no migration starts later than BOOT_MINUTES after the start began
    (caramos_ota_update.runner.DEADLINE_ENV), the rest runs at the next start; after BOOT_TRIES starts without the
    update finished, the Update Center offers it and starts leave it alone (BOOT_GAVE_UP) for GAVE_UP_DAYS days; then
    one start tries it once more, and so on, each time after as many days: where only pupils log in, or the Wi-Fi comes
    up after the login, nobody presses Update. The other reasons to wait count at the start too (a metered connection, the battery, ...), except open desktops.

    The handover's step needs no network: its packages were downloaded in the daytime. So when it is all that is left,
    a start installs it alone from those files (`--offline`), or says nothing when they are gone. When its installation
    has begun, a cut left the computer between two worlds: first_repair() comes first, then the step alone, held by
    little (skip_reason's begun) and also with automatic updates off; the other changes only when it has ended. One
    limit, BOOT_MINUTES, holds for all of a start, the repair included, and one start is one try, also when the step
    waited after the message; a daily check in between keeps the count. After BOOT_TRIES of them a start does
    first_repair() only; the daily check goes on trying.

A computer that runs on packages
    A version without a migration comes in as packages only. With automatic updates on, the daily check itself installs
    them (own_apps) and tells the users as below (tell_after_check). With automatic updates off they wait, the Update
    Center offers the version, and its Update installs them (cli.desktop_waits).

Telling the users
    The result goes to RESULT_FILE, which everyone can read. Each user's caramos-ota-auto-update-notify.path (a
    systemd user unit of the session) then runs `caramos-ota-notifier --auto-update-result`: "CaramOS đã cập nhật lên
    X.Y.Z" with "Xem có gì mới", or after a failure a notification whose button opens the Update Center's failure page
    with "Nhờ giúp đỡ". The login autostart does the same for what a user has not seen yet (caramos_ota_notifier).
"""

from __future__ import annotations

import dataclasses
import fcntl
import json
import os
import pwd
import signal
import struct
import subprocess
import tempfile
import threading
import time
import uuid
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from .constants import (EXIT_APT, EXIT_APT_BUSY, EXIT_ERROR, EXIT_LATER, EXIT_LOCK, EXIT_OK, EXIT_PENDING, EXIT_REPO,
                        LOCK_FILE, STATE_DIR, TOOL_VERSION)
from .diskspace import MIB, Needs, Shortage, detail as diskspace_detail, shortages
from .logging_utils import for_administrators, log_error, log_info, log_warn, now_iso

SETTINGS_FILE = Path("/etc/caramos-ota/auto-update.conf")
SETTING = "AUTO_UPDATE"
# Background system updates (caramos_ota.system_update) keep their own switch in the same file.
SYSTEM_UPDATES_KEY = "SYSTEM_UPDATES"
SETTINGS_TEXT = """\
# CaramOS automatic updates: Update Center > Automatic updates, or sudo caramos-ota --auto-update on|off.
# yes: new CaramOS versions install by themselves; no: the Update Center asks first. Without this file: yes.
{key}={value}
"""
SYSTEM_UPDATES_TEXT = """\
# Background system updates (security and bug fixes of Ubuntu, Firefox, the kernel): Update Center > Install system
# fixes automatically, or sudo caramos-ota --system-updates on|off. Without this line: yes.
{key}={value}
"""
RESULT_FILE = STATE_DIR / "auto-update.json"
OUTPUT_NAME = "auto-update-output.txt"   # beside it: what the update said, for the administrators
STATUS_KEY = "auto_update"   # the last automatic try, in state.json
UNIT = "caramos-ota-auto-update.service"
OTA_COMMAND = "/usr/bin/caramos-ota"
HELPER = "/usr/share/caramos-ota/auto-update/caramos-auto-update-helper"
APT_CONFIG = "/usr/share/caramos-ota/auto-update/apt.conf"

# The unit's RestartForceExitStatus: APT, dpkg or another CaramOS update was busy, try again a little later.
EXIT_RETRY = 75
MIN_BATTERY = 50
# What an update may take; the migrations decide what they install. With Driver Check's margins: about 1.5 GiB free
# where / and the package cache are.
OTA_NEEDS = Needs(download=256 * MIB, installed=256 * MIB)
APT_ARCHIVES = Path("/var/cache/apt/archives")
APT_LOCKS = (Path("/var/lib/dpkg/lock-frontend"), Path("/var/lib/dpkg/lock"), Path("/var/lib/apt/lists/lock"),
             APT_ARCHIVES / "lock")
POWER_SUPPLY = Path("/sys/class/power_supply")
PROC_CMDLINE = Path("/proc/cmdline")
PROC_MOUNTS = Path("/proc/mounts")
SYSTEM_LOCALE = Path("/etc/default/locale")
REBOOT_REQUIRED = Path("/run/reboot-required")
GRAPHICAL = ("x11", "wayland", "mir")
OUTPUT_LIMIT = 200_000   # characters of the update's output kept for the failure page and the help request

# The run without anyone to answer: no debconf or ucf questions, dpkg keeps a configuration file the administrator
# changed (APT_CONFIG: --force-confdef --force-confold), and needrestart, when installed, restarts no service.
UNATTENDED_ENV = {
    "DEBIAN_FRONTEND": "noninteractive",
    "DEBCONF_NONINTERACTIVE_SEEN": "true",
    "APT_LISTCHANGES_FRONTEND": "none",
    "UCF_FORCE_CONFFOLD": "1",
    "NEEDRESTART_SUSPEND": "1",
    "APT_CONFIG": APT_CONFIG,
}

# Why an automatic update waited; the Update Center words each one.
LIVE = "live"
OVERLAY = "overlayroot"
METERED = "metered"
BATTERY = "battery"
DISK = "disk"
APT_BUSY = "apt-busy"
OTA_BUSY = "ota-busy"
FAILED_BEFORE = "failed-before"
IN_USE = "in-use"
# At a start (boot_run): no network in time; the time limit came with migrations left; BOOT_TRIES starts did not
# finish it.
NO_NETWORK = "no-network"
TIME_LIMIT = "time-limit"
GAVE_UP = "gave-up"
# A step of the update waits (exit code 11): its turn in the rollout has not come, the server could not be asked, the
# packages are not all published or not all downloaded yet. The next check tries again by itself.
ROLLOUT = "rollout"
ROLLOUT_UNREACHABLE = "rollout-unreachable"
NOT_PUBLISHED = "not-published"
NOT_DOWNLOADED = "not-downloaded"
# These two need the person: the CaramOS software source is turned off, or a package is held at its old version.
PPA_DISABLED = "ppa-disabled"
HELD = "held"
# The handover on a /boot where dpkg can replace no file (handover.boot_without_links): it waits for a release that
# writes the boot menu's theme there in another way.
BOOT_FAT = "boot-fat"
# Another package stands half installed (the power went during the system's update), and apt installs nothing at all
# until it is repaired, which the next system update does as a rule.
HALF_INSTALLED = "half-installed"
REASONS = (LIVE, OVERLAY, METERED, BATTERY, DISK, APT_BUSY, OTA_BUSY, FAILED_BEFORE, IN_USE, NO_NETWORK, TIME_LIMIT,
           GAVE_UP, ROLLOUT, ROLLOUT_UNREACHABLE, NOT_PUBLISHED, NOT_DOWNLOADED, PPA_DISABLED, HELD, BOOT_FAT,
           HALF_INSTALLED)
RETRY = frozenset({APT_BUSY, OTA_BUSY})
# Waiting for its turn in the rollout, or for packages that are not ready: over by itself.
WAITS_ITS_TURN = frozenset({ROLLOUT, ROLLOUT_UNREACHABLE, NOT_PUBLISHED, NOT_DOWNLOADED})

# How a try ended (state.json and RESULT_FILE).
SKIPPED = "skipped"
RUNNING = "running"
DONE = "done"
FAILED = "failed"

# The reason shown to anyone who shuts the computer down while it updates, in the language of the system.
INHIBIT_WHY = {
    "vi": "CaramOS đang tự cập nhật. Chờ vài phút cho xong rồi hãy tắt máy.",
    "en": "CaramOS is updating itself. Wait a few minutes until it finishes before shutting down.",
}
INHIBIT_SECONDS = 4 * 3600   # longer than the unit lets an update run

# The update at the next start (boot_run, BOOT_UNIT). BOOT_FLAG holds {"update": update_key, "tries": starts that
# began installing it}; BOOT_GAVE_UP {"update": update_key, "at": when} keeps starts from trying that update again for
# GAVE_UP_DAYS.
BOOT_UNIT = "caramos-ota-boot-update.service"
BOOT_FLAG = STATE_DIR / "boot-update-pending"
BOOT_GAVE_UP = STATE_DIR / "boot-update-gave-up"
BOOT_TRIES = 3
GAVE_UP_DAYS = 7
# While first_repair() repairs: {"engine": this caramos-ota, "at": ...}. Still there at the next start: that repair
# never ended.
BOOT_REPAIR = STATE_DIR / "boot-repair-begun"
# Given to the handover's step at a start whose first repair was left out or did not end in its time: the step
# (cli.do_offline_step) does not start the same repair again.
NO_REPAIR_ENV = "CARAMOS_OTA_NO_REPAIR"
# handover.BEGUN, for when that module cannot be loaded: the unit starts while it is there too.
HANDOVER_BEGUN = STATE_DIR / "handover-begun"
# Under this level on battery, a start does not repair a handover that a cut left (first_repair): the files that it set
# aside come back all the same.
REPAIR_BATTERY = 10
BOOT_MINUTES = 15            # no migration starts later; the unit's TimeoutStartSec is the last resort
NETWORK_WAIT_SECONDS = 30       # wired and saved Wi-Fi connect within 5 to 15 seconds of a start
# The handover's step installs without a network; with one it can hear that the rollout was stopped since the last check.
ROLLOUT_WAIT_SECONDS = 10
APT_WAIT_SECONDS = 60        # Ubuntu's apt-daily may refresh its lists right after the computer starts
PROGRESS_SECONDS = 2
PLYMOUTH = "plymouth"
# The lines under the start-up animation, in the language of the system. "once" follows the others: this happens only
# to computers on CaramOS 1.3.3 or older, once (owner, 2026-11-27); every migration after 1.3.4 says "anytime", and
# ClassificationTests keeps the list of the others closed. No letter with the hook above (dấu hỏi: ả, ể, ỉ, ở...):
# the Ubuntu font that the initramfs gives Plymouth has no U+0309, and they showed as boxes (the other marks are drawn
# from the letter and its combining mark).
BOOT_TEXTS = {
    "vi": {
        "preparing": "Đang bắt đầu cập nhật CaramOS. Đừng tắt máy.",
        "progress": "Đang cập nhật CaramOS: xong {done}/{total} bước. Đừng tắt máy.",
        "once": "Việc này diễn ra một lần duy nhất trên máy dùng CaramOS cũ. Xong lần này, bạn sẽ không gặp lại màn "
                "hình này nữa.",
        "done": "Đã cập nhật xong CaramOS.",
        "handover": "Đang cập nhật CaramOS. Có máy mất 10 phút. Đừng tắt máy.",
    },
    "en": {
        "preparing": "Getting ready to update CaramOS. Do not turn off the computer.",
        "progress": "Updating CaramOS: {done} of {total} steps done. Do not turn off the computer.",
        "once": "This happens only once, on computers with an older CaramOS. When it is done, you will not see this "
                "screen again.",
        "done": "CaramOS is up to date.",
        "handover": "Updating CaramOS. On some computers this takes 10 minutes. Do not turn it off.",
    },
}


# The setting -------------------------------------------------------------------------------------


def read_setting(path: Path | None = None, key: str = SETTING) -> bool | None:
    """AUTO_UPDATE (or `key`) of the settings file: True, False, or None when the file or a clear value is missing."""

    try:
        text = (path or SETTINGS_FILE).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    value = None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, raw = line.split("=", 1)
        if name.strip() != key:
            continue
        word = raw.strip().strip("\"'").strip().lower()
        value = True if word in ("yes", "true", "on", "1") else False if word in ("no", "false", "off", "0") else None
    return value


def is_enabled(path: Path | None = None) -> bool:
    """Automatic updates are on unless the setting says no."""

    return read_setting(path) is not False


def setting_enabled(key: str, path: Path | None = None) -> bool:
    """A switch of the settings file is on unless it says no."""

    return read_setting(path, key) is not False


def set_enabled(enabled: bool, path: Path | None = None) -> None:
    """Write AUTO_UPDATE (root); the system updates switch keeps its value."""

    write_setting(SETTING, enabled, path)


def write_setting(key: str, enabled: bool, path: Path | None = None) -> None:
    """Write one switch (root): a new file renamed over the old one, readable by everyone. Both switches are written,
    the other one with its value of now; SYSTEM_UPDATES only when it was set, so the file stays as before otherwise."""

    path = path or SETTINGS_FILE
    values = {SETTING: read_setting(path, SETTING), SYSTEM_UPDATES_KEY: read_setting(path, SYSTEM_UPDATES_KEY)}
    values[key] = enabled
    text = SETTINGS_TEXT.format(key=SETTING, value="no" if values[SETTING] is False else "yes")
    if values[SYSTEM_UPDATES_KEY] is not None:
        text += SYSTEM_UPDATES_TEXT.format(key=SYSTEM_UPDATES_KEY,
                                           value="yes" if values[SYSTEM_UPDATES_KEY] else "no")
    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    fd, staging = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(staging, 0o644)
        os.replace(staging, path)
    except BaseException:
        Path(staging).unlink(missing_ok=True)
        raise


def change_setting(enabled: bool, by: str, path: Path | None = None) -> None:
    """Write the setting and say so in the OTA log (init_log first)."""

    set_enabled(enabled, path)
    log_info(f"Automatic updates turned {'on' if enabled else 'off'} by {by}")


def caller(environ: dict[str, str] | None = None) -> str:
    """Who asked for the change: the account behind pkexec or sudo, else root."""

    env = os.environ if environ is None else environ
    for variable in ("PKEXEC_UID", "SUDO_UID"):
        value = env.get(variable, "")
        if value.isdigit():
            try:
                return pwd.getpwuid(int(value)).pw_name
            except KeyError:
                return f"uid {value}"
    return "root"


def helper_main(argv: list[str]) -> int:
    """The Update Center's switches: `pkexec caramos-auto-update-helper on|off` (automatic updates) and
    `pkexec caramos-auto-update-helper system on|off` (background system updates)."""

    from .logging_utils import init_log

    system = len(argv) == 2 and argv[0] == "system"
    if system:
        argv = argv[1:]
    if len(argv) != 1 or argv[0] not in ("on", "off"):
        print("Usage: caramos-auto-update-helper [system] on|off")
        return 2
    if os.geteuid() != 0:
        print("Error: run through pkexec.")
        return 2
    init_log()
    try:
        if system:
            from . import system_update
            system_update.change_setting(argv[0] == "on", f"{caller()} (Update Center)")
        else:
            change_setting(argv[0] == "on", f"{caller()} (Update Center)")
    except OSError as exc:
        log_error(f"Could not write {SETTINGS_FILE}: {exc}")
        print(f"Error: {exc}")
        return EXIT_ERROR
    return EXIT_OK


# What stops an automatic update now --------------------------------------------------------------


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return ""


def live_session(cmdline: Path | None = None) -> bool:
    """Running from the CaramOS USB stick (casper), whose changes are gone at shutdown."""

    return "boot=casper" in _read(cmdline or PROC_CMDLINE).split()


def overlay_root(mounts: Path | None = None) -> bool:
    """/ is an overlay: overlayroot, which CaramOS Doanh nghiệp uses to freeze shared computers (or the live USB)."""

    return any(len(fields) >= 3 and fields[1] == "/" and fields[2] == "overlay"
               for fields in map(str.split, _read(mounts or PROC_MOUNTS).splitlines()))


def metered(run=subprocess.run) -> bool:
    """NetworkManager says the connection is metered (a phone's hotspot, mobile broadband), or guesses so."""

    try:
        result = run(["busctl", "get-property", "org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager",
                      "org.freedesktop.NetworkManager", "Metered"],
                     capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    fields = (result.stdout or "").split()
    # "u 1" NM_METERED_YES, "u 3" NM_METERED_GUESS_YES; no NetworkManager: not metered.
    return result.returncode == 0 and len(fields) == 2 and fields[1] in ("1", "3")


def battery_low(root: Path | None = None, minimum: int = MIN_BATTERY) -> bool:
    """On battery, with the computer's own batteries under minimum percent. False on mains power, without a battery
    (a desktop computer), or when the level cannot be read."""

    try:
        supplies = sorted((root or POWER_SUPPLY).iterdir())
    except OSError:
        return False
    levels = []
    for supply in supplies:
        kind = _read(supply / "type")
        if kind == "Battery":
            if _read(supply / "scope") == "Device":
                continue   # a wireless mouse's or keyboard's
            if _read(supply / "status") in ("Charging", "Full", "Not charging"):
                return False   # plugged in
            level = _read(supply / "capacity")
            if level.isdigit():
                levels.append(int(level))
        elif _read(supply / "online") == "1":
            return False   # mains or USB-C power
    return bool(levels) and sum(levels) / len(levels) < minimum


def _locked(path: Path) -> bool:
    """Whether another process holds the fcntl lock APT and dpkg take on path (F_GETLK: this one takes nothing). The
    files are root's alone; for the window, which runs as the person, the kernel's list of locks answers."""

    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except PermissionError:
        return _in_the_list_of_locks(path, kind="POSIX")
    except OSError:
        return False
    try:
        # struct flock on amd64: short l_type, short l_whence, (padding), off_t l_start, off_t l_len, pid_t l_pid.
        query = struct.pack("hhqqi4x", fcntl.F_WRLCK, 0, 0, 0, 0)
        answer = fcntl.fcntl(fd, fcntl.F_GETLK, query)
        return struct.unpack("hhqqi4x", answer)[0] != fcntl.F_UNLCK
    except OSError:
        return False
    finally:
        os.close(fd)


def apt_busy(locks: tuple[Path, ...] | None = None) -> bool:
    """APT or dpkg is at work: Update Manager, the App Center, Driver Check, or apt in a terminal."""

    return any(_locked(lock) for lock in (APT_LOCKS if locks is None else locks))


def _in_the_list_of_locks(path: Path, listed: Path = Path("/proc/locks"), *, kind: str = "FLOCK") -> bool:
    """A line of a lock that is held: `1: FLOCK  ADVISORY  WRITE 1234 08:02:1048 0 EOF`. By the inode alone: on btrfs the
    device there is not the one of stat()."""

    try:
        inode = str(os.stat(path, follow_symlinks=False).st_ino)
        lines = listed.read_text(encoding="ascii", errors="replace").splitlines()
    except OSError:
        return False
    return any(len(words) > 5 and words[1] == kind and words[5].rpartition(":")[2] == inode for words in map(str.split, lines))


def ota_busy(lock: Path | None = None) -> bool:
    """Another caramos-ota run holds the OTA lock: an update the person started in the Update Center, or a check. The
    file is root's alone; for the window, which runs as the person, the kernel's list of locks answers."""

    path = lock or LOCK_FILE
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except PermissionError:
        return _in_the_list_of_locks(path)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        return False
    finally:
        os.close(fd)   # also lets go of the lock if it was taken
    return False


def low_disk(archives: Path | None = None) -> list[Shortage]:
    """The file systems without room for an update (diskspace.shortages, with no kernel and no initramfs)."""

    try:
        return shortages(OTA_NEEDS, str(archives or APT_ARCHIVES), 0)
    except OSError:
        return []


def desktop_sessions(run=subprocess.run) -> list[str] | None:
    """The users who have a desktop open now (graphical sessions of user accounts, not the login screen's); None when
    logind cannot tell."""

    try:
        listed = run(["loginctl", "list-sessions", "--no-legend"], capture_output=True, text=True, timeout=15,
                     check=False)
        if listed.returncode != 0:
            return None
        users = set()
        for line in (listed.stdout or "").splitlines():
            fields = line.split()
            if not fields:
                continue
            shown = run(["loginctl", "show-session", fields[0], "-p", "Name", "-p", "Type", "-p", "Class", "-p",
                         "State"], capture_output=True, text=True, timeout=15, check=False)
            props = dict(item.split("=", 1) for item in (shown.stdout or "").splitlines() if "=" in item)
            if (props.get("Class") == "user" and props.get("Type") in GRAPHICAL
                    and props.get("State") in ("active", "online")):
                users.add(props.get("Name") or "?")
    except (OSError, subprocess.SubprocessError):
        return None
    return sorted(users)


def changes_open_desktops(plan, desktop: str | None = None) -> list[str]:
    """The pending migrations whose automatic run waits until nobody is logged in (registry.NOBODY_LOGGED_IN).

    Migrations for the other edition do not count: the runner only records them as done.
    """

    from caramos_ota_update.desktop import applies_here, current_desktop
    from caramos_ota_update.registry import ANYTIME

    desktop = current_desktop() if desktop is None else desktop
    return [item.migration_id for item in plan.migrations
            if applies_here(item, desktop) and item.unattended != ANYTIME]


def _release(update: dict[str, Any]) -> str | None:
    return update.get("release") or update.get("to_version")


def update_key(update: dict[str, Any] | None) -> str:
    """One update, whatever check found it: the version it brings and its migrations."""

    update = update or {}
    release = _release(update) or "?"
    return f"{release}:{','.join(str(item) for item in update.get('migration_ids') or [])}"


def wait_for_apt(seconds: int = APT_WAIT_SECONDS, busy: Callable[[], bool] | None = None,
                 sleep: Callable[[float], None] = time.sleep) -> bool:
    """APT and dpkg became free within `seconds`."""

    busy = busy or apt_busy
    waited = 0.0
    while busy():
        if waited >= seconds:
            return False
        sleep(3)
        waited += 3
    return True


def failed_before(update: dict[str, Any], plan, state: dict[str, Any], step: Any = None) -> bool:
    """The last automatic try of this update failed.

    When only the handover's step is left (_alone_in), only a failure of the step itself counts (record's step_failed),
    and it counts for the whole release: the try in which it failed can have had other changes in its key, which have
    installed since. A failure of another change, of the network or of the preparation does not end the handover."""

    last = state.get(STATUS_KEY)
    if not isinstance(last, dict):
        return False
    if step is not None and _alone_in(plan, step):
        return last.get("step_failed") is True and last.get("release") == _release(update)
    return failed_try(last) and last.get("update") == update_key(update)


def failed_try(last: Any) -> bool:
    """A record of the last automatic try (state[STATUS_KEY]) says that the last try that ran of its update failed,
    whatever the checks since have skipped it for (record's failed). A record of a released version has no such field:
    the failure itself, or the check after it (SKIPPED for FAILED_BEFORE), says so."""

    if not isinstance(last, dict):
        return False
    if "failed" in last:
        return last["failed"] is True
    return last.get("outcome") == FAILED or (last.get("outcome") == SKIPPED and last.get("reason") == FAILED_BEFORE)


def has_failed(last: dict[str, Any]) -> bool:
    """A record of the last automatic try (state[STATUS_KEY]) says that this update, or the handover's step in it,
    failed: a run by hand that gets past it settles that (cli.offer_what_is_left)."""

    return failed_try(last) or last.get("step_failed") is True


def conditions(*, offline: bool = False) -> tuple[str, str] | None:
    """(reason, detail for the log) when this is a bad moment for an install that nobody started; None when it is not. Also
    asked for CaramOS's packages in the daily check (own_apps). offline: nothing is downloaded."""

    if not offline and metered():
        return METERED, "the connection is metered"
    if battery_low():
        return BATTERY, f"on battery under {MIN_BATTERY}%"
    lacking = low_disk()
    if lacking:
        return DISK, "; ".join(f"{item.path}: {item.free // MIB} MiB free, {item.need // MIB} MiB needed"
                               for item in lacking)
    return None


def skip_reason(update: dict[str, Any], plan, state: dict[str, Any], *, at_start: bool = False,
                begun: bool = False, step: Any = None, offline: bool = False) -> tuple[str, str] | None:
    """(reason, detail for the log) when the update must wait; None when it can install now.

    at_start: the update at a start, before anyone can log in, so open desktops do not count, and APT gets a minute to
    finish what Ubuntu's apt-daily started. step: the handover's step when it is in the update (failed_before).
    begun: its installation has begun, so it is tried again whatever became of the last try; at a start only what makes
    it impossible counts then, and a battery under REPAIR_BATTERY %. offline: nothing is downloaded, so a metered
    connection does not count.
    """

    if live_session():
        return LIVE, "running from the live USB"
    if overlay_root():
        return OVERLAY, "/ is an overlay (overlayroot)"
    if not begun and failed_before(update, plan, state, step):
        return FAILED_BEFORE, "the last automatic try of this update failed; the Update Center offers it"
    if ota_busy():
        return OTA_BUSY, "another caramos-ota run holds the lock"
    if apt_busy() and not (at_start and wait_for_apt()):
        return APT_BUSY, "APT or dpkg is busy"
    if begun and at_start:
        return (BATTERY, f"on battery under {REPAIR_BATTERY}%") if battery_low(minimum=REPAIR_BATTERY) else None
    wait = conditions(offline=offline)
    # The handover's step measures what its packages take (handover.room), makes room, and asks again at a start:
    # alone it does not wait for OTA_NEEDS, which is an estimate for updates of any kind and asks for more.
    if wait and not (wait[0] == DISK and step is not None and _alone_in(plan, step)):
        return wait
    waiting = [] if at_start else changes_open_desktops(plan)
    if waiting:
        users = desktop_sessions()
        if users is None or users:
            who = ", ".join(users) if users else "logind cannot tell who"
            return IN_USE, f"{', '.join(waiting)} would change open desktops ({who} logged in)"
    return None


# The try -----------------------------------------------------------------------------------------


def record(outcome: str, update: dict[str, Any], reason: str = "", detail: str = "", *,
           step_failed: bool | None = None, failed: bool | None = None) -> None:
    """The last automatic try in state.json: the Update Center says why an update waited.

    detail: what it words the reason with, in the forms of caramos_ota.handover ("/ 740", "/boot read-only", the names
    of held packages). It stays on this computer: the daily count sends the reason only (caramos_ota.stats).

    step_failed: whether the handover's step itself has failed in this release (failed_before). None: as the record
    before this one says for the same release, so that a check in between does not forget it.

    failed: whether the last try that ran of this update failed (failed_before); a run by hand that gets past it says
    False (cli.offer_what_is_left). None: True for FAILED, False for DONE, else as the record before this one says for
    the same update, so that no skip in between, whatever its reason, forgets it."""

    from .state import load_state, save_state

    state = load_state()
    release = _release(update)
    key = update_key(update)
    last = state.get(STATUS_KEY)
    if step_failed is None:
        step_failed = isinstance(last, dict) and last.get("release") == release and last.get("step_failed") is True
    if failed is None:
        failed = outcome == FAILED or (outcome != DONE and isinstance(last, dict) and last.get("update") == key
                                       and failed_try(last))
    state[STATUS_KEY] = {"at": now_iso(), "outcome": outcome, "reason": reason, "update": key,
                         "release": release, "detail": detail, "step_failed": step_failed, "failed": failed}
    try:
        save_state(state)
    except OSError as exc:   # a full drive: the update goes on, and ends, without this note
        log_warn(f"Automatic update: this try is not in state.json ({exc})")


def recorded_detail(reason: str) -> str:
    """The detail that record() keeps for a reason of skip_reason(): the drive and the MiB that it lacks now."""

    return diskspace_detail(low_disk()) if reason == DISK else ""


def _newest_transaction(state: Any) -> dict[str, Any]:
    """The newest transaction of the migration runner in state.json; {} without one."""

    transactions = state.get("transactions") if isinstance(state, dict) else None
    newest = transactions[-1] if isinstance(transactions, list) and transactions else None
    return newest if isinstance(newest, dict) else {}


def pending_reason() -> str:
    """Why the update that ended with EXIT_PENDING waits: the reason of the first waiting step of the newest
    transaction (caramos_ota_update.state.mark_transaction_pending); "" without one, or for a code not in REASONS."""

    from .state import load_state

    return pending_wait(load_state())[0]


def pending_wait(state: dict[str, Any]) -> tuple[str, str]:
    """(reason, detail) of pending_reason() from a state already read: the Update Center reads state.json itself (its
    user may not write it) and words the reason with the detail. ("", "") without a reason in REASONS."""

    waiting = _newest_transaction(state).get("pending")
    first = waiting[0] if isinstance(waiting, list) and waiting else None
    reason = first.get("reason") if isinstance(first, dict) else None
    if reason not in REASONS:
        return "", ""
    detail = first.get("detail")
    return reason, detail if isinstance(detail, str) else ""


def whole_update_waits(state: dict[str, Any]) -> bool:
    """The newest transaction is that of an Update which waits with nothing of it gone in: the packages of
    caramos-desktop waited before any step ran (cli.desktop_waits_in_update writes it without migrations). A waiting
    transaction of the runner has run or recorded steps."""

    newest = _newest_transaction(state)
    return newest.get("status") == "pending" and newest.get("planned_migrations") == [] and \
        not newest.get("completed_migrations")


def system_language(path: Path | None = None) -> str:
    """"vi" or "en": the language of LANG in /etc/default/locale (the system's, as the service has no session)."""

    for line in _read(path or SYSTEM_LOCALE).splitlines():
        if line.strip().startswith("LANG="):
            return "vi" if line.split("=", 1)[1].strip().strip("\"'").startswith("vi") else "en"
    return "en"


def reboot_marker(path: Path | None = None) -> str | None:
    """None without /run/reboot-required, else the packages it names (.pkgs)."""

    path = path or REBOOT_REQUIRED
    if not path.exists():
        return None
    return _read(path.with_name(path.name + ".pkgs"))


def run_upgrade(language: str | None = None, *, environment_extra: dict[str, str] | None = None,
                progress: Callable[[], None] | None = None,
                guard: Callable[[], object] | None = None, offline: bool = False) -> tuple[int, str]:
    """`caramos-ota --upgrade --yes --unattended` while a logind lock delays shutting down: (exit code, output).
    offline: with --offline, the handover's step alone, without a network.

    environment_extra goes to the update (the time limit of the update at a start); progress, when given, is called
    every PROGRESS_SECONDS while it runs, and guard with it (the update at a start: caramos_ota_update.boot_guard).
    """

    why = INHIBIT_WHY.get(language or system_language(), INHIBIT_WHY["en"])
    inhibitor = None
    try:
        # A lock held by a process of its own: the update runs even where logind cannot give one (no lock, no wait).
        inhibitor = subprocess.Popen(["systemd-inhibit", "--what=shutdown", "--mode=block", "--who=CaramOS",
                                      f"--why={why}", "sleep", str(INHIBIT_SECONDS)],
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     start_new_session=True)
    except OSError as exc:
        log_warn(f"Automatic update: no shutdown lock ({exc})")
    environment = dict(os.environ)
    environment.update(UNATTENDED_ENV)
    environment.update(environment_extra or {})
    command = [OTA_COMMAND, "--upgrade", "--yes", "--unattended", *(["--offline"] if offline else [])]
    try:
        if progress is None:
            result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, errors="replace", env=environment, check=False)
            return result.returncode, result.stdout or ""
        # A file rather than a pipe: nothing reads the output until the update ends.
        with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as output:
            child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                                     env=environment)
            while child.poll() is None:
                progress()
                if guard is not None:
                    try:
                        guard()
                    except Exception as exc:   # noqa: BLE001 - the guard never stops the update
                        log_warn(f"Update at start-up: boot guard: {exc}")
                time.sleep(PROGRESS_SECONDS)
            progress()
            output.seek(0)
            return child.returncode, output.read()
    except OSError as exc:
        return EXIT_ERROR, str(exc)
    finally:
        if inhibitor is not None:
            try:
                os.killpg(inhibitor.pid, signal.SIGTERM)
                inhibitor.wait(timeout=10)
            except (OSError, subprocess.SubprocessError):
                pass


# The update at the next start -------------------------------------------------------------------


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _write_json(path: Path, data: dict[str, Any], indent: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, staging = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=indent, ensure_ascii=False)
            handle.write("\n")
        os.chmod(staging, 0o644)
        os.replace(staging, path)
    except BaseException:
        Path(staging).unlink(missing_ok=True)
        raise


def read_boot_flag(path: Path | None = None) -> dict[str, Any] | None:
    return _read_json(path or BOOT_FLAG)


def write_boot_flag(update: dict[str, Any], tries: int, path: Path | None = None) -> None:
    _write_json(path or BOOT_FLAG, {"update": update_key(update), "release": update.get("release") or "",
                                    "tries": tries, "at": now_iso()})


def _count_start(update: dict[str, Any], tries: int) -> bool:
    """One more start that begins installing this update, written before anything that could hang or lose power. False
    when that cannot be written (a full drive, where nothing installs either): such a start would never be counted."""

    try:
        write_boot_flag(update, tries + 1)
    except OSError as exc:
        log_warn(f"Update at start-up to {update.get('release')} waits: {BOOT_FLAG} cannot be written ({exc})")
        return False
    return True


def clear_boot_flag(path: Path | None = None) -> None:
    try:
        (path or BOOT_FLAG).unlink(missing_ok=True)
    except OSError as exc:
        log_warn(f"Update at start-up: cannot remove {path or BOOT_FLAG} ({exc})")


def _is_for(noted: dict[str, Any] | None, update: dict[str, Any], begun: bool) -> bool:
    """BOOT_FLAG or BOOT_GAVE_UP is about this update. For a handover that has begun its release decides: once the
    changes beside the step have installed, a check finds the same handover under another key."""

    known = str((noted or {}).get("update") or "")
    key = update_key(update)
    return known == key or (begun and known.partition(":")[0] == key.partition(":")[0])


def _given_up(update: dict[str, Any], begun: bool) -> bool:
    """Starts leave this update alone now: some gave it up less than GAVE_UP_DAYS ago, or at a time that cannot be read
    or lies ahead (a clock that was set back)."""

    noted = _read_json(BOOT_GAVE_UP)
    if not _is_for(noted, update, begun):
        return False
    try:
        return (datetime.now().astimezone() - datetime.fromisoformat(str((noted or {}).get("at")))).days < GAVE_UP_DAYS
    except (ValueError, TypeError):
        return True


def _tries(update: dict[str, Any], begun: bool) -> int:
    """How many starts began installing this update. One that starts gave up, and whose GAVE_UP_DAYS are over, has a
    single try left."""

    flag = read_boot_flag()
    if _is_for(flag, update, begun):
        return int((flag or {}).get("tries") or 0)
    return BOOT_TRIES - 1 if _is_for(_read_json(BOOT_GAVE_UP), update, begun) else 0


def _keep_count_or_clear() -> None:
    """After a try that did not end the update: while a handover has begun, BOOT_FLAG keeps the count of starts, also
    when the step waits or its preparation fails (a full disk, a held package, /boot read-only), so that after
    BOOT_TRIES starts the later ones do the repair only. Otherwise nothing is left for a start."""

    if not handover_begun():
        clear_boot_flag()


def leave_for_start(update: dict[str, Any], *, begun: bool = False) -> bool:
    """An update that waited for open desktops installs at the next start (BOOT_FLAG); False when starts gave this
    update up a few days ago (_given_up). begun: it is a handover whose installation has begun (_is_for)."""

    if _given_up(update, begun):
        return False
    tries = _tries(update, begun)
    try:
        write_boot_flag(update, tries)
    except OSError as exc:
        log_warn(f"Update at start-up: cannot leave {BOOT_FLAG} ({exc})")
    return True


def give_up_at_start(update: dict[str, Any]) -> None:
    try:
        _write_json(BOOT_GAVE_UP, {"update": update_key(update), "at": now_iso()})
    except OSError as exc:
        log_warn(f"Update at start-up: cannot write {BOOT_GAVE_UP} ({exc})")
    clear_boot_flag()


def boot_message(text: str, run=subprocess.run) -> None:
    """The line under the start-up animation (Plymouth, MessageBelowAnimation), and on the console without it."""

    print(text, flush=True)
    try:
        run([PLYMOUTH, "display-message", f"--text={text}"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        pass


def boot_text(language: str, key: str, **values: int) -> str:
    return BOOT_TEXTS.get(language, BOOT_TEXTS["en"])[key].format(**values)


def boot_screen(language: str, key: str, **values: int) -> str:
    """A line of BOOT_TEXTS and, under it, that this happens only once."""

    return f"{boot_text(language, key, **values)}\n{boot_text(language, 'once')}"


def wait_for_network(seconds: int = NETWORK_WAIT_SECONDS, run=subprocess.run) -> bool:
    """NetworkManager has a connection within `seconds` (nm-online); False without NetworkManager."""

    try:
        return run(["nm-online", "-q", "-t", str(seconds)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=seconds + 15, check=False).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def migrations_done(ids: list[str]) -> int:
    """How many of these migrations the ledger has as done."""

    from caramos_ota_update.ledger import applied_ids, load_ledger

    try:
        ledger = load_ledger()
    except Exception:   # noqa: BLE001 - only the progress line depends on it
        return 0
    return len(applied_ids(ledger) & set(ids)) if ledger else 0


def boot_progress(ids: list[str], language: str) -> Callable[[], None]:
    """Updates the line under the start-up animation when a migration is done."""

    shown: list[str] = []

    def update() -> None:
        text = boot_screen(language, "progress", done=migrations_done(ids), total=len(ids))
        if not shown or shown[-1] != text:
            boot_message(text)
            shown.append(text)

    return update


def write_result(result: dict[str, Any], path: Path | None = None) -> None:
    """The result for the users' notifiers, renamed into place (their path units see the new file). Its output, which
    names the software and the sources of the computer, goes beside it into OUTPUT_NAME, for the administrators. Without
    room on the drive nobody is told, and the update ends as it would have."""

    path = path or RESULT_FILE
    told = {key: value for key, value in result.items() if key != "output"}
    try:
        _write_output(path.with_name(OUTPUT_NAME), str(result.get("id", "")), str(result.get("output") or ""))
    except OSError as exc:
        log_warn(f"Automatic update: its output is not kept ({exc})")
    try:
        _write_json(path, told, indent=2)
    except OSError as exc:
        log_warn(f"Automatic update: {path} cannot be written ({exc}); the users are not told")


def _write_output(path: Path, identifier: str, output: str) -> None:
    """Under the id of its result, so that nobody takes it for the output of another one."""

    path.parent.mkdir(parents=True, exist_ok=True)
    fd, staging = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", errors="replace") as handle:
            for_administrators(handle.fileno())
            handle.write(f"{identifier}\n{output}")
        os.replace(staging, path)
    except BaseException:
        Path(staging).unlink(missing_ok=True)
        raise


def read_result(path: Path | None = None) -> dict[str, Any] | None:
    """write_result()'s, with "output" where this account may read it."""

    path = path or RESULT_FILE
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    if not isinstance(result, dict) or result.get("outcome") not in (DONE, FAILED):
        return None
    try:
        identifier, _, output = path.with_name(OUTPUT_NAME).read_text(encoding="utf-8").partition("\n")
    except (OSError, UnicodeDecodeError):
        return result
    return {**result, "output": output} if identifier == result.get("id") else result


def _waiting_update(at_start: bool):
    """(state, update, release_info, plan) of the update waiting to be installed, or None (logged) when none is or
    automatic updates are off. At a start a handover that has begun counts all the same, for its step alone: half a
    handover is finished, whoever started it."""

    who = "Update at start-up" if at_start else "Automatic update"
    if not is_enabled():
        if at_start and handover_begun():
            left = _update_left(who)
            if left is not None and _handover_step(left[3])[1]:
                log_info(f"{who}: off ({SETTINGS_FILE}), but the handover has begun: finishing it")
                return left
        log_info(f"{who}: off ({SETTINGS_FILE}); the Update Center asks first")
        return None
    return _update_left(who)


def _update_left(who: str):
    """_waiting_update() whatever the switch says."""

    from caramos_ota_update.registry import version_lt

    from .manifest import resolve_update_plan
    from .release import detect_caramos
    from .state import load_state

    state = load_state()
    update = state.get("available_update")
    if not isinstance(update, dict) or not update.get("packages"):
        log_info(f"{who}: no update is waiting")
        return None
    release_info = detect_caramos()
    plan = resolve_update_plan(release_info, persist_ledger=False)
    if not plan.migrations and not version_lt(release_info.version, plan.target_version):
        log_info(f"{who}: nothing left to install")
        return None
    return state, update, release_info, plan


def _offered_now() -> dict[str, Any] | None:
    """The update that state.json offers now."""

    from .state import load_state

    offered = load_state().get("available_update")
    return offered if isinstance(offered, dict) else None


def _result(outcome: str, code: int, output: str, update: dict[str, Any], plan, release_info, started_at: str, *,
            restart: bool, waiting: bool = False) -> dict[str, Any]:
    """The result for the users' notifiers (write_result). waiting: part of the update waits (EXIT_PENDING); only
    written with a restart to tell."""

    result = {
        "schema": 1,
        "id": f"{datetime.now():%Y%m%d%H%M%S}-{uuid.uuid4().hex[:8]}",
        "outcome": outcome,
        "started_at": started_at,
        "finished_at": now_iso(),
        "exit_code": code,
        "from_version": release_info.version,
        "to_version": update.get("release") or plan.target_version,
        "restart": restart,
        "update": update,
        "update_key": update_key(update),
        "output": output[-OUTPUT_LIMIT:],
    }
    if waiting:
        result["waiting"] = True
    return result


def install(update: dict[str, Any], plan, release_info, *, at_start: bool = False, offline: bool = False,
            limit: float | None = None, repair: bool = True) -> int:
    """Install the waiting update (run(), boot_run()): the result for the users, the try in state.json.

    At a start: offline, the handover's step alone, without a network; limit, when the time of this start is over
    (time.monotonic(): the network may set the clock meanwhile), else BOOT_MINUTES from now; repair: False when the
    first repair of this start was left out or did not end (NO_REPAIR_ENV)."""

    from .state import load_state

    who = "Update at start-up" if at_start else "Automatic update"
    what = "the handover alone" if offline else f"{len(plan.migrations)} change(s)"
    log_info(f"{who}: installing CaramOS {update.get('release')} ({what}, from {release_info.version})")
    record(RUNNING, update, failed=False)    # a try that starts is decided by its own end, not by a failure before it
    transaction_before = _newest_transaction(load_state()).get("id")
    restart_before = reboot_marker()
    started_at = now_iso()
    language = system_language()
    # Shutting down now (systemctl sends SIGTERM to this process only, KillMode=mixed): the update finishes first,
    # within the unit's TimeoutStopSec, as an interrupted dpkg would break later updates.
    previous = signal.signal(signal.SIGTERM, lambda *_args: log_warn(f"{who}: asked to stop; finishing first"))
    try:
        if at_start:
            from caramos_ota_update.boot_guard import BootGuard
            from caramos_ota_update.runner import DEADLINE_ENV

            ids = [item.migration_id for item in plan.migrations]
            left = BOOT_MINUTES * 60 if limit is None else limit - time.monotonic()
            extra = {DEADLINE_ENV: str(int(time.time() + left))}
            if offline and not repair:
                extra[NO_REPAIR_ENV] = "1"
            # The step alone has no steps to count: the line that boot_run() showed stays.
            code, output = run_upgrade(language, environment_extra=extra,
                                       progress=(lambda: None) if offline else boot_progress(ids, language),
                                       guard=BootGuard(log_warn).check, offline=offline)
        else:
            code, output = run_upgrade()
    finally:
        signal.signal(signal.SIGTERM, previous)
    if code == EXIT_LOCK:
        record(SKIPPED, update, OTA_BUSY)
        if at_start:
            log_info(f"{who} waits: another caramos-ota run took the lock; the next start tries again")
            return EXIT_OK
        log_info("Automatic update waits: another caramos-ota run took the lock; trying again in 15 minutes")
        return EXIT_RETRY
    if code == EXIT_APT_BUSY:
        # Another program kept APT's lock while the update waited for it (ticket H-1272): nothing changed yet.
        record(SKIPPED, update, APT_BUSY)
        if at_start:
            log_info(f"{who} waits: another program is installing software; the next start tries again")
            return EXIT_OK
        log_info("Automatic update waits: another program is installing software; trying again in 15 minutes")
        return EXIT_RETRY

    def tell_restart() -> None:
        # What did install needs a restart (a kernel, a library in use): the users are told, as part of an update.
        restart_after = reboot_marker()
        if restart_after is not None and restart_after != restart_before:
            write_result(_result(DONE, code, output, update, plan, release_info, started_at, restart=True,
                                 waiting=True))
            log_info(f"{who}: what installed needs a restart; the users are told")

    if code == EXIT_PENDING:
        # The other steps ran and one waits: neither a failure nor a finished update. The try is recorded for what
        # state.json offers now (the engine detected it again), so that the Update Center finds why it waits.
        reason, detail = pending_wait(load_state())
        record(SKIPPED, _offered_now() or update, reason, detail, step_failed=False, failed=False)
        _keep_count_or_clear()
        retry = reason in RETRY and not at_start
        log_info(f"{who} to {update.get('release')}: part of it waits ({reason or 'no reason known'}); "
                 + ("trying again in 15 minutes" if retry else "the next daily check tries again"))
        tell_restart()
        return EXIT_RETRY if retry else EXIT_OK
    if at_start and code == EXIT_LATER:
        record(SKIPPED, update, TIME_LIMIT)
        log_info(f"{who}: the time limit came first ({BOOT_MINUTES} minutes); the rest runs at the next start")
        return EXIT_OK
    if at_start and not offline and code in (EXIT_REPO, EXIT_APT):
        # Before any migration ran: the CaramOS PPA or APT could not be reached in time.
        record(SKIPPED, update, NO_NETWORK)
        log_info(f"{who}: APT could not refresh (exit code {code}); the next start tries again")
        return EXIT_OK
    if offline and code == EXIT_OK and _offered_now() is not None:
        # The handover's step is done and other changes are left: CaramOS still has its old version.
        record(DONE, update, step_failed=False)
        clear_boot_flag()
        tell_restart()
        log_info(f"{who}: the handover is done; other changes of CaramOS {update.get('release')} are left")
        return EXIT_OK
    restart_after = reboot_marker()
    outcome = DONE if code == 0 else FAILED
    result = _result(outcome, code, output, update, plan, release_info, started_at,
                     restart=restart_after is not None and restart_after != restart_before)
    failure = _handover_failure(plan, transaction_before) if outcome == FAILED else ""
    _tell(result, failure)
    record(outcome, update, step_failed=True if failure == STEP_ITSELF else None)
    # Installed or failed: no start has anything left to try (a failure waits for the Update Center). A handover that
    # has begun is tried again: its flag keeps the count of starts.
    if outcome == DONE or not handover_begun():
        clear_boot_flag()
    if outcome == DONE:
        if at_start:
            boot_message(boot_text(language, "done"))
        log_info(f"{who} to {result['to_version']} finished" + ("; a restart finishes it" if result["restart"] else ""))
        return EXIT_OK
    log_error(f"{who} to {result['to_version']} failed (exit code {code}); the Update Center shows the failure at the "
              "next login")
    return code if 0 < code < 256 and code != EXIT_RETRY else EXIT_ERROR


def tell_after_check(before, started_at: str, restart_before: str | None) -> None:
    """The daily check itself brought this computer from the version `before` (a ReleaseInfo) to this caramos-ota's,
    with the desktop packages, and nothing of the update is left: the users are told as after every automatic update.
    restart_before: reboot_marker() before the install. Never raises."""

    from .apt import detect_updates

    try:
        found: dict[str, Any] = {}
        # What the Update Center would have offered before the packages went in.
        detect_updates(before, found, persist_ledger=False, persist_state=False)
        update = found.get("available_update")
        if not isinstance(update, dict):
            return
        restart = reboot_marker()
        result = _result(DONE, EXIT_OK, "", update, None, before, started_at,
                         restart=restart is not None and restart != restart_before)
        write_result(result)
        record(DONE, update)
    except (Exception, SystemExit) as error:   # noqa: BLE001 - the update is in; only the notice is missing
        log_warn(f"The users are not told about the update: {type(error).__name__}: {error}")
        return
    log_info(f"The check updated CaramOS from {result['from_version']} to {result['to_version']}; the users are told")


# The handover's step in an update ----------------------------------------------------------------


# Whose failure a result tells (result["handover"]); a result without it is of another change.
STEP_ITSELF = "step"
PASSING = "passing"   # the preparation, APT or the PPA: the next check tries again


def _handover_step(plan) -> tuple[Any, bool]:
    """(the handover's step in the plan or None, whether its installation has begun on this computer). None too where
    the step has nothing to do: on a computer that runs on packages already the runner only records it as done. The
    modules are imported here: when they cannot be, the update goes as one without the step, and the step asks for
    itself in it."""

    try:
        from caramos_ota_update.desktop import superseded_here

        from . import handover, handover_download   # noqa: F401 - run() needs the second one

        step = handover.step_in(plan)
        if step is None or superseded_here(step):
            return None, False
        return step, handover.begun()
    except Exception as error:   # noqa: BLE001 - a broken module never stops the other changes
        log_warn(f"Automatic update: the handover cannot be asked ({type(error).__name__}: {error})")
        return None, False


def without(plan, step):
    """The plan without that migration, and without those that change nothing here (desktop.applies_here): a
    migration for the other edition is only recorded as done (runner --only takes it along)."""

    from caramos_ota_update.desktop import applies_here

    return dataclasses.replace(plan, migrations=[item for item in plan.migrations
                                                 if item is not step and applies_here(item)])


def _handover_failure(plan, transaction_before: Any) -> str:
    """Whose failure a failed update of this plan was: STEP_ITSELF when the runner stopped at the handover's step in a
    transaction newer than `transaction_before` (an id), PASSING when it was another one and only the step was left, or
    its installation has begun; "" when it has nothing to do with the handover."""

    from .state import load_state

    step, begun = _handover_step(plan)
    if step is None:
        return ""
    newest = _newest_transaction(load_state())
    if (newest.get("id") != transaction_before and newest.get("status") == "failed"
            and newest.get("current_migration") == step.migration_id):
        return STEP_ITSELF
    return PASSING if begun or not without(plan, step).migrations else ""


def _tell(result: dict[str, Any], failure: str = "") -> None:
    """Write the result for the users. A failure of the handover (_handover_failure) can come back at every check, so
    it is told once per release: not when the last result told the same of this release, nor a passing one after a
    failure of the step itself. The other way round it is told: that page has another log."""

    if failure:
        result["handover"] = failure
        told = read_result()
        if (told is not None and told.get("to_version") == result["to_version"]
                and told.get("handover") in (failure, STEP_ITSELF)):
            return
    write_result(result)


def _step_waits(update: dict[str, Any], reason: str, detail: str) -> int:
    """Only the handover's step is left, or may run, and it waits: nothing starts, now or at the next start (a begun
    one keeps its count of starts: _keep_count_or_clear). Nothing failed in this try: an error before it was a passing
    one, as the step that failed itself is not asked again (failed_before)."""

    record(SKIPPED, update, reason, detail, failed=False)
    _keep_count_or_clear()
    retry = reason in RETRY
    log_info(f"Automatic update to {update.get('release')} waits: {reason} ({detail or 'the handover'}); "
             + ("trying again in 15 minutes" if retry else "the next daily check tries again"))
    print(f"Automatic update waits: {reason}")
    return EXIT_RETRY if retry else EXIT_OK


def _step_failed(update: dict[str, Any], plan, release_info, error: str) -> int:
    """Only the handover's step is left, or may run, and preparing it had an error: the users are told as after an
    update that failed, once per release, and no start is used up for it (a begun one keeps the count it has:
    _keep_count_or_clear). The next check asks again."""

    result = _result(FAILED, EXIT_ERROR, error, update, plan, release_info, now_iso(), restart=False)
    _tell(result, PASSING)
    record(FAILED, update)
    _keep_count_or_clear()
    log_error(f"Automatic update to {result['to_version']} failed before it began: {error}")
    return EXIT_ERROR


def record_turn(turn: str = "") -> None:
    """With automatic updates off: when only the handover's step is left and it waits for its turn (WAITS_ITS_TURN),
    record that, so that the login does not offer it yet. Nothing is downloaded. Any other answer records nothing: the
    login offers the update as every other.

    turn: on a computer that runs on packages, what a click on Update meets at the rollout gate for the packages of
    caramos-desktop (own_apps.turn_of), as the caller found it: a stopped release or a gate without an answer is
    recorded the same way, so that the login does not open the Update Center at every login on an Update that would
    install nothing; once the gate says go, nothing is recorded and the login offers it.

    Called by all that writes last_check: the automatic update after the daily check, `caramos-ota --check` itself,
    which the Update Center runs when somebody opens it, and an update by hand of which a part waits. Each writes a
    new `at`, also when nothing has changed: the login trusts the record only while no later check has left it as it
    was (caramos_ota_notifier.auto_update). Never raises."""

    if is_enabled():
        return
    try:
        if live_session() or overlay_root():
            return
        left = _update_left("Automatic update")
        if left is None:
            return
        _state, update, _release_info, plan = left
        if turn in WAITS_ITS_TURN:
            record(SKIPPED, update, turn)
            log_info(f"Update to {update.get('release')}: not offered at the login yet, the CaramOS packages wait: "
                     f"{turn}")
            return
        step = _handover_step(plan)[0]
        if step is None or without(plan, step).migrations:
            return
        from . import handover

        answer = handover.check(step, manual=False)
        if isinstance(answer, handover.Wait) and answer.reason in WAITS_ITS_TURN:
            record(SKIPPED, update, answer.reason, answer.detail)
            log_info(f"Update to {update.get('release')}: not offered at the login yet, it waits: {answer.reason}")
    except Exception as error:   # noqa: BLE001 - the check goes on; the login offers the update
        log_warn(f"Whether the update waits for its turn: {type(error).__name__}: {error}")


def run() -> int:
    """`caramos-ota --auto-upgrade` (UNIT, after each successful daily check; root, init_log done)."""

    waiting = _waiting_update(at_start=False)
    if waiting is None:
        record_turn()
        return EXIT_OK
    state, update, release_info, plan = waiting
    step, begun = _handover_step(plan)
    reason = skip_reason(update, plan, state, begun=begun, step=step)
    if step is not None and (reason is None or reason[0] in (IN_USE, DISK)):
        from . import handover_download

        ready = handover_download.prepare(step)
        others = without(plan, step)
        alone = begun or not others.migrations
        # Asked again: the step may have made room, and its download can take long enough for somebody to log in.
        rest = plan if ready.ready or alone else others
        reason = skip_reason(update, rest, state, begun=begun, step=step)
        code = reason[0] if reason is not None else None
        if alone and not ready.ready:
            if ready.error and code in (None, IN_USE):
                return _step_failed(update, plan, release_info, ready.error)
            if not ready.error and code in (None, IN_USE, DISK):
                return _step_waits(update, ready.reason, ready.detail)
    if reason is not None:
        code, detail = reason
        later = "trying again in 15 minutes" if code in RETRY else "the Update Center offers it at the next login"
        if code == IN_USE:
            if leave_for_start(update, begun=begun):
                later = "it installs at the next start, before the login screen"
            else:
                code = GAVE_UP   # starts did not finish it before: the Update Center says so
        record(SKIPPED, update, code, recorded_detail(code))
        retry = code in RETRY
        log_info(f"Automatic update to {update.get('release')} waits: {code} ({detail}); {later}")
        print(f"Automatic update waits: {detail}")
        return EXIT_RETRY if retry else EXIT_OK
    return install(update, plan, release_info)


# A handover cut at a start ------------------------------------------------------------------------


def _load_handover():
    """caramos_ota.handover, loaded inside the call: a broken one must not stop the self-update that brings its fix."""

    from . import handover

    return handover


def handover_begun() -> bool:
    """handover.begun(); when that module cannot be loaded or fails, whether its record (HANDOVER_BEGUN) is there."""

    try:
        return bool(_load_handover().begun())
    except Exception as error:  # noqa: BLE001 - the record alone answers then
        log_warn(f"Handover: cannot tell whether it has begun ({error or type(error).__name__}); its record answers")
        return os.path.lexists(HANDOVER_BEGUN)


def handover_unfinished() -> bool:
    """A handover has begun and dpkg has not configured all of its packages: one of caramos-desktop's packages of this
    release or caramos-artwork is unfinished, or a package that the begun record asked for is not there. Only the names
    of the record count: an older record keeps the specs of its own release. True when dpkg cannot tell. Never
    raises."""

    try:
        handover = _load_handover()
    except Exception as error:  # noqa: BLE001
        log_warn(f"Handover: its module cannot be loaded ({error or type(error).__name__}); its record answers")
        return os.path.lexists(HANDOVER_BEGUN)
    try:
        if not handover.begun():
            return False
        asked = set()
        record = handover.begun_record()
        specs = record.get("asked") if isinstance(record, dict) else None
        if isinstance(specs, list):
            from .release_packages import valid_name

            asked = {spec.partition("=")[0] for spec in specs
                     if isinstance(spec, str) and valid_name(spec.partition("=")[0])}
        try:
            names = set(handover.release_packages.load().with_this_release)
        except Exception as error:  # noqa: BLE001 - the names that handover.begun() uses then
            log_warn(f"Handover: {error or type(error).__name__}; looking at the caramos-desktop packages by name")
            names = {handover.COMMON, handover.BRANDING, *(f"caramos-{kind}-{name}" for kind in ("desktop", "settings")
                                                            for name in handover.EDITIONS)}
        states = handover._states([*names, *asked, handover.ARTWORK])
        if any(handover._unfinished(status) for status in states.values()):
            return True
        return any(not handover._present(states.get(name)) for name in asked)
    except Exception as error:  # noqa: BLE001 - a repair that finds nothing costs seconds
        log_warn(f"Handover: cannot tell which packages are unfinished ({error or type(error).__name__})")
        return True


def finish_ended_handover() -> bool:
    """The handover's record is still there though its done marker is (a cut right after the marker): delete what the
    preparation left, as the runner only records the step now (desktop.superseded_here), and then the record, so that
    the unit no longer starts for it. True when it did."""

    try:
        handover = _load_handover()
        if not os.path.lexists(handover.BEGUN):
            return False
        from caramos_ota_update import seed

        if not seed.runs_on_packages():
            return False
        from . import handover_download

        handover_download.forget()
        handover.finished()
    except Exception as error:  # noqa: BLE001
        log_warn(f"Handover: its record was not removed ({error or type(error).__name__})")
        return False
    log_info("Handover: done; its record of the begun install is removed")
    return True


def _put_back(when: str) -> None:
    """unfinished.put_back(), without asking whether apt is busy: the login screen comes next."""

    try:
        from . import unfinished

        unfinished.put_back(unfinished.ROOT)
    except Exception as error:  # noqa: BLE001
        log_warn(f"Update at start-up: set-aside files not put back {when} ({error or type(error).__name__})")


def handover_done() -> bool:
    """The handover has ended on this computer: its marker is written."""

    try:
        from caramos_ota_update import seed

        return seed.runs_on_packages()
    except Exception as error:  # noqa: BLE001 - then nothing runs after the step at this start
        log_warn(f"Handover: cannot tell whether it is done ({error or type(error).__name__})")
        return False


def _repair_never_ended() -> bool:
    """The repair of an earlier start was cut or hangs: its note is still there. A note of another caramos-ota does
    not count: the newer one may have brought what was wrong."""

    return (_read_json(BOOT_REPAIR) or {}).get("engine") == TOOL_VERSION


def _note_repair() -> None:
    """Write BOOT_REPAIR, synced to the disk. When that fails the repair runs all the same: the login needs it."""

    try:
        from caramos_ota_update.ledger import replace_file

        BOOT_REPAIR.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
        replace_file(BOOT_REPAIR, (json.dumps({"engine": TOOL_VERSION, "at": now_iso()}) + "\n").encode("utf-8"),
                     ".tmp")
    except Exception as error:  # noqa: BLE001
        log_warn(f"Update at start-up: cannot write {BOOT_REPAIR} ({error or type(error).__name__})")


def _forget_repair() -> None:
    try:
        BOOT_REPAIR.unlink(missing_ok=True)
    except OSError as error:
        log_warn(f"Update at start-up: cannot remove {BOOT_REPAIR} ({error})")


def _guarded_repair() -> bool:
    """cli.repair_unfinished() with the files apt has, while the guard of install() at a start watches: a package's
    script whose systemctl waits for this start itself is let go (caramos_ota_update.boot_guard). A guard that cannot
    be loaded or started is a line in the log; the repair runs all the same. False when the repair did not end in its
    time (cli.REPAIR_SECONDS): its thread still runs."""

    from .cli import REPAIR_THREAD, repair_unfinished

    guard = None
    try:
        from caramos_ota_update.boot_guard import BootGuard

        watching = BootGuard(log_warn)
        watching.watch()
        guard = watching
    except Exception as error:  # noqa: BLE001
        log_warn(f"Update at start-up: the repair runs without its guard ({error or type(error).__name__})")
    try:
        repair_unfinished(downloaded_only=True)
    finally:
        if guard is not None:
            guard.stop()
    return not any(thread.name == REPAIR_THREAD and thread.is_alive() for thread in threading.enumerate())


def first_repair() -> bool:
    """The first thing of every start (boot_run; design 4.5, H15). A cut inside the handover's install leaves files of
    the input method and of dconf at <file>.caramos-adopt only, and the login screen comes next. So: the set-aside
    files get a copy under their own names; then, when a handover has begun, dpkg has not configured all of its
    packages and the battery is not under REPAIR_BATTERY %, the repair with the files apt has (no network), and the
    copies once more for what it left missing. Nothing in a live session or under overlayroot. It asks nothing else:
    not the setting, the flag, the count of tries, the room, the network or the last failure. Never raises.

    No count limits the repair, so BOOT_REPAIR is on the disk while it runs: one that never ended (a script that hangs
    until the unit's time is over, 55 minutes, a power cut, or a repair still running when cli.repair_unfinished gave
    up waiting) is left out at the next starts. The step repairs as well, and its tries are counted. False when the
    repair was left out for that, or did not end now: the step of this start leaves its own repair out too.

    While a handover has begun, the packages of its set that are on the disk are marked as manually installed
    (keep_handover_packages): after the repair, which puts the automatic marks back, and also when it does not repair
    (the battery, apt busy, a repair left out by its note) or there is nothing to repair. Not while a repair that did
    not end still runs: it would put its marks back after these; the next start, which leaves it out, marks them."""

    try:
        if live_session() or overlay_root():
            return True
    except Exception as error:  # noqa: BLE001
        log_warn(f"Update at start-up: {error or type(error).__name__}")
    _put_back("before the repair")
    ended = True
    try:
        if not handover_unfinished():
            _forget_repair()
            if handover_begun():
                # The marks of an earlier start can be lost: an apt-get that ran meanwhile writes its own when it ends.
                keep_handover_packages()
            return True
        if _repair_never_ended():
            log_warn("Update at start-up: the repair of an earlier start never ended; left out")
            keep_handover_packages()
            return False
        if battery_low(minimum=REPAIR_BATTERY):
            log_info(f"Update at start-up: the handover is unfinished; not repaired on battery under {REPAIR_BATTERY}%")
            keep_handover_packages()
            return True
        log_info("Update at start-up: the handover is unfinished; repairing it with the files apt has")
        boot_message(boot_screen(system_language(), "handover"))
        if not wait_for_apt():
            log_info("Update at start-up: another program is installing software; the repair waits for the next "
                     "start")
        else:
            _note_repair()
            try:
                ended = _guarded_repair()
            except (Exception, SystemExit):
                _forget_repair()
                raise
            if ended:
                _forget_repair()
            else:
                log_warn("Update at start-up: the repair did not end in its time; left out until another caramos-ota")
    except Exception as error:  # noqa: BLE001 - the login screen comes next whatever happened
        log_warn(f"Update at start-up: the handover was not repaired ({error or type(error).__name__})")
    _put_back("after the repair")
    if ended:
        keep_handover_packages()
    return ended


def keep_handover_packages() -> None:
    """apt-mark manual for those packages of the begun handover's set that are on the disk: caramos-settings-common,
    the edition's settings package, caramos-branding, caramos-ota and the edition's metapackage, the marks that the
    step sets at its end (design 4.1). The second guard: the step's install names every package, so apt marks none as
    automatically installed (handover.set_names). A handover that an older caramos-ota began, or somebody with apt,
    has such marks, and a cut before the metapackage, which apt unpacks last, leaves nothing that needs the packages:
    any `apt autoremove` would take them away, a person's own or Mint Update's too. caramos-artwork, which is unpacked
    first, only while caramos-settings-common, which needs it, is not installed; the step's end marks it as automatic.

    apt-mark cannot mark what a killed dpkg left in its journal, and the log says so then: those marks come at the next
    start or weekly cleanup after dpkg has finished. Never raises."""

    try:
        handover = _load_handover()
        try:
            editions: tuple[str, ...] = (handover.edition(),)
        except Exception as error:  # noqa: BLE001 - those of both editions that are there
            log_warn(f"Handover: {error or type(error).__name__}; marking the packages of both editions")
            editions = handover.EDITIONS
        names = [handover.COMMON, handover.BRANDING, "caramos-ota",
                 *(f"caramos-{kind}-{edition}" for edition in editions for kind in ("settings", "desktop"))]
        states = handover._states([*names, handover.ARTWORK])
        if states.get(handover.COMMON, ("",))[0].strip()[1:] != "i":
            names.append(handover.ARTWORK)
        present = sorted(name for name in names if handover._present(states.get(name)))
        if not present:
            return
        from .own_apps import mark_manual

        marked = mark_manual(present)
        if marked:
            log_info(f"Handover: {', '.join(sorted(marked))} marked as manually installed, so that no autoremove "
                     "takes them before the handover ends")
        if len(marked) < len(present):
            log_warn(f"Handover: {', '.join(name for name in present if name not in marked)} could not be marked as "
                     "manually installed now: apt does not see what dpkg has not finished")
    except Exception as error:  # noqa: BLE001 - the next start marks them again
        log_warn(f"Handover: the packages were not marked as manually installed ({error or type(error).__name__})")


def keep_desktop_packages() -> None:
    """The daily check: the packages that make this computer CaramOS are marked as manually installed. The ISO and the
    handover mark them so; after a purge and `apt install caramos-desktop-<edition>` apt marks what came with the
    metapackage as automatic. The metapackage goes when somebody removes one of its apps, and the next autoremove, Mint
    Update's too, would then take the desktop, the system's name and caramos-ota away. While a handover is not finished
    the marks are keep_handover_packages()'s. Nor when the metapackage itself is automatic: nothing needs it and apt never
    marks it so by itself, somebody did (`apt-mark auto`). Never raises."""

    try:
        if handover_begun():
            return
        handover = _load_handover()
        edition = handover.edition_here()    # not edition(): CaramOS 2.x is nothing to hand over
        names = [handover.COMMON, handover.BRANDING, "caramos-ota",
                 f"caramos-settings-{edition}", f"caramos-desktop-{edition}"]
        states = handover._states(names)
        if any(states.get(name, ("",))[0].strip() != "ii" for name in names):
            return
        from .own_apps import auto_installed, mark_manual

        automatic = sorted(auto_installed(names))
        if names[-1] in automatic:
            return
        if automatic and (marked := mark_manual(automatic)):
            log_info(f"{', '.join(sorted(marked))} marked as manually installed: no autoremove takes them")
    except (Exception, SystemExit) as error:  # noqa: BLE001 - the next check looks again
        log_warn(f"CaramOS's packages were not marked as manually installed ({error or type(error).__name__})")


def boot_run() -> int:
    """`caramos-ota --boot-update` (BOOT_UNIT, at a start while BOOT_FLAG or the handover's record is there, before
    anyone can log in). first_repair() first, whatever comes after it."""

    limit = time.monotonic() + BOOT_MINUTES * 60
    repaired = first_repair()
    if read_boot_flag() is None and (finish_ended_handover() or not handover_begun()):
        clear_boot_flag()
        return EXIT_OK
    waiting = _waiting_update(at_start=True)
    if waiting is None:
        clear_boot_flag()
        return EXIT_OK
    state, update, release_info, plan = waiting
    step, begun = _handover_step(plan)
    if _given_up(update, begun):
        # The unit still starts for the handover's record. What the last check recorded stays.
        clear_boot_flag()
        log_info(f"Update at start-up: earlier starts gave CaramOS {update.get('release')} up; the daily check goes on")
        return EXIT_OK
    tries = _tries(update, begun)
    if tries >= BOOT_TRIES:
        record(SKIPPED, update, GAVE_UP)
        give_up_at_start(update)
        log_info(f"Update at start-up: {tries} starts did not finish CaramOS {update.get('release')}; "
                 "the Update Center offers it")
        return EXIT_OK
    if step is None or not (begun or _alone_in(plan, step)):
        return _start_with_network(state, update, release_info, plan, tries, limit)
    code = _start_with_step(state, update, release_info, plan, step, begun, tries, limit, repaired)
    if not handover_done() or not is_enabled():
        return code
    # The step has ended: what is left of the update is another one, with tries of its own.
    left = _update_left("Update at start-up")
    if left is None or not leave_for_start(left[1]):
        return code
    state, update, release_info, plan = left
    return _start_with_network(state, update, release_info, plan, _tries(update, False), limit)


def _alone_in(plan, step) -> bool:
    """The step is all that is left of the plan that changes something here (without())."""

    return not without(plan, step).migrations


def _held_at_start(state: dict[str, Any], update: dict[str, Any], plan, limit: float, **asked: Any) -> bool:
    """Whether this start leaves the update for later, with the reason recorded. asked: for skip_reason()."""

    reason = skip_reason(update, plan, state, at_start=True, **asked)
    if reason is None and time.monotonic() >= limit:
        reason = TIME_LIMIT, f"the {BOOT_MINUTES} minutes of this start are over"
    if reason is None:
        return False
    code, detail = reason
    record(SKIPPED, update, code, recorded_detail(code))
    if code in (LIVE, OVERLAY, FAILED_BEFORE):
        clear_boot_flag()
    log_info(f"Update at start-up to {update.get('release')} waits: {code} ({detail})")
    return True


def _start_with_network(state: dict[str, Any], update: dict[str, Any], release_info, plan, tries: int,
                        limit: float) -> int:
    """The whole update at a start: `caramos-ota --upgrade` first refreshes APT and updates caramos-ota."""

    if _held_at_start(state, update, plan, limit):
        return EXIT_OK
    boot_message(boot_screen(system_language(), "preparing"))
    if not _count_start(update, tries):
        return EXIT_OK
    if not wait_for_network():
        record(SKIPPED, update, NO_NETWORK)
        log_info(f"Update at start-up: no network within {NETWORK_WAIT_SECONDS} seconds; the next start tries again")
        return EXIT_OK
    return install(update, plan, release_info, at_start=True, limit=limit)


def _start_with_step(state: dict[str, Any], update: dict[str, Any], release_info, plan, step: Any, begun: bool,
                     tries: int, limit: float, repaired: bool = True) -> int:
    """The handover's step alone at a start, without a network. repaired: what first_repair() answered."""

    # One that has not begun waits for a network first: the time for that must be left too, or the step would get a
    # time limit that is over and the try would count with nothing done.
    if _held_at_start(state, update, plan, limit - (0 if begun else ROLLOUT_WAIT_SECONDS), begun=begun, step=step,
                      offline=True):
        return EXIT_OK
    if not begun and not _is_ready(step):
        # Before anything shows on the screen: the login comes as at every start.
        full = _nearly_full()
        record(SKIPPED, update, DISK if full else NOT_DOWNLOADED, full)
        clear_boot_flag()
        log_info("Update at start-up: the drive is full; the handover waits" if full else
                 "Update at start-up: the handover's packages are not all on the disk; the next check downloads them")
        return EXIT_OK
    boot_message(boot_screen(system_language(), "handover"))
    if not _count_start(update, tries):
        return EXIT_OK
    if not begun:
        wait_for_network(ROLLOUT_WAIT_SECONDS)   # whatever it says
    return install(update, plan, release_info, at_start=True, offline=True, limit=limit, repair=repaired)


def _is_ready(step: Any) -> bool:
    """Everything that the handover installs is on the disk (handover_download.ready_files)."""

    try:
        from . import handover_download

        return handover_download.ready_files(step) is not None
    except Exception as error:  # noqa: BLE001 - the login screen comes next
        log_warn(f"Handover: cannot tell whether its packages are on the disk ({error or type(error).__name__})")
        return False


def _nearly_full() -> str:
    """handover.nearly_full(): on a drive that is full to the end apt cannot say what is downloaded. Never raises."""

    try:
        return _load_handover().nearly_full()
    except Exception as error:  # noqa: BLE001 - the login screen comes next
        log_warn(f"Handover: cannot tell whether the drive is full ({error or type(error).__name__})")
        return ""


def status_lines(state: dict[str, Any]) -> list[str]:
    """For `caramos-ota --status`."""

    lines = [f"Automatic updates:    {'on' if is_enabled() else 'off'}"]
    last = state.get(STATUS_KEY)
    if isinstance(last, dict):
        what = str(last.get("outcome") or "?")
        if last.get("reason"):
            what += f" ({last['reason']})"
        lines.append(f"Last automatic try:   {last.get('at', '?')} {what}, CaramOS {last.get('release') or '?'}")
    return lines
